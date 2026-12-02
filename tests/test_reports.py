"""Stage 8: session history, attendance summaries, late-arrival reports and CSV export."""

from datetime import date, datetime, timedelta

import pytest

from app.extensions import db
from app.models import (AttendanceRecord, AttendanceStatus, AuditLog, ClassSession, Role, SessionStatus,
                        StatusSource)
from app.services import courses as course_service
from app.services import reports
from tests.test_auth import login, make_user
from tests.test_enrolment import student

P, L, A, R = AttendanceStatus.PRESENT, AttendanceStatus.LATE, AttendanceStatus.ABSENT, AttendanceStatus.REVIEW


def make_session(course, day, statuses, status=SessionStatus.FINALISED, hour=8):
    """A session on `day` with one record per (student, status, minutes late)."""
    start = datetime(2027, 2, day, hour, 0)
    s = ClassSession(course_id=course.id, lecturer_id=course.lecturer_id, scheduled_start=start,
                     scheduled_end=start + timedelta(hours=2), status=status, started_at=start)
    db.session.add(s)
    db.session.flush()
    for stu, st, late in statuses:
        db.session.add(AttendanceRecord(
            session_id=s.id, student_id=stu.id, final_status=st, computed_status=st, minutes_late=late,
            arrival_at=start + timedelta(minutes=late or 0) if st in (P, L) else None,
            rounds_seen=1 if st in (P, L) else 0, rounds_eligible=1, status_source=StatusSource.AUTO))
    db.session.commit()
    return s


@pytest.fixture
def data(app):
    admin = make_user("admin@ktu.edu.gh", Role.ADMIN, name="Ama Admin")
    kofi = make_user("kofi@ktu.edu.gh", Role.LECTURER, name="Kofi Lecturer")
    esi = make_user("esi@ktu.edu.gh", Role.LECTURER, name="Esi Lecturer")
    a, b, c = student(admin, 0), student(admin, 1), student(admin, 2)
    csc = course_service.save_course(actor=admin, code="CSC 401", title="AI", lecturer_id=kofi.id)
    mat = course_service.save_course(actor=admin, code="MAT 201", title="Calculus", lecturer_id=esi.id)
    s1 = make_session(csc, 1, [(a, P, None), (b, L, 15), (c, A, None)])
    s2 = make_session(csc, 2, [(a, L, 20), (b, L, 12), (c, A, None)])
    s3 = make_session(csc, 3, [(a, P, None), (b, R, None), (c, L, 25)], status=SessionStatus.ENDED)
    s4 = make_session(mat, 2, [(a, L, 11), (b, P, None)])
    return dict(admin=admin, kofi=kofi, esi=esi, a=a, b=b, c=c, csc=csc, mat=mat, s1=s1, s2=s2, s3=s3, s4=s4)


def F(**kw):
    return reports.Filters(**kw)


def test_filters_parse_and_report_errors():
    from werkzeug.datastructures import MultiDict
    f = reports.Filters.from_args(MultiDict({"course_id": "3", "date_from": "2027-02-01", "date_to": "2027-02-05",
                                             "status": "finalised"}))
    assert (f.course_id, f.date_from, f.date_to, f.status, f.errors) == (
        3, date(2027, 2, 1), date(2027, 2, 5), SessionStatus.FINALISED, [])
    assert f.as_args() == {"course_id": 3, "date_from": "2027-02-01", "date_to": "2027-02-05", "status": "finalised"}
    bad = reports.Filters.from_args(MultiDict({"date_from": "2027-13-01", "status": "nope"}))
    assert len(bad.errors) == 2
    backwards = reports.Filters.from_args(MultiDict({"date_from": "2027-02-05", "date_to": "2027-02-01"}))
    assert backwards.errors == ["The To date is before the From date."]


def test_history_counts_filters_and_lecturer_scope(data):
    rows, pages = reports.session_history(data["admin"], F())
    assert pages == 1 and [r.session.id for r in rows] == [data["s3"].id, data["s4"].id, data["s2"].id, data["s1"].id]
    s1 = next(r for r in rows if r.session.id == data["s1"].id)
    assert s1.counts == {"present": 1, "late": 1, "absent": 1} and s1.attended == 2
    assert [r.session.id for r in reports.session_history(data["esi"], F())[0]] == [data["s4"].id]
    assert len(reports.session_history(data["kofi"], F())[0]) == 3
    only_day_2 = reports.session_history(data["admin"], F(date_from=date(2027, 2, 2), date_to=date(2027, 2, 2)))[0]
    assert {r.session.id for r in only_day_2} == {data["s2"].id, data["s4"].id}  # "to" includes the whole day
    ended = reports.session_history(data["admin"], F(status=SessionStatus.ENDED))[0]
    assert [r.session.id for r in ended] == [data["s3"].id]


def test_history_pages(app, data, monkeypatch):
    monkeypatch.setattr(reports, "PAGE_SIZE", 3)
    first, pages = reports.session_history(data["admin"], F(), page=1)
    second, _ = reports.session_history(data["admin"], F(), page=2)
    assert pages == 2 and len(first) == 3 and len(second) == 1
    assert reports.session_history(data["admin"], F(), page=99)[0][0].session.id == second[0].session.id


