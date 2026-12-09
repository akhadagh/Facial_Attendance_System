"""Stage 6: guided face capture, the camera worker, stored images and model training (FR5, FR6).

Synthetic textured images stand in for faces, and a fake camera stands in for the webcam.
Real-face behaviour is checked on the laptop (docs/enrolment-and-training.md).
"""

import json
import time

import cv2
import numpy as np
import pytest

from app.extensions import db
from app.models import AuditLog, FaceSample, RecognitionModel, Role, SampleSplit, Student
from app.services import ServiceError, enrolment, face_store, training
from app.services import students as student_service
from app.services.students import StudentData
from app.vision.detector import Box
from app.vision.enrolment import POSES, EnrolmentCapture
from app.vision.quality import QualitySettings
from app.workers import camera_worker
from app.workers.camera_worker import CameraBusy, CameraWorker, JobInfo
from tests.test_auth import login, make_user
from tests.test_vision import texture

FACE_BOX = Box(220, 140, 200, 200)


def frame(seed=1, brightness=128, colour=True):
    """A 640x480 camera frame with a textured 'face' inside FACE_BOX."""
    image = np.full((480, 640), brightness, np.uint8)
    image[140:340, 220:420] = texture(seed, 200, brightness)
    return cv2.cvtColor(image, cv2.COLOR_GRAY2BGR) if colour else image


def one_face(_gray):
    return [FACE_BOX]


# ---------- EnrolmentCapture (pure logic) ----------

def test_capture_keeps_spaced_good_frames_and_finishes():
    kept = []
    job = EnrolmentCapture(one_face, lambda face, r: kept.append(face), target=5, gap=0.5, pose_pause=0)
    t = 0.0
    while job.status.state == "running" and t < 30:
        job.process(frame(), t)
        t += 0.1
    assert job.status.state == "done" and len(kept) == 5
    assert all(face.shape == (200, 200) for face in kept)
    assert 2.0 <= t <= 3.0  # 5 images at least 0.5 s apart


def test_capture_rejects_bad_frames_with_a_reason():
    kept = []
    job = EnrolmentCapture(lambda g: [], lambda f, r: kept.append(f), target=5)
    status = job.process(frame(), 0.0)
    assert status.accepted == 0 and "No face" in status.last_reason and status.rejected == {"no_face": 1}
    job.detect = lambda g: [FACE_BOX, Box(10, 10, 150, 150)]
    assert "More than one face" in job.process(frame(), 1.0).last_reason
    job.detect = one_face
    assert "Too dark" in job.process(frame(brightness=20), 2.0).last_reason
    assert kept == []


def test_capture_moves_through_the_poses_and_pauses_between_them():
    job = EnrolmentCapture(one_face, lambda f, r: None, target=10, gap=0.5, pose_pause=1.0)
    seen, t = [job.status.instruction], 0.0
    while job.status.state == "running" and t < 60:
        job.process(frame(), t)
        if job.status.instruction != seen[-1]:
            seen.append(job.status.instruction)
        t += 0.1
    assert seen[:5] == list(POSES)


def test_capture_times_out_and_can_be_stopped():
    job = EnrolmentCapture(lambda g: [], lambda f, r: None, target=5, timeout=10)
    job.process(frame(), 0.0)
    assert job.process(frame(), 11.0).state == "timed_out"
    other = EnrolmentCapture(one_face, lambda f, r: None, target=5)
    other.stop()
    assert other.process(frame(), 0.0).state == "stopped"


def test_capture_target_is_validated():
    with pytest.raises(ValueError):
        EnrolmentCapture(one_face, lambda f, r: None, target=2)


# ---------- Camera worker ----------

class FakeCamera:
    def __init__(self, frames=None, fail=False):
        self.frames, self.fail, self.released, self.reads = frames, fail, False, 0

    def isOpened(self):  # noqa: N802
        return True

    def read(self):
        self.reads += 1
        time.sleep(0.002)
        if self.fail:
            return False, None
        return True, frame(seed=1)

    def release(self):
        self.released = True


