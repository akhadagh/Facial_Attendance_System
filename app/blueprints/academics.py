"""Academic management: structure, search, cascading filters and lecturer course lists.

Administrators manage the academic records; lecturers see only the offerings they are
assigned to. Every write is validated in app/services/academics.py and recorded in the
audit log. The recognition engine is not touched here.
"""

from __future__ import annotations

from flask import Blueprint, abort, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user

from ..auth import role_required
from ..extensions import db
from ..models import (AcademicLevel, AcademicYear, ClassGroup, Classroom, Course, CourseOffering, Department,
                      Faculty, LecturerCourseAllocation, LecturerProfile, Programme, Role, Semester, User)
from ..services import ServiceError, academics as service
from .academic_forms import (AcademicYearForm, AllocationForm, ClassGroupForm, ClassroomForm, DepartmentForm,
                             FacultyForm, LecturerProfileForm, LevelForm, OfferingForm, ProgrammeForm, SemesterForm)

bp = Blueprint("academics", __name__, url_prefix="/academics")


# --------------------------------------------------------------------------- helpers

def _get_or_404(model, row_id: int):
    row = db.session.get(model, row_id)
    if row is None:
        abort(404)
    return row


def _label_rows(rows, label, empty="—"):
    return [(0, empty)] + [(row.id, label(row)) for row in rows]


def _filter_chips(filters, options):
    """Readable chips for the active filters, each with the URL that removes just that filter."""
    chips = []
    if filters.query:
        args = filters.as_args()
        args.pop("q", None)
        chips.append({"label": f"Search: {filters.query}", "remove_args": args})
    for key, label in (("faculty", "Faculty"), ("department", "Department"), ("programme", "Programme"),
                       ("level", "Level"), ("academic_year", "Year"), ("semester", "Semester"),
                       ("course", "Course"), ("lecturer", "Lecturer"), ("class_group", "Class")):
        value = filters.value(key)
        if not value:
            continue
        match = next((o["label"] for o in options.get(key, []) if o["id"] == value), str(value))
        args = filters.as_args()
        args.pop(f"{key}_id", None)
        chips.append({"label": f"{label}: {match}", "remove_args": args})
    return chips


def _populate_department(form: DepartmentForm) -> None:
    form.faculty_id.choices = _label_rows(
        db.session.scalars(db.select(Faculty).filter_by(is_active=True).order_by(Faculty.name)).all(),
        lambda r: r.name, "Choose a faculty")


def _populate_programme(form: ProgrammeForm) -> None:
    form.department_id.choices = _label_rows(
        db.session.scalars(db.select(Department).filter_by(is_active=True).order_by(Department.name)).all(),
        lambda r: r.name, "Choose a department")


def _populate_semester(form: SemesterForm) -> None:
    form.academic_year_id.choices = _label_rows(
        db.session.scalars(db.select(AcademicYear).order_by(AcademicYear.name.desc())).all(),
        lambda r: r.name, "Choose an academic year")


def _populate_class_group(form: ClassGroupForm) -> None:
    form.programme_id.choices = _label_rows(
        db.session.scalars(db.select(Programme).filter_by(is_active=True).order_by(Programme.name)).all(),
        lambda r: r.name, "Choose a programme")
    form.level_id.choices = _label_rows(
        db.session.scalars(db.select(AcademicLevel).filter_by(is_active=True).order_by(AcademicLevel.number)).all(),
        lambda r: r.name, "Choose a level")


def _populate_lecturer(form: LecturerProfileForm, profile: LecturerProfile | None = None) -> None:
    form.department_id.choices = _label_rows(
        db.session.scalars(db.select(Department).filter_by(is_active=True).order_by(Department.name)).all(),
        lambda r: r.name, "No department")
    query = db.select(User).filter_by(role=Role.LECTURER).order_by(User.full_name)
    users = db.session.scalars(query).all()
    choices = [(0, "Not linked")]
    for user in users:
        linked_elsewhere = db.session.scalar(db.select(LecturerProfile).where(
            LecturerProfile.user_id == user.id, LecturerProfile.id != (profile.id if profile else 0)))
        if linked_elsewhere is None:
            choices.append((user.id, f"{user.full_name} ({user.email})"))
    form.user_id.choices = choices


