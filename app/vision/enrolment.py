"""Guided enrolment capture: decides, frame by frame, which images to keep.

No Flask and no camera code here, so it can be tested with synthetic frames.
The camera worker feeds frames in; `on_accept` is called with each image to keep.

Rules (plan section 4.1):
* every frame is quality-checked; rejected frames are never saved and the reason is shown;
* kept images are at least `gap` seconds apart, so we do not store copies of one pose;
* the student is guided through five poses, a few images each.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

import numpy as np

from .detector import Box
from .preprocess import STORE_SIZE, crop, normalise, to_gray
from .quality import QualityResult, QualitySettings, check

POSES = (
    "Look straight at the camera",
    "Turn your head slightly to the LEFT",
    "Turn your head slightly to the RIGHT",
    "Tilt your head slightly UP",
    "Tilt your head slightly DOWN",
)


@dataclass
class CaptureStatus:
    state: str                    # "running", "done", "stopped", "timed_out", "error"
    accepted: int
    target: int
    instruction: str
    last_reason: str | None = None
    box: Box | None = None
    box_ok: bool = False
    rejected: dict[str, int] = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {"state": self.state, "accepted": self.accepted, "target": self.target,
                "instruction": self.instruction, "last_reason": self.last_reason,
                "rejected": dict(self.rejected)}


class EnrolmentCapture:
    def __init__(
        self,
        detect: Callable[[np.ndarray], list[Box]],
        on_accept: Callable[[np.ndarray, QualityResult], None],
        target: int = 15,
        gap: float = 0.5,
        timeout: float = 180.0,
        settings: QualitySettings = QualitySettings(),
        pose_pause: float = 1.0,
    ) -> None:
        if not 5 <= target <= 30:
            raise ValueError("target must be between 5 and 30 images")
        self.detect, self.on_accept = detect, on_accept
        self.target, self.gap, self.timeout, self.settings = target, gap, timeout, settings
        self.pose_pause = pose_pause
        self.per_pose = max(1, -(-target // len(POSES)))  # round up
        self.started_at: float | None = None
        self.last_kept_at = float("-inf")
        self.status = CaptureStatus("running", 0, target, POSES[0])

    def _pose(self, accepted: int) -> str:
        return POSES[min(accepted // self.per_pose, len(POSES) - 1)]

    def stop(self, state: str = "stopped", reason: str | None = None) -> None:
        if self.status.state == "running":
            self.status.state = state
            if reason:
                self.status.last_reason = reason

    def process(self, frame: np.ndarray, now: float) -> CaptureStatus:
        """Look at one camera frame and keep it if it is good. Returns the updated status."""
        s = self.status
        if s.state != "running":
            return s
        if self.started_at is None:
            self.started_at = now
        if now - self.started_at > self.timeout:
            self.stop("timed_out", "Time limit reached. Start again when the student is ready.")
            return s

        gray = to_gray(frame)
        result = check(gray, self.detect(gray), self.settings)
        s.box, s.box_ok = result.box, result.ok
        if not result.ok:
            s.rejected[result.code] = s.rejected.get(result.code, 0) + 1
            s.last_reason = result.message
            return s
        if now - self.last_kept_at < self.gap:
            return s  # good frame, but too soon after the last one

        face = normalise(crop(gray, result.box), size=STORE_SIZE, use_clahe=False)
        self.on_accept(face, result)
        previous_pose = self._pose(s.accepted)
        s.accepted += 1
        s.last_reason = None
        self.last_kept_at = now
        if s.accepted >= self.target:
            s.state, s.instruction = "done", "Finished. All images captured."
        else:
            s.instruction = self._pose(s.accepted)
            if s.instruction != previous_pose:
                self.last_kept_at = now + self.pose_pause  # give the student time to move
        return s
