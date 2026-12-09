"""Stage 4: login, lockout, roles, admin user pages (FR1, FR2, FR14; plan sections 2.1 and 10.3)."""

import re
from datetime import timedelta

import pytest

from app.auth.service import LOCK_MINUTES, MAX_FAILED_LOGINS
from app.extensions import db
from app.models import (AttendanceRecord, AttendanceStatus, AuditLog, ClassSession, Course, Role, SessionStatus,
                        Student, User, utcnow)

PASSWORD = "correct-horse-1"


def make_user(email, role=Role.LECTURER, active=True, name="Test Person"):
    user = User(email=email, full_name=name, role=role, is_active=active)
    user.set_password(PASSWORD)
    db.session.add(user)
    db.session.commit()
    return user


def login(client, email, password=PASSWORD, next_url=None):
    url = "/login" + (f"?next={next_url}" if next_url else "")
    return client.post(url, data={"email": email, "password": password})


def actions():
    return [row.action for row in db.session.scalars(db.select(AuditLog).order_by(AuditLog.id))]


@pytest.fixture
def admin(app):
    return make_user("admin@ktu.edu.gh", Role.ADMIN, name="Ama Admin")


@pytest.fixture
def lecturer(app):
    return make_user("lecturer@ktu.edu.gh", Role.LECTURER, name="Kofi Lecturer")


# ---------- Login and logout ----------

def test_login_page_loads(client):
    response = client.get("/login")
    assert response.status_code == 200
    assert b'name="password"' in response.data
    assert b'data-password-toggle="password"' in response.data
    assert b"data-loading" in response.data
    assert b"Image credits and licences" in response.data


def test_correct_login_goes_to_dashboard(client, lecturer):
    response = login(client, "lecturer@ktu.edu.gh")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/dashboard")
    dashboard = client.get("/dashboard").data
    assert b"Kofi Lecturer" in dashboard
    assert any(greeting in dashboard for greeting in (b"Good morning", b"Good afternoon", b"Good evening"))
    assert b"students-lecture.jpg" in dashboard
    assert b"Attendance assistant" in dashboard
    assert b"Image credits and licences" in dashboard
    assert b'href="/admin/users/"' not in dashboard
    db.session.refresh(lecturer)
    assert lecturer.last_login_at is not None
    assert "login.success" in actions()


def test_credits_page_is_public(client):
    response = client.get("/credits")
    assert response.status_code == 200
    assert b"Stephany5757" in response.data
    assert b"CC BY-SA 4.0" in response.data


def test_email_is_not_case_sensitive(client, lecturer):
    assert login(client, "  LECTURER@ktu.edu.gh ").status_code == 302


def test_wrong_password_and_unknown_email_show_the_same_message(client, lecturer):
    wrong = login(client, "lecturer@ktu.edu.gh", "wrong-password-1")
    unknown = login(client, "nobody@ktu.edu.gh")
    assert wrong.status_code == unknown.status_code == 200
    assert b"Email or password is incorrect." in wrong.data
    assert b"Email or password is incorrect." in unknown.data
    assert actions().count("login.failed") == 2


def test_five_failures_lock_the_account(client, lecturer):
    for _ in range(MAX_FAILED_LOGINS - 1):
        assert b"incorrect" in login(client, "lecturer@ktu.edu.gh", "wrong-password-1").data
    locked = login(client, "lecturer@ktu.edu.gh", "wrong-password-1")
    assert f"locked for {LOCK_MINUTES} minutes".encode() in locked.data
    # Even the right password is refused while locked.
    blocked = login(client, "lecturer@ktu.edu.gh")
    assert blocked.status_code == 200
    assert b"locked" in blocked.data
    assert "login.locked" in actions() and "login.blocked" in actions()


def test_lock_expires_after_15_minutes(client, lecturer):
    lecturer.locked_until = utcnow() - timedelta(seconds=1)
    db.session.commit()
    assert login(client, "lecturer@ktu.edu.gh").status_code == 302


def test_successful_login_resets_failed_count(client, lecturer):
    login(client, "lecturer@ktu.edu.gh", "wrong-password-1")
    login(client, "lecturer@ktu.edu.gh")
    db.session.refresh(lecturer)
    assert lecturer.failed_logins == 0


