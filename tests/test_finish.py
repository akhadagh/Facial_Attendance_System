"""Stages 10 and 11: admin reopen with corrections, audit log page, Test evaluation, retention purge,
and security checks with hostile input."""

import pytest

from app.extensions import db
from app.models import (AttendanceStatus, AuditLog, FaceSample, NotificationOutbox, NotificationStatus,
                        RecognitionModel, SampleSplit, SessionStatus)
from app.notify import outbox
from app.services import ServiceError, calibration, evaluation, training
from app.services import sessions as service
from tests.test_attendance import _simulate, setup  # noqa: F401  (fixture)
from tests.test_auth import login, make_user
from tests.test_enrolment import add_images, student
from tests.test_messages import FakeEmail, FakeSms
from tests.test_threshold import add_validation, data  # noqa: F401  (fixture)


def finalised(setup):
    s, lecturer = setup["session"], setup["lecturer"]
    service.start_session(s, actor=lecturer)
    _simulate(s, setup["a"], setup["b"])
    service.end_session(s, actor=lecturer)
    rec_c = next(x for x in s.records if x.student_id == setup["c"].id)
    service.decide(rec_c, AttendanceStatus.ABSENT, actor=lecturer, reason=None)
    service.finalise(s, actor=lecturer)
    return s


def rows(session):
    return {(m.student_id, m.kind.value): m for m in
            db.session.scalars(db.select(NotificationOutbox).filter_by(session_id=session.id))}


# ---------- reopen ----------

def test_reopen_sends_corrections_only_for_changed_results(setup):
    s = finalised(setup)
    outbox.run_pass(FakeSms(), FakeEmail())  # everything goes out
    admin, c = setup["admin"], setup["c"]
    with pytest.raises(ServiceError, match="Only an admin"):
        service.reopen(s, actor=setup["lecturer"], reason="Paper register differs")
    with pytest.raises(ServiceError, match="reason"):
        service.reopen(s, actor=admin, reason="no")
    assert service.reopen(s, actor=admin, reason="Paper register shows C present") == 0
    assert s.status == SessionStatus.ENDED and s.finalised_at is None
    rec_c = next(x for x in s.records if x.student_id == c.id)
    service.decide(rec_c, AttendanceStatus.PRESENT, actor=admin, reason="Paper register")
    assert service.finalise(s, actor=admin) == 2  # C's SMS + the lecturer summary
    by = rows(s)
    assert len(by) == 4  # still one row per recipient
    sms_c = by[(c.id, "sms_student_result")]
    assert sms_c.status == NotificationStatus.QUEUED and sms_c.body.startswith("KTU Attendance CORRECTION: ")
    assert ": PRESENT." in sms_c.body and len(sms_c.body) <= 160
    assert by[(None, "email_lecturer_summary")].body.startswith("CORRECTED SUMMARY")
    assert by[(setup["a"].id, "sms_student_result")].status == NotificationStatus.SUBMITTED  # unchanged: not re-sent
    sms = FakeSms()
    outbox.run_pass(sms, FakeEmail())
    assert [to for to, _ in sms.sent] == [c.phone_number]
    log = db.session.scalar(db.select(AuditLog).filter_by(action="session.reopened"))
    assert log.details["reason"] == "Paper register shows C present"


def test_reopen_cancels_unsent_messages_and_refinalise_requeues_them(setup):
    s = finalised(setup)
    assert service.reopen(s, actor=setup["admin"], reason="Check results again") == 4
    assert {m.status for m in rows(s).values()} == {NotificationStatus.CANCELLED}
    assert outbox.run_pass(FakeSms(), FakeEmail()).sent == 0  # cancelled messages are never sent
    assert service.finalise(s, actor=setup["admin"]) == 4
    by = rows(s)
    assert {m.status for m in by.values()} == {NotificationStatus.QUEUED}
    assert not any("CORRECTION" in (m.body or "") for m in by.values())  # nothing had gone out yet


def test_reopen_through_the_page_is_admin_only(client, setup):
    s = finalised(setup)
    login(client, "lecturer@ktu.edu.gh")
    assert b"Reopen session" not in client.get(f"/sessions/{s.id}").data
    assert client.post(f"/sessions/{s.id}/reopen", data={"reason": "test reason"}).status_code == 403
    client.post("/logout")
    login(client, "admin@ktu.edu.gh")
    assert b"Reopen session" in client.get(f"/sessions/{s.id}").data
    r = client.post(f"/sessions/{s.id}/reopen", data={"reason": "Paper register differs"}, follow_redirects=True)
    assert b"Session reopened" in r.data and b"Finalise" in r.data


# ---------- audit log ----------

