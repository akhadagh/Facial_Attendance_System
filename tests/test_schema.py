"""The schema guard compares the database revision with the code's newest migration."""

import shutil

from flask_migrate import upgrade

from app import create_app, schema
from app.extensions import db


def test_schema_state_is_current_after_migration_on_temporary_sqlite(tmp_path, monkeypatch):
    monkeypatch.setenv("TEST_DATABASE_URL", f"sqlite:///{tmp_path / 'schema.db'}")
    app = create_app("testing")
    try:
        with app.app_context():
            upgrade()
            current, head = schema.schema_state()
            assert current is not None and current == head
            assert schema.is_current()
    finally:
        with app.app_context():
            db.session.remove()
            db.engine.dispose()
        shutil.rmtree(app.instance_path, ignore_errors=True)
