"""History, attendance summaries, late-arrival reports and CSV exports (Stage 8, FR10-FR12).

Only FINALISED sessions count in summaries and reports: before finalising, results can still
change in review. Lecturers only ever see their own courses; admins see every course.
Phone numbers are never exported.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from ..extensions import db
from ..models import (AttendanceRecord, AttendanceStatus, ClassSession, Course, Role, SessionStatus, Student, User,
                      audit)

PAGE_SIZE = 50
COUNTED = (AttendanceStatus.PRESENT, AttendanceStatus.LATE, AttendanceStatus.ABSENT)


# ---------- filters ----------

@dataclass
class Filters:
    course_id: int | None = None
    date_from: date | None = None
    date_to: date | None = None
    status: SessionStatus | None = None
    errors: list[str] = field(default_factory=list)

    @classmethod
    def from_args(cls, args) -> "Filters":
        f = cls()
        f.course_id = args.get("course_id", type=int) or None
        for name, label in (("date_from", "From"), ("date_to", "To")):
            raw = (args.get(name) or "").strip()
            if raw:
                try:
                    setattr(f, name, date.fromisoformat(raw))
                except ValueError:
                    f.errors.append(f"{label} date is not a valid date.")
        raw_status = args.get("status") or ""
        if raw_status:
            try:
                f.status = SessionStatus(raw_status)
            except ValueError:
                f.errors.append("Unknown session status.")
        if f.date_from and f.date_to and f.date_to < f.date_from:
            f.errors.append("The To date is before the From date.")
        return f

    def as_args(self) -> dict:
        out = {}
        if self.course_id:
            out["course_id"] = self.course_id
        if self.date_from:
            out["date_from"] = self.date_from.isoformat()
        if self.date_to:
            out["date_to"] = self.date_to.isoformat()
        if self.status:
            out["status"] = self.status.value
        return out

    def apply(self, query):
        """Restrict a query that already includes ClassSession."""
        if self.course_id:
            query = query.where(ClassSession.course_id == self.course_id)
        if self.date_from:
            query = query.where(ClassSession.scheduled_start >= datetime.combine(self.date_from, datetime.min.time()))
        if self.date_to:
            end = datetime.combine(self.date_to + timedelta(days=1), datetime.min.time())
            query = query.where(ClassSession.scheduled_start < end)
        if self.status:
            query = query.where(ClassSession.status == self.status)
        return query


def visible_courses(user: User) -> list[Course]:
    """Courses the user may report on, active ones first."""
    query = db.select(Course).order_by(Course.is_active.desc(), Course.code)
    if user.role != Role.ADMIN:
        query = query.where(Course.lecturer_id == user.id)
    return db.session.scalars(query).all()


def can_see_course(user: User, course: Course) -> bool:
    return user.role == Role.ADMIN or course.lecturer_id == user.id


def _own(query, user: User):
    if user.role != Role.ADMIN:
        query = query.where(ClassSession.lecturer_id == user.id)
    return query


# ---------- session history ----------

@dataclass
class HistoryRow:
    session: ClassSession
    course: Course
    counts: dict[str, int]

    @property
    def attended(self) -> int:
        return self.counts.get("present", 0) + self.counts.get("late", 0)

    @property
    def total(self) -> int:
        return sum(self.counts.values())


def session_history(user: User, filters: Filters, page: int = 1) -> tuple[list[HistoryRow], int]:
    """Sessions newest first, with how many students ended up in each status. Returns (rows, pages)."""
    base = _own(filters.apply(db.select(ClassSession, Course).join(Course, ClassSession.course_id == Course.id)), user)
    total = db.session.scalar(db.select(db.func.count()).select_from(base.subquery()))
    pages = max(1, -(-total // PAGE_SIZE))
    page = min(max(page, 1), pages)
    rows = db.session.execute(base.order_by(ClassSession.scheduled_start.desc(), ClassSession.id.desc())
                              .limit(PAGE_SIZE).offset((page - 1) * PAGE_SIZE)).all()
    ids = [s.id for s, _ in rows]
    counts: dict[int, dict[str, int]] = {i: {} for i in ids}
    if ids:
        for session_id, status, n in db.session.execute(
                db.select(AttendanceRecord.session_id, AttendanceRecord.final_status, db.func.count())
                .where(AttendanceRecord.session_id.in_(ids))
                .group_by(AttendanceRecord.session_id, AttendanceRecord.final_status)):
            counts[session_id][status.value] = n
    return [HistoryRow(s, c, counts[s.id]) for s, c in rows], pages


# ---------- course summary ----------

@dataclass
class StudentSummary:
    student: Student
    present: int = 0
    late: int = 0
    absent: int = 0
    minutes_late: int = 0

    @property
    def sessions(self) -> int:
        return self.present + self.late + self.absent

    @property
    def attended(self) -> int:
        return self.present + self.late

    @property
    def rate(self) -> float | None:
        return self.attended / self.sessions if self.sessions else None

    @property
    def average_late(self) -> float | None:
        return self.minutes_late / self.late if self.late else None


def _finalised_records(user: User, filters: Filters):
    query = (db.select(AttendanceRecord, ClassSession, Student, Course)
             .join(ClassSession, AttendanceRecord.session_id == ClassSession.id)
             .join(Student, AttendanceRecord.student_id == Student.id)
             .join(Course, ClassSession.course_id == Course.id)
             .where(ClassSession.status == SessionStatus.FINALISED, AttendanceRecord.final_status.in_(COUNTED)))
    return _own(filters.apply(query), user)


def course_summary(user: User, filters: Filters) -> tuple[list[StudentSummary], int]:
    """Per student totals over finalised sessions, lowest attendance first. Returns (rows, sessions)."""
    rows: dict[int, StudentSummary] = {}
    sessions = set()
    for record, session, student, _course in db.session.execute(_finalised_records(user, filters)):
        sessions.add(session.id)
        s = rows.setdefault(student.id, StudentSummary(student))
        if record.final_status == AttendanceStatus.PRESENT:
            s.present += 1
        elif record.final_status == AttendanceStatus.LATE:
            s.late += 1
            s.minutes_late += record.minutes_late or 0
        else:
            s.absent += 1
    ordered = sorted(rows.values(), key=lambda r: (r.rate if r.rate is not None else 1, r.student.index_number))
    return ordered, len(sessions)


# ---------- late arrivals ----------

@dataclass
class LateRow:
    record: AttendanceRecord
    session: ClassSession
    student: Student
    course: Course


def late_arrivals(user: User, filters: Filters) -> list[LateRow]:
    query = (_finalised_records(user, filters).where(AttendanceRecord.final_status == AttendanceStatus.LATE)
             .order_by(ClassSession.scheduled_start.desc(), Student.index_number))
    return [LateRow(*row) for row in db.session.execute(query)]


def late_by_student(rows: list[LateRow]) -> list[tuple[Student, int, int]]:
    """(student, times late, total minutes late), most often late first."""
    totals: dict[int, list] = {}
    for r in rows:
        t = totals.setdefault(r.student.id, [r.student, 0, 0])
        t[1] += 1
        t[2] += r.record.minutes_late or 0
    return sorted((tuple(t) for t in totals.values()), key=lambda t: (-t[1], -t[2], t[0].index_number))


# ---------- CSV ----------

def _safe(value) -> str:
    """Stop spreadsheet formula injection: a cell starting with = + - @ is shown as text."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def _csv(header: list[str], rows) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(header)
    for row in rows:
        writer.writerow([_safe(v) for v in row])
    return "﻿" + out.getvalue()  # the BOM makes Excel read the file as UTF-8


