"""Opening a camera and measuring what it delivers.

This module has no Flask imports, so it can be used from scripts and tests.
The same code opens the laptop webcam (CAMERA_SOURCE=0) and the wall-mounted
IP camera (CAMERA_SOURCE=rtsp://...).
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urlsplit, urlunsplit


class Capture(Protocol):
    """The parts of cv2.VideoCapture we use. Lets tests pass a fake camera."""

    def isOpened(self) -> bool: ...  # noqa: N802 - OpenCV's name
    def read(self): ...
    def release(self) -> None: ...


def parse_source(raw: str | int) -> int | str:
    """Turn a CAMERA_SOURCE setting into what OpenCV expects.

    "0" or 0 -> device index 0; "rtsp://..." or "http://..." -> the URL.
    """
    if isinstance(raw, int):
        if raw < 0:
            raise ValueError("Camera index cannot be negative")
        return raw
    value = str(raw).strip()
    if value.isdigit():
        return int(value)
    if value.lower().startswith(("rtsp://", "http://", "https://")):
        return value
    raise ValueError(
        f"CAMERA_SOURCE must be a device number such as 0, or an rtsp:// address; got {redact(value)!r}"
    )


def redact(source: int | str) -> str:
    """Hide the password in a camera URL so it never reaches logs or the screen."""
    if isinstance(source, int):
        return str(source)
    parts = urlsplit(source)
    if parts.password is None:
        return source
    host = parts.hostname or ""
    if parts.port:
        host = f"{host}:{parts.port}"
    netloc = f"{parts.username}:***@{host}"
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))


def open_camera(source: int | str) -> Capture:
    """Open a camera with OpenCV. Raises RuntimeError with a plain message if it fails."""
    import cv2  # imported here so the rest of this module works without OpenCV

    if isinstance(source, str) and source.lower().startswith("rtsp://"):
        os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp")
    capture = cv2.VideoCapture(source)
    try:
        capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)  # fewer stale frames; ignored by some backends
    except Exception:  # noqa: BLE001
        pass
    if not capture.isOpened():
        capture.release()
        raise RuntimeError(
            f"Could not open camera {redact(source)}. Check that it is plugged in or reachable, "
            "and that no other program is using it."
        )
    return capture


@dataclass
class CameraReport:
    width: int
    height: int
    frames_read: int
    frames_failed: int
    seconds: float

    @property
    def fps(self) -> float:
        return self.frames_read / self.seconds if self.seconds > 0 else 0.0


def measure(capture: Capture, frames: int = 60, clock=time.perf_counter):
    """Read frames and report the real resolution and frame rate.

    Returns (report, last_good_frame). last_good_frame is None if every read failed.
    """
    if frames <= 0:
        raise ValueError("frames must be positive")
    good = failed = 0
    last = None
    start = clock()
    for _ in range(frames):
        ok, frame = capture.read()
        if ok and frame is not None:
            good += 1
            last = frame
        else:
            failed += 1
    elapsed = clock() - start
    height, width = (last.shape[:2] if last is not None else (0, 0))
    return CameraReport(width, height, good, failed, elapsed), last
