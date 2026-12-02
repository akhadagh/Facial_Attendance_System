"""The attendance scoring rules (plan section 5.3). Pure functions: no Flask, no database.

Every student ends as PRESENT, LATE or ABSENT. Anything unclear becomes NEEDS REVIEW,
for the lecturer to decide, instead of being guessed.

Arrival time = first confirmed sighting.
Coverage     = valid rounds the student was seen in / valid rounds held after they arrived.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from datetime import datetime

from ..models.base import AttendanceStatus


@dataclass(frozen=True)
class Rules:
    grace_minutes: int = 10
    late_limit_minutes: int = 30
    present_coverage: int = 60      # percent
    review_coverage: int = 20       # percent
    last_rounds: int = 2            # must be seen in one of the last N valid rounds
    round_interval_minutes: int = 5
    round_duration_seconds: int = 60
    degraded_ratio: int = 30        # percent of checked-in students a round must see
    threshold: float | None = None  # LBPH distance limit used in this session

    def as_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Rules":
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})

    @classmethod
    def from_config(cls, config) -> "Rules":
        return cls(grace_minutes=config["GRACE_PERIOD_MINUTES"], late_limit_minutes=config["LATE_LIMIT_MINUTES"],
                   present_coverage=config["PRESENT_COVERAGE_PERCENT"],
                   review_coverage=config["REVIEW_COVERAGE_PERCENT"],
                   round_interval_minutes=config["ROUND_INTERVAL_MINUTES"],
                   round_duration_seconds=config["ROUND_DURATION_SECONDS"],
                   threshold=config.get("RECOGNITION_THRESHOLD"))


@dataclass(frozen=True)
class RoundInfo:
    round_no: int
    ended_at: datetime


@dataclass(frozen=True)
class Outcome:
    status: AttendanceStatus
    minutes_late: int | None
    rounds_seen: int
    rounds_eligible: int
    left_early: bool = False
    reason: str | None = None


def minutes_late(arrival: datetime, scheduled_start: datetime) -> int:
    """Whole minutes after the scheduled start (0 if on time or early)."""
    seconds = (arrival - scheduled_start).total_seconds()
    return max(0, math.floor(seconds / 60))


def score(arrival: datetime | None, seen_rounds: set[int], valid_rounds: list[RoundInfo],
          scheduled_start: datetime, rules: Rules) -> Outcome:
    """Decide one student's result. `valid_rounds` must be in order and contain only valid rounds."""
    if arrival is None:
        return Outcome(AttendanceStatus.ABSENT, None, 0, len(valid_rounds), reason="Never recognised")

    late = minutes_late(arrival, scheduled_start)
    eligible = [r for r in valid_rounds if r.ended_at >= arrival]   # rounds held after they arrived
    seen = [r for r in eligible if r.round_no in seen_rounds]
    n_eligible, n_seen = len(eligible), len(seen)

    def review(reason: str, left_early: bool = False) -> Outcome:
        return Outcome(AttendanceStatus.REVIEW, late, n_seen, n_eligible, left_early, reason)

    if late > rules.late_limit_minutes:
        return review(f"Arrived {late} minutes late (more than {rules.late_limit_minutes})")
    if n_eligible == 0:
        return review("No valid verification rounds after arrival (camera problem?)")

    coverage = 100 * n_seen / n_eligible
    if coverage < rules.review_coverage:
        return review(f"Seen in only {n_seen} of {n_eligible} rounds")
    if coverage < rules.present_coverage:
        return review(f"Seen in {n_seen} of {n_eligible} rounds (below {rules.present_coverage}%)")
    last = {r.round_no for r in eligible[-rules.last_rounds:]}
    if not last & seen_rounds:
        return review("Not seen in the last rounds: left early?", left_early=True)

    if late > rules.grace_minutes:
        return Outcome(AttendanceStatus.LATE, late, n_seen, n_eligible)
    return Outcome(AttendanceStatus.PRESENT, late, n_seen, n_eligible)