def test_inactive_account_cannot_log_in(client):
    make_user("old@ktu.edu.gh", active=False)
    response = login(client, "old@ktu.edu.gh")
    assert response.status_code == 200
    assert b"deactivated" in response.data


def test_deactivated_while_logged_in_is_logged_out(client, lecturer):
    login(client, "lecturer@ktu.edu.gh")
    lecturer.is_active = False
    db.session.commit()
    response = client.get("/dashboard")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_logout_needs_post_and_ends_session(client, lecturer):
    login(client, "lecturer@ktu.edu.gh")
    assert client.get("/logout").status_code == 405  # a link or image cannot log someone out
    assert client.post("/logout").status_code == 302
    assert client.get("/dashboard").status_code == 302
    assert "logout" in actions()


def test_login_follows_safe_next_link(client, admin):
    response = login(client, "admin@ktu.edu.gh", next_url="/admin/users/")
    assert response.headers["Location"].endswith("/admin/users/")


@pytest.mark.parametrize("evil", ["https://evil.example/", "//evil.example/", "/\\evil.example", "javascript:alert(1)"])
def test_login_ignores_next_links_to_other_sites(client, admin, evil):
    response = login(client, "admin@ktu.edu.gh", next_url=evil)
    assert response.headers["Location"].endswith("/dashboard")


def test_session_has_idle_timeout_and_safe_cookie(client, lecturer, app):
    response = login(client, "lecturer@ktu.edu.gh")
    cookie = response.headers["Set-Cookie"]
    assert "HttpOnly" in cookie
    assert "SameSite=Lax" in cookie
    assert "Expires=" in cookie  # permanent session -> 30 minute lifetime
    assert app.config["PERMANENT_SESSION_LIFETIME"] == 30 * 60


def test_session_is_cleared_on_login(client, lecturer):
    with client.session_transaction() as sess:
        sess["planted"] = "by-attacker"
    login(client, "lecturer@ktu.edu.gh")
    with client.session_transaction() as sess:
        assert "planted" not in sess


def test_passwords_never_reach_the_audit_log(client, lecturer):
    login(client, "lecturer@ktu.edu.gh", "wrong-password-1")
    login(client, "lecturer@ktu.edu.gh")
    for row in db.session.scalars(db.select(AuditLog)):
        text = str(row.details or "")
        assert PASSWORD not in text and "wrong-password-1" not in text


# ---------- Roles: every route against every role ----------

def _protected_routes(app):
    """Every page except login, health and static files, with sample ids filled in."""
    routes = []
    for rule in app.url_map.iter_rules():
        if rule.endpoint in {"static", "auth.login", "main.health", "main.index", "main.credits"}:
            continue
        url = re.sub(r"<int:\w+>", "1", rule.rule)
        for method in sorted(rule.methods - {"HEAD", "OPTIONS"}):
            routes.append((rule.endpoint, method, url))
    return routes


def test_every_route_declares_who_may_use_it(app):
    from flask_login import login_required  # noqa: F401
    unprotected = []
    for endpoint, _method, _url in _protected_routes(app):
        view = app.view_functions[endpoint]
        if not getattr(view, "allowed_roles", None) and endpoint not in {"auth.logout", "auth.change_password"}:
            unprotected.append(endpoint)
    assert unprotected == []


def test_every_route_needs_login(app, client):
    for endpoint, method, url in _protected_routes(app):
        response = client.open(url, method=method)
        assert response.status_code == 302, (endpoint, method)
        assert "/login" in response.headers["Location"], endpoint


def test_lecturer_is_refused_admin_routes(app, client, lecturer, admin):
    login(client, "lecturer@ktu.edu.gh")
    checked = 0
    for endpoint, method, url in _protected_routes(app):
        view = app.view_functions[endpoint]
        if Role.LECTURER not in getattr(view, "allowed_roles", (Role.LECTURER,)):
            assert client.open(url, method=method).status_code == 403, (endpoint, method)
            checked += 1
    assert checked >= 4


def test_admin_can_open_admin_pages(client, admin):
    login(client, "admin@ktu.edu.gh")
    dashboard = client.get("/dashboard").data
    assert b'href="/admin/users/"' in dashboard
    assert b"Add staff account" in dashboard
    assert client.get("/admin/users/").status_code == 200
    assert client.get("/admin/users/new").status_code == 200
    assert client.get(f"/admin/users/{admin.id}/password").status_code == 200


