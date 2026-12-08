"""All database tables (plan section 6). Importing this package registers them."""

from .academic import (AcademicLevel, AcademicYear, ClassGroup, Classroom, CourseOffering, Department, Faculty,
                       LecturerCourseAllocation, LecturerProfile, Programme, Semester)
from .audit import AuditLog, audit
from .base import (AttendanceStatus, Channel, ConsentStatus, NotificationKind, NotificationStatus, Role,
                   RoundState, SampleSplit, SessionStatus, StatusSource, StudentStatus, utcnow)
from .biometrics import FaceSample, RecognitionModel
from .notifications import NotificationOutbox
from .people import Consent, Course, Enrolment, Student, User
from .sessions import AttendanceRecord, ClassSession, RoundSighting, VerificationRound

__all__ = [
    "AcademicLevel", "AcademicYear", "AttendanceRecord", "AttendanceStatus", "AuditLog", "Channel", "ClassGroup",
    "ClassSession", "Classroom", "Consent", "ConsentStatus", "Course", "CourseOffering", "Department", "Enrolment",
    "Faculty", "FaceSample", "LecturerCourseAllocation", "LecturerProfile", "NotificationKind",
    "NotificationOutbox", "NotificationStatus", "Programme", "RecognitionModel", "Role", "RoundSighting",
    "RoundState", "SampleSplit", "Semester", "SessionStatus", "StatusSource", "Student", "StudentStatus", "User",
    "VerificationRound", "audit", "utcnow",
]
