"""Turning a detected face into the fixed-format image LBPH expects.

The SAME functions are used for training and for recognition. If the two ever
differed, distances would become meaningless.
"""

from __future__ import annotations

import cv2
import numpy as np

from .detector import Box

DEFAULT_SIZE = 100  # proposal value; compared with 120 in the Stage 2 experiments
STORE_SIZE = 200    # enrolment crops are stored larger, so other sizes can be tested later

_clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))


def to_gray(frame: np.ndarray) -> np.ndarray:
    """Colour camera frame -> grayscale. Already-gray images are returned unchanged."""
    if frame.ndim == 2:
        return frame
    return cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)


def crop(gray: np.ndarray, box: Box, margin: float = 0.1) -> np.ndarray:
    """Cut the face out with a small margin, kept inside the image edges."""
    pad_w, pad_h = int(box.w * margin), int(box.h * margin)
    height, width = gray.shape[:2]
    x0, y0 = max(0, box.x - pad_w), max(0, box.y - pad_h)
    x1, y1 = min(width, box.x + box.w + pad_w), min(height, box.y + box.h + pad_h)
    return gray[y0:y1, x0:x1]


def normalise(face: np.ndarray, size: int = DEFAULT_SIZE, use_clahe: bool = True) -> np.ndarray:
    """Resize to size x size and even out lighting with CLAHE (local contrast equalisation)."""
    if face.size == 0:
        raise ValueError("Empty face image")
    face = to_gray(face)
    interpolation = cv2.INTER_AREA if face.shape[0] > size else cv2.INTER_LINEAR
    resized = cv2.resize(face, (size, size), interpolation=interpolation)
    return _clahe.apply(resized) if use_clahe else resized


def prepare(gray: np.ndarray, box: Box, size: int = DEFAULT_SIZE, use_clahe: bool = True) -> np.ndarray:
    """Crop + normalise in one step: the input to LBPH."""
    return normalise(crop(gray, box), size=size, use_clahe=use_clahe)
