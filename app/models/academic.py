"""The academic structure: faculties, departments, programmes, levels, terms, classes,
lecturer profiles and course offerings.

These tables sit beside the attendance tables. `courses`, `students` and `class_sessions`
gain optional links to them, so existing records keep working while new records can be
organised properly. Imported directory data is marked with `is_verified` and `source`;
nothing here invents an email address, phone number, staff number or teaching assignment.

No student face images or biometric templates are stored in these tables.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import (Boolean, CheckConstraint, Date, ForeignKey, Index, Integer, String, Text, UniqueConstraint)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..extensions import db
from .base import CreatedAtMixin


class Faculty(CreatedAtMixin, db.Model):
    __tablename__ = "faculties"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    departments: Mapped[list["Department"]] = relationship(back_populates="faculty", order_by="Department.name")

    def __repr__(self) -> str:
        return f"<Faculty {self.code}>"


class Department(CreatedAtMixin, db.Model):
    __tablename__ = "departments"
    __table_args__ = (Index("ix_departments_faculty", "faculty_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    faculty_id: Mapped[int] = mapped_column(ForeignKey("faculties.id", ondelete="RESTRICT"), nullable=False)
    code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    faculty: Mapped[Faculty] = relationship(back_populates="departments")
    programmes: Mapped[list["Programme"]] = relationship(back_populates="department", order_by="Programme.name")

    def __repr__(self) -> str:
        return f"<Department {self.code}>"


class Programme(CreatedAtMixin, db.Model):
    __tablename__ = "programmes"
    __table_args__ = (Index("ix_programmes_department", "department_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id", ondelete="RESTRICT"), nullable=False)
    name: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)
    award: Mapped[str | None] = mapped_column(String(40))
    programme_type: Mapped[str | None] = mapped_column(String(40))
    duration_years: Mapped[int | None] = mapped_column(Integer)
    description: Mapped[str | None] = mapped_column(Text)
    verification_note: Mapped[str | None] = mapped_column(String(255))
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    source: Mapped[str | None] = mapped_column(String(160))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    department: Mapped[Department] = relationship(back_populates="programmes")
    offerings: Mapped[list["CourseOffering"]] = relationship(back_populates="programme")

    def __repr__(self) -> str:
        return f"<Programme {self.name}>"


class AcademicLevel(db.Model):
    """A year of study, e.g. Level 100. The same levels are used by every programme."""

    __tablename__ = "academic_levels"
    __table_args__ = (
        CheckConstraint("number > 0 AND number <= 900", name="ck_academic_level_number"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[int] = mapped_column(Integer, unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    def __repr__(self) -> str:
        return f"<AcademicLevel {self.number}>"


class AcademicYear(CreatedAtMixin, db.Model):
    __tablename__ = "academic_years"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)  # e.g. 2026/2027
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    is_current: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    semesters: Mapped[list["Semester"]] = relationship(back_populates="academic_year", order_by="Semester.number")

    def __repr__(self) -> str:
        return f"<AcademicYear {self.name}>"


class Semester(CreatedAtMixin, db.Model):
    __tablename__ = "semesters"
    __table_args__ = (UniqueConstraint("academic_year_id", "number", name="uq_semester_per_year"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    academic_year_id: Mapped[int] = mapped_column(ForeignKey("academic_years.id", ondelete="CASCADE"), nullable=False)
    number: Mapped[int] = mapped_column(Integer, nullable=False)  # 1 or 2
    name: Mapped[str] = mapped_column(String(40), nullable=False)  # "Semester 1"
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    is_current: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    academic_year: Mapped[AcademicYear] = relationship(back_populates="semesters")
    offerings: Mapped[list["CourseOffering"]] = relationship(back_populates="semester")

    @property
    def label(self) -> str:
        return f"{self.academic_year.name} {self.name}"

    def __repr__(self) -> str:
        return f"<Semester {self.label}>"


class ClassGroup(CreatedAtMixin, db.Model):
    """A teachable group: programme + level (optionally split by group name)."""

    __tablename__ = "class_groups"
    __table_args__ = (
        UniqueConstraint("programme_id", "level_id", "name", name="uq_class_group"),
        Index("ix_class_groups_programme_level", "programme_id", "level_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    programme_id: Mapped[int] = mapped_column(ForeignKey("programmes.id", ondelete="RESTRICT"), nullable=False)
    level_id: Mapped[int] = mapped_column(ForeignKey("academic_levels.id", ondelete="RESTRICT"), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    programme: Mapped[Programme] = relationship()
    level: Mapped[AcademicLevel] = relationship()
    offerings: Mapped[list["CourseOffering"]] = relationship(back_populates="class_group")

    def __repr__(self) -> str:
        return f"<ClassGroup {self.name}>"


class Classroom(CreatedAtMixin, db.Model):
    __tablename__ = "classrooms"
    __table_args__ = (
        CheckConstraint("capacity IS NULL OR capacity > 0", name="ck_classroom_capacity"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    building: Mapped[str | None] = mapped_column(String(120))
    capacity: Mapped[int | None] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    def __repr__(self) -> str:
        return f"<Classroom {self.name}>"


class LecturerProfile(CreatedAtMixin, db.Model):
    """A staff member from the departmental directory.

    `user_id` is optional: a profile may exist from the published staff list before an
    administrator creates a login account and links it. Contact details and staff numbers
    are stored only when the published source provides them; they are never invented.
    """

    __tablename__ = "lecturer_profiles"
    __table_args__ = (Index("ix_lecturer_profiles_name", "full_name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    title: Mapped[str | None] = mapped_column(String(20))          # Dr., Prof., Mr., Ms.
    designation: Mapped[str | None] = mapped_column(String(120))   # only when the source states it
    staff_id: Mapped[str | None] = mapped_column(String(40))
    email: Mapped[str | None] = mapped_column(String(255))
    phone_number: Mapped[str | None] = mapped_column(String(16))
    research_interests: Mapped[str | None] = mapped_column(Text)
    employment_status: Mapped[str | None] = mapped_column(String(40))
    verification_note: Mapped[str | None] = mapped_column(String(255))
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id", ondelete="SET NULL"))
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), unique=True)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    source: Mapped[str | None] = mapped_column(String(160))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    department: Mapped[Department | None] = relationship()
    user: Mapped["User | None"] = relationship(foreign_keys=[user_id])
    allocations: Mapped[list["LecturerCourseAllocation"]] = relationship(
        back_populates="lecturer_profile", cascade="all, delete-orphan")

    def __repr__(self) -> str:
        return f"<LecturerProfile {self.full_name}>"


class CourseOffering(CreatedAtMixin, db.Model):
    """One course, taught to one programme/level/class group in one term."""

    __tablename__ = "course_offerings"
    __table_args__ = (
        UniqueConstraint("course_id", "academic_year_id", "semester_id", "programme_id", "level_id",
                         "class_group_id", name="uq_offering_term"),
        CheckConstraint("expected_students IS NULL OR expected_students >= 0",
                        name="ck_offering_expected_students"),
        Index("ix_offerings_term", "academic_year_id", "semester_id"),
        Index("ix_offerings_programme_level", "programme_id", "level_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id", ondelete="RESTRICT"), nullable=False)
    academic_year_id: Mapped[int] = mapped_column(ForeignKey("academic_years.id", ondelete="RESTRICT"), nullable=False)
    semester_id: Mapped[int] = mapped_column(ForeignKey("semesters.id", ondelete="RESTRICT"), nullable=False)
    programme_id: Mapped[int] = mapped_column(ForeignKey("programmes.id", ondelete="RESTRICT"), nullable=False)
    level_id: Mapped[int] = mapped_column(ForeignKey("academic_levels.id", ondelete="RESTRICT"), nullable=False)
    class_group_id: Mapped[int | None] = mapped_column(ForeignKey("class_groups.id", ondelete="SET NULL"))
    classroom_id: Mapped[int | None] = mapped_column(ForeignKey("classrooms.id", ondelete="SET NULL"))
    expected_students: Mapped[int | None] = mapped_column(Integer)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    verification_note: Mapped[str | None] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    course: Mapped["Course"] = relationship(back_populates="offerings")
    academic_year: Mapped[AcademicYear] = relationship()
    semester: Mapped[Semester] = relationship(back_populates="offerings")
    programme: Mapped[Programme] = relationship(back_populates="offerings")
    level: Mapped[AcademicLevel] = relationship()
    class_group: Mapped[ClassGroup | None] = relationship(back_populates="offerings")
    classroom: Mapped[Classroom | None] = relationship()
    allocations: Mapped[list["LecturerCourseAllocation"]] = relationship(
        back_populates="offering", cascade="all, delete-orphan")

    @property
    def lecturer_names(self) -> str:
        names = [a.lecturer_profile.full_name for a in self.allocations
                 if a.lecturer_profile is not None]
        return ", ".join(names)

    @property
    def verified_lecturers(self) -> list["LecturerCourseAllocation"]:
        return [a for a in self.allocations if a.is_verified]

    def __repr__(self) -> str:
        return f"<CourseOffering {self.course_id} {self.academic_year_id}>"


class LecturerCourseAllocation(CreatedAtMixin, db.Model):
    """Links a lecturer profile to an offering. Unverified allocations are visible but flagged."""

    __tablename__ = "lecturer_course_allocations"
    __table_args__ = (
        UniqueConstraint("lecturer_profile_id", "offering_id", name="uq_allocation"),
        Index("ix_allocations_offering", "offering_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    lecturer_profile_id: Mapped[int] = mapped_column(
        ForeignKey("lecturer_profiles.id", ondelete="CASCADE"), nullable=False)
    offering_id: Mapped[int] = mapped_column(ForeignKey("course_offerings.id", ondelete="CASCADE"), nullable=False)
    role: Mapped[str | None] = mapped_column(String(40))  # e.g. "Lecturer", "Course coordinator"
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    source: Mapped[str | None] = mapped_column(String(160))

    lecturer_profile: Mapped[LecturerProfile] = relationship(back_populates="allocations")
    offering: Mapped[CourseOffering] = relationship(back_populates="allocations")

    def __repr__(self) -> str:
        return f"<Allocation {self.lecturer_profile_id} -> {self.offering_id}>"