def _populate_offering(form: OfferingForm, offering: CourseOffering | None = None) -> None:
    form.course_id.choices = _label_rows(
        db.session.scalars(db.select(Course).order_by(Course.is_active.desc(), Course.code)).all(),
        lambda r: f"{r.code}: {r.title}{'' if r.is_active else ' (inactive)'}", "Choose a course")
    form.academic_year_id.choices = _label_rows(
        db.session.scalars(db.select(AcademicYear).order_by(AcademicYear.name.desc())).all(),
        lambda r: r.name, "Choose an academic year")
    form.semester_id.choices = _label_rows(
        db.session.scalars(db.select(Semester).join(AcademicYear)
                           .order_by(AcademicYear.name.desc(), Semester.number)).all(),
        lambda r: f"{r.academic_year.name} {r.name}", "Choose a semester")
    form.programme_id.choices = _label_rows(
        db.session.scalars(db.select(Programme).order_by(Programme.name)).all(),
        lambda r: r.name, "Choose a programme")
    form.level_id.choices = _label_rows(
        db.session.scalars(db.select(AcademicLevel).order_by(AcademicLevel.number)).all(),
        lambda r: r.name, "Choose a level")
    form.class_group_id.choices = _label_rows(
        db.session.scalars(db.select(ClassGroup).order_by(ClassGroup.name)).all(),
        lambda r: r.name, "No class group")
    form.classroom_id.choices = _label_rows(
        db.session.scalars(db.select(Classroom).order_by(Classroom.name)).all(),
        lambda r: f"{r.name}{(' · ' + r.building) if r.building else ''}", "No classroom")
    if offering is not None:
        # Keep the saved row visible even if the referenced record was deactivated.
        for field, value, label in ((form.class_group_id, offering.class_group_id,
                                     offering.class_group.name if offering.class_group else None),
                                    (form.classroom_id, offering.classroom_id,
                                     offering.classroom.name if offering.classroom else None)):
            if value and value not in {choice[0] for choice in field.choices}:
                field.choices.append((value, label or str(value)))


def _form_context(heading: str, form, cancel_url: str) -> dict:
    return {"heading": heading, "form": form, "cancel_url": cancel_url}


# --------------------------------------------------------------------------- overview / search

@bp.get("/")
@role_required(Role.ADMIN, Role.LECTURER)
def overview():
    if current_user.role == Role.LECTURER:
        return redirect(url_for("academics.my_courses"))
    counts = {
        "faculties": db.session.scalar(db.select(db.func.count()).select_from(Faculty)),
        "departments": db.session.scalar(db.select(db.func.count()).select_from(Department)),
        "programmes": db.session.scalar(db.select(db.func.count()).select_from(Programme)),
        "levels": db.session.scalar(db.select(db.func.count()).select_from(AcademicLevel)),
        "years": db.session.scalar(db.select(db.func.count()).select_from(AcademicYear)),
        "offerings": db.session.scalar(db.select(db.func.count()).select_from(CourseOffering)),
        "lecturers": db.session.scalar(db.select(db.func.count()).select_from(LecturerProfile)),
        "classes": db.session.scalar(db.select(db.func.count()).select_from(ClassGroup)),
        "classrooms": db.session.scalar(db.select(db.func.count()).select_from(Classroom)),
    }
    unverified = {
        "programmes": db.session.scalar(db.select(db.func.count()).select_from(Programme)
                                        .filter_by(is_verified=False)),
        "offerings": db.session.scalar(db.select(db.func.count()).select_from(CourseOffering)
                                       .filter_by(is_verified=False)),
        "lecturers": db.session.scalar(db.select(db.func.count()).select_from(LecturerProfile)
                                       .filter_by(is_verified=False)),
    }
    return render_template("academics/overview.html", counts=counts, unverified=unverified)


