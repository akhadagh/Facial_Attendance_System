"""Application factory: builds and configures the Flask app."""

import logging
import os
import tempfile
from logging.handlers import RotatingFileHandler
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, render_template
from sqlalchemy import event
from sqlalchemy.engine import Engine

from .config import load_config
from .extensions import csrf, db, login_manager, migrate

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def create_app(env_name: str | None = None) -> Flask:
    """Create the Flask application.

    env_name overrides APP_ENV; tests pass "testing".
    """
    load_dotenv(PROJECT_ROOT / ".env")
    config = load_config(env_name)

    # Tests get their own throw-away folder, so they can never touch real face images or models.
    if getattr(config, "USE_TEMP_INSTANCE", False):
        instance = tempfile.mkdtemp(prefix="ktu-test-instance-")
    else:
        instance = str(PROJECT_ROOT / "instance")
    app = Flask(__name__, instance_path=instance)
    app.config.from_object(config)

    _prepare_private_folders(app)
    _configure_logging(app)

    from . import models  # noqa: F401  (registers every table with SQLAlchemy and migrations)

    db.init_app(app)
    migrate.init_app(app, db, directory=str(PROJECT_ROOT / "migrations"))
    csrf.init_app(app)
    _configure_login(app)

    from .auth import bp as auth_bp
    from .blueprints.academics import bp as academics_bp
    from .blueprints.main import bp as main_bp
    from .blueprints.courses import bp as courses_bp
    from .blueprints.enrolment import bp as enrolment_bp
    from .blueprints.sessions import bp as sessions_bp
    from .blueprints.reports import bp as reports_bp
    from .blueprints.messages import bp as messages_bp
    from .blueprints.audit_log import bp as audit_bp
    from .blueprints.students import bp as students_bp
    from .blueprints.users import bp as users_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(users_bp)
    app.register_blueprint(academics_bp)
    app.register_blueprint(courses_bp)
    app.register_blueprint(students_bp)
    app.register_blueprint(enrolment_bp)
    app.register_blueprint(sessions_bp)
    app.register_blueprint(reports_bp)
    app.register_blueprint(messages_bp)
    app.register_blueprint(audit_bp)

    @app.context_processor
    def inject_academic_year():
        from flask import g
        from flask_login import current_user

        if not current_user.is_authenticated:
            return {}
        if "current_academic_year" not in g:
            from .models import AcademicYear
            g.current_academic_year = db.session.scalar(
                db.select(AcademicYear.name).filter_by(is_current=True)
            )
        return {"current_academic_year": g.current_academic_year}

    @app.errorhandler(400)
    def bad_request(_error):
        # Most often a form sent without its security (CSRF) token, or after it expired.
        return render_template("error.html", code=400,
                               message="The form could not be accepted. Go back, reload the page and try again."), 400

    @app.errorhandler(403)
    def forbidden(_error):
        return render_template("error.html", code=403,
                               message="You do not have permission to open this page."), 403

    @app.errorhandler(404)
    def not_found(_error):
        return render_template("error.html", code=404, message="This page does not exist."), 404

    if not app.testing:
        import time

        from . import schema

        @app.before_request
        def refuse_if_database_is_behind():
            from flask import request

            if request.endpoint in ("static", "main.health"):
                return None
            cache = app.extensions.setdefault("schema_check", {"at": -1e9, "ok": True})
            if time.monotonic() - cache["at"] > 30:  # no restart needed after the upgrade
                try:
                    cache["ok"] = schema.is_current()
                except Exception:  # database down is reported by /health
                    cache["ok"] = True
                cache["at"] = time.monotonic()
            if not cache["ok"]:
                return render_template("error.html", code=503,
                                       message="The database is older than the program. "
                                               "Stop the app and run:  python scripts/db_upgrade.py"), 503

    @app.after_request
    def security_headers(response):
        from flask_login import current_user

        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
            "base-uri 'self'; form-action 'self'; object-src 'none'; frame-ancestors 'none'",
        )
        if current_user.is_authenticated and response.mimetype == "text/html":
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    app.logger.info("App started in %s mode", env_name or os.environ.get("APP_ENV", "development"))
    return app


def _configure_login(app: Flask) -> None:
    from .models import User

    login_manager.init_app(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message = "Please log in to open that page."
    login_manager.login_message_category = "warning"
    login_manager.session_protection = "strong"  # log out if the browser or IP changes mid-session

    @login_manager.user_loader
    def load_user(user_id: str):
        user = db.session.get(User, int(user_id)) if user_id.isdigit() else None
        # A user deactivated while logged in is logged out on their next click.
        return user if user is not None and user.is_active else None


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
