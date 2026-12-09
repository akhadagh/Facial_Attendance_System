# Database guide

MySQL 8 (InnoDB, `utf8mb4`), 24 tables (13 attendance tables plus 11 academic-structure tables), built by
versioned migrations in `migrations/`.
The models (the Python description of each table) are in `app/models/`.
All times are stored in UTC. Ghana uses UTC all year, so stored and displayed times match.

## How the tables relate

```mermaid
erDiagram
  faculties ||--o{ departments : has
  departments ||--o{ programmes : has
  programmes ||--o{ course_offerings : offered_as
  academic_years ||--o{ semesters : has
  semesters ||--o{ course_offerings : in
  academic_levels ||--o{ course_offerings : at
  programmes ||--o{ class_groups : groups
  class_groups ||--o{ course_offerings : sits_in
  classrooms ||--o{ course_offerings : in
  courses ||--o{ course_offerings : offered_as
  lecturer_profiles ||--o{ lecturer_course_allocations : assigned
  course_offerings ||--o{ lecturer_course_allocations : has
  course_offerings ||--o{ class_sessions : "attendance for"
  users ||--o{ courses : teaches
  courses ||--o{ enrolments : has
  students ||--o{ enrolments : takes
  students ||--o{ consents : "consent history"
  students ||--o{ face_samples : "face images (files outside DB)"
  users ||--o{ recognition_models : trains
  courses ||--o{ class_sessions : has
  recognition_models ||--o{ class_sessions : "used by"
  class_sessions ||--o{ verification_rounds : "checked in"
  verification_rounds ||--o{ round_sightings : records
  students ||--o{ round_sightings : "seen in"
  class_sessions ||--o{ attendance_records : "one per student"
  students ||--o{ attendance_records : has
  class_sessions ||--o{ notification_outbox : "SMS and email"
  users ||--o{ audit_log : "did"
```

## What each table is for

| Table | Purpose | Rules the database enforces |
| --- | --- | --- |
| `users` | Admins and lecturers who log in. Passwords are stored only as scrypt hashes | Email unique; role is `admin` or `lecturer` |
| `courses` | A course and its lecturer | Code unique; lecturer must exist and cannot be deleted while teaching |
| `students` | Registered students. Students do not log in | Index number unique; phone number (+233 format) unique |
| `enrolments` | Which students take which course | Each student/course pair only once |
| `consents` | Every consent decision, kept as history; the latest is the current state | Student and recorder must exist |
| `face_samples` | Records about each face image. The image files are in `instance/face_data/`, named randomly | File name unique; rows are removed automatically when the student is deleted |
| `recognition_models` | Each trained LBPH model, its threshold and settings | Version and file name unique |
| `class_sessions` | One lecture: course, times, status, rules used | End must be after start; status is one of scheduled, running, ended, finalised, cancelled |
| `verification_rounds` | Each presence check during a lecture and whether it counted | Round number unique within a session |
| `round_sightings` | Which students were confirmed in each round | **One row per student per round**; repeat sightings update it |
| `attendance_records` | The result for each student in each session: PRESENT, LATE, ABSENT or REVIEW, with evidence | **One row per student per session**; rounds seen cannot exceed rounds held; minutes late cannot be negative |
| `notification_outbox` | Every student SMS and lecturer email, its status and retries | **One message of each kind per recipient per session** |
| `audit_log` | Who did what and when | The app account can only add and read rows, never change or delete them |
| `faculties` | The top of the academic hierarchy | Code and name unique |
| `departments` | Departments inside a faculty | Code and name unique; belongs to a faculty |
| `programmes` | Programmes offered by a department | Name unique; carries type, standard duration, description, verification note, `is_verified` and `source` |
| `academic_levels` | Level 100, 200 and so on | Number unique and between 1 and 900 |
| `academic_years` | e.g. 2026/2027, with an optional current flag | Name unique |
| `semesters` | Semester 1 or 2 inside each academic year | One row per year and number |
| `class_groups` | Programme + level (optionally split into groups) | One row per programme, level and name |
| `classrooms` | Optional room names and capacity | Name unique; capacity positive when set |
| `lecturer_profiles` | Staff names, titles and published designations | May exist before a login account; optional staff ID, email and phone stay blank unless confirmed |
| `course_offerings` | A course taught to a programme/level/class in a term | One offering per course, year, semester, programme, level and class group |
| `lecturer_course_allocations` | Which lecturer profiles teach an offering | One row per lecturer per offering; `is_verified` marks confirmed assignments |

The three rules in bold are what stop duplicate attendance and duplicate messages. They hold even if the app has a
bug, a button is clicked twice, or the laptop crashes halfway through, because MySQL itself refuses the second row.

## The three MySQL accounts