def test_course_summary_counts_only_finalised_sessions(data):
    rows, sessions = reports.course_summary(data["admin"], F(course_id=data["csc"].id))
    assert sessions == 2  # s3 is only ENDED
    by = {r.student.id: r for r in rows}
    a, b, c = by[data["a"].id], by[data["b"].id], by[data["c"].id]
    assert (a.present, a.late, a.absent, a.rate, a.average_late) == (1, 1, 0, 1.0, 20)
    assert (b.late, b.minutes_late, b.average_late) == (2, 27, 13.5)
    assert (c.absent, c.rate) == (2, 0.0)
    assert rows[0].student.id == data["c"].id  # lowest attendance first


def test_lecturers_never_see_other_courses_in_reports(data):
    assert reports.course_summary(data["esi"], F(course_id=data["csc"].id)) == ([], 0)
    assert [c.code for c in reports.visible_courses(data["kofi"])] == ["CSC 401"]
    assert len(reports.visible_courses(data["admin"])) == 2


def test_late_report_and_most_often_late(data):
    rows = reports.late_arrivals(data["admin"], F())
    assert sorted(r.record.minutes_late for r in rows) == [11, 12, 15, 20]  # s3's 25 is not finalised
    top = reports.late_by_student(rows)
    assert {(s.id, n, m) for s, n, m in top} == {(data["a"].id, 2, 31), (data["b"].id, 2, 27)}
    assert top[0][0].id == data["a"].id  # same count: more minutes first
    only_csc = reports.late_arrivals(data["kofi"], F())
    assert sorted(r.record.minutes_late for r in only_csc) == [12, 15, 20]


def test_csv_is_safe_for_spreadsheets(data):
    data["a"].full_name = "=HYPERLINK(\"http://x\")"
    db.session.commit()
    text = reports.session_csv(data["s1"])
    assert text.startswith("﻿Index number,Name,Status")
    assert "'=HYPERLINK" in text and "\r\n" in text
    assert data["a"].phone_number not in text  # phone numbers are never exported
    lines = text.strip().split("\r\n")
    assert len(lines) == 4 and ",LATE,08:15,15," in text


def test_summary_and_late_csv_columns(data):
    rows, _ = reports.course_summary(data["admin"], F(course_id=data["csc"].id))
    text = reports.summary_csv(rows)
    assert "Attendance %" in text and "100.0" in text and "0.0" in text
    late = reports.late_csv(reports.late_arrivals(data["admin"], F(course_id=data["csc"].id)))
    assert late.count("\r\n") == 4 and "2027-02-01,CSC 401" in late


# ---------- pages ----------

def test_history_page_filters_and_shows_counts(client, data):
    login(client, "kofi@ktu.edu.gh")
    page = client.get("/sessions/").data
    assert b"CSC 401" in page and b"MAT 201" not in page
    page = client.get("/sessions/?status=ended").data
    assert page.count(b"/sessions/" + str(data["s3"].id).encode()) >= 1 and b"Mon 01 Feb 2027" not in page
    page = client.get("/sessions/?date_from=bad", follow_redirects=True).data
    assert b"From date is not a valid date" in page


def test_report_pages_and_downloads_are_logged(client, data):
    login(client, "kofi@ktu.edu.gh")
    assert b"Choose a course to see its report" in client.get("/reports/").data
    page = client.get(f"/reports/?course_id={data['csc'].id}").data
    assert b"2 finalised sessions" in page and b"Download CSV" in page
    r = client.get(f"/reports/summary.csv?course_id={data['csc'].id}")
    assert r.status_code == 200 and r.mimetype == "text/csv" and "attendance-CSC401" in r.headers["Content-Disposition"]
    assert client.get(f"/reports/?course_id={data['mat'].id}").status_code == 404  # not their course
    assert client.get(f"/reports/summary.csv?course_id={data['mat'].id}").status_code == 404
    assert client.get("/reports/summary.csv").status_code == 400
    late = client.get("/reports/late").data
    assert b"Most often late" in late and b"<strong>3</strong> late arrivals" in late
    assert client.get("/reports/late.csv").status_code == 200
    logs = db.session.scalars(db.select(AuditLog).filter_by(action="report.exported")).all()
    assert {log.entity for log in logs} == {"course_summary", "late_arrivals"}


def test_session_csv_only_when_finalised_and_only_for_owner(client, data):
    login(client, "kofi@ktu.edu.gh")
    r = client.get(f"/sessions/{data['s1'].id}/export.csv")
    assert r.status_code == 200 and b"Index number" in r.data
    assert client.get(f"/sessions/{data['s3'].id}/export.csv").status_code == 409
    assert client.get(f"/sessions/{data['s4'].id}/export.csv").status_code == 403
    assert b"Download CSV" in client.get(f"/sessions/{data['s1'].id}").data


def test_students_cannot_be_reached_without_login(client, data):
    for url in ("/reports/", "/reports/late", "/reports/late.csv", f"/sessions/{data['s1'].id}/export.csv"):
        assert client.get(url).status_code in (302, 401)
