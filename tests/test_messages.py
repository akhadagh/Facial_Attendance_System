"""Stage 9: the outbox sender, providers, retries and the Messages page. No real SMS or email is sent."""

import smtplib
from datetime import datetime, timedelta

import pytest

from app.extensions import db
from app.models import (AuditLog, Channel, NotificationKind, NotificationOutbox, NotificationStatus, Role, utcnow)
from app.notify import outbox
from app.notify.senders import ArkeselSms, FileSender, SendResult, SmtpEmail, build_senders
from app.services.sessions import SMS_LIMIT, _sms_text
from tests.test_auth import login, make_user
from tests.test_reports import A, L, P, make_session
from app.services import courses as course_service
from tests.test_enrolment import student


class FakeSms:
    name = "fake"

    def __init__(self, results=None, delivery=None):
        self.sent, self.results, self.reports = [], list(results or []), delivery or {}

    def send(self, to, text):
        self.sent.append((to, text))
        return self.results.pop(0) if self.results else SendResult(ok=True, provider_id=f"id{len(self.sent)}")

    def delivery(self, provider_id):
        return self.reports.get(provider_id)


class FakeEmail:
    name = "fake"

    def __init__(self, results=None):
        self.sent, self.results = [], list(results or [])

    def send(self, to, subject, text):
        self.sent.append((to, subject, text))
        return self.results.pop(0) if self.results else SendResult(ok=True, provider_id="<m@x>", delivered=True)


@pytest.fixture
def data(app):
    admin = make_user("admin@ktu.edu.gh", Role.ADMIN, name="Ama Admin")
    kofi = make_user("kofi@ktu.edu.gh", Role.LECTURER, name="Kofi Lecturer")
    esi = make_user("esi@ktu.edu.gh", Role.LECTURER, name="Esi Lecturer")
    a, b = student(admin, 0), student(admin, 1)
    csc = course_service.save_course(actor=admin, code="CSC 401", title="AI", lecturer_id=kofi.id)
    s1 = make_session(csc, 1, [(a, P, None), (b, L, 12)])
    rows = [NotificationOutbox(session_id=s1.id, student_id=a.id, channel=Channel.SMS,
                               kind=NotificationKind.SMS_STUDENT_RESULT, recipient=a.phone_number, body="hello a"),
            NotificationOutbox(session_id=s1.id, student_id=b.id, channel=Channel.SMS,
                               kind=NotificationKind.SMS_STUDENT_RESULT, recipient=b.phone_number, body="hello b"),
            NotificationOutbox(session_id=s1.id, student_id=None, channel=Channel.EMAIL,
                               kind=NotificationKind.EMAIL_LECTURER_SUMMARY, recipient=kofi.email, body="summary")]
    db.session.add_all(rows)
    db.session.commit()
    return dict(admin=admin, kofi=kofi, esi=esi, a=a, b=b, s1=s1, rows=rows)


def statuses(rows):
    for r in rows:
        db.session.refresh(r)
    return [r.status for r in rows]


# ---------- sending ----------

def test_pass_sends_everything_once(data):
    sms, email = FakeSms(), FakeEmail()
    report = outbox.run_pass(sms, email)
    assert (report.sent, report.failed) == (3, 0)
    assert statuses(data["rows"]) == [NotificationStatus.SUBMITTED, NotificationStatus.SUBMITTED,
                                      NotificationStatus.SENT]
    assert email.sent[0][1] == "Attendance summary: CSC 401, 01 Feb 2027 08:00"
    assert data["rows"][0].provider_message_id == "id1" and data["rows"][0].sent_at is not None
    outbox.run_pass(sms, email)
    assert len(sms.sent) == 2 and len(email.sent) == 1  # never sent twice


def test_channel_switched_off_keeps_messages_waiting(data):
    report = outbox.run_pass(None, FakeEmail())
    assert report.skipped_channels == ["sms"]
    assert statuses(data["rows"])[:2] == [NotificationStatus.QUEUED, NotificationStatus.QUEUED]


