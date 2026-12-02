"""Shared building blocks for the database models."""

from __future__ import annotations

import enum
from datetime import datetime, timezone

from sqlalchemy import DateTime, Enum
from sqlalchemy.orm import Mapped, mapped_column


def utcnow() -> datetime:
    """Current time in UTC, without timezone info (MySQL DATETIME stores no zone).

    All times in the database are UTC. Ghana uses UTC all year, so displayed times match.
    """
    return datetime.now(timezone.utc).replace(tzinfo=None)


def enum_column(enum_cls: type[enum.Enum], **kwargs):
    """A MySQL ENUM column that stores the enum's VALUE (e.g. 'present'), with a CHECK in SQLite."""
    return Enum(
        enum_cls,
        values_callable=lambda cls: [member.value for member in cls],
        native_enum=True,
        create_constraint=True,
        validate_strings=True,
        name=kwargs.pop("name", enum_cls.__name__.lower()),
        **kwargs,
    )


class CreatedAtMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class Role(str, enum.Enum):
    ADMIN = "admin"
    LECTURER = "lecturer"


class StudentStatus(str, enum.Enum):
    ACTIVE = "active"
    INACTIVE = "inactive"


class ConsentStatus(str, enum.Enum):
    GIVEN = "given"
    WITHDRAWN = "withdrawn"


class SampleSplit(str, enum.Enum):
    TRAIN = "train"
    VALIDATION = "validation"
    TEST = "test"


class SessionStatus(str, enum.Enum):
    SCHEDULED = "scheduled"
    RUNNING = "running"
    ENDED = "ended"
    FINALISED = "finalised"
    CANCELLED = "cancelled"


class RoundState(str, enum.Enum):
    OPEN = "open"
    VALID = "valid"
    INVALID = "invalid"      # camera failed during the round: excluded from everyone's count
    DEGRADED = "degraded"    # suspiciously few students seen: excluded, flagged for the lecturer


class AttendanceStatus(str, enum.Enum):
    PENDING = "pending"
    PRESENT = "present"
    LATE = "late"
    ABSENT = "absent"
    REVIEW = "review"


class StatusSource(str, enum.Enum):
    AUTO = "auto"
    LECTURER = "lecturer"
    ADMIN = "admin"


class Channel(str, enum.Enum):
    SMS = "sms"
    EMAIL = "email"


class NotificationKind(str, enum.Enum):
    SMS_STUDENT_RESULT = "sms_student_result"
    EMAIL_LECTURER_SUMMARY = "email_lecturer_summary"


class NotificationStatus(str, enum.Enum):
    QUEUED = "queued"
    SENDING = "sending"
    SUBMITTED = "submitted"      # SMS accepted by the gateway, delivery report pending
    DELIVERED = "delivered"      # SMS delivery report says delivered
    SENT = "sent"                # email accepted by the mail server
    UNDELIVERED = "undelivered"  # SMS delivery report says it failed
    FAILED = "failed"            # sending failed; may be retried
    CANCELLED = "cancelled"
