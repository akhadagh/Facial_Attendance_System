"""The camera worker: the only code that reads the camera.

One background thread owns the camera while a job (enrolment capture now, attendance
sessions in Stage 7) is running, and releases it as soon as the job ends, so the camera
is never on when nothing needs it. The web pages read only:

* the latest preview image (a small JPEG with the face box drawn on it), and
* the job's status (instruction, progress, last rejection reason).
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any, Callable

import cv2
import numpy as np

from ..vision.camera import open_camera, parse_source, redact

PREVIEW_WIDTH = 640
MAX_FAILED_READS = 30  # about one second of failures at 30 FPS
RETRY_SECONDS = 5      # sessions: wait this long before reopening a lost camera


class CameraBusy(RuntimeError):
    pass


@dataclass
class JobInfo:
    kind: str            # "capture" or "session"
    owner: Any           # e.g. the student id being captured
    started_by: int      # user id


class CameraWorker:
    def __init__(self, source: str, open_fn: Callable = open_camera, clock: Callable = time.monotonic) -> None:
        self.source = source
        self._open = open_fn
        self._clock = clock
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self.job = None
        self.info: JobInfo | None = None
        self.error: str | None = None
        self._jpeg: bytes | None = None
        self._jpeg_seq = 0

    # ----- control -----
    @property
    def busy(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self, job, info: JobInfo, wrap: Callable[[Callable[[], None]], None] | None = None) -> None:
        """Start a job in a background thread. `wrap` runs the loop inside e.g. a Flask app context."""
        with self._lock:
            if self.busy:
                raise CameraBusy("The camera is already in use. Stop the other capture or session first.")
            self.job, self.info, self.error = job, info, None
            self._jpeg, self._stop = None, threading.Event()
            run = self._run if wrap is None else (lambda: wrap(self._run))
            self._thread = threading.Thread(target=run, name="camera-worker", daemon=True)
            self._thread.start()

    def stop(self, wait: float = 3.0) -> None:
        self._stop.set()
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(wait)

    # ----- reading -----
    def preview(self) -> tuple[int, bytes | None]:
        return self._jpeg_seq, self._jpeg

    # ----- the loop -----
    def _run(self) -> None:
        """Read frames and feed the job until it finishes or is stopped.

        Capture jobs give up on a camera problem. Session jobs (`job.reconnect = True`) tell the
        engine the camera is lost, then retry every RETRY_SECONDS, because a lecture must go on.
        """
        reconnect = getattr(self.job, "reconnect", False)
        while not self._stop.is_set() and self.job.status.state == "running":
            problem = self._read_until_problem()
            if problem is None or not reconnect:
                if problem is not None:
                    self._fail(problem)
                break
            self.error = problem
            self.job.camera_lost(problem)
            if self._stop.wait(RETRY_SECONDS):
                break
        if self._stop.is_set():
            self.job.stop("stopped", "Stopped.")

    def _read_until_problem(self) -> str | None:
        """Open the camera and process frames. Returns a message if the camera fails, else None."""
        capture = None
        try:
            try:
                capture = self._open(parse_source(self.source))
            except (RuntimeError, ValueError) as exc:
                return str(exc)
            failed = 0
            while not self._stop.is_set() and self.job.status.state == "running":
                ok, frame = capture.read()
                if not ok or frame is None:
                    failed += 1
                    if failed >= MAX_FAILED_READS:
                        return (f"Camera {redact(parse_source(self.source))} stopped sending pictures. "
                                "Check the cable or network.")
                    time.sleep(0.03)
                    continue
                failed = 0
                self.error = None
                try:
                    status = self.job.process(frame, self._clock())
                except Exception as exc:  # noqa: BLE001 - shown on screen; the thread must not die silently
                    self._fail(f"Stopped because of an error: {exc}")
                    return None
                self._publish(frame, status)
            return None
        finally:
            if capture is not None:
                capture.release()  # the camera turns off as soon as the job ends

    def _fail(self, message: str) -> None:
        self.error = message
        if self.job is not None:
            self.job.stop("error", message)

    def _publish(self, frame: np.ndarray, status) -> None:
        """Draw boxes on a copy of the frame, shrink it, and store it as JPEG for the preview."""
        image = frame.copy() if frame.ndim == 3 else cv2.cvtColor(frame, cv2.COLOR_GRAY2BGR)
        h, w = image.shape[:2]
        green, red, grey = (69, 122, 31), (24, 35, 180), (160, 160, 160)
        if hasattr(status, "boxes"):  # live session: green box + name if confirmed, grey "Unknown" otherwise
            labels = getattr(self.job, "labels", {})
            for b, who in status.boxes:
                colour = green if who else grey
                cv2.rectangle(image, (b.x, b.y), (b.x + b.w, b.y + b.h), colour, 3)
                text = labels.get(who, "Student") if who else "Unknown"
                cv2.putText(image, text, (b.x, max(20, b.y - 8)), cv2.FONT_HERSHEY_SIMPLEX, 0.7, colour, 2)
        else:  # enrolment capture: guide oval + green/red box
            cv2.ellipse(image, (w // 2, h // 2), (int(h * 0.27), int(h * 0.36)), 0, 0, 360, (255, 255, 255), 2)
            if status.box is not None:
                b = status.box
                cv2.rectangle(image, (b.x, b.y), (b.x + b.w, b.y + b.h), green if status.box_ok else red, 3)
        if w > PREVIEW_WIDTH:
            image = cv2.resize(image, (PREVIEW_WIDTH, int(h * PREVIEW_WIDTH / w)), interpolation=cv2.INTER_AREA)
        ok, buffer = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 70])
        if ok:
            self._jpeg = buffer.tobytes()
            self._jpeg_seq += 1


def get_worker(app) -> CameraWorker:
    """One camera worker per app (the app runs in one process; see run.py)."""
    worker = app.extensions.get("camera_worker")
    if worker is None:
        worker = CameraWorker(app.config["CAMERA_SOURCE"])
        app.extensions["camera_worker"] = worker
    return worker
