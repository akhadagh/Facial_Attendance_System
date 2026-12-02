"""Home page, dashboard and health check."""

from flask import Blueprint, current_app, jsonify, redirect, render_template, url_for
from flask_login import current_user
from sqlalchemy import text

from ..auth import role_required
from ..extensions import db
from ..models import Course, Role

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
    return render_template("dashboard.html", course_count=db.session.scalar(query))


@bp.get("/health")
def health():
    """Report whether the app can reach its database. Used by the setup checks. Public, shows no data."""
    try:
        db.session.execute(text("SELECT 1"))
        database = "ok"
        status = 200
    except Exception:  # noqa: BLE001 - any failure means "not reachable"
        current_app.logger.exception("Health check: database not reachable")
        database = "unreachable"
        status = 503
    return jsonify(app="ok", database=database), status
