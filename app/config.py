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
        self.MAX_CONTENT_LENGTH = 2 * 1024 * 1024  # refuse oversized uploads before they reach a view

        self.CAMERA_SOURCE = os.environ.get("CAMERA_SOURCE", "0")

        # Haar detection settings (the wall camera sees smaller faces than the laptop webcam).
        self.DETECT_MIN_FACE_PX = _int("DETECT_MIN_FACE_PX", 60)              # 20 to 400
        self.DETECT_MIN_NEIGHBORS = _int("DETECT_MIN_NEIGHBORS", 5)           # 1 to 15
        self.DETECT_SCALE_FACTOR = float(os.environ.get("DETECT_SCALE_FACTOR", "1.1"))  # 1.02 to 1.5
        self.DETECT_WIDTH = _int("DETECT_WIDTH", 0)                            # 0 = off; 0 or 320 to 3840

        # Face enrolment and training (plan section 4).
        self.ENROLMENT_IMAGES = _int("ENROLMENT_IMAGES", 15)          # images kept per capture
        self.MIN_TRAINING_IMAGES = _int("MIN_TRAINING_IMAGES", 10)    # per student, to be included in a model
        self.ENROLMENT_MIN_FACE_PX = _int("ENROLMENT_MIN_FACE_PX", 120)  # close-up enrolment images
        self.EVAL_MIN_FACE_PX = _int("EVAL_MIN_FACE_PX", 120)            # lower (for example 70) for seat distance
        # LBPH distance limit. Leave empty until it is chosen from validation data (docs/experiments.md);
        # until then a model can be trained, but recognition will refuse to accept anyone.
        raw_threshold = os.environ.get("RECOGNITION_THRESHOLD", "").strip()
        try:
            self.RECOGNITION_THRESHOLD = float(raw_threshold) if raw_threshold else None
        except ValueError as exc:
            raise ValueError(f"RECOGNITION_THRESHOLD must be a number, got {raw_threshold!r}") from exc

        # Attendance rules: proposed defaults, approved 2 Dec 2026.
        self.ROUND_INTERVAL_MINUTES = _int("ROUND_INTERVAL_MINUTES", 5)
        self.ROUND_DURATION_SECONDS = _int("ROUND_DURATION_SECONDS", 60)
        self.GRACE_PERIOD_MINUTES = _int("GRACE_PERIOD_MINUTES", 10)
        self.LATE_LIMIT_MINUTES = _int("LATE_LIMIT_MINUTES", 30)
        self.PRESENT_COVERAGE_PERCENT = _int("PRESENT_COVERAGE_PERCENT", 60)
        self.REVIEW_COVERAGE_PERCENT = _int("REVIEW_COVERAGE_PERCENT", 20)

        # Messages (plan section 7). A provider left empty means "off": messages wait in the outbox.
        # "file" writes them to instance/logs/outbox.log instead of sending (for practice, no credits).
        self.SMS_PROVIDER = os.environ.get("SMS_PROVIDER", "").strip().lower()
        self.SMS_API_KEY = os.environ.get("SMS_API_KEY", "")
        self.SMS_SENDER_ID = os.environ.get("SMS_SENDER_ID", "KTU-ATTEND").strip()
        self.EMAIL_PROVIDER = os.environ.get("EMAIL_PROVIDER", "").strip().lower()
        self.SMTP_HOST = os.environ.get("SMTP_HOST", "").strip()
        self.SMTP_PORT = _int("SMTP_PORT", 587)
        self.SMTP_SECURITY = os.environ.get("SMTP_SECURITY", "starttls").strip().lower()
        self.SMTP_USERNAME = os.environ.get("SMTP_USERNAME", "").strip()
        self.SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "")
        self.MAIL_FROM = os.environ.get("MAIL_FROM", "").strip() or self.SMTP_USERNAME
        self.NOTIFY_INTERVAL_SECONDS = _int("NOTIFY_INTERVAL_SECONDS", 30)

    def validate(self) -> None:
        """Refuse to run with settings that would be unsafe or contradictory."""
        if not 0 < self.GRACE_PERIOD_MINUTES < self.LATE_LIMIT_MINUTES:
            raise ValueError("GRACE_PERIOD_MINUTES must be above 0 and below LATE_LIMIT_MINUTES")
        if not 0 <= self.REVIEW_COVERAGE_PERCENT < self.PRESENT_COVERAGE_PERCENT <= 100:
            raise ValueError("Coverage settings must satisfy 0 <= REVIEW < PRESENT <= 100")
        if not 5 <= self.ENROLMENT_IMAGES <= 30:
            raise ValueError("ENROLMENT_IMAGES must be between 5 and 30")
        if not 1 <= self.MIN_TRAINING_IMAGES <= 30:
            raise ValueError("MIN_TRAINING_IMAGES must be between 1 and 30")
        if not 20 <= self.ENROLMENT_MIN_FACE_PX <= 400:
            raise ValueError("ENROLMENT_MIN_FACE_PX must be between 20 and 400")
        if not 20 <= self.EVAL_MIN_FACE_PX <= 400:
            raise ValueError("EVAL_MIN_FACE_PX must be between 20 and 400")
        if not 20 <= self.DETECT_MIN_FACE_PX <= 400:
            raise ValueError("DETECT_MIN_FACE_PX must be between 20 and 400")
        if not 1 <= self.DETECT_MIN_NEIGHBORS <= 15:
            raise ValueError("DETECT_MIN_NEIGHBORS must be between 1 and 15")
        if not 1.02 <= self.DETECT_SCALE_FACTOR <= 1.5:
            raise ValueError("DETECT_SCALE_FACTOR must be between 1.02 and 1.5")
        if self.DETECT_WIDTH != 0 and not 320 <= self.DETECT_WIDTH <= 3840:
            raise ValueError("DETECT_WIDTH must be 0 (off) or between 320 and 3840")
        if self.DETECT_MIN_FACE_PX > self.EVAL_MIN_FACE_PX:
            raise ValueError("DETECT_MIN_FACE_PX cannot be larger than EVAL_MIN_FACE_PX")
        if self.SMS_PROVIDER not in ("", "file", "arkesel"):
            raise ValueError("SMS_PROVIDER must be empty, file or arkesel")
        if self.EMAIL_PROVIDER not in ("", "file", "smtp"):
            raise ValueError("EMAIL_PROVIDER must be empty, file or smtp")
        if self.SMS_PROVIDER == "arkesel" and (not self.SMS_API_KEY or not 1 <= len(self.SMS_SENDER_ID) <= 11):
            raise ValueError("Arkesel needs SMS_API_KEY and an SMS_SENDER_ID of 1 to 11 characters")
        if self.EMAIL_PROVIDER == "smtp" and not (self.SMTP_HOST and self.MAIL_FROM):
            raise ValueError("EMAIL_PROVIDER=smtp needs SMTP_HOST and MAIL_FROM (or SMTP_USERNAME)")
        if self.SMTP_SECURITY not in ("starttls", "ssl", "none"):
            raise ValueError("SMTP_SECURITY must be starttls, ssl or none")
        if self.NOTIFY_INTERVAL_SECONDS < 5:
            raise ValueError("NOTIFY_INTERVAL_SECONDS must be at least 5")
        if self.RECOGNITION_THRESHOLD is not None and self.RECOGNITION_THRESHOLD <= 0:
            raise ValueError("RECOGNITION_THRESHOLD must be above 0")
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
        # create_app gives each test app a fresh temporary instance folder, so tests never
        # touch instance/ (real face images and models).
        self.USE_TEMP_INSTANCE = True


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
