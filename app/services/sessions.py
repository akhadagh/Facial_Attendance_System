"""Class sessions: create, start, end and score, review, finalise (FR8 to FR11, plan section 5)."""

from __future__ import annotations

import unicodedata
from dataclasses import replace
from datetime import datetime, timedelta

from flask import current_app
from sqlalchemy.exc import IntegrityError

from ..attendance.engine import SessionEngine, Sighting
from ..attendance.rules import Outcome, RoundInfo, Rules, score
from ..extensions import db
from ..models import (AttendanceRecord, AttendanceStatus, Channel, ClassSession, ConsentStatus, Course, Enrolment,
                      NotificationKind, NotificationOutbox, NotificationStatus, RecognitionModel, Role, RoundSighting, RoundState,
                      SessionStatus, StatusSource, Student, StudentStatus, User, VerificationRound, audit, utcnow)
from ..vision.detector import detector_from_config
from ..vision.recogniser import LBPHRecogniser
from ..workers.camera_worker import CameraBusy, JobInfo, get_worker
from . import ServiceError, academics, calibration, training

CHECK_IN_OPENS_MINUTES = 10
MAX_SESSION_HOURS = 6
FINAL_CHOICES = (AttendanceStatus.PRESENT, AttendanceStatus.LATE, AttendanceStatus.ABSENT)


# ---------- access ----------

def can_manage(user: User, session: ClassSession) -> bool:
    """Admins manage every session; lecturers only sessions of courses they teach."""
    return user.role == Role.ADMIN or session.lecturer_id == user.id


# ---------- create / cancel ----------

def create_session(course: Course, *, scheduled_start: datetime, scheduled_end: datetime, title: str | None,
                   actor: User, offering=None, classroom_id: int | None = None,
                   ip: str | None = None) -> ClassSession:
    if not course.is_active:
        raise ServiceError("This course is inactive.")
    if offering is not None:
        if offering.course_id != course.id:
            raise ServiceError("That course offering does not match the chosen course.")
        if not academics.can_manage_offering(actor, offering):
            raise ServiceError("You can only create sessions for your own courses.")
    elif actor.role == Role.LECTURER and course.lecturer_id != actor.id:
        raise ServiceError("You can only create sessions for your own courses.")
    if scheduled_end <= scheduled_start:
        raise ServiceError("The end time must be after the start time.")
    if scheduled_end - scheduled_start > timedelta(hours=MAX_SESSION_HOURS):
        raise ServiceError(f"A session cannot be longer than {MAX_SESSION_HOURS} hours.")
    if scheduled_end < utcnow():
        raise ServiceError("This session would already be over. Check the date and times.")
    clash = db.session.scalar(
        db.select(ClassSession).where(
            ClassSession.course_id == course.id,
            ClassSession.status.in_((SessionStatus.SCHEDULED, SessionStatus.RUNNING)),
            ClassSession.scheduled_start < scheduled_end,
            ClassSession.scheduled_end > scheduled_start))
    if clash is not None:
        raise ServiceError("An active session for this course already overlaps that time. "
                           "Edit or cancel the existing session first.")
    title = (title or "").strip() or None
    if title and (len(title) > 160 or any(ch in title for ch in "<>{}")):
        raise ServiceError("Title must be under 160 characters, without < > { }.")
    lecturer_id = course.lecturer_id
    if offering is not None:
        if actor.role == Role.LECTURER:
            lecturer_id = actor.id
        elif lecturer_id is None:
            linked = next((a.lecturer_profile.user_id for a in offering.allocations
                           if a.lecturer_profile and a.lecturer_profile.user_id), None)
            lecturer_id = linked or actor.id
    elif lecturer_id is None:
        lecturer_id = actor.id
    session = ClassSession(course_id=course.id, lecturer_id=lecturer_id, title=title,
                           offering_id=offering.id if offering is not None else None,
                           classroom_id=classroom_id,
                           scheduled_start=scheduled_start, scheduled_end=scheduled_end)
    db.session.add(session)
    db.session.flush()
    audit("session.created", user_id=actor.id, entity="session", entity_id=session.id,
          details={"course": course.code}, ip_address=ip)
    db.session.commit()
    return session


