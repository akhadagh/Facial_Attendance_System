"""The live session engine: turns camera frames into attendance evidence (plan section 5.2).

It is a "job" for the camera worker, like enrolment capture. No Flask or database code:
everything it learns is passed to callbacks (the `sink`), which the service layer saves.

* Faces are detected and recognised a few times per second, followed across frames, and
  only counted once frame voting confirms them (3 of the last 5 frames agree).
* A student's first confirmation is their ARRIVAL, whenever it happens.
* Every `round_interval` a VERIFICATION ROUND opens for `round_duration`. A student confirmed
  during the round is "seen in the round" (one record per student per round).
* If the camera fails during a round, the round is INVALID. If a round sees fewer than 30% of
  the students already checked in, it is DEGRADED. Both are excluded from everyone's count.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Callable, Protocol

import numpy as np

from ..models.base import RoundState
from ..vision.detector import Box
from ..vision.preprocess import prepare, to_gray
from ..vision.voting import FaceTracker
from .rules import Rules

MIN_CHECKED_IN_FOR_DEGRADED = 3  # with fewer students present, a low count is not suspicious


@dataclass
class Sighting:
    """One student in one round: when first confirmed, best (lowest) distance, how many confirmations."""
    first_at: datetime
    best_distance: float
    confirmations: int = 1


class Sink(Protocol):
    def round_opened(self, round_no: int, at: datetime) -> None: ...
    def round_closed(self, round_no: int, at: datetime, state: RoundState, faces: int,
                     sightings: dict[int, Sighting]) -> None: ...
    def arrived(self, student_id: int, at: datetime) -> None: ...


@dataclass
class Live:
    """What the live page shows. Student ids are database ids (as strings, like the model labels)."""
    state: str = "running"                 # running, done, stopped, error
    round_no: int = 0
    round_open: bool = False
    next_round_at: datetime | None = None
    camera_ok: bool = True
    camera_message: str | None = None
    last_seen: dict[str, datetime] = field(default_factory=dict)
    arrived: dict[str, datetime] = field(default_factory=dict)
    boxes: list[tuple[Box, str | None]] = field(default_factory=list)   # for the preview
    notes: list[str] = field(default_factory=list)


class SessionEngine:
    def __init__(self, *, started_at: datetime, ends_at: datetime, rules: Rules, sink: Sink,
                 detect: Callable[[np.ndarray], list[Box]], predict: Callable[[np.ndarray], tuple[str | None, float]],
                 now: Callable[[], datetime], roster: set[str], labels: dict[str, str] | None = None,
                 resume_round_no: int = 0, arrived: dict[str, datetime] | None = None,
                 process_every: float = 0.4) -> None:
        if rules.threshold is None:
            raise ValueError("A recognition threshold is required to run a session")
        self.started_at, self.ends_at, self.rules, self.sink = started_at, ends_at, rules, sink
        self.detect, self.predict, self.now = detect, predict, now
        self.roster = roster        # ids of the students enrolled in this session's course
        self.labels = labels or {}  # student id -> short name, drawn on the preview
        self.reconnect = True       # the camera worker keeps retrying instead of giving up
        self.interval = timedelta(minutes=rules.round_interval_minutes)
        self.duration = timedelta(seconds=rules.round_duration_seconds)
        self.process_every = timedelta(seconds=process_every)
        self.tracker = FaceTracker()
        self.status = Live(round_no=resume_round_no, arrived=dict(arrived or {}),
                           next_round_at=self._round_start_time(resume_round_no + 1))
        self._last_processed: datetime | None = None
        self._round_started: datetime | None = None
        self._round_seen: dict[str, Sighting] = {}
        self._round_faces = 0
        self._round_camera_failed = False

    # ----- rounds -----
    def _round_start_time(self, round_no: int) -> datetime:
        return self.started_at + (round_no - 1) * self.interval

    def tick(self, now: datetime) -> None:
        """Open and close rounds on schedule. Called on every frame and while the camera is down."""
        s = self.status
        if s.round_open and now >= self._round_started + self.duration:
            self._close_round(self._round_started + self.duration)
        if now >= self.ends_at:
            if s.round_open:
                self._close_round(now)
            s.state = "done"
            s.next_round_at = None
            return
        if not s.round_open:
            next_no = s.round_no + 1
            start = self._round_start_time(next_no)
            # Rounds missed entirely (camera down for a long time) are recorded as invalid.
            while start + self.duration <= now:
                self.sink.round_opened(next_no, start)
                self.sink.round_closed(next_no, start + self.duration, RoundState.INVALID, 0, {})
                s.notes.append(f"Round {next_no} missed: camera not working")
                s.round_no, next_no = next_no, next_no + 1
                start = self._round_start_time(next_no)
            if now >= start:
                s.round_no, s.round_open = next_no, True
                self._round_started, self._round_seen, self._round_faces = start, {}, 0
                self._round_camera_failed = not s.camera_ok
                self.sink.round_opened(next_no, start)
            s.next_round_at = None if s.round_open else start

    def _close_round(self, at: datetime) -> None:
        s = self.status
        checked_in = len(s.arrived)
        if self._round_camera_failed:
            state = RoundState.INVALID
            s.notes.append(f"Round {s.round_no} not counted: camera stopped during the round")
        elif (checked_in >= MIN_CHECKED_IN_FOR_DEGRADED
              and 100 * len(self._round_seen) < self.rules.degraded_ratio * checked_in):
            state = RoundState.DEGRADED
            s.notes.append(f"Round {s.round_no} not counted: only {len(self._round_seen)} of {checked_in} "
                           "checked-in students seen (view blocked or lights off?)")
        else:
            state = RoundState.VALID
        self.sink.round_closed(s.round_no, at, state, self._round_faces,
                               {int(k): v for k, v in self._round_seen.items()})
        s.round_open = False
        s.next_round_at = self._round_start_time(s.round_no + 1)
        if s.next_round_at >= self.ends_at:
            s.next_round_at = None

    # ----- camera health (called by the camera worker) -----
    def camera_lost(self, message: str) -> None:
        self.status.camera_ok, self.status.camera_message = False, message
        if self.status.round_open:
            self._round_camera_failed = True
        self.tick(self.now())

    def camera_back(self) -> None:
        self.status.camera_ok, self.status.camera_message = True, None

    def stop(self, state: str = "stopped", reason: str | None = None) -> None:
        s = self.status
        if s.state != "running":
            return
        if s.round_open:
            self._close_round(self.now())
        s.state = state
        if reason:
            s.camera_message = reason

    # ----- frames -----
    def process(self, frame: np.ndarray, _clock_value=None) -> Live:
        s = self.status
        if s.state != "running":
            return s
        now = self.now()
        if not s.camera_ok:
            self.camera_back()
        self.tick(now)
        if s.state != "running":
            return s
        if self._last_processed is not None and now - self._last_processed < self.process_every:
            return s  # the laptop only needs a few looks per second
        self._last_processed = now

        gray = to_gray(frame)
        boxes = self.detect(gray)
        observations = []
        for box in boxes:
            label, distance = self.predict(prepare(gray, box))
            accepted = label is not None and distance <= self.rules.threshold
            observations.append((box, label if accepted else None, distance))
        tracks = self.tracker.update([(b, who) for b, who, _ in observations])
        if s.round_open:
            self._round_faces = max(self._round_faces, len(boxes))

        s.boxes = []
        for track, (_box, _who, distance) in zip(tracks, observations):
            who = track.confirmed
            if who is not None and who not in self.roster:
                who = None  # recognised, but not enrolled in this course: shown as unknown, never recorded
            s.boxes.append((track.box, who))
            if who is None:
                continue
            if who not in s.arrived:
                s.arrived[who] = now
                self.sink.arrived(int(who), now)
            s.last_seen[who] = now
            if s.round_open:
                seen = self._round_seen.get(who)
                if seen is None:
                    self._round_seen[who] = Sighting(now, distance)
                else:  # seen again in the same round: update the one record, never add another
                    seen.confirmations += 1
                    seen.best_distance = min(seen.best_distance, distance)
        return s
