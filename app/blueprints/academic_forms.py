"""Forms for the academic structure. Choices are filled by the routes from the database."""

from flask_wtf import FlaskForm
from wtforms import BooleanField, DateField, IntegerField, SelectField, StringField, SubmitField, TextAreaField
from wtforms.validators import DataRequired, Length, NumberRange, Optional


class FacultyForm(FlaskForm):
    name = StringField("Faculty name", validators=[DataRequired(), Length(max=160)])
    code = StringField("Faculty code", validators=[DataRequired(), Length(max=20)])
    submit = SubmitField("Save faculty")


class DepartmentForm(FlaskForm):
    name = StringField("Department name", validators=[DataRequired(), Length(max=160)])
    code = StringField("Department code", validators=[DataRequired(), Length(max=20)])
    faculty_id = SelectField("Faculty", coerce=int, validate_choice=False)
    submit = SubmitField("Save department")


class ProgrammeForm(FlaskForm):
    name = StringField("Programme name", validators=[DataRequired(), Length(max=160)])
    department_id = SelectField("Department", coerce=int, validate_choice=False)
    award = StringField("Award (BSc, BTech, HND, MSc…)", validators=[Optional(), Length(max=40)])
    programme_type = StringField("Programme type (Undergraduate, Postgraduate, HND…)",
                                 validators=[Optional(), Length(max=40)])
    duration_years = IntegerField("Duration (years)", validators=[Optional(), NumberRange(min=1, max=10)])
    description = TextAreaField("Description", validators=[Optional(), Length(max=2000)])
    verification_note = StringField("Verification note", validators=[Optional(), Length(max=255)])
    is_verified = BooleanField("Details confirmed against the official list", default=True)
    source = StringField("Source", validators=[Optional(), Length(max=160)])
    submit = SubmitField("Save programme")


class LevelForm(FlaskForm):
    number = IntegerField("Level number", validators=[DataRequired(), NumberRange(min=1, max=900)])
    name = StringField("Display name", validators=[Optional(), Length(max=40)])
    submit = SubmitField("Save level")


class AcademicYearForm(FlaskForm):
    name = StringField("Academic year (e.g. 2026/2027)", validators=[DataRequired(), Length(max=20)])
    start_date = DateField("Starts", validators=[Optional()])
    end_date = DateField("Ends", validators=[Optional()])
    is_current = BooleanField("Current academic year")
    submit = SubmitField("Save academic year")


class SemesterForm(FlaskForm):
    academic_year_id = SelectField("Academic year", coerce=int, validate_choice=False)
    number = IntegerField("Semester number (1 or 2)", validators=[DataRequired(), NumberRange(min=1, max=2)])
    name = StringField("Display name", validators=[Optional(), Length(max=40)])
    start_date = DateField("Starts", validators=[Optional()])
    end_date = DateField("Ends", validators=[Optional()])
    is_current = BooleanField("Current semester")
    submit = SubmitField("Save semester")


class ClassGroupForm(FlaskForm):
    programme_id = SelectField("Programme", coerce=int, validate_choice=False)
    level_id = SelectField("Level", coerce=int, validate_choice=False)
    name = StringField("Class group name", validators=[Optional(), Length(max=80)])
    submit = SubmitField("Save class group")


class ClassroomForm(FlaskForm):
    name = StringField("Classroom", validators=[DataRequired(), Length(max=80)])
    building = StringField("Building", validators=[Optional(), Length(max=120)])
    capacity = IntegerField("Capacity", validators=[Optional(), NumberRange(min=1)])
    submit = SubmitField("Save classroom")


class LecturerProfileForm(FlaskForm):
    full_name = StringField("Full name", validators=[DataRequired(), Length(max=160)])
    title = StringField("Title (Dr., Prof., Mr., Ms.)", validators=[Optional(), Length(max=20)])
    designation = StringField("Designation (only if confirmed)", validators=[Optional(), Length(max=120)])
    staff_id = StringField("Staff ID (only if confirmed)", validators=[Optional(), Length(max=40)])
    email = StringField("Official email (only if confirmed)", validators=[Optional(), Length(max=255)])
    phone_number = StringField("Office phone (only if confirmed)", validators=[Optional(), Length(max=16)])
    research_interests = TextAreaField("Research interests", validators=[Optional(), Length(max=1000)])
    employment_status = StringField("Employment status (Active, On leave, Retired…)",
                                    validators=[Optional(), Length(max=40)])
    verification_note = StringField("Verification note", validators=[Optional(), Length(max=255)])
    department_id = SelectField("Department", coerce=int, validate_choice=False)
    user_id = SelectField("Linked login account", coerce=int, validate_choice=False)
    is_verified = BooleanField("Identity confirmed against the departmental list", default=True)
    source = StringField("Source", validators=[Optional(), Length(max=160)])
    submit = SubmitField("Save lecturer profile")


class OfferingForm(FlaskForm):
    course_id = SelectField("Course", coerce=int, validate_choice=False)
    academic_year_id = SelectField("Academic year", coerce=int, validate_choice=False)
    semester_id = SelectField("Semester", coerce=int, validate_choice=False)
    programme_id = SelectField("Programme", coerce=int, validate_choice=False)
    level_id = SelectField("Level", coerce=int, validate_choice=False)
    class_group_id = SelectField("Class group", coerce=int, validate_choice=False)
    classroom_id = SelectField("Classroom", coerce=int, validate_choice=False)
    expected_students = IntegerField("Expected students", validators=[Optional(), NumberRange(min=0)])
    is_verified = BooleanField("Details confirmed against the timetable", default=False)
    verification_note = TextAreaField("Verification note", validators=[Optional(), Length(max=255)])
    submit = SubmitField("Save course offering")


class AllocationForm(FlaskForm):
    lecturer_profile_id = SelectField("Lecturer", coerce=int, validate_choice=False)
    role = StringField("Role (e.g. Lecturer)", validators=[Optional(), Length(max=40)])
    is_verified = BooleanField("Assignment confirmed", default=False)
    source = StringField("Source", validators=[Optional(), Length(max=160)])
    submit = SubmitField("Assign lecturer")