def cancel_session(session: ClassSession, *, actor: User, ip: str | None = None) -> None:
    if session.status != SessionStatus.SCHEDULED:
        raise ServiceError("Only a session that has not started can be cancelled.")
    session.status = SessionStatus.CANCELLED
    audit("session.cancelled", user_id=actor.id, entity="session", entity_id=session.id, ip_address=ip)
    db.session.commit()


# ---------- start ----------

def _roster(course_id: int) -> list[Student]:
    return db.session.scalars(
        db.select(Student).join(Enrolment).where(Enrolment.course_id == course_id,
                                                 Student.status == StudentStatus.ACTIVE)
        .order_by(Student.full_name)).all()


def start_session(session: ClassSession, *, actor: User, ip: str | None = None) -> None:
    """Open the session: one PENDING attendance row per enrolled student, then switch on the camera."""
    now = utcnow()
    if session.status != SessionStatus.SCHEDULED:
        raise ServiceError("This session has already been started.")
    if now < session.scheduled_start - timedelta(minutes=CHECK_IN_OPENS_MINUTES):
        raise ServiceError(f"Check-in opens {CHECK_IN_OPENS_MINUTES} minutes before the scheduled start.")
    if now >= session.scheduled_end:
        raise ServiceError("The scheduled end time has passed. Create a new session.")
    model = training.active_model()
    if model is None or not training.model_file_exists(model):
        raise ServiceError("There is no active recognition model. An admin must train one on the Model page.")
    from .students import model_needs_retraining
    if model_needs_retraining():
        raise ServiceError("A student has withdrawn consent or been deactivated since this model was trained. "
                           "An admin must retrain the model on the Model page before a session can start.")
    threshold, _source = calibration.effective_threshold(model)
    if threshold is None:
        raise ServiceError("No recognition threshold is set, so nobody could be recognised. An admin must "
                           "choose one on the Model page (Choose threshold) from Validation images.")
    rules = replace(Rules.from_config(current_app.config), threshold=threshold)
    if db.session.scalar(db.select(ClassSession).filter_by(status=SessionStatus.RUNNING)) is not None:
        raise ServiceError("Another session is running. End it first: there is only one camera.")
    if get_worker(current_app).busy:
        raise ServiceError("The camera is in use (face capture?). Stop it first.")
    students = _roster(session.course_id)
    if not students:
        raise ServiceError("No active students are enrolled in this course.")

    session.status, session.started_at, session.model_id = SessionStatus.RUNNING, now, model.id
    session.rules = rules.as_dict()
    for student in students:
        db.session.add(AttendanceRecord(session_id=session.id, student_id=student.id))
    audit("session.started", user_id=actor.id, entity="session", entity_id=session.id,
          details={"students": len(students), "model_version": model.version}, ip_address=ip)
    try:
        db.session.commit()
    except IntegrityError as exc:  # e.g. a double click: the unique keys refuse duplicate rows
        db.session.rollback()
        raise ServiceError("This session was already started.") from exc
    launch_engine(session, actor=actor)


class DbSink:
    """Saves what the engine learns. Runs in the camera thread, inside an app context.

    If the database is briefly unreachable, writes wait in `pending` and are retried with the next one.
    """

    def __init__(self, session_id: int) -> None:
        self.session_id = session_id
        self.round_ids: dict[int, int] = {}
        self.pending: list = []

    def _do(self, write) -> None:
        self.pending.append(write)
        while self.pending:
            try:
                self.pending[0]()
                db.session.commit()
            except Exception:  # noqa: BLE001 - keep the evidence, try again on the next write
                db.session.rollback()
                current_app.logger.exception("Session %s: database write failed; will retry", self.session_id)
                return
            self.pending.pop(0)

    def round_opened(self, round_no: int, at: datetime) -> None:
        def write():
            existing = db.session.scalar(db.select(VerificationRound).filter_by(session_id=self.session_id,
                                                                                round_no=round_no))
            row = existing or VerificationRound(session_id=self.session_id, round_no=round_no, started_at=at)
            db.session.add(row)
            db.session.flush()
            self.round_ids[round_no] = row.id
        self._do(write)

    def round_closed(self, round_no: int, at: datetime, state: RoundState, faces: int,
                     sightings: dict[int, Sighting]) -> None:
        def write():
            row = db.session.scalar(db.select(VerificationRound).filter_by(session_id=self.session_id,
                                                                           round_no=round_no))
            row.ended_at, row.state, row.faces_detected = at, state, faces
            for student_id, s in sightings.items():
                db.session.add(RoundSighting(round_id=row.id, student_id=student_id, first_at=s.first_at,
                                             best_distance=s.best_distance, confirmations=s.confirmations))
                record = db.session.scalar(db.select(AttendanceRecord).filter_by(session_id=self.session_id,
                                                                                 student_id=student_id))
                if record is not None and (record.last_seen_at is None or s.first_at > record.last_seen_at):
                    record.last_seen_at = s.first_at
        self._do(write)

    def arrived(self, student_id: int, at: datetime) -> None:
        def write():
            record = db.session.scalar(db.select(AttendanceRecord).filter_by(session_id=self.session_id,
                                                                             student_id=student_id))
            if record is not None and record.arrival_at is None:
                record.arrival_at = at
                record.last_seen_at = record.last_seen_at or at
        self._do(write)