def test_failures_back_off_then_stop_after_five(data):
    now = utcnow()
    fail = SendResult(ok=False, error="Could not reach Arkesel: ConnectionError")
    sms = FakeSms(results=[fail] * 20)
    row = data["rows"][0]
    expected = [1, 5, 15, 60]
    for attempt, wait in enumerate(expected, start=1):
        outbox.run_pass(sms, FakeEmail(), now=now)
        db.session.refresh(row)
        assert (row.status, row.attempts) == (NotificationStatus.FAILED, attempt)
        assert abs((row.next_attempt_at - (now + timedelta(minutes=wait))).total_seconds()) <= 1
        outbox.run_pass(sms, FakeEmail(), now=now)  # not due yet: nothing happens
        db.session.refresh(row)
        assert row.attempts == attempt
        now = row.next_attempt_at
    outbox.run_pass(sms, FakeEmail(), now=now)
    db.session.refresh(row)
    assert row.attempts == 5 and row.status == NotificationStatus.FAILED
    outbox.run_pass(sms, FakeEmail(), now=now + timedelta(days=2))
    db.session.refresh(row)
    assert row.attempts == 5  # stopped: waits for a person
    assert db.session.scalar(db.select(AuditLog).filter_by(action="notification.failed")) is not None
    assert outbox.needs_attention(data["admin"]) == 2  # both SMS failed
    assert outbox.needs_attention(data["esi"]) == 0


def test_permanent_error_stops_at_once_and_retry_resets(data):
    sms = FakeSms(results=[SendResult(ok=False, error="invalid number", permanent=True)])
    outbox.run_pass(sms, FakeEmail())
    row = data["rows"][0]
    db.session.refresh(row)
    assert row.status == NotificationStatus.FAILED and row.attempts == outbox.MAX_ATTEMPTS
    outbox.retry(row, actor=data["kofi"])
    assert (row.status, row.attempts) == (NotificationStatus.QUEUED, 0)
    outbox.run_pass(sms, FakeEmail())
    db.session.refresh(row)
    assert row.status == NotificationStatus.SUBMITTED
    with pytest.raises(ValueError):
        outbox.retry(row, actor=data["kofi"])


def test_provider_crash_is_a_failure_not_a_stop(data):
    class Broken(FakeSms):
        def send(self, to, text):
            raise RuntimeError("bug")
    report = outbox.run_pass(Broken(), FakeEmail())
    assert report.failed == 2 and report.sent == 1
    assert "RuntimeError" in data["rows"][0].last_error


def test_stuck_sending_rows_are_reclaimed(data):
    row = data["rows"][0]
    row.status = NotificationStatus.SENDING
    db.session.commit()
    db.session.execute(db.update(NotificationOutbox).where(NotificationOutbox.id == row.id)
                       .values(updated_at=utcnow() - timedelta(minutes=11)))
    db.session.commit()
    sms = FakeSms()
    report = outbox.run_pass(sms, None)
    assert report.reclaimed == 1 and len(sms.sent) == 2


def test_delivery_reports_update_sms(data):
    sms = FakeSms(delivery={"id1": "delivered", "id2": "undelivered"})
    t0 = utcnow()
    outbox.run_pass(sms, FakeEmail(), now=t0)
    outbox.run_pass(sms, FakeEmail(), now=t0 + timedelta(minutes=1))  # too early to ask
    assert statuses(data["rows"])[:2] == [NotificationStatus.SUBMITTED] * 2
    report = outbox.run_pass(sms, FakeEmail(), now=t0 + timedelta(minutes=3))
    assert (report.delivered, report.undelivered) == (1, 1)
    assert statuses(data["rows"])[:2] == [NotificationStatus.DELIVERED, NotificationStatus.UNDELIVERED]


# ---------- providers ----------

class Resp:
    def __init__(self, code, payload):
        self.status_code, self.payload = code, payload

    def json(self):
        if self.payload is None:
            raise ValueError
        return self.payload


class Http:
    def __init__(self, resp):
        self.resp, self.calls = resp, []

    def post(self, url, **kw):
        self.calls.append((url, kw))
        if isinstance(self.resp, Exception):
            raise self.resp
        return self.resp

    def get(self, url, **kw):
        self.calls.append((url, kw))
        return self.resp


