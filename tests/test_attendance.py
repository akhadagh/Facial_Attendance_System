"""Stage 7: scoring rules, the session engine, and the session lifecycle (FR8 to FR11, plan section 5)."""

from datetime import datetime, timedelta

import numpy as np
import pytest

from app.attendance.engine import SessionEngine
from app.attendance.rules import RoundInfo, Rules, minutes_late, score
from app.extensions import db
from app.models import (AttendanceRecord, AttendanceStatus, AuditLog, ClassSession, NotificationOutbox, Role,
                        RoundSighting, RoundState, SessionStatus, VerificationRound, utcnow)
from app.services import ServiceError, courses as course_service, sessions as service
from app.services import students as student_service
from app.vision.detector import Box
from app.workers.camera_worker import CameraWorker
from tests.test_auth import login, make_user
from tests.test_enrolment import FakeCamera, add_images, student, wait_until_idle

T0 = datetime(2027, 2, 1, 8, 0)   # scheduled start
P = AttendanceStatus


def rounds(n, every=5, start=T0):
    """n valid rounds of 1 minute, every `every` minutes from the start."""
    return [RoundInfo(i + 1, start + timedelta(minutes=every * i + 1)) for i in range(n)]


R = Rules(threshold=70.0)


# ---------- Scoring rules: every row of plan section 5.3 ----------

@pytest.mark.parametrize("arrive_min, seen, expected, reason", [
    (0, set(range(1, 13)), P.PRESENT, None),                     # on time, seen every round
    (10, set(range(3, 13)), P.PRESENT, None),                    # exactly at the end of the grace period
    (15, set(range(4, 13)), P.LATE, None),                       # 15 min late, full coverage after arrival
    (30, set(range(7, 13)), P.LATE, None),                       # at the late limit
    (31, set(range(8, 13)), P.REVIEW, "more than 30"),           # beyond the late limit
    (0, set(range(1, 7)) | {12}, P.REVIEW, "below 60%"),         # 7 of 12 = 58%
    (0, {12}, P.REVIEW, "only 1 of 12"),                         # 8%: below 20%
    (0, set(range(1, 11)), P.REVIEW, "left early"),              # not seen in the last 2 rounds
])
def test_scoring_table(arrive_min, seen, expected, reason):
    out = score(T0 + timedelta(minutes=arrive_min), seen, rounds(12), T0, R)
    assert out.status == expected
    if reason:
        assert reason in out.reason
    if expected == P.LATE:
        assert out.minutes_late == arrive_min


def test_three_of_twelve_is_review_between_20_and_60_percent():
    out = score(T0, {1, 2, 12}, rounds(12), T0, R)
    assert out.status == P.REVIEW and "Seen in 3 of 12" in out.reason


def test_never_seen_is_absent():
    out = score(None, set(), rounds(12), T0, R)
    assert out.status == P.ABSENT and out.rounds_seen == 0


def test_coverage_counts_only_rounds_after_arrival():
    # Arrives at 8:12 (late), seen in every round after that: 100% coverage, not penalised for earlier rounds.
    out = score(T0 + timedelta(minutes=12), set(range(4, 13)), rounds(12), T0, R)
    assert out.status == P.LATE and out.rounds_eligible == 9 and out.rounds_seen == 9


def test_no_valid_rounds_goes_to_review():
    assert score(T0, set(), [], T0, R).status == P.REVIEW


def test_minutes_late_rounds_down_and_never_negative():
    assert minutes_late(T0 + timedelta(minutes=12, seconds=59), T0) == 12
    assert minutes_late(T0 - timedelta(minutes=5), T0) == 0


# ---------- Session engine ----------

class Clock:
    def __init__(self, start):
        self.t = start

    def __call__(self):
        return self.t

    def advance(self, seconds):
        self.t += timedelta(seconds=seconds)


class Recorder:
    def __init__(self):
        self.opened, self.closed, self.arrivals = [], [], []

    def round_opened(self, n, at):
        self.opened.append(n)

    def round_closed(self, n, at, state, faces, sightings):
        self.closed.append((n, state, set(sightings), sightings))

    def arrived(self, sid, at):
        self.arrivals.append((sid, at))


FRAME = np.zeros((480, 640, 3), np.uint8)
BOX_A, BOX_B = Box(50, 50, 120, 120), Box(400, 50, 120, 120)


