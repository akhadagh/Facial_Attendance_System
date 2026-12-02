"""The outbox: every SMS and email waits here until the worker sends it."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..extensions import db
from .base import Channel, CreatedAtMixin, NotificationKind, NotificationStatus, enum_column, utcnow


class NotificationOutbox(CreatedAtMixin, db.Model):
    __tablename__ = "notification_outbox"
    __table_args__ = (
        # One message of each kind per recipient per session, even after a double click or a crash.
        UniqueConstraint("session_id", "kind", "recipient", name="uq_message_per_recipient"),
        Index("ix_outbox_due", "status", "next_attempt_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("class_sessions.id", ondelete="RESTRICT"), nullable=False)
    student_id: Mapped[int | None] = mapped_column(ForeignKey("students.id", ondelete="RESTRICT"))  # None = lecturer
    channel: Mapped[Channel] = mapped_column(enum_column(Channel), nullable=False)
    kind: Mapped[NotificationKind] = mapped_column(enum_column(NotificationKind), nullable=False)
    recipient: Mapped[str] = mapped_column(String(255), nullable=False)
    body: Mapped[str | None] = mapped_column(Text)  # the exact text sent, kept for the record
    status: Mapped[NotificationStatus] = mapped_column(
        enum_column(NotificationStatus), default=NotificationStatus.QUEUED, nullable=False
    )
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    last_error: Mapped[str | None] = mapped_column(String(500))  # short message, never credentials
    provider_message_id: Mapped[str | None] = mapped_column(String(100))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)
