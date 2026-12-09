"""Is the database up to date with the code?"""

from pathlib import Path

from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory

from .extensions import db

MIGRATIONS = Path(__file__).resolve().parent.parent / "migrations"


def schema_state() -> tuple[str | None, str | None]:
    """(revision in the database, newest revision in the code)."""
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS))
    head = ScriptDirectory.from_config(cfg).get_current_head()
    with db.engine.connect() as conn:
        current = MigrationContext.configure(conn).get_current_revision()
    return current, head


def is_current() -> bool:
    current, head = schema_state()
    return current == head
