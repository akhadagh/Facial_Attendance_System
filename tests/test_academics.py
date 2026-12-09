"""The academic structure, cascading search and lecturer course lists."""

from datetime import timedelta

import pytest

from app.extensions import db
from app.models import (AcademicLevel, AcademicYear, ClassGroup, Classroom, ClassSession, Course, CourseOffering,
                        Department, Faculty, LecturerCourseAllocation, LecturerProfile, Programme, Role, Semester,
                        User, utcnow)

PASSWORD = "correct-horse-1"


def make_user(email, role=Role.LECTURER, name="Test Person"):
    user = User(email=email, full_name=name, role=role, is_active=True)
    user.set_password(PASSWORD)
    db.session.add(user)
    db.session.commit()
    return user


def login(client, email):
    return client.post("/login", data={"email": email, "password": PASSWORD})


@pytest.fixture
def admin(app):
    return make_user("academic-admin@ktu.edu.gh", Role.ADMIN, "Ama Admin")


@pytest.fixture
def lecturer(app):
    return make_user("academic-lecturer@ktu.edu.gh", Role.LECTURER, "Kofi Lecturer")


@pytest.fixture
def structure(app):
    faculty = Faculty(code="FAST", name="Faculty of Applied Science and Technology")
    department = Department(code="CS", name="Department of Computer Science", faculty=faculty)
    programme = Programme(name="BTech Computer Science", department=department, is_verified=True)
    other = Programme(name="HND Computer Science", department=department, is_verified=False)
    level = AcademicLevel(number=100, name="Level 100")
    year = AcademicYear(name="2026/2027", is_current=True)
    semester = Semester(academic_year=year, number=1, name="Semester 1", is_current=True)
    room = Classroom(name="CS Lecture Hall", capacity=120)
    group = ClassGroup(programme=programme, level=level, name="BCS 100 A")
    course = Course(code="CSC 101", title="Introduction to Programming", lecturer_id=None, is_active=True)
    other_course = Course(code="CSC 201", title="Data Structures", lecturer_id=None, is_active=True)
    db.session.add_all([faculty, department, programme, other, level, year, semester, room, group, course,
                        other_course])
    db.session.commit()
    return {"faculty": faculty, "department": department, "programme": programme, "other": other, "level": level,
            "year": year, "semester": semester, "room": room, "group": group, "course": course,
            "other_course": other_course}


def make_offering(structure, course=None, verified=False):
    course = course or structure["course"]
    offering = CourseOffering(
        course=course, academic_year=structure["year"], semester=structure["semester"],
        programme=structure["programme"], level=structure["level"], class_group=structure["group"],
        classroom=structure["room"], is_verified=verified,
        verification_note=None if verified else "Imported from the timetable; confirm the room.",
        is_active=True)
    db.session.add(offering)
    db.session.commit()
    return offering


def test_admin_can_load_every_academic_page(client, admin, structure):
    offering = make_offering(structure)
    login(client, admin.email)
    for url in ("/academics/", "/academics/search", "/academics/my-courses", "/academics/programmes",
                "/academics/departments", "/academics/calendar", "/academics/classes", "/academics/lecturers",
                "/academics/offerings", f"/academics/offerings/{offering.id}/edit"):
        response = client.get(url)
        assert response.status_code == 200, url
    page = client.get("/academics/search").data
    assert b"CSC 101" in page
    assert b"Needs check" in page


def test_lecturer_cannot_open_admin_academic_pages(client, lecturer, structure):
    login(client, lecturer.email)
    for url in ("/academics/programmes", "/academics/departments", "/academics/calendar", "/academics/classes",
                "/academics/lecturers", "/academics/offerings/new"):
        assert client.get(url).status_code == 403, url
    assert client.get("/academics/").status_code == 302  # overview redirects to My courses
    assert client.get("/academics/search").status_code == 200


def test_search_combines_keyword_and_filters(client, admin, structure):
    make_offering(structure)
    login(client, admin.email)
    response = client.get(f"/academics/search?q=programming&programme_id={structure['programme'].id}"
                          f"&level_id={structure['level'].id}")
    page = response.data
    assert b"CSC 101" in page
    assert b"CSC 201" not in page
    empty = client.get("/academics/search?q=does-not-exist")
    assert b"No course offering matches" in empty.data


def test_search_shows_chips_suggestions_and_total(client, admin, structure):
    make_offering(structure)
    login(client, admin.email)
    page = client.get(f"/academics/search?q=programming&programme_id={structure['programme'].id}").data
    assert b"Academic-suggestions" not in page  # datalist id is lower-case
    assert b'academic-suggestions' in page
    assert b"filter-chip" in page
    assert b"Search: programming" in page
    assert b"1 found" in page


def test_admin_can_edit_unassigned_course_and_assign_lecturer(client, admin, lecturer, structure):
    login(client, admin.email)
    course = structure["course"]
    page = client.get(f"/courses/{course.id}/edit")
    assert page.status_code == 200
    assert b"Choose a lecturer" in page.data

    response = client.post(f"/courses/{course.id}/edit", data={
        "code": course.code, "title": course.title, "lecturer_id": lecturer.id,
        "programme": "", "level": "", "programme_id": 0, "level_id": 0,
    })
    assert response.status_code == 302
    db.session.refresh(course)
    assert course.lecturer_id == lecturer.id