@bp.get("/search")
@role_required(Role.ADMIN, Role.LECTURER)
def search():
    filters = service.AcademicFilters.from_args(request.args)
    for error in filters.errors:
        flash(error, "error")
    options = service.cascade_options(current_user, filters)
    if service.sanitise_filters(filters, options):
        options = service.cascade_options(current_user, filters)
    results = service.search(current_user, filters)
    chips = _filter_chips(filters, options)
    return render_template("academics/search.html", filters=filters, options=options, results=results, chips=chips)


@bp.get("/options")
@role_required(Role.ADMIN, Role.LECTURER)
def options():
    filters = service.AcademicFilters.from_args(request.args)
    options = service.cascade_options(current_user, filters)
    service.sanitise_filters(filters, options)
    return jsonify(options)


@bp.get("/my-courses")
@role_required(Role.ADMIN, Role.LECTURER)
def my_courses():
    offerings = service.assigned_offerings(current_user)
    counts = {offering.id: service.enrolled_count(offering) for offering in offerings}
    return render_template("academics/my_courses.html", offerings=offerings, counts=counts)


# --------------------------------------------------------------------------- programmes

@bp.get("/programmes")
@role_required(Role.ADMIN)
def programmes():
    rows = db.session.scalars(db.select(Programme).order_by(Programme.name)).all()
    return render_template("academics/programmes.html", rows=rows)


@bp.route("/programmes/new", methods=["GET", "POST"])
@role_required(Role.ADMIN)
def create_programme():
    form = ProgrammeForm()
    _populate_programme(form)
    if form.validate_on_submit():
        try:
            service.save_programme(actor=current_user, name=form.name.data, department_id=form.department_id.data,
                                   award=form.award.data, programme_type=form.programme_type.data,
                                   duration_years=form.duration_years.data, description=form.description.data,
                                   verification_note=form.verification_note.data,
                                   is_verified=form.is_verified.data, source=form.source.data,
                                   ip=request.remote_addr)
        except ServiceError as exc:
            db.session.rollback()
            flash(str(exc), "error")
        else:
            flash("Programme saved.", "success")
            return redirect(url_for("academics.programmes"))
    return render_template("academics/form.html", **_form_context(
        "Add programme", form, url_for("academics.programmes")))


@bp.route("/programmes/<int:programme_id>/edit", methods=["GET", "POST"])
@role_required(Role.ADMIN)
def edit_programme(programme_id: int):
    row = _get_or_404(Programme, programme_id)
    form = ProgrammeForm(obj=row)
    _populate_programme(form)
    if form.validate_on_submit():
        try:
            service.save_programme(actor=current_user, name=form.name.data, department_id=form.department_id.data,
                                   award=form.award.data, programme_type=form.programme_type.data,
                                   duration_years=form.duration_years.data, description=form.description.data,
                                   verification_note=form.verification_note.data,
                                   is_verified=form.is_verified.data, source=form.source.data,
                                   programme=row, ip=request.remote_addr)
        except ServiceError as exc:
            db.session.rollback()
            flash(str(exc), "error")
        else:
            flash("Programme saved.", "success")
            return redirect(url_for("academics.programmes"))
    return render_template("academics/form.html", **_form_context(
        f"Edit {row.name}", form, url_for("academics.programmes")))


# --------------------------------------------------------------------------- departments and faculties

@bp.get("/departments")
@role_required(Role.ADMIN)
def departments():
    faculties = db.session.scalars(db.select(Faculty).order_by(Faculty.name)).all()
    rows = db.session.scalars(db.select(Department).order_by(Department.name)).all()
    return render_template("academics/departments.html", faculties=faculties, rows=rows)


@bp.route("/faculties/new", methods=["GET", "POST"])
@role_required(Role.ADMIN)
def create_faculty():
    form = FacultyForm()
    if form.validate_on_submit():
        try:
            service.save_faculty(actor=current_user, name=form.name.data, code=form.code.data,
                                 ip=request.remote_addr)
        except ServiceError as exc:
            db.session.rollback()
            flash(str(exc), "error")
        else:
            flash("Faculty saved.", "success")
            return redirect(url_for("academics.departments"))
    return render_template("academics/form.html", **_form_context(
        "Add faculty", form, url_for("academics.departments")))