def wait_until_idle(worker, seconds=10):
    end = time.monotonic() + seconds
    while worker.busy and time.monotonic() < end:
        time.sleep(0.02)
    assert not worker.busy


def fast_clock():
    t = [0.0]

    def clock():
        t[0] += 0.1
        return t[0]
    return clock


def test_worker_runs_a_job_then_turns_the_camera_off():
    cam = FakeCamera()
    worker = CameraWorker("0", open_fn=lambda src: cam, clock=fast_clock())
    job = EnrolmentCapture(one_face, lambda f, r: None, target=5, pose_pause=0)
    worker.start(job, JobInfo("capture", 1, 1))
    wait_until_idle(worker)
    assert job.status.state == "done" and cam.released
    seq, jpeg = worker.preview()
    assert seq > 0 and jpeg.startswith(b"\xff\xd8")  # a JPEG picture


def test_worker_refuses_a_second_job_while_busy():
    worker = CameraWorker("0", open_fn=lambda src: FakeCamera())
    job = EnrolmentCapture(lambda g: [], lambda f, r: None, target=5)
    worker.start(job, JobInfo("capture", 1, 1))
    with pytest.raises(CameraBusy):
        worker.start(EnrolmentCapture(one_face, lambda f, r: None), JobInfo("capture", 2, 1))
    worker.stop()
    wait_until_idle(worker)
    assert job.status.state == "stopped"


def test_worker_reports_camera_problems():
    def broken(src):
        raise RuntimeError("Could not open camera 0.")
    worker = CameraWorker("0", open_fn=broken)
    job = EnrolmentCapture(one_face, lambda f, r: None)
    worker.start(job, JobInfo("capture", 1, 1))
    wait_until_idle(worker)
    assert job.status.state == "error" and "Could not open camera" in worker.error

    cam = FakeCamera(fail=True)
    worker2 = CameraWorker("0", open_fn=lambda src: cam)
    job2 = EnrolmentCapture(one_face, lambda f, r: None)
    worker2.start(job2, JobInfo("capture", 1, 1))
    wait_until_idle(worker2)
    assert job2.status.state == "error" and "stopped sending pictures" in worker2.error and cam.released


# ---------- Services ----------

@pytest.fixture
def admin(app):
    return make_user("admin@ktu.edu.gh", Role.ADMIN, name="Ama Admin")


def student(admin, n=0, consent=True):
    s = student_service.save_student(StudentData(f"B0{100000 + n}", f"Student {n}", f"024{1000000 + n}"), actor=admin)
    if consent:
        student_service.record_consent(s, actor=admin, form_version="1.0")
    return s


class Result:
    sharpness, brightness = 100.0, 120.0


def add_images(s, admin, count, seed, split=SampleSplit.TRAIN, batch="20261202-1"):
    rng = np.random.default_rng(seed)
    for _ in range(count):
        face = np.clip(texture(seed, 200).astype(int) + rng.integers(-5, 5, (200, 200)), 0, 255).astype(np.uint8)
        enrolment.save_sample(s.id, batch, split, admin.id, face, Result())


def test_capture_needs_consent_and_an_active_student(admin):
    s = student(admin, consent=False)
    with pytest.raises(ServiceError, match="consent"):
        enrolment.check_can_capture(s)
    student_service.record_consent(s, actor=admin, form_version="1.0")
    enrolment.check_can_capture(s)


def test_saved_samples_use_random_names_in_a_private_folder(admin):
    s = student(admin)
    add_images(s, admin, 2, seed=5)
    samples = enrolment.samples_for(s)
    assert len(samples) == 2
    for sample in samples:
        assert sample.file_name.endswith(".png") and s.index_number not in sample.file_name
        assert len(sample.file_name) == 36
        assert enrolment.image_path(sample).parent == face_store.student_folder(s.id)


def test_saving_stops_once_consent_is_withdrawn(admin):
    s = student(admin)
    student_service.withdraw_consent(s, actor=admin)
    with pytest.raises(ServiceError, match="Consent"):
        add_images(s, admin, 1, seed=5)


