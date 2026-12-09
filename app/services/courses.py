"""Courses and enrolments."""

from __future__ import annotations

from .. import validation
from ..extensions import db
from ..models import AcademicLevel, Course, Enrolment, Programme, Role, Student, StudentStatus, User, audit
from . import ServiceError


def active_lecturers() -> list[User]:
    return db.session.scalars(
        db.select(User).filter_by(role=Role.LECTURER, is_active=True).order_by(User.full_name)).all()


def _check_lecturer(lecturer_id: int) -> User:
    lecturer = db.session.get(User, lecturer_id)
    if lecturer is None or lecturer.role != Role.LECTURER or not lecturer.is_active:
        raise ServiceError("Choose an active lecturer.")
    return lecturer


def _clean_optional(value: str | None, limit: int) -> str | None:
    value = (value or "").strip()
    if len(value) > limit:
        raise ServiceError(f"Keep this under {limit} characters.")
    if any(ch in value for ch in "<>{}"):
        raise ServiceError("This contains characters that are not allowed.")
    return value or None


def save_course(*, actor: User, code: str, title: str, lecturer_id: int, programme: str | None = None,
                level: str | None = None, programme_id: int | None = None, level_id: int | None = None,
                course: Course | None = None, ip: str | None = None) -> Course:
    """Create a course (course=None) or update one. Raises ServiceError on bad input."""
    try:
        code = validation.course_code(code)
    except ValueError as exc:
        raise ServiceError(str(exc)) from exc
    title = (title or "").strip()
    if not 2 <= len(title) <= 160 or any(ch in title for ch in "<>{}"):
        raise ServiceError("Title must be 2 to 160 characters, without < > { }.")
    if course is not None and lecturer_id == course.lecturer_id:
        lecturer = course.lecturer  # keeping the current lecturer is always allowed
    else:
        lecturer = _check_lecturer(lecturer_id)
    clash = db.session.scalar(db.select(Course).filter_by(code=code))
    if clash is not None and clash is not course:
        raise ServiceError(f"Course {code} already exists.")

    creating = course is None
    if creating:
        course = Course(code=code, title=title, lecturer_id=lecturer.id, is_active=True)
        db.session.add(course)
    course.code, course.title, course.lecturer_id = code, title, lecturer.id
    course.programme = _clean_optional(programme, 120)
    course.level = _clean_optional(level, 20)
    if programme_id:
        if db.session.get(Programme, programme_id) is None:
            raise ServiceError("Choose a valid programme.")
        course.programme_id = programme_id
    else:
        course.programme_id = None
    if level_id:
        if db.session.get(AcademicLevel, level_id) is None:
            raise ServiceError("Choose a valid level.")
        course.level_id = level_id
    else:
        course.level_id = None
    db.session.flush()
    audit("course.created" if creating else "course.updated", user_id=actor.id, entity="course",
          entity_id=course.id, details={"code": code, "lecturer_id": lecturer.id}, ip_address=ip)
    db.session.commit()
    return course


def set_course_active(course: Course, active: bool, *, actor: User, ip: str | None = None) -> None:
    course.is_active = active
    audit("course.activated" if active else "course.deactivated", user_id=actor.id, entity="course",
          entity_id=course.id, ip_address=ip)
    db.session.commit()


def enrol(course: Course, index_numbers: list[str], *, actor: User, ip: str | None = None) -> tuple[list[str], list[str]]:
    """Enrol students by index number. Returns (enrolled, problems) with a plain message per problem."""
    enrolled, problems = [], []
    seen = set()
    for raw in index_numbers:
        if not raw.strip():
            continue
        try:
            number = validation.index_number(raw)
        except ValueError:
            problems.append(f"{raw.strip()[:30]}: not a valid index number")
            continue
        if number in seen:
            continue
        seen.add(number)
        student = db.session.scalar(db.select(Student).filter_by(index_number=number))
        if student is None:
            problems.append(f"{number}: no student with this index number")
        elif student.status != StudentStatus.ACTIVE:
            problems.append(f"{number}: student is inactive")
        elif db.session.get(Enrolment, (course.id, student.id)) is not None:
            problems.append(f"{number}: already enrolled")
        else:
            db.session.add(Enrolment(course_id=course.id, student_id=student.id))
            enrolled.append(number)
    if enrolled:
        audit("course.enrolled", user_id=actor.id, entity="course", entity_id=course.id,
              details={"count": len(enrolled)}, ip_address=ip)
    db.session.commit()
    return enrolled, problems


def unenrol(course: Course, student: Student, *, actor: User, ip: str | None = None) -> None:
    enrolment = db.session.get(Enrolment, (course.id, student.id))
    if enrolment is None:
        raise ServiceError("That student is not enrolled in this course.")
    db.session.delete(enrolment)
    audit("course.unenrolled", user_id=actor.id, entity="course", entity_id=course.id,
          details={"student_id": student.id}, ip_address=ip)
    db.session.commit()