@bp.route("/faculties/<int:faculty_id>/edit", methods=["GET", "POST"])
@role_required(Role.ADMIN)
def edit_faculty(faculty_id: int):
    row = _get_or_404(Faculty, faculty_id)
    form = FacultyForm(obj=row)
    if form.validate_on_submit():
        try:
            service.save_faculty(actor=current_user, name=form.name.data, code=form.code.data, faculty=row,
                                 ip=request.remote_addr)
        except ServiceError as exc:
            db.session.rollback()
            flash(str(exc), "error")
        else:
            flash("Faculty saved.", "success")
            return redirect(url_for("academics.departments"))
    return render_template("academics/form.html", **_form_context(
        f"Edit {row.name}", form, url_for("academics.departments")))


@bp.route("/departments/new", methods=["GET", "POST"])
@role_required(Role.ADMIN)
def create_department():
    form = DepartmentForm()
    _populate_department(form)
    if form.validate_on_submit():
        try:
            service.save_department(actor=current_user, name=form.name.data, code=form.code.data,
                                    faculty_id=form.faculty_id.data, ip=request.remote_addr)
        except ServiceError as exc:
            db.session.rollback()
            flash(str(exc), "error")
        else:
            flash("Department saved.", "success")
            return redirect(url_for("academics.departments"))
    return render_template("academics/form.html", **_form_context(
        "Add department", form, url_for("academics.departments")))


@bp.route("/departments/<int:department_id>/edit", methods=["GET", "POST"])
@role_required(Role.ADMIN)
def edit_department(department_id: int):
    row = _get_or_404(Department, department_id)
    form = DepartmentForm(obj=row)
    _populate_department(form)
    if form.validate_on_submit():
        try:
            service.save_department(actor=current_user, name=form.name.data, code=form.code.data,
                                    faculty_id=form.faculty_id.data, department=row, ip=request.remote_addr)
        except ServiceError as exc:
            db.session.rollback()
            flash(str(exc), "error")
        else:
            flash("Department saved.", "success")
            return redirect(url_for("academics.departments"))
    return render_template("academics/form.html", **_form_context(
        f"Edit {row.name}", form, url_for("academics.departments")))


# --------------------------------------------------------------------------- calendar

@bp.get("/calendar")
@role_required(Role.ADMIN)
def calendar():
    years = db.session.scalars(db.select(AcademicYear).order_by(AcademicYear.name.desc())).all()
    semesters = db.session.scalars(db.select(Semester).join(AcademicYear)
                                   .order_by(AcademicYear.name.desc(), Semester.number)).all()
    return render_template("academics/calendar.html", years=years, semesters=semesters)


@bp.route("/calendar/years/new", methods=["GET", "POST"])
@role_required(Role.ADMIN)
def create_year():
    form = AcademicYearForm()
    if form.validate_on_submit():
        try:
            service.save_academic_year(actor=current_user, name=form.name.data, start_date=form.start_date.data,
                                       end_date=form.end_date.data, is_current=form.is_current.data,
                                       ip=request.remote_addr)
        except ServiceError as exc:
            db.session.rollback()
            flash(str(exc), "error")
        else:
            flash("Academic year saved.", "success")
            return redirect(url_for("academics.calendar"))
    return render_template("academics/form.html", **_form_context(
        "Add academic year", form, url_for("academics.calendar")))


@bp.route("/calendar/years/<int:year_id>/edit", methods=["GET", "POST"])
@role_required(Role.ADMIN)
def edit_year(year_id: int):
    row = _get_or_404(AcademicYear, year_id)
    form = AcademicYearForm(obj=row)
    if form.validate_on_submit():
        try:
            service.save_academic_year(actor=current_user, name=form.name.data, start_date=form.start_date.data,
                                       end_date=form.end_date.data, is_current=form.is_current.data, year=row,
                                       ip=request.remote_addr)
        except ServiceError as exc:
            db.session.rollback()
            flash(str(exc), "error")
        else:
            flash("Academic year saved.", "success")
            return redirect(url_for("academics.calendar"))
    return render_template("academics/form.html", **_form_context(
        f"Edit {row.name}", form, url_for("academics.calendar")))


