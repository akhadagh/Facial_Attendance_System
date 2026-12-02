"""Create the first administrator account.

    python scripts/create_admin.py

Asks for the email, full name and password (typed twice, not shown).
The password is stored only as a scrypt hash.
"""

import getpass
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import create_app, validation  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import Role, User, audit  # noqa: E402
from app.models.people import MIN_PASSWORD_LENGTH  # noqa: E402


def ask(prompt: str, check):
    while True:
        try:
            return check(input(prompt))
        except ValueError as exc:
            print(f"  {exc}")


def main() -> int:
    app = create_app()
    with app.app_context():
        email = ask("Admin email: ", lambda v: validation.email(v, required=True))
        if db.session.scalar(db.select(User).filter_by(email=email)):
            print("An account with that email already exists. Nothing was changed.")
            return 1
        name = ask("Full name: ", validation.full_name)
        while True:
            password = getpass.getpass(f"Password (at least {MIN_PASSWORD_LENGTH} characters): ")
            if len(password) < MIN_PASSWORD_LENGTH:
                print("  Too short.")
                continue
            if getpass.getpass("Type it again: ") != password:
                print("  The two passwords do not match.")
                continue
            break
        user = User(email=email, full_name=name, role=Role.ADMIN, is_active=True)
        user.set_password(password)
        db.session.add(user)
        db.session.flush()
        audit("user.created", user_id=user.id, entity="user", entity_id=user.id,
              details={"role": "admin", "via": "create_admin.py"})
        db.session.commit()
        print(f"Admin account created for {email}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
