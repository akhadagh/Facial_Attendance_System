"""Choosing the recognition threshold from Validation images (plan section 4.5).

How it works, in plain words:

* Every Validation image is shown to the ACTIVE model, exactly as the camera would show it.
* If the person in the image is in the model, it is a GENUINE trial: we want it accepted as them.
* If the person is NOT in the model (someone captured only for validation), it is an IMPOSTOR
  trial: we want it rejected.
* For many possible thresholds we count what would have happened, and suggest the threshold that
  recognises the most genuine faces while accepting no impostor and confusing nobody.

Enrolment (train) images are never used here, because the model has already seen them, and Test
images are kept for the final report. The suggestion is only as good as the validation data, so
the page asks for images from another day and at least 5 people who are not enrolled (10 or more is better).
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

import cv2
from flask import current_app

from ..extensions import db
from ..models import FaceSample, RecognitionModel, SampleSplit, User, audit
from ..vision.metrics import Result, Trial, choose_threshold, sweep
from ..vision.preprocess import normalise
from ..vision.recogniser import LBPHRecogniser
from . import ServiceError, face_store, training

MIN_IMPOSTOR_PEOPLE = 5  # at least 5 strangers; 10 or more is better
TABLE_STEP = 5.0
MAX_THRESHOLD = 500.0


@dataclass
class Calibration:
    model: RecognitionModel
    trials: list[Trial] = field(default_factory=list)
    genuine_people: int = 0
    impostor_people: int = 0
    unreadable: int = 0
    table: list[Result] = field(default_factory=list)
    suggestion: Result | None = None

    @property
    def genuine(self) -> int:
        return sum(t.true_person is not None for t in self.trials)

    @property
    def impostor(self) -> int:
        return sum(t.true_person is None for t in self.trials)

    @property
    def problems(self) -> list[str]:
        """Reasons the data is not good enough to trust a suggestion yet."""
        out = []
        if self.genuine == 0:
            out.append("There are no Validation images of students who are in the active model. Capture "
                       "Validation images (another day) for enrolled students.")
        if self.impostor_people < MIN_IMPOSTOR_PEOPLE:
            out.append(f"Validation images of at least {MIN_IMPOSTOR_PEOPLE} people who are NOT in the model are "
                       f"needed (10 or more is better; found {self.impostor_people}). Without them nobody can "
                       "tell how easily a stranger would be accepted.")
        return out


def effective_threshold(model: RecognitionModel | None) -> tuple[float | None, str]:
    """The threshold sessions will use, and where it comes from.

    A value in .env wins (useful for experiments); otherwise the value saved on the active model.
    """
    configured = current_app.config.get("RECOGNITION_THRESHOLD")
    if configured is not None:
        return configured, ".env (RECOGNITION_THRESHOLD)"
    if model is not None and model.threshold is not None:
        return model.threshold, f"model version {model.version}"
    return None, "not set"


def _thresholds(trials: list[Trial]) -> tuple[list[float], list[float]]:
    """Fine candidates (every observed distance) and a readable table (every 5 units)."""
    distances = sorted({math.ceil(t.distance * 100) / 100 for t in trials})
    fine = distances
    top = min(MAX_THRESHOLD, math.ceil((distances[-1] if distances else 0) / TABLE_STEP) * TABLE_STEP + TABLE_STEP)
    table = [TABLE_STEP * i for i in range(1, int(top / TABLE_STEP) + 1)]
    return fine, table


def _suggest(trials: list[Trial], fine: list[float]) -> Result | None:
    """The best threshold, moved halfway towards the first distance that would let a mistake in.

    choose_threshold gives the smallest threshold with the best safe recall; that sits right on a
    genuine face's distance. Moving halfway to the next unsafe distance keeps the same results on
    this data but leaves a safety margin on both sides for new lighting and new days.
    """
    results = sweep(trials, fine)
    best = choose_threshold(results)
    if best is None:
        return None
    unsafe = [r.threshold for r in results
              if r.threshold > best.threshold and ((r.far or 0) > 0 or (r.misid_rate or 0) > 0)]
    if not unsafe:
        return best
    middle = math.floor((best.threshold + min(unsafe)) / 2 * 10) / 10
    return sweep(trials, [max(middle, best.threshold)])[0]


@dataclass
class TrialSet:
    trials: list[Trial] = field(default_factory=list)
    genuine_people: int = 0
    impostor_people: int = 0
    unreadable: int = 0
    seconds: list[float] = field(default_factory=list)  # time to recognise each face


def collect_trials(model: RecognitionModel, split: SampleSplit) -> TrialSet:
    """Show every image of one split to the model, exactly as the camera would. Train images never count."""
    if split == SampleSplit.TRAIN:
        raise ValueError("Enrolment images were used for training and cannot measure the model.")
    recogniser = LBPHRecogniser.load(training.models_folder() / model.file_name)
    in_model = set(recogniser.people)
    consenting = {str(s.id) for s in training._consenting_active_students()}
    out = TrialSet()
    genuine_people, impostor_people = set(), set()
    size, clahe = training.PREPROCESSING["size"], training.PREPROCESSING["clahe"]
    samples = db.session.scalars(db.select(FaceSample).filter_by(split=split).order_by(FaceSample.id)).all()
    for sample in samples:
        sid = str(sample.student_id)
        if sid not in consenting:  # withdrawn or inactive: their images are not used at all
            continue
        image = cv2.imread(str(face_store.student_folder(sample.student_id) / sample.file_name), cv2.IMREAD_GRAYSCALE)
        if image is None:
            out.unreadable += 1
            continue
        started = time.perf_counter()
        prediction = recogniser.predict(normalise(image, size=size, use_clahe=clahe))
        out.seconds.append(time.perf_counter() - started)
        true_person = sid if sid in in_model else None
        (genuine_people if true_person else impostor_people).add(sid)
        out.trials.append(Trial(true_person, prediction.person, prediction.distance))
    out.genuine_people, out.impostor_people = len(genuine_people), len(impostor_people)
    return out


def calibrate(model: RecognitionModel | None = None) -> Calibration:
    model = model or training.active_model()
    if model is None or not training.model_file_exists(model):
        raise ServiceError("There is no active model to calibrate. Train one first.")
    found = collect_trials(model, SampleSplit.VALIDATION)
    result = Calibration(model=model, trials=found.trials, genuine_people=found.genuine_people,
                         impostor_people=found.impostor_people, unreadable=found.unreadable)
    if result.trials:
        fine, table = _thresholds(result.trials)
        result.table = sweep(result.trials, table)
        if not result.problems:
            result.suggestion = _suggest(result.trials, fine)
    return result


def save_threshold(model: RecognitionModel, value: float, *, actor: User, calibration: Calibration | None = None,
                   ip: str | None = None) -> None:
    if not model.is_active:
        raise ServiceError("Only the active model's threshold can be changed.")
    if not (0 < value <= MAX_THRESHOLD):
        raise ServiceError(f"The threshold must be above 0 and at most {MAX_THRESHOLD:.0f}.")
    details = {"version": model.version, "old": model.threshold, "new": round(value, 2)}
    if calibration is not None:
        details.update(genuine_images=calibration.genuine, impostor_images=calibration.impostor,
                       impostor_people=calibration.impostor_people)
    model.threshold = round(value, 2)
    audit("model.threshold_set", user_id=actor.id, entity="recognition_model", entity_id=model.id,
          details=details, ip_address=ip)
    db.session.commit()
