"""Capturing face images for a student (FR5) and managing the stored images."""

from __future__ import annotations

import secrets
from datetime import datetime

import cv2
from flask import current_app

from ..extensions import db
from ..models import FaceSample, SampleSplit, Student, StudentStatus, User, audit, utcnow
from ..vision.detector import FaceDetector, detector_from_config
from ..vision.enrolment import EnrolmentCapture
from ..vision.quality import QualitySettings
from ..workers.camera_worker import CameraBusy, JobInfo, get_worker
from . import ServiceError, face_store

PURPOSES = {
    SampleSplit.TRAIN: "Enrolment (used to train the model)",
    SampleSplit.VALIDATION: "Validation (another day; used only to choose the threshold)",
    SampleSplit.TEST: "Test (used once, for the final report)",
}


def check_can_capture(student: Student) -> None:
    if student.status != StudentStatus.ACTIVE:
        raise ServiceError("This student is inactive. Reactivate them first.")
    if not student.has_consent:
        raise ServiceError("Record the student's signed consent before capturing their face.")


def new_batch_name(student: Student, now: datetime | None = None) -> str:
    """Batch names look like 20261202-1: the date and a counter for that day."""
    day = (now or utcnow()).strftime("%Y%m%d")
    used = db.session.scalars(db.select(FaceSample.capture_batch).distinct()
                              .where(FaceSample.student_id == student.id,
                                     FaceSample.capture_batch.like(f"{day}-%"))).all()
    numbers = [int(b.split("-", 1)[1]) for b in used if b.split("-", 1)[1].isdigit()]
    return f"{day}-{max(numbers, default=0) + 1}"


def save_sample(student_id: int, batch: str, split: SampleSplit, user_id: int, face, result) -> FaceSample:
    """Write one face image to the private folder and record it. Called by the camera worker thread."""
    student = db.session.get(Student, student_id)
    if student is None or not student.has_consent:
        raise ServiceError("Consent is no longer recorded for this student. Capture stopped.")
    folder = face_store.student_folder(student_id)
    folder.mkdir(parents=True, exist_ok=True)
    try:
        folder.chmod(0o700)
    except PermissionError:
        pass
    name = secrets.token_hex(16) + ".png"  # random name: no personal data in file names
    if not cv2.imwrite(str(folder / name), face):
        raise ServiceError("Could not save the image. Check free disk space.")
    sample = FaceSample(student_id=student_id, file_name=name, capture_batch=batch, split=split,
                        sharpness=result.sharpness, brightness=result.brightness, captured_by=user_id)
    db.session.add(sample)
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        (folder / name).unlink(missing_ok=True)
        raise
    return sample


def start_capture(student: Student, *, actor: User, split: SampleSplit = SampleSplit.TRAIN,
                  ip: str | None = None) -> str:
    """Start the camera and the guided capture for one student. Returns the batch name."""
    check_can_capture(student)
    app = current_app._get_current_object()
    worker = get_worker(app)
    batch = new_batch_name(student)
    student_id, user_id = student.id, actor.id
    detector = detector_from_config(app.config)

    def on_accept(face, result):
        save_sample(student_id, batch, split, user_id, face, result)

    min_px = app.config["ENROLMENT_MIN_FACE_PX"] if split == SampleSplit.TRAIN else app.config["EVAL_MIN_FACE_PX"]
    job = EnrolmentCapture(detector.detect, on_accept, target=app.config["ENROLMENT_IMAGES"],
                           settings=QualitySettings(min_face_px=min_px))

    def in_app_context(run):
        with app.app_context():
            try:
                run()
            finally:
                db.session.remove()

    try:
        worker.start(job, JobInfo("capture", student_id, user_id), wrap=in_app_context)
    except CameraBusy as exc:
        raise ServiceError(str(exc)) from exc
    audit("capture.started", user_id=user_id, entity="student", entity_id=student_id,
          details={"batch": batch, "split": split.value}, ip_address=ip)
    db.session.commit()
    return batch


def capture_status(student_id: int) -> dict:
    worker = get_worker(current_app)
    if worker.info is None or worker.info.kind != "capture" or worker.info.owner != student_id:
        return {"state": "idle"}
    data = worker.job.status.as_dict()
    if worker.error:
        data["error"] = worker.error
    return data


def stop_capture(student_id: int, *, actor: User, ip: str | None = None) -> None:
    worker = get_worker(current_app)
    if worker.info is not None and worker.info.owner == student_id and worker.busy:
        worker.stop()
        audit("capture.stopped", user_id=actor.id, entity="student", entity_id=student_id, ip_address=ip)
        db.session.commit()


def samples_for(student: Student) -> list[FaceSample]:
    return db.session.scalars(db.select(FaceSample).filter_by(student_id=student.id)
                              .order_by(FaceSample.capture_batch, FaceSample.id)).all()


def image_path(sample: FaceSample):
    path = face_store.student_folder(sample.student_id) / sample.file_name
    return path if path.is_file() else None


def delete_sample(sample: FaceSample, *, actor: User, ip: str | None = None) -> None:
    path = face_store.student_folder(sample.student_id) / sample.file_name
    student_id, sample_id = sample.student_id, sample.id
    db.session.delete(sample)
    audit("face_sample.deleted", user_id=actor.id, entity="student", entity_id=student_id,
          details={"sample_id": sample_id}, ip_address=ip)
    db.session.commit()
    path.unlink(missing_ok=True)
