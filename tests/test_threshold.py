"""Choosing the recognition threshold from Validation images.

Synthetic textures stand in for faces: each student has their own pattern, and validation images are
noisy copies of it. Real numbers come only from real Validation captures on the laptop.
"""

from datetime import timedelta

import pytest

from app.extensions import db
from app.models import AuditLog, Role, SampleSplit, SessionStatus
from app.models.base import utcnow
from app.services import ServiceError, calibration, training
from app.services import courses as course_service
from app.services import sessions as session_service
from app.vision.metrics import Trial
from tests.test_auth import login, make_user
from tests.test_enrolment import add_images, student


@pytest.fixture
def data(app):
    app.config["MIN_TRAINING_IMAGES"] = 3
    app.config["RECOGNITION_THRESHOLD"] = None
    admin = make_user("admin@ktu.edu.gh", Role.ADMIN, name="Ama Admin")
    a, b = student(admin, 0), student(admin, 1)
    add_images(a, admin, 3, seed=10)
    add_images(b, admin, 3, seed=20)
    model = training.train_and_activate(actor=admin)
    return dict(admin=admin, a=a, b=b, model=model)


def add_validation(data, impostors=5):
    admin = data["admin"]
    add_images(data["a"], admin, 3, seed=10, split=SampleSplit.VALIDATION, batch="20261203-1")
    add_images(data["b"], admin, 3, seed=20, split=SampleSplit.VALIDATION, batch="20261203-1")
    strangers = []
    for i in range(impostors):
        s = student(admin, 10 + i)
        add_images(s, admin, 3, seed=90 + i, split=SampleSplit.VALIDATION, batch="20261203-1")
        strangers.append(s)
    return strangers


def test_new_model_has_no_threshold_until_one_is_chosen(data):
    assert data["model"].threshold is None
    assert calibration.effective_threshold(data["model"]) == (None, "not set")


def test_no_validation_data_gives_clear_problems_and_no_suggestion(data):
    result = calibration.calibrate()
    assert result.trials == [] and result.suggestion is None
    assert any("no Validation images" in p for p in result.problems)
    assert any("at least 5 people" in p and "10 or more is better" in p for p in result.problems)


def test_one_stranger_is_not_enough_to_suggest(data):
    add_validation(data, impostors=1)
    result = calibration.calibrate()
    assert result.genuine == 6 and result.impostor == 3 and result.impostor_people == 1
    assert result.suggestion is None and result.table


def test_suggestion_accepts_enrolled_and_rejects_strangers(data):
    add_validation(data)
    result = calibration.calibrate()
    assert (result.genuine, result.genuine_people, result.impostor, result.impostor_people) == (6, 2, 15, 5)
    s = result.suggestion
    assert s is not None and s.recall == 1.0 and s.far == 0.0 and s.misid_rate == 0.0
    genuine = max(t.distance for t in result.trials if t.true_person)
    stranger = min(t.distance for t in result.trials if t.true_person is None)
    assert genuine <= s.threshold < stranger  # inside the safe gap, with a margin


def test_training_images_and_withdrawn_students_are_not_used(data):
    strangers = add_validation(data)
    from app.services import students as student_service
    student_service.withdraw_consent(strangers[0], actor=data["admin"])
    result = calibration.calibrate()
    assert result.impostor_people == 4 and result.genuine == 6  # train images never counted


def test_suggestion_keeps_a_margin_between_safe_and_unsafe():
    trials = [Trial("1", "1", 40.0), Trial("2", "2", 50.0), Trial(None, "1", 80.0)]
    best = calibration._suggest(trials, [40.0, 50.0, 80.0])
    assert best.threshold == 65.0 and best.recall == 1.0 and best.far == 0.0


def test_saving_threshold_is_audited_and_used_by_sessions(app, data, monkeypatch):
    add_validation(data)
    model, admin = data["model"], data["admin"]
    with pytest.raises(ServiceError, match="above 0"):
        calibration.save_threshold(model, 0, actor=admin)
    calibration.save_threshold(model, 72.34, actor=admin, calibration=calibration.calibrate())
    assert model.threshold == 72.34
    log = db.session.scalar(db.select(AuditLog).filter_by(action="model.threshold_set"))
    assert log.details["new"] == 72.34 and log.details["impostor_people"] == 5
    assert calibration.effective_threshold(model) == (72.34, "model version 1")

    lecturer = make_user("lecturer@ktu.edu.gh", Role.LECTURER)
    course = course_service.save_course(actor=admin, code="CSC 401", title="AI", lecturer_id=lecturer.id)
    course_service.enrol(course, [data["a"].index_number], actor=admin)
    session = session_service.create_session(course, scheduled_start=utcnow() - timedelta(minutes=1),
                                             scheduled_end=utcnow() + timedelta(hours=1), title=None, actor=lecturer)
    monkeypatch.setattr(session_service, "launch_engine", lambda s, actor: None)
    session_service.start_session(session, actor=lecturer)
    assert session.status == SessionStatus.RUNNING and session.rules["threshold"] == 72.34


def test_env_value_overrides_the_saved_one(app, data):
    data["model"].threshold = 60.0
    app.config["RECOGNITION_THRESHOLD"] = 80.0
    assert calibration.effective_threshold(data["model"]) == (80.0, ".env (RECOGNITION_THRESHOLD)")


def test_retraining_needs_a_new_threshold(data):
    calibration.save_threshold(data["model"], 70.0, actor=data["admin"])
    new = training.train_and_activate(actor=data["admin"])
    assert new.threshold is None and calibration.effective_threshold(new)[0] is None
    with pytest.raises(ServiceError, match="active"):
        calibration.save_threshold(data["model"], 70.0, actor=data["admin"])


def test_threshold_page_suggests_and_saves(client, data):
    add_validation(data)
    login(client, "admin@ktu.edu.gh")
    assert b"Choose threshold" in client.get("/admin/model").data
    page = client.get("/admin/model/threshold").data
    assert b"Suggested threshold" in page and b"Strangers accepted (FAR)" in page
    r = client.post("/admin/model/threshold", data={"threshold": "500.5"}, follow_redirects=True)
    assert b"500" in r.data and data["model"].threshold is None  # out of range: not saved
    r = client.post("/admin/model/threshold", data={"threshold": "66.6"}, follow_redirects=True)
    assert b"Threshold 66.6 saved on model version 1" in r.data
    assert b"Sessions use threshold <strong>66.6</strong>, from model version 1" in r.data


def test_threshold_page_is_admin_only_and_needs_a_model(app, client):
    make_user("admin@ktu.edu.gh", Role.ADMIN)
    make_user("lecturer@ktu.edu.gh", Role.LECTURER)
    login(client, "lecturer@ktu.edu.gh")
    assert client.get("/admin/model/threshold").status_code == 403
    client.post("/logout")
    login(client, "admin@ktu.edu.gh")
    r = client.get("/admin/model/threshold", follow_redirects=True)
    assert b"no active model" in r.data
