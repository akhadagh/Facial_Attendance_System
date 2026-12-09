"""Tests for the vision engine. They use synthetic images, never real faces.

Detection of real faces is checked on the laptop with the experiment scripts.
"""

import numpy as np
import pytest

from app.vision import dataset, quality
from app.vision.detector import Box, FaceDetector
from app.vision.preprocess import crop, normalise, prepare
from app.vision.recogniser import LBPHRecogniser
from app.vision.voting import FaceTracker, FrameVoter

rng = np.random.default_rng(42)


def texture(seed: int, size: int = 200, brightness: int = 128) -> np.ndarray:
    """A sharp, person-specific pattern standing in for a face."""
    local = np.random.default_rng(seed)
    cells = -(-size // 10)  # round up so odd sizes work
    base = (local.integers(0, 2, (cells, cells)).repeat(10, 0).repeat(10, 1) * 120)[:size, :size]
    noise = local.integers(-10, 10, (size, size))
    return np.clip(base + brightness - 60 + noise, 0, 255).astype(np.uint8)


# --- detector -------------------------------------------------------------

def test_detector_finds_nothing_in_blank_image():
    assert FaceDetector().detect(np.full((480, 640), 128, np.uint8)) == []


def test_detector_requires_grayscale():
    with pytest.raises(ValueError):
        FaceDetector().detect(np.zeros((10, 10, 3), np.uint8))


def test_detector_rejects_missing_cascade(tmp_path):
    with pytest.raises(RuntimeError):
        FaceDetector(cascade_path=tmp_path / "missing.xml")


def test_box_overlap():
    a = Box(0, 0, 10, 10)
    assert a.iou(a) == 1.0
    assert a.iou(Box(20, 20, 5, 5)) == 0.0
    assert a.iou(Box(5, 0, 10, 10)) == pytest.approx(50 / 150)


# --- preprocessing --------------------------------------------------------

def test_crop_stays_inside_image():
    image = np.zeros((100, 100), np.uint8)
    # 10% margin (2 px) is added on each side, then clipped at the image edge (100).
    assert crop(image, Box(90, 90, 20, 20)).shape == (12, 12)
    assert crop(image, Box(0, 0, 20, 20)).shape == (22, 22)


def test_normalise_gives_fixed_size_and_type():
    out = normalise(texture(1, 237), size=100)
    assert out.shape == (100, 100) and out.dtype == np.uint8


def test_normalise_rejects_empty_image():
    with pytest.raises(ValueError):
        normalise(np.zeros((0, 0), np.uint8))


def test_prepare_accepts_colour_and_gray_the_same():
    gray = texture(2, 300)
    colour = np.dstack([gray] * 3)
    box = Box(50, 50, 200, 200)
    assert np.array_equal(prepare(gray, box), normalise(crop(colour[:, :, 0], box)))


# --- quality checks -------------------------------------------------------

def frame_with(face: np.ndarray) -> tuple[np.ndarray, Box]:
    frame = np.full((480, 640), 128, np.uint8)
    frame[100:100 + face.shape[0], 200:200 + face.shape[1]] = face
    return frame, Box(200, 100, face.shape[1], face.shape[0])


@pytest.mark.parametrize(
    "faces,code",
    [([], "no_face"), ([Box(0, 0, 150, 150), Box(300, 0, 150, 150)], "multiple_faces"),
     ([Box(0, 0, 60, 60)], "too_small")],
)
def test_quality_face_count_and_size(faces, code):
    result = quality.check(np.full((480, 640), 128, np.uint8), faces)
    assert result.code == code and not result.ok and result.message


def test_quality_good_frame_passes():
    frame, box = frame_with(texture(3))
    result = quality.check(frame, [box])
    assert result.ok and result.code == "ok"


def test_quality_rejects_blur():
    frame, box = frame_with(np.full((200, 200), 128, np.uint8))  # flat = no edges
    assert quality.check(frame, [box]).code == "too_blurry"


def test_quality_rejects_dark_and_bright():
    dark, box = frame_with(np.full((200, 200), 20, np.uint8))
    bright, _ = frame_with(np.full((200, 200), 240, np.uint8))
    assert quality.check(dark, [box]).code == "too_dark"
    assert quality.check(bright, [box]).code == "too_bright"


# --- recogniser -----------------------------------------------------------

def trained(threshold=None):
    recogniser = LBPHRecogniser(threshold=threshold)
    faces, people = [], []
    for person, seed in (("p01", 10), ("p02", 20)):
        for _ in range(5):
            noisy = np.clip(texture(seed).astype(int) + rng.integers(-15, 15, (200, 200)), 0, 255)
            faces.append(normalise(noisy.astype(np.uint8)))
            people.append(person)
    recogniser.train(faces, people)
    return recogniser


def test_recogniser_identifies_the_nearest_person():
    recogniser = trained()
    prediction = recogniser.predict(normalise(texture(20)))
    assert prediction.person == "p02"
    assert prediction.distance >= 0


def test_no_threshold_means_nothing_is_accepted():
    prediction = trained(threshold=None).predict(normalise(texture(10)))
    assert not prediction.accepted and prediction.identity is None


def test_threshold_accepts_close_and_rejects_far_faces():
    recogniser = trained()
    close = recogniser.predict(normalise(texture(10))).distance
    stranger = recogniser.predict(normalise(texture(99))).distance
    assert close < stranger
    recogniser.threshold = (close + stranger) / 2
    assert recogniser.predict(normalise(texture(10))).identity == "p01"
    assert recogniser.predict(normalise(texture(99))).identity is None


def test_save_and_load_give_identical_predictions(tmp_path):
    recogniser = trained(threshold=50.0)
    recogniser.save(tmp_path / "model.yml")
    loaded = LBPHRecogniser.load(tmp_path / "model.yml")
    face = normalise(texture(20))
    assert loaded.predict(face) == recogniser.predict(face)
    assert loaded.people == ["p01", "p02"] and loaded.threshold == 50.0


def test_untrained_recogniser_refuses_to_predict():
    with pytest.raises(RuntimeError):
        LBPHRecogniser().predict(np.zeros((100, 100), np.uint8))


def test_training_inputs_must_match():
    with pytest.raises(ValueError):
        LBPHRecogniser().train([np.zeros((100, 100), np.uint8)], ["p01", "p02"])


# --- frame voting ---------------------------------------------------------

def test_voter_needs_three_of_five():
    voter = FrameVoter(window=5, required=3)
    assert [voter.add(x) for x in ["p01", None, "p01"]] == [None, None, None]
    assert voter.add("p01") == "p01"


def test_voter_forgets_old_frames():
    voter = FrameVoter(window=5, required=3)
    for x in ["p01", "p01", "p01"]:
        voter.add(x)
    for _ in range(3):
        result = voter.add(None)
    assert result is None


def test_single_wrong_frame_does_not_confirm():
    voter = FrameVoter()
    assert voter.add("p02") is None


def test_voter_settings_validated():
    with pytest.raises(ValueError):
        FrameVoter(window=3, required=4)


def test_tracker_keeps_one_track_per_face():
    tracker = FaceTracker()
    left, right = Box(10, 10, 100, 100), Box(400, 10, 100, 100)
    for _ in range(3):
        seen = tracker.update([(left, "p01"), (right, None)])
    assert len(tracker.tracks) == 2
    assert {t.confirmed for t in seen} == {"p01", None}


def test_tracker_follows_a_moving_face_and_drops_lost_ones():
    tracker = FaceTracker(max_missed=2)
    for step in range(3):
        tracker.update([(Box(10 + step * 5, 10, 100, 100), "p01")])
    assert len(tracker.tracks) == 1 and tracker.tracks[0].confirmed == "p01"
    for _ in range(3):
        tracker.update([])
    assert tracker.tracks == []


# --- dataset --------------------------------------------------------------

def test_dataset_save_scan_and_split_by_batch(tmp_path):
    for person, batch in [("p01", "b1"), ("p01", "b2"), ("p02", "b1"), ("p02", "b2"), ("x01", "b2")]:
        dataset.save(tmp_path, person, batch, texture(1, 50))
    samples = dataset.scan(tmp_path)
    assert len(samples) == 5
    parts = dataset.split(samples, {"b1"}, {"b2"})
    assert {s.person for s in parts.train} == {"p01", "p02"}
    assert {s.person for s in parts.test_genuine} == {"p01", "p02"}
    assert [s.person for s in parts.test_impostor] == ["x01"]
    assert parts.train[0].load().shape == (50, 50)


def test_dataset_refuses_overlapping_batches(tmp_path):
    with pytest.raises(ValueError):
        dataset.split([], {"b1"}, {"b1", "b2"})


@pytest.mark.parametrize("bad", ["../escape", "a b", "", "x" * 40])
def test_dataset_rejects_unsafe_names(tmp_path, bad):
    with pytest.raises(ValueError):
        dataset.save(tmp_path, bad, "b1", texture(1, 50))


# --- scaled detector ------------------------------------------------------

class FakeDetector:
    def __init__(self, min_size=(60, 60)):
        self.min_size = min_size
        self.shapes = []

    def detect(self, gray):
        self.shapes.append(gray.shape)
        h, w = gray.shape
        return [Box(w // 10, h // 10, w // 5, h // 5)]


def test_scaled_detector_maps_boxes_back_to_full_size():
    from app.vision.detector import ScaledDetector
    detector = FakeDetector()
    scaled = ScaledDetector(detector, max_width=320)
    boxes = scaled.detect(np.zeros((480, 640), np.uint8))
    assert detector.shapes == [(240, 320)]  # detection ran on the half-size copy
    assert detector.min_size == (30, 30)  # the minimum face size was scaled too
    assert len(boxes) == 1
    assert abs(boxes[0].x - 64) <= 2 and abs(boxes[0].y - 48) <= 2
    assert abs(boxes[0].w - 128) <= 2 and abs(boxes[0].h - 96) <= 2


def test_scaled_detector_without_width_equals_the_plain_detector():
    from app.vision.detector import ScaledDetector
    detector = FakeDetector()
    scaled = ScaledDetector(detector, max_width=0)
    boxes = scaled.detect(np.zeros((480, 640), np.uint8))
    assert detector.shapes == [(480, 640)]
    assert detector.min_size == (60, 60)
    assert boxes == [Box(64, 48, 128, 96)]
