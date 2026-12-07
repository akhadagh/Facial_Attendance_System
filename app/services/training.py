"""Training the LBPH model from consenting students' enrolment images (FR6)."""

from __future__ import annotations

import secrets
from dataclasses import dataclass, field
from pathlib import Path

import cv2
from flask import current_app

from ..extensions import db
from ..models import (Consent, ConsentStatus, FaceSample, RecognitionModel, SampleSplit, Student, StudentStatus,
                      User, audit, utcnow)
from ..vision.preprocess import DEFAULT_SIZE, normalise
from ..vision.recogniser import LBPHParams, LBPHRecogniser
from . import ServiceError, face_store

PREPROCESSING = {"size": DEFAULT_SIZE, "clahe": True}


@dataclass
class TrainingPlan:
    included: list[tuple[Student, int]] = field(default_factory=list)   # (student, training images)
    too_few: list[tuple[Student, int]] = field(default_factory=list)

    @property
    def image_count(self) -> int:
        return sum(n for _, n in self.included)


def _consenting_active_students() -> list[Student]:
    newest = db.select(db.func.max(Consent.id)).group_by(Consent.student_id).scalar_subquery()
    return db.session.scalars(
        db.select(Student).join(Consent, Consent.student_id == Student.id)
        .where(Consent.id.in_(newest), Consent.status == ConsentStatus.GIVEN,
               Student.status == StudentStatus.ACTIVE).order_by(Student.index_number)).all()


def plan() -> TrainingPlan:
    """Who would be in a model trained now. Only enrolment (train) images count."""
    minimum = current_app.config["MIN_TRAINING_IMAGES"]
    counts = dict(db.session.execute(
        db.select(FaceSample.student_id, db.func.count()).where(FaceSample.split == SampleSplit.TRAIN)
        .group_by(FaceSample.student_id)).all())
    result = TrainingPlan()
    for student in _consenting_active_students():
        n = counts.get(student.id, 0)
        (result.included if n >= minimum else result.too_few).append((student, n))
    return result


def models_folder() -> Path:
    return Path(current_app.instance_path) / "models"


def train_and_activate(*, actor: User, ip: str | None = None) -> RecognitionModel:
    """Train a new model version, save it, and make it the only active model."""
    p = plan()
    if len(p.included) < 2:
        raise ServiceError(f"At least 2 students with {current_app.config['MIN_TRAINING_IMAGES']} or more "
                           "enrolment images are needed to train a model.")
    faces, labels = [], []
    for student, _ in p.included:
        for sample in db.session.scalars(db.select(FaceSample).filter_by(student_id=student.id,
                                                                         split=SampleSplit.TRAIN)):
            path = face_store.student_folder(student.id) / sample.file_name
            image = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
            if image is None:
                current_app.logger.warning("Face sample %s is missing on disk; skipped", sample.id)
                continue
            faces.append(normalise(image, size=PREPROCESSING["size"], use_clahe=PREPROCESSING["clahe"]))
            labels.append(str(student.id))  # labels are database ids, never names
    if len(set(labels)) < 2:
        raise ServiceError("The image files could not be read. Check the instance/face_data folder.")

    # The threshold belongs to one model version: distances change when the model changes, so a new
    # version starts without one and the admin chooses it from Validation images (services/calibration.py).
    params = LBPHParams()
    recogniser = LBPHRecogniser(params)
    recogniser.train(faces, labels)

    version = (db.session.scalar(db.select(db.func.max(RecognitionModel.version))) or 0) + 1
    file_name = f"lbph_v{version}_{secrets.token_hex(4)}.yml"
    folder = models_folder()
    folder.mkdir(parents=True, exist_ok=True)
    recogniser.save(folder / file_name)

    try:
        db.session.execute(db.update(RecognitionModel).values(is_active=False))
        model = RecognitionModel(
            version=version, file_name=file_name, trained_at=utcnow(), trained_by=actor.id,
            student_count=len(set(labels)), sample_count=len(faces), threshold=None, is_active=True,
            params={"lbph": params.__dict__, "preprocessing": PREPROCESSING})
        db.session.add(model)
        db.session.flush()
        audit("model.trained", user_id=actor.id, entity="recognition_model", entity_id=model.id,
              details={"version": version, "students": model.student_count, "images": model.sample_count},
              ip_address=ip)
        db.session.commit()
    except Exception:
        db.session.rollback()
        for path in (folder / file_name, (folder / file_name).with_suffix(".json")):
            path.unlink(missing_ok=True)
        raise
    purge_withdrawn_templates()
    return model


def model_students(model: RecognitionModel) -> set[str] | None:
    """The student ids a saved model was trained on, from its .json file (None if the file is gone)."""
    import json

    meta = (models_folder() / model.file_name).with_suffix(".json")
    try:
        return set(json.loads(meta.read_text())["labels"].values())
    except (OSError, ValueError, KeyError):
        return None


def purge_withdrawn_templates() -> int:
    """Delete old model files that still hold a student who no longer consents.

    A trained LBPH file keeps texture histograms of every face it learned, so after a withdrawal
    those files count as the student's biometric data too. The database row is kept for the
    history; the model simply can no longer be activated. Returns how many models were purged.
    """
    consenting = {str(s.id) for s in _consenting_active_students()}
    purged = 0
    for model in db.session.scalars(db.select(RecognitionModel).filter_by(is_active=False)):
        labels = model_students(model)
        if labels and labels - consenting:
            path = models_folder() / model.file_name
            path.unlink(missing_ok=True)
            path.with_suffix(".json").unlink(missing_ok=True)
            purged += 1
    if purged:
        current_app.logger.info("Deleted %s old model file(s) containing withdrawn or inactive students", purged)
    return purged


def model_file_exists(model: RecognitionModel) -> bool:
    return (models_folder() / model.file_name).is_file()


def activate(model: RecognitionModel, *, actor: User, ip: str | None = None) -> None:
    """Switch back to an earlier model version. Exactly one model stays active."""
    if not (models_folder() / model.file_name).is_file():
        raise ServiceError("The file for this model is missing, so it cannot be activated.")
    db.session.execute(db.update(RecognitionModel).values(is_active=False))
    model.is_active = True
    audit("model.activated", user_id=actor.id, entity="recognition_model", entity_id=model.id,
          details={"version": model.version}, ip_address=ip)
    db.session.commit()


def active_model() -> RecognitionModel | None:
    return db.session.scalar(db.select(RecognitionModel).filter_by(is_active=True))


def purge_all_biometrics(*, actor_id: int | None = None) -> dict[str, int]:
    """Retention (plan 10.2): delete every face image, face sample row and model file.

    Attendance records, sessions and model history rows are kept; models can no longer be used, and
    recognition needs new consent, capture and training. Not reversible.
    """
    import shutil

    images = db.session.scalar(db.select(db.func.count()).select_from(FaceSample)) or 0
    db.session.execute(db.delete(FaceSample))
    db.session.execute(db.update(RecognitionModel).values(is_active=False))
    face_root = Path(current_app.instance_path) / "face_data"
    shutil.rmtree(face_root, ignore_errors=True)
    face_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    model_files = 0
    folder = models_folder()
    if folder.is_dir():
        for path in folder.iterdir():
            if path.is_file():
                path.unlink()
                model_files += 1
    result = {"face_samples": images, "model_files": model_files}
    audit("biometrics.purged", user_id=actor_id, entity="face_data", details=result)
    db.session.commit()
    return result