def test_batch_names_count_up_per_day(admin):
    s = student(admin)
    first = enrolment.new_batch_name(s)
    add_images(s, admin, 1, seed=1, batch=first)
    second = enrolment.new_batch_name(s)
    assert first.endswith("-1") and second.endswith("-2") and first[:8] == second[:8]


def test_delete_sample_removes_file_and_row(admin):
    s = student(admin)
    add_images(s, admin, 1, seed=5)
    sample = enrolment.samples_for(s)[0]
    path = enrolment.image_path(sample)
    enrolment.delete_sample(sample, actor=admin)
    assert not path.exists() and student_service.sample_count(s) == 0


def test_full_capture_through_the_worker_saves_images(app, admin, monkeypatch):
    s = student(admin)
    monkeypatch.setattr(enrolment.FaceDetector, "detect", lambda self, gray: [FACE_BOX])
    worker = CameraWorker("0", open_fn=lambda src: FakeCamera(), clock=fast_clock())
    app.extensions["camera_worker"] = worker
    app.config["ENROLMENT_IMAGES"] = 5
    enrolment.start_capture(s, actor=admin)
    wait_until_idle(worker)
    assert enrolment.capture_status(s.id)["state"] == "done"
    db.session.expire_all()
    assert student_service.sample_count(s) == 5
    assert "capture.started" in [r.action for r in db.session.scalars(db.select(AuditLog))]


# ---------- Training ----------

def test_training_needs_two_students_with_enough_images(app, admin):
    app.config["MIN_TRAINING_IMAGES"] = 3
    a = student(admin, 0)
    add_images(a, admin, 3, seed=10)
    with pytest.raises(ServiceError, match="At least 2 students"):
        training.train_and_activate(actor=admin)
    b = student(admin, 1)
    add_images(b, admin, 2, seed=20)
    add_images(b, admin, 5, seed=20, split=SampleSplit.VALIDATION)  # validation images never count
    p = training.plan()
    assert [x.id for x, _ in p.included] == [a.id] and [x.id for x, _ in p.too_few] == [b.id]


def test_train_activate_and_switch_versions(app, admin):
    app.config["MIN_TRAINING_IMAGES"] = 3
    app.config["RECOGNITION_THRESHOLD"] = 80.0
    a, b = student(admin, 0), student(admin, 1)
    add_images(a, admin, 3, seed=10)
    add_images(b, admin, 3, seed=20)
    v1 = training.train_and_activate(actor=admin)
    assert (v1.version, v1.student_count, v1.sample_count, v1.threshold) == (1, 2, 6, None)  # chosen later from validation
    assert training.model_file_exists(v1)
    labels = json.loads((training.models_folder() / v1.file_name).with_suffix(".json").read_text())["labels"]
    assert set(labels.values()) == {str(a.id), str(b.id)}  # ids, never names
    v2 = training.train_and_activate(actor=admin)
    assert v2.version == 2 and training.active_model().id == v2.id
    training.activate(v1, actor=admin)
    assert training.active_model().id == v1.id
    assert db.session.scalar(db.select(db.func.count()).select_from(RecognitionModel).filter_by(is_active=True)) == 1


def test_trained_model_recognises_its_own_students(app, admin):
    from app.vision.preprocess import normalise
    from app.vision.recogniser import LBPHRecogniser

    app.config["MIN_TRAINING_IMAGES"] = 3
    app.config["RECOGNITION_THRESHOLD"] = 1000.0
    a, b = student(admin, 0), student(admin, 1)
    add_images(a, admin, 3, seed=10)
    add_images(b, admin, 3, seed=20)
    model = training.train_and_activate(actor=admin)
    rec = LBPHRecogniser.load(training.models_folder() / model.file_name)
    assert rec.predict(normalise(texture(10, 200))).person == str(a.id)
    assert rec.predict(normalise(texture(20, 200))).person == str(b.id)


