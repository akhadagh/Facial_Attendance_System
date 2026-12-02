"""Application settings.

Secrets (passwords, keys) come only from environment variables, which are
loaded from the private `.env` file. Nothing secret is written in this file.
"""

import os
from urllib.parse import quote_plus

PLACEHOLDER_SECRETS = {"", "change-me", "dev", "secret"}


def _int(name: str, default: int) -> int:
    """Read a whole-number setting, failing clearly if it is not a number."""
    raw = os.environ.get(name, str(default)).strip()
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"Setting {name} must be a whole number, got {raw!r}") from exc


def mysql_url() -> str:
    """Build the SQLAlchemy URL for MySQL from separate DB_* settings."""
    user = quote_plus(os.environ.get("DB_USER", "ktu_app"))
    password = quote_plus(os.environ.get("DB_PASSWORD", ""))
    host = os.environ.get("DB_HOST", "127.0.0.1")
    port = _int("DB_PORT", 3306)
    name = os.environ.get("DB_NAME", "ktu_attendance")
    return f"mysql+pymysql://{user}:{password}@{host}:{port}/{name}?charset=utf8mb4"


class BaseConfig:
    """Settings shared by every environment."""

    def __init__(self) -> None:
        self.SECRET_KEY = os.environ.get("SECRET_KEY", "")
        self.SQLALCHEMY_DATABASE_URI = mysql_url()
        self.SQLALCHEMY_TRACK_MODIFICATIONS = False
        # Reconnect cleanly if MySQL dropped an idle connection.
        self.SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True, "pool_recycle": 1800}

        # Session cookie protection (section 10.3 of the plan).
        self.SESSION_COOKIE_HTTPONLY = True
        self.SESSION_COOKIE_SAMESITE = "Lax"
        self.PERMANENT_SESSION_LIFETIME = 30 * 60  # 30 minutes idle timeout

        self.CAMERA_SOURCE = os.environ.get("CAMERA_SOURCE", "0")

        # Attendance rules: proposed defaults, approved 2 Dec 2026.
        self.ROUND_INTERVAL_MINUTES = _int("ROUND_INTERVAL_MINUTES", 5)
        self.ROUND_DURATION_SECONDS = _int("ROUND_DURATION_SECONDS", 60)
        self.GRACE_PERIOD_MINUTES = _int("GRACE_PERIOD_MINUTES", 10)
        self.LATE_LIMIT_MINUTES = _int("LATE_LIMIT_MINUTES", 30)
        self.PRESENT_COVERAGE_PERCENT = _int("PRESENT_COVERAGE_PERCENT", 60)
        self.REVIEW_COVERAGE_PERCENT = _int("REVIEW_COVERAGE_PERCENT", 20)

    def validate(self) -> None:
        """Refuse to run with settings that would be unsafe or contradictory."""
        if not 0 < self.GRACE_PERIOD_MINUTES < self.LATE_LIMIT_MINUTES:
            raise ValueError("GRACE_PERIOD_MINUTES must be above 0 and below LATE_LIMIT_MINUTES")
        if not 0 <= self.REVIEW_COVERAGE_PERCENT < self.PRESENT_COVERAGE_PERCENT <= 100:
            raise ValueError("Coverage settings must satisfy 0 <= REVIEW < PRESENT <= 100")
        if self.ROUND_DURATION_SECONDS >= self.ROUND_INTERVAL_MINUTES * 60:
            raise ValueError("A verification round must be shorter than the interval between rounds")


class DevelopmentConfig(BaseConfig):
    DEBUG = False  # The debugger is never switched on automatically.

    def validate(self) -> None:
        super().validate()
        if self.SECRET_KEY in PLACEHOLDER_SECRETS:
            raise ValueError("SECRET_KEY is missing or still a placeholder. Set a real one in .env")


class ProductionConfig(DevelopmentConfig):
    def __init__(self) -> None:
        super().__init__()
        # Only send cookies over HTTPS once HTTPS is set up.
        self.SESSION_COOKIE_SECURE = os.environ.get("HTTPS_ENABLED", "0") == "1"


class TestingConfig(BaseConfig):
    TESTING = True

    def __init__(self) -> None:
        super().__init__()
        self.SECRET_KEY = "testing-only-key"
        # TEST_DATABASE_URL points at the separate MySQL test database (ktu_attendance_test),
        # so constraints are tested on real MySQL. Without it, a fast in-memory SQLite is used.
        self.SQLALCHEMY_DATABASE_URI = os.environ.get("TEST_DATABASE_URL") or "sqlite:///:memory:"
        self.SQLALCHEMY_ENGINE_OPTIONS = {}
        self.WTF_CSRF_ENABLED = False


CONFIGS = {
    "development": DevelopmentConfig,
    "production": ProductionConfig,
    "testing": TestingConfig,
}


def load_config(env_name: str | None = None) -> BaseConfig:
    """Return a validated settings object for the given environment."""
    name = (env_name or os.environ.get("APP_ENV", "development")).lower()
    if name not in CONFIGS:
        raise ValueError(f"APP_ENV must be one of {sorted(CONFIGS)}, got {name!r}")
    config = CONFIGS[name]()
    config.validate()
    return config
