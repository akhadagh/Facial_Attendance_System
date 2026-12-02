"""Face recognition with LBPH (Local Binary Patterns Histograms).

LBPH turns each face into a set of texture histograms. To recognise a face it
finds the closest stored face and returns that person's label and a DISTANCE.

* Lower distance = more similar.
* The distance is NOT a probability or a percentage, and must never be shown as one.
* A face is only accepted when its distance is at or below a threshold that is
  chosen from validation experiments (see metrics.py), never guessed.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import cv2
import numpy as np

UNKNOWN = None


@dataclass(frozen=True)
class Prediction:
    person: str | None   # the nearest person, even if rejected
    distance: float
    accepted: bool

    @property
    def identity(self) -> str | None:
        """The person if accepted, otherwise None (unknown)."""
        return self.person if self.accepted else UNKNOWN


@dataclass(frozen=True)
class LBPHParams:
    radius: int = 1
    neighbors: int = 8
    grid_x: int = 8
    grid_y: int = 8


class LBPHRecogniser:
    def __init__(self, params: LBPHParams = LBPHParams(), threshold: float | None = None) -> None:
        if not hasattr(cv2, "face"):
            raise RuntimeError("cv2.face is missing: install opencv-contrib-python-headless")
        self.params = params
        self.threshold = threshold
        self._model = cv2.face.LBPHFaceRecognizer_create(
            radius=params.radius, neighbors=params.neighbors, grid_x=params.grid_x, grid_y=params.grid_y
        )
        self._labels: dict[int, str] = {}
        self.trained = False

    def train(self, faces: Sequence[np.ndarray], people: Sequence[str]) -> None:
        """Train from preprocessed face images and the person each one belongs to."""
        if len(faces) != len(people):
            raise ValueError("faces and people must be the same length")
        if len(set(people)) < 1 or not faces:
            raise ValueError("Need at least one face to train")
        names = sorted(set(people))
        to_int = {name: i for i, name in enumerate(names)}
        self._labels = {i: name for name, i in to_int.items()}
        self._model.train(list(faces), np.array([to_int[p] for p in people], dtype=np.int32))
        self.trained = True

    def predict(self, face: np.ndarray) -> Prediction:
        if not self.trained:
            raise RuntimeError("The recogniser has not been trained")
        label, distance = self._model.predict(face)
        person = self._labels.get(int(label))
        accepted = self.threshold is not None and person is not None and distance <= self.threshold
        return Prediction(person=person, distance=float(distance), accepted=accepted)

    @property
    def people(self) -> list[str]:
        return sorted(self._labels.values())

    def save(self, model_path: str | Path) -> None:
        """Save the model (.yml) and a small .json beside it with labels and settings."""
        model_path = Path(model_path)
        model_path.parent.mkdir(parents=True, exist_ok=True)
        self._model.write(str(model_path))
        meta = {
            "labels": {str(k): v for k, v in self._labels.items()},
            "threshold": self.threshold,
            "params": self.params.__dict__,
        }
        model_path.with_suffix(".json").write_text(json.dumps(meta, indent=2))

    @classmethod
    def load(cls, model_path: str | Path) -> "LBPHRecogniser":
        model_path = Path(model_path)
        meta = json.loads(model_path.with_suffix(".json").read_text())
        instance = cls(LBPHParams(**meta["params"]), threshold=meta["threshold"])
        instance._model.read(str(model_path))
        instance._labels = {int(k): v for k, v in meta["labels"].items()}
        instance.trained = True
        return instance
