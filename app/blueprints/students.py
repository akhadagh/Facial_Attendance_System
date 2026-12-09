"""Students: register, search, edit, deactivate, consent and enrolment (admin only)."""

from flask import Blueprint, Response, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import or_
from sqlalchemy.orm import aliased

from ..auth import role_required
from ..auth.forms import ConfirmForm
from ..extensions import db
from ..models import (AcademicLevel, AttendanceRecord, ClassGroup, ClassSession, Consent, ConsentStatus, Course,
                      Enrolment, FaceSample, Programme, Role, Student, StudentStatus, User, audit)
from ..services import ServiceError, courses as course_service, students as student_service
from .forms import ConsentForm, StudentForm, StudentImportForm

bp = Blueprint("students", __name__, url_prefix="/students")
PAGE_SIZE = 50


def _get_student(student_id: int) -> Student:
    return db.session.get(Student, student_id) or abort(404)


def _form_data(form: StudentForm) -> student_service.StudentData:
    return student_service.StudentData(
        index_number=form.index_number.data, full_name=form.full_name.data, phone_number=form.phone_number.data,
        email=form.email.data, programme=form.programme.data, class_group=form.class_group.data,
        programme_id=form.programme_id.data, level_id=form.level_id.data,
        class_group_id=form.class_group_id.data)


def _academic_choices(form: StudentForm) -> None:
    programmes = db.session.scalars(db.select(Programme).order_by(Programme.name)).all()
    levels = db.session.scalars(db.select(AcademicLevel).order_by(AcademicLevel.number)).all()
    groups = db.session.scalars(db.select(ClassGroup).order_by(ClassGroup.name)).all()
    form.programme_id.choices = [(0, "Not set")] + [(p.id, p.name) for p in programmes]
    form.level_id.choices = [(0, "Not set")] + [(l.id, l.name) for l in levels]
    form.class_group_id.choices = [(0, "Not set")] + [(g.id, g.name) for g in groups]


