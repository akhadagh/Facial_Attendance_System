> Copy of the living plan document, exported on 2 December 2026 after approval. 

# KTU Facial Recognition Attendance System: Discovery and Development Plan

Dec 2, 2026 · @bb

## The plan in plain English

We will build one Flask web app that runs on your Ubuntu laptop, keeps all faces and attendance data on that laptop in MySQL, and only uses the internet to send emails. Nothing here is built yet: this document is for your approval.

**How it works, step by step**

1. An admin creates lecturer accounts, courses and students (index number, name, email, class).
2. Each consenting student sits at the laptop for about one minute while the app captures 10 to 20 good face photos. Haar Cascade finds the face; bad photos (no face, two faces, blurry, too dark) are rejected automatically.
3. The admin clicks **Train model**. LBPH learns what each student's face looks like and saves a model file.
4. A lecturer starts a class session. Every enrolled student gets an attendance row straight away, marked *pending*, so nobody can be missing from the totals and nobody can ever get two rows (the database forbids it).
5. During the lecture the camera runs **verification rounds** (recommended: every 5 minutes). In each round the app notes who it recognised. A face only counts when several frames in a row agree, and its LBPH distance is below a threshold we measure in experiments, not guess.
6. When the lecturer ends the session, the app scores each student: seen in most rounds means PRESENT, never seen means ABSENT, and anything in between goes to a **review list** for the lecturer to decide. Rounds where the camera failed do not count against anyone.
7. Once every review is decided, the session is *finalised* and locked. Only then are messages queued: one SMS to each student (PRESENT, LATE or ABSENT) and one summary email to the lecturer. A background sender retries failed messages, and a sending failure never touches attendance data.

**Camera:** a wall-mounted network camera at the front of the classroom watches the students. The laptop webcam is only used for development and testing. How far away the camera can still recognise a face will be measured in Stage 2, not assumed.

**Environment:** bb ran the check on 2 December 2026. The laptop is ready apart from three gaps that Stage 1 fixes: MySQL is not installed, OpenCV is not installed, and the user is not in the `video` group. Details are in section 1.

**About the specialist agents you asked for:** I did the architect, computer vision, database, UI, security, testing and project-manager reviews myself as separate passes in this plan. I did not start separate agents, so no section claims an agent wrote it. If you want an independent second opinion from a separate agent before approving, say so and I will run one.

## Approved on 2 December 2026, with these changes

bb approved the plan on 2 December 2026 with five changes. The sections below have been updated to match them.

| Change | What it means in the design | Section |
| --- | --- | --- |
| Wall-mounted camera | A wall-mounted network (IP) camera at the front of the room is the classroom camera; the laptop webcam is only for development and testing. The camera source is a setting, so either one works with the same code | 5.1 |
| Late arrival feature | Attendance now has three final results: PRESENT, LATE and ABSENT. LATE students count as attended in totals, and are shown and reported separately | 5.3 |
| SMS for students | Each student gets their result by SMS on the phone number in their record. The lecturer still gets the full class summary by email | 7 |
| All students consented | Consent is recorded per student in the system before capture, and the signed forms are kept on file | 10.1 |
| Deadline and pilot date | A dated schedule with weekly checkpoints and a pass/fail gate at the end of each stage | 11 |

The repository is `akhadagh/Facial_Attendance_System`. All code, documentation, notes and reports go there.

## 1. Environment readiness report

**Status: checked on 2 December 2026** from the output bb pasted. The laptop can run the project. Three things are missing, and Stage 1 installs or fixes all of them.

| Item | Found | Verdict | Action |
| --- | --- | --- | --- |
| Operating system | Ubuntu 26.04.1 LTS, kernel 7.0 | OK | Install guide written for 26.04 |
| CPU | Intel Core i5-5200U, 2 cores / 4 threads, 2.2 GHz (2015) | **Weak point** | Process high-resolution camera frames only during verification rounds, at 1 to 2 frames per second; measure in Stage 2 |
| Memory | 11 GiB total, but only 3.2 GiB free with other apps open; 1 GiB of swap in use | Tight | Close the browser tabs and other apps during a live session; app target under 1 GiB |
| Disk | 148 GB free of 232 GB | OK |  |
| Python | 3.14.4 with pip 25.1 and `venv` | OK | Very new version: Stage 1 confirms every library installs on 3.14 |
| Build tools | gcc 15.2, python3-dev, python3-venv | OK |  |
| Git | 2.53, user name `akhadagh` set | OK | Set `user.email` if not set |
| MySQL | **Not installed** (service inactive) | Missing | `sudo apt install mysql-server` (Ubuntu 26.04 ships MySQL 8.4) |
| OpenCV | **Not installed** | Missing | Installed inside the project's virtual environment as `opencv-contrib-python-headless` (LBPH needs the contrib build) |
| Webcam | `/dev/video0` and `/dev/video1` exist (built-in webcam) | OK for testing |  |
| Camera permission | User is **not in the `video` group** | Probably OK | The `+` on the devices means desktop users usually get access anyway; if the camera check fails, run `sudo usermod -aG video $USER` and log out and in |
| VS Code | 1.145 | OK |  |
| Project folder | `~/Facial_Attendance_System` does not exist | OK | The project will be cloned from GitHub as `~/Facial_Attendance_System` |

**What has not been measured yet:** camera resolution and frame rate, detection and recognition speed, and memory use while running. The Stage 1 camera check script reports these.

## 2. Requirement specification

The system has two login roles (Admin and Lecturer) and one non-login role (Student, who only receives email). Requirements are numbered so tests and your report can refer to them.

### 2.1 Roles and permissions

