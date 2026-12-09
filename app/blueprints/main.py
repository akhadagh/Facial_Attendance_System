"""Home page, dashboard and health check."""

from flask import Blueprint, current_app, jsonify, redirect, render_template, url_for
from flask_login import current_user
from sqlalchemy import text

from ..auth import role_required
from ..extensions import db
from ..notify import outbox
from datetime import timedelta

from ..models import (AttendanceRecord, AttendanceStatus, ClassSession, Consent, ConsentStatus, Course, Role,
                      SessionStatus, Student, StudentStatus, utcnow)
from ..services.students import model_needs_retraining

bp = Blueprint("main", __name__)


@bp.get("/")
def index():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))
    return redirect(url_for("auth.login"))


@bp.get("/dashboard")
@role_required(Role.ADMIN, Role.LECTURER)
def dashboard():
    query = db.select(db.func.count()).select_from(Course).filter_by(is_active=True)
    if current_user.role == Role.LECTURER:
        query = query.filter_by(lecturer_id=current_user.id)  # lecturers see only their own courses
    stats = {"courses": db.session.scalar(query)}
    sessions = db.select(db.func.count()).select_from(ClassSession)
    if current_user.role == Role.LECTURER:
        sessions = sessions.filter_by(lecturer_id=current_user.id)
    today = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    stats["today"] = db.session.scalar(sessions.where(ClassSession.scheduled_start >= today,
                                                      ClassSession.scheduled_start < today + timedelta(days=1),
                                                      ClassSession.status != SessionStatus.CANCELLED))
    stats["to_review"] = db.session.scalar(sessions.filter_by(status=SessionStatus.ENDED))
    if current_user.role == Role.ADMIN:
        stats["students"] = db.session.scalar(
            db.select(db.func.count()).select_from(Student).filter_by(status=StudentStatus.ACTIVE))
        newest = db.select(db.func.max(Consent.id)).group_by(Consent.student_id).scalar_subquery()
        with_consent = db.session.scalar(
            db.select(db.func.count()).select_from(Consent).join(Student)
            .where(Consent.id.in_(newest), Consent.status == ConsentStatus.GIVEN,
                   Student.status == StudentStatus.ACTIVE))
        stats["without_consent"] = stats["students"] - with_consent
        stats["retrain"] = model_needs_retraining()
    stats["message_problems"] = outbox.needs_attention(current_user)

    # Recent attendance activity for the dashboard, scoped to a lecturer's own sessions.
    recent_query = (
        db.select(AttendanceRecord, Student, ClassSession)
        .join(Student, AttendanceRecord.student_id == Student.id)
        .join(ClassSession, AttendanceRecord.session_id == ClassSession.id)
    )
    if current_user.role == Role.LECTURER:
        recent_query = recent_query.where(ClassSession.lecturer_id == current_user.id)
    recent = db.session.execute(recent_query.order_by(AttendanceRecord.id.desc()).limit(5)).all()
    stats["recent_students"] = [
        {
            "id": st.id,
            "full_name": st.full_name,
            "index_number": st.index_number,
            "session_id": session.id,
            "status": (record.final_status
                       if record.final_status != AttendanceStatus.PENDING
                       else record.computed_status).value,
        }
        for record, st, session in recent
    ]

    hour = utcnow().hour
    greeting = "Good morning" if hour < 12 else ("Good afternoon" if hour < 17 else "Good evening")
    return render_template("dashboard.html", stats=stats, greeting=greeting)


@bp.get("/credits")
def credits():
    """Public attribution for the educational photographs used in the interface."""
    return render_template("credits.html")


@bp.get("/health")
def health():
    """Report whether the app can reach its database. Used by the setup checks. Public, shows no data."""
    from .. import schema

    try:
        db.session.execute(text("SELECT 1"))
        database = "ok"
        current = schema.is_current()
        schema_state = "current" if current else "behind"
        status = 200 if current else 503
    except Exception:  # noqa: BLE001 - any failure means "not reachable"
        current_app.logger.exception("Health check: database not reachable")
        database = "unreachable"
        schema_state = "unknown"
        status = 503
    return jsonify(app="ok", database=database, schema=schema_state), status
