"""Measure the active model on the Test images and write the report figures (plan 4.5).

    python scripts/evaluate_model.py --camera "Logitech C920" --lighting "classroom, daylight" --distance "2 to 4 m"

Run it once, after the threshold is chosen, with the app stopped or running (it only reads).
The report is saved in instance/reports/ (it holds counts only, no names or images) and printed.
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import create_app  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import audit  # noqa: E402
from app.services import ServiceError, evaluation  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--camera", required=True, help="which camera took the Test images")
    parser.add_argument("--lighting", required=True, help="for example 'classroom, daylight, lights on'")
    parser.add_argument("--distance", required=True, help="for example '2 to 4 m'")
    parser.add_argument("--notes", default="")
    args = parser.parse_args()
    app = create_app()
    with app.app_context():
        try:
            ev = evaluation.run()
        except ServiceError as exc:
            print(f"Cannot evaluate: {exc}")
            return 1
        text = evaluation.report_markdown(ev, lighting=args.lighting, distance=args.distance, camera=args.camera,
                                          notes=args.notes)
        path = evaluation.save_report(text)
        audit("model.evaluated", entity="recognition_model", entity_id=ev.model.id,
              details={"version": ev.model.version, "test_images": len(ev.found.trials)})
        db.session.commit()
    print(text)
    print(f"Saved to {path.relative_to(ROOT)}. Copy the figures into your report from this file.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