def test_admin_edits_programme_details(client, admin, structure):
    login(client, admin.email)
    programme = structure["programme"]
    response = client.post(f"/academics/programmes/{programme.id}/edit", data={
        "name": programme.name, "department_id": structure["department"].id, "award": "BTech",
        "programme_type": "Bachelor of Technology", "duration_years": 4,
        "description": "Applied computing programme", "verification_note": "Checked against the department list",
        "is_verified": "y", "source": "KTU",
    })
    assert response.status_code == 302
    db.session.refresh(programme)
    assert programme.programme_type == "Bachelor of Technology"
    assert programme.duration_years == 4
    assert programme.description == "Applied computing programme"
    assert programme.verification_note == "Checked against the department list"


def test_lecturer_sees_only_assigned_offerings(client, lecturer, structure):
    profile = LecturerProfile(full_name="Kofi Lecturer", user_id=lecturer.id, is_verified=True)
    mine = make_offering(structure)
    theirs = make_offering(structure, course=structure["other_course"])
    db.session.add(profile)
    db.session.flush()
    db.session.add(LecturerCourseAllocation(lecturer_profile=profile, offering=mine, is_verified=True))
    db.session.commit()
    login(client, lecturer.email)
    assert b"CSC 101" in client.get("/academics/my-courses").data
    assert b"CSC 201" not in client.get("/academics/my-courses").data
    page = client.get("/academics/search").data
    assert b"CSC 101" in page and b"CSC 201" not in page


def test_cascade_options_narrow_by_ancestor(client, admin, structure):
    make_offering(structure)
    login(client, admin.email)
    data = client.get(f"/academics/options?faculty_id={structure['faculty'].id}").get_json()
    assert [row["label"] for row in data["department"]] == ["Department of Computer Science"]
    assert [row["label"] for row in data["programme"]] == ["BTech Computer Science"]


def test_admin_can_create_offering_assign_lecturer_and_open_session(client, admin, lecturer, structure):
    login(client, admin.email)
    response = client.post("/academics/offerings/new", data={
        "course_id": structure["course"].id, "academic_year_id": structure["year"].id,
        "semester_id": structure["semester"].id, "programme_id": structure["programme"].id,
        "level_id": structure["level"].id, "class_group_id": structure["group"].id,
        "classroom_id": structure["room"].id, "expected_students": 40, "is_verified": "y",
    })
    assert response.status_code == 302
    offering = db.session.scalar(db.select(CourseOffering))
    assert offering.is_verified and offering.classroom_id == structure["room"].id

    profile = LecturerProfile(full_name="Kofi Lecturer", user_id=lecturer.id, is_verified=True)
    db.session.add(profile)
    db.session.commit()
    response = client.post(f"/academics/offerings/{offering.id}/allocations",
                           data={"lecturer_profile_id": profile.id, "role": "Lecturer", "is_verified": "y"})
    assert response.status_code == 302
    assert db.session.scalar(db.select(LecturerCourseAllocation)) is not None

    client.post("/logout")
    login(client, lecturer.email)
    setup = client.get(f"/sessions/new?offering_id={offering.id}")
    assert setup.status_code == 200
    assert b"BTech Computer Science" in setup.data
    day = (utcnow() + timedelta(days=2)).date().isoformat()
    response = client.post("/sessions/new", data={
        "offering_id": offering.id, "course_id": structure["course"].id, "date": day,
        "start": "10:00", "end": "12:00", "title": "Week 1",
    })
    assert response.status_code == 302
    session = db.session.scalar(db.select(ClassSession))
    assert session.offering_id == offering.id
    assert session.classroom_id == structure["room"].id
    assert session.lecturer_id == lecturer.id


def test_lecturer_cannot_open_another_lecturers_offering(client, admin, lecturer, structure):
    other = make_user("other-lecturer@ktu.edu.gh", Role.LECTURER, "Other Lecturer")
    profile = LecturerProfile(full_name="Other Lecturer", user_id=other.id, is_verified=True)
    offering = make_offering(structure)
    db.session.add(profile)
    db.session.flush()
    db.session.add(LecturerCourseAllocation(lecturer_profile=profile, offering=offering, is_verified=True))
    db.session.commit()
    login(client, lecturer.email)
    assert client.get(f"/sessions/new?offering_id={offering.id}").status_code == 403


def test_offering_verification_and_removal_are_recorded(client, admin, structure):
    offering = make_offering(structure)
    login(client, admin.email)
    assert client.post(f"/academics/offerings/{offering.id}/verify").status_code == 302
    db.session.refresh(offering)
    assert offering.is_verified
    assert client.post(f"/academics/offerings/{offering.id}/delete").status_code == 302
    db.session.refresh(offering)
    assert offering.is_active is False