def make_engine(faces, clock, minutes=20, roster=("1", "2", "3", "4"), **kw):
    """faces: function(now) -> list of (box, label, distance) the 'camera' sees."""
    current = {}

    def detect(gray):
        current["obs"] = faces(clock())
        return [b for b, _, _ in current["obs"]]

    def predict(face):
        _, label, dist = current["obs"][predict.i % len(current["obs"])]
        predict.i += 1
        return label, dist
    predict.i = 0

    sink = Recorder()
    rules = Rules(threshold=70.0, round_interval_minutes=5, round_duration_seconds=60, **kw)
    engine = SessionEngine(started_at=clock(), ends_at=clock() + timedelta(minutes=minutes), rules=rules,
                           sink=sink, detect=detect, predict=predict, now=clock, roster=set(roster),
                           process_every=0)
    return engine, sink


def run(engine, clock, seconds, step=0.5):
    for _ in range(int(seconds / step)):
        engine.process(FRAME)
        clock.advance(step)


def test_engine_rounds_arrival_and_one_sighting_per_round():
    clock = Clock(T0)
    engine, sink = make_engine(lambda now: [(BOX_A, "1", 40.0)], clock)
    run(engine, clock, 11 * 60)
    assert sink.opened == [1, 2, 3]
    assert [c[:3] for c in sink.closed[:2]] == [(1, RoundState.VALID, {1}), (2, RoundState.VALID, {1})]
    assert len(sink.arrivals) == 1 and sink.arrivals[0][0] == 1
    s = sink.closed[0][3][1]
    assert s.confirmations > 1 and s.best_distance == 40.0  # many looks, still one record


def test_engine_needs_three_of_five_frames_and_ignores_unknown_and_far():
    clock = Clock(T0)
    seq = iter(["1", None, None, "1", None, None, "1", None, None] * 10)
    engine, sink = make_engine(lambda now: [(BOX_A, next(seq), 40.0)], clock)
    run(engine, clock, 30)
    assert sink.arrivals == []  # never 3 of the last 5 frames
    clock2 = Clock(T0)
    engine2, sink2 = make_engine(lambda now: [(BOX_A, "1", 95.0)], clock2)  # above the threshold
    run(engine2, clock2, 30)
    assert sink2.arrivals == []


def test_engine_ignores_students_not_in_this_class():
    clock = Clock(T0)
    engine, sink = make_engine(lambda now: [(BOX_A, "9", 30.0)], clock)
    run(engine, clock, 70)
    assert sink.arrivals == [] and sink.closed[0][2] == set()
    assert engine.status.boxes[0][1] is None  # drawn as unknown


def test_camera_failure_during_round_makes_it_invalid():
    clock = Clock(T0)
    engine, sink = make_engine(lambda now: [(BOX_A, "1", 40.0)], clock)
    run(engine, clock, 20)
    engine.camera_lost("Camera unplugged")
    clock.advance(60)
    engine.tick(clock())
    assert sink.closed[0][:2] == (1, RoundState.INVALID)
    assert engine.status.camera_ok is False and "unplugged" in engine.status.camera_message
    run(engine, clock, 5 * 60)  # camera back
    assert engine.status.camera_ok and sink.closed[1][:2] == (2, RoundState.VALID)


def test_rounds_missed_while_camera_was_down_are_invalid():
    clock = Clock(T0)
    engine, sink = make_engine(lambda now: [], clock)
    run(engine, clock, 2)
    engine.camera_lost("down")
    clock.advance(12 * 60)
    engine.tick(clock())
    states = {n: st for n, st, _, _ in sink.closed}
    assert states[1] == RoundState.INVALID and states[2] == RoundState.INVALID


def test_round_seeing_few_checked_in_students_is_degraded():
    clock = Clock(T0)
    people = [(BOX_A, "1", 40.0), (BOX_B, "2", 40.0), (Box(50, 300, 120, 120), "3", 40.0),
              (Box(400, 300, 120, 120), "4", 40.0)]

    def faces(now):
        return people if now < T0 + timedelta(minutes=5) else []  # everyone hidden after round 1
    engine, sink = make_engine(faces, clock)
    run(engine, clock, 6 * 60 + 10)
    assert sink.closed[0][1] == RoundState.VALID and sink.closed[1][1] == RoundState.DEGRADED
    assert any("not counted" in n for n in engine.status.notes)


def test_engine_stops_at_scheduled_end_and_needs_a_threshold():
    clock = Clock(T0)
    engine, _ = make_engine(lambda now: [], clock, minutes=7)
    run(engine, clock, 8 * 60, step=5)
    assert engine.status.state == "done"
    with pytest.raises(ValueError):
        SessionEngine(started_at=T0, ends_at=T0, rules=Rules(), sink=Recorder(), detect=None, predict=None,
                      now=clock, roster=set())


