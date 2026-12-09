"""Every GET page opens without a 500 for an admin and for a lecturer."""

import re
from datetime import timedelta

import pytest

from app.extensions import db
from app.models import (AcademicLevel, AcademicYear, AttendanceRecord, ClassGroup, Classroom, ClassSession,
                        Course, CourseOffering, Department, FaceSample, Faculty, LecturerCourseAllocation,
                        LecturerProfile, Programme, Role, SampleSplit, Semester, Student, StudentStatus, User, utcnow)
from app.services import face_store

# Camera previews are endless MJPEG streams; they need a live camera and cannot be smoke-tested here.
SKIP = {"static", "main.health", "auth.logout", "sessions.stream", "enrolment.capture_stream"}
PASSWORD = "correct-horse-1"


def _user(email, role, name):
    user = User(email=email, full_name=name, role=role, is_active=True)
    user.set_password(PASSWORD)
    db.session.add(user)
    db.session.flush()
    return user


@pytest.fixture
def smoke_data(app):
    admin = _user("pages-admin@ktu.edu.gh", Role.ADMIN, "Ama Admin")
    lecturer = _user("pages-lecturer@ktu.edu.gh", Role.LECTURER, "Kofi Lecturer")
    faculty = Faculty(code="FAST", name="Faculty of Applied Science and Technology")
    department = Department(code="CS", name="Computer Science", faculty=faculty)
    programme = Programme(name="BTech Computer Science", department=department, is_verified=True)
    level = AcademicLevel(number=100, name="Level 100")
    year = AcademicYear(name="2026/2027", is_current=True)
    semester = Semester(academic_year=year, number=1, name="Semester 1", is_current=True)
    room = Classroom(name="CS Lecture Hall", capacity=120)
    group = ClassGroup(programme=programme, level=level, name="BCS 100 A")
    assigned = Course(code="CSC 101", title="Introduction to Programming", lecturer_id=lecturer.id, is_active=True)
    unassigned = Course(code="CSC 201", title="Data Structures", lecturer_id=None, is_active=True)
    student = Student(index_number="B0100001", full_name="Ama Student", phone_number="+233200000001",
                      status=StudentStatus.ACTIVE)
    db.session.add_all([faculty, department, programme, level, year, semester, room, group, assigned,
                        unassigned, student])
    db.session.flush()
    profile = LecturerProfile(full_name="Kofi Lecturer", user_id=lecturer.id, is_verified=True,
                              department=department)
    offering = CourseOffering(course=assigned, academic_year=year, semester=semester, programme=programme,
                              level=level, class_group=group, classroom=room, is_verified=True, is_active=True)
    db.session.add_all([profile, offering])
    db.session.flush()
    db.session.add(LecturerCourseAllocation(lecturer_profile=profile, offering=offering, role="Lecturer",
                                            is_verified=True))
    start = utcnow().replace(microsecond=0)
    session = ClassSession(course_id=assigned.id, lecturer_id=lecturer.id, title="Week 1",
                           scheduled_start=start, scheduled_end=start + timedelta(hours=1),
                           offering_id=offering.id, classroom_id=room.id)
    db.session.add(session)
    db.session.flush()
    db.session.add(AttendanceRecord(session_id=session.id, student_id=student.id))
    sample = FaceSample(student_id=student.id, file_name="smoke.png", capture_batch="smoke",
                        split=SampleSplit.TRAIN, captured_by=admin.id)
    db.session.add(sample)
    db.session.commit()
    folder = face_store.student_folder(student.id)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / sample.file_name).write_bytes(b"smoke-test image")
    return {
        "admin": admin.id, "lecturer": lecturer.id, "faculty_id": faculty.id, "department_id": department.id,
        "programme_id": programme.id, "level_id": level.id, "year_id": year.id, "semester_id": semester.id,
        "classroom_id": room.id, "group_id": group.id, "profile_id": profile.id,
        "course_id": unassigned.id, "offering_id": offering.id, "student_id": student.id,
        "session_id": session.id, "user_id": lecturer.id, "sample_id": sample.id,
    }


def _fill(rule, ids):
    return re.sub(r"<(?:int:)?(\w+)>", lambda m: str(ids[m.group(1)]), rule)


def _login(client, email):
    return client.post("/login", data={"email": email, "password": PASSWORD})


@pytest.mark.parametrize("role", ["admin", "lecturer"])
def test_every_get_page_opens(app, client, smoke_data, role):
    email = "pages-admin@ktu.edu.gh" if role == "admin" else "pages-lecturer@ktu.edu.gh"
    assert _login(client, email).status_code == 302
    for rule in app.url_map.iter_rules():
        if "GET" not in rule.methods or rule.endpoint in SKIP:
            continue
        url = _fill(rule.rule, smoke_data)
        response = client.get(url)
        assert response.status_code < 500, f"{role} {url} returned {response.status_code}"
