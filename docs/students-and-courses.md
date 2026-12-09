# Students, courses and consent (Stage 5)

Covers FR3 (students), FR4 (consent) and the course and enrolment parts of FR12.

## Who can do what

| Page | Address | Admin | Lecturer |
| --- | --- | --- | --- |
| Courses list | `/courses/` | all courses | only courses they teach |
| Course page (roster) | `/courses/<id>` | yes, with enrol and remove | own courses only, read-only; others give 403 |
| Add or edit course, deactivate | `/courses/new`, `/courses/<id>/edit` | yes | refused |
| Students list, search, filter | `/students/` | yes | refused |
| Register or edit student | `/students/new`, `/students/<id>/edit` | yes | refused |
| Student page | `/students/<id>` | yes | refused |
| Record or withdraw consent | buttons on the student page | yes | refused |

## Rules

- **Index number:** unique, 5 to 20 letters or digits (`/` and `-` allowed), stored in capitals.
- **Phone number:** required, because each student gets their result by SMS. Unique. Any Ghana mobile format is
  accepted (`024 123 4567`, `0241234567`, `+233241234567`) and stored as `+233241234567`.
- **Email:** optional.
- **Students are never deleted.** Deactivating keeps their attendance history. Inactive students cannot be
  enrolled or given consent until they are reactivated.
- **Courses** need an active lecturer and a unique code (for example `CSC 401`). If a lecturer is later
  deactivated, their courses keep them until an admin picks someone else.
- **Enrolment:** paste index numbers (one per line) on the course page, or pick a course on the student page.
  Each problem (unknown number, inactive student, already enrolled) is listed, and the valid ones still go in.

## Academic structure and courses

The structured academic records are managed under **Academic setup** (admins) and **My courses** (lecturers).
A course can still carry the old free-text `programme` and `level`, but it can now also point at a programme and
level record. A student can point at a programme, level and class group. These links are optional, so existing
records keep working without a migration of their data.

Course offerings add the term, class group, classroom and lecturer assignment. Search accepts any combination of
faculty, department, programme, level, academic year, semester, course, lecturer and class, plus a keyword. Options
narrow as a parent filter changes, and a stale child selection is dropped rather than hiding every result. Imported
rows stay visibly marked **Needs check** until an administrator confirms them.

A lecturer sees only offerings assigned through `lecturer_course_allocations` (or, for older records, a course
whose `lecturer_id` is their account). Opening **Set up attendance** from an offering fills in the course and keeps
the offering and classroom on the new session; existing session history is never rewritten.

## Consent (FR4)

- Face capture (Stage 6) is blocked until consent is recorded on the student's page, with the version printed on
  the signed paper form. Who recorded it and when are saved. Keep the signed paper forms on file.
- **Withdrawing consent** asks for confirmation, then in one database transaction deletes all the student's face
  sample records and adds a "withdrawn" row. The image files in
  `instance/face_data/students/<id>/` are deleted right after. The audit log records how many were deleted.
- If a recognition model was trained before the withdrawal, the dashboard warns: **retrain the model before the
  next session**.
- Every consent decision is kept as history. Consent can be given again later with a new signed form.

## Audit log entries

`student.registered`, `student.updated`, `student.deactivated`, `student.reactivated`, `consent.given`,
`consent.withdrawn`, `course.created`, `course.updated`, `course.activated`, `course.deactivated`,
`course.enrolled`, `course.unenrolled`.

## Files

| File | Job |
| --- | --- |
| `app/services/students.py` | Student and consent rules, including the withdrawal transaction. |
| `app/services/courses.py` | Course and enrolment rules. |
| `app/services/face_store.py` | Where face images live on disk, and deleting them. |
| `app/blueprints/students.py`, `courses.py` | The pages. They only call the services. |
| `app/blueprints/forms.py` | The forms. |
| `app/templates/students/`, `courses/` | The page templates. |
| `tests/test_students.py` | 27 tests. |

## How to check it yourself

```bash
cd ~/Desktop/Facial_Attendance_System
git fetch && git checkout stage-5-students
source .venv/bin/activate
python -m pytest     # expect 179 passed
python run.py        # open http://127.0.0.1:5000
```

1. As admin, add a lecturer (Users) if you have none yet, then **Courses, Add course**.
2. **Students, Register student**: try the same phone number twice to see it refused.
3. On the course page, paste the index numbers to enrol them.
4. On a student page, record consent (version 1.0), then withdraw it. Both appear in the history.
5. Log in as the lecturer: you see only your course and its roster, and `/students/` is refused.


## Student CSV import and export

Administrators can download the student register as CSV and import new students from a UTF-8 CSV. Required
columns are `index_number`, `full_name` and `phone_number`; optional columns are `email`, `programme`, `level`
and `class_group`. Programme, level and class names must already exist in Academic setup.

The import checks every row before writing. It refuses duplicate index numbers or phone numbers, missing
required fields, invalid programme/level/class names, and reports the line number for each problem. If any row
fails, no student is imported. The export never includes face images, embeddings or biometric templates.
