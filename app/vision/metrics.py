"""Recognition metrics, calculated exactly as described in the plan (section 4.5).

Each test face is a Trial: who it really is (None for an impostor, i.e. someone
who was never enrolled), who LBPH said was nearest, and the distance.

For a given threshold, a trial is ACCEPTED when distance <= threshold.

    genuine trial accepted as the right person  -> correct identification (TP)
    genuine trial accepted as the WRONG person  -> misidentification
    genuine trial rejected                      -> false rejection
    impostor trial accepted                     -> false acceptance
    impostor trial rejected                     -> correct rejection

    accuracy     = (TP + correct rejections) / all trials
    precision    = TP / all accepted trials
    recall       = TP / all genuine trials
    F1           = 2 * precision * recall / (precision + recall)
    FAR          = impostor trials accepted / all impostor trials
    FRR          = genuine trials rejected / all genuine trials
    misid. rate  = genuine trials accepted as the wrong person / all genuine trials
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Sequence


@dataclass(frozen=True)
class Trial:
    true_person: str | None   # None = impostor (not enrolled)
    predicted: str | None
    distance: float


@dataclass(frozen=True)
class Result:
    threshold: float
    genuine: int
    impostor: int
    correct: int
    misidentified: int
    false_rejected: int
    false_accepted: int
    correct_rejected: int

    @staticmethod
    def _ratio(top: int, bottom: int) -> float | None:
        return top / bottom if bottom else None

    @property
    def accuracy(self):
        return self._ratio(self.correct + self.correct_rejected, self.genuine + self.impostor)

    @property
    def precision(self):
        return self._ratio(self.correct, self.correct + self.misidentified + self.false_accepted)

    @property
    def recall(self):
        return self._ratio(self.correct, self.genuine)

    @property
    def f1(self):
        p, r = self.precision, self.recall
        if p is None or r is None or p + r == 0:
            return None
        return 2 * p * r / (p + r)

    @property
    def far(self):
        return self._ratio(self.false_accepted, self.impostor)

    @property
    def frr(self):
        return self._ratio(self.false_rejected, self.genuine)

    @property
    def misid_rate(self):
        return self._ratio(self.misidentified, self.genuine)


def evaluate(trials: Iterable[Trial], threshold: float) -> Result:
    counts = dict(genuine=0, impostor=0, correct=0, misidentified=0,
                  false_rejected=0, false_accepted=0, correct_rejected=0)
    for t in trials:
        accepted = t.predicted is not None and t.distance <= threshold
        if t.true_person is None:
            counts["impostor"] += 1
            counts["false_accepted" if accepted else "correct_rejected"] += 1
        else:
            counts["genuine"] += 1
            if not accepted:
                counts["false_rejected"] += 1
            elif t.predicted == t.true_person:
                counts["correct"] += 1
            else:
                counts["misidentified"] += 1
    return Result(threshold=threshold, **counts)


def sweep(trials: Sequence[Trial], thresholds: Iterable[float]) -> list[Result]:
    trials = list(trials)
    return [evaluate(trials, t) for t in thresholds]


def choose_threshold(results: Sequence[Result], max_far: float = 0.0, max_misid: float = 0.0) -> Result | None:
    """Pick the threshold with the best recall whose false acceptances and
    misidentifications stay within the limits (default: none at all).

    Use this on VALIDATION data only; report final numbers on separate TEST data.
    """
    allowed = [
        r for r in results
        if (r.far is None or r.far <= max_far)
        and (r.misid_rate or 0.0) <= max_misid
        and (r.recall or 0.0) > 0  # a threshold that accepts nobody is useless
    ]
    if not allowed:
        return None
    return max(allowed, key=lambda r: ((r.recall or 0.0), -r.threshold))


def pct(value: float | None) -> str:
    return "  n/a " if value is None else f"{value * 100:5.1f}%"
