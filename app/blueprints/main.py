"""Home page and health check."""

from flask import Blueprint, current_app, jsonify, render_template
from sqlalchemy import text

from ..extensions import db

bp = Blueprint("main", __name__)


@bp.get("/")
def index():
    return render_template("index.html")


@bp.get("/health")
def health():
    """Report whether the app can reach its database. Used by the setup checks."""
    try:
        db.session.execute(text("SELECT 1"))
        database = "ok"
        status = 200
    except Exception:  # noqa: BLE001 - any failure means "not reachable"
        current_app.logger.exception("Health check: database not reachable")
        database = "unreachable"
        status = 503
    return jsonify(app="ok", database=database), status
