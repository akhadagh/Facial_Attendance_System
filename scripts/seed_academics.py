"""Import the initial KTU Computer Science academic data, safely and repeatedly.

    python scripts/seed_academics.py

The seed is idempotent: every row is looked up by its natural key first, so running it
twice never duplicates anything. It never deletes, truncates or resets a table, and it
never writes student face images or biometric templates.

What is imported:
  * Faculty of Applied Science and Technology and the Department of Computer Science
  * Levels 100-400, academic year 2026/2027 and its two semesters
  * the 13 programmes listed by the department, with type and standard duration
  * the 17 departmental staff names and the designations published in the brief
    (no invented email, phone or staff ID)
  * the HND Computer Science Level 100 and Level 200 course examples

What is deliberately NOT imported:
  * lecturer teaching assignments (none were confirmed)
  * the "Probability and Statistics" course (its course code was not confirmed)
  * student records, face images or biometric templates

Rows that come from the public directory are marked is_verified/source. Course offerings
are marked unverified with a note, because their semester placement and lecturer still
need an administrator to confirm them against the timetable.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402
from sqlalchemy import inspect  # noqa: E402

load_dotenv(ROOT / ".env")

from app import create_app  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import (AcademicLevel, AcademicYear, ClassGroup, Course, CourseOffering, Department, Faculty,
                        LecturerProfile, Programme, Role, Semester, User, audit)  # noqa: E402

SOURCE = "KTU Department of Computer Science, Faculty of Applied Science and Technology"
FACULTY_NAME = "Faculty of Applied Science and Technology"
FACULTY_CODE = "FAST"
DEPARTMENT_NAME = "Department of Computer Science"
DEPARTMENT_CODE = "CS"

PROGRAMMES = [
    "BSc Computer Science (Top-up)",
    "BSc Information Technology (Top-up)",
    "BTech Artificial Intelligence and Robotics",
    "BTech Artificial Intelligence and Robotics (Top-up)",
    "BTech Computer Science",
    "BTech Computer Science (Top-up)",
    "BTech Information and Communication Technology",
    "Diploma in Business Studies – Information Technology",
    "HND Computer Network Management",
    "HND Computer Science",
    "MTech Computer Science (Research)",
    "MTech Cybersecurity (Research)",
    "MSc Computer Science",
]

LECTURERS = [
    "Dr. Ebenezer Komla Gavua",
    "Dr. Benjamin Kwofie",
    "Prof. Patricia Ghann",
    "Prof. Martin Otu Offei",
    "Prof. Seth Alornyo",
    "Prof. Seth Okyere-Dankwa",
    "Dr. Bright Selorm Kodzo Anibrika",
    "Mr. Collinson Collin Mawunyo Agbesi",
    "Dr. Francis Botchey Effirim",
    "Dr. Kwesi Hughes-Lartey",
    "Dr. Mustapha Adamu Mohammed",
    "Mr. Samuel Narter Tawiah",
    "Dr. Sarah Dsane-Nsor",
    "Mr. Franklin Ashigbi Degadzor",
    "Mr. Kwaku Nuamah-Gyambrah",
    "Ms. Sefakor Awurama Adabunu",
    "Mr. Solomon Anab",
]

DESIGNATIONS = {
    "Prof. Seth Alornyo": "Associate Professor",
    "Prof. Seth Okyere-Dankwa": "Associate Professor",
    "Dr. Bright Selorm Kodzo Anibrika": "Lecturer",
    "Mr. Collinson Collin Mawunyo Agbesi": "Lecturer",
    "Dr. Francis Botchey Effirim": "Lecturer",
    "Dr. Kwesi Hughes-Lartey": "Lecturer",
    "Dr. Mustapha Adamu Mohammed": "Lecturer",
    "Mr. Samuel Narter Tawiah": "Lecturer",
    "Dr. Sarah Dsane-Nsor": "Lecturer",
    "Mr. Franklin Ashigbi Degadzor": "Assistant Lecturer",
    "Mr. Kwaku Nuamah-Gyambrah": "Assistant Lecturer",
    "Ms. Sefakor Awurama Adabunu": "Assistant Lecturer",
    "Mr. Solomon Anab": "Assistant Lecturer",
    "Dr. Ebenezer Komla Gavua": "Head of Department",
}

DESIGNATION_NOTES = {
    "Dr. Ebenezer Komla Gavua": "Head of Department appointed June 2025; confirm against the current list.",
}

COURSES = {
    100: [
        ("CSD 103", "Introduction to Programming"),
        ("CSD 111", "Introduction to Computer Science"),
        ("CSD 105", "Fundamentals of Digital Electronics"),
        ("CSD 109", "Computer Application"),
        ("CSD 117", "Introduction to Mathematics for Computer Science"),
        ("COS 101", "Communication Skills I"),
        ("AFS 101", "African Studies"),
    ],
    200: [
        ("CSD 203", "Object Oriented Programming Using C++"),
        ("CSD 211", "Information Systems"),
        ("CSD 209", "Computer Organisation and Architecture"),
        ("CSD 201", "Introduction to Algorithms"),
    ],
}

HONORIFICS = ("Prof.", "Dr.", "Mrs.", "Miss", "Mr.", "Ms.")
AWARDS = ("BSc", "BTech", "Diploma", "HND", "MTech", "MSc")
UNCONFIRMED_COURSE = "Probability and Statistics (course code not confirmed)"


def _award(name: str) -> str | None:
    first = name.split(" ", 1)[0]
    return first if first in AWARDS else None


def _programme_details(name: str) -> tuple[str | None, int | None, str | None]:
    """Type and standard GTEC duration. Top-up durations are flagged for confirmation."""
    if name.startswith("HND"):
        return "Higher National Diploma", 3, None
    if name.startswith("BTech"):
        note = "Top-up duration may vary; confirm with the department." if "(Top-up)" in name else None
        return "Bachelor of Technology", 2 if "(Top-up)" in name else 4, note
    if name.startswith("BSc"):
        note = "Top-up duration may vary; confirm with the department." if "(Top-up)" in name else None
        return "Bachelor of Science", 2 if "(Top-up)" in name else 4, note
    if name.startswith("Diploma"):
        return "Diploma", 2, None
    if name.startswith("MTech"):
        return "Master of Technology", 2, None
    if name.startswith("MSc"):
        return "Master of Science", 2, None
    return None, None, None


def _split_name(name: str) -> tuple[str | None, str]:
    for prefix in HONORIFICS:
        if name.startswith(prefix + " "):
            return prefix, name[len(prefix) + 1:]
    return None, name


def _first_admin() -> User | None:
    return db.session.scalar(db.select(User).where(User.role == Role.ADMIN, User.is_active.is_(True)).limit(1))


def _report(message: str) -> None:
    print(message)


def seed() -> int:
    app = create_app()
    with app.app_context():
        tables = set(inspect(db.engine).get_table_names())
        required = {"faculties", "departments", "programmes", "academic_levels", "academic_years", "semesters",
                    "class_groups", "course_offerings", "lecturer_profiles"}
        missing = required - tables
        if missing:
            _report("The academic tables are not in the database yet.")
            _report("Run: python scripts/db_upgrade.py   (then: sudo mysql < scripts/grant_app_privileges.sql)")
            return 1

        actor = _first_admin()
        created = {"faculty": 0, "department": 0, "levels": 0, "years": 0, "semesters": 0, "programmes": 0,
                   "classes": 0, "lecturers": 0, "courses": 0, "offerings": 0}
        skipped = {"programmes": 0, "lecturers": 0, "courses": 0, "offerings": 0}
        filled = {"programmes": 0, "lecturers": 0}

        faculty = db.session.scalar(db.select(Faculty).filter_by(code=FACULTY_CODE))
        if faculty is None:
            faculty = Faculty(code=FACULTY_CODE, name=FACULTY_NAME, is_active=True)
            db.session.add(faculty)
            db.session.flush()
            created["faculty"] += 1

        department = db.session.scalar(db.select(Department).filter_by(code=DEPARTMENT_CODE))
        if department is None:
            department = Department(faculty_id=faculty.id, code=DEPARTMENT_CODE, name=DEPARTMENT_NAME,
                                    is_active=True)
            db.session.add(department)
            db.session.flush()
            created["department"] += 1

        levels: dict[int, AcademicLevel] = {}
        for number in (100, 200, 300, 400):
            level = db.session.scalar(db.select(AcademicLevel).filter_by(number=number))
            if level is None:
                level = AcademicLevel(number=number, name=f"Level {number}", is_active=True)
                db.session.add(level)
                db.session.flush()
                created["levels"] += 1
            levels[number] = level

        year = db.session.scalar(db.select(AcademicYear).filter_by(name="2026/2027"))
        if year is None:
            year = AcademicYear(name="2026/2027", is_current=True, is_active=True)
            db.session.add(year)
            db.session.flush()
            created["years"] += 1

        semester_one = db.session.scalar(db.select(Semester).filter_by(academic_year_id=year.id, number=1))
        if semester_one is None:
            semester_one = Semester(academic_year_id=year.id, number=1, name="Semester 1", is_current=True,
                                    is_active=True)
            db.session.add(semester_one)
            db.session.flush()
            created["semesters"] += 1
        semester_two = db.session.scalar(db.select(Semester).filter_by(academic_year_id=year.id, number=2))
        if semester_two is None:
            semester_two = Semester(academic_year_id=year.id, number=2, name="Semester 2", is_active=True)
            db.session.add(semester_two)
            db.session.flush()
            created["semesters"] += 1

        programmes: dict[str, Programme] = {}
        for name in PROGRAMMES:
            programme_type, duration, note = _programme_details(name)
            programme = db.session.scalar(db.select(Programme).filter_by(name=name))
            if programme is None:
                programme = Programme(department_id=department.id, name=name, award=_award(name),
                                      programme_type=programme_type, duration_years=duration,
                                      verification_note=note, is_verified=True, source=SOURCE,
                                      is_active=True)
                db.session.add(programme)
                db.session.flush()
                created["programmes"] += 1
            else:
                changed = False
                if not programme.programme_type and programme_type:
                    programme.programme_type = programme_type
                    changed = True
                if programme.duration_years is None and duration:
                    programme.duration_years = duration
                    changed = True
                if not programme.verification_note and note:
                    programme.verification_note = note
                    changed = True
                filled["programmes"] += 1 if changed else 0
                skipped["programmes"] += 1
            programmes[name] = programme

        for full_name in LECTURERS:
            profile = db.session.scalar(db.select(LecturerProfile).filter_by(full_name=full_name))
            designation = DESIGNATIONS.get(full_name)
            note = DESIGNATION_NOTES.get(full_name)
            if profile is None:
                title, _rest = _split_name(full_name)
                profile = LecturerProfile(full_name=full_name, title=title, designation=designation,
                                          verification_note=note, department_id=department.id,
                                          is_verified=True, source=SOURCE, is_active=True)
                db.session.add(profile)
                created["lecturers"] += 1
            else:
                changed = False
                if not profile.designation and designation:
                    profile.designation = designation
                    changed = True
                if not profile.verification_note and note:
                    profile.verification_note = note
                    changed = True
                filled["lecturers"] += 1 if changed else 0
                skipped["lecturers"] += 1
        db.session.flush()

        hnd = programmes["HND Computer Science"]
        classes: dict[int, ClassGroup] = {}
        for number in (100, 200):
            name = f"HND Computer Science Level {number}"
            group = db.session.scalar(db.select(ClassGroup).filter_by(
                programme_id=hnd.id, level_id=levels[number].id))
            if group is None:
                group = ClassGroup(programme_id=hnd.id, level_id=levels[number].id, name=name, is_active=True)
                db.session.add(group)
                db.session.flush()
                created["classes"] += 1
            classes[number] = group

        for level_number, rows in COURSES.items():
            for code, title in rows:
                course = db.session.scalar(db.select(Course).filter_by(code=code))
                if course is None:
                    course = Course(code=code, title=title, programme=hnd.name,
                                    level=str(level_number), department_id=department.id,
                                    programme_id=hnd.id, level_id=levels[level_number].id,
                                    lecturer_id=None, is_active=True)
                    db.session.add(course)
                    db.session.flush()
                    created["courses"] += 1
                else:
                    skipped["courses"] += 1
                offering = db.session.scalar(db.select(CourseOffering).filter_by(
                    course_id=course.id, academic_year_id=year.id, semester_id=semester_one.id,
                    programme_id=hnd.id, level_id=levels[level_number].id,
                    class_group_id=classes[level_number].id))
                if offering is None:
                    offering = CourseOffering(
                        course_id=course.id, academic_year_id=year.id, semester_id=semester_one.id,
                        programme_id=hnd.id, level_id=levels[level_number].id,
                        class_group_id=classes[level_number].id, classroom_id=None, expected_students=None,
                        is_verified=False,
                        verification_note="Semester placement and lecturer assignment need confirmation against the timetable.",
                        is_active=True)
                    db.session.add(offering)
                    db.session.flush()
                    created["offerings"] += 1
                else:
                    skipped["offerings"] += 1

        audit("academic.seeded", user_id=actor.id if actor else None, entity="academic",
              details={"created": created, "skipped": skipped}, ip_address=None)
        db.session.commit()

        _report("Academic seed complete.")
        _report(f"  Created: {created}")
        _report(f"  Already present (skipped): {skipped}")
        _report(f"  Blank details filled: {filled}")
        _report("")
        _report("Needs an administrator to confirm:")
        _report("  * lecturer designations not listed in the brief (left blank, not invented)")
        _report(f"  * {created['offerings'] + skipped['offerings']} HND Computer Science offerings: semester, classroom and lecturer")
        _report(f"  * {UNCONFIRMED_COURSE}: not imported, because inventing a course code was not allowed")
        _report("  * no lecturer-course assignments were imported (none were confirmed)")
        return 0


if __name__ == "__main__":
    try:
        sys.exit(seed())
    except Exception as exc:  # noqa: BLE001 - print a plain message, never a stack trace with secrets
        db.session.rollback()
        _report(f"FAIL: {type(exc).__name__}: {str(exc).splitlines()[0][:300]}")
        _report("If this is a permissions error, run: sudo mysql < scripts/grant_app_privileges.sql")
        sys.exit(1)
