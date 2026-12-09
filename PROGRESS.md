# Project progress

Updated at the end of every stage and every Sunday checkpoint. Full plan: [docs/project-plan.md](docs/project-plan.md).

**Working dates:** classroom pilot 1 to 5 February 2027; submission 26 February 2027 (to be confirmed).

| Stage | Dates | Status |
| --- | --- | --- |
| 1. Foundation | 2 to 6 Dec 2026 | **Complete** (gate passed on bb's laptop, 2 Dec 2026) |
| 2. Recognition spike | 7 to 13 Dec (started early, 2 Dec) | Code done; real experiments with volunteers still open |
| 3. Database | 14 to 20 Dec (started early, 2 Dec) | **Complete** (gate passed on the laptop, 2 Dec 2026) |
| 4. Login and roles | 14 to 20 Dec | Code done; gate not yet recorded (record it or mark it open) |
| 5. Students, courses, consent; 6. Face enrolment | 21 Dec to 3 Jan 2027 | **Complete** (gate passed on the laptop, 2 Dec 2026) |
| 7. Attendance engine + wall camera | 4 to 17 Jan | Code done; mock-lecture gate open (needs threshold and volunteers) |
| 8. Dashboard and reports, 9. SMS and email | 18 to 24 Jan | Code done; hand-count, real SMS and email gates open |
| 10. Integration, security review, pilot readiness | 25 to 31 Jan | Code done; items that need bb still open |
| Classroom pilot | 1 to 5 Feb | Not started |
| 11. Evaluation and documentation | 8 to 19 Feb | Not started |
| Buffer and submission | 22 to 26 Feb | Not started |

## Stage 1: Foundation

**Done (verified in the cloud, Python 3.14.6):**

- Project structure, app factory, settings with validation, security headers, rotating log file.
- Private `instance/` folders created with owner-only permissions.
- `scripts/check_environment.py`, `scripts/check_camera.py`, `scripts/setup_mysql.sql`, pre-commit safety hook.
- 28 automated tests passing.

**Gate passed on bb's laptop (2 Dec 2026):** every environment check passes, MySQL 8.4 is reachable as `ktu_app`,
`/health` reports the database OK, 28 tests pass, and the webcam check measured 640 x 480 at 30.1 FPS with Haar
detection at 43 ms per frame.

## Stage 2: Recognition spike (laptop camera)

bb decided on 2 Dec to use the laptop camera until the wall camera is bought.

**Done (verified in the cloud with synthetic images, 67 tests passing):**

- Vision engine in `app/vision/`: Haar detector, preprocessing (crop, resize, CLAHE), enrolment quality checks,
  LBPH recogniser with threshold and save/load, frame voting with face tracking, batch-based dataset split, metrics.
- Experiment scripts: `spike_capture.py`, `spike_evaluate.py`, `spike_live.py`; guide in [docs/experiments.md](docs/experiments.md).

**Gate still open (needs the laptop and volunteers):** measured FPS, detection and recognition time, first
threshold, FAR and FRR, recorded in `docs/experiments.md`.

## Stage 3: Database

- 2026-12-02: **Stage 3 gate passed on the laptop.** setup_laptop.sh ran end to end: test account created, tests passed on MySQL 8.4, 13 tables created by migration 0001, app rights granted, admin account created, all environment checks PASS.
- 2026-12-02: PRs #1, #2 and #3 merged into main. Added `scripts/setup_laptop.sh`, a one-command laptop setup for Stages 1 to 3.

**Done (verified in the cloud on MySQL 8.0 and SQLite):**

- 13 tables in `app/models/`, built by the first migration (`migrations/versions/0001_initial_schema.py`).
- Database-enforced rules: one attendance row per student per session, one sighting per student per round,
  one message of each kind per recipient per session, unique index numbers and phone numbers, end after start,
  no negative minutes late, foreign keys that block deleting students with attendance.
- Least-privilege accounts: `ktu_app` (table by table, add-only audit log), `ktu_admin` (migrations), `ktu_test` (tests).
- `scripts/db_upgrade.py`, `scripts/grant_app_privileges.sql`, `scripts/create_admin.py`, `app/validation.py`
  (Ghana phone numbers, index numbers, emails, names, course codes).
- 112 tests on MySQL (111 on SQLite plus a check that the migrations match the models).

**Gate passed** on the laptop, 2 Dec 2026.

## Stage 4: Login and roles

**Done (verified in the cloud on MySQL 8.0 and SQLite, and pages checked in a browser):**

- Login by email and password, logout (POST only), change own password. See [docs/login-and-roles.md](docs/login-and-roles.md).
- 5 wrong passwords lock the account for 15 minutes; deactivated accounts cannot log in, and are logged out on their next click.
- `@role_required` on every page; a test fails if any new page forgets it.
- Admin pages: list users, add admin or lecturer, deactivate/activate (not yourself, never the last admin), reset password (also unlocks).
- Every login, failure, lock, logout and user change is written to the audit log, never with a password.
- Fresh session on login, 30-minute idle timeout, HttpOnly + SameSite cookies, CSRF token on every form, safe `?next=` links.
- 152 tests on MySQL (151 on SQLite plus the migration check).

**Gate (bb on the laptop):** pull, run `bash scripts/setup_laptop.sh`, start the app, log in with your admin
account, add a lecturer, log in as the lecturer in a private window, and check the Users page is refused.

## Stage 5: Students, courses and consent

**Done (verified in the cloud on MySQL 8.0 and SQLite, and pages checked in a browser):**

- Students: register, edit, search (index, name, phone), filter by status and consent, deactivate (never deleted).
- Courses: add, edit, deactivate; lecturers see only their own courses and rosters.
- Enrolment: paste many index numbers at once, with a clear list of any that could not be enrolled.
- Consent: recorded per student with form version, who and when; withdrawal deletes face records and image files
  in one step and flags the model for retraining. See [docs/students-and-courses.md](docs/students-and-courses.md).
- Dashboard: active courses, active students, students without consent.
- 179 tests on MySQL (178 on SQLite plus the migration check). No database changes, so no new migration.

**Gate:** the Stage 5 and 6 gate is "a student can be registered, captured and trained entirely through the app",
so it closes after Stage 6 (face capture and training).

## Stage 6: Face capture and training in the app

**Done (verified in the cloud with synthetic images and a fake camera; pages checked in a browser):**

- Guided capture from the student page: live preview with guide oval and coloured face box, five poses,
  15 images, reason shown for every rejected frame, 0.5 s spacing, stop and 3-minute limit.
- Capture purpose: enrolment (training), validation or test, stored as separate batches.
- One camera worker owns the camera and releases it as soon as a capture ends.
- Stored images page (admin only, audit-logged) with delete.
- Model page: train and activate a new LBPH version from consenting students' enrolment images, switch versions,
  warning while no threshold is set. Old model files containing withdrawn students are deleted on retraining.
- Tests run in a temporary instance folder and can never touch real face images.
- 202 tests on MySQL (201 on SQLite plus the migration check). No database changes.
  See [docs/enrolment-and-training.md](docs/enrolment-and-training.md).

**Gate (Stages 5 and 6): passed on the laptop, 2 Dec 2026.** 202 tests passed; real students were registered,
given consent, captured with the webcam and trained into a model entirely through the app.

## Stage 7: Attendance engine

**Done (verified in the cloud with synthetic faces and a fake camera; pages checked in a browser):**

- Sessions: create, cancel, start (one PENDING row per enrolled student, rules and model version saved),
  live view, end, review, finalise (one SMS per student and one lecturer email queued, never twice).
- Engine: recognition about 2.5 times per second, frame voting 3 of 5, arrival time, 5-minute verification rounds,
  invalid rounds on camera failure (with automatic reconnect), degraded rounds, students from other courses ignored,
  resume after an app restart.
- Scoring: PRESENT / LATE / ABSENT / NEEDS REVIEW exactly as plan section 5.3, each table row tested.
- Review: reason required to change an automatic result; students without a face model go to review.
- Dashboard: sessions today, sessions waiting to be finalised.
- 231 tests on MySQL. No database changes. See [docs/attendance.md](docs/attendance.md).

**Gate (plan):** every rule in 5.3 has a passing test (done), and a 30-minute mock lecture with volunteers
produces correct results (needs the laptop, volunteers and a threshold).

**Threshold tool (added 2 Dec 2026):** Model page → Choose threshold. Runs every Validation image through the active
model, shows FAR/FRR/recall per threshold, suggests one (no strangers accepted, nobody confused, with a margin) and
saves it on the model. Sessions use it unless `.env` overrides. Tested with synthetic faces only; real numbers need
bb's Validation captures.

## Stage 8: history, reports, CSV export (PR #8 merged, 2 Dec 2026)

- Session history with filters (course, dates, status) and present/late/absent counts, 50 per page.
- Reports: attendance by student per course, late arrivals with "most often late", CSV downloads (audited, no
  phone numbers, safe against formula injection). Only finalised sessions count.
- 254 tests on MySQL. No database changes. See [docs/reports.md](docs/reports.md).

**Gate:** reports match a hand count of a few finalised sessions (needs real sessions on the laptop).

## Stage 9: SMS and email (PR #9 merged, 3 Dec 2026)

- Background sender for the outbox: claims each message before sending (no duplicates), retries after
  1/5/15/60/240 min, stops after 5 or on a permanent error, re-sends messages interrupted by a crash, reads SMS
  delivery reports.
- Providers chosen in `.env`: off, `file` (practice), Arkesel SMS, SMTP email (Gmail App Password).
- Messages page (status, errors, Retry, admin "Send a test"); dashboard alert; message summary on each session.
- SMS text now follows the plan (name, index number, course, date and time, result) and always fits 160 characters.
- 272 tests on MySQL. No database changes. See [docs/messages.md](docs/messages.md).

**Gate:** a finalised practice session delivers a real SMS and email (needs an Arkesel account with credit and
an approved sender ID, and a Gmail App Password).

## Stages 10 and 11: everything that can be built before the pilot (PR #10 merged, 3 Dec 2026)

- Admin **reopen** of a finalised session with a reason (plan 5.4). Unsent messages are cancelled; finalising again
  sends a CORRECTION SMS only to students whose result changed, and a corrected summary to the lecturer.
- **Audit log** page for admins (filter by action, person, dates).
- **Final evaluation** on Test images at the chosen threshold: `scripts/evaluate_model.py` writes the report figures
  (accuracy, precision, recall, F1, FAR, FRR, misidentification, ms per face) with camera, lighting and distance.
- **Retention purge**: `scripts/purge_biometrics.py` deletes all face images and model files, keeps records.
- Security review with evidence (`docs/security-review.md`), hostile-input tests, limitations, pilot checklist with
  go/no-go and paper-register comparison, user guide.
- 284 tests on MySQL. No database changes.

**Still needs bb (cannot be done in the cloud):** captures (enrolment, validation, test), threshold, mock lecture,
wall camera, real SMS and email credentials, dress rehearsal, pilot, the evaluation run, report chapters from the
measured figures, the `v1.0` tag.

## Academic database and search (7 Dec 2026)

- New academic hierarchy: faculties, departments, programmes, levels, academic years and semesters, class groups,
  classrooms, lecturer profiles, course offerings and lecturer allocations (`migration 0002`).
- Optional structured links added to courses, students and class sessions; existing free-text data stays intact.
- Cascading search by faculty, department, programme, level, academic year, semester, course, lecturer, class and
  keyword, with lecturer scoping, stale filter cleanup, active-filter chips, suggestions, pagination and result totals.
- Admins manage the records; imported rows carry `is_verified`/`source` and stay marked **Needs check**. Lecturers
  see only their assigned offerings and can open a pre-filled session setup from one.
- `scripts/seed_academics.py` imports the public KTU structure idempotently, with no invented assignments or
  biometric data. Programme type/standard duration and the published lecturer designations are stored; unknown
  designations remain blank and visibly unverified.
- Academic administrators can export students to CSV and import them from CSV. Imports validate every row first,
  refuse duplicate index numbers/phones, check programme/level/class names, and write nothing if any row fails.
- Login now has a show/hide password control and a busy state; the interface adds a responsive dashboard hero,
  educational photographs, an attendance-assistant note and a global footer.
- 326 tests on MySQL (new academic profile, search-chip, CSV, overlap and UI checks). **Schema is at migration
  0003; the live database still needs `python scripts/db_upgrade.py` and `python scripts/seed_academics.py`
  because that command asks for the local MySQL admin password.** Migration 0002 was already applied and seeded
  on 7 Dec 2026: 24 application tables, 1 faculty, 1 department, 13 programmes, 4 levels, 2 semesters,
  17 lecturer profiles and 11 unverified HND Computer Science offerings.

## Open items

- All trained models so far (v1 to v4) were built from 2 students and have no threshold; recognition accuracy has not been measured on real students.
- [x] Give Claude push access to GitHub.
- [ ] Confirm the official pilot and submission dates.
- [ ] Choose the SMS provider and request the sender name by 11 Dec.
- [ ] Buy the wall camera by 18 Dec.
