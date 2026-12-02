"""Stage 2 experiment: live recognition from the camera, with timing.

    python scripts/spike_live.py --train b1 b2 --threshold 60
    python scripts/spike_live.py --train b1 --threshold 60 --seconds 120 --detect-width 640

Trains LBPH on the given batches, then watches the camera. A face is only
CONFIRMED when 3 of its last 5 frames agree (frame voting). Unknown faces are
reported as unknown. At the end it prints measured speed and memory use.

Use the threshold printed by spike_evaluate.py.
"""

import argparse
import os
import resource
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import cv2  # noqa: E402
from dotenv import load_dotenv  # noqa: E402

from app.vision import dataset  # noqa: E402
from app.vision.camera import open_camera, parse_source  # noqa: E402
from app.vision.detector import Box, FaceDetector  # noqa: E402
from app.vision.preprocess import normalise, prepare, to_gray  # noqa: E402
from app.vision.recogniser import LBPHRecogniser  # noqa: E402
from app.vision.voting import FaceTracker  # noqa: E402

SPIKE_ROOT = ROOT / "instance" / "face_data" / "spike"


def main() -> int:
    load_dotenv(ROOT / ".env")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--train", required=True, nargs="+", help="batches to train on")
    parser.add_argument("--threshold", required=True, type=float, help="from spike_evaluate.py")
    parser.add_argument("--seconds", type=int, default=60)
    parser.add_argument("--size", type=int, default=100)
    parser.add_argument("--detect-width", type=int, default=0,
                        help="shrink frames to this width before Haar detection (0 = full size)")
    parser.add_argument("--source", default=os.environ.get("CAMERA_SOURCE", "0"))
    args = parser.parse_args()

    train = [s for s in dataset.scan(SPIKE_ROOT) if s.batch in set(args.train)]
    if not train:
        print("No training images for those batches. Run spike_capture.py first.")
        return 1
    recogniser = LBPHRecogniser(threshold=args.threshold)
    recogniser.train([normalise(s.load(), size=args.size) for s in train], [s.person for s in train])
    print(f"Trained on {len(train)} images of {', '.join(recogniser.people)}. Threshold {args.threshold}.")

    detector = FaceDetector()
    tracker = FaceTracker(window=5, required=3)
    try:
        capture = open_camera(parse_source(args.source))
    except (RuntimeError, ValueError) as exc:
        print(f"FAIL: {exc}")
        return 1
    detect_ms, recog_ms, frames, announced = [], [], 0, {}
    start = time.monotonic()
    print(f"Watching for {args.seconds} s. Press Ctrl+C to stop early.\n")
    try:
        while time.monotonic() - start < args.seconds:
            ok, frame = capture.read()
            if not ok:
                continue
            frames += 1
            gray = to_gray(frame)
            scale = 1.0
            small = gray
            if args.detect_width and gray.shape[1] > args.detect_width:
                scale = gray.shape[1] / args.detect_width
                small = cv2.resize(gray, (args.detect_width, int(gray.shape[0] / scale)))
            t0 = time.perf_counter()
            boxes = [Box(int(b.x * scale), int(b.y * scale), int(b.w * scale), int(b.h * scale))
                     for b in detector.detect(small)]
            detect_ms.append((time.perf_counter() - t0) * 1000)

            observations = []
            for box in boxes:
                t1 = time.perf_counter()
                prediction = recogniser.predict(prepare(gray, box, size=args.size))
                recog_ms.append((time.perf_counter() - t1) * 1000)
                observations.append((box, prediction.identity))
                if not prediction.accepted and frames % 15 == 0:
                    print(f"  unknown face ({box.w}px), nearest {prediction.person} at distance {prediction.distance:.1f}")
            for track in tracker.update(observations):
                if track.confirmed and announced.get(track.track_id) != track.confirmed:
                    announced[track.track_id] = track.confirmed
                    elapsed = time.monotonic() - start
                    print(f"[{elapsed:5.1f}s] CONFIRMED {track.confirmed} (face {track.box.w}px wide)")
    except KeyboardInterrupt:
        print("\nStopped by user.")
    finally:
        capture.release()

    elapsed = time.monotonic() - start
    peak_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    print("\n--- Measured on this computer ---")
    print(f"Frame size:          {gray.shape[1]} x {gray.shape[0]}" if frames else "No frames read")
    print(f"Frames processed:    {frames} in {elapsed:.1f} s = {frames / elapsed:.1f} FPS")
    if detect_ms:
        print(f"Haar detection:      median {statistics.median(detect_ms):.0f} ms per frame")
    if recog_ms:
        print(f"LBPH recognition:    median {statistics.median(recog_ms):.1f} ms per face")
    print(f"Peak memory (RSS):   {peak_mb:.0f} MB")
    print(f"People confirmed:    {', '.join(sorted(set(announced.values()))) or 'none'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