def _dt(value: datetime | None, fmt="%Y-%m-%d %H:%M") -> str:
    return value.strftime(fmt) if value else ""


def session_csv(session: ClassSession) -> str:
    records = db.session.execute(
        db.select(AttendanceRecord, Student).join(Student, AttendanceRecord.student_id == Student.id)
        .where(AttendanceRecord.session_id == session.id).order_by(Student.index_number)).all()
    return _csv(["Index number", "Name", "Status", "Arrived", "Minutes late", "Rounds seen", "Rounds counted",
                 "Decided by", "Reason"],
                ([s.index_number, s.full_name, r.final_status.value.upper(), _dt(r.arrival_at, "%H:%M"),
                  r.minutes_late if r.minutes_late is not None else "", r.rounds_seen, r.rounds_eligible,
                  r.status_source.value, r.override_reason or r.review_reason or ""] for r, s in records))


def summary_csv(rows: list[StudentSummary]) -> str:
    return _csv(["Index number", "Name", "Sessions", "Present", "Late", "Absent", "Attendance %",
                 "Total minutes late"],
                ([r.student.index_number, r.student.full_name, r.sessions, r.present, r.late, r.absent,
                  f"{r.rate * 100:.1f}" if r.rate is not None else "", r.minutes_late] for r in rows))


def late_csv(rows: list[LateRow]) -> str:
    return _csv(["Date", "Course", "Index number", "Name", "Scheduled start", "Arrived", "Minutes late"],
                ([_dt(r.session.scheduled_start, "%Y-%m-%d"), r.course.code, r.student.index_number,
                  r.student.full_name, _dt(r.session.scheduled_start, "%H:%M"), _dt(r.record.arrival_at, "%H:%M"),
                  r.record.minutes_late] for r in rows))


def log_export(kind: str, *, actor: User, details: dict, ip: str | None = None) -> None:
    """Exports contain names and index numbers, so every download is recorded."""
    audit("report.exported", user_id=actor.id, entity=kind, details=details, ip_address=ip)
    db.session.commit()