# ---------- Session lifecycle (database) ----------

@pytest.fixture
def setup(app, monkeypatch):
    app.config["MIN_TRAINING_IMAGES"] = 3
    app.config["RECOGNITION_THRESHOLD"] = 70.0
    admin = make_user("admin@ktu.edu.gh", Role.ADMIN, name="Ama Admin")
    lecturer = make_user("lecturer@ktu.edu.gh", Role.LECTURER, name="Kofi Lecturer")
    a, b, c = student(admin, 0), student(admin, 1), student(admin, 2, consent=False)
    add_images(a, admin, 3, seed=10)
    add_images(b, admin, 3, seed=20)
    from app.services import training
    training.train_and_activate(actor=admin)
    course = course_service.save_course(actor=admin, code="CSC 401", title="AI", lecturer_id=lecturer.id)
    course_service.enrol(course, [a.index_number, b.index_number, c.index_number], actor=admin)
    launched = []
    monkeypatch.setattr(service, "launch_engine", lambda s, actor: launched.append(s.id))
    now = utcnow()
    session = service.create_session(course, scheduled_start=now - timedelta(minutes=1),
                                     scheduled_end=now + timedelta(hours=1), title="Week 1", actor=lecturer)
    return dict(admin=admin, lecturer=lecturer, a=a, b=b, c=c, course=course, session=session, launched=launched)


def test_create_session_checks(setup):
    course, lecturer, admin = setup["course"], setup["lecturer"], setup["admin"]
    now = utcnow()
    with pytest.raises(ServiceError, match="after the start"):
        service.create_session(course, scheduled_start=now + timedelta(hours=2), scheduled_end=now + timedelta(hours=1),
                               title=None, actor=lecturer)
    with pytest.raises(ServiceError, match="longer than"):
        service.create_session(course, scheduled_start=now, scheduled_end=now + timedelta(hours=7), title=None,
                               actor=lecturer)
    other = make_user("other@ktu.edu.gh", Role.LECTURER)
    with pytest.raises(ServiceError, match="your own courses"):
        service.create_session(course, scheduled_start=now, scheduled_end=now + timedelta(hours=1), title=None,
                               actor=other)


def test_create_session_refuses_an_overlapping_course_session(setup):
    now = utcnow()
    with pytest.raises(ServiceError, match="already overlaps"):
        service.create_session(setup["course"], scheduled_start=now, scheduled_end=now + timedelta(minutes=30),
                               title="Clash", actor=setup["lecturer"])


def test_start_creates_one_pending_row_per_student_and_snapshots_rules(setup):
    s = setup["session"]
    service.start_session(s, actor=setup["lecturer"])
    assert s.status == SessionStatus.RUNNING and s.model_id and s.rules["threshold"] == 70.0
    records = db.session.scalars(db.select(AttendanceRecord).filter_by(session_id=s.id)).all()
    assert len(records) == 3 and {r.final_status for r in records} == {AttendanceStatus.PENDING}
    assert setup["launched"] == [s.id]
    with pytest.raises(ServiceError, match="already been started"):
        service.start_session(s, actor=setup["lecturer"])


def test_start_refuses_when_the_active_model_contains_a_withdrawn_student(setup):
    s = setup["session"]
    student_service.withdraw_consent(setup["a"], actor=setup["admin"])
    with pytest.raises(ServiceError, match="withdrawn consent or been deactivated"):
        service.start_session(s, actor=setup["lecturer"])
    assert s.status == SessionStatus.SCHEDULED


def test_withdrawn_student_is_reviewed_after_retraining(setup, app):
    s, a, admin, lecturer = setup["session"], setup["a"], setup["admin"], setup["lecturer"]
    student_service.withdraw_consent(a, actor=admin)
    d = student(admin, 3)
    add_images(d, admin, 3, seed=30)
    from app.services import training
    training.train_and_activate(actor=admin)
    service.start_session(s, actor=lecturer)
    service.end_session(s, actor=lecturer)
    record = next(r for r in s.records if r.student_id == a.id)
    assert record.final_status == AttendanceStatus.REVIEW
    assert "Consent withdrawn" in record.review_reason