@bp.route("/calendar/semesters/new", methods=["GET", "POST"])
@role_required(Role.ADMIN)
def create_semester():
    form = SemesterForm()
    _populate_semester(form)
    if form.validate_on_submit():
        try:
            service.save_semester(actor=current_user, academic_year_id=form.academic_year_id.data,
                                  number=form.number.data, name=form.name.data, start_date=form.start_date.data,
                                  end_date=form.end_date.data, is_current=form.is_current.data,
                                  ip=request.remote_addr)
        except ServiceError as exc:
            db.session.rollback()
            flash(str(exc), "error")
        else:
            flash("Semester saved.", "success")
            return redirect(url_for("academics.calendar"))
    return render_template("academics/form.html", **_form_context(
        "Add semester", form, url_for("academics.calendar")))


@bp.route("/calendar/semesters/<int:semester_id>/edit", methods=["GET", "POST"])
@role_required(Role.ADMIN)
def edit_semester(semester_id: int):
    row = _get_or_404(Semester, semester_id)
    form = SemesterForm(obj=row)
    _populate_semester(form)
    if form.validate_on_submit():
        try:
            service.save_semester(actor=current_user, academic_year_id=form.academic_year_id.data,
                                  number=form.number.data, name=form.name.data, start_date=form.start_date.data,
                                  end_date=form.end_date.data, is_current=form.is_current.data, semester=row,
                                  ip=request.remote_addr)
        except ServiceError as exc:
            db.session.rollback()
            flash(str(exc), "error")
        else:
            flash("Semester saved.", "success")
            return redirect(url_for("academics.calendar"))
    return render_template("academics/form.html", **_form_context(
        f"Edit {row.label}", form, url_for("academics.calendar")))


# --------------------------------------------------------------------------- classes, levels, classrooms

@bp.get("/classes")
@role_required(Role.ADMIN)
def classes():
    groups = db.session.scalars(db.select(ClassGroup).order_by(ClassGroup.name)).all()
    rooms = db.session.scalars(db.select(Classroom).order_by(Classroom.name)).all()
    levels = db.session.scalars(db.select(AcademicLevel).order_by(AcademicLevel.number)).all()
    return render_template("academics/classes.html", groups=groups, rooms=rooms, levels=levels)


@bp.route("/levels/new", methods=["GET", "POST"])
@role_required(Role.ADMIN)
def create_level():
    form = LevelForm()
    if form.validate_on_submit():
        try:
            service.save_level(actor=current_user, number=form.number.data, name=form.name.data,
                               ip=request.remote_addr)
        except ServiceError as exc:
            db.session.rollback()
            flash(str(exc), "error")
        else:
            flash("Level saved.", "success")
            return redirect(url_for("academics.classes"))
    return render_template("academics/form.html", **_form_context(
        "Add level", form, url_for("academics.classes")))


@bp.route("/levels/<int:level_id>/edit", methods=["GET", "POST"])
@role_required(Role.ADMIN)
def edit_level(level_id: int):
    row = _get_or_404(AcademicLevel, level_id)
    form = LevelForm(obj=row)
    if form.validate_on_submit():
        try:
            service.save_level(actor=current_user, number=form.number.data, name=form.name.data, level=row,
                               ip=request.remote_addr)
        except ServiceError as exc:
            db.session.rollback()
            flash(str(exc), "error")
        else:
            flash("Level saved.", "success")
            return redirect(url_for("academics.classes"))
    return render_template("academics/form.html", **_form_context(
        f"Edit {row.name}", form, url_for("academics.classes")))


