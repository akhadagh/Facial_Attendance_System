"""Start the application with the waitress server.

    python run.py

Listens on 127.0.0.1 by default, so only this laptop can open it.
One worker thread pool in one process, so only one part of the app ever owns the camera.
"""

import os
import socket
import sys

from waitress import serve

from app import create_app
from app.workers.notify_worker import start_notify_worker

app = create_app()

if __name__ == "__main__":
    host = os.environ.get("APP_HOST", "127.0.0.1")
    port = int(os.environ.get("APP_PORT", "5000"))
    with socket.socket() as probe:
        if probe.connect_ex((host, port)) == 0:
            sys.exit(f"Port {port} is already in use: the app is probably still running in another terminal.\n"
                     f"Open http://{host}:{port}, or stop the other copy with Ctrl+C there "
                     f"(or run: fuser -k {port}/tcp), then try again.")
    worker = start_notify_worker(app)  # sends queued SMS and email in the background
    channels = [f"SMS: {worker.sms.name if worker.sms else 'OFF'}", f"email: {worker.email.name if worker.email else 'OFF'}"]
    print("Messages: " + ", ".join(channels) + "  (set SMS_PROVIDER / EMAIL_PROVIDER in .env)")
    print(f"KTU Attendance running at http://{host}:{port}  (Ctrl+C to stop)")
    serve(app, host=host, port=port, threads=16, max_request_body_size=2 * 1024 * 1024)
