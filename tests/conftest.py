"""Shared test setup.

By default the database tests run on a fast in-memory SQLite database.
Set TEST_DATABASE_URL (in .env or the shell) to the MySQL test database to run the SAME
tests on MySQL, building the tables with the real migrations (see docs/database.md):

    TEST_DATABASE_URL=mysql+pymysql://ktu_test:PASSWORD@127.0.0.1/ktu_attendance_test python -m pytest
"""

import os
import shutil
from pathlib import Path

import pytest
from dotenv import load_dotenv
from sqlalchemy import text

from app import create_app
from app.extensions import db

load_dotenv(Path(__file__).resolve().parent.parent / ".env")  # TEST_DATABASE_URL may be set there
USING_MYSQL = os.environ.get("TEST_DATABASE_URL", "").startswith("mysql")
_schema_ready = False


def _build_mysql_schema(app) -> None:
    """Drop everything in the TEST database and rebuild it from the migrations, once per run."""
    global _schema_ready
    if _schema_ready:
        return
    from flask_migrate import upgrade

    with db.engine.begin() as conn:
        if conn.execute(text("SELECT DATABASE()")).scalar() != "ktu_attendance_test":
            raise RuntimeError("TEST_DATABASE_URL must point at ktu_attendance_test, never the real database")
        conn.execute(text("SET FOREIGN_KEY_CHECKS=0"))
        for (table,) in conn.execute(text("SHOW TABLES")).all():
            conn.execute(text(f"DROP TABLE `{table}`"))
        conn.execute(text("SET FOREIGN_KEY_CHECKS=1"))
    upgrade()
    _schema_ready = True


def _empty_mysql_tables() -> None:
    db.session.rollback()
    with db.engine.begin() as conn:
        conn.execute(text("SET FOREIGN_KEY_CHECKS=0"))
        for table in db.metadata.sorted_tables:
            conn.execute(text(f"DELETE FROM `{table.name}`"))
        conn.execute(text("SET FOREIGN_KEY_CHECKS=1"))


@pytest.fixture
def app():
    app = create_app("testing")
    with app.app_context():
        if USING_MYSQL:
            _build_mysql_schema(app)
        else:
            db.create_all()
            from flask_migrate import stamp
            stamp()  # /health compares the database revision with the code's newest migration
        yield app
        db.session.rollback()
        if USING_MYSQL:
            _empty_mysql_tables()
        db.session.remove()
        db.engine.dispose()
    worker = app.extensions.get("camera_worker")
    if worker is not None:
        worker.stop()
    shutil.rmtree(app.instance_path, ignore_errors=True)


@pytest.fixture
def client(app):
    return app.test_client()
