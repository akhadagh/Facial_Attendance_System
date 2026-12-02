"""Checking that a captured frame is good enough to keep as an enrolment image.

A frame is rejected, with a plain-English reason, if it would teach LBPH the
wrong thing: no face, someone else's face too, a tiny or blurred face, or bad light.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from .detector import Box
from .preprocess import crop, normalise


@dataclass(frozen=True)
class QualitySettings:
    min_face_px: int = 120          # face width in pixels; enrolment happens close to the camera
    min_sharpness: float = 40.0     # Laplacian variance; to be calibrated on bb's camera in Stage 2
    min_brightness: float = 50.0    # mean gray level, 0 (black) to 255 (white)
    max_brightness: float = 210.0


@dataclass(frozen=True)
class QualityResult:
    ok: bool
    code: str
    message: str
    box: Box | None = None
    sharpness: float | None = None
    brightness: float | None = None


MESSAGES = {
    "ok": "Good image",
    "no_face": "No face found. Look at the camera.",
    "multiple_faces": "More than one face in view. Only the student being registered should be in front of the camera.",
    "too_small": "Face too small. Move closer to the camera.",
    "too_blurry": "Image is blurred. Hold still for a moment.",
    "too_dark": "Too dark. Turn on a light or face the window.",
    "too_bright": "Too bright. Move away from direct light.",
}


def sharpness(face: np.ndarray) -> float:
    """Variance of the Laplacian: low values mean few sharp edges, i.e. blur.

    Measured on a fixed-size crop so the value does not depend on distance.
    """
    sample = normalise(face, size=100, use_clahe=False)
    return float(cv2.Laplacian(sample, cv2.CV_64F).var())


def check(gray: np.ndarray, faces: list[Box], settings: QualitySettings = QualitySettings()) -> QualityResult:
    """Decide whether this frame is a usable enrolment image."""

    def result(code: str, **extra) -> QualityResult:
        return QualityResult(ok=code == "ok", code=code, message=MESSAGES[code], **extra)

    if not faces:
        return result("no_face")
    if len(faces) > 1:
        return result("multiple_faces")
    box = faces[0]
    if box.w < settings.min_face_px:
        return result("too_small", box=box)

    face = crop(gray, box, margin=0.0)
    light = float(face.mean())
    if light < settings.min_brightness:
        return result("too_dark", box=box, brightness=light)
    if light > settings.max_brightness:
        return result("too_bright", box=box, brightness=light)

    sharp = sharpness(face)
    if sharp < settings.min_sharpness:
        return result("too_blurry", box=box, sharpness=sharp, brightness=light)
    return result("ok", box=box, sharpness=sharp, brightness=light)