def launch_engine(session: ClassSession, *, actor: User) -> None:
    """Start (or, after a restart, resume) the camera and the engine for a running session."""
    app = current_app._get_current_object()
    model = db.session.get(RecognitionModel, session.model_id)
    recogniser = LBPHRecogniser.load(training.models_folder() / model.file_name)
    rules = Rules.from_dict(session.rules)
    students = {str(s.id): s for s in _roster(session.course_id) if s.has_consent}

    # Resume support: rounds left open by a crash are not counted; numbering continues.
    for r in db.session.scalars(db.select(VerificationRound).filter_by(session_id=session.id,
                                                                     state=RoundState.OPEN)):
        r.state, r.ended_at = RoundState.INVALID, r.ended_at or utcnow()
    db.session.commit()
    last_round = db.session.scalar(db.select(db.func.max(VerificationRound.round_no))
                                   .filter_by(session_id=session.id)) or 0
    arrived = {str(r.student_id): r.arrival_at for r in session.records if r.arrival_at is not None}

    def predict(face):
        p = recogniser.predict(face)
        return p.person, p.distance

    engine = SessionEngine(
        started_at=session.started_at, ends_at=session.scheduled_end, rules=rules, sink=DbSink(session.id),
        detect=detector_from_config(app.config).detect, predict=predict, now=utcnow, roster=set(students),
        labels={sid: s.full_name.split(" ")[0] for sid, s in students.items()},
        resume_round_no=last_round, arrived=arrived)

    def in_app_context(run):
        with app.app_context():
            try:
                run()
            finally:
                db.session.remove()

    try:
        get_worker(app).start(engine, JobInfo("session", session.id, actor.id), wrap=in_app_context)
    except CameraBusy as exc:
        raise ServiceError(str(exc)) from exc


def engine_running(session: ClassSession) -> bool:
    worker = get_worker(current_app)
    return bool(worker.busy and worker.info and worker.info.kind == "session" and worker.info.owner == session.id)


def live_status(session: ClassSession) -> dict:
    """What the live page polls: round, countdown, camera health and each student's state."""
    worker = get_worker(current_app)
    running = engine_running(session)
    live = worker.job.status if running else None
    now = utcnow()
    rules = Rules.from_dict(session.rules or {})
    students = []
    records = db.session.execute(
        db.select(AttendanceRecord, Student).join(Student, AttendanceRecord.student_id == Student.id)
        .where(AttendanceRecord.session_id == session.id).order_by(Student.full_name)).all()
    for record, student in records:
        key = str(student.id)
        arrival = (live.arrived.get(key) if live else None) or record.arrival_at
        last = (live.last_seen.get(key) if live else None) or record.last_seen_at
        late = None
        if arrival is not None:
            from ..attendance.rules import minutes_late
            late = minutes_late(arrival, session.scheduled_start)
        students.append({
            "id": student.id, "name": student.full_name, "index": student.index_number,
            "arrived": arrival.strftime("%H:%M") if arrival else None,
            "last_seen": last.strftime("%H:%M:%S") if last else None,
            "late_minutes": late if late is not None and late > rules.grace_minutes else None,
        })
    data = {"engine": "running" if running else "stopped", "students": students,
            "checked_in": sum(1 for s in students if s["arrived"]), "total": len(students)}
    if live:
        data.update({"round_no": live.round_no, "round_open": live.round_open,
                     "seconds_to_next": (max(0, int((live.next_round_at - now).total_seconds()))
                                         if live.next_round_at else None),
                     "camera_ok": live.camera_ok, "camera_message": live.camera_message,
                     "notes": live.notes[-5:], "state": live.state})
    elif session.status == SessionStatus.RUNNING:
        data.update({"camera_ok": False,
                     "camera_message": worker.error or "The camera is not running for this session. Click Resume."})
    return data


