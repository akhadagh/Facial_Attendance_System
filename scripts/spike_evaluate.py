"""Stage 2 experiment: train LBPH on some capture batches and test on others.

    python scripts/spike_evaluate.py --train b1 --test b2
    python scripts/spike_evaluate.py --train b1 --test b2 --size 120
    python scripts/spike_evaluate.py --train b1 --test b2 --no-clahe

People who have images in the test batches but NOT in the training batches are
treated as impostors: the system should reject them.

Prints accuracy, precision, recall, F1, FAR, FRR and misidentification for a range
of thresholds, the threshold with the best recall and zero false acceptances, and
timing. Also writes the table to instance/reports/ as CSV (numbers only, no images).

The threshold chosen here is a FIRST estimate. In Stage 10 it is chosen on a
separate validation batch and the final figures come from a third, untouched batch.
"""

import argparse
import csv
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.vision import dataset  # noqa: E402
from app.vision.metrics import Trial, choose_threshold, pct, sweep  # noqa: E402
from app.vision.preprocess import normalise  # noqa: E402
from app.vision.recogniser import LBPHRecogniser  # noqa: E402

SPIKE_ROOT = ROOT / "instance" / "face_data" / "spike"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--train", required=True, nargs="+", help="training batch names")
    parser.add_argument("--test", required=True, nargs="+", help="test batch names")
    parser.add_argument("--size", type=int, default=100)
    parser.add_argument("--no-clahe", action="store_true")
    parser.add_argument("--max-threshold", type=float, default=150)
    parser.add_argument("--step", type=float, default=5)
    args = parser.parse_args()

    samples = dataset.scan(SPIKE_ROOT)
    parts = dataset.split(samples, set(args.train), set(args.test))
    if not parts.train or not (parts.test_genuine or parts.test_impostor):
        print("Not enough images. Capture with spike_capture.py first (see docs/experiments.md).")
        return 1

    use_clahe = not args.no_clahe
    prep = lambda s: normalise(s.load(), size=args.size, use_clahe=use_clahe)  # noqa: E731

    recogniser = LBPHRecogniser()
    start = time.perf_counter()
    recogniser.train([prep(s) for s in parts.train], [s.person for s in parts.train])
    train_s = time.perf_counter() - start

    trials, times = [], []
    for sample, is_genuine in [(s, True) for s in parts.test_genuine] + [(s, False) for s in parts.test_impostor]:
        face = prep(sample)
        t0 = time.perf_counter()
        prediction = recogniser.predict(face)
        times.append((time.perf_counter() - t0) * 1000)
        trials.append(Trial(sample.person if is_genuine else None, prediction.person, prediction.distance))

    print(f"Settings: size {args.size}x{args.size}, CLAHE {'on' if use_clahe else 'off'}, LBPH defaults")
    print(f"Training: {len(parts.train)} images of {len(recogniser.people)} people "
          f"({', '.join(recogniser.people)}) in {train_s:.2f} s")
    print(f"Testing:  {len(parts.test_genuine)} enrolled-person images, {len(parts.test_impostor)} impostor images")
    print(f"Recognition time: median {statistics.median(times):.1f} ms per face\n")

    genuine_d = sorted(t.distance for t in trials if t.true_person and t.predicted == t.true_person)
    impostor_d = sorted(t.distance for t in trials if t.true_person is None)
    if genuine_d:
        print(f"Distances, correct person:  min {genuine_d[0]:.1f}  median {statistics.median(genuine_d):.1f}  max {genuine_d[-1]:.1f}")
    if impostor_d:
        print(f"Distances, impostors:       min {impostor_d[0]:.1f}  median {statistics.median(impostor_d):.1f}  max {impostor_d[-1]:.1f}")
    print("(Lower distance = more similar. These are distances, not percentages.)\n")

    steps = int(args.max_threshold // args.step)
    results = sweep(trials, [args.step * i for i in range(1, steps + 1)])
    print("Threshold  Accuracy  Precision  Recall     F1      FAR      FRR    Misid.")
    for r in results:
        print(f"{r.threshold:9.0f}  {pct(r.accuracy)}   {pct(r.precision)}  {pct(r.recall)}  {pct(r.f1)}  "
              f"{pct(r.far)}  {pct(r.frr)}  {pct(r.misid_rate)}")

    best = choose_threshold(results)
    print()
    if best:
        print(f"First estimate: threshold {best.threshold:.0f} gives recall {pct(best.recall).strip()} "
              f"with no false acceptances or misidentifications on this data.")
    else:
        print("No threshold avoids every false acceptance on this data. Capture more or better images.")
    if not parts.test_impostor:
        print("Note: no impostor images, so FAR could not be measured. Capture someone who is not in --train.")

    reports = ROOT / "instance" / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    out = reports / f"spike_{datetime.now():%Y%m%d_%H%M%S}_size{args.size}_{'clahe' if use_clahe else 'noclahe'}.csv"
    with out.open("w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["threshold", "accuracy", "precision", "recall", "f1", "far", "frr", "misid_rate"])
        for r in results:
            writer.writerow([r.threshold, r.accuracy, r.precision, r.recall, r.f1, r.far, r.frr, r.misid_rate])
    print(f"Saved table to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