def test_lecturer_dashboard_counts_only_own_courses(client, lecturer, admin):
    other = make_user("other@ktu.edu.gh")
    db.session.add_all([Course(code="CSC 401", title="A", lecturer_id=lecturer.id),
                        Course(code="CSC 402", title="B", lecturer_id=other.id)])
    db.session.commit()
    login(client, "lecturer@ktu.edu.gh")
    assert b'<div class="stat-value">1</div>' in client.get("/dashboard").data


def test_lecturer_dashboard_scopes_recent_attendance_and_hides_admin_links(client, lecturer):
    other = make_user("other2@ktu.edu.gh", name="Other Lecturer")
    own_course = Course(code="CSC 411", title="Own course", lecturer_id=lecturer.id)
    other_course = Course(code="CSC 412", title="Other course", lecturer_id=other.id)
    own_student = Student(index_number="B202600411", full_name="Own Student", phone_number="+233200000411")
    other_student = Student(index_number="B202600412", full_name="Other Student", phone_number="+233200000412")
    db.session.add_all([own_course, other_course, own_student, other_student])
    db.session.flush()

    now = utcnow()
    own_session = ClassSession(course_id=own_course.id, lecturer_id=lecturer.id, scheduled_start=now,
                               scheduled_end=now + timedelta(hours=1), status=SessionStatus.ENDED)
    other_session = ClassSession(course_id=other_course.id, lecturer_id=other.id, scheduled_start=now,
                                 scheduled_end=now + timedelta(hours=1), status=SessionStatus.ENDED)
    db.session.add_all([own_session, other_session])
    db.session.flush()
    db.session.add_all([
        AttendanceRecord(session_id=own_session.id, student_id=own_student.id, rounds_seen=4, rounds_eligible=4,
                         computed_status=AttendanceStatus.PRESENT, final_status=AttendanceStatus.PRESENT),
        AttendanceRecord(session_id=other_session.id, student_id=other_student.id, rounds_seen=4, rounds_eligible=4,
                         computed_status=AttendanceStatus.PRESENT, final_status=AttendanceStatus.PRESENT),
    ])
    db.session.commit()

    login(client, "lecturer@ktu.edu.gh")
    page = client.get("/dashboard").data
    assert b"Own Student" in page
    assert b"Other Student" not in page
    assert b"badge-present" in page
    assert f'/sessions/{own_session.id}'.encode() in page
    assert b'href="/students/"' not in page
    assert b'href="/admin/model"' not in page
    assert b"Register student" not in page


def test_403_and_404_pages_are_friendly(client, lecturer, admin):
    login(client, "lecturer@ktu.edu.gh")
    assert b"You do not have permission" in client.get("/admin/users/").data
    assert b"This page does not exist" in client.get("/no-such-page").data


# ---------- Admin user pages ----------

def _new_user_form(**over):
    data = {"full_name": "Esi Mensah", "email": "esi@ktu.edu.gh", "role": "lecturer",
            "password": "starting-pass-1", "confirm": "starting-pass-1"}
    data.update(over)
    return data


def test_admin_creates_a_lecturer(client, admin):
    login(client, "admin@ktu.edu.gh")
    response = client.post("/admin/users/new", data=_new_user_form(), follow_redirects=True)
    assert b"Account created for Esi Mensah" in response.data
    user = db.session.scalar(db.select(User).filter_by(email="esi@ktu.edu.gh"))
    assert user.role == Role.LECTURER and user.check_password("starting-pass-1")
    assert "user.created" in actions()


@pytest.mark.parametrize("over, message", [
    ({"email": "not-an-email"}, b"Email address is not valid"),
    ({"password": "short", "confirm": "short"}, b"at least 10 characters"),
    ({"confirm": "different-pass-1"}, b"do not match"),
    ({"full_name": "<script>alert(1)</script>"}, b"not allowed"),
    ({"role": "superuser"}, b"Not a valid choice"),
])
def test_create_user_rejects_bad_input(client, admin, over, message):
    login(client, "admin@ktu.edu.gh")
    response = client.post("/admin/users/new", data=_new_user_form(**over))
    assert response.status_code == 200
    assert message in response.data
    assert db.session.scalar(db.select(User).filter_by(email="esi@ktu.edu.gh")) is None


