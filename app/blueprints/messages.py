"""The message log: every SMS and email, its status, and Retry (plan section 7)."""

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user

from .. import validation
from ..auth import role_required
from ..auth.forms import ConfirmForm
from ..extensions import db
from ..models import (Channel, ClassSession, Course, NotificationOutbox, NotificationStatus, Role, Student, audit)
from ..notify import outbox
from ..notify.senders import build_senders
from ..workers.notify_worker import get_notify_worker

bp = Blueprint("messages", __name__, url_prefix="/messages")
PAGE_SIZE = 50


@bp.get("/")
@role_required(Role.ADMIN, Role.LECTURER)
def list_messages():
    status = request.args.get("status", "")
    session_id = request.args.get("session_id", type=int)
    page = max(request.args.get("page", 1, type=int), 1)
    query = (db.select(NotificationOutbox, ClassSession, Course, Student)
             .join(ClassSession, NotificationOutbox.session_id == ClassSession.id)
             .join(Course, ClassSession.course_id == Course.id)
             .outerjoin(Student, NotificationOutbox.student_id == Student.id))
    if not current_user.is_admin:
        query = query.where(ClassSession.lecturer_id == current_user.id)
    if status == "problem":
        query = query.where(NotificationOutbox.status.in_(outbox.PROBLEM))
    elif status:
        try:
            query = query.where(NotificationOutbox.status == NotificationStatus(status))
        except ValueError:
            abort(400)
    if session_id:
        query = query.where(NotificationOutbox.session_id == session_id)
    total = db.session.scalar(db.select(db.func.count()).select_from(query.subquery()))
    pages = max(1, -(-total // PAGE_SIZE))
    page = min(page, pages)
    rows = db.session.execute(query.order_by(NotificationOutbox.id.desc())
                              .limit(PAGE_SIZE).offset((page - 1) * PAGE_SIZE)).all()
    sms, email = build_senders(current_app.config, current_app.instance_path)
    return render_template("messages/list.html", rows=rows, status=status, session_id=session_id, page=page,
                           pages=pages, total=total, counts=outbox.counts(user=current_user),
                           statuses=list(NotificationStatus), sms_name=sms.name if sms else None,
                           email_name=email.name if email else None, form=ConfirmForm(),
                           max_attempts=outbox.MAX_ATTEMPTS)


@bp.post("/<int:message_id>/retry")
@role_required(Role.ADMIN, Role.LECTURER)
def retry(message_id: int):
    if not ConfirmForm().validate_on_submit():
        abort(400)
    row = db.session.get(NotificationOutbox, message_id) or abort(404)
    if not outbox.can_see(current_user, row):
        abort(403)
    try:
        outbox.retry(row, actor=current_user, ip=request.remote_addr)
    except ValueError as exc:
        flash(str(exc), "error")
    else:
        worker = get_notify_worker(current_app)
        if worker is not None:
            worker.wake()
        flash("The message will be sent again shortly.", "success")
    back = request.form.get("back", "")
    if not back.startswith("/") or back.startswith("//") or "\\" in back:  # only pages of this app
        back = url_for("messages.list_messages")
    return redirect(back)


@bp.post("/test")
@role_required(Role.ADMIN)
def send_test():
    """Send one test SMS or email straight away, to check the settings in .env."""
    if not ConfirmForm().validate_on_submit():
        abort(400)
    channel = request.form.get("channel")
    to = (request.form.get("to") or "").strip()
    sms, email = build_senders(current_app.config, current_app.instance_path)
    try:
        if channel == Channel.SMS.value:
            if sms is None:
                raise ValueError("SMS sending is off. Set SMS_PROVIDER in .env and restart the app.")
            to = validation.phone_number(to)
            result = sms.send(to, "KTU Attendance: test message. If you can read this, SMS sending works.")
        elif channel == Channel.EMAIL.value:
            if email is None:
                raise ValueError("Email sending is off. Set EMAIL_PROVIDER in .env and restart the app.")
            to = validation.email(to, required=True)
            result = email.send(to, "KTU Attendance: test email",
                                "This is a test from the KTU Attendance system. If you can read it, email works.")
        else:
            abort(400)
    except ValueError as exc:
        flash(str(exc), "error")
        return redirect(url_for("messages.list_messages"))
    audit("notification.test", user_id=current_user.id, entity="notification",
          details={"channel": channel, "ok": result.ok}, ip_address=request.remote_addr)
    db.session.commit()
    if result.ok:
        flash(f"Test {channel} accepted by {('the gateway' if channel == 'sms' else 'the mail server')}. "
              "Check that it arrives.", "success")
    else:
        flash(f"Test {channel} failed: {result.error}", "error")
    return redirect(url_for("messages.list_messages"))
