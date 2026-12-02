"""Attendance summaries, late-arrival reports and CSV downloads (admins and lecturers)."""

from datetime import date

from flask import Blueprint, Response, abort, flash, render_template, request
from flask_login import current_user

from ..auth import role_required
from ..extensions import db
from ..models import Course, Role
from ..services import reports

bp = Blueprint("reports", __name__, url_prefix="/reports")


def _filters() -> reports.Filters:
    f = reports.Filters.from_args(request.args)
    f.status = None  # reports always use finalised sessions
    if f.course_id:
        course = db.session.get(Course, f.course_id)
        if course is None or not reports.can_see_course(current_user, course):
            abort(404)
    return f


def _download(text: str, name: str, kind: str, filters: reports.Filters, rows: int) -> Response:
    reports.log_export(kind, actor=current_user, details={**filters.as_args(), "rows": rows}, ip=request.remote_addr)
    response = Response(text, mimetype="text/csv")
    response.headers["Content-Disposition"] = f'attachment; filename="{name}"'
    response.headers["Cache-Control"] = "no-store"
    return response


def _stamp(f: reports.Filters, course: Course | None) -> str:
    parts = [course.code.replace(" ", "") if course else "all-courses"]
    if f.date_from or f.date_to:
        parts.append(f"{f.date_from or ''}_to_{f.date_to or date.today()}")
    return "-".join(parts)


@bp.get("/")
@role_required(Role.ADMIN, Role.LECTURER)
def summary():
    f = _filters()
    for error in f.errors:
        flash(error, "error")
    course = db.session.get(Course, f.course_id) if f.course_id else None
    rows, sessions = reports.course_summary(current_user, f) if course and not f.errors else ([], 0)
    return render_template("reports/summary.html", filters=f, course=course, rows=rows, sessions=sessions,
                           courses=reports.visible_courses(current_user))


@bp.get("/summary.csv")
@role_required(Role.ADMIN, Role.LECTURER)
def summary_csv():
    f = _filters()
    if f.errors or not f.course_id:
        abort(400)
    course = db.session.get(Course, f.course_id)
    rows, _ = reports.course_summary(current_user, f)
    return _download(reports.summary_csv(rows), f"attendance-{_stamp(f, course)}.csv", "course_summary", f, len(rows))


@bp.get("/late")
@role_required(Role.ADMIN, Role.LECTURER)
def late():
    f = _filters()
    for error in f.errors:
        flash(error, "error")
    rows = [] if f.errors else reports.late_arrivals(current_user, f)
    return render_template("reports/late.html", filters=f, rows=rows, by_student=reports.late_by_student(rows),
                           courses=reports.visible_courses(current_user))


@bp.get("/late.csv")
@role_required(Role.ADMIN, Role.LECTURER)
def late_csv():
    f = _filters()
    if f.errors:
        abort(400)
    rows = reports.late_arrivals(current_user, f)
    course = db.session.get(Course, f.course_id) if f.course_id else None
    return _download(reports.late_csv(rows), f"late-arrivals-{_stamp(f, course)}.csv", "late_arrivals", f, len(rows))