| Action | Admin | Lecturer | Student |
| --- | --- | --- | --- |
| Log in | Yes | Yes | No (email only) |
| Create, deactivate users; reset a password | Yes | No | No |
| Create courses, assign lecturer | Yes | No | No |
| Register, edit, deactivate students; enrol in courses | Yes | No (view own courses' students) | No |
| Record consent; capture face images | Yes | No | Gives consent |
| Train / activate recognition model | Yes | No | No |
| View face images | Admin only, through a logged route | No | No |
| Create, start, end sessions | Yes | Own courses only | No |
| See live recognition | Yes | Own sessions only | No |
| Resolve review cases, override a status | Yes | Own sessions only, reason required | No |
| View history, export CSV | All | Own courses | Receives own result |
| Retry failed emails | Yes | Own sessions | No |
| View audit log | Yes | No | No |

### 2.2 Functional requirements

- **FR1 Authentication:** login by email and password; logout; hashed passwords; inactive accounts cannot log in; 5 failed attempts lock the account for 15 minutes.
- **FR2 Users:** admin creates admin and lecturer accounts, activates and deactivates them. Password reset is done by an admin (see Open decisions).
- **FR3 Students:** register with unique index number and unique email; validate format; edit; deactivate (never hard-delete while attendance exists).
- **FR4 Consent:** record consent status and date per student before any capture is allowed; withdrawal deletes that student's face images and forces model retraining.
- **FR5 Face capture:** guided capture of 10 to 20 accepted images per student, with on-screen instructions and live quality feedback; rejected frames are never saved.
- **FR6 Training:** train LBPH on all active, consenting students; save a versioned model with its threshold; only one model is active.
- **FR7 Recognition:** detect with Haar, recognise with LBPH, reject unknown and uncertain faces, show results live.
- **FR8 Sessions:** create a session for a course with scheduled start and end; start; end; one running session per camera at a time.
- **FR9 Attendance:** exactly one attendance row per student per session; repeated recognition only adds verification evidence.
- **FR10 Verification:** periodic verification rounds; tolerate temporary misses; exclude rounds where the camera failed.
- **FR11 Finalisation:** compute PRESENT, ABSENT or NEEDS REVIEW from approved rules; lecturer resolves reviews; finalised sessions are locked.
- **FR12 Dashboard:** students, sessions, live view, counts, review queue, history, search and filter, CSV export.
- **FR13 Email:** after finalisation only, one SMS per student (PRESENT, LATE or ABSENT) and one summary email per lecturer; queued, logged, retried, never duplicated.
- **FR14 Audit:** log logins, admin changes, session lifecycle, overrides, training, email failures.

### 2.3 Non-functional requirements

- **NFR1 Hardware:** runs on an i5 with 8 GB RAM, no GPU. Target (to be measured, not promised): at least 8 processed frames per second at 640×480.
- **NFR2 Offline first:** attendance works with no internet; emails wait in the queue until it returns.
- **NFR3 Reliability:** a camera unplug, app restart or database hiccup must not lose recorded evidence or create duplicates.
- **NFR4 Usability:** a lecturer can start a session in 3 clicks or fewer; every action gives visible feedback; screens work from 1280 px wide upward and remain usable on a tablet.
- **NFR5 Security and privacy:** as section 10. No biometric data in Git, URLs, logs or static folders.
- **NFR6 Maintainability:** modular code; recognition engine testable without Flask; schema versioned with migrations.
- **NFR7 Honesty:** LBPH distance is never shown as a percentage or probability; limitations are documented.

### 2.4 Key user stories with acceptance criteria

- **As an admin, I register a student** so their attendance can be tracked. *Accepted when:* a duplicate index number or email is refused with a clear message, and a valid student appears in the list immediately.
- **As an admin, I capture a student's face** so the system can recognise them. *Accepted when:* capture is blocked without recorded consent, a frame with 0 or 2+ faces is rejected with a message, and 15 accepted images are stored against the right student.
- **As a lecturer, I start a session** so attendance is taken automatically. *Accepted when:* every enrolled student has exactly one pending row and the live view shows recognised names within a few seconds.
- **As a lecturer, I review uncertain students** so nobody is marked wrongly. *Accepted when:* each case shows the evidence (rounds seen, first and last seen), and my decision is saved with my name, time and reason.
- **As a student, I receive my result** so I know my record. *Accepted when:* I get exactly one SMS per finalised session with my name, index number, course, date and PRESENT, LATE or ABSENT.
- **As a lecturer, I receive a summary** so I have the class record. *Accepted when:* the total, present, late and absent counts match the database exactly.

### 2.5 Gaps and conflicts found in the brief

1. **Camera coverage vs periodic verification.** The brief asks for periodic checks during a lecture, but a laptop webcam sees maybe 1 to 3 metres well. This is the main design risk (section 5).
2. **PRESENT/ABSENT only, but uncertain cases must go to review.** Resolved by requiring the lecturer to decide reviews *before* finalisation, so messages only ever give a final result (PRESENT, LATE or ABSENT).
3. **Late arrival.** Resolved on 2 December 2026: LATE is a third result alongside PRESENT and ABSENT, with minutes late recorded (section 5.3).
4. **Delivery confirmation.** Plain SMTP only confirms that the mail server *accepted* the email, not that the student read or received it. We will record "accepted by server" honestly.
5. **Non-consenting students** need an alternative (manual marking by the lecturer). Needs institutional confirmation.
6. **Deadline and pilot date** are not stated, so the schedule in section 11 is in relative weeks.

## 3. System architecture

One Flask application on the laptop does everything: it serves the web pages, owns the camera through a background worker, writes to a local MySQL database, and sends queued emails when the internet is available. One process keeps installation, demonstration and debugging simple, which matters for a single-laptop pilot and for defending the design.

```mermaid
flowchart TB
  subgraph Laptop["Ubuntu laptop (works offline)"]
    Browser["Web browser<br/>Lecturer or admin"]
    Camera["Classroom camera<br/>Wall-mounted IP camera"]
    subgraph Flask["Flask app, one process"]
      Web["Web pages and login<br/>Routes, forms, roles, CSRF"]
      Services["Services<br/>Students, sessions, review"]
      CamWorker["Camera worker<br/>Background thread, sole owner"]
      Notify["Notification worker<br/>Outbox, retries, back-off"]
      Attendance["Attendance engine<br/>Rounds, evidence, scoring"]
      Vision["Vision engine<br/>Haar detects, LBPH matches"]
    end
    MySQL[("MySQL 8<br/>Attendance, outbox, audit")]
    Files[("Private folder<br/>Face images, LBPH model")]
  end
  Gateway["SMS gateway and SMTP<br/>SMS students, email lecturer"]
  Browser -->|pages, live preview| Web
  Camera -->|frames| CamWorker
  Web --> Services --> CamWorker --> Vision -->|confirmed sightings| Attendance
  Services --> Attendance --> MySQL
  Vision --> Files
  Notify -->|reads outbox| MySQL
  Notify -->|only when online| Gateway
```

The camera feeds the vision engine, which hands confirmed sightings to the attendance engine (highlighted, the heart of the system); everything is stored in MySQL or the private folder, and only the notification worker needs the internet.

**Components and what each one does**

| Component | Responsibility | Depends on |
| --- | --- | --- |
| Web layer (Flask blueprints + Jinja templates) | Pages, forms, validation, flash messages, CSV export | Services |
| Auth (Flask-Login, Flask-WTF) | Login, sessions, CSRF, role checks via `@role_required` | Users table |
| Services | Business rules: students, consent, sessions, finalisation, review | Repositories, vision, notifications |
| Vision engine (`vision/`) | Camera, Haar detection, preprocessing, quality checks, LBPH train and predict. **No Flask imports**, so it can be tested alone | OpenCV only |
| Camera worker (background thread) | Runs capture or recognition, publishes the latest annotated frame and results, records verification evidence | Vision engine, attendance service |
| Attendance engine | Verification rounds, frame voting, evidence, scoring rules | Database |
| Notification worker (background thread) | Reads the message outbox, sends student SMS through the SMS gateway and the lecturer email through SMTP, retries with back-off | SMTP server, database |
| Data access (SQLAlchemy + PyMySQL) | Models, parameterised queries, transactions | MySQL 8 |
| Migrations (Flask-Migrate / Alembic) | Versioned schema changes | Data access |
| Config | Reads `.env` (secrets) and `config.py` (tunable values such as interval and thresholds) | python-dotenv |
| Logging | Rotating application log and an audit table | Standard `logging` |

**Why the camera is read on the server, not in the browser.** The laptop that runs Flask is the laptop with the webcam. Reading it with OpenCV on the server means raw face frames never travel over a network, recognition runs in Python where LBPH lives, and the browser only receives a low-rate preview stream that requires login. If the pilot later needs a separate camera PC, the camera worker can be moved out without changing the rest.

**Why one process, not separate services.** A message broker (Redis, Celery) would add two more things to install and break for 30 students and a handful of emails per session. The email outbox table plus one background thread gives the same safety (retries, no duplicates, survives restarts) with less to go wrong. Run with a single worker process (`waitress` or Flask's own server for the demo) so only one thread ever owns the camera.

**Libraries (all lightweight, no GPU):** Flask, Flask-Login, Flask-WTF, Flask-SQLAlchemy, Flask-Migrate, PyMySQL, opencv-contrib-python-headless, numpy, python-dotenv, waitress, pytest. Password hashing uses Werkzeug's built-in scrypt, so no extra library. SMS uses the gateway's HTTPS API through \`requests\`. Email uses Python's built-in `smtplib`.

**Data flow during a session:** camera frame → Haar finds faces → each face is preprocessed → LBPH predicts (student, distance) → accepted only if distance ≤ threshold → several agreeing frames confirm a *sighting* → the sighting is written to the current round's evidence → the dashboard polls for counts every 2 seconds.

## 4. Face capture, recognition and evaluation

Haar Cascade answers "where is a face?"; LBPH answers "whose face is this, and how close is the match?". Both stay exactly as approved. The plan adds quality checks and frame voting around them, because those are what make a classical recogniser dependable.

### 4.1 Capture (enrolment)

1. Admin opens the student's page; capture is disabled until consent is recorded.
2. The live preview shows a guide oval and prompts: look straight, slightly left, slightly right, slightly up, slightly down, then the same again under a second lighting condition (for example lights on and window light) where practical.
3. Each frame is checked before saving. It is **rejected** if: no face, more than one face (protects against registering someone else), face smaller than 120 px wide, blur below a measured sharpness level (Laplacian variance), or too dark or bright (mean brightness out of range). The reason is shown on screen.
4. Accepted frames are spaced at least 0.5 s apart so we do not store 20 copies of the same pose. Target: 20 accepted images in two capture batches.
5. Images are saved as grayscale face crops in a private folder outside the web root, named by internal IDs, never by student name.

### 4.2 Preprocessing (same code for training and recognition)

Crop the Haar box with a small margin → grayscale → resize to **100×100** (the proposal's value, our starting point) → contrast normalisation with CLAHE (a local histogram equalisation that helps with classroom lighting). We will compare 100×100 with 120×120 and with and without CLAHE on the validation set, and document the choice either way.

### 4.3 Recognition

LBPH starts with OpenCV defaults (radius 1, 8 neighbours, 8×8 grid). For each detected face LBPH returns the nearest student and a **distance** (lower means more similar). It is not a probability and will never be shown as a percentage.

A face is accepted as student X only if:

- the distance is at or below the **acceptance threshold** chosen from validation data, and
- **frame voting** agrees: at least 3 of the last 5 frames of that tracked face predict the same student within threshold.

Otherwise it is shown as "Unknown" (grey box) and nothing is recorded. Voting cuts one-frame mistakes, which matter most for false PRESENT marks.

### 4.4 Choosing the threshold honestly

Random splits of burst-captured images make results look far better than reality, because neighbouring frames are near-identical. So we split **by capture batch and day**:

- **Training:** enrolment batches.
- **Validation:** a separate short capture on a different day, used only to pick the threshold and parameters.
- **Test:** another separate capture, used once at the end to report results.
- **Impostors:** 3 to 5 consenting volunteers who are **not** enrolled, to measure how often a stranger is wrongly accepted.

We plot false acceptance and false rejection against the threshold and pick the value where false acceptance on validation is 0 (or as close as possible) while keeping false rejection acceptable. Frame voting and multiple rounds then recover most false rejections.

### 4.5 Metrics we will report (measured, never estimated)

| Metric | How it is calculated |
| --- | --- |
| Accuracy | correct decisions ÷ all test faces (enrolled and impostor) |
| Precision | correct identifications ÷ all faces the system accepted as someone |
| Recall | correct identifications ÷ all enrolled-student test faces |
| F1-score | 2 × precision × recall ÷ (precision + recall) |
| FAR (false acceptance rate) | impostor faces accepted as any student ÷ all impostor faces, plus enrolled faces accepted as the *wrong* student, reported separately |
| FRR (false rejection rate) | enrolled faces rejected as unknown ÷ all enrolled faces |
| Missed identification | enrolled students never confirmed during a full live test session |
| Processing time | milliseconds per frame for detection and for recognition, and frames per second, on your laptop |

We will also run one **live classroom-style test** with volunteers at measured distances (1 m, 2 m, 3 m, 4 m) to find where recognition stops working with your camera. That distance decides how the camera is placed.

## 5. Attendance engine: verification and finalisation

Attendance is decided from evidence collected across the whole lecture, not from one sighting, and anything unclear goes to the lecturer instead of being guessed. All numbers below are **proposed defaults** stored in config, not approved rules.

### 5.1 The wall-mounted classroom camera (approved)

A camera fixed on the front wall watches the class for the whole lecture. The laptop webcam stays as the development and testing camera. The code reads both through OpenCV: `CAMERA_SOURCE=0` uses the webcam, and `CAMERA_SOURCE=rtsp://...` uses the wall camera, so switching needs no code change.

**Recommended camera specification** (to confirm with the shop before buying):

| Feature | Recommendation | Why |
| --- | --- | --- |
| Type | Network (IP) bullet or turret camera with RTSP streaming | OpenCV reads RTSP directly; a network cable can run 30 m or more, unlike USB's 5 m |
| Resolution | 4 MP (2560×1440) or higher | More pixels on each face at the back of the room |
| Lens | Motorised varifocal, about 2.8 to 12 mm | Lets us zoom so the seating area fills the picture, instead of the walls and ceiling |
| Video format | H.264 available (not H.265 only) | The 2015 laptop decodes H.264 far more easily |
| Power | PoE, with a PoE injector or switch | One cable for power and data |
| Sub-stream | A second low-resolution stream | Used for the live preview, so the full stream is only decoded during checks |
| Night/IR | Turn infrared off in the classroom | IR images look different from the colour enrolment photos and hurt LBPH |

**Mounting:** front wall, about 2.2 to 2.5 m high, centred, tilted down only as much as needed. A steep downward angle shows the tops of heads instead of faces, and Haar's frontal-face cascade needs front-facing faces.

**Honest expectation on distance.** LBPH needs a face of roughly 80 pixels across to work reliably. Whether a 4 MP camera gives that at the back row depends on the room width, the lens setting and the camera angle. So we will not promise a distance. In Stage 2 we will test volunteers at 2, 4, 6, 8 and 10 m with the real camera and lens setting, and report which rows the system covers. If the back rows fall short, the response is to zoom in on the seating area, add check-in at the door, or reseat students for the pilot. Any student the camera misses in rounds goes to lecturer review and is never marked absent automatically.

**Processing on this laptop.** The i5-5200U cannot run Haar on a full 4 MP stream many times a second. The design therefore shows the low-resolution sub-stream for the live view, and during each verification round grabs full-resolution frames about once or twice per second for detection and recognition. Rounds only need a few good looks at each face, not video speed.

### 5.2 How evidence is gathered

- **Check-in window:** opens 10 minutes before scheduled start.
- **Verification rounds:** every **5 minutes**, the engine opens a round lasting **60 seconds** of continuous scanning. A student is "seen in the round" if they are confirmed at least once (frame voting, threshold).
- **Repeated sightings** only update the existing row: `last_seen`, `rounds_seen`, best distance. They never create a new row (database unique key on session + student).
- **Camera failure:** if the camera stops, the round is marked *invalid*, a red banner appears, the worker retries every 5 seconds, and invalid rounds are removed from everyone's count.
- **Suspicious round:** if a round sees fewer than 30% of the students who were already checked in, it is marked *degraded* (probably blocked view or lights off) and also excluded, with a note for the lecturer.
- **Database hiccup:** sightings are buffered in memory and written when the connection returns; on app restart the session resumes from the database.

### 5.3 Scoring rules, including late arrival

Every student ends with one of three results: **PRESENT**, **LATE** or **ABSENT**. LATE means the student attended but arrived after the grace period. LATE students count as attended in totals and are listed separately.

*Arrival time* is the first confirmed sighting. *Coverage* = valid rounds the student was seen in ÷ valid rounds held after their arrival.

| Situation | Result |
| --- | --- |
| Arrived by start + 10 min (grace period), coverage ≥ 60%, and seen in one of the last 2 valid rounds | **PRESENT** |
| Arrived between start + 10 and start + 30 min, then meets the same coverage rule | **LATE**, with the minutes late recorded |
| Arrived more than 30 min after start | **NEEDS REVIEW**: lecturer chooses LATE or ABSENT |
| Coverage between 20% and 60% | **NEEDS REVIEW** |
| Not seen in the last 2 valid rounds (possible early departure) | **NEEDS REVIEW**, marked "left early?" |
| Seen, but coverage below 20% | **NEEDS REVIEW** |
| Never confirmed during the session | **ABSENT** (lecturer can override with a reason) |

**Late arrival feature, in the app:** the live view shows a "Late" chip and minutes late as soon as a student is first seen after the grace period. The session report and CSV include an arrival time column. Each student's history shows a count of late arrivals, and the lecturer summary lists late students with minutes late. The grace period (10 min) and the late limit (30 min) are settings per course.

A 60% coverage rule on a 2-hour lecture (about 24 rounds) lets a student be missed in 9 rounds, for example while looking down at notes, before needing review. Longer intervals mean fewer chances to be seen; shorter intervals mean more CPU work.

### 5.4 Finalisation

1. Lecturer clicks **End session**; the camera stops; the engine scores everyone (status *ended*).
2. The review screen lists every NEEDS REVIEW student with first seen, last seen, rounds seen out of valid rounds, and any notes. The lecturer picks PRESENT, LATE or ABSENT; a reason is required when overriding an automatic result.
3. When no reviews remain, the lecturer clicks **Finalise**. In one database transaction the statuses are locked, the session becomes *finalised*, and the SMS and email jobs are created. If the transaction fails, nothing changes and the lecturer can retry.
4. After finalisation, a change needs an admin "reopen" with a reason, which is audit-logged, and sends a corrected SMS and summary.

**Honest limitation:** being recognised in several rounds shows that the student's face was in front of the camera at those moments. It does not prove the student stayed the whole time, and a printed photo or a phone video of a student could fool Haar and LBPH. The report and the user guide will say this plainly.

## 6. Database design (MySQL 8, InnoDB, utf8mb4)

Thirteen tables, each with a clear job. Lecturers are users with `role = 'lecturer'` rather than a separate table, because a lecturer has no data an admin lacks; a separate table would only duplicate names and emails. Every table has an auto-increment `id` primary key and `created_at`.

| Table | Key columns | Integrity rules |
| --- | --- | --- |
| `users` | email, password\_hash, full\_name, role (admin, lecturer), is\_active, failed\_logins, locked\_until, last\_login\_at | UNIQUE(email) |
| `courses` | code, title, programme, level, lecturer\_id → users | UNIQUE(code); FK lecturer must be active lecturer (checked in service) |
| `students` | index\_number, full\_name, phone\_number (+233 format), email (optional), programme, class\_group, status (active, inactive), registered\_at | UNIQUE(index\_number); UNIQUE(phone\_number) |
| `enrolments` | course\_id → courses, student\_id → students | PRIMARY KEY(course\_id, student\_id) |
| `consents` | student\_id, status (given, withdrawn), version of consent form, recorded\_by → users, recorded\_at | Latest row is the current state; history kept |
| `face_samples` | student\_id, file\_name (random ID), capture\_batch, split (train, validation, test), sharpness, brightness, captured\_by | Files live outside the web folder; ON DELETE CASCADE from student when consent is withdrawn |
| `recognition_models` | version, file\_name, trained\_at, trained\_by, student\_count, sample\_count, threshold, params JSON, is\_active | Only one active (enforced in a transaction) |
| `class_sessions` | course\_id, lecturer\_id, scheduled\_start, scheduled\_end, started\_at, ended\_at, finalised\_at, status (scheduled, running, ended, finalised), model\_id, rules JSON (snapshot of the rules used) | INDEX(course\_id, scheduled\_start); status changes only forwards |
| `verification_rounds` | session\_id, round\_no, started\_at, ended\_at, state (valid, invalid, degraded), faces\_detected | UNIQUE(session\_id, round\_no) |
| `round_sightings` | round\_id, student\_id, first\_at, best\_distance, confirmations | **UNIQUE(round\_id, student\_id)**: one row per student per round, updated on repeat sightings |
| `attendance_records` | session\_id, student\_id, first\_seen\_at, last\_seen\_at, rounds\_seen, rounds\_eligible, arrival\_at, minutes\_late, left\_early\_flag, computed\_status, final\_status (pending, present, late, absent, review), status\_source (auto, lecturer, admin), review\_reason, late\_note, decided\_by, decided\_at, override\_reason | **UNIQUE(session\_id, student\_id)**: the no-duplicate guarantee |
| `email_outbox` | session\_id, student\_id (null for lecturer summary), recipient, channel (sms, email), kind (sms\_student\_result, email\_lecturer\_summary), status (queued, sending, submitted, delivered, sent, undelivered, failed, cancelled), provider\_message\_id, attempts, next\_attempt\_at, last\_error (short, no secrets), sent\_at, message\_id | **UNIQUE(session\_id, kind, recipient)**: Prevents duplicate messages; INDEX(status, next\_attempt\_at) |
| `audit_log` | user\_id, action, entity, entity\_id, details JSON (no passwords or images), ip\_address, created\_at | Insert-only; app's DB user has no UPDATE or DELETE on it |

**Why `round_sightings` and not one row per frame.** At 8 frames per second, per-frame rows would add tens of thousands of rows per lecture with no extra value. One row per student per round keeps exactly the evidence the rules need and stays small.

**Transactions** wrap: session start (create session + all pending attendance rows), finalisation (lock statuses + create emails), model activation, consent withdrawal (delete samples + mark model stale).

**Database accounts:** the app connects as `ktu_app` with only SELECT, INSERT, UPDATE, DELETE on its own database (no DROP or GRANT), and only SELECT, INSERT on \`audit\_log\`. Migrations run as a separate `ktu_admin` account. Daily `mysqldump` backup to a separate folder, kept for 14 days, with a tested restore command in the install guide.

**Relationships in one line each:** a user (lecturer) teaches many courses; a course has many enrolled students through enrolments; a course has many sessions; a session has many rounds and exactly one attendance record per enrolled student; a round has many sightings; a student has many face samples and consent records; a finalised session has one SMS per student plus one lecturer summary email.

## 7. Notifications: SMS to students, email to the lecturer

Students get their result by SMS and the lecturer gets the class summary by email. Both are created only by finalisation and wait in one outbox table. A background worker sends them, so a slow or broken internet connection can never block or undo attendance.

1. **Finalise** creates, in the same transaction that locks attendance, one `sms_student_result` row per enrolled student and one `email_lecturer_summary` row. A unique key on (session, kind, recipient) stops a second click or a crash-and-retry from creating duplicates.
2. **Worker** (a background thread that checks every 30 seconds) picks rows that are `queued`, or `failed` with `next_attempt_at` in the past, marks each `sending`, and sends it.
3. **SMS success:** the SMS gateway returns a message ID, saved as `submitted`. The worker later asks the gateway for the delivery report and records `delivered` or `undelivered`. This is real delivery evidence, which SMS gives and plain email does not.
4. **Email success:** status `sent` means the mail server accepted the email. It does not prove the lecturer opened it.
5. **Failure:** status `failed`, attempts + 1, a short error saved (never the API key or password), next try after 1, 5, 15, 60 then 240 minutes. After 5 attempts it stops and shows on the dashboard with a **Retry** button.
6. **Restart safety:** rows stuck in `sending` for more than 10 minutes go back to `failed` so they are retried, not lost.
7. **Permanent errors** (invalid phone number, mailbox does not exist) are not retried. The admin sees them and can fix the student's number.

**Student SMS** (kept to one 160-character message so it costs one SMS credit). Example:

```text
KTU Attendance: Ama Owusu (B202312345), CSC 401, 03 Feb 2027 08:00: LATE (12 min). Queries: your lecturer.
```

**Lecturer email:** session details, a table of every enrolled student (index number, name, result, arrival time, minutes late), and totals for registered, present, late and absent. Totals are counted from the same finalised rows as the table, so they always agree, and a test checks this. No photos are ever sent.

**Phone numbers:** stored in international format (+233...), validated on entry, and unique per student. A student with no valid number is flagged on the dashboard before the session, not discovered at sending time.

**Providers (settings in `.env`, no code change to switch):**

- **SMS:** a Ghanaian bulk-SMS gateway with an HTTP API and delivery reports, for example Arkesel, mNotify or Hubtel. The sender name (for example `KTU-ATTEND`) must be registered with the provider, which can take several working days, so this should be requested in December. Credits are prepaid.
- **Email:** a project Gmail account with an App Password (needs 2-step verification), or KTU's mail server if IT allows. Standard SMTP through Python's built-in `smtplib`.

The SMS and email senders sit behind one small interface, so tests use a fake sender and never spend credits.

## 8. UI and UX direction

The interface should feel like a calm, dependable university tool: one clear task per screen, real data only, and status shown with words plus colour, never colour alone.

**Visual system**

- **Layout:** a fixed left sidebar (Dashboard, Sessions, Students, Courses, Reports; admin also gets Users, Recognition, Email log, Audit log) and a content area with a page title, one primary action button at top right, then content. No floating card grids.
- **Type:** *Inter* (self-hosted, so it works offline) at 14 px for tables, 16 px body, 24 px page titles. Numbers in tables use tabular figures so columns line up.
- **Colour:** white and very light grey surfaces, dark slate text, one deep green primary colour for actions (a nod to KTU without copying its logo or branding), plus status colours: green PRESENT, red ABSENT, amber NEEDS REVIEW, grey PENDING. All pairs checked for WCAG AA contrast.
- **Shape:** 6 px corners, thin 1 px borders, almost no shadows, no gradients, no decorative illustrations. Icons from one open-source set (Lucide), stored locally.
- **Tech:** server-rendered Jinja templates, one hand-written CSS file with design tokens, and a small amount of plain JavaScript for the live view (no React, no build step). This keeps it fast on the laptop and easy for you to explain.

**Key screens**

1. **Login:** email, password, clear errors, lockout message.
2. **Dashboard:** today's sessions for this lecturer, any session waiting for review, any failed emails. Only real counts; empty states say what to do next ("No sessions today. Create one").
3. **Live session:** the camera preview on the left (about 60% width) with green boxes and names for confirmed students and grey "Unknown" boxes; on the right a running list of students with status chips and last-seen time, the round countdown ("Next check in 3:12"), and counts: checked in, not yet seen. Camera problems show as a red banner at the top, not a pop-up.
4. **Review and finalise:** a table of review cases with the evidence and PRESENT/ABSENT buttons; Finalise is disabled until the list is empty, then opens a confirmation dialog stating how many emails will be sent.
5. **Students:** searchable table (index number, name, programme, consent, face images count, status) with filters; student page shows details, consent, capture button and attendance history.
6. **Face capture:** large preview with the guide oval, the current instruction, a progress bar ("12 of 20 accepted"), and the reason for each rejected frame.
7. **Session history and reports:** filter by course, date range and status; per-session detail; CSV export.
8. **Email log:** status of every email with Retry for failures.

**Feedback rules:** every action shows a short message at the top (success green, warning amber, error red) in plain words, for example "Student 0123456789 registered", "Camera not found. Check that it is plugged in, then click Retry", "Attendance finalised. 28 emails queued". Destructive or final actions (deactivate, finalise, reopen, withdraw consent) always ask for confirmation. Buttons show a spinner while working and cannot be double-clicked.

Before building pages, I will make clickable mock-ups of the Live session and Review screens for you to approve, so design changes are cheap.

## 9. Folder structure

Each folder has one job, so you can point to where any feature lives during your defence. Folders marked *private* are in `.gitignore` and never reach GitHub.

```text
Facial_Attendance_System/
├─ app/
│  ├─ __init__.py          # create_app(): builds Flask, loads config, registers parts
│  ├─ config.py            # tunable settings (round interval, thresholds) read from env
│  ├─ extensions.py        # db, login manager, CSRF, migrate objects
│  ├─ models/              # SQLAlchemy tables (users.py, students.py, sessions.py, ...)
│  ├─ auth/                # login, logout, role_required decorator
│  ├─ blueprints/          # web routes: dashboard, students, courses, sessions, reports, admin
│  ├─ services/            # business rules: student, consent, session, finalisation, audit
│  ├─ attendance/          # rounds, frame voting, evidence, scoring rules
│  ├─ vision/              # camera.py, detector.py (Haar), preprocess.py, quality.py, recogniser.py (LBPH)
│  ├─ workers/             # camera_worker.py, email_worker.py (background threads)
│  ├─ notifications/       # email templates and SMTP sender
│  ├─ templates/           # Jinja HTML pages
│  └─ static/              # css/, js/, fonts/, icons/ (no face images ever)
├─ migrations/              # Alembic schema versions
├─ scripts/                 # check_camera.py, evaluate_recognition.py, backup_db.sh, create_admin.py
├─ tests/                   # unit/, integration/, vision/ (uses synthetic or consented test data only)
├─ docs/                    # requirements, architecture, database, install, security, user guide, decisions
├─ instance/                # PRIVATE: face_data/, models/, backups/, logs/
├─ .env.example             # every setting with a dummy value (committed)
├─ .env                     # PRIVATE: real passwords and keys
├─ requirements.txt         # pinned library versions
├─ run.py                   # starts the app with waitress
├─ PROGRESS.md              # stage tracker: done, in progress, next
└─ README.md
```

`instance/` is created with permissions 700 (only your Linux user can open it).

## 10. Security and privacy plan

Face images are biometric personal data, so the rule is: collect only with consent, keep them only on the laptop, let only admins reach them, and delete them on a schedule.

### 10.1 Before any real student images are collected

- [x] All pilot students have consented (confirmed by bb on 2 December 2026).
- [ ] Keep each signed consent form on file. The system records consent per student, with the date and form version, and blocks capture without it.
- [ ] Supervisor approval of the pilot, and KTU confirmation that its registration as a data controller with Ghana's Data Protection Commission (Act 843) covers it. I am not a lawyer; this check is for KTU's data protection or legal office.
- [ ] Students can still withdraw consent at any time. Their images are then deleted and the lecturer marks them manually.

### 10.2 Biometric data handling

- Images stored as grayscale crops in `instance/face_data/`, outside the web folder, with random file names; the model file in `instance/models/`.
- No route serves images by guessable URL; the admin-only thumbnail view checks role and is audit-logged.
- `.gitignore` excludes `instance/`, `.env`, `*.yml` model files and image types. A pre-commit check blocks any image or `.env` from being committed.
- Recommend full-disk encryption (Ubuntu's LUKS option) on the pilot laptop. If the disk is already unencrypted, an encrypted folder is the fallback (decision D8).
- **Retention:** images and model deleted 30 days after the pilot ends, or immediately when a student withdraws consent (then the model is retrained). Attendance records follow KTU's normal record policy.

### 10.3 Application security

| Threat | Control |
| --- | --- |
| Stolen or guessed passwords | scrypt hashing (Werkzeug), 10-character minimum, lockout after 5 failures for 15 minutes, login attempts audited |
| SQL injection | SQLAlchemy parameterised queries only; no string-built SQL |
| Cross-site scripting | Jinja autoescaping on; user data is never marked as safe HTML; Content-Security-Policy header |
| Cross-site request forgery | Flask-WTF CSRF token on every form and every JavaScript POST |
| Session theft | HttpOnly, SameSite=Lax cookies (Secure when HTTPS is used); 30-minute idle timeout; new session ID on login |
| Privilege misuse | `@role_required` on every route plus ownership checks (lecturers only see their own courses); tests try every route with the wrong role |
| Secrets in code | `.env` only; app refuses to start if `SECRET_KEY` is missing or default |
| Information leaks | Generic error pages; detailed errors only in the private log; debug mode off outside development |
| Network exposure | App listens on `127.0.0.1` by default, so other devices on the campus Wi-Fi cannot reach it |
| Camera misuse | Camera only runs during a capture or a running session; an indicator shows when it is on. Wall camera: default password changed, cloud and P2P features turned off, on a cable straight to the laptop or a private network, RTSP password kept in \`.env\` |
| Photo or video spoofing | **Not prevented.** Documented limitation; mitigated only by the lecturer being in the room and by reviewing surprising results |

**Logging:** application log (rotating, 10 files of 5 MB) for errors and events; audit table for who did what. Never logged: passwords, session cookies, email password, images, face crops.

## 11. Development stages, testing and risks

The schedule works back from two fixed dates: the **classroom pilot on 1 to 5 February 2027** and **final submission on Friday 26 February 2027**. Both are working dates until bb confirms the official ones. Each stage ends with a gate: a pass/fail check with evidence. The next stage only starts when the gate passes.

### 11.1 Dated schedule with gates

| Dates | Stage | Main deliverables | Gate: passes only when |
| --- | --- | --- | --- |
| Wed 2 to Sun 6 Dec 2026 | 1. Foundation | Repo structure, config, `.env.example`, docs, camera check script, tests, install guide | App starts on bb's laptop, MySQL runs, camera check prints resolution and FPS, tests pass, code is on GitHub |
| Mon 7 to Sun 13 Dec | 2. Recognition spike (laptop webcam) | Standalone Haar + LBPH scripts, quality checks, first measurements with 3 to 5 volunteers | Measured FPS and first FAR/FRR figures are recorded in `docs/experiments.md` |
| Mon 14 to Sun 20 Dec | 3. Database, 4. Login and roles | All tables and constraints, migrations, login, lockout, admin user pages, audit log | Duplicate tests pass (students, attendance, messages); every route is tested against every role |
| Mon 21 Dec to Sun 3 Jan 2027 (holiday, lighter weeks) | 5. Students, courses, consent; 6. Face enrolment in the app | Forms, search, enrolment, consent records, capture page, training page, model versions | A student can be registered, captured and trained entirely through the app |
| Mon 4 to Sun 17 Jan | 7. Attendance engine + wall camera | Sessions, camera worker, rounds, voting, PRESENT/LATE/ABSENT scoring, review, finalisation; wall camera installed and distance test done | Every rule in 5.3 has a passing test; a 30-minute mock lecture with volunteers produces correct results |
| Mon 18 to Sun 24 Jan | 8. Dashboard and reports, 9. SMS and email | Live view, history, late-arrival reports, CSV export, outbox, SMS and email senders, retries | Test SMS and email delivered; failure tests (no internet, bad number, gateway down) pass |
| Mon 25 to Sun 31 Jan | 10. Integration, security review, pilot readiness | Security checklist, fixes, enrolment of all pilot students, separate validation capture, threshold chosen, dress rehearsal in the real classroom | **Go/no-go for the pilot**: no open critical defects; rehearsal results correct |
| Mon 1 to Fri 5 Feb | Classroom pilot | At least 3 real sessions, with the lecturer checking results against a paper register | All sessions finalised and messages sent; every mismatch with the paper register logged |
| Mon 8 to Fri 19 Feb | 11. Evaluation and documentation | Metrics on held-out test data, performance figures, user guide, install guide, limitations, final report chapters | Every figure in the report comes from a recorded measurement |
| Mon 22 to Fri 26 Feb | Buffer, final review, submission | Demo rehearsal, final fixes, tagged release `v1.0` | Submitted on 26 Feb |

### 11.2 What keeps the schedule on track

- **Weekly checkpoint every Sunday:** I update `PROGRESS.md` with what passed, what slipped and the next week's plan, and send you a short summary.
- **Critical path items** to start now, because they depend on other people: buy the wall camera by **Fri 18 Dec** (so it is installed by **Mon 4 Jan**); request the SMS sender name from the provider by **Fri 11 Dec**; book the pilot classroom and the lecturer by **Fri 18 Dec**; keep the signed consent forms on file before capture in late January.
- **Fallbacks:** if the wall camera is late, Stage 7 continues with the laptop webcam at close range and the distance test moves to the week of 25 Jan. If the sender name is not approved in time, the provider's default sender is used for the pilot. If Stage 7 slips, the Stage 8 screens are cut back to the essentials (live view, review, history) before the pilot date moves.
- **Slip rule:** a gate that fails gets at most 3 extra days. After that, we cut or simplify a feature rather than move the pilot, and I tell you exactly what was cut.
- **Buffer:** the Christmas weeks are planned lighter, and the final week (22 to 26 Feb) has no new features.

Each stage still ends with tests passing, a Git commit, an updated `PROGRESS.md` and a short summary for you.

### 11.2 Testing strategy

- **Unit tests (pytest):** validators, scoring rules (every row of the table in 5.3, including edge cases like a camera failure mid-session), frame voting, preprocessing output size, email retry timing, permission checks.
- **Integration tests:** against a separate MySQL test database, rebuilt per run: duplicate prevention, session start creating rows, finalisation transaction, outbox uniqueness, consent withdrawal.
- **Vision tests:** recorded images instead of a live camera, so tests are repeatable: face present, no face, two faces, blurred, dark.
- **Failure tests:** camera unplugged mid-session, MySQL stopped and restarted, SMTP server refusing or timing out, app restart during a running session.
- **Security tests:** each route with no login, wrong role and another lecturer's session; CSRF missing; SQL and script injection strings in every form.
- **End-to-end:** a scripted walk-through with volunteers: register, capture, train, run a 30-minute mock lecture with a late arrival and an early leaver, review, finalise, check every email.
- **Recognition evaluation:** section 4.5, reported with the date, lighting and distance of each measurement.

### 11.3 Risks and responses

| Risk | Likelihood | Response |
| --- | --- | --- |
| Webcam cannot recognise back rows | High | Measure in stage 2; hybrid check-in; external webcam; review instead of auto-absent |
| Lighting in the classroom differs from enrolment | High | Capture under two lighting conditions; CLAHE; re-enrol on the pilot day if needed |
| `opencv-python` installed instead of contrib, so LBPH is missing | Medium | Pin `opencv-contrib-python-headless` only; startup check fails clearly |
| False PRESENT for a look-alike or photo | Medium | Strict threshold from validation, frame voting, review list; spoofing documented as out of scope |
| Ethics or consent approval delayed | Medium | Start the request now; build and test with volunteers meanwhile |
| Email blocked by campus network or provider | Medium | Outbox keeps everything queued; manual retry; provider is a setting |
| Laptop sleeps or overheats in a 2-hour lecture | Medium | Keep-awake during sessions; measure CPU and temperature in stage 2; lower frame rate if needed |
| Scope creep (student portal, mobile app) | Medium | Out of scope unless approved; logged in the decision log |
| Data loss | Low | Daily database backup and a tested restore |

## 12. Decisions

bb approved the plan on 2 December 2026. Decisions bb did not change use the recommended default. Three items are still open.

| # | Question | Decision | State |
| --- | --- | --- | --- |
| D1 | Where does the camera point? | Wall-mounted IP camera at the front; laptop webcam for testing only | Decided by bb |
| D2 | Verification timing | Round every 5 min, 60 s long; configurable per course | Default |
| D3 | What counts as attended | 60% coverage and seen in one of the last 2 rounds; 20 to 60% goes to review | Default |
| D4 | Late arrivals | LATE is a third result; grace period 10 min, review after 30 min | Decided by bb |
| D5 | How results are sent | SMS to each student, email summary to the lecturer | Decided by bb |
| D6 | Password reset | Admin reset only for the pilot | Default |
| D7 | Consent | All students consented; manual marking only for later withdrawals | Decided by bb |
| D8 | Encryption of face data at rest | Full-disk encryption if possible, otherwise an encrypted folder | Default |
| D9 | Deadline and pilot date | Pilot 1 to 5 Feb 2027, submission 26 Feb 2027 | **Open: confirm the official dates** |
| D10 | Unresolved reviews | Wait for the lecturer, with a reminder after 24 h | Default |
| D11 | SMS provider | Arkesel, mNotify or Hubtel; recommend the one with the easiest sender-name approval and delivery reports | **Open: pick one and buy test credits** |
| D12 | Wall camera model | 4 MP+ RTSP camera with varifocal lens and H.264, per section 5.1 | **Open: buy by 18 Dec** |

**Also needed from bb**

- [ ] Give Claude push access to the GitHub repository (install the Claude GitHub App on `Facial_Attendance_System`).
- [ ] Confirm the official pilot and submission dates.

**Which Claude model to use.** This planning ran on the strongest model available here. For Stages 1 to 2 and the attendance engine (stage 7) and the security review, keep the strongest model. For routine forms, templates and CRUD pages (stages 4, 5, 8) the faster Sonnet model is enough. You switch with the model picker in the Claude app before you send a message; I cannot switch it myself mid-task, and I will remind you at each stage which one fits.
