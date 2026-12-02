"""Where Stage 2 experiment images are kept, and how they are split.

Layout (inside the private instance/ folder, never committed to Git):

    instance/face_data/spike/<person>/<batch>/<number>.png

<person> is a code such as p01, not a real name. <batch> is one capture
session, for example b1 (day 1, room light) or b2 (day 2, window light).

Images are split BY BATCH, never at random: frames from one burst are almost
identical, so a random split would make the results look far better than reality.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

NAME = re.compile(r"^[A-Za-z0-9_-]{1,32}$")


@dataclass(frozen=True)
class Sample:
    person: str
    batch: str
    path: Path

    def load(self) -> np.ndarray:
        image = cv2.imread(str(self.path), cv2.IMREAD_GRAYSCALE)
        if image is None:
            raise OSError(f"Could not read image {self.path}")
        return image


def check_name(kind: str, value: str) -> str:
    if not NAME.match(value):
        raise ValueError(f"{kind} must be 1 to 32 letters, digits, - or _ (got {value!r})")
    return value


def save(root: Path, person: str, batch: str, face: np.ndarray) -> Path:
    """Store one face crop as the next numbered PNG in its person/batch folder."""
    folder = Path(root) / check_name("person", person) / check_name("batch", batch)
    folder.mkdir(parents=True, exist_ok=True)
    number = len(list(folder.glob("*.png"))) + 1
    path = folder / f"{number:03d}.png"
    if not cv2.imwrite(str(path), face):
        raise OSError(f"Could not write {path}")
    return path


def scan(root: Path) -> list[Sample]:
    """List every stored image."""
    root = Path(root)
    if not root.exists():
        return []
    return [
        Sample(path.parent.parent.name, path.parent.name, path)
        for path in sorted(root.glob("*/*/*.png"))
    ]


@dataclass
class Split:
    train: list[Sample]
    test_genuine: list[Sample]    # enrolled people, from batches not used for training
    test_impostor: list[Sample]   # people who were never trained (should be rejected)


def split(samples: list[Sample], train_batches: set[str], test_batches: set[str]) -> Split:
    if train_batches & test_batches:
        raise ValueError("A batch cannot be used for both training and testing")
    train = [s for s in samples if s.batch in train_batches]
    enrolled = {s.person for s in train}
    tests = [s for s in samples if s.batch in test_batches]
    return Split(
        train=train,
        test_genuine=[s for s in tests if s.person in enrolled],
        test_impostor=[s for s in tests if s.person not in enrolled],
    )