def test_arkesel_success_and_request_shape():
    http = Http(Resp(200, {"status": "success", "data": [{"recipient": "233241000000", "id": "abc-1"}]}))
    r = ArkeselSms("KEY123", "KTU-ATTEND", http=http).send("+233241000000", "hi")
    assert r.ok and r.provider_id == "abc-1"
    url, kw = http.calls[0]
    assert url.endswith("/api/v2/sms/send") and kw["headers"]["api-key"] == "KEY123"
    assert kw["json"] == {"sender": "KTU-ATTEND", "message": "hi", "recipients": ["233241000000"]}


def test_arkesel_errors_never_leak_the_key():
    import requests
    r = ArkeselSms("KEY123", "S", http=Http(Resp(401, {"message": "Invalid API key KEY123"}))).send("+233241000000", "x")
    assert not r.ok and not r.permanent and "KEY123" not in r.error
    r = ArkeselSms("K", "S", http=Http(Resp(422, {"message": "invalid recipients"}))).send("+233241000000", "x")
    assert r.permanent
    r = ArkeselSms("K", "S", http=Http(requests.ConnectionError("down"))).send("+233241000000", "x")
    assert not r.ok and "ConnectionError" in r.error
    r = ArkeselSms("K", "S", http=Http(Resp(500, None))).send("+233241000000", "x")
    assert not r.ok and "HTTP 500" in r.error


def test_arkesel_delivery_report_parsing():
    assert ArkeselSms("K", "S", http=Http(Resp(200, {"data": {"status": "DELIVERED"}}))).delivery("x") == "delivered"
    assert ArkeselSms("K", "S", http=Http(Resp(200, {"data": {"status": "Failed"}}))).delivery("x") == "undelivered"
    assert ArkeselSms("K", "S", http=Http(Resp(200, {"data": {"status": "pending"}}))).delivery("x") is None
    assert ArkeselSms("K", "S", http=Http(Resp(500, None))).delivery("x") is None


class FakeSmtp:
    def __init__(self, fail=None):
        self.fail, self.logged_in, self.messages = fail, None, []

    def __call__(self, sender):
        return self

    def login(self, u, p):
        if self.fail == "auth":
            raise smtplib.SMTPAuthenticationError(535, b"bad")
        self.logged_in = u

    def send_message(self, msg):
        if self.fail == "rcpt":
            raise smtplib.SMTPRecipientsRefused({msg["To"]: (550, b"no such user")})
        if self.fail == "net":
            raise OSError("network is unreachable secretpw")
        self.messages.append(msg)
        return {}

    def quit(self):
        pass


def test_smtp_sends_and_classifies_errors():
    ok = FakeSmtp()
    r = SmtpEmail("h", 587, "starttls", "me@x.com", "secretpw", "me@x.com", smtp_factory=ok).send("l@x.com", "S", "B")
    assert r.ok and ok.logged_in == "me@x.com" and ok.messages[0]["Subject"] == "S"
    r = SmtpEmail("h", 587, "starttls", "u", "p", "f", smtp_factory=FakeSmtp("auth")).send("l@x.com", "S", "B")
    assert not r.ok and not r.permanent and "App Password" in r.error
    r = SmtpEmail("h", 587, "starttls", "u", "p", "f", smtp_factory=FakeSmtp("rcpt")).send("l@x.com", "S", "B")
    assert r.permanent
    r = SmtpEmail("h", 587, "starttls", "u", "secretpw", "f", smtp_factory=FakeSmtp("net")).send("l@x.com", "S", "B")
    assert not r.ok and "secretpw" not in r.error


def test_file_mode_writes_instead_of_sending(app, data, tmp_path):
    f = FileSender(tmp_path / "outbox.log", "file")
    outbox.run_pass(f, f)
    text = (tmp_path / "outbox.log").read_text()
    assert "SMS to +233" in text and "EMAIL to kofi@ktu.edu.gh" in text
    assert statuses(data["rows"]) == [NotificationStatus.DELIVERED, NotificationStatus.DELIVERED,
                                      NotificationStatus.SENT]


def test_build_senders_follows_settings(app):
    app.config.update(SMS_PROVIDER="", EMAIL_PROVIDER="file")
    sms, email = build_senders(app.config, app.instance_path)
    assert sms is None and email.name == "file"
    app.config.update(SMS_PROVIDER="arkesel", SMS_API_KEY="k", EMAIL_PROVIDER="smtp", SMTP_HOST="h", MAIL_FROM="f@x")
    sms, email = build_senders(app.config, app.instance_path)
    assert sms.name == "arkesel" and email.name == "smtp"