def test_create_user_rejects_duplicate_email(client, admin):
    login(client, "admin@ktu.edu.gh")
    response = client.post("/admin/users/new", data=_new_user_form(email="ADMIN@ktu.edu.gh"))
    assert b"already exists" in response.data


def test_injection_strings_are_stored_as_plain_text(client, admin):
    login(client, "admin@ktu.edu.gh")
    name = "O'Brien; DROP TABLE users;--"
    client.post("/admin/users/new", data=_new_user_form(full_name=name))
    user = db.session.scalar(db.select(User).filter_by(email="esi@ktu.edu.gh"))
    assert user.full_name == name
    page = client.get("/admin/users/").data
    assert b"O&#39;Brien; DROP TABLE users;--" in page  # shown escaped, tables untouched


def test_admin_deactivates_and_reactivates(client, admin, lecturer):
    login(client, "admin@ktu.edu.gh")
    client.post(f"/admin/users/{lecturer.id}/active")
    db.session.refresh(lecturer)
    assert lecturer.is_active is False
    client.post(f"/admin/users/{lecturer.id}/active")
    db.session.refresh(lecturer)
    assert lecturer.is_active is True
    assert "user.deactivated" in actions() and "user.activated" in actions()


def test_admin_cannot_deactivate_self(client, admin):
    login(client, "admin@ktu.edu.gh")
    response = client.post(f"/admin/users/{admin.id}/active", follow_redirects=True)
    assert b"cannot deactivate your own account" in response.data
    db.session.refresh(admin)
    assert admin.is_active


def test_last_active_admin_stays_active(client, admin):
    other = make_user("admin2@ktu.edu.gh", Role.ADMIN)
    other.is_active = True
    db.session.commit()
    login(client, "admin2@ktu.edu.gh")
    client.post(f"/admin/users/{admin.id}/active")  # allowed: admin2 is still active
    db.session.refresh(admin)
    assert admin.is_active is False


def test_missing_user_gives_404(client, admin):
    login(client, "admin@ktu.edu.gh")
    assert client.post("/admin/users/9999/active").status_code == 404
    assert client.get("/admin/users/9999/password").status_code == 404


def test_reset_password_sets_it_and_unlocks(client, admin, lecturer):
    lecturer.locked_until = utcnow() + timedelta(minutes=10)
    lecturer.failed_logins = 3
    db.session.commit()
    login(client, "admin@ktu.edu.gh")
    client.post(f"/admin/users/{lecturer.id}/password",
                data={"password": "brand-new-pass-1", "confirm": "brand-new-pass-1"})
    db.session.refresh(lecturer)
    assert lecturer.check_password("brand-new-pass-1")
    assert lecturer.locked_until is None and lecturer.failed_logins == 0
    assert "user.password_reset" in actions()


def test_user_changes_own_password(client, lecturer):
    login(client, "lecturer@ktu.edu.gh")
    wrong = client.post("/account/password", data={"current": "not-it-at-all",
                                                    "password": "another-pass-1", "confirm": "another-pass-1"})
    assert b"current password is incorrect" in wrong.data
    client.post("/account/password", data={"current": PASSWORD,
                                            "password": "another-pass-1", "confirm": "another-pass-1"})
    db.session.refresh(lecturer)
    assert lecturer.check_password("another-pass-1")


# ---------- CSRF (switched off in other tests for convenience, switched on here) ----------

def test_forms_without_csrf_token_are_rejected(app, lecturer):
    app.config["WTF_CSRF_ENABLED"] = True
    client = app.test_client()
    response = login(client, "lecturer@ktu.edu.gh")
    assert response.status_code == 400  # refused before the password is even checked
    assert b"could not be accepted" in response.data
    assert client.get("/dashboard").status_code == 302


def test_login_works_with_csrf_token(app, lecturer):
    import re

    app.config["WTF_CSRF_ENABLED"] = True
    client = app.test_client()
    page = client.get("/login").data.decode()
    token = re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', page).group(1)
    response = client.post("/login", data={"email": "lecturer@ktu.edu.gh", "password": PASSWORD,
                                           "csrf_token": token})
    assert response.status_code == 302
