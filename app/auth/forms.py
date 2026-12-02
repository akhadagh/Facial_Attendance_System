"""Web forms. Flask-WTF adds a hidden CSRF token to each one automatically."""

from flask_wtf import FlaskForm
from wtforms.fields.choices import SelectChoice
from wtforms import BooleanField, EmailField, PasswordField, SelectField, StringField, SubmitField
from wtforms.validators import DataRequired, EqualTo, Length, ValidationError

from .. import validation
from ..models import Role
from ..models.people import MIN_PASSWORD_LENGTH


def _use(check):
    """Turn one of app.validation's functions into a WTForms validator."""
    def validator(form, field):
        try:
            check(field.data)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
    return validator


class LoginForm(FlaskForm):
    email = EmailField("Email", validators=[DataRequired(), Length(max=255)])
    password = PasswordField("Password", validators=[DataRequired(), Length(max=256)])
    submit = SubmitField("Log in")


def _password_fields(label: str):
    new = PasswordField(label, validators=[
        DataRequired(), Length(min=MIN_PASSWORD_LENGTH, max=256,
                               message=f"Password must be at least {MIN_PASSWORD_LENGTH} characters.")])
    confirm = PasswordField("Type it again", validators=[
        DataRequired(), EqualTo("password", message="The two passwords do not match.")])
    return new, confirm


class UserForm(FlaskForm):
    full_name = StringField("Full name", validators=[DataRequired(), _use(validation.full_name)])
    email = EmailField("Email", validators=[DataRequired(), _use(lambda v: validation.email(v, required=True))])
    role = SelectField("Role", choices=[SelectChoice(Role.LECTURER.value, "Lecturer"),
                                         SelectChoice(Role.ADMIN.value, "Admin")])
    password, confirm = _password_fields("Starting password")
    submit = SubmitField("Create account")


class ResetPasswordForm(FlaskForm):
    password, confirm = _password_fields("New password")
    submit = SubmitField("Set new password")


class ChangePasswordForm(FlaskForm):
    current = PasswordField("Current password", validators=[DataRequired(), Length(max=256)])
    password, confirm = _password_fields("New password")
    submit = SubmitField("Change password")


class ConfirmForm(FlaskForm):
    """An empty form used only for its CSRF token, behind confirm buttons."""
    confirmed = BooleanField(default=True)
    submit = SubmitField("Confirm")