def test_audit_log_page_filters_and_is_admin_only(client, setup):
    finalised(setup)
    login(client, "lecturer@ktu.edu.gh")
    assert client.get("/admin/audit/").status_code == 403
    client.post("/logout")
    login(client, "admin@ktu.edu.gh")
    page = client.get("/admin/audit/").data
    assert b"session.finalised" in page and b"session.started" in page
    only = client.get("/admin/audit/?action=session").data
    assert b"<code>session.started" in only and b"<code>session.finalised" in only
    assert b"<code>model.trained" not in only  # (still offered in the filter list)
    lec = setup["lecturer"].id
    assert b"<code>model.trained" not in client.get(f"/admin/audit/?user_id={lec}").data
    assert b"Dates must be valid" in client.get("/admin/audit/?date_from=x", follow_redirects=True).data


# ---------- evaluation on Test images ----------

def test_evaluation_needs_threshold_and_test_images_then_reports(data):
    add_validation(data)
    with pytest.raises(ServiceError, match="threshold"):
        evaluation.run()
    calibration.save_threshold(data["model"], calibration.calibrate().suggestion.threshold, actor=data["admin"])
    with pytest.raises(ServiceError, match="no Test images"):
        evaluation.run()
    admin = data["admin"]
    add_images(data["a"], admin, 2, seed=10, split=SampleSplit.TEST, batch="20261204-1")
    add_images(data["b"], admin, 2, seed=20, split=SampleSplit.TEST, batch="20261204-1")
    stranger = student(admin, 50)
    add_images(stranger, admin, 2, seed=77, split=SampleSplit.TEST, batch="20261204-1")
    ev = evaluation.run()
    r = ev.result
    assert (r.genuine, r.impostor) == (4, 2) and r.recall == 1.0 and r.far == 0.0
    assert len(ev.found.seconds) == 6 and ev.ms_per_face >= 0
    text = evaluation.report_markdown(ev, lighting="lab", distance="1 m", camera="laptop")
    assert "| Recall (correctly recognised) | 100.0% |" in text and "Model version: 1" in text
    assert "Student" not in text and "B0" not in text  # counts only, no names or index numbers
    assert evaluation.save_report(text).is_file()


def test_train_images_can_never_measure_the_model(data):
    with pytest.raises(ValueError):
        calibration.collect_trials(data["model"], SampleSplit.TRAIN)


# ---------- retention ----------

def test_purge_deletes_all_images_and_models_but_keeps_records(app, data):
    add_validation(data)
    folder = training.models_folder()
    assert any(folder.iterdir())
    result = training.purge_all_biometrics(actor_id=data["admin"].id)
    assert result["face_samples"] == 6 + 6 + 15 and result["model_files"] == 2  # train + validation
    assert db.session.scalar(db.select(db.func.count()).select_from(FaceSample)) == 0
    assert not any(folder.iterdir()) and training.active_model() is None
    assert db.session.scalar(db.select(db.func.count()).select_from(RecognitionModel)) == 1  # history kept
    assert db.session.scalar(db.select(AuditLog).filter_by(action="biometrics.purged")) is not None


# ---------- security: hostile input ----------

HOSTILE = ["<script>alert(1)</script>", "' OR '1'='1", "Robert'); DROP TABLE students;--", "{{ 7*7 }}"]


@pytest.mark.parametrize("text", HOSTILE)
def test_hostile_text_is_stored_safely_and_escaped(client, app, text):
    from app.models import Role, Student
    make_user("admin@ktu.edu.gh", Role.ADMIN)
    login(client, "admin@ktu.edu.gh")
    for url in ("/students/", "/sessions/", "/reports/late", "/admin/audit/", "/messages/"):
        r = client.get(url, query_string={"q": text, "status": text, "course_id": text, "date_from": text,
                                          "action": text})
        assert r.status_code in (200, 400), url
        assert b"<script>alert(1)</script>" not in r.data
    client.post("/students/new", data={"index_number": "B0123456", "full_name": text, "phone_number": "0241234567"})
    s = db.session.scalar(db.select(Student).filter_by(index_number="B0123456"))
    if s is not None:  # the name validator may refuse it; if stored, it must come back escaped
        page = client.get("/students/").data
        # base.html now carries legitimate <script> tags, so check the hostile payload is escaped
        assert b"<script>alert(1)</script>" not in page
    assert db.session.scalar(db.select(db.func.count()).select_from(Student)) in (0, 1)  # table still there


def test_security_headers_on_every_page(client, app):
    r = client.get("/login")
    assert "default-src 'self'" in r.headers["Content-Security-Policy"]
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers.get("X-Frame-Options") in ("DENY", "SAMEORIGIN") or "frame-ancestors" in \
        r.headers["Content-Security-Policy"]
