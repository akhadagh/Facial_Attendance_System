"""Class sessions, verification rounds, sightings and attendance records."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (JSON, Boolean, CheckConstraint, DateTime, Float, ForeignKey, Index, Integer,
                        String, UniqueConstraint)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..extensions import db
from .base import (AttendanceStatus, CreatedAtMixin, RoundState, SessionStatus, StatusSource, enum_column)

if TYPE_CHECKING:
    from .academic import Classroom, CourseOffering


class ClassSession(CreatedAtMixin, db.Model):
    __tablename__ = "class_sessions"
    __table_args__ = (
        CheckConstraint("scheduled_end > scheduled_start", name="ck_session_end_after_start"),
        Index("ix_sessions_course_start", "course_id", "scheduled_start"),
        Index("ix_sessions_offering", "offering_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id", ondelete="RESTRICT"), nullable=False)
    lecturer_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    title: Mapped[str | None] = mapped_column(String(160))
    scheduled_start: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    scheduled_end: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime)
    finalised_at: Mapped[datetime | None] = mapped_column(DateTime)
    status: Mapped[SessionStatus] = mapped_column(
        enum_column(SessionStatus), default=SessionStatus.SCHEDULED, nullable=False
    )
    model_id: Mapped[int | None] = mapped_column(ForeignKey("recognition_models.id", ondelete="RESTRICT"))
    offering_id: Mapped[int | None] = mapped_column(ForeignKey("course_offerings.id", ondelete="SET NULL"))
    classroom_id: Mapped[int | None] = mapped_column(ForeignKey("classrooms.id", ondelete="SET NULL"))
    rules: Mapped[dict | None] = mapped_column(JSON)  # snapshot of the attendance rules used

    offering: Mapped[CourseOffering | None] = relationship()
    classroom: Mapped[Classroom | None] = relationship()
    rounds: Mapped[list["VerificationRound"]] = relationship(back_populates="session", order_by="VerificationRound.round_no")
    records: Mapped[list["AttendanceRecord"]] = relationship(back_populates="session")


class VerificationRound(db.Model):
    __tablename__ = "verification_rounds"
    __table_args__ = (UniqueConstraint("session_id", "round_no", name="uq_round_per_session"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("class_sessions.id", ondelete="CASCADE"), nullable=False)
    round_no: Mapped[int] = mapped_column(Integer, nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime)
    state: Mapped[RoundState] = mapped_column(enum_column(RoundState), default=RoundState.OPEN, nullable=False)
    faces_detected: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    session: Mapped[ClassSession] = relationship(back_populates="rounds")


class RoundSighting(db.Model):
    """One row per student per round. Seeing the student again only updates this row."""

    __tablename__ = "round_sightings"
    __table_args__ = (UniqueConstraint("round_id", "student_id", name="uq_sighting_per_round"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    round_id: Mapped[int] = mapped_column(ForeignKey("verification_rounds.id", ondelete="CASCADE"), nullable=False)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="RESTRICT"), nullable=False, index=True)
    first_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    best_distance: Mapped[float] = mapped_column(Float, nullable=False)
    confirmations: Mapped[int] = mapped_column(Integer, default=1, nullable=False)


class AttendanceRecord(db.Model):
    """Exactly one row per student per session: the no-duplicates guarantee."""

    __tablename__ = "attendance_records"
    __table_args__ = (
        UniqueConstraint("session_id", "student_id", name="uq_attendance_per_session"),
        CheckConstraint("rounds_seen >= 0 AND rounds_seen <= rounds_eligible", name="ck_rounds_seen_range"),
        CheckConstraint("minutes_late IS NULL OR minutes_late >= 0", name="ck_minutes_late_positive"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("class_sessions.id", ondelete="RESTRICT"), nullable=False)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="RESTRICT"), nullable=False, index=True)
    arrival_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime)
    minutes_late: Mapped[int | None] = mapped_column(Integer)
    rounds_seen: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rounds_eligible: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    left_early_flag: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    computed_status: Mapped[AttendanceStatus] = mapped_column(
        enum_column(AttendanceStatus, name="computed_status"), default=AttendanceStatus.PENDING, nullable=False
    )
    final_status: Mapped[AttendanceStatus] = mapped_column(
        enum_column(AttendanceStatus, name="final_status"), default=AttendanceStatus.PENDING, nullable=False
    )
    status_source: Mapped[StatusSource] = mapped_column(
        enum_column(StatusSource), default=StatusSource.AUTO, nullable=False
    )
    review_reason: Mapped[str | None] = mapped_column(String(255))
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime)
    override_reason: Mapped[str | None] = mapped_column(String(255))

    session: Mapped[ClassSession] = relationship(back_populates="records")