@bp.route("/classes/new", methods=["GET", "POST"])
@role_required(Role.ADMIN)
def create_class_group():
    form = ClassGroupForm()
    _populate_class_group(form)
    if form.validate_on_submit():
        try:
            service.save_class_group(actor=current_user, programme_id=form.programme_id.data,
                                     level_id=form.level_id.data, name=form.name.data, ip=request.remote_addr)
        except ServiceError as exc:
            db.session.rollback()
            flash(str(exc), "error")
        else:
            flash("Class group saved.", "success")
            return redirect(url_for("academics.classes"))
    return render_template("academics/form.html", **_form_context(
        "Add class group", form, url_for("academics.classes")))


@bp.route("/classes/<int:group_id>/edit", methods=["GET", "POST"])
@role_required(Role.ADMIN)
def edit_class_group(group_id: int):
    row = _get_or_404(ClassGroup, group_id)
    form = ClassGroupForm(obj=row)
    _populate_class_group(form)
    if form.validate_on_submit():
        try:
            service.save_class_group(actor=current_user, programme_id=form.programme_id.data,
                                     level_id=form.level_id.data, name=form.name.data, group=row,
                                     ip=request.remote_addr)
        except ServiceError as exc:
            db.session.rollback()
            flash(str(exc), "error")
        else:
            flash("Class group saved.", "success")
            return redirect(url_for("academics.classes"))
    return render_template("academics/form.html", **_form_context(
        f"Edit {row.name}", form, url_for("academics.classes")))


@bp.route("/classrooms/new", methods=["GET", "POST"])
@role_required(Role.ADMIN)
def create_classroom():
    form = ClassroomForm()
    if form.validate_on_submit():
        try:
            service.save_classroom(actor=current_user, name=form.name.data, building=form.building.data,
                                   capacity=form.capacity.data, ip=request.remote_addr)
        except ServiceError as exc:
            db.session.rollback()
            flash(str(exc), "error")
        else:
            flash("Classroom saved.", "success")
            return redirect(url_for("academics.classes"))
    return render_template("academics/form.html", **_form_context(
        "Add classroom", form, url_for("academics.classes")))


@bp.route("/classrooms/<int:classroom_id>/edit", methods=["GET", "POST"])
@role_required(Role.ADMIN)
def edit_classroom(classroom_id: int):
    row = _get_or_404(Classroom, classroom_id)
    form = ClassroomForm(obj=row)
    if form.validate_on_submit():
        try:
            service.save_classroom(actor=current_user, name=form.name.data, building=form.building.data,
                                   capacity=form.capacity.data, classroom=row, ip=request.remote_addr)
        except ServiceError as exc:
            db.session.rollback()
            flash(str(exc), "error")
        else:
            flash("Classroom saved.", "success")
            return redirect(url_for("academics.classes"))
    return render_template("academics/form.html", **_form_context(
        f"Edit {row.name}", form, url_for("academics.classes")))


# --------------------------------------------------------------------------- lecturer profiles

@bp.get("/lecturers")
@role_required(Role.ADMIN)
def lecturers():
    rows = db.session.scalars(db.select(LecturerProfile).order_by(LecturerProfile.full_name)).all()
    users = {u.id: u for u in db.session.scalars(db.select(User)).all()}
    return render_template("academics/lecturers.html", rows=rows, users=users)


@bp.route("/lecturers/new", methods=["GET", "POST"])
@role_required(Role.ADMIN)
def create_lecturer():
    form = LecturerProfileForm()
    _populate_lecturer(form)
    if form.validate_on_submit():
        try:
            service.save_lecturer_profile(
                actor=current_user, full_name=form.full_name.data, title=form.title.data,
                designation=form.designation.data, department_id=form.department_id.data,
                user_id=form.user_id.data or None, is_verified=form.is_verified.data,
                source=form.source.data, staff_id=form.staff_id.data, email=form.email.data,
                phone_number=form.phone_number.data, research_interests=form.research_interests.data,
                employment_status=form.employment_status.data,
                verification_note=form.verification_note.data, ip=request.remote_addr)
        except ServiceError as exc:
            db.session.rollback()
            flash(str(exc), "error")
        else:
            flash("Lecturer profile saved.", "success")
            return redirect(url_for("academics.lecturers"))
    return render_template("academics/form.html", **_form_context(
        "Add lecturer profile", form, url_for("academics.lecturers")))


