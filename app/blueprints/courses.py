"""Courses: admins manage all; lecturers see only their own (plan section 2.1)."""

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user

from ..auth import role_required
from ..auth.forms import ConfirmForm
from ..extensions import db
from ..models import AcademicLevel, Course, Enrolment, Programme, Role, Student
from ..services import ServiceError, courses as course_service
from .forms import CourseForm, EnrolForm

bp = Blueprint("courses", __name__, url_prefix="/courses")


def _course_for_current_user(course_id: int) -> Course:
    """Fetch a course, refusing lecturers who do not teach it."""
    course = db.session.get(Course, course_id)
    if course is None:
        abort(404)
    if current_user.role == Role.LECTURER and course.lecturer_id != current_user.id:
        abort(403)
    return course


def _academic_choices(form: CourseForm) -> None:
    programmes = db.session.scalars(db.select(Programme).order_by(Programme.name)).all()
    levels = db.session.scalars(db.select(AcademicLevel).order_by(AcademicLevel.number)).all()
    form.programme_id.choices = [(0, "Not set")] + [(p.id, p.name) for p in programmes]
    form.level_id.choices = [(0, "Not set")] + [(l.id, l.name) for l in levels]


def _lecturer_choices(form: CourseForm, course: Course | None = None) -> None:
    lecturers = course_service.active_lecturers()
    form.lecturer_id.choices = [(0, "Choose a lecturer")] + [(u.id, f"{u.full_name} ({u.email})") for u in lecturers]
    active_ids = {u.id for u in lecturers}
    if course and course.lecturer_id and course.lecturer_id not in active_ids:
        name = course.lecturer.full_name if course.lecturer else f"User #{course.lecturer_id}"
        form.lecturer_id.choices.append((course.lecturer_id, f"{name} (inactive)"))


@bp.get("/")
@role_required(Role.ADMIN, Role.LECTURER)
def list_courses():
    query = db.select(Course).order_by(Course.is_active.desc(), Course.code)
    if current_user.role == Role.LECTURER:
        query = query.filter_by(lecturer_id=current_user.id)
    courses = db.session.scalars(query).all()
    counts = dict(db.session.execute(
        db.select(Enrolment.course_id, db.func.count()).group_by(Enrolment.course_id)).all())
    return render_template("courses/list.html", courses=courses, counts=counts)


@bp.route("/new", methods=["GET", "POST"])
@role_required(Role.ADMIN)
def create_course():
    form = CourseForm()
    _lecturer_choices(form)
    _academic_choices(form)
    if form.validate_on_submit():
        try:
            course = course_service.save_course(
                actor=current_user, code=form.code.data, title=form.title.data, lecturer_id=form.lecturer_id.data,
                programme=form.programme.data, level=form.level.data, programme_id=form.programme_id.data,
                level_id=form.level_id.data, ip=request.remote_addr)
        except ServiceError as exc:
            flash(str(exc), "error")
        else:
            flash(f"Course {course.code} created.", "success")
            return redirect(url_for("courses.view_course", course_id=course.id))
    return render_template("courses/form.html", form=form, course=None)


@bp.route("/<int:course_id>/edit", methods=["GET", "POST"])
@role_required(Role.ADMIN)
def edit_course(course_id: int):
    course = _course_for_current_user(course_id)
    form = CourseForm(obj=course)
    _lecturer_choices(form, course)
    _academic_choices(form)
    if form.validate_on_submit():
        try:
            course_service.save_course(
                actor=current_user, course=course, code=form.code.data, title=form.title.data,
                lecturer_id=form.lecturer_id.data, programme=form.programme.data, level=form.level.data,
                programme_id=form.programme_id.data, level_id=form.level_id.data, ip=request.remote_addr)
        except ServiceError as exc:
            db.session.rollback()
            flash(str(exc), "error")
        else:
            flash(f"Course {course.code} saved.", "success")
            return redirect(url_for("courses.view_course", course_id=course.id))
    return render_template("courses/form.html", form=form, course=course)


@bp.get("/<int:course_id>")
@role_required(Role.ADMIN, Role.LECTURER)
def view_course(course_id: int):
    course = _course_for_current_user(course_id)
    students = db.session.scalars(
        db.select(Student).join(Enrolment).filter(Enrolment.course_id == course.id)
        .order_by(Student.full_name)).all()
    return render_template("courses/view.html", course=course, students=students,
                           enrol_form=EnrolForm(), confirm_form=ConfirmForm())


@bp.post("/<int:course_id>/active")
@role_required(Role.ADMIN)
def toggle_course(course_id: int):
    if not ConfirmForm().validate_on_submit():
        abort(400)
    course = _course_for_current_user(course_id)
    course_service.set_course_active(course, not course.is_active, actor=current_user, ip=request.remote_addr)
    flash(f"Course {course.code} {'reactivated' if course.is_active else 'deactivated'}.", "success")
    return redirect(url_for("courses.view_course", course_id=course.id))


@bp.post("/<int:course_id>/enrol")
@role_required(Role.ADMIN)
def enrol_students(course_id: int):
    course = _course_for_current_user(course_id)
    form = EnrolForm()
    if form.validate_on_submit():
        enrolled, problems = course_service.enrol(course, form.index_numbers.data.splitlines(),
                                                  actor=current_user, ip=request.remote_addr)
        if enrolled:
            flash(f"{len(enrolled)} student{'s' if len(enrolled) != 1 else ''} enrolled in {course.code}.", "success")
        if problems:
            shown = "; ".join(problems[:10]) + (f"; and {len(problems) - 10} more" if len(problems) > 10 else "")
            flash(f"Not enrolled: {shown}.", "warning")
    else:
        flash("Type at least one index number.", "error")
    return redirect(url_for("courses.view_course", course_id=course.id))


@bp.post("/<int:course_id>/students/<int:student_id>/remove")
@role_required(Role.ADMIN)
def unenrol_student(course_id: int, student_id: int):
    if not ConfirmForm().validate_on_submit():
        abort(400)
    course = _course_for_current_user(course_id)
    student = db.session.get(Student, student_id) or abort(404)
    try:
        course_service.unenrol(course, student, actor=current_user, ip=request.remote_addr)
        flash(f"{student.full_name} removed from {course.code}.", "success")
    except ServiceError as exc:
        flash(str(exc), "error")
    return redirect(url_for("courses.view_course", course_id=course.id))