# ---------- end and score ----------

def end_session(session: ClassSession, *, actor: User, ip: str | None = None) -> dict[str, int]:
    """Stop the camera and score every student. Returns counts per computed status."""
    if session.status != SessionStatus.RUNNING:
        raise ServiceError("Only a running session can be ended.")
    worker = get_worker(current_app)
    if engine_running(session):
        worker.stop(wait=10)
    now = utcnow()
    for r in db.session.scalars(db.select(VerificationRound).filter_by(session_id=session.id,
                                                                     state=RoundState.OPEN)):
        r.state, r.ended_at = RoundState.INVALID, r.ended_at or now
    session.status, session.ended_at = SessionStatus.ENDED, now
    counts = _score_all(session)
    audit("session.ended", user_id=actor.id, entity="session", entity_id=session.id, details=counts,
          ip_address=ip)
    db.session.commit()
    return counts


def _score_all(session: ClassSession) -> dict[str, int]:
    db.session.flush()
    rules = Rules.from_dict(session.rules)
    valid = [RoundInfo(r.round_no, r.ended_at) for r in db.session.scalars(
        db.select(VerificationRound).filter_by(session_id=session.id, state=RoundState.VALID)
        .order_by(VerificationRound.round_no))]
    seen_by_student: dict[int, set[int]] = {}
    for student_id, round_no in db.session.execute(
            db.select(RoundSighting.student_id, VerificationRound.round_no)
            .join(VerificationRound, RoundSighting.round_id == VerificationRound.id)
            .where(VerificationRound.session_id == session.id)):
        seen_by_student.setdefault(student_id, set()).add(round_no)
    model = db.session.get(RecognitionModel, session.model_id) if session.model_id else None
    in_model = training.model_students(model) if model else None
    student_ids = [record.student_id for record in session.records]
    students = {s.id: s for s in db.session.scalars(
        db.select(Student).where(Student.id.in_(student_ids)))} if student_ids else {}

    counts: dict[str, int] = {}
    for record in session.records:
        student = students[record.student_id]
        if not student.has_consent:
            reason = ("Consent withdrawn: mark attendance manually"
                      if student.current_consent == ConsentStatus.WITHDRAWN else
                      "Not in the recognition model (no consent or no face images): mark manually")
            outcome = Outcome(AttendanceStatus.REVIEW, None, 0, len(valid), reason=reason)
        elif in_model is not None and str(record.student_id) not in in_model and record.arrival_at is None:
            outcome = Outcome(AttendanceStatus.REVIEW, None, 0, len(valid),
                              reason="Not in the recognition model (no consent or no face images): mark manually")
        else:
            outcome = score(record.arrival_at, seen_by_student.get(record.student_id, set()), valid,
                            session.scheduled_start, rules)
        record.computed_status = record.final_status = outcome.status
        record.minutes_late, record.left_early_flag = outcome.minutes_late, outcome.left_early
        record.rounds_seen, record.rounds_eligible = outcome.rounds_seen, outcome.rounds_eligible
        record.review_reason = outcome.reason if outcome.status == AttendanceStatus.REVIEW else None
        record.status_source = StatusSource.AUTO
        counts[outcome.status.value] = counts.get(outcome.status.value, 0) + 1
    return counts


# ---------- review ----------

