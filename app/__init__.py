"""Application factory: builds and configures the Flask app."""

import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask
from sqlalchemy import event
from sqlalchemy.engine import Engine

from .config import load_config
from .extensions import csrf, db, migrate

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def create_app(env_name: str | None = None) -> Flask:
    """Create the Flask application.

    env_name overrides APP_ENV; tests pass "testing".
    """
    load_dotenv(PROJECT_ROOT / ".env")
    config = load_config(env_name)

    app = Flask(__name__, instance_path=str(PROJECT_ROOT / "instance"))
    app.config.from_object(config)

    _prepare_private_folders(app)
    _configure_logging(app)

    from . import models  # noqa: F401  (registers every table with SQLAlchemy and migrations)

    db.init_app(app)
    migrate.init_app(app, db, directory=str(PROJECT_ROOT / "migrations"))
    csrf.init_app(app)
    # The login manager is attached in Stage 4, together with the users table.

    from .blueprints.main import bp as main_bp

    app.register_blueprint(main_bp)

    @app.after_request
    def security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'",
        )
        return response

    app.logger.info("App started in %s mode", env_name or os.environ.get("APP_ENV", "development"))
    return app


def _prepare_private_folders(app: Flask) -> None:
    """Create the private instance/ folders, readable only by this Linux user."""
    root = Path(app.instance_path)
    for sub in ("", "face_data", "models", "logs", "backups"):
        folder = root / sub
        folder.mkdir(parents=True, exist_ok=True)
        try:
            folder.chmod(0o700)
        except PermissionError:
            app.logger.warning("Could not restrict permissions on %s", folder)


def _configure_logging(app: Flask) -> None:
    """Rotating log file: 10 files of 5 MB. Never log passwords or images."""
    if app.testing:
        return
    handler = RotatingFileHandler(
        Path(app.instance_path) / "logs" / "app.log", maxBytes=5 * 1024 * 1024, backupCount=10
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    handler.setLevel(logging.INFO)
    app.logger.addHandler(handler)
    app.logger.setLevel(logging.INFO)


@event.listens_for(Engine, "connect")
def _sqlite_foreign_keys(dbapi_connection, _record):
    """SQLite (used only in quick tests) ignores foreign keys unless asked. MySQL always enforces them."""
    if dbapi_connection.__class__.__module__.startswith("sqlite3"):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()
