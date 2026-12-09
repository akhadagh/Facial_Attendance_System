import os

import numpy as np
import pytest

from app.vision.camera import measure, parse_source, redact


class FakeCapture:
    """Pretends to be a camera: returns the given sequence of (ok, frame) reads."""

    def __init__(self, reads):
        self.reads = list(reads)

    def isOpened(self):  # noqa: N802
        return True

    def read(self):
        return self.reads.pop(0) if self.reads else (False, None)

    def release(self):
        pass


def fake_clock(times):
    values = iter(times)
    return lambda: next(values)


@pytest.mark.parametrize("raw,expected", [("0", 0), (" 1 ", 1), (2, 2)])
def test_device_numbers(raw, expected):
    assert parse_source(raw) == expected


def test_rtsp_address_kept_as_text():
    url = "rtsp://admin:secret@192.168.1.64:554/Streaming/Channels/101"
    assert parse_source(url) == url


@pytest.mark.parametrize("raw", ["webcam", "ftp://x", "", -1])
def test_invalid_sources_rejected(raw):
    with pytest.raises(ValueError):
        parse_source(raw)


def test_error_message_does_not_leak_password():
    with pytest.raises(ValueError) as info:
        parse_source("rtps://admin:secret@cam")  # typo in scheme
    assert "secret" not in str(info.value)


def test_redact_hides_password_only():
    url = "rtsp://admin:secret@192.168.1.64:554/stream"
    assert redact(url) == "rtsp://admin:***@192.168.1.64:554/stream"
    assert redact("rtsp://192.168.1.64/stream") == "rtsp://192.168.1.64/stream"
    assert redact(0) == "0"


def test_measure_reports_resolution_and_fps():
    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    capture = FakeCapture([(True, frame)] * 30)
    report, last = measure(capture, frames=30, clock=fake_clock([0.0, 2.0]))
    assert (report.width, report.height) == (1280, 720)
    assert report.frames_read == 30 and report.frames_failed == 0
    assert report.fps == pytest.approx(15.0)
    assert last is frame


def test_measure_counts_failed_reads():
    frame = np.zeros((480, 640, 3), dtype=np.uint8)
    capture = FakeCapture([(True, frame), (False, None), (True, frame)])
    report, _ = measure(capture, frames=4, clock=fake_clock([0.0, 1.0]))
    assert report.frames_read == 2
    assert report.frames_failed == 2


def test_measure_with_dead_camera():
    report, last = measure(FakeCapture([]), frames=5, clock=fake_clock([0.0, 1.0]))
    assert last is None
    assert (report.width, report.height, report.frames_read) == (0, 0, 0)


def test_opencv_has_haar_and_lbph():
    cv2 = pytest.importorskip("cv2")
    assert hasattr(cv2, "face"), "opencv-contrib build is required for LBPH"
    cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    assert not cascade.empty()
    recogniser = cv2.face.LBPHFaceRecognizer_create(radius=1, neighbors=8, grid_x=8, grid_y=8)
    rng = np.random.default_rng(0)
    images = [rng.integers(0, 255, (100, 100), dtype=np.uint8) for _ in range(4)]
    recogniser.train(images, np.array([1, 1, 2, 2]))
    label, distance = recogniser.predict(images[2])
    assert label == 2 and distance == pytest.approx(0.0)


def test_open_camera_forces_tcp_for_rtsp_and_short_buffer(monkeypatch):
    import cv2

    from app.vision.camera import open_camera

    class FakeCapture:
        def __init__(self, source):
            self.source, self.setting = source, None

        def set(self, prop, value):
            self.setting = (prop, value)
            return True

        def isOpened(self):  # noqa: N802
            return True

        def release(self):
            pass

    monkeypatch.setattr(cv2, "VideoCapture", FakeCapture)
    previous = os.environ.pop("OPENCV_FFMPEG_CAPTURE_OPTIONS", None)
    try:
        capture = open_camera("rtsp://camera/stream")
        assert os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] == "rtsp_transport;tcp"
        assert capture.setting == (cv2.CAP_PROP_BUFFERSIZE, 1)
    finally:
        if previous is None:
            os.environ.pop("OPENCV_FFMPEG_CAPTURE_OPTIONS", None)
        else:
            os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = previous
