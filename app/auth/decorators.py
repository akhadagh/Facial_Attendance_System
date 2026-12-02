"""@role_required: every page states which roles may open it."""

from functools import wraps

from flask import abort
from flask_login import current_user, login_required

from ..models import Role


def role_required(*roles: Role):
    """Allow only logged-in users with one of the given roles.

    Not logged in -> sent to the login page. Logged in with the wrong role -> 403 Forbidden.
    """
    if not roles:
        raise ValueError("role_required needs at least one role")

    def decorator(view):
        @wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            if current_user.role not in roles:
                abort(403)
            return view(*args, **kwargs)

        wrapped.allowed_roles = roles  # read by the test that checks every route is protected
        return wrapped

    return decorator
