"""Login, logout, lockout and role checks (FR1, FR2; plan sections 2.1 and 10.3)."""

from flask import Blueprint

bp = Blueprint("auth", __name__)

from . import routes  # noqa: E402,F401  (registers the routes on bp)
from .decorators import role_required  # noqa: E402,F401
