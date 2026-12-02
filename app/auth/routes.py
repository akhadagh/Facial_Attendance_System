"""Login, logout and change-own-password pages."""

from urllib.parse import urlsplit

from flask import flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user

from .. import validation
from ..extensions import db
from ..models import audit
from . import bp
from .forms import ChangePasswordForm, LoginForm
from .service import attempt_login


def _safe_next(target: str | None) -> str | None:
    """Only follow ?next= links inside this site, so the login page cannot send people elsewhere."""
    if not target:
        return None
    parts = urlsplit(target)
    if parts.scheme or parts.netloc or not target.startswith("/") or target.startswith("//") or "\\" in target:
        return None
    return target


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))
    form = LoginForm()
    if form.validate_on_submit():
        try:
            email = validation.email(form.email.data, required=True)
        except ValueError:
            email = None
        result = attempt_login(email or "", form.password.data, request.remote_addr) if email else None
        if result and result.user:
            next_url = _safe_next(request.args.get("next"))
            session.clear()  # start a fresh session on login (protects against session fixation)
            login_user(result.user)
            session.permanent = True  # 30-minute idle timeout from config
            return redirect(next_url or url_for("main.dashboard"))
        flash(result.error if result else "Email or password is incorrect.", "error")
    return render_template("auth/login.html", form=form)


@bp.post("/logout")
@login_required
def logout():
    audit("logout", user_id=current_user.id, ip_address=request.remote_addr)
    db.session.commit()
    logout_user()
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("auth.login"))


@bp.route("/account/password", methods=["GET", "POST"])
@login_required
def change_password():
    form = ChangePasswordForm()
    if form.validate_on_submit():
        if not current_user.check_password(form.current.data):
            flash("Your current password is incorrect.", "error")
        else:
            current_user.set_password(form.password.data)
            audit("user.password_changed", user_id=current_user.id, entity="user",
                  entity_id=current_user.id, ip_address=request.remote_addr)
            db.session.commit()
            flash("Your password has been changed.", "success")
            return redirect(url_for("main.dashboard"))
    return render_template("auth/change_password.html", form=form)