@bp.route("/lecturers/<int:profile_id>/edit", methods=["GET", "POST"])
@role_required(Role.ADMIN)
def edit_lecturer(profile_id: int):
    row = _get_or_404(LecturerProfile, profile_id)
    form = LecturerProfileForm(obj=row)
    _populate_lecturer(form, row)
    if form.validate_on_submit():
        try:
            service.save_lecturer_profile(
                actor=current_user, full_name=form.full_name.data, title=form.title.data,
                designation=form.designation.data, department_id=form.department_id.data,
                user_id=form.user_id.data or None, is_verified=form.is_verified.data,
                source=form.source.data, profile=row, staff_id=form.staff_id.data,
                email=form.email.data, phone_number=form.phone_number.data,
                research_interests=form.research_interests.data,
                employment_status=form.employment_status.data,
                verification_note=form.verification_note.data, ip=request.remote_addr)
        except ServiceError as exc:
            db.session.rollback()
            flash(str(exc), "error")
        else:
            flash("Lecturer profile saved.", "success")
            return redirect(url_for("academics.lecturers"))
    return render_template("academics/form.html", **_form_context(
        f"Edit {row.full_name}", form, url_for("academics.lecturers")))


# --------------------------------------------------------------------------- course offerings

@bp.get("/offerings")
@role_required(Role.ADMIN, Role.LECTURER)
def offerings():
    rows = service.visible_offerings(current_user, limit=500)
    counts = {offering.id: service.enrolled_count(offering) for offering in rows}
    return render_template("academics/offerings.html", rows=rows, counts=counts)


@bp.route("/offerings/new", methods=["GET", "POST"])
@role_required(Role.ADMIN)
def create_offering():
    form = OfferingForm()
    _populate_offering(form)
    if form.validate_on_submit():
        try:
            offering = service.save_offering(
                actor=current_user, course_id=form.course_id.data, academic_year_id=form.academic_year_id.data,
                semester_id=form.semester_id.data, programme_id=form.programme_id.data,
                level_id=form.level_id.data, class_group_id=form.class_group_id.data or None,
                classroom_id=form.classroom_id.data or None, expected_students=form.expected_students.data,
                is_verified=form.is_verified.data, verification_note=form.verification_note.data,
                ip=request.remote_addr)
        except ServiceError as exc:
            db.session.rollback()
            flash(str(exc), "error")
        else:
            flash("Course offering saved.", "success")
            return redirect(url_for("academics.edit_offering", offering_id=offering.id))
    return render_template("academics/form.html", **_form_context(
        "Add course offering", form, url_for("academics.offerings")))


@bp.route("/offerings/<int:offering_id>/edit", methods=["GET", "POST"])
@role_required(Role.ADMIN)
def edit_offering(offering_id: int):
    row = _get_or_404(CourseOffering, offering_id)
    form = OfferingForm(obj=row)
    _populate_offering(form, row)
    if form.validate_on_submit():
        try:
            service.save_offering(
                actor=current_user, course_id=form.course_id.data, academic_year_id=form.academic_year_id.data,
                semester_id=form.semester_id.data, programme_id=form.programme_id.data,
                level_id=form.level_id.data, class_group_id=form.class_group_id.data or None,
                classroom_id=form.classroom_id.data or None, expected_students=form.expected_students.data,
                is_verified=form.is_verified.data, verification_note=form.verification_note.data, offering=row,
                ip=request.remote_addr)
        except ServiceError as exc:
            db.session.rollback()
            flash(str(exc), "error")
        else:
            flash("Course offering saved.", "success")
            return redirect(url_for("academics.edit_offering", offering_id=row.id))
    profiles = db.session.scalars(db.select(LecturerProfile).filter_by(is_active=True)
                                  .order_by(LecturerProfile.full_name)).all()
    allocation_form = AllocationForm()
    allocation_form.lecturer_profile_id.choices = _label_rows(profiles, lambda r: r.full_name, "Choose a lecturer")
    return render_template("academics/offering_form.html", heading=f"Edit {row.course.code}",
                           form=form, offering=row, allocation_form=allocation_form,
                           summary=service.offering_summary(row), cancel_url=url_for("academics.offerings"))


