"""Class sessions: list, create, start, live view, end, review, finalise."""

import time
from datetime import datetime

from flask import (Blueprint, Response, abort, current_app, flash, jsonify, redirect, render_template, request,
                   url_for)
from flask_login import current_user

from ..auth import role_required
from ..auth.forms import ConfirmForm
from ..extensions import db
from ..models import (AttendanceRecord, AttendanceStatus, ClassSession, Course, CourseOffering, Role, SessionStatus,
                      Student, VerificationRound)
from ..services import ServiceError, academics as academic_service, reports, sessions as service
from ..workers.camera_worker import get_worker
from ..notify import outbox
from ..workers.notify_worker import get_notify_worker

bp = Blueprint("sessions", __name__, url_prefix="/sessions")
DT_FORMAT = "%Y-%m-%dT%H:%M"


def _session(session_id: int) -> ClassSession:
    session = db.session.get(ClassSession, session_id) or abort(404)
    if not service.can_manage(current_user, session):
        abort(403)
    return session


def _no_store(response):
    response.headers["Cache-Control"] = "no-store"
    return response


def _courses_for_user():
    query = db.select(Course).filter_by(is_active=True).order_by(Course.code)
    if current_user.role == Role.LECTURER:
        query = query.filter_by(lecturer_id=current_user.id)
    return db.session.scalars(query).all()


@bp.get("/")
@role_required(Role.ADMIN, Role.LECTURER)
def list_sessions():
    """Session history, newest first, with filters by course, dates and status."""
    filters = reports.Filters.from_args(request.args)
    for error in filters.errors:
        flash(error, "error")
    if filters.errors:
        filters = reports.Filters()
    page = request.args.get("page", 1, type=int)
    rows, pages = reports.session_history(current_user, filters, page)
    return render_template("sessions/list.html", rows=rows, filters=filters, page=min(max(page, 1), pages),
                           pages=pages, courses=reports.visible_courses(current_user), statuses=list(SessionStatus))


@bp.get("/<int:session_id>/export.csv")
@role_required(Role.ADMIN, Role.LECTURER)
def export(session_id: int):
    """The register of one session. Only once finalised, because results can change in review."""
    session = _session(session_id)
    if session.status != SessionStatus.FINALISED:
        abort(409)
    course = db.session.get(Course, session.course_id)
    text = reports.session_csv(session)
    reports.log_export("session", actor=current_user, details={"session_id": session.id}, ip=request.remote_addr)
    name = f"{course.code.replace(' ', '')}-{session.scheduled_start:%Y-%m-%d-%H%M}.csv"
    response = Response(text, mimetype="text/csv")
    response.headers["Content-Disposition"] = f'attachment; filename="{name}"'
    response.headers["Cache-Control"] = "no-store"
    return response


@bp.route("/new", methods=["GET", "POST"])
@role_required(Role.ADMIN, Role.LECTURER)
def create_session():
    offering = None
    offering_id = request.values.get("offering_id", type=int)
    if offering_id:
        offering = db.session.get(CourseOffering, offering_id) or abort(404)
        if not academic_service.can_manage_offering(current_user, offering):
            abort(403)
    courses = [offering.course] if offering is not None else _courses_for_user()
    form = ConfirmForm()
    values = request.form if request.method == "POST" else (
        {"course_id": offering.course_id} if offering is not None else {})
    if request.method == "POST" and form.validate_on_submit():
        course = offering.course if offering is not None else db.session.get(
            Course, request.form.get("course_id", type=int) or 0)
        try:
            if course is None or course not in courses:
                raise ServiceError("Choose one of your courses.")
            day = request.form.get("date", "")
            start = datetime.strptime(f"{day}T{request.form.get('start', '')}", DT_FORMAT)
            end = datetime.strptime(f"{day}T{request.form.get('end', '')}", DT_FORMAT)
        except ValueError:
            flash("Enter a date, a start time and an end time.", "error")
        except ServiceError as exc:
            flash(str(exc), "error")
        else:
            try:
                session = service.create_session(
                    course, scheduled_start=start, scheduled_end=end, title=request.form.get("title"),
                    actor=current_user, offering=offering,
                    classroom_id=offering.classroom_id if offering is not None else None,
                    ip=request.remote_addr)
            except ServiceError as exc:
                flash(str(exc), "error")
            else:
                flash(f"Session for {course.code} created.", "success")
                return redirect(url_for("sessions.view_session", session_id=session.id))
    expected = academic_service.enrolled_count(offering) if offering is not None else None
    return render_template("sessions/new.html", courses=courses, form=form, values=values, offering=offering,
                           expected=expected)


