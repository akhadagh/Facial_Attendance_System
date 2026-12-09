"""Stage 5: students, courses, enrolment and consent (FR3, FR4; plan section 2.1)."""

import io

import pytest

from app.extensions import db
from app.models import (AuditLog, Consent, ConsentStatus, Course, Enrolment, FaceSample, RecognitionModel, Role,
                        Student, StudentStatus)
from app.services import ServiceError, courses as course_service, face_store, students as student_service
from app.services.students import StudentData
from tests.test_auth import login, make_user


@pytest.fixture
def admin(app):
    return make_user("admin@ktu.edu.gh", Role.ADMIN, name="Ama Admin")


@pytest.fixture
def lecturer(app):
    return make_user("lecturer@ktu.edu.gh", Role.LECTURER, name="Kofi Lecturer")


def data(**over):
    values = dict(index_number="B0123456", full_name="Yaw Boateng", phone_number="024 123 4567",
                  email="yaw@example.com", programme="BTech CS", class_group="L400 A")
    values.update(over)
    return StudentData(**values)


def register(admin, **over):
    return student_service.save_student(data(**over), actor=admin)


def actions():
    return [r.action for r in db.session.scalars(db.select(AuditLog).order_by(AuditLog.id))]


# ---------- Students (service) ----------

def test_register_cleans_and_stores(admin):
    s = register(admin, index_number=" b0123456 ", phone_number="0241234567", email=" YAW@Example.com ")
    assert (s.index_number, s.phone_number, s.email) == ("B0123456", "+233241234567", "yaw@example.com")
    assert s.status == StudentStatus.ACTIVE
    assert "student.registered" in actions()


def test_email_is_optional(admin):
    assert register(admin, email="").email is None


@pytest.mark.parametrize("over, message", [
    ({"index_number": "ab"}, "Index number"),
    ({"phone_number": "12345"}, "Ghana mobile"),
    ({"email": "nope"}, "Email address is not valid"),
    ({"full_name": "<b>x</b>"}, "not allowed"),
    ({"programme": "x" * 121}, "Programme"),
])
def test_register_rejects_bad_input(admin, over, message):
    with pytest.raises(ServiceError, match=message):
        register(admin, **over)


def test_duplicate_index_and_phone_are_refused(admin):
    register(admin)
    with pytest.raises(ServiceError, match="index number"):
        register(admin, phone_number="0551234567")
    db.session.rollback()
    with pytest.raises(ServiceError, match="phone number"):
        register(admin, index_number="B0999999", phone_number="+233 24 123 4567")


def test_edit_keeps_own_values_and_checks_others(admin):
    s = register(admin)
    other = register(admin, index_number="B0999999", phone_number="0551234567")
    student_service.save_student(data(full_name="Yaw K. Boateng"), actor=admin, student=s)
    assert s.full_name == "Yaw K. Boateng"
    with pytest.raises(ServiceError):
        student_service.save_student(data(index_number=other.index_number), actor=admin, student=s)


def test_deactivate_never_deletes(admin):
    s = register(admin)
    student_service.set_student_status(s, StudentStatus.INACTIVE, actor=admin)
    assert db.session.get(Student, s.id).status == StudentStatus.INACTIVE
    student_service.set_student_status(s, StudentStatus.ACTIVE, actor=admin)
    assert "student.deactivated" in actions() and "student.reactivated" in actions()


# ---------- Consent ----------

def test_consent_recorded_with_version_and_who(admin):
    s = register(admin)
    assert not s.has_consent
    student_service.record_consent(s, actor=admin, form_version="1.0")
    assert s.has_consent
    assert s.consents[-1].recorded_by == admin.id and s.consents[-1].form_version == "1.0"
    with pytest.raises(ServiceError, match="already recorded"):
        student_service.record_consent(s, actor=admin, form_version="1.0")


def test_consent_needs_version_and_active_student(admin):
    s = register(admin)
    with pytest.raises(ServiceError, match="version"):
        student_service.record_consent(s, actor=admin, form_version=" ")
    student_service.set_student_status(s, StudentStatus.INACTIVE, actor=admin)
    with pytest.raises(ServiceError, match="Reactivate"):
        student_service.record_consent(s, actor=admin, form_version="1.0")


def _add_samples(student, admin, count=3):
    folder = face_store.student_folder(student.id)
    folder.mkdir(parents=True, exist_ok=True)
    for i in range(count):
        name = f"test{student.id}x{i}.png"
        (folder / name).write_bytes(b"not a real image")
        db.session.add(FaceSample(student_id=student.id, file_name=name, capture_batch="b1", captured_by=admin.id))
    db.session.commit()
    return folder


