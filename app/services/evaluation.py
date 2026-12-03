"""The final measurement (plan 4.5): the active model, at its chosen threshold, on the TEST images.

Test images are captured on a separate day and never used to train or to choose the threshold, so
these are the honest numbers for the report. Run it once, after the threshold is fixed:

    python scripts/evaluate_model.py --lighting "classroom, daylight" --distance "2 to 4 m"
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from flask import current_app

from ..models import RecognitionModel, SampleSplit
from ..vision.metrics import Result, evaluate, pct
from . import ServiceError, training
from .calibration import TrialSet, collect_trials, effective_threshold


@dataclass
class Evaluation:
    model: RecognitionModel
    threshold: float
    threshold_source: str
    found: TrialSet
    result: Result

    @property
    def ms_per_face(self) -> float | None:
        return statistics.mean(self.found.seconds) * 1000 if self.found.seconds else None


def run(model: RecognitionModel | None = None) -> Evaluation:
    model = model or training.active_model()
    if model is None or not training.model_file_exists(model):
        raise ServiceError("There is no active model to evaluate.")
    threshold, source = effective_threshold(model)
    if threshold is None:
        raise ServiceError("Choose the threshold first (Model page > Choose threshold).")
    found = collect_trials(model, SampleSplit.TEST)
    if not found.trials:
        raise ServiceError("There are no Test images. Capture them with the purpose 'Test', on another day.")
    return Evaluation(model, threshold, source, found, evaluate(found.trials, threshold))


def report_markdown(ev: Evaluation, *, lighting: str, distance: str, camera: str, notes: str = "") -> str:
    r = ev.result
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    rows = [("Accuracy", r.accuracy), ("Precision", r.precision), ("Recall (correctly recognised)", r.recall),
            ("F1 score", r.f1), ("False acceptance rate (FAR)", r.far), ("False rejection rate (FRR)", r.frr),
            ("Misidentification rate", r.misid_rate)]
    lines = [
        "# Recognition evaluation on the Test images", "",
        f"- Measured: {now}",
        f"- Model version: {ev.model.version} (trained {ev.model.trained_at:%Y-%m-%d}, "
        f"{ev.model.student_count} students, {ev.model.sample_count} enrolment images)",
        f"- Threshold: {ev.threshold:.1f} (from {ev.threshold_source})",
        f"- Camera: {camera}", f"- Lighting: {lighting}", f"- Distance: {distance}",
        f"- Test images: {r.genuine} of {ev.found.genuine_people} enrolled people (genuine), "
        f"{r.impostor} of {ev.found.impostor_people} people not enrolled (impostor)"
        + (f"; {ev.found.unreadable} unreadable files skipped" if ev.found.unreadable else ""),
        "", "| Metric | Value |", "| --- | --- |",
        *[f"| {name} | {pct(value).strip()} |" for name, value in rows], "",
        "| Count | Value |", "| --- | --- |",
        f"| Correct identifications | {r.correct} |", f"| Misidentified | {r.misidentified} |",
        f"| Falsely rejected | {r.false_rejected} |", f"| Strangers falsely accepted | {r.false_accepted} |",
        f"| Strangers correctly rejected | {r.correct_rejected} |", "",
        f"Recognition time per face (preprocessing excluded, LBPH predict only): "
        f"{ev.ms_per_face:.1f} ms on this computer." if ev.ms_per_face is not None else "",
        "", "Formulas: app/vision/metrics.py. These figures come from Test images only; Validation images were "
        "used to choose the threshold and are not reported here.",
    ]
    if r.impostor == 0:
        lines += ["", "**Warning:** no impostor images, so FAR could not be measured."]
    if notes:
        lines += ["", f"Notes: {notes}"]
    return "\n".join(lines) + "\n"


def save_report(text: str) -> Path:
    folder = Path(current_app.instance_path) / "reports"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"evaluation-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}.md"
    path.write_text(text, encoding="utf-8")
    return path
