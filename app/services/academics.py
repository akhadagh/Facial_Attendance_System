"""Academic structure, search and cascade rules.

All writes go through this module so validation, permission checks and audit rows are
applied consistently. Reads used by the pages are grouped here too, which keeps the
blueprint thin. Nothing here stores student face images or biometric templates.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import func, or_
from sqlalchemy.orm import aliased

from .. import validation
from ..extensions import db
from ..models import (AcademicLevel, AcademicYear, ClassGroup, Classroom, Course, CourseOffering, Department,
                      Enrolment, Faculty, LecturerCourseAllocation, LecturerProfile, Programme, Role, Semester,
                      Student, StudentStatus, User, audit)
from . import ServiceError

ACADEMIC_SOURCE = "KTU Department of Computer Science, Faculty of Applied Science and Technology"

# The order used by the cascading filter: each level is narrowed by the ones before it.
CASCADE_ORDER = ("faculty", "department", "programme", "level", "academic_year", "semester", "course",
                 "lecturer", "class_group")


# --------------------------------------------------------------------------- helpers

def _clean_text(value: str | None, label: str, limit: int, *, required: bool = False) -> str | None:
    text = " ".join((value or "").split())
    if not text:
        if required:
            raise ServiceError(f"{label} is required.")
        return None
    if len(text) > limit:
        raise ServiceError(f"{label} must be {limit} characters or fewer.")
    if any(ch in text for ch in "<>{}"):
        raise ServiceError(f"{label} contains characters that are not allowed.")
    return text


def _clean_code(value: str | None, label: str, limit: int = 20) -> str:
    text = " ".join((value or "").split()).upper()
    if not 1 <= len(text) <= limit:
        raise ServiceError(f"{label} must be 1 to {limit} characters.")
    if not all(ch.isalnum() or ch in "-_/ " for ch in text):
        raise ServiceError(f"{label} may contain letters, digits, spaces, - , _ and / only.")
    return text


def _get(model, row_id: int | None, label: str):
    row = db.session.get(model, row_id) if row_id else None
    if row is None:
        raise ServiceError(f"Choose a valid {label}.")
    return row


def _duplicate(model, *conditions, current=None) -> bool:
    row = db.session.scalar(db.select(model).where(*conditions))
    return row is not None and row is not current


def _audit(action: str, actor: User, entity: str, row, ip: str | None, details: dict | None = None) -> None:
    audit(action, user_id=actor.id if actor else None, entity=entity, entity_id=getattr(row, "id", None),
          details=details, ip_address=ip)


# --------------------------------------------------------------------------- reference data

def save_faculty(*, actor: User, name: str, code: str, faculty: Faculty | None = None,
                 ip: str | None = None) -> Faculty:
    name = _clean_text(name, "Faculty name", 160, required=True)
    code = _clean_code(code, "Faculty code")
    if _duplicate(Faculty, or_(Faculty.name == name, Faculty.code == code), current=faculty):
        raise ServiceError("A faculty with that name or code already exists.")
    creating = faculty is None
    if creating:
        faculty = Faculty(is_active=True)
        db.session.add(faculty)
    faculty.name, faculty.code = name, code
    db.session.flush()
    _audit("academic.faculty_created" if creating else "academic.faculty_updated", actor, "faculty", faculty, ip)
    db.session.commit()
    return faculty


def save_department(*, actor: User, name: str, code: str, faculty_id: int, department: Department | None = None,
                    ip: str | None = None) -> Department:
    name = _clean_text(name, "Department name", 160, required=True)
    code = _clean_code(code, "Department code")
    faculty = _get(Faculty, faculty_id, "faculty")
    if _duplicate(Department, or_(Department.name == name, Department.code == code), current=department):
        raise ServiceError("A department with that name or code already exists.")
    creating = department is None
    if creating:
        department = Department(is_active=True)
        db.session.add(department)
    department.name, department.code, department.faculty_id = name, code, faculty.id
    db.session.flush()
    _audit("academic.department_created" if creating else "academic.department_updated", actor, "department",
           department, ip)
    db.session.commit()
    return department


def save_programme(*, actor: User, name: str, department_id: int, award: str | None = None,
                   programme_type: str | None = None, duration_years: int | None = None,
                   description: str | None = None, verification_note: str | None = None,
                   is_verified: bool = True, source: str | None = ACADEMIC_SOURCE,
                   programme: Programme | None = None, ip: str | None = None) -> Programme:
    name = _clean_text(name, "Programme name", 160, required=True)
    department = _get(Department, department_id, "department")
    award = _clean_text(award, "Award", 40)
    programme_type = _clean_text(programme_type, "Programme type", 40)
    description = _clean_text(description, "Description", 2000)
    verification_note = _clean_text(verification_note, "Verification note", 255)
    if duration_years in ("", None):
        duration_years = None
    else:
        try:
            duration_years = int(duration_years)
        except (TypeError, ValueError):
            raise ServiceError("Duration must be a whole number of years.") from None
        if not 1 <= duration_years <= 10:
            raise ServiceError("Duration must be between 1 and 10 years.")
    if _duplicate(Programme, Programme.name == name, current=programme):
        raise ServiceError("A programme with that name already exists.")
    creating = programme is None
    if creating:
        programme = Programme(is_active=True)
        db.session.add(programme)
    programme.name, programme.department_id = name, department.id
    programme.award = award
    programme.programme_type = programme_type
    programme.duration_years = duration_years
    programme.description = description
    programme.verification_note = verification_note
    programme.is_verified = bool(is_verified)
    programme.source = _clean_text(source, "Source", 160)
    db.session.flush()
    _audit("academic.programme_created" if creating else "academic.programme_updated", actor, "programme",
           programme, ip)
    db.session.commit()
    return programme


def save_level(*, actor: User, number: int, name: str | None = None, level: AcademicLevel | None = None,
               ip: str | None = None) -> AcademicLevel:
    try:
        number = int(number)
    except (TypeError, ValueError):
        raise ServiceError("Level number must be a whole number.") from None
    if not 1 <= number <= 900:
        raise ServiceError("Level number must be between 1 and 900.")
    label = _clean_text(name, "Level name", 40) or f"Level {number}"
    if _duplicate(AcademicLevel, or_(AcademicLevel.number == number, AcademicLevel.name == label), current=level):
        raise ServiceError("That level already exists.")
    creating = level is None
    if creating:
        level = AcademicLevel(is_active=True)
        db.session.add(level)
    level.number, level.name = number, label
    db.session.flush()
    _audit("academic.level_created" if creating else "academic.level_updated", actor, "academic_level", level, ip)
    db.session.commit()
    return level


def save_academic_year(*, actor: User, name: str, start_date: date | None = None, end_date: date | None = None,
                       is_current: bool = False, year: AcademicYear | None = None,
                       ip: str | None = None) -> AcademicYear:
    name = _clean_text(name, "Academic year", 20, required=True)
    if start_date and end_date and end_date < start_date:
        raise ServiceError("The academic year end date is before the start date.")
    if _duplicate(AcademicYear, AcademicYear.name == name, current=year):
        raise ServiceError("That academic year already exists.")
    creating = year is None
    if creating:
        year = AcademicYear(is_active=True)
        db.session.add(year)
    year.name, year.start_date, year.end_date = name, start_date, end_date
    if is_current:
        db.session.execute(db.update(AcademicYear).values(is_current=False))
    year.is_current = bool(is_current)
    db.session.flush()
    _audit("academic.year_created" if creating else "academic.year_updated", actor, "academic_year", year, ip)
    db.session.commit()
    return year


def save_semester(*, actor: User, academic_year_id: int, number: int, name: str | None = None,
                  start_date: date | None = None, end_date: date | None = None, is_current: bool = False,
                  semester: Semester | None = None, ip: str | None = None) -> Semester:
    year = _get(AcademicYear, academic_year_id, "academic year")
    try:
        number = int(number)
    except (TypeError, ValueError):
        raise ServiceError("Semester number must be 1 or 2.") from None
    if number not in (1, 2):
        raise ServiceError("Semester number must be 1 or 2.")
    label = _clean_text(name, "Semester name", 40) or f"Semester {number}"
    if start_date and end_date and end_date < start_date:
        raise ServiceError("The semester end date is before the start date.")
    if _duplicate(Semester, Semester.academic_year_id == year.id, Semester.number == number, current=semester):
        raise ServiceError("That semester already exists in this academic year.")
    creating = semester is None
    if creating:
        semester = Semester(is_active=True)
        db.session.add(semester)
    semester.academic_year_id, semester.number, semester.name = year.id, number, label
    semester.start_date, semester.end_date = start_date, end_date
    if is_current:
        db.session.execute(db.update(Semester).values(is_current=False))
    semester.is_current = bool(is_current)
    db.session.flush()
    _audit("academic.semester_created" if creating else "academic.semester_updated", actor, "semester", semester,
           ip)
    db.session.commit()
    return semester


def save_class_group(*, actor: User, programme_id: int, level_id: int, name: str | None = None,
                     group: ClassGroup | None = None, ip: str | None = None) -> ClassGroup:
    programme = _get(Programme, programme_id, "programme")
    level = _get(AcademicLevel, level_id, "level")
    label = _clean_text(name, "Class group name", 80) or f"{programme.name} {level.name}"
    if _duplicate(ClassGroup, ClassGroup.programme_id == programme.id, ClassGroup.level_id == level.id,
                  ClassGroup.name == label, current=group):
        raise ServiceError("That class group already exists.")
    creating = group is None
    if creating:
        group = ClassGroup(is_active=True)
        db.session.add(group)
    group.programme_id, group.level_id, group.name = programme.id, level.id, label
    db.session.flush()
    _audit("academic.class_group_created" if creating else "academic.class_group_updated", actor, "class_group",
           group, ip)
    db.session.commit()
    return group


def save_classroom(*, actor: User, name: str, building: str | None = None, capacity: int | None = None,
                   classroom: Classroom | None = None, ip: str | None = None) -> Classroom:
    name = _clean_text(name, "Classroom", 80, required=True)
    building = _clean_text(building, "Building", 120)
    if capacity in ("", None):
        capacity = None
    else:
        try:
            capacity = int(capacity)
        except (TypeError, ValueError):
            raise ServiceError("Capacity must be a whole number.") from None
        if capacity <= 0:
            raise ServiceError("Capacity must be above zero.")
    if _duplicate(Classroom, Classroom.name == name, current=classroom):
        raise ServiceError("A classroom with that name already exists.")
    creating = classroom is None
    if creating:
        classroom = Classroom(is_active=True)
        db.session.add(classroom)
    classroom.name, classroom.building, classroom.capacity = name, building, capacity
    db.session.flush()
    _audit("academic.classroom_created" if creating else "academic.classroom_updated", actor, "classroom",
           classroom, ip)
    db.session.commit()
    return classroom


def save_lecturer_profile(*, actor: User, full_name: str, title: str | None = None,
                          designation: str | None = None, department_id: int | None = None,
                          user_id: int | None = None, is_verified: bool = False,
                          source: str | None = None, profile: LecturerProfile | None = None,
                          staff_id: str | None = None, email: str | None = None,
                          phone_number: str | None = None, research_interests: str | None = None,
                          employment_status: str | None = None, verification_note: str | None = None,
                          ip: str | None = None) -> LecturerProfile:
    try:
        full_name = validation.full_name(full_name)
    except ValueError as exc:
        raise ServiceError(str(exc)) from exc
    title = _clean_text(title, "Title", 20)
    designation = _clean_text(designation, "Designation", 120)
    staff_id = _clean_text(staff_id, "Staff ID", 40)
    try:
        email = validation.email(email)
    except ValueError as exc:
        raise ServiceError(str(exc)) from exc
    phone_number = _clean_text(phone_number, "Phone number", 16)
    research_interests = _clean_text(research_interests, "Research interests", 1000)
    employment_status = _clean_text(employment_status, "Employment status", 40)
    verification_note = _clean_text(verification_note, "Verification note", 255)
    department = _get(Department, department_id, "department") if department_id else None
    linked_user = None
    if user_id:
        linked_user = _get(User, user_id, "user account")
        if linked_user.role != Role.LECTURER:
            raise ServiceError("Only a lecturer account can be linked to a lecturer profile.")
        clash = db.session.scalar(db.select(LecturerProfile).where(
            LecturerProfile.user_id == linked_user.id, LecturerProfile.id != (profile.id if profile else 0)))
        if clash is not None:
            raise ServiceError("That account is already linked to another lecturer profile.")
    creating = profile is None
    if creating:
        profile = LecturerProfile(is_active=True)
        db.session.add(profile)
    profile.full_name, profile.title, profile.designation = full_name, title, designation
    profile.staff_id, profile.email, profile.phone_number = staff_id, email, phone_number
    profile.research_interests = research_interests
    profile.employment_status = employment_status
    profile.verification_note = verification_note
    profile.department_id = department.id if department else None
    profile.user_id = linked_user.id if linked_user else None
    profile.is_verified = bool(is_verified)
    profile.source = _clean_text(source, "Source", 160)
    db.session.flush()
    _audit("academic.lecturer_created" if creating else "academic.lecturer_updated", actor, "lecturer_profile",
           profile, ip)
    db.session.commit()
    return profile


# --------------------------------------------------------------------------- offerings

def save_offering(*, actor: User, course_id: int, academic_year_id: int, semester_id: int, programme_id: int,
                  level_id: int, class_group_id: int | None = None, classroom_id: int | None = None,
                  expected_students: int | None = None, is_verified: bool = False,
                  verification_note: str | None = None, offering: CourseOffering | None = None,
                  ip: str | None = None) -> CourseOffering:
    course = _get(Course, course_id, "course")
    year = _get(AcademicYear, academic_year_id, "academic year")
    semester = _get(Semester, semester_id, "semester")
    programme = _get(Programme, programme_id, "programme")
    level = _get(AcademicLevel, level_id, "level")
    group = _get(ClassGroup, class_group_id, "class group") if class_group_id else None
    classroom = _get(Classroom, classroom_id, "classroom") if classroom_id else None
    if semester.academic_year_id != year.id:
        raise ServiceError("The semester does not belong to the chosen academic year.")
    if group is not None and (group.programme_id != programme.id or group.level_id != level.id):
        raise ServiceError("The class group does not match the chosen programme and level.")
    if expected_students in ("", None):
        expected_students = None
    else:
        try:
            expected_students = int(expected_students)
        except (TypeError, ValueError):
            raise ServiceError("Expected students must be a whole number.") from None
        if expected_students < 0:
            raise ServiceError("Expected students cannot be negative.")
    note = _clean_text(verification_note, "Verification note", 255)

    conditions = [CourseOffering.course_id == course.id, CourseOffering.academic_year_id == year.id,
                  CourseOffering.semester_id == semester.id, CourseOffering.programme_id == programme.id,
                  CourseOffering.level_id == level.id]
    conditions.append(CourseOffering.class_group_id == (group.id if group else None))
    if _duplicate(CourseOffering, *conditions, current=offering):
        raise ServiceError("That course is already offered to this class in this term.")

    creating = offering is None
    if creating:
        offering = CourseOffering(is_active=True)
        db.session.add(offering)
    offering.course_id, offering.academic_year_id, offering.semester_id = course.id, year.id, semester.id
    offering.programme_id, offering.level_id = programme.id, level.id
    offering.class_group_id = group.id if group else None
    offering.classroom_id = classroom.id if classroom else None
    offering.expected_students = expected_students
    offering.is_verified = bool(is_verified)
    offering.verification_note = note
    db.session.flush()
    _audit("academic.offering_created" if creating else "academic.offering_updated", actor, "course_offering",
           offering, ip)
    db.session.commit()
    return offering


def verify_offering(offering: CourseOffering, *, actor: User, ip: str | None = None) -> None:
    offering.is_verified = True
    _audit("academic.offering_verified", actor, "course_offering", offering, ip)
    db.session.commit()


def set_offering_active(offering: CourseOffering, active: bool, *, actor: User, ip: str | None = None) -> None:
    offering.is_active = active
    _audit("academic.offering_activated" if active else "academic.offering_deactivated", actor,
           "course_offering", offering, ip)
    db.session.commit()


def save_allocation(*, actor: User, offering: CourseOffering, lecturer_profile_id: int, role: str | None = None,
                    is_verified: bool = False, source: str | None = None,
                    ip: str | None = None) -> LecturerCourseAllocation:
    profile = _get(LecturerProfile, lecturer_profile_id, "lecturer profile")
    if db.session.scalar(db.select(LecturerCourseAllocation).where(
            LecturerCourseAllocation.offering_id == offering.id,
            LecturerCourseAllocation.lecturer_profile_id == profile.id)) is not None:
        raise ServiceError("That lecturer is already assigned to this offering.")
    allocation = LecturerCourseAllocation(
        lecturer_profile_id=profile.id, offering_id=offering.id,
        role=_clean_text(role, "Allocation role", 40), is_verified=bool(is_verified),
        source=_clean_text(source, "Source", 160))
    db.session.add(allocation)
    db.session.flush()
    _audit("academic.allocation_created", actor, "lecturer_course_allocation", allocation, ip,
           {"offering_id": offering.id})
    db.session.commit()
    return allocation


def verify_allocation(allocation: LecturerCourseAllocation, *, actor: User, ip: str | None = None) -> None:
    allocation.is_verified = True
    _audit("academic.allocation_verified", actor, "lecturer_course_allocation", allocation, ip,
           {"offering_id": allocation.offering_id})
    db.session.commit()


def remove_allocation(allocation: LecturerCourseAllocation, *, actor: User, ip: str | None = None) -> None:
    offering_id = allocation.offering_id
    db.session.delete(allocation)
    audit("academic.allocation_removed", user_id=actor.id, entity="lecturer_course_allocation",
          entity_id=allocation.id, details={"offering_id": offering_id}, ip_address=ip)
    db.session.commit()


# --------------------------------------------------------------------------- queries

def _base_offering_select(*columns):
    return (db.select(*columns).select_from(CourseOffering)
            .join(Course, CourseOffering.course_id == Course.id)
            .join(Programme, CourseOffering.programme_id == Programme.id)
            .join(Department, Programme.department_id == Department.id)
            .join(Faculty, Department.faculty_id == Faculty.id)
            .join(AcademicYear, CourseOffering.academic_year_id == AcademicYear.id)
            .join(Semester, CourseOffering.semester_id == Semester.id)
            .join(AcademicLevel, CourseOffering.level_id == AcademicLevel.id)
            .outerjoin(ClassGroup, CourseOffering.class_group_id == ClassGroup.id)
            .outerjoin(Classroom, CourseOffering.classroom_id == Classroom.id))


def _lecturer_scope(query, user: User):
    """Lecturers only see offerings they are assigned to or that are their course."""
    if user.role == Role.ADMIN:
        return query
    allocation = aliased(LecturerCourseAllocation)
    profile = aliased(LecturerProfile)
    assigned = (db.select(allocation.id)
                .join(profile, allocation.lecturer_profile_id == profile.id)
                .where(allocation.offering_id == CourseOffering.id,
                       profile.user_id == user.id).exists())
    return query.where(or_(Course.lecturer_id == user.id, assigned))


@dataclass
class AcademicFilters:
    query: str = ""
    faculty_id: int | None = None
    department_id: int | None = None
    programme_id: int | None = None
    level_id: int | None = None
    academic_year_id: int | None = None
    semester_id: int | None = None
    course_id: int | None = None
    lecturer_id: int | None = None
    class_group_id: int | None = None
    page: int = 1
    errors: list[str] = field(default_factory=list)

    @classmethod
    def from_args(cls, args) -> "AcademicFilters":
        f = cls()
        f.query = (args.get("q") or "").strip()[:80]
        try:
            f.page = max(1, int(args.get("page") or 1))
        except (TypeError, ValueError):
            f.page = 1
        for name in ("faculty_id", "department_id", "programme_id", "level_id", "academic_year_id", "semester_id",
                     "course_id", "lecturer_id", "class_group_id"):
            raw = args.get(name)
            if raw in (None, ""):
                continue
            try:
                setattr(f, name, int(raw))
            except (TypeError, ValueError):
                f.errors.append(f"{name.replace('_id', '').replace('_', ' ').title()} filter is invalid.")
        return f

    def as_args(self, *, include_page: bool = False) -> dict:
        args = {name: getattr(self, name) for name in (
            "faculty_id", "department_id", "programme_id", "level_id", "academic_year_id", "semester_id",
            "course_id", "lecturer_id", "class_group_id") if getattr(self, name)}
        if self.query:
            args["q"] = self.query
        if include_page and self.page > 1:
            args["page"] = self.page
        return args

    def value(self, field_name: str):
        return getattr(self, f"{field_name}_id")


def _apply_offering_filters(query, filters: AcademicFilters, fields: set[str] | None = None):
    if fields is None or "faculty" in fields:
        if filters.faculty_id:
            query = query.where(Department.faculty_id == filters.faculty_id)
    if fields is None or "department" in fields:
        if filters.department_id:
            query = query.where(Programme.department_id == filters.department_id)
    if fields is None or "programme" in fields:
        if filters.programme_id:
            query = query.where(CourseOffering.programme_id == filters.programme_id)
    if fields is None or "level" in fields:
        if filters.level_id:
            query = query.where(CourseOffering.level_id == filters.level_id)
    if fields is None or "academic_year" in fields:
        if filters.academic_year_id:
            query = query.where(CourseOffering.academic_year_id == filters.academic_year_id)
    if fields is None or "semester" in fields:
        if filters.semester_id:
            query = query.where(CourseOffering.semester_id == filters.semester_id)
    if fields is None or "course" in fields:
        if filters.course_id:
            query = query.where(CourseOffering.course_id == filters.course_id)
    if fields is None or "class_group" in fields:
        if filters.class_group_id:
            query = query.where(CourseOffering.class_group_id == filters.class_group_id)
    if fields is None or "lecturer" in fields:
        if filters.lecturer_id:
            allocation = aliased(LecturerCourseAllocation)
            query = query.where((db.select(allocation.id)
                                 .where(allocation.offering_id == CourseOffering.id,
                                        allocation.lecturer_profile_id == filters.lecturer_id)
                                 .exists()))
    return query


@dataclass
class SearchResults:
    offerings: list = field(default_factory=list)
    counts: dict = field(default_factory=dict)
    courses: list = field(default_factory=list)
    programmes: list = field(default_factory=list)
    lecturers: list = field(default_factory=list)
    students: list = field(default_factory=list)
    offerings_total: int = 0
    page: int = 1
    pages: int = 1
    page_size: int = 25

    @property
    def total(self) -> int:
        return len(self.offerings) + len(self.programmes) + len(self.lecturers) + len(self.students)


def visible_offerings(user: User, filters: AcademicFilters | None = None, limit: int = 200) -> list[CourseOffering]:
    query = _lecturer_scope(_base_offering_select(CourseOffering), user)
    query = query.where(CourseOffering.is_active.is_(True), Course.is_active.is_(True))
    if filters is not None:
        query = _apply_offering_filters(query, filters)
    rows = db.session.scalars(query.order_by(Course.code, AcademicYear.name, Semester.number).limit(limit)).unique().all()
    return rows


def enrolled_count(offering: CourseOffering) -> int:
    """Students expected for this offering: its stated number, the class roster, or course enrolment."""
    if offering.expected_students is not None:
        return offering.expected_students
    class_query = db.select(func.count()).select_from(Student).where(Student.status == StudentStatus.ACTIVE)
    if offering.class_group_id:
        class_query = class_query.where(Student.class_group_id == offering.class_group_id)
    else:
        class_query = class_query.where(Student.programme_id == offering.programme_id,
                                        Student.level_id == offering.level_id)
    count = db.session.scalar(class_query) or 0
    if count:
        return count
    return db.session.scalar(db.select(func.count()).select_from(Enrolment).join(Student).where(
        Enrolment.course_id == offering.course_id, Student.status == StudentStatus.ACTIVE)) or 0


def search(user: User, filters: AcademicFilters, limit: int = 25) -> SearchResults:
    result = SearchResults(page_size=limit)
    base = _lecturer_scope(_base_offering_select(CourseOffering), user)
    base = base.where(CourseOffering.is_active.is_(True), Course.is_active.is_(True))
    base = _apply_offering_filters(base, filters)
    if filters.query:
        like = f"%{filters.query.replace('%', '').replace('_', '')}%"
        lecturer_match = (db.select(LecturerCourseAllocation.id)
                          .join(LecturerProfile, LecturerCourseAllocation.lecturer_profile_id == LecturerProfile.id)
                          .where(LecturerCourseAllocation.offering_id == CourseOffering.id,
                                 LecturerProfile.full_name.ilike(like)).exists())
        base = base.where(or_(Course.code.ilike(like), Course.title.ilike(like), Programme.name.ilike(like),
                              AcademicLevel.name.ilike(like), Semester.name.ilike(like),
                              AcademicYear.name.ilike(like), lecturer_match))
    result.offerings_total = db.session.scalar(
        db.select(func.count()).select_from(base.order_by(None).subquery())) or 0
    result.pages = max(1, (result.offerings_total + limit - 1) // limit)
    filters.page = min(filters.page, result.pages)
    result.page = filters.page
    result.offerings = db.session.scalars(
        base.order_by(Course.code, AcademicYear.name.desc(), Semester.number)
        .offset((filters.page - 1) * limit).limit(limit)).unique().all()
    result.counts = {o.id: enrolled_count(o) for o in result.offerings}

    # Courses that match but have no offering yet are still useful to an administrator.
    course_query = db.select(Course).where(Course.is_active.is_(True))
    if user.role != Role.ADMIN:
        own = (db.select(LecturerCourseAllocation.id)
               .join(LecturerProfile, LecturerCourseAllocation.lecturer_profile_id == LecturerProfile.id)
               .join(CourseOffering, LecturerCourseAllocation.offering_id == CourseOffering.id)
               .where(CourseOffering.course_id == Course.id, LecturerProfile.user_id == user.id).exists())
        course_query = course_query.where(or_(Course.lecturer_id == user.id, own))
    if filters.query:
        like = f"%{filters.query}%"
        course_query = course_query.where(or_(Course.code.ilike(like), Course.title.ilike(like)))
    if filters.programme_id:
        course_query = course_query.where(Course.programme_id == filters.programme_id)
    if filters.level_id:
        course_query = course_query.where(Course.level_id == filters.level_id)
    result.courses = db.session.scalars(course_query.order_by(Course.code).limit(limit)).all()

    prog_query = db.select(Programme).where(Programme.is_active.is_(True))
    if filters.faculty_id:
        prog_query = prog_query.join(Department).where(Department.faculty_id == filters.faculty_id)
    if filters.department_id:
        prog_query = prog_query.where(Programme.department_id == filters.department_id)
    if filters.query:
        prog_query = prog_query.where(Programme.name.ilike(f"%{filters.query}%"))
    result.programmes = db.session.scalars(prog_query.order_by(Programme.name).limit(limit)).all()

    lecturer_query = db.select(LecturerProfile).where(LecturerProfile.is_active.is_(True))
    if filters.department_id:
        lecturer_query = lecturer_query.where(LecturerProfile.department_id == filters.department_id)
    if filters.query:
        lecturer_query = lecturer_query.where(LecturerProfile.full_name.ilike(f"%{filters.query}%"))
    result.lecturers = db.session.scalars(lecturer_query.order_by(LecturerProfile.full_name).limit(limit)).all()

    if user.role == Role.ADMIN and (filters.query or filters.programme_id or filters.level_id
                                    or filters.class_group_id):
        student_query = db.select(Student)
        if filters.query:
            like = f"%{filters.query}%"
            student_query = student_query.where(or_(Student.index_number.ilike(like), Student.full_name.ilike(like)))
        if filters.programme_id:
            student_query = student_query.where(Student.programme_id == filters.programme_id)
        if filters.level_id:
            student_query = student_query.where(Student.level_id == filters.level_id)
        if filters.class_group_id:
            student_query = student_query.where(Student.class_group_id == filters.class_group_id)
        result.students = db.session.scalars(student_query.order_by(Student.index_number).limit(25)).all()
    return result


def cascade_options(user: User, filters: AcademicFilters) -> dict[str, list[dict]]:
    """Options for each filter, narrowed only by the filters before it in CASCADE_ORDER."""
    result: dict[str, list[dict]] = {}

    def rows_for(field_name: str, columns, entity, order_by):
        ancestors = set(CASCADE_ORDER[:CASCADE_ORDER.index(field_name)])
        query = _lecturer_scope(_base_offering_select(*columns), user)
        query = query.where(CourseOffering.is_active.is_(True), Course.is_active.is_(True))
        query = _apply_offering_filters(query, filters, ancestors)
        query = query.where(entity.is_active.is_(True)).distinct().order_by(*order_by)
        return [{"id": row[0], "label": row[1]} for row in db.session.execute(query).all()]

    result["faculty"] = rows_for("faculty", (Faculty.id, Faculty.name), Faculty, (Faculty.name,))
    result["department"] = rows_for("department", (Department.id, Department.name), Department, (Department.name,))
    result["programme"] = rows_for("programme", (Programme.id, Programme.name), Programme, (Programme.name,))
    result["level"] = rows_for("level", (AcademicLevel.id, AcademicLevel.name, AcademicLevel.number),
                               AcademicLevel, (AcademicLevel.number,))
    result["academic_year"] = rows_for("academic_year", (AcademicYear.id, AcademicYear.name), AcademicYear,
                                       (AcademicYear.name.desc(),))
    result["semester"] = rows_for("semester",
                                  (Semester.id, (AcademicYear.name + " " + Semester.name),
                                   AcademicYear.name, Semester.number),
                                  Semester, (AcademicYear.name.desc(), Semester.number))
    result["course"] = [{"id": r[0], "label": f"{r[1]}: {r[2]}"} for r in
                        db.session.execute(
                            _apply_offering_filters(
                                _lecturer_scope(_base_offering_select(Course.id, Course.code, Course.title), user)
                                .where(CourseOffering.is_active.is_(True), Course.is_active.is_(True)),
                                filters, set(CASCADE_ORDER[:CASCADE_ORDER.index("course")]))
                            .distinct().order_by(Course.code)).all()]

    lecturer_query = (db.select(LecturerProfile.id, LecturerProfile.full_name)
                      .select_from(CourseOffering)
                      .join(Course, CourseOffering.course_id == Course.id)
                      .join(Programme, CourseOffering.programme_id == Programme.id)
                      .join(Department, Programme.department_id == Department.id)
                      .join(AcademicYear, CourseOffering.academic_year_id == AcademicYear.id)
                      .join(Semester, CourseOffering.semester_id == Semester.id)
                      .join(LecturerCourseAllocation,
                            LecturerCourseAllocation.offering_id == CourseOffering.id)
                      .join(LecturerProfile, LecturerCourseAllocation.lecturer_profile_id == LecturerProfile.id)
                      .where(CourseOffering.is_active.is_(True), Course.is_active.is_(True),
                             LecturerProfile.is_active.is_(True)))
    lecturer_query = _lecturer_scope(lecturer_query, user)
    lecturer_query = _apply_offering_filters(lecturer_query, filters,
                                            set(CASCADE_ORDER[:CASCADE_ORDER.index("lecturer")]))
    result["lecturer"] = [{"id": r[0], "label": r[1]} for r in
                          db.session.execute(lecturer_query.distinct().order_by(LecturerProfile.full_name)).all()]

    result["class_group"] = [
        {"id": r[0], "label": r[1]}
        for r in db.session.execute(
            _apply_offering_filters(
                _lecturer_scope(_base_offering_select(ClassGroup.id, ClassGroup.name), user)
                .where(CourseOffering.is_active.is_(True), Course.is_active.is_(True),
                       ClassGroup.is_active.is_(True)),
                filters, set(CASCADE_ORDER[:CASCADE_ORDER.index("class_group")]))
            .distinct().order_by(ClassGroup.name)).all()]
    return result


def sanitise_filters(filters: AcademicFilters, options: dict[str, list[dict]]) -> bool:
    """Drop a stale selection when a parent filter no longer contains it."""
    changed = False
    for field_name in CASCADE_ORDER:
        attr = f"{field_name}_id"
        value = getattr(filters, attr)
        if value and value not in {option["id"] for option in options.get(field_name, [])}:
            setattr(filters, attr, None)
            changed = True
    return changed


def assigned_offerings(user: User, limit: int = 200) -> list[CourseOffering]:
    return visible_offerings(user, limit=limit)


def can_manage_offering(user: User, offering: CourseOffering) -> bool:
    if user.role == Role.ADMIN:
        return True
    if offering.course.lecturer_id == user.id:
        return True
    return any(a.lecturer_profile and a.lecturer_profile.user_id == user.id for a in offering.allocations)


def offering_summary(offering: CourseOffering) -> dict:
    return {
        "course": f"{offering.course.code}: {offering.course.title}",
        "programme": offering.programme.name,
        "level": offering.level.name,
        "semester": offering.semester.label,
        "academic_year": offering.academic_year.name,
        "lecturers": offering.lecturer_names or "Not assigned",
        "classroom": offering.classroom.name if offering.classroom else "Not set",
        "expected": enrolled_count(offering),
        "verified": offering.is_verified,
    }