def test_withdrawal_deletes_samples_and_files_and_keeps_history(admin):
    s = register(admin)
    student_service.record_consent(s, actor=admin, form_version="1.0")
    folder = _add_samples(s, admin)
    files = student_service.withdraw_consent(s, actor=admin)
    assert files == 3
    assert not folder.exists()
    assert student_service.sample_count(s) == 0
    assert [c.status for c in s.consents] == [ConsentStatus.GIVEN, ConsentStatus.WITHDRAWN]
    assert not s.has_consent
    row = db.session.scalar(db.select(AuditLog).filter_by(action="consent.withdrawn"))
    assert row.details == {"samples_deleted": 3}


def test_withdraw_without_consent_is_refused(admin):
    with pytest.raises(ServiceError):
        student_service.withdraw_consent(register(admin), actor=admin)


def test_consent_can_be_given_again_after_withdrawal(admin):
    s = register(admin)
    student_service.record_consent(s, actor=admin, form_version="1.0")
    student_service.withdraw_consent(s, actor=admin)
    student_service.record_consent(s, actor=admin, form_version="1.1")
    assert s.has_consent and len(s.consents) == 3


def test_withdrawal_flags_a_model_that_contains_the_student(admin):
    import json

    from app.services import training

    assert student_service.model_needs_retraining() is False
    s = register(admin)
    student_service.record_consent(s, actor=admin, form_version="1.0")
    folder = training.models_folder()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "m1.json").write_text(json.dumps({"labels": {"0": str(s.id)}}))
    db.session.add(RecognitionModel(version=1, file_name="m1.yml", trained_by=admin.id, student_count=1,
                                    sample_count=3, params={}, is_active=True))
    db.session.commit()
    assert student_service.model_needs_retraining() is False
    student_service.withdraw_consent(s, actor=admin)
    assert student_service.model_needs_retraining() is True


# ---------- Courses and enrolment (service) ----------

def test_course_needs_active_lecturer_and_unique_code(admin, lecturer):
    with pytest.raises(ServiceError, match="active lecturer"):
        course_service.save_course(actor=admin, code="CSC 401", title="AI", lecturer_id=admin.id)
    c = course_service.save_course(actor=admin, code="csc401", title="AI", lecturer_id=lecturer.id)
    assert c.code == "CSC401"
    with pytest.raises(ServiceError, match="already exists"):
        course_service.save_course(actor=admin, code="CSC401", title="Again", lecturer_id=lecturer.id)
    lecturer.is_active = False
    db.session.commit()
    with pytest.raises(ServiceError, match="active lecturer"):
        course_service.save_course(actor=admin, code="CSC 402", title="Networks", lecturer_id=lecturer.id)
    # Editing a course may keep its current lecturer even after they were deactivated.
    course_service.save_course(actor=admin, course=c, code="CSC401", title="AI 2", lecturer_id=lecturer.id)
    assert c.title == "AI 2"


def test_bulk_enrol_reports_each_problem(admin, lecturer):
    course = course_service.save_course(actor=admin, code="CSC 401", title="AI", lecturer_id=lecturer.id)
    a = register(admin)
    b = register(admin, index_number="B0999999", phone_number="0551234567")
    student_service.set_student_status(b, StudentStatus.INACTIVE, actor=admin)
    enrolled, problems = course_service.enrol(course, ["b0123456", "B0123456", "", "B0999999", "NOPE1234", "!!"],
                                              actor=admin)
    assert enrolled == ["B0123456"]
    assert any("inactive" in p for p in problems)
    assert any("no student" in p for p in problems)
    assert any("not a valid" in p for p in problems)
    _, again = course_service.enrol(course, ["B0123456"], actor=admin)
    assert "already enrolled" in again[0]
    course_service.unenrol(course, a, actor=admin)
    assert db.session.get(Enrolment, (course.id, a.id)) is None


# ---------- Web pages ----------

@pytest.fixture
def setup(admin, lecturer):
    other = make_user("other@ktu.edu.gh", Role.LECTURER, name="Other Lecturer")
    mine = course_service.save_course(actor=admin, code="CSC 401", title="AI", lecturer_id=lecturer.id)
    theirs = course_service.save_course(actor=admin, code="CSC 402", title="Networks", lecturer_id=other.id)
    s = register(admin)
    course_service.enrol(mine, [s.index_number], actor=admin)
    return {"mine": mine, "theirs": theirs, "student": s}


def test_student_export_escapes_spreadsheet_formulas(admin):
    register(admin, full_name="=SUM(1,1)")
    text = student_service.export_csv()
    assert "'=SUM(1,1)" in text


def test_admin_imports_and_exports_students_csv(client, admin):
    login(client, admin.email)
    csv_text = ("index_number,full_name,phone_number,email\n"
                "B0123456,Yaw Boateng,024 123 4567,yaw@example.com\n")
    response = client.post("/students/import", data={"file": (io.BytesIO(csv_text.encode()), "students.csv")},
                           content_type="multipart/form-data", follow_redirects=True)
    assert b"1 student(s) imported" in response.data
    assert db.session.scalar(db.select(Student).filter_by(index_number="B0123456")) is not None

    export = client.get("/students/export.csv")
    assert export.status_code == 200
    assert export.mimetype == "text/csv"
    assert b"B0123456,Yaw Boateng" in export.data


