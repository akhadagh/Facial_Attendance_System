"""Stage 2 experiment: capture face images of one volunteer from the camera.

    python scripts/spike_capture.py --person p01 --batch b1
    python scripts/spike_capture.py --person p01 --batch b2 --count 10     # second session, other day/light

Use a code (p01, p02, ...) for --person, not a real name. Only capture people who agreed.
Images go to instance/face_data/spike/ (private, never committed).

Follow the prompts in the terminal: look straight, then slightly left, right, up and down.
Each frame is checked first; rejected frames are never saved and the reason is shown.
"""

import argparse
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

from app.vision import dataset, quality  # noqa: E402
from app.vision.camera import open_camera, parse_source  # noqa: E402
from app.vision.detector import FaceDetector  # noqa: E402
from app.vision.preprocess import STORE_SIZE, crop, normalise, to_gray  # noqa: E402

SPIKE_ROOT = ROOT / "instance" / "face_data" / "spike"
POSES = ["Look straight at the camera", "Turn your head slightly LEFT", "Turn your head slightly RIGHT",
         "Tilt your head slightly UP", "Tilt your head slightly DOWN"]


def main() -> int:
    load_dotenv(ROOT / ".env")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--person", required=True, help="volunteer code, e.g. p01")
    parser.add_argument("--batch", required=True, help="capture session name, e.g. b1")
    parser.add_argument("--count", type=int, default=20, help="images to keep (default 20)")
    parser.add_argument("--source", default=os.environ.get("CAMERA_SOURCE", "0"))
    parser.add_argument("--gap", type=float, default=0.5, help="minimum seconds between kept images")
    parser.add_argument("--timeout", type=int, default=180, help="give up after this many seconds")
    args = parser.parse_args()
    dataset.check_name("person", args.person)
    dataset.check_name("batch", args.batch)

    detector = FaceDetector()
    settings = quality.QualitySettings()
    try:
        capture = open_camera(parse_source(args.source))
    except (RuntimeError, ValueError) as exc:
        print(f"FAIL: {exc}")
        return 1
    kept, last_kept, last_msg, rejections = 0, 0.0, "", {}
    per_pose = max(1, args.count // len(POSES))
    start = time.monotonic()
    print(f"Capturing {args.count} images for {args.person}, batch {args.batch}. Press Ctrl+C to stop.\n")
    try:
        while kept < args.count:
            if time.monotonic() - start > args.timeout:
                print("\nStopped: time limit reached.")
                break
            pose = POSES[min(kept // per_pose, len(POSES) - 1)]
            ok, frame = capture.read()
            if not ok:
                print("Camera returned no frame; retrying...")
                time.sleep(0.2)
                continue
            gray = to_gray(frame)
            result = quality.check(gray, detector.detect(gray), settings)
            now = time.monotonic()
            if not result.ok:
                rejections[result.code] = rejections.get(result.code, 0) + 1
                if result.message != last_msg:
                    print(f"  rejected: {result.message}")
                    last_msg = result.message
                continue
            if now - last_kept < args.gap:
                continue
            face = normalise(crop(gray, result.box), size=STORE_SIZE, use_clahe=False)
            dataset.save(SPIKE_ROOT, args.person, args.batch, face)
            kept, last_kept, last_msg = kept + 1, now, ""
            print(f"[{kept:2d}/{args.count}] kept (face {result.box.w}px, sharpness {result.sharpness:.0f}, "
                  f"light {result.brightness:.0f}).  Next: {POSES[min(kept // per_pose, len(POSES) - 1)]}")
            if kept == 1 or POSES[min(kept // per_pose, len(POSES) - 1)] != pose:
                time.sleep(1.0)  # time to change pose
    except KeyboardInterrupt:
        print("\nStopped by user.")
    finally:
        capture.release()

    print(f"\nKept {kept} image(s) in {SPIKE_ROOT / args.person / args.batch}")
    if rejections:
        print("Rejected frames: " + ", ".join(f"{k} {v}" for k, v in sorted(rejections.items())))
    return 0 if kept else 1


if __name__ == "__main__":
    sys.exit(main())
