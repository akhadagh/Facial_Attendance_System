"""Admin pages for user accounts (FR2): list, create, activate/deactivate, reset password."""

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user

from ..auth import role_required
from ..auth.forms import ConfirmForm, ResetPasswordForm, UserForm
from ..extensions import db
from ..models import Role, User, audit, utcnow
from .. import validation

bp = Blueprint("users", __name__, url_prefix="/admin/users")


def _get_user(user_id: int) -> User:
    user = db.session.get(User, user_id)
    if user is None:
        abort(404)
    return user


@bp.get("/")
@role_required(Role.ADMIN)
def list_users():
    users = db.session.scalars(db.select(User).order_by(User.role, User.full_name)).all()
    return render_template("users/list.html", users=users, confirm_form=ConfirmForm(), now=utcnow())


@bp.route("/new", methods=["GET", "POST"])
@role_required(Role.ADMIN)
def create_user():
    form = UserForm()
    if form.validate_on_submit():
        email = validation.email(form.email.data, required=True)
        if db.session.scalar(db.select(User).filter_by(email=email)):
            form.email.errors.append("An account with this email already exists.")
        else:
            user = User(email=email, full_name=validation.full_name(form.full_name.data),
                        role=Role(form.role.data), is_active=True)
            user.set_password(form.password.data)
            db.session.add(user)
            db.session.flush()
            audit("user.created", user_id=current_user.id, entity="user", entity_id=user.id,
                  details={"role": user.role.value}, ip_address=request.remote_addr)
            db.session.commit()
            flash(f"Account created for {user.full_name}.", "success")
            return redirect(url_for("users.list_users"))
    return render_template("users/new.html", form=form)


@bp.post("/<int:user_id>/active")
@role_required(Role.ADMIN)
def toggle_active(user_id: int):
    form = ConfirmForm()
    if not form.validate_on_submit():
        abort(400)
    user = _get_user(user_id)
    if user.id == current_user.id:
        flash("You cannot deactivate your own account.", "error")
        return redirect(url_for("users.list_users"))
    if user.is_active and user.is_admin:
        active_admins = db.session.scalar(
            db.select(db.func.count()).select_from(User).filter_by(role=Role.ADMIN, is_active=True))
        if active_admins <= 1:
            flash("At least one admin must stay active.", "error")
            return redirect(url_for("users.list_users"))
    user.is_active = not user.is_active
    action = "user.activated" if user.is_active else "user.deactivated"
    audit(action, user_id=current_user.id, entity="user", entity_id=user.id, ip_address=request.remote_addr)
    db.session.commit()
    flash(f"{user.full_name} {'activated' if user.is_active else 'deactivated'}.", "success")
    return redirect(url_for("users.list_users"))


@bp.route("/<int:user_id>/password", methods=["GET", "POST"])
@role_required(Role.ADMIN)
def reset_password(user_id: int):
    user = _get_user(user_id)
    form = ResetPasswordForm()
    if form.validate_on_submit():
        user.set_password(form.password.data)
        user.failed_logins = 0
        user.locked_until = None  # a reset also unlocks the account
        audit("user.password_reset", user_id=current_user.id, entity="user", entity_id=user.id,
              ip_address=request.remote_addr)
        db.session.commit()
        flash(f"New password set for {user.full_name}. Give it to them in person.", "success")
        return redirect(url_for("users.list_users"))
    return render_template("users/reset_password.html", form=form, user=user)
