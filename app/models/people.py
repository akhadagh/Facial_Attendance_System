"""Users (admins and lecturers), students, courses, enrolments and consent records."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String
from flask_login import UserMixin
from sqlalchemy.orm import Mapped, mapped_column, relationship
from werkzeug.security import check_password_hash, generate_password_hash

from ..extensions import db
from .base import ConsentStatus, CreatedAtMixin, Role, StudentStatus, enum_column, utcnow

MIN_PASSWORD_LENGTH = 10


class User(UserMixin, CreatedAtMixin, db.Model):
    """A person who logs in: an admin or a lecturer. Students do not log in.

    UserMixin gives Flask-Login what it needs (get_id, is_authenticated). Our own
    is_active column replaces UserMixin's, so a deactivated account cannot log in.
    """

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[Role] = mapped_column(enum_column(Role), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    failed_logins: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime)

    courses: Mapped[list["Course"]] = relationship(back_populates="lecturer")

    def set_password(self, password: str) -> None:
        """Store a scrypt hash of the password. The password itself is never stored."""
        if len(password) < MIN_PASSWORD_LENGTH:
            raise ValueError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters")
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    def is_locked(self, now: datetime) -> bool:
        return self.locked_until is not None and self.locked_until > now

    @property
    def is_admin(self) -> bool:
        return self.role == Role.ADMIN

    def __repr__(self) -> str:
        return f"<User {self.id} {self.role.value}>"


class Course(CreatedAtMixin, db.Model):
    __tablename__ = "courses"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    programme: Mapped[str | None] = mapped_column(String(120))
    level: Mapped[str | None] = mapped_column(String(20))
    lecturer_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    lecturer: Mapped[User] = relationship(back_populates="courses")
    enrolments: Mapped[list["Enrolment"]] = relationship(back_populates="course")


class Student(CreatedAtMixin, db.Model):
    __tablename__ = "students"

    id: Mapped[int] = mapped_column(primary_key=True)
    index_number: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    phone_number: Mapped[str] = mapped_column(String(16), unique=True, nullable=False)  # +233XXXXXXXXX
    email: Mapped[str | None] = mapped_column(String(255))
    programme: Mapped[str | None] = mapped_column(String(120))
    class_group: Mapped[str | None] = mapped_column(String(40))
    status: Mapped[StudentStatus] = mapped_column(
        enum_column(StudentStatus), default=StudentStatus.ACTIVE, nullable=False
    )
    registered_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)

    enrolments: Mapped[list["Enrolment"]] = relationship(back_populates="student")
    consents: Mapped[list["Consent"]] = relationship(
        back_populates="student", order_by="Consent.id"  # newest last; ids only grow
    )

    @property
    def current_consent(self) -> ConsentStatus | None:
        """The latest consent decision, or None if never recorded."""
        return self.consents[-1].status if self.consents else None

    @property
    def has_consent(self) -> bool:
        return self.current_consent == ConsentStatus.GIVEN


class Enrolment(db.Model):
    """A student taking a course. The pair is the primary key, so it cannot repeat."""

    __tablename__ = "enrolments"

    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="RESTRICT"), primary_key=True)
    enrolled_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)

    course: Mapped[Course] = relationship(back_populates="enrolments")
    student: Mapped[Student] = relationship(back_populates="enrolments")


class Consent(db.Model):
    """Every consent decision is kept. The latest row is the current state."""

    __tablename__ = "consents"
    __table_args__ = (Index("ix_consents_student_time", "student_id", "recorded_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="RESTRICT"), nullable=False)
    status: Mapped[ConsentStatus] = mapped_column(enum_column(ConsentStatus), nullable=False)
    form_version: Mapped[str] = mapped_column(String(20), nullable=False)
    recorded_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)

    student: Mapped[Student] = relationship(back_populates="consents")