def test_admin_csv_import_is_all_or_nothing(client, admin):
    login(client, admin.email)
    bad = "index_number,full_name\nB0123456,Yaw Boateng\n"
    response = client.post("/students/import", data={"file": (io.BytesIO(bad.encode()), "students.csv")},
                           content_type="multipart/form-data")
    assert b"No students were imported" in response.data
    assert b"Missing required column" in response.data
    assert db.session.scalar(db.select(Student).filter_by(index_number="B0123456")) is None


def test_admin_pages_load(client, setup):
    login(client, "admin@ktu.edu.gh")
    s, c = setup["student"], setup["mine"]
    for url in ["/courses/", "/courses/new", f"/courses/{c.id}", f"/courses/{c.id}/edit", "/students/",
                "/students/new", f"/students/{s.id}", f"/students/{s.id}/edit", "/dashboard"]:
        assert client.get(url).status_code == 200, url


def test_admin_registers_student_through_the_form(client, admin):
    login(client, "admin@ktu.edu.gh")
    response = client.post("/students/new", data={"index_number": "B0123456", "full_name": "Yaw Boateng",
                                                  "phone_number": "0241234567"}, follow_redirects=True)
    assert b"Student B0123456 registered." in response.data
    bad = client.post("/students/new", data={"index_number": "B0777777", "full_name": "Ama",
                                             "phone_number": "0241234567"})
    assert b"already has this phone number" in bad.data


def test_lecturer_sees_only_own_courses(client, setup):
    login(client, "lecturer@ktu.edu.gh")
    page = client.get("/courses/").data
    assert b"CSC 401" in page and b"CSC 402" not in page
    assert client.get(f"/courses/{setup['mine'].id}").status_code == 200
    assert b"Yaw Boateng" in client.get(f"/courses/{setup['mine'].id}").data
    assert client.get(f"/courses/{setup['theirs'].id}").status_code == 403
    assert client.get(f"/students/{setup['student'].id}").status_code == 403


def test_student_search_and_consent_filter(client, setup, admin):
    register(admin, index_number="B0999999", full_name="Esi Mensah", phone_number="0551234567")
    student_service.record_consent(setup["student"], actor=admin, form_version="1.0")
    login(client, "admin@ktu.edu.gh")
    assert b"Esi Mensah" in client.get("/students/?q=mensah").data
    assert b"Yaw Boateng" not in client.get("/students/?q=mensah").data
    given = client.get("/students/?consent=given").data
    assert b"Yaw Boateng" in given and b"Esi Mensah" not in given
    missing = client.get("/students/?consent=none").data
    assert b"Esi Mensah" in missing and b"Yaw Boateng" not in missing


def test_consent_and_withdraw_through_pages(client, setup):
    login(client, "admin@ktu.edu.gh")
    sid = setup["student"].id
    r = client.post(f"/students/{sid}/consent", data={"form_version": "1.0"}, follow_redirects=True)
    assert b"Face capture is now allowed" in r.data
    r = client.post(f"/students/{sid}/consent/withdraw", follow_redirects=True)
    assert b"Consent withdrawn" in r.data and b"0 face images deleted" in r.data


def test_enrol_through_course_page(client, setup, admin):
    register(admin, index_number="B0999999", full_name="Esi Mensah", phone_number="0551234567")
    login(client, "admin@ktu.edu.gh")
    cid = setup["mine"].id
    r = client.post(f"/courses/{cid}/enrol", data={"index_numbers": "B0999999\nB0123456\nXX"}, follow_redirects=True)
    assert b"1 student enrolled" in r.data and b"already enrolled" in r.data
    r = client.post(f"/courses/{cid}/students/{setup['student'].id}/remove", follow_redirects=True)
    assert b"removed from CSC 401" in r.data


def test_enrol_from_student_page(client, setup):
    login(client, "admin@ktu.edu.gh")
    sid, theirs = setup["student"].id, setup["theirs"].id
    r = client.post(f"/students/{sid}/enrol", data={"course_id": theirs}, follow_redirects=True)
    assert b"Enrolled in CSC 402" in r.data


def test_dashboard_counts_consent(client, setup, admin):
    login(client, "admin@ktu.edu.gh")
    page = client.get("/dashboard").data.decode()
    assert "Consent not recorded" in page
    assert page.count('<div class="stat-value">1</div>') >= 2  # 1 active student, 1 course


def test_missing_records_give_404(client, admin):
    login(client, "admin@ktu.edu.gh")
    assert client.get("/students/999").status_code == 404
    assert client.get("/courses/999").status_code == 404