| Account | Used by | Rights |
| --- | --- | --- |
| `ktu_app` | The running app (`DB_USER` in `.env`) | Read and write data, table by table; add-only on `audit_log`; cannot create, change or drop tables |
| `ktu_admin` | `scripts/db_upgrade.py` only | Full rights on `ktu_attendance`; its password is typed when needed, never saved |
| `ktu_test` | The automated tests only | Full rights on `ktu_attendance_test`, nothing else |

## Setting up the tables (bb's laptop, once)

**Quick way:** run `bash scripts/setup_laptop.sh` from the project folder. It does every step below in order, skips steps already done, and stops at the first failure. It asks for your Ubuntu password (sudo), the `ktu_admin` MySQL password, and, the first time only, your admin login details. The manual steps follow if you prefer to run them one by one.

You already created the databases and the `ktu_app` and `ktu_admin` accounts in Stage 1. Stage 3 adds the test account,
the tables and the first admin. Run from the project folder with `(.venv)` showing.

**1. Create the test account.** Make a new password with `python -c "import secrets; print(secrets.token_urlsafe(16))"`
and put it in place of `TEST_PW`:

```bash
sudo mysql -e "CREATE USER IF NOT EXISTS 'ktu_test'@'localhost' IDENTIFIED BY 'TEST_PW'; GRANT ALL PRIVILEGES ON ktu_attendance_test.* TO 'ktu_test'@'localhost'; FLUSH PRIVILEGES;"
```

**2. Tell the tests to use it.** Add this line to `.env` (`nano .env`), with the same password:

```text
TEST_DATABASE_URL=mysql+pymysql://ktu_test:TEST_PW@127.0.0.1:3306/ktu_attendance_test
```

**3. Run the tests on MySQL:**

```bash
python -m pytest
```

**Works when:** it ends with `112 passed`. The tests build their own tables in `ktu_attendance_test` and never touch
the real database.

**4. Create the real tables:**

```bash
python scripts/db_upgrade.py
```

Type the `ktu_admin` password. **Works when:** it prints `Running upgrade  -> 0001, initial schema` and
`Database is up to date`.

**5. Give the app account its exact rights:**

```bash
sudo mysql < scripts/grant_app_privileges.sql
```

**Works when:** it prints nothing.

**6. Create your admin account:**

```bash
python scripts/create_admin.py
```

**Works when:** it prints `Admin account created for ...`. This is the account you will log in with in Stage 4.

**7. Check:**

```bash
python scripts/check_environment.py
sudo mysql ktu_attendance -e "SHOW TABLES;"
```

You should see 14 tables: the 13 above plus `alembic_version`, which records the schema version.

## Academic structure (migration `0002`)

Migration `0002_academic_structure` only adds tables and nullable links; it never changes or removes existing
rows. `courses`, `students` and `class_sessions` keep their old free-text columns, and also gain optional
structured links:

- `courses.programme_id`, `courses.level_id`, `courses.department_id`
- `students.programme_id`, `students.level_id`, `students.class_group_id`
- `class_sessions.offering_id`, `class_sessions.classroom_id`

Apply it, then grant the new tables, then load the public KTU structure:

```bash
python scripts/db_upgrade.py
sudo mysql < scripts/grant_app_privileges.sql
python scripts/seed_academics.py
```

`seed_academics.py` is idempotent. It loads the Faculty of Applied Science and Technology, the Department of
Computer Science, levels 100 to 400, the 2026/2027 year and its two semesters, the 13 published programmes, the 17
staff names with the published designations, and the HND Computer Science Level 100/200 course examples as
**unverified** offerings. It deliberately does not import lecturer teaching assignments, the unconfirmed
Probability and Statistics course, or any student or biometric data. Administrators confirm imported rows in
**Academic setup**.

## Academic profile details (migration `0003`)

Migration `0003_academic_profile_details` is additive and nullable. It adds:

- `programmes.programme_type`, `programmes.duration_years`, `programmes.description`,
  `programmes.verification_note`
- `lecturer_profiles.staff_id`, `email`, `phone_number`, `research_interests`, `employment_status`,
  `verification_note`

The seed fills only published values. It never invents a staff number, email, phone number or teaching
assignment; blank values are shown as not confirmed. The seed updates blank fields on existing rows but does not
overwrite values an administrator has edited.

Apply it and reload the public data:

```bash
python scripts/db_upgrade.py
python scripts/seed_academics.py
```

The admin student list also provides **Import CSV** and **Export CSV**. Import is all-or-nothing after validating
every row; export contains student contact and academic fields but never face images or biometric templates.

## Changing the schema later

1. Change the model in `app/models/`.
2. Generate a migration against the test database:
   `FLASK_APP=app:create_app flask db migrate -m "what changed"`, using `ktu_admin` credentials.
3. Read the generated file in `migrations/versions/` and give it a clear name.
4. Run the tests on MySQL, which includes a check that the migrations match the models.
5. Apply it with `python scripts/db_upgrade.py`, then run `grant_app_privileges.sql` again if a table was added.

## Backups

Backups are added in Stage 10 (daily `mysqldump`, kept 14 days, tested restore).
