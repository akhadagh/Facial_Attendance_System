# Database guide

MySQL 8 (InnoDB, `utf8mb4`), 13 tables, built by versioned migrations in `migrations/`.
The models (the Python description of each table) are in `app/models/`.
All times are stored in UTC. Ghana uses UTC all year, so stored and displayed times match.

## How the tables relate

```mermaid
erDiagram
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

## Changing the schema later

1. Change the model in `app/models/`.
2. Generate a migration against the test database:
   `FLASK_APP=app:create_app flask db migrate -m "what changed"`, using `ktu_admin` credentials.
3. Read the generated file in `migrations/versions/` and give it a clear name.
4. Run the tests on MySQL, which includes a check that the migrations match the models.
5. Apply it with `python scripts/db_upgrade.py`, then run `grant_app_privileges.sql` again if a table was added.

## Backups

Backups are added in Stage 10 (daily `mysqldump`, kept 14 days, tested restore).