@bp.get("/")
@role_required(Role.ADMIN)
def list_students():
    q = (request.args.get("q") or "").strip()[:60]
    status = request.args.get("status", "active")
    consent = request.args.get("consent", "")
    page = max(1, request.args.get("page", 1, type=int))

    # Each student's current consent is their newest consent row (highest id).
    newer = aliased(Consent)
    latest = (db.select(db.func.max(newer.id)).where(newer.student_id == Student.id)
              .correlate(Student).scalar_subquery())
    query = db.select(Student, Consent.status).outerjoin(Consent, Consent.id == latest)
    if q:
        like = f"%{q.replace('%', '').replace('_', '')}%"
        query = query.where(or_(Student.index_number.ilike(like), Student.full_name.ilike(like),
                                Student.phone_number.ilike(like)))
    if status in ("active", "inactive"):
        query = query.where(Student.status == StudentStatus(status))
    if consent == "given":
        query = query.where(Consent.status == ConsentStatus.GIVEN)
    elif consent == "none":
        query = query.where(or_(Consent.status.is_(None), Consent.status == ConsentStatus.WITHDRAWN))

    total = db.session.scalar(db.select(db.func.count()).select_from(query.subquery()))
    rows = db.session.execute(query.order_by(Student.full_name).limit(PAGE_SIZE).offset((page - 1) * PAGE_SIZE)).all()
    ids = [s.id for s, _ in rows]
    samples = dict(db.session.execute(
        db.select(FaceSample.student_id, db.func.count()).where(FaceSample.student_id.in_(ids))
        .group_by(FaceSample.student_id)).all()) if ids else {}
    return render_template("students/list.html", rows=rows, samples=samples, q=q, status=status, consent=consent,
                           page=page, total=total, pages=max(1, -(-total // PAGE_SIZE)))


@bp.get("/export.csv")
@role_required(Role.ADMIN)
def export_csv():
    text = student_service.export_csv()
    audit("students.exported", user_id=current_user.id, entity="student", details={}, ip_address=request.remote_addr)
    db.session.commit()
    response = Response(text, mimetype="text/csv")
    response.headers["Content-Disposition"] = 'attachment; filename="students.csv"'
    response.headers["Cache-Control"] = "no-store"
    return response


@bp.route("/import", methods=["GET", "POST"])
@role_required(Role.ADMIN)
def import_csv():
    form = StudentImportForm()
    result = None
    if form.validate_on_submit():
        upload = form.file.data
        if not (upload and upload.filename or "").lower().endswith(".csv"):
            flash("Choose a CSV file.", "error")
        else:
            raw = upload.read(1_000_001)
            if len(raw) > 1_000_000:
                flash("The CSV file is larger than 1 MB.", "error")
            else:
                try:
                    text = raw.decode("utf-8-sig")
                except UnicodeDecodeError:
                    flash("The CSV must be UTF-8 encoded.", "error")
                else:
                    result = student_service.import_csv(text, actor=current_user, ip=request.remote_addr)
                    if result.errors:
                        flash("No students were imported. Fix the errors below and try again.", "error")
                    else:
                        flash(f"{result.imported} student(s) imported.", "success")
                        return redirect(url_for("students.list_students"))
    return render_template("students/import.html", form=form, result=result)


@bp.route("/new", methods=["GET", "POST"])
@role_required(Role.ADMIN)
def create_student():
    form = StudentForm()
    _academic_choices(form)
    if form.validate_on_submit():
        try:
            student = student_service.save_student(_form_data(form), actor=current_user, ip=request.remote_addr)
        except ServiceError as exc:
            db.session.rollback()
            flash(str(exc), "error")
        else:
            flash(f"Student {student.index_number} registered.", "success")
            return redirect(url_for("students.view_student", student_id=student.id))
    return render_template("students/form.html", form=form, student=None)


@bp.route("/<int:student_id>/edit", methods=["GET", "POST"])
@role_required(Role.ADMIN)
def edit_student(student_id: int):
    student = _get_student(student_id)
    form = StudentForm(obj=student)
    _academic_choices(form)
    if form.validate_on_submit():
        try:
            student_service.save_student(_form_data(form), actor=current_user, student=student,
                                         ip=request.remote_addr)
        except ServiceError as exc:
            db.session.rollback()
            flash(str(exc), "error")
        else:
            flash(f"Student {student.index_number} saved.", "success")
            return redirect(url_for("students.view_student", student_id=student.id))
    return render_template("students/form.html", form=form, student=student)


@bp.get("/<int:student_id>")
@role_required(Role.ADMIN)
def view_student(student_id: int):
    student = _get_student(student_id)
    enrolled = db.session.scalars(
        db.select(Course).join(Enrolment).where(Enrolment.student_id == student.id).order_by(Course.code)).all()
    available = db.session.scalars(
        db.select(Course).where(Course.is_active.is_(True), Course.id.not_in([c.id for c in enrolled] or [0]))
        .order_by(Course.code)).all()
    history = db.session.execute(
        db.select(AttendanceRecord, ClassSession, Course).join(ClassSession, AttendanceRecord.session_id == ClassSession.id)
        .join(Course, ClassSession.course_id == Course.id).where(AttendanceRecord.student_id == student.id)
        .order_by(ClassSession.scheduled_start.desc()).limit(50)).all()
    recorders = {u.id: u.full_name for u in db.session.scalars(
        db.select(User).where(User.id.in_([c.recorded_by for c in student.consents] or [0])))}
    return render_template("students/view.html", student=student, enrolled=enrolled, available=available,
                           history=history, recorders=recorders, sample_count=student_service.sample_count(student),
                           consent_form=ConsentForm(), confirm_form=ConfirmForm())


@bp.post("/<int:student_id>/status")
@role_required(Role.ADMIN)
def toggle_status(student_id: int):
    if not ConfirmForm().validate_on_submit():
        abort(400)
    student = _get_student(student_id)
    new = StudentStatus.INACTIVE if student.status == StudentStatus.ACTIVE else StudentStatus.ACTIVE
    student_service.set_student_status(student, new, actor=current_user, ip=request.remote_addr)
    flash(f"Student {student.index_number} {'reactivated' if new == StudentStatus.ACTIVE else 'deactivated'}.",
          "success")
    return redirect(url_for("students.view_student", student_id=student.id))


@bp.post("/<int:student_id>/consent")
@role_required(Role.ADMIN)
def give_consent(student_id: int):
    student = _get_student(student_id)
    form = ConsentForm()
    if not form.validate_on_submit():
        flash("Enter the consent form version.", "error")
    else:
        try:
            student_service.record_consent(student, actor=current_user, form_version=form.form_version.data,
                                           ip=request.remote_addr)
            flash(f"Consent recorded for {student.index_number}. Face capture is now allowed.", "success")
        except ServiceError as exc:
            flash(str(exc), "error")
    return redirect(url_for("students.view_student", student_id=student.id))


@bp.post("/<int:student_id>/consent/withdraw")
@role_required(Role.ADMIN)
def withdraw_consent(student_id: int):
    if not ConfirmForm().validate_on_submit():
        abort(400)
    student = _get_student(student_id)
    try:
        files = student_service.withdraw_consent(student, actor=current_user, ip=request.remote_addr)
    except ServiceError as exc:
        flash(str(exc), "error")
    else:
        message = f"Consent withdrawn for {student.index_number}. {files} face image{'s' if files != 1 else ''} deleted."
        if student_service.model_needs_retraining():
            message += " Retrain the recognition model before the next session."
        flash(message, "warning")
    return redirect(url_for("students.view_student", student_id=student.id))


@bp.post("/<int:student_id>/enrol")
@role_required(Role.ADMIN)
def enrol_in_course(student_id: int):
    if not ConfirmForm().validate_on_submit():
        abort(400)
    student = _get_student(student_id)
    course = db.session.get(Course, request.form.get("course_id", type=int) or 0)
    if course is None:
        flash("Choose a course.", "error")
    else:
        enrolled, problems = course_service.enrol(course, [student.index_number], actor=current_user,
                                                  ip=request.remote_addr)
        if enrolled:
            flash(f"Enrolled in {course.code}.", "success")
        else:
            flash(f"Not enrolled: {problems[0].split(': ', 1)[-1]}.", "error")
    return redirect(url_for("students.view_student", student_id=student.id))