def test_engine_roster_excludes_a_student_without_consent(setup, monkeypatch):
    from app.services import training
    monkeypatch.undo()  # setup replaced launch_engine with a recording stub
    s = setup["session"]
    s.status, s.model_id, s.rules = SessionStatus.RUNNING, training.active_model().id, Rules(threshold=70.0).as_dict()
    db.session.commit()
    captured = {}

    class CaptureEngine:
        def __init__(self, **kwargs):
            captured.update(kwargs)

    class FakeWorker:
        def start(self, engine, info, wrap=None):
            captured["started"] = True

    monkeypatch.setattr(service, "SessionEngine", CaptureEngine)
    monkeypatch.setattr(service.LBPHRecogniser, "load", staticmethod(lambda path: object()))
    monkeypatch.setattr(service, "get_worker", lambda app: FakeWorker())
    service.launch_engine(s, actor=setup["lecturer"])
    assert captured["started"] is True
    assert captured["roster"] == {str(setup["a"].id), str(setup["b"].id)}


def test_start_is_refused_without_threshold_or_too_early(app, setup):
    s = setup["session"]
    app.config["RECOGNITION_THRESHOLD"] = None
    with pytest.raises(ServiceError, match="No recognition threshold"):
        service.start_session(s, actor=setup["lecturer"])
    app.config["RECOGNITION_THRESHOLD"] = 70.0
    s.scheduled_start = utcnow() + timedelta(minutes=30)
    db.session.commit()
    with pytest.raises(ServiceError, match="Check-in opens"):
        service.start_session(s, actor=setup["lecturer"])


def _simulate(session, a, b):
    """Write evidence as the engine would: 4 valid rounds, A seen in all, B arrives 15 min late."""
    sink = service.DbSink(session.id)
    start = session.started_at
    from app.attendance.engine import Sighting
    sink.arrived(a.id, start + timedelta(seconds=10))
    for n in range(1, 5):
        at = start + timedelta(minutes=5 * (n - 1))
        sink.round_opened(n, at)
        seen = {a.id: Sighting(at + timedelta(seconds=5), 40.0, 3)}
        if n >= 4:
            seen[b.id] = Sighting(at + timedelta(seconds=5), 50.0, 2)
        sink.round_closed(n, at + timedelta(minutes=1), RoundState.VALID, len(seen), seen)
    sink.arrived(b.id, session.scheduled_start + timedelta(minutes=15))
    sink.round_opened(4, start)  # opening the same round twice must not duplicate it


def test_end_scores_everyone_and_finalise_queues_messages_once(setup):
    s, a, b, c, lecturer = setup["session"], setup["a"], setup["b"], setup["c"], setup["lecturer"]
    service.start_session(s, actor=lecturer)
    _simulate(s, a, b)
    assert db.session.scalar(db.select(db.func.count()).select_from(VerificationRound).filter_by(session_id=s.id)) == 4
    counts = service.end_session(s, actor=lecturer)
    result = {r.student_id: r for r in s.records}
    assert result[a.id].final_status == P.PRESENT and result[a.id].rounds_seen == 4
    assert result[b.id].final_status == P.LATE and result[b.id].minutes_late == 15
    assert result[c.id].final_status == P.REVIEW and "mark manually" in result[c.id].review_reason
    assert counts == {"present": 1, "late": 1, "review": 1}

    with pytest.raises(ServiceError, match="still needs"):
        service.finalise(s, actor=lecturer)
    with pytest.raises(ServiceError, match="reason"):
        service.decide(result[a.id], P.ABSENT, reason="", actor=lecturer)  # overriding needs a reason
    service.decide(result[c.id], P.ABSENT, reason=None, actor=lecturer)  # resolving a review does not
    assert result[c.id].status_source.value == "lecturer"

    assert service.finalise(s, actor=lecturer) == 4
    msgs = db.session.scalars(db.select(NotificationOutbox).filter_by(session_id=s.id)).all()
    assert len(msgs) == 4 and {m.channel.value for m in msgs} == {"sms", "email"}
    sms_b = next(m for m in msgs if m.student_id == b.id)
    assert sms_b.recipient == b.phone_number and "(B0100001), CSC 401" in sms_b.body and "LATE (15 min)" in sms_b.body and len(sms_b.body) <= 160
    email = next(m for m in msgs if m.student_id is None)
    assert email.recipient == lecturer.email and "Late:" in email.body and "Absent:" in email.body
    with pytest.raises(ServiceError):
        service.finalise(s, actor=lecturer)  # a second click changes nothing
    with pytest.raises(ServiceError, match="after the session ends"):
        service.decide(result[a.id], P.ABSENT, reason="late change", actor=lecturer)
    assert db.session.scalar(db.select(db.func.count()).select_from(NotificationOutbox)) == 4
    actions = [r.action for r in db.session.scalars(db.select(AuditLog))]
    assert {"session.started", "session.ended", "attendance.decided", "session.finalised"} <= set(actions)


