"""All database tables (plan section 6). Importing this package registers them."""

from .audit import AuditLog, audit
from .base import (AttendanceStatus, Channel, ConsentStatus, NotificationKind, NotificationStatus, Role,
                   RoundState, SampleSplit, SessionStatus, StatusSource, StudentStatus, utcnow)
from .biometrics import FaceSample, RecognitionModel
from .notifications import NotificationOutbox
from .people import Consent, Course, Enrolment, Student, User
from .sessions import AttendanceRecord, ClassSession, RoundSighting, VerificationRound

__all__ = [
    "AttendanceRecord", "AttendanceStatus", "AuditLog", "Channel", "ClassSession", "Consent", "ConsentStatus",
    "Course", "Enrolment", "FaceSample", "NotificationKind", "NotificationOutbox", "NotificationStatus",
    "RecognitionModel", "Role", "RoundSighting", "RoundState", "SampleSplit", "SessionStatus", "StatusSource",
    "Student", "StudentStatus", "User", "VerificationRound", "audit", "utcnow",
]
