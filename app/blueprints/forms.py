"""Forms for courses, students, enrolment and consent. Rules live in app/services."""

from flask_wtf import FlaskForm
from wtforms import DecimalField, FileField, SelectField, StringField, SubmitField, TextAreaField
from wtforms.validators import DataRequired, Length, NumberRange, Optional


class CourseForm(FlaskForm):
    code = StringField("Course code", validators=[DataRequired(), Length(max=20)])
    title = StringField("Title", validators=[DataRequired(), Length(max=160)])
    lecturer_id = SelectField("Lecturer", coerce=int, validate_choice=False,
                              validators=[DataRequired(message="Choose a lecturer.")])
    programme = StringField("Programme (free text)", validators=[Optional(), Length(max=120)])
    level = StringField("Level (free text)", validators=[Optional(), Length(max=20)])
    programme_id = SelectField("Programme (linked record)", coerce=int, validate_choice=False, default=0)
    level_id = SelectField("Level (linked record)", coerce=int, validate_choice=False, default=0)
    submit = SubmitField("Save course")


class StudentForm(FlaskForm):
    index_number = StringField("Index number", validators=[DataRequired(), Length(max=40)])
    full_name = StringField("Full name", validators=[DataRequired(), Length(max=120)])
    phone_number = StringField("Phone number (for the SMS result)", validators=[DataRequired(), Length(max=30)])
    email = StringField("Email (optional)", validators=[Optional(), Length(max=255)])
    programme = StringField("Programme (free text)", validators=[Optional(), Length(max=120)])
    class_group = StringField("Class group (free text)", validators=[Optional(), Length(max=40)])
    programme_id = SelectField("Programme (linked record)", coerce=int, validate_choice=False, default=0)
    level_id = SelectField("Level (linked record)", coerce=int, validate_choice=False, default=0)
    class_group_id = SelectField("Class group (linked record)", coerce=int, validate_choice=False, default=0)
    submit = SubmitField("Save student")


class StudentImportForm(FlaskForm):
    file = FileField("CSV file", validators=[DataRequired()], render_kw={"accept": ".csv,text/csv"})
    submit = SubmitField("Import students")


class EnrolForm(FlaskForm):
    index_numbers = TextAreaField("Index numbers, one per line", validators=[DataRequired(), Length(max=20000)])
    submit = SubmitField("Enrol")


class ConsentForm(FlaskForm):
    form_version = StringField("Consent form version", default="1.0", validators=[DataRequired(), Length(max=20)])
    submit = SubmitField("Record signed consent")


class ThresholdForm(FlaskForm):
    threshold = DecimalField("Threshold (LBPH distance)", places=1,
                             validators=[DataRequired(), NumberRange(min=0.1, max=500)])
    submit = SubmitField("Save threshold")
