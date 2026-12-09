"""Face detection with OpenCV's Haar Cascade.

Haar Cascade only answers "where are the faces in this picture?". It does not
know who anyone is: that is the LBPH recogniser's job (recogniser.py).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

DEFAULT_CASCADE = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"


@dataclass(frozen=True)
class Box:
    """A face rectangle in pixel coordinates: top-left corner plus width and height."""

    x: int
    y: int
    w: int
    h: int

    @property
    def area(self) -> int:
        return self.w * self.h

    @property
    def centre(self) -> tuple[float, float]:
        return (self.x + self.w / 2, self.y + self.h / 2)

    def iou(self, other: "Box") -> float:
        """Overlap between two boxes, from 0 (none) to 1 (identical)."""
        left, top = max(self.x, other.x), max(self.y, other.y)
        right = min(self.x + self.w, other.x + other.w)
        bottom = min(self.y + self.h, other.y + other.h)
        if right <= left or bottom <= top:
            return 0.0
        inter = (right - left) * (bottom - top)
        return inter / (self.area + other.area - inter)


class FaceDetector:
    """Wraps cv2.CascadeClassifier with the project's default settings.

    scale_factor: how much the search window grows each pass (smaller = slower, finds more).
    min_neighbors: how many overlapping hits are needed to report a face (higher = fewer false faces).
    min_size: smallest face, in pixels, worth looking for.
    """

    def __init__(
        self,
        cascade_path: str | Path = DEFAULT_CASCADE,
        scale_factor: float = 1.1,
        min_neighbors: int = 5,
        min_size: tuple[int, int] = (60, 60),
    ) -> None:
        self._cascade = cv2.CascadeClassifier(str(cascade_path))
        if self._cascade.empty():
            raise RuntimeError(f"Could not load the Haar cascade file: {cascade_path}")
        self.scale_factor = scale_factor
        self.min_neighbors = min_neighbors
        self.min_size = min_size

    def detect(self, gray: np.ndarray) -> list[Box]:
        """Find faces in a grayscale image. Largest face first."""
        if gray.ndim != 2:
            raise ValueError("detect() needs a grayscale image; use preprocess.to_gray first")
        found = self._cascade.detectMultiScale(
            gray,
            scaleFactor=self.scale_factor,
            minNeighbors=self.min_neighbors,
            minSize=self.min_size,
        )
        boxes = [Box(int(x), int(y), int(w), int(h)) for (x, y, w, h) in found]
        return sorted(boxes, key=lambda b: b.area, reverse=True)


class ScaledDetector:
    """Detect on a smaller copy of large frames (faster) and return boxes in full-size coordinates."""

    def __init__(self, detector: "FaceDetector", max_width: int = 0) -> None:
        self.detector, self.max_width = detector, max_width
        self._full_min = detector.min_size

    def detect(self, gray):
        if not self.max_width or gray.shape[1] <= self.max_width:
            self.detector.min_size = self._full_min
            return self.detector.detect(gray)
        scale = gray.shape[1] / self.max_width
        small = cv2.resize(gray, (self.max_width, round(gray.shape[0] / scale)),
                           interpolation=cv2.INTER_AREA)
        self.detector.min_size = tuple(max(20, round(v / scale)) for v in self._full_min)
        return [Box(round(b.x * scale), round(b.y * scale), round(b.w * scale), round(b.h * scale))
                for b in self.detector.detect(small)]


def detector_from_config(config) -> ScaledDetector:
    px = config["DETECT_MIN_FACE_PX"]
    return ScaledDetector(FaceDetector(scale_factor=config["DETECT_SCALE_FACTOR"],
                                       min_neighbors=config["DETECT_MIN_NEIGHBORS"], min_size=(px, px)),
                          max_width=config["DETECT_WIDTH"])
