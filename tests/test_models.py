"""Data integrity tests (Stage 3 gate).

They run on SQLite by default, and on real MySQL when TEST_DATABASE_URL is set.
"""

from datetime import timedelta

import pytest
from sqlalchemy.exc import IntegrityError, OperationalError, StatementError

# MySQL reports a broken CHECK rule as error 3819, which the driver files under OperationalError.
CHECK_FAILED = (IntegrityError, OperationalError)

from app.extensions import db
from app.models import (AttendanceRecord, AttendanceStatus, Channel, ClassSession, Consent, ConsentStatus, Course,
                        Enrolment, FaceSample, NotificationKind, NotificationOutbox, Role, RoundSighting, Student,
                        User, VerificationRound, audit, utcnow)


# --- helpers that build valid rows -----------------------------------------

def make_user(email="lecturer@ktu.edu.gh", role=Role.LECTURER):
    user = User(email=email, full_name="Dr Ama Mensah", role=role)
    user.set_password("a-long-test-password")
    db.session.add(user)
    db.session.flush()
    return user


def make_student(index="B202312345", phone="+233241234567", name="Kofi Boateng"):
    student = Student(index_number=index, full_name=name, phone_number=phone)
    db.session.add(student)
    db.session.flush()
    return student


def make_course(lecturer, code="CSC 401"):
    course = Course(code=code, title="Computer Vision", lecturer_id=lecturer.id)
    db.session.add(course)
    db.session.flush()
    return course


def make_session(course, minutes=120):
    start = utcnow().replace(microsecond=0)
    session = ClassSession(course_id=course.id, lecturer_id=course.lecturer_id,
                           scheduled_start=start, scheduled_end=start + timedelta(minutes=minutes))
    db.session.add(session)
    db.session.flush()
    return session


def expect_refused(*rows, error=IntegrityError):
    """Adding these rows must be refused by the database, and nothing must be saved."""
    for row in rows:
        db.session.add(row)
    with pytest.raises(error):
        db.session.flush()
    db.session.rollback()


@pytest.fixture
def setup(app):
    lecturer = make_user()
    student = make_student()
    course = make_course(lecturer)
    session = make_session(course)
    db.session.commit()
    return lecturer, student, course, session


# --- the 13 tables exist -----------------------------------------------------

def test_all_planned_tables_exist(app):
    from sqlalchemy import inspect

    tables = set(inspect(db.engine).get_table_names())
    expected = {"users", "courses", "students", "enrolments", "consents", "face_samples", "recognition_models",
                "class_sessions", "verification_rounds", "round_sightings", "attendance_records",
                "notification_outbox", "audit_log"}
    assert expected <= tables


# --- duplicates are refused ------------------------------------------------

def test_duplicate_index_number_refused(setup):
    expect_refused(Student(index_number="B202312345", full_name="Someone Else", phone_number="+233200000000"))


def test_duplicate_phone_number_refused(setup):
    expect_refused(Student(index_number="B209999999", full_name="Someone Else", phone_number="+233241234567"))


def test_duplicate_user_email_refused(setup):
    other = User(email="lecturer@ktu.edu.gh", full_name="X", role=Role.ADMIN, password_hash="x")
    expect_refused(other)


def test_duplicate_course_code_refused(setup):
    lecturer, *_ = setup
    expect_refused(Course(code="CSC 401", title="Again", lecturer_id=lecturer.id))


def test_duplicate_enrolment_refused(setup):
    _, student, course, _ = setup
    db.session.add(Enrolment(course_id=course.id, student_id=student.id))
    db.session.commit()
    expect_refused(Enrolment(course_id=course.id, student_id=student.id))


def test_second_attendance_record_for_same_session_refused(setup):
    _, student, _, session = setup
    db.session.add(AttendanceRecord(session_id=session.id, student_id=student.id))
    db.session.commit()
    expect_refused(AttendanceRecord(session_id=session.id, student_id=student.id))
    assert db.session.query(AttendanceRecord).count() == 1


def test_same_student_can_attend_different_sessions(setup):
    _, student, course, session = setup
    other = make_session(course)
    db.session.add_all([AttendanceRecord(session_id=session.id, student_id=student.id),
                        AttendanceRecord(session_id=other.id, student_id=student.id)])
    db.session.commit()
    assert db.session.query(AttendanceRecord).count() == 2


def test_duplicate_round_number_and_sighting_refused(setup):
    _, student, _, session = setup
    round_1 = VerificationRound(session_id=session.id, round_no=1, started_at=utcnow())
    db.session.add(round_1)
    db.session.commit()
    expect_refused(VerificationRound(session_id=session.id, round_no=1, started_at=utcnow()))
    db.session.add(RoundSighting(round_id=round_1.id, student_id=student.id, first_at=utcnow(), best_distance=42.0))
    db.session.commit()
    expect_refused(RoundSighting(round_id=round_1.id, student_id=student.id, first_at=utcnow(), best_distance=40.0))


def test_duplicate_message_refused_but_other_kinds_allowed(setup):
    _, student, _, session = setup

    def sms():
        return NotificationOutbox(session_id=session.id, student_id=student.id, channel=Channel.SMS,
                                  kind=NotificationKind.SMS_STUDENT_RESULT, recipient=student.phone_number)

    db.session.add(sms())
    db.session.add(NotificationOutbox(session_id=session.id, channel=Channel.EMAIL,
                                      kind=NotificationKind.EMAIL_LECTURER_SUMMARY, recipient="lecturer@ktu.edu.gh"))
    db.session.commit()
    expect_refused(sms())
    assert db.session.query(NotificationOutbox).count() == 2


