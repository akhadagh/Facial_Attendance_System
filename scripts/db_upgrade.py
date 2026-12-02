"""Create or update the database tables to the latest version (runs the migrations).

    python scripts/db_upgrade.py            # the real database, ktu_attendance
    python scripts/db_upgrade.py --status   # only show which version the database is at

Connects as ktu_admin, because creating tables needs more rights than the app has.
The ktu_admin password is typed here and never saved in .env.
After it finishes, run:  sudo mysql < scripts/grant_app_privileges.sql
"""

import argparse
import getpass
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--status", action="store_true", help="show the current version and stop")
    args = parser.parse_args()

    load_dotenv(ROOT / ".env")
    os.environ["DB_USER"] = os.environ.get("DB_ADMIN_USER", "ktu_admin")
    os.environ["DB_PASSWORD"] = getpass.getpass(f"Password for MySQL user {os.environ['DB_USER']}: ")

    from flask_migrate import current, upgrade

    from app import create_app

    app = create_app()
    with app.app_context():
        try:
            if args.status:
                current()
            else:
                upgrade()
                print("Database is up to date. Now run:  sudo mysql < scripts/grant_app_privileges.sql")
        except Exception as exc:  # noqa: BLE001
            print(f"FAIL: {type(exc).__name__}: {str(exc).splitlines()[0][:200]}")
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