def test_sightings_are_unique_per_round_in_the_database(setup):
    s = setup["session"]
    service.start_session(s, actor=setup["lecturer"])
    _simulate(s, setup["a"], setup["b"])
    pairs = db.session.execute(db.select(RoundSighting.round_id, RoundSighting.student_id)).all()
    assert len(pairs) == len(set(pairs)) == 5


def test_real_engine_runs_with_a_fake_camera_and_end_stops_it(app, setup, monkeypatch):
    monkeypatch.undo()  # use the real launch_engine
    app.config["MIN_TRAINING_IMAGES"] = 3
    app.config["RECOGNITION_THRESHOLD"] = 70.0
    worker = CameraWorker("0", open_fn=lambda src: FakeCamera())
    app.extensions["camera_worker"] = worker
    s = setup["session"]
    service.start_session(s, actor=setup["lecturer"])
    import time
    for _ in range(100):
        if service.live_status(s).get("round_no") == 1:
            break
        time.sleep(0.05)
    live = service.live_status(s)
    assert live["engine"] == "running" and live["round_no"] == 1 and live["total"] == 3
    service.end_session(s, actor=setup["lecturer"])
    wait_until_idle(worker)
    db.session.expire_all()
    rounds_ = db.session.scalars(db.select(VerificationRound).filter_by(session_id=s.id)).all()
    assert len(rounds_) == 1 and rounds_[0].state != RoundState.OPEN
    assert {r.final_status for r in s.records} <= {P.ABSENT, P.REVIEW}  # synthetic frames have no faces


# ---------- Pages and access ----------

def test_lecturer_pages_and_access(client, setup):
    s = setup["session"]
    login(client, "lecturer@ktu.edu.gh")
    assert client.get("/sessions/").status_code == 200
    assert client.get("/sessions/new").status_code == 200
    page = client.get(f"/sessions/{s.id}").data
    assert b"Start session" in page
    r = client.post(f"/sessions/{s.id}/start", follow_redirects=True)
    assert b"Session started" in r.data
    live = client.get(f"/sessions/{s.id}/live")
    assert live.status_code == 200 and live.get_json()["total"] == 3
    other = make_user("other@ktu.edu.gh", Role.LECTURER)
    client.post("/logout")
    login(client, "other@ktu.edu.gh")
    assert client.get(f"/sessions/{s.id}").status_code == 403
    assert client.post(f"/sessions/{s.id}/end").status_code == 403
    assert b"Week 1" not in client.get("/sessions/").data


def test_create_session_through_the_form(client, setup):
    login(client, "lecturer@ktu.edu.gh")
    day = (utcnow() + timedelta(days=1)).strftime("%Y-%m-%d")
    r = client.post("/sessions/new", data={"course_id": setup["course"].id, "date": day, "start": "08:00",
                                           "end": "10:00", "title": "Week 2"}, follow_redirects=True)
    assert b"Session for CSC 401 created" in r.data
    bad = client.post("/sessions/new", data={"course_id": setup["course"].id, "date": day, "start": "10:00",
                                             "end": "08:00"})
    assert b"after the start" in bad.data


def test_review_and_finalise_through_the_pages(client, setup):
    s, lecturer = setup["session"], setup["lecturer"]
    service.start_session(s, actor=lecturer)
    _simulate(s, setup["a"], setup["b"])
    login(client, "lecturer@ktu.edu.gh")
    r = client.post(f"/sessions/{s.id}/end", follow_redirects=True)
    assert b"1 student(s) need your review" in r.data and b"NEEDS REVIEW" in r.data
    rec = next(x for x in s.records if x.student_id == setup["c"].id)
    client.post(f"/sessions/{s.id}/records/{rec.id}", data={"status": "absent"})
    r = client.post(f"/sessions/{s.id}/finalise", follow_redirects=True)
    assert b"Attendance finalised. 4 messages queued." in r.data
    assert client.post(f"/sessions/{s.id}/records/{rec.id}", data={"status": "bogus"}).status_code == 302


def test_sms_text_is_ascii_and_fits_one_message_for_ghanaian_names():
    from types import SimpleNamespace
    course = SimpleNamespace(code="CSC 401")
    session = SimpleNamespace(scheduled_start=T0)
    record = SimpleNamespace(final_status=P.LATE, minutes_late=7)
    student = SimpleNamespace(full_name="Kofi Ɛmmanuel Ɔwusu", index_number="B0100001")
    text = service._sms_text(course, session, record, student)
    assert text.isascii()
    assert len(text) <= 160
    assert "Emmanuel Owusu" in text