def test_config_refuses_bad_message_settings(monkeypatch):
    from app.config import BaseConfig
    monkeypatch.setenv("SMS_PROVIDER", "twilio")
    with pytest.raises(ValueError, match="SMS_PROVIDER"):
        BaseConfig().validate()
    monkeypatch.setenv("SMS_PROVIDER", "arkesel")
    monkeypatch.setenv("SMS_API_KEY", "")
    with pytest.raises(ValueError, match="SMS_API_KEY"):
        BaseConfig().validate()


def test_sms_text_fits_one_message(data):
    from app.models import AttendanceRecord, AttendanceStatus, Course, Student
    s = data["s1"]
    course = db.session.get(Course, s.course_id)
    rec = AttendanceRecord(final_status=AttendanceStatus.LATE, minutes_late=12)
    long = Student(index_number="B202312345", full_name="Akosua " * 30)
    text = _sms_text(course, s, rec, long)
    assert len(text) <= SMS_LIMIT and "(B202312345), CSC 401, 01 Feb 2027 08:00: LATE (12 min)" in text
    short = Student(index_number="B202312345", full_name="Ama Owusu")
    assert _sms_text(course, s, rec, short) == ("KTU Attendance: Ama Owusu (B202312345), CSC 401, 01 Feb 2027 08:00: "
                                                "LATE (12 min). Queries: your lecturer.")


# ---------- pages ----------

def test_messages_page_scope_retry_and_dashboard(client, data):
    outbox.run_pass(FakeSms(results=[SendResult(ok=False, error="boom", permanent=True)]), FakeEmail())
    login(client, "kofi@ktu.edu.gh")
    page = client.get("/messages/").data
    assert b"FAILED, STOPPED" in page and b"boom" in page and b"SMS sending is <strong>off</strong>" in page
    assert b"Send a test" not in page  # admins only
    assert b"could not be delivered and stopped trying" in client.get("/dashboard").data
    assert b"with a problem" in client.get(f"/sessions/{data['s1'].id}").data
    row = data["rows"][0]
    r = client.post(f"/messages/{row.id}/retry", data={"back": "//evil.example"})
    assert r.status_code == 302 and r.headers["Location"].endswith("/messages/")
    db.session.refresh(row)
    assert row.status == NotificationStatus.QUEUED
    client.post("/logout")
    login(client, "esi@ktu.edu.gh")
    assert b"hello a" not in client.get("/messages/").data and b"No messages" in client.get("/messages/").data
    assert client.post(f"/messages/{row.id}/retry").status_code == 403


def test_send_test_in_file_mode(app, client, data):
    app.config.update(SMS_PROVIDER="file", EMAIL_PROVIDER="")
    login(client, "admin@ktu.edu.gh")
    r = client.post("/messages/test", data={"channel": "sms", "to": "024 100 0009"}, follow_redirects=True)
    assert b"Test sms accepted" in r.data and b"Practice mode" in r.data
    r = client.post("/messages/test", data={"channel": "email", "to": "x@y.com"}, follow_redirects=True)
    assert b"Email sending is off" in r.data
    r = client.post("/messages/test", data={"channel": "sms", "to": "123"}, follow_redirects=True)
    assert b"Ghana mobile number" in r.data
    client.post("/logout")
    login(client, "kofi@ktu.edu.gh")
    assert client.post("/messages/test", data={"channel": "sms", "to": "0241000009"}).status_code == 403


def test_background_worker_runs_passes_and_stops(app, data):
    import time
    from app.workers.notify_worker import NotifyWorker
    app.config.update(SMS_PROVIDER="file", EMAIL_PROVIDER="file", NOTIFY_INTERVAL_SECONDS=60)
    worker = NotifyWorker(app)
    worker.start()
    try:
        deadline = time.time() + 10
        while time.time() < deadline and (worker.last_report is None or worker.last_report.sent < 3):
            time.sleep(0.1)
    finally:
        worker.stop()
    assert worker.last_report.sent == 3
    db.session.expire_all()
    assert {r.status for r in db.session.scalars(db.select(NotificationOutbox))} == {
        NotificationStatus.DELIVERED, NotificationStatus.SENT}
