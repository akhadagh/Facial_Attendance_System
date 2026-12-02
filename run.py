"""Start the application with the waitress server.

    python run.py

Listens on 127.0.0.1 by default, so only this laptop can open it.
One worker thread pool in one process, so only one part of the app ever owns the camera.
"""

import os

from waitress import serve

from app import create_app

app = create_app()

if __name__ == "__main__":
    host = os.environ.get("APP_HOST", "127.0.0.1")
    port = int(os.environ.get("APP_PORT", "5000"))
    print(f"KTU Attendance running at http://{host}:{port}  (Ctrl+C to stop)")
    serve(app, host=host, port=port, threads=8)
