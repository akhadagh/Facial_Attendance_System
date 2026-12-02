import pytest

from app.vision.metrics import Trial, choose_threshold, evaluate, sweep

# Six genuine faces and four impostor faces with hand-checked outcomes at threshold 50.
TRIALS = [
    Trial("p01", "p01", 30),   # correct
    Trial("p01", "p01", 45),   # correct
    Trial("p02", "p02", 40),   # correct
    Trial("p02", "p01", 48),   # accepted as wrong person -> misidentified
    Trial("p03", "p03", 70),   # rejected -> false rejection
    Trial("p03", "p03", 55),   # rejected -> false rejection
    Trial(None, "p01", 49),    # impostor accepted -> false acceptance
    Trial(None, "p02", 80),    # impostor rejected
    Trial(None, "p03", 90),    # impostor rejected
    Trial(None, "p01", 100),   # impostor rejected
]


def test_counts_at_threshold_50():
    r = evaluate(TRIALS, 50)
    assert (r.genuine, r.impostor) == (6, 4)
    assert (r.correct, r.misidentified, r.false_rejected) == (3, 1, 2)
    assert (r.false_accepted, r.correct_rejected) == (1, 3)


def test_formulas_at_threshold_50():
    r = evaluate(TRIALS, 50)
    assert r.accuracy == pytest.approx(6 / 10)          # 3 correct + 3 correct rejections
    assert r.precision == pytest.approx(3 / 5)          # 5 accepted, 3 right
    assert r.recall == pytest.approx(3 / 6)
    assert r.f1 == pytest.approx(2 * 0.6 * 0.5 / 1.1)
    assert r.far == pytest.approx(1 / 4)
    assert r.frr == pytest.approx(2 / 6)
    assert r.misid_rate == pytest.approx(1 / 6)


def test_threshold_is_inclusive():
    assert evaluate([Trial("p01", "p01", 50)], 50).correct == 1


def test_missing_categories_give_none_not_zero():
    r = evaluate([Trial("p01", "p01", 10)], 50)
    assert r.far is None and r.recall == 1.0


def test_choose_threshold_prefers_best_recall_without_false_acceptance():
    results = sweep(TRIALS, [35, 46, 47, 50, 60])
    best = choose_threshold(results)
    # 50 and 60 admit the impostor at 49 or the wrong person at 48; 46 keeps both out.
    assert best.threshold == 46
    assert best.far == 0 and best.misid_rate == 0 and best.recall == pytest.approx(3 / 6)


def test_choose_threshold_returns_none_when_impossible():
    trials = [Trial("p01", "p01", 60), Trial(None, "p01", 10)]
    assert choose_threshold(sweep(trials, [20, 70])) is None


def test_choose_threshold_ignores_thresholds_that_accept_nobody():
    trials = [Trial("p01", "p01", 80), Trial(None, "p02", 85)]
    assert choose_threshold(sweep(trials, [10, 20])) is None