# --- rules on values ---------------------------------------------------------

def test_session_must_end_after_it_starts(setup):
    _, _, course, _ = setup
    start = utcnow()
    expect_refused(ClassSession(course_id=course.id, lecturer_id=course.lecturer_id,
                                scheduled_start=start, scheduled_end=start - timedelta(minutes=1)), error=CHECK_FAILED)


def test_rounds_seen_cannot_exceed_rounds_held(setup):
    _, student, _, session = setup
    expect_refused(AttendanceRecord(session_id=session.id, student_id=student.id, rounds_seen=5, rounds_eligible=4), error=CHECK_FAILED)


def test_minutes_late_cannot_be_negative(setup):
    _, student, _, session = setup
    expect_refused(AttendanceRecord(session_id=session.id, student_id=student.id, minutes_late=-3), error=CHECK_FAILED)


def test_unknown_status_value_refused(setup):
    _, student, _, session = setup
    record = AttendanceRecord(session_id=session.id, student_id=student.id)
    record.final_status = "maybe"
    expect_refused(record, error=(StatementError, LookupError))


def test_late_is_a_valid_final_status(setup):
    _, student, _, session = setup
    db.session.add(AttendanceRecord(session_id=session.id, student_id=student.id,
                                    final_status=AttendanceStatus.LATE, minutes_late=12))
    db.session.commit()
    stored = db.session.query(AttendanceRecord).one()
    assert stored.final_status is AttendanceStatus.LATE and stored.minutes_late == 12


# --- relationships and deletion --------------------------------------------

def test_attendance_for_missing_student_refused(setup):
    *_, session = setup
    expect_refused(AttendanceRecord(session_id=session.id, student_id=999999))


def test_student_with_attendance_cannot_be_deleted(setup):
    _, student, _, session = setup
    db.session.add(AttendanceRecord(session_id=session.id, student_id=student.id))
    db.session.commit()
    db.session.delete(student)
    with pytest.raises(IntegrityError):
        db.session.flush()
    db.session.rollback()


def test_face_sample_rows_removed_with_student(setup):
    lecturer, *_ = setup
    student = make_student(index="B200000001", phone="+233200000001")
    db.session.add(FaceSample(student_id=student.id, file_name="a1b2c3.png", capture_batch="b1",
                              captured_by=lecturer.id))
    db.session.commit()
    db.session.delete(student)
    db.session.commit()
    assert db.session.query(FaceSample).count() == 0


def test_failed_transaction_saves_nothing(setup):
    db.session.add(Student(index_number="B201111111", full_name="Ok Student", phone_number="+233201111111"))
    db.session.add(Student(index_number="B202312345", full_name="Duplicate", phone_number="+233202222222"))
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()
    assert db.session.query(Student).filter_by(index_number="B201111111").first() is None


# --- users, consent, audit ----------------------------------------------------

def test_password_is_hashed_never_stored(app):
    user = make_user()
    assert "a-long-test-password" not in user.password_hash
    assert user.password_hash.startswith("scrypt:")
    assert user.check_password("a-long-test-password")
    assert not user.check_password("wrong-password")


def test_short_password_rejected(app):
    with pytest.raises(ValueError):
        User(email="x@ktu.edu.gh", full_name="X", role=Role.ADMIN).set_password("short")


def test_latest_consent_decision_wins(setup):
    lecturer, student, *_ = setup
    assert student.current_consent is None and not student.has_consent
    db.session.add(Consent(student_id=student.id, status=ConsentStatus.GIVEN, form_version="v1",
                           recorded_by=lecturer.id, recorded_at=utcnow() - timedelta(days=1)))
    db.session.add(Consent(student_id=student.id, status=ConsentStatus.WITHDRAWN, form_version="v1",
                           recorded_by=lecturer.id, recorded_at=utcnow()))
    db.session.commit()
    db.session.refresh(student)
    assert student.current_consent is ConsentStatus.WITHDRAWN and not student.has_consent


def test_audit_refuses_secret_fields(app):
    with pytest.raises(ValueError, match="password"):
        audit("user.created", details={"Password": "x"})


def test_audit_row_saved(setup):
    lecturer, *_ = setup
    audit("session.created", user_id=lecturer.id, entity="class_session", entity_id=1, details={"course": "CSC 401"})
    db.session.commit()
    from app.models import AuditLog

    row = db.session.query(AuditLog).one()
    assert row.details == {"course": "CSC 401"} and row.created_at is not None


def test_names_with_ghanaian_characters_round_trip(app):
    make_student(index="B203333333", phone="+233203333333", name="Ɔkomfo Anɔkye Nkrumah")
    db.session.commit()
    db.session.expire_all()
    assert db.session.query(Student).one().full_name == "Ɔkomfo Anɔkye Nkrumah"


def test_migrations_match_the_models(app):
    """The tables built by the migrations must equal what the models describe (MySQL only)."""
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    from tests.conftest import USING_MYSQL

    if not USING_MYSQL:
        pytest.skip("checked on MySQL, where the tables come from the migrations")
    with db.engine.connect() as conn:
        differences = compare_metadata(MigrationContext.configure(conn), db.metadata)
    assert differences == []