def test_withdrawal_purges_old_model_files_on_retraining(app, admin):
    app.config["MIN_TRAINING_IMAGES"] = 3
    a, b, c = student(admin, 0), student(admin, 1), student(admin, 2)
    for s, seed in ((a, 10), (b, 20), (c, 30)):
        add_images(s, admin, 3, seed=seed)
    v1 = training.train_and_activate(actor=admin)
    student_service.withdraw_consent(c, actor=admin)
    assert student_service.model_needs_retraining()
    v2 = training.train_and_activate(actor=admin)
    assert v2.student_count == 2
    assert not training.model_file_exists(v1)  # v1 still contained the withdrawn student
    with pytest.raises(ServiceError, match="missing"):
        training.activate(v1, actor=admin)
    assert not student_service.model_needs_retraining()


# ---------- Pages ----------

def test_capture_page_blocks_without_consent(client, admin):
    s = student(admin, consent=False)
    login(client, "admin@ktu.edu.gh")
    page = client.get(f"/students/{s.id}/capture").data
    assert b"Record the student" in page and b"Start capture" not in page
    r = client.post(f"/students/{s.id}/capture", data={"purpose": "train"}, follow_redirects=True)
    assert b"Record the student" in r.data


def test_capture_status_is_idle_json(client, admin):
    s = student(admin)
    login(client, "admin@ktu.edu.gh")
    r = client.get(f"/students/{s.id}/capture/status")
    assert r.get_json() == {"state": "idle"} and r.headers["Cache-Control"] == "no-store"
    assert b"Start capture" in client.get(f"/students/{s.id}/capture").data


def test_face_images_are_admin_only_and_logged(client, admin):
    s, other = student(admin, 0), student(admin, 1)
    add_images(s, admin, 1, seed=5)
    sample = enrolment.samples_for(s)[0]
    login(client, "admin@ktu.edu.gh")
    assert client.get(f"/students/{s.id}/faces").status_code == 200
    assert "faces.viewed" in [r.action for r in db.session.scalars(db.select(AuditLog))]
    img = client.get(f"/students/{s.id}/faces/{sample.id}.png")
    assert img.status_code == 200 and img.mimetype == "image/png" and img.headers["Cache-Control"] == "no-store"
    assert client.get(f"/students/{other.id}/faces/{sample.id}.png").status_code == 404
    r = client.post(f"/students/{s.id}/faces/{sample.id}/delete", follow_redirects=True)
    assert b"Image deleted" in r.data


def test_model_page_and_training_through_the_page(app, client, admin):
    app.config["MIN_TRAINING_IMAGES"] = 3
    login(client, "admin@ktu.edu.gh")
    page = client.get("/admin/model").data
    assert b"No recognition threshold is set" in page and b"No model trained yet" in page
    a, b = student(admin, 0), student(admin, 1)
    add_images(a, admin, 3, seed=10)
    add_images(b, admin, 3, seed=20)
    r = client.post("/admin/model/train", follow_redirects=True)
    assert b"Model version 1 trained on 2 students and 6 images" in r.data


def test_capture_uses_eval_face_size_for_validation_and_enrolment_size_for_training(app, admin, monkeypatch):
    app.config["ENROLMENT_MIN_FACE_PX"], app.config["EVAL_MIN_FACE_PX"] = 120, 70
    settings_seen = []

    class FakeJob:
        def __init__(self, detect, on_accept, target, settings=None):
            settings_seen.append(settings)

    class FakeWorker:
        def start(self, job, info, wrap=None):
            pass

    monkeypatch.setattr(enrolment, "EnrolmentCapture", FakeJob)
    monkeypatch.setattr(enrolment, "get_worker", lambda app: FakeWorker())
    s = student(admin)
    enrolment.start_capture(s, actor=admin, split=SampleSplit.VALIDATION)
    enrolment.start_capture(s, actor=admin, split=SampleSplit.TRAIN)
    assert [x.min_face_px for x in settings_seen] == [70, 120]


def test_eval_size_accepts_a_90px_face_but_enrolment_rejects_it():
    from app.vision import quality
    image = np.full((480, 640), 128, np.uint8)
    image[100:190, 200:290] = texture(4, 90)
    face = [Box(200, 100, 90, 90)]
    assert quality.check(image, face, QualitySettings(min_face_px=70)).ok
    assert quality.check(image, face, QualitySettings(min_face_px=120)).code == "too_small"
