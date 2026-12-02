"""Students and consent (FR3, FR4)."""

from __future__ import annotations

from dataclasses import dataclass

from flask import current_app

from .. import validation
from ..extensions import db
from ..models import (Consent, ConsentStatus, FaceSample, RecognitionModel, Student, StudentStatus, User,
                      audit, utcnow)
from . import ServiceError, face_store


@dataclass
class StudentData:
    index_number: str
    full_name: str
    phone_number: str
    email: str | None = None
    programme: str | None = None
    class_group: str | None = None


def _clean(data: StudentData) -> StudentData:
    try:
        clean = StudentData(
            index_number=validation.index_number(data.index_number),
            full_name=validation.full_name(data.full_name),
            phone_number=validation.phone_number(data.phone_number),
            email=validation.email(data.email),
            programme=(data.programme or "").strip() or None,
            class_group=(data.class_group or "").strip() or None,
        )
    except ValueError as exc:
        raise ServiceError(str(exc)) from exc
    for value, limit, label in ((clean.programme, 120, "Programme"), (clean.class_group, 40, "Class group")):
        if value and (len(value) > limit or any(ch in value for ch in "<>{}")):
            raise ServiceError(f"{label} must be under {limit} characters, without < > {{ }}.")
    return clean


def save_student(data: StudentData, *, actor: User, student: Student | None = None,
                 ip: str | None = None) -> Student:
    """Register (student=None) or edit a student. Index number and phone number must be unique."""
    data = _clean(data)
    for column, value, label in ((Student.index_number, data.index_number, "index number"),
                                 (Student.phone_number, data.phone_number, "phone number")):
        clash = db.session.scalar(db.select(Student).where(column == value))
        if clash is not None and clash is not student:
            raise ServiceError(f"Another student ({clash.index_number}) already has this {label}.")

    creating = student is None
    if creating:
        student = Student(status=StudentStatus.ACTIVE)
        db.session.add(student)
    for field in ("index_number", "full_name", "phone_number", "email", "programme", "class_group"):
        setattr(student, field, getattr(data, field))
    db.session.flush()
    audit("student.registered" if creating else "student.updated", user_id=actor.id, entity="student",
          entity_id=student.id, ip_address=ip)
    db.session.commit()
    return student


def set_student_status(student: Student, status: StudentStatus, *, actor: User, ip: str | None = None) -> None:
    """Deactivate or reactivate. Students are never hard-deleted, so attendance history stays intact."""
    student.status = status
    audit(f"student.{'reactivated' if status == StudentStatus.ACTIVE else 'deactivated'}",
          user_id=actor.id, entity="student", entity_id=student.id, ip_address=ip)
    db.session.commit()


def record_consent(student: Student, *, actor: User, form_version: str, ip: str | None = None) -> Consent:
    """Record that the student signed the consent form. Capture is allowed only after this."""
    form_version = (form_version or "").strip()
    if not 1 <= len(form_version) <= 20 or any(ch in form_version for ch in "<>{}"):
        raise ServiceError("Enter the consent form version printed on the signed form (for example 1.0).")
    if student.status != StudentStatus.ACTIVE:
        raise ServiceError("Reactivate the student before recording consent.")
    if student.has_consent:
        raise ServiceError("Consent is already recorded for this student.")
    consent = Consent(student_id=student.id, status=ConsentStatus.GIVEN, form_version=form_version,
                      recorded_by=actor.id, recorded_at=utcnow())
    db.session.add(consent)
    db.session.flush()
    audit("consent.given", user_id=actor.id, entity="student", entity_id=student.id,
          details={"form_version": form_version}, ip_address=ip)
    db.session.commit()
    db.session.refresh(student)
    return consent


def withdraw_consent(student: Student, *, actor: User, ip: str | None = None) -> int:
    """Withdraw consent: delete every face image and sample record, in one transaction.

    The active recognition model may still contain this student, so it is reported as needing
    retraining (see model_needs_retraining). Returns the number of image files deleted.
    """
    if not student.has_consent:
        raise ServiceError("This student has no consent to withdraw.")
    latest = student.consents[-1]
    sample_count = db.session.scalar(
        db.select(db.func.count()).select_from(FaceSample).filter_by(student_id=student.id))
    try:
        db.session.execute(db.delete(FaceSample).where(FaceSample.student_id == student.id))
        db.session.add(Consent(student_id=student.id, status=ConsentStatus.WITHDRAWN,
                               form_version=latest.form_version, recorded_by=actor.id, recorded_at=utcnow()))
        audit("consent.withdrawn", user_id=actor.id, entity="student", entity_id=student.id,
              details={"samples_deleted": sample_count}, ip_address=ip)
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise
    # Files are removed only after the database change is saved, so a failed save never loses images
    # that the database still lists.
    files = face_store.delete_student_images(student.id)
    current_app.logger.info("Consent withdrawn for student %s: %s image files deleted", student.id, files)
    db.session.refresh(student)
    return files


def model_needs_retraining() -> bool:
    """True if the active model still contains a student who withdrew consent or was deactivated.

    Checked against the model's own label list, not by comparing times, so it is exact.
    """
    from .training import model_students

    model = db.session.scalar(db.select(RecognitionModel).filter_by(is_active=True))
    if model is None:
        return False
    in_model = model_students(model)
    if in_model is None:
        return False
    consenting = {str(st.id) for st in db.session.scalars(db.select(Student).filter_by(status=StudentStatus.ACTIVE))
                  if st.has_consent}
    return bool(in_model - consenting)


def sample_count(student: Student) -> int:
    return db.session.scalar(db.select(db.func.count()).select_from(FaceSample).filter_by(student_id=student.id))
