import pytest

from app.config import load_config, mysql_url


def test_development_refuses_placeholder_secret(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "change-me")
    with pytest.raises(ValueError, match="SECRET_KEY"):
        load_config("development")


def test_development_accepts_real_secret(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "a" * 64)
    config = load_config("development")
    assert config.SESSION_COOKIE_HTTPONLY is True
    assert config.PERMANENT_SESSION_LIFETIME == 1800


def test_unknown_environment_rejected():
    with pytest.raises(ValueError, match="APP_ENV"):
        load_config("staging")


def test_non_numeric_setting_rejected(monkeypatch):
    monkeypatch.setenv("GRACE_PERIOD_MINUTES", "ten")
    with pytest.raises(ValueError, match="whole number"):
        load_config("testing")


@pytest.mark.parametrize(
    "name,value",
    [
        ("GRACE_PERIOD_MINUTES", "40"),       # grace must be shorter than the late limit
        ("PRESENT_COVERAGE_PERCENT", "10"),   # present threshold must be above review threshold
        ("ROUND_DURATION_SECONDS", "600"),    # a round must be shorter than the interval
    ],
)
def test_contradictory_rules_rejected(monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError):
        load_config("testing")


def test_default_attendance_rules_match_approved_plan(monkeypatch):
    for name in ("ROUND_INTERVAL_MINUTES", "GRACE_PERIOD_MINUTES", "LATE_LIMIT_MINUTES",
                 "PRESENT_COVERAGE_PERCENT", "REVIEW_COVERAGE_PERCENT", "ROUND_DURATION_SECONDS"):
        monkeypatch.delenv(name, raising=False)
    config = load_config("testing")
    assert (config.ROUND_INTERVAL_MINUTES, config.ROUND_DURATION_SECONDS) == (5, 60)
    assert (config.GRACE_PERIOD_MINUTES, config.LATE_LIMIT_MINUTES) == (10, 30)
    assert (config.PRESENT_COVERAGE_PERCENT, config.REVIEW_COVERAGE_PERCENT) == (60, 20)


def test_mysql_url_escapes_special_characters_in_password(monkeypatch):
    monkeypatch.setenv("DB_PASSWORD", "p@ss:w/rd")
    assert "p%40ss%3Aw%2Frd@" in mysql_url()