@bp.get("/<int:session_id>")
@role_required(Role.ADMIN, Role.LECTURER)
def view_session(session_id: int):
    session = _session(session_id)
    course = db.session.get(Course, session.course_id)
    rows = db.session.execute(
        db.select(AttendanceRecord, Student).join(Student, AttendanceRecord.student_id == Student.id)
        .where(AttendanceRecord.session_id == session.id)
        .order_by((AttendanceRecord.final_status == AttendanceStatus.REVIEW).desc(), Student.full_name)).all()
    rounds = db.session.scalars(db.select(VerificationRound).filter_by(session_id=session.id)
                                .order_by(VerificationRound.round_no)).all()
    counts = {}
    for record, _ in rows:
        counts[record.final_status.value] = counts.get(record.final_status.value, 0) + 1
    return render_template("sessions/view.html", session=session, course=course, rows=rows, rounds=rounds,
                           counts=counts, form=ConfirmForm(), engine_running=service.engine_running(session),
                           choices=service.FINAL_CHOICES, messages=outbox.counts(session_id=session.id))


def _post_action(session_id: int, action, success: str | None = None):
    if not ConfirmForm().validate_on_submit():
        abort(400)
    session = _session(session_id)
    try:
        result = action(session)
    except ServiceError as exc:
        flash(str(exc), "error")
    else:
        if success:
            flash(success.format(result=result), "success")
    return redirect(url_for("sessions.view_session", session_id=session.id))


@bp.post("/<int:session_id>/start")
@role_required(Role.ADMIN, Role.LECTURER)
def start(session_id: int):
    return _post_action(session_id, lambda s: service.start_session(s, actor=current_user, ip=request.remote_addr),
                        "Session started. The camera is on.")


@bp.post("/<int:session_id>/resume")
@role_required(Role.ADMIN, Role.LECTURER)
def resume(session_id: int):
    def action(s):
        if s.status != SessionStatus.RUNNING:
            raise ServiceError("Only a running session can be resumed.")
        if service.engine_running(s):
            raise ServiceError("The camera is already running for this session.")
        service.launch_engine(s, actor=current_user)
    return _post_action(session_id, action, "Camera resumed.")


@bp.post("/<int:session_id>/end")
@role_required(Role.ADMIN, Role.LECTURER)
def end(session_id: int):
    def action(s):
        counts = service.end_session(s, actor=current_user, ip=request.remote_addr)
        return counts.get("review", 0)
    return _post_action(session_id, action, "Session ended. {result} student(s) need your review.")


@bp.post("/<int:session_id>/cancel")
@role_required(Role.ADMIN, Role.LECTURER)
def cancel(session_id: int):
    return _post_action(session_id, lambda s: service.cancel_session(s, actor=current_user, ip=request.remote_addr),
                        "Session cancelled.")


@bp.post("/<int:session_id>/finalise")
@role_required(Role.ADMIN, Role.LECTURER)
def finalise(session_id: int):
    def action(s):
        queued = service.finalise(s, actor=current_user, ip=request.remote_addr)
        worker = get_notify_worker(current_app)
        if worker is not None:
            worker.wake()  # send now rather than at the next check
        return queued
    return _post_action(session_id, action, "Attendance finalised. {result} messages queued.")


@bp.post("/<int:session_id>/reopen")
@role_required(Role.ADMIN)
def reopen(session_id: int):
    return _post_action(session_id, lambda s: service.reopen(s, actor=current_user, reason=request.form.get("reason", ""),
                                                             ip=request.remote_addr),
                        "Session reopened. Correct the results, then finalise again; only changed results are re-sent.")


@bp.post("/<int:session_id>/records/<int:record_id>")
@role_required(Role.ADMIN, Role.LECTURER)
def decide(session_id: int, record_id: int):
    if not ConfirmForm().validate_on_submit():
        abort(400)
    session = _session(session_id)
    record = db.session.get(AttendanceRecord, record_id)
    if record is None or record.session_id != session.id:
        abort(404)
    try:
        status = AttendanceStatus(request.form.get("status", ""))
        service.decide(record, status, reason=request.form.get("reason"), actor=current_user,
                       ip=request.remote_addr)
    except ValueError as exc:
        flash(str(exc) if isinstance(exc, ServiceError) else "Choose PRESENT, LATE or ABSENT.", "error")
    else:
        flash("Result saved.", "success")
    return redirect(url_for("sessions.view_session", session_id=session.id) + f"#r{record.id}")


@bp.get("/<int:session_id>/live")
@role_required(Role.ADMIN, Role.LECTURER)
def live(session_id: int):
    return _no_store(jsonify(service.live_status(_session(session_id))))


@bp.get("/<int:session_id>/stream")
@role_required(Role.ADMIN, Role.LECTURER)
def stream(session_id: int):
    """Live camera preview (MJPEG) with boxes and names. Requires login; never stored."""
    session = _session(session_id)
    if not service.engine_running(session):
        abort(404)
    worker = get_worker(current_app)
    owner = session.id

    def frames():
        last_seq = -1
        while worker.busy and worker.info and worker.info.owner == owner:
            seq, jpeg = worker.preview()
            if jpeg is not None and seq != last_seq:
                last_seq = seq
                yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpeg + b"\r\n"
            time.sleep(0.2)  # about 5 pictures per second is enough for the preview

    return _no_store(Response(frames(), mimetype="multipart/x-mixed-replace; boundary=frame"))
