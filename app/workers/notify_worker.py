"""The background sender: every NOTIFY_INTERVAL_SECONDS it runs one outbox pass.

It is started by run.py (not by tests). It never touches attendance data, so a slow or broken
internet connection can never block or undo attendance.
"""

from __future__ import annotations

import threading

from ..extensions import db
from ..notify import outbox
from ..notify.senders import build_senders


class NotifyWorker:
    def __init__(self, app) -> None:
        self.app = app
        self.sms, self.email = build_senders(app.config, app.instance_path)
        self.interval = app.config["NOTIFY_INTERVAL_SECONDS"]
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None
        self.last_report: outbox.PassReport | None = None

    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="notify-worker", daemon=True)
            self._thread.start()

    def wake(self) -> None:
        """Run a pass now (for example straight after a session is finalised)."""
        self._wake.set()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout=5)

    def run_once(self) -> outbox.PassReport:
        with self.app.app_context():
            try:
                self.last_report = outbox.run_pass(self.sms, self.email)
                return self.last_report
            finally:
                db.session.remove()

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.run_once()
            except Exception:  # noqa: BLE001  (for example MySQL briefly down: try again next time)
                self.app.logger.exception("Message sender pass failed; will try again")
            self._wake.wait(self.interval)
            self._wake.clear()


def get_notify_worker(app) -> NotifyWorker | None:
    return app.extensions.get("notify_worker")


def start_notify_worker(app) -> NotifyWorker:
    worker = get_notify_worker(app) or NotifyWorker(app)
    app.extensions["notify_worker"] = worker
    worker.start()
    return worker