def decide(record: AttendanceRecord, status: AttendanceStatus, *, reason: str | None, actor: User,
           ip: str | None = None) -> None:
    """Lecturer (or admin) sets a final result. A reason is required to change an automatic result."""
    session = record.session
    if session.status != SessionStatus.ENDED:
        raise ServiceError("Results can only be changed after the session ends and before it is finalised.")
    if status not in FINAL_CHOICES:
        raise ServiceError("Choose PRESENT, LATE or ABSENT.")
    reason = (reason or "").strip() or None
    if reason and (len(reason) > 255 or any(ch in reason for ch in "<>{}")):
        raise ServiceError("Keep the reason under 255 characters, without < > { }.")
    overriding = record.computed_status != AttendanceStatus.REVIEW and status != record.computed_status
    if overriding and not reason:
        raise ServiceError("Give a reason for changing an automatic result.")
    if status == AttendanceStatus.LATE and record.minutes_late is None:
        record.minutes_late = 0
    previous = record.final_status
    record.final_status = status
    record.status_source = StatusSource.ADMIN if actor.role == Role.ADMIN else StatusSource.LECTURER
    record.decided_by, record.decided_at, record.override_reason = actor.id, utcnow(), reason
    audit("attendance.decided", user_id=actor.id, entity="attendance", entity_id=record.id,
          details={"from": previous.value, "to": status.value, "override": overriding}, ip_address=ip)
    db.session.commit()


# ---------- finalise ----------

SMS_LIMIT = 160  # one SMS credit
_SMS_MAP = str.maketrans({"ɛ": "e", "Ɛ": "E", "ɔ": "o", "Ɔ": "O",
                          "’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-"})


def _sms_safe(text: str) -> str:
    """Keep the message in the 160-character GSM alphabet, even for Ghanaian names."""
    text = text.translate(_SMS_MAP)
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")


def _sms_text(course: Course, session: ClassSession, record: AttendanceRecord, student: Student,
              correction: bool = False) -> str:
    """Plan 7: name, index number, course, date and result, in one 160-character SMS."""
    when = session.scheduled_start.strftime("%d %b %Y %H:%M")
    result = _sms_safe(record.final_status.value.upper())
    if record.final_status == AttendanceStatus.LATE:
        result += f" ({record.minutes_late or 0} min)"
    head = "KTU Attendance CORRECTION: " if correction else "KTU Attendance: "
    name = _sms_safe(student.full_name)
    tail = f" ({_sms_safe(student.index_number)}), {_sms_safe(course.code)}, {when}: {result}. " \
           "Queries: your lecturer."
    room = SMS_LIMIT - len(head) - len(tail)
    name = name if len(name) <= room else name[:max(room - 1, 1)] + "."
    text = _sms_safe(f"{head}{name}{tail}")
    return text if len(text) <= SMS_LIMIT else text.replace(" Queries: your lecturer.", "")


def _summary_text(course: Course, session: ClassSession, rows: list[tuple[AttendanceRecord, Student]]) -> str:
    by = {s: [(r, st) for r, st in rows if r.final_status == s] for s in FINAL_CHOICES}
    lines = [f"Attendance summary: {course.code} {course.title}",
             f"Session: {session.scheduled_start:%d %b %Y %H:%M} to {session.scheduled_end:%H:%M}", "",
             f"Present: {len(by[AttendanceStatus.PRESENT])}   Late: {len(by[AttendanceStatus.LATE])}   "
             f"Absent: {len(by[AttendanceStatus.ABSENT])}   Total: {len(rows)}"]
    if by[AttendanceStatus.LATE]:
        lines += ["", "Late:"] + [f"  {st.index_number} {st.full_name}: {r.minutes_late or 0} min late"
                                  for r, st in by[AttendanceStatus.LATE]]
    if by[AttendanceStatus.ABSENT]:
        lines += ["", "Absent:"] + [f"  {st.index_number} {st.full_name}" for r, st in by[AttendanceStatus.ABSENT]]
    return "\n".join(lines)


def _strip_correction(body: str | None) -> str:
    return (body or "").replace("KTU Attendance CORRECTION: ", "KTU Attendance: ").removeprefix("CORRECTED SUMMARY\n\n")


