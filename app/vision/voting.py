"""Frame voting: a face only counts as a student after several frames agree.

One wrong frame (a blink, a turned head, a look-alike moment) must not mark
anyone. Each face is followed across frames (a "track"), and a track is
confirmed as person X when at least `required` of its last `window`
predictions accepted X.
"""

from __future__ import annotations

from collections import Counter, deque
from dataclasses import dataclass, field

from .detector import Box


class FrameVoter:
    def __init__(self, window: int = 5, required: int = 3) -> None:
        if not 1 <= required <= window:
            raise ValueError("required must be between 1 and window")
        self.window = window
        self.required = required
        self._votes: deque[str | None] = deque(maxlen=window)

    def add(self, identity: str | None) -> str | None:
        """Add one frame's result (None = unknown). Returns the confirmed person or None."""
        self._votes.append(identity)
        counts = Counter(v for v in self._votes if v is not None)
        if not counts:
            return None
        person, votes = counts.most_common(1)[0]
        return person if votes >= self.required else None


@dataclass
class Track:
    track_id: int
    box: Box
    voter: FrameVoter
    missed: int = 0
    confirmed: str | None = None
    history: list = field(default_factory=list)


class FaceTracker:
    """Matches each new face box to the face it most overlaps in the previous frames."""

    def __init__(self, window: int = 5, required: int = 3, min_iou: float = 0.3, max_missed: int = 5) -> None:
        self.window, self.required = window, required
        self.min_iou, self.max_missed = min_iou, max_missed
        self.tracks: list[Track] = []
        self._next_id = 1

    def update(self, observations: list[tuple[Box, str | None]]) -> list[Track]:
        """Feed one frame of (box, identity) pairs. Returns the tracks seen in this frame."""
        unmatched = list(self.tracks)
        seen: list[Track] = []
        for box, identity in observations:
            best = max(unmatched, key=lambda t: t.box.iou(box), default=None)
            if best is not None and best.box.iou(box) >= self.min_iou:
                unmatched.remove(best)
                track = best
                track.box, track.missed = box, 0
            else:
                track = Track(self._next_id, box, FrameVoter(self.window, self.required))
                self._next_id += 1
                self.tracks.append(track)
            track.confirmed = track.voter.add(identity)
            seen.append(track)
        for track in unmatched:
            track.missed += 1
        self.tracks = [t for t in self.tracks if t.missed <= self.max_missed]
        return seen