@bp.post("/offerings/<int:offering_id>/verify")
@role_required(Role.ADMIN)
def verify_offering(offering_id: int):
    row = _get_or_404(CourseOffering, offering_id)
    from ..auth.forms import ConfirmForm
    if not ConfirmForm().validate_on_submit():
        abort(400)
    service.verify_offering(row, actor=current_user, ip=request.remote_addr)
    flash("Offering confirmed.", "success")
    return redirect(url_for("academics.edit_offering", offering_id=row.id))


@bp.post("/offerings/<int:offering_id>/delete")
@role_required(Role.ADMIN)
def delete_offering(offering_id: int):
    row = _get_or_404(CourseOffering, offering_id)
    from ..auth.forms import ConfirmForm
    if not ConfirmForm().validate_on_submit():
        abort(400)
    service.set_offering_active(row, False, actor=current_user, ip=request.remote_addr)
    flash("Offering removed from active setup. Existing attendance history is unchanged.", "success")
    return redirect(url_for("academics.offerings"))


@bp.post("/offerings/<int:offering_id>/active")
@role_required(Role.ADMIN)
def toggle_offering(offering_id: int):
    row = _get_or_404(CourseOffering, offering_id)
    from ..auth.forms import ConfirmForm
    if not ConfirmForm().validate_on_submit():
        abort(400)
    service.set_offering_active(row, not row.is_active, actor=current_user, ip=request.remote_addr)
    flash(f"Offering {'reactivated' if row.is_active else 'deactivated'}.", "success")
    return redirect(url_for("academics.offerings"))


@bp.post("/offerings/<int:offering_id>/allocations")
@role_required(Role.ADMIN)
def add_allocation(offering_id: int):
    row = _get_or_404(CourseOffering, offering_id)
    form = AllocationForm()
    profiles = db.session.scalars(db.select(LecturerProfile).filter_by(is_active=True)
                                  .order_by(LecturerProfile.full_name)).all()
    form.lecturer_profile_id.choices = _label_rows(profiles, lambda r: r.full_name, "Choose a lecturer")
    if form.validate_on_submit():
        try:
            service.save_allocation(actor=current_user, offering=row,
                                    lecturer_profile_id=form.lecturer_profile_id.data, role=form.role.data,
                                    is_verified=form.is_verified.data, source=form.source.data,
                                    ip=request.remote_addr)
        except ServiceError as exc:
            db.session.rollback()
            flash(str(exc), "error")
        else:
            flash("Lecturer assigned.", "success")
    else:
        flash("Choose a lecturer.", "error")
    return redirect(url_for("academics.edit_offering", offering_id=row.id))


@bp.post("/allocations/<int:allocation_id>/verify")
@role_required(Role.ADMIN)
def verify_allocation(allocation_id: int):
    allocation = _get_or_404(LecturerCourseAllocation, allocation_id)
    from ..auth.forms import ConfirmForm
    if not ConfirmForm().validate_on_submit():
        abort(400)
    service.verify_allocation(allocation, actor=current_user, ip=request.remote_addr)
    flash("Assignment confirmed.", "success")
    return redirect(url_for("academics.edit_offering", offering_id=allocation.offering_id))


@bp.post("/allocations/<int:allocation_id>/remove")
@role_required(Role.ADMIN)
def remove_allocation(allocation_id: int):
    allocation = _get_or_404(LecturerCourseAllocation, allocation_id)
    from ..auth.forms import ConfirmForm
    if not ConfirmForm().validate_on_submit():
        abort(400)
    offering_id = allocation.offering_id
    service.remove_allocation(allocation, actor=current_user, ip=request.remote_addr)
    flash("Assignment removed.", "success")
    return redirect(url_for("academics.edit_offering", offering_id=offering_id))