def _queue(session: ClassSession, *, student_id: int | None, channel: Channel, kind: NotificationKind,
           recipient: str, body: str, correction_body: str) -> bool:
    """Queue one message. After a reopen, the earlier row is reused (the unique key allows one per recipient):
    an unchanged result that already went out is not sent again; a changed one is sent as a correction."""
    row = db.session.scalar(db.select(NotificationOutbox).filter_by(session_id=session.id, kind=kind,
                                                                    recipient=recipient))
    if row is None:
        db.session.add(NotificationOutbox(session_id=session.id, student_id=student_id, channel=channel, kind=kind,
                                          recipient=recipient, body=body))
        return True
    went_out = row.status not in (NotificationStatus.CANCELLED,)
    if _strip_correction(row.body) == body and went_out:
        return False  # the recipient already has the right result
    row.body = correction_body if went_out and row.sent_at is not None else body
    row.status, row.attempts, row.next_attempt_at = NotificationStatus.QUEUED, 0, utcnow()
    row.provider_message_id = row.sent_at = row.last_error = None
    return True


def finalise(session: ClassSession, *, actor: User, ip: str | None = None) -> int:
    """Lock the results and queue one SMS per student plus one summary email. Returns messages queued.

    After an admin reopen, only students whose result changed get a CORRECTION SMS, and the lecturer gets a
    corrected summary."""
    if session.status != SessionStatus.ENDED:
        raise ServiceError("Only an ended session can be finalised.")
    rows = db.session.execute(
        db.select(AttendanceRecord, Student).join(Student, AttendanceRecord.student_id == Student.id)
        .where(AttendanceRecord.session_id == session.id).order_by(Student.full_name)).all()
    waiting = sum(1 for r, _ in rows if r.final_status not in FINAL_CHOICES)
    if waiting:
        raise ServiceError(f"{waiting} student{'s' if waiting != 1 else ''} still need{'s' if waiting == 1 else ''} "
                           "a decision.")
    course = db.session.get(Course, session.course_id)
    lecturer = db.session.get(User, session.lecturer_id)
    queued = 0
    try:
        session.status, session.finalised_at = SessionStatus.FINALISED, utcnow()
        for record, student in rows:
            queued += _queue(session, student_id=student.id, channel=Channel.SMS,
                             kind=NotificationKind.SMS_STUDENT_RESULT, recipient=student.phone_number,
                             body=_sms_text(course, session, record, student),
                             correction_body=_sms_text(course, session, record, student, correction=True))
        summary = _summary_text(course, session, rows)
        queued += _queue(session, student_id=None, channel=Channel.EMAIL, kind=NotificationKind.EMAIL_LECTURER_SUMMARY,
                         recipient=lecturer.email, body=summary, correction_body="CORRECTED SUMMARY\n\n" + summary)
        audit("session.finalised", user_id=actor.id, entity="session", entity_id=session.id,
              details={"messages": queued}, ip_address=ip)
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        raise ServiceError("This session was already finalised.") from exc
    except Exception:
        db.session.rollback()
        raise
    return queued


def reopen(session: ClassSession, *, actor: User, reason: str, ip: str | None = None) -> int:
    """Admin only (plan 5.4): unlock a finalised session so results can be corrected.

    Messages not yet sent are cancelled, because they may carry the old result. Finalising again sends
    corrections to the students whose result changed. Returns how many messages were cancelled."""
    if actor.role != Role.ADMIN:
        raise ServiceError("Only an admin can reopen a finalised session.")
    if session.status != SessionStatus.FINALISED:
        raise ServiceError("Only a finalised session can be reopened.")
    reason = (reason or "").strip()
    if not 5 <= len(reason) <= 255 or any(ch in reason for ch in "<>{}"):
        raise ServiceError("Give a reason of 5 to 255 characters, without < > { }.")
    pending = db.session.scalars(db.select(NotificationOutbox).where(
        NotificationOutbox.session_id == session.id,
        NotificationOutbox.status.in_((NotificationStatus.QUEUED, NotificationStatus.FAILED)))).all()
    for row in pending:
        row.status = NotificationStatus.CANCELLED
    session.status, session.finalised_at = SessionStatus.ENDED, None
    audit("session.reopened", user_id=actor.id, entity="session", entity_id=session.id,
          details={"reason": reason, "cancelled_messages": len(pending)}, ip_address=ip)
    db.session.commit()
    return len(pending)
