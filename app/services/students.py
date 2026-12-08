"""Students and consent (FR3, FR4)."""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field

from flask import current_app

from .. import validation
from ..extensions import db
from ..models import (AcademicLevel, ClassGroup, Consent, ConsentStatus, FaceSample, Programme, RecognitionModel,
                      Student, StudentStatus, User, audit, utcnow)
from . import ServiceError, face_store


@dataclass
class StudentData:
    index_number: str
    full_name: str
    phone_number: str
    email: str | None = None
    programme: str | None = None
    class_group: str | None = None
    programme_id: int | None = None
    level_id: int | None = None
    class_group_id: int | None = None
    level_raw: str | None = None


def _clean(data: StudentData) -> StudentData:
    try:
        clean = StudentData(
            index_number=validation.index_number(data.index_number),
            full_name=validation.full_name(data.full_name),
            phone_number=validation.phone_number(data.phone_number),
            email=validation.email(data.email),
            programme=(data.programme or "").strip() or None,
            class_group=(data.class_group or "").strip() or None,
            programme_id=data.programme_id or None,
            level_id=data.level_id or None,
            class_group_id=data.class_group_id or None,
        )
    except ValueError as exc:
        raise ServiceError(str(exc)) from exc
    for value, limit, label in ((clean.programme, 120, "Programme"), (clean.class_group, 40, "Class group")):
        if value and (len(value) > limit or any(ch in value for ch in "<>{}")):
            raise ServiceError(f"{label} must be under {limit} characters, without < > {{ }}.")
    return clean


CSV_COLUMNS = ("index_number", "full_name", "phone_number", "email", "programme", "level", "class_group")


def _safe_csv(value) -> str:
    """Stop a cell that begins with a formula character from being executed by a spreadsheet."""
    text = "" if value is None else str(value)
    return "'" + text if text.startswith(("=", "+", "-", "@")) else text


@dataclass
class ImportResult:
    imported: int = 0
    errors: list[str] = field(default_factory=list)


def export_csv() -> str:
    """Administrator export. Biometric images and templates are never included."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow([*CSV_COLUMNS, "status", "consent"])
    rows = db.session.scalars(db.select(Student).order_by(Student.index_number)).all()
    for student in rows:
        writer.writerow([_safe_csv(value) for value in (
            student.index_number, student.full_name, student.phone_number, student.email or "",
            student.programme_name or "", student.level_ref.name if student.level_ref else "",
            student.class_group_name or "", student.status.value,
            "given" if student.has_consent else (student.current_consent.value if student.current_consent else "not recorded"),
        )])
    return out.getvalue()


def _resolve_import(data: StudentData) -> StudentData:
    """Resolve optional programme/level/class names and validate the whole row before writing."""
    programmes = {p.name.casefold(): p for p in db.session.scalars(db.select(Programme)).all()}
    levels = {}
    for level in db.session.scalars(db.select(AcademicLevel)).all():
        levels[level.name.casefold()] = level
        levels[str(level.number)] = level
    groups = {g.name.casefold(): g for g in db.session.scalars(db.select(ClassGroup)).all()}

    if data.programme:
        programme = programmes.get(data.programme.casefold())
        if programme is None:
            raise ServiceError(f"Programme '{data.programme}' was not found.")
        data.programme_id = programme.id
        data.programme = programme.name
    if data.class_group:
        group = groups.get(data.class_group.casefold())
        if group is None:
            raise ServiceError(f"Class group '{data.class_group}' was not found.")
        data.class_group_id = group.id
        data.class_group = group.name
        data.programme_id = data.programme_id or group.programme_id
    if data.level_raw:
        level = levels.get(data.level_raw.casefold()) or levels.get(data.level_raw)
        if level is None:
            raise ServiceError(f"Level '{data.level_raw}' was not found.")
        data.level_id = level.id
    return _clean(data)


def import_csv(text: str, *, actor: User, ip: str | None = None) -> ImportResult:
    """Import a CSV all-or-nothing after validating every row. Stops before writing on any error."""
    reader = csv.DictReader(io.StringIO(text))
    headers = {(name or "").strip().lower() for name in (reader.fieldnames or [])}
    missing = {"index_number", "full_name", "phone_number"} - headers
    if missing:
        return ImportResult(errors=[f"Missing required column(s): {', '.join(sorted(missing))}."])
    result = ImportResult()
    staged: list[StudentData] = []
    seen_index: set[str] = set()
    seen_phone: set[str] = set()
    for line_no, row in enumerate(reader, start=2):
        values = {(key or "").strip().lower(): (value or "").strip().lstrip("'") for key, value in row.items()}
        if not any(values.values()):
            continue
        data = StudentData(
            index_number=values.get("index_number", ""), full_name=values.get("full_name", ""),
            phone_number=values.get("phone_number", ""), email=values.get("email", ""),
            programme=values.get("programme", ""), class_group=values.get("class_group", ""))
        data.level_raw = values.get("level", "")
        try:
            if not data.index_number:
                raise ServiceError("Index number is required.")
            if not data.full_name:
                raise ServiceError("Full name is required.")
            if not data.phone_number:
                raise ServiceError("Phone number is required.")
            clean = _resolve_import(data)
        except ServiceError as exc:
            result.errors.append(f"Line {line_no}: {exc}")
            continue
        if clean.index_number in seen_index:
            result.errors.append(f"Line {line_no}: index number {clean.index_number} is repeated in this file.")
            continue
        if clean.phone_number in seen_phone:
            result.errors.append(f"Line {line_no}: phone number for {clean.index_number} is repeated in this file.")
            continue
        if db.session.scalar(db.select(Student).where(Student.index_number == clean.index_number)) is not None:
            result.errors.append(f"Line {line_no}: index number {clean.index_number} is already registered.")
            continue
        if db.session.scalar(db.select(Student).where(Student.phone_number == clean.phone_number)) is not None:
            result.errors.append(f"Line {line_no}: phone number for {clean.index_number} is already registered.")
            continue
        seen_index.add(clean.index_number)
        seen_phone.add(clean.phone_number)
        staged.append(clean)
    if result.errors:
        return result
    if not staged:
        result.errors.append("The file did not contain any student rows.")
        return result
    for data in staged:
        save_student(data, actor=actor, ip=ip)
    result.imported = len(staged)
    return result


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
    if data.programme_id and db.session.get(Programme, data.programme_id) is None:
        raise ServiceError("Choose a valid programme.")
    if data.level_id and db.session.get(AcademicLevel, data.level_id) is None:
        raise ServiceError("Choose a valid level.")
    if data.class_group_id and db.session.get(ClassGroup, data.class_group_id) is None:
        raise ServiceError("Choose a valid class group.")
    student.programme_id = data.programme_id
    student.level_id = data.level_id
    student.class_group_id = data.class_group_id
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
