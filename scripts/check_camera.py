"""Measure the camera: resolution, real frames per second, and Haar face detection speed.

Run from the project folder, inside the virtual environment:
    python scripts/check_camera.py               # uses CAMERA_SOURCE from .env (default 0)
    python scripts/check_camera.py --source 1    # another device
    python scripts/check_camera.py --save        # also save one test frame in instance/ (private)

Sit in front of the camera while it runs so the face detection test has a face to find.
"""

import argparse
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

from app.vision.camera import measure, open_camera, parse_source, redact  # noqa: E402


def main() -> int:
    load_dotenv(ROOT / ".env")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", default=os.environ.get("CAMERA_SOURCE", "0"))
    parser.add_argument("--frames", type=int, default=60)
    parser.add_argument("--save", action="store_true", help="save one frame to instance/camera_test.jpg")
    args = parser.parse_args()

    import cv2

    source = parse_source(args.source)
    print(f"Opening camera {redact(source)} ...")
    try:
        capture = open_camera(source)
    except RuntimeError as exc:
        print(f"FAIL: {exc}")
        print("Tip: if this is the laptop webcam, try: sudo usermod -aG video $USER  (then log out and in)")
        return 1

    try:
        capture.read()  # the first frame is often slow while the camera wakes up
        report, frame = measure(capture, frames=args.frames)
    finally:
        capture.release()

    if frame is None:
        print("FAIL: the camera opened but returned no frames.")
        return 1

    print(f"Resolution:      {report.width} x {report.height}")
    print(f"Frames read:     {report.frames_read} of {args.frames} ({report.frames_failed} failed)")
    print(f"Measured FPS:    {report.fps:.1f}")

    cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    runs = 10
    start = time.perf_counter()
    for _ in range(runs):
        faces = cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(40, 40))
    per_frame_ms = (time.perf_counter() - start) / runs * 1000
    print(f"Haar detection:  {per_frame_ms:.0f} ms per full frame, {len(faces)} face(s) found")
    for (x, y, w, h) in faces:
        print(f"                 face at x={x} y={y}, {w} x {h} pixels")
    print(f"LBPH available:  {hasattr(cv2, 'face')}")

    if args.save:
        out = ROOT / "instance" / "camera_test.jpg"
        out.parent.mkdir(exist_ok=True)
        cv2.imwrite(str(out), frame)
        print(f"Saved test frame to {out} (private folder, not committed to Git)")

    print("PASS: camera works. Paste this output into the project thread.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
