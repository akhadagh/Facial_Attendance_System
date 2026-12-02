"""Login rules, kept apart from the web pages so they are easy to test and explain.

FR1: wrong password 5 times -> account locked for 15 minutes. Inactive accounts cannot log in.
The same message is shown for "no such email" and "wrong password", so the login page
does not reveal which emails have accounts.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from werkzeug.security import check_password_hash, generate_password_hash

from ..extensions import db
from ..models import User, audit, utcnow

MAX_FAILED_LOGINS = 5
LOCK_MINUTES = 15
BAD_CREDENTIALS = "Email or password is incorrect."

# Checked when the email is unknown, so a wrong email takes as long as a wrong password.
_DUMMY_HASH = generate_password_hash("not-a-real-password")


@dataclass
class LoginResult:
    user: User | None
    error: str | None = None


def attempt_login(email: str, password: str, ip_address: str | None) -> LoginResult:
    """Check an email and password, update the counters, write an audit row and commit."""
    now = utcnow()
    user = db.session.scalar(db.select(User).filter_by(email=email))

    if user is None:
        check_password_hash(_DUMMY_HASH, password)
        audit("login.failed", details={"reason": "unknown_email"}, ip_address=ip_address)
        db.session.commit()
        return LoginResult(None, BAD_CREDENTIALS)

    if user.is_locked(now):
        minutes = max(1, int((user.locked_until - now).total_seconds() // 60) + 1)
        audit("login.blocked", user_id=user.id, details={"reason": "locked"}, ip_address=ip_address)
        db.session.commit()
        return LoginResult(None, f"This account is locked after too many failed attempts. "
                                 f"Try again in {minutes} minute{'s' if minutes != 1 else ''}.")

    if not user.check_password(password):
        user.failed_logins += 1
        details = {"reason": "wrong_password", "failed_logins": user.failed_logins}
        if user.failed_logins >= MAX_FAILED_LOGINS:
            user.locked_until = now + timedelta(minutes=LOCK_MINUTES)
            user.failed_logins = 0
            details["locked_minutes"] = LOCK_MINUTES
            audit("login.locked", user_id=user.id, details=details, ip_address=ip_address)
            db.session.commit()
            return LoginResult(None, f"Too many failed attempts. This account is locked for "
                                     f"{LOCK_MINUTES} minutes.")
        audit("login.failed", user_id=user.id, details=details, ip_address=ip_address)
        db.session.commit()
        return LoginResult(None, BAD_CREDENTIALS)

    if not user.is_active:
        audit("login.blocked", user_id=user.id, details={"reason": "inactive"}, ip_address=ip_address)
        db.session.commit()
        return LoginResult(None, "This account has been deactivated. Ask an administrator.")

    user.failed_logins = 0
    user.locked_until = None
    user.last_login_at = now
    audit("login.success", user_id=user.id, ip_address=ip_address)
    db.session.commit()
    return LoginResult(user)
