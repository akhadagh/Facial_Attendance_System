"""Retention: delete ALL face images and model files (plan 10.2, 30 days after the pilot ends).

    python scripts/purge_biometrics.py

Attendance records, sessions, reports and the audit log are kept. This cannot be undone, so it asks
you to type DELETE first. Take any evaluation figures you need before running it.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import create_app  # noqa: E402
from app.services import training  # noqa: E402


def main() -> int:
    print("This permanently deletes every stored face image and every trained model file.")
    print("Attendance records, sessions, reports and the audit log are kept.")
    if input("Type DELETE to continue: ").strip() != "DELETE":
        print("Nothing was deleted.")
        return 1
    app = create_app()
    with app.app_context():
        result = training.purge_all_biometrics()
    print(f"Deleted {result['face_samples']} face images and {result['model_files']} model files.")
    print("To use recognition again: record consent, capture, train and choose a threshold.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
