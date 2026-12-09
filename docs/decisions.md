# Development decision log

Newest first. Each entry says what was decided, by whom, and why.

| Date | Decision | By | Why |
| --- | --- | --- | --- |
| 2026-12-09 | Commit and push the redesigned templates and the unassigned-course fix; guard setup_laptop.sh against unsaved work and install the pre-commit hook | Claude | Protects 22 uncommitted files and stops the setup script from carrying edits onto main |
| 2026-12-09 | Refuse to start a session when the active model contains a withdrawn or deactivated student; exclude non-consenting students from the engine roster; score them for manual review | Claude | A withdrawal must stop recognition immediately, even before the model is retrained |
| 2026-12-09 | Show a clear 503 page and /health schema status when the database is older than the code | Claude | Turns the observed `Unknown column` 500 errors into an actionable upgrade message |
| 2026-12-09 | Add a smoke test that opens every GET page for an admin and a lecturer | Claude | Caught two 500 errors that unit tests missed; the fixture includes an unassigned course |
| 2026-12-09 | Transliterate SMS text to ASCII before measuring its length | Claude | One Ghanaian character switches the SMS to Unicode, where a credit covers only 70 characters |
| 2026-12-09 | Make Haar detection settings configurable and detect on a downscaled copy of large frames | Claude | The 1080p wall camera needs tuning without code edits, and full-size detection would be too slow on the laptop |
| 2026-12-09 | Force TCP for RTSP and set a one-frame camera buffer | Claude | UDP drops packets on school networks and leaves stale frames |
| 2026-12-09 | Raise waitress to 16 threads and cap request bodies at 2 MiB | Claude | Each live/capture preview holds a thread, and oversized uploads should be refused early |
| 2026-12-09 | Use a separate minimum face width for Enrolment and for Validation/Test captures | Claude | Close-up-only validation data would not predict classroom face sizes |
| 2026-12-09 | Require at least 5 non-enrolled people (10 or more better) before suggesting a threshold | Claude | Two strangers do not support a trustworthy false-acceptance claim |
| 2026-12-09 | Document the real-classroom wall-camera protocol in docs/experiments.md | Claude | Leaves every results cell empty until a script measures real images |
| 2026-12-09 | Tighten CSP and cache authenticated HTML with no-store; set MAX_CONTENT_LENGTH | Claude | Student data must not be cached on shared PCs, and uploads should be bounded |
| 2026-12-09 | Correct the PROGRESS.md stage table and merged-PR headings; record the model limitation | Claude | The status table contradicted the detailed sections and the actual merged PRs |
| 2026-12-09 | Add a GitHub Actions workflow that runs pytest and pip-audit | Claude | No automated checks ran on pushes; pip-audit is reported without blocking |
| 2026-12-07 | Use the official KTU logo and a campus photo from ktu.edu.gh, plus inlined Lucide icons (ISC) | Claude | Keeps the app self-contained under the strict CSP; no guessed or stock branding |
| 2026-12-02 | Three MySQL accounts: ktu_app (table-level rights, add-only audit log), ktu_admin (migrations, password never stored), ktu_test (test DB only) | Claude (plan 6, 10.3) | Least privilege; audit trail cannot be altered by the app |
| 2026-12-02 | Lecturers are users with role 'lecturer', not a separate table | Claude (plan 6) | A lecturer has no data an admin lacks; a separate table would duplicate names and emails |
| 2026-12-02 | Tests run on the real MySQL test database when TEST_DATABASE_URL is set, otherwise SQLite | Claude | MySQL enforces CHECK and ENUM rules differently; the integrity guarantees must be proven on MySQL |
| 2026-12-02 | Student email optional; phone number required and unique | Claude, following bb's SMS decision | Results go by SMS |
| 2026-12-02 | Use the laptop webcam until the wall camera is bought | bb | Wall camera to be bought later; CAMERA_SOURCE switches without code changes |
| 2026-12-02 | Stage 2 started before the Stage 1 laptop gate closed | bb ("let's continue") | Stage 2 code can be written while bb sets up the laptop; both gates are checked on the laptop |
| 2026-12-02 | Enrolment crops stored at 200x200 grayscale without CLAHE | Claude | Lets the experiments compare 100 vs 120 px and CLAHE on vs off without recapturing |
| 2026-12-02 | Frame voting: 3 of the last 5 frames of a tracked face | Claude (plan 4.3) | Stops one-frame mistakes from marking anyone |
| 2026-12-02 | Login manager attached in Stage 4, not Stage 1 | Claude | It needs the users table; attaching it earlier would add placeholder code |
| 2026-12-02 | Libraries pinned and tested on Python 3.14 (OpenCV 5.1.0 contrib, Flask 3.1.3, SQLAlchemy 2.1.9) | Claude | bb's laptop runs Python 3.14; versions confirmed to install and pass tests on 3.14.6 |
| 2026-12-02 | Plan approved | bb | Discovery and planning report reviewed |
| 2026-12-02 | Wall-mounted IP camera for classrooms; laptop webcam for testing only | bb | Faces must be captured from a distance |
| 2026-12-02 | LATE added as a third result (grace 10 min, review after 30 min) | bb | Late arrival feature requested |
| 2026-12-02 | Students receive results by SMS; lecturer receives summary by email | bb | Students read SMS more reliably than email |
| 2026-12-02 | All pilot students have consented | bb | Consent recorded per student in the system before capture |
| 2026-12-02 | Working dates: pilot 1 to 5 Feb 2027, submission 26 Feb 2027 | Claude (to be confirmed by bb) | Official dates not yet given |
| 2026-12-02 | Defaults D2, D3, D6, D8, D10 accepted (see plan section 12) | bb | Not changed at approval |
| 2026-12-02 | Haar Cascade + LBPH only; no deep-learning recognition | Approved project scope | Academic scope and hardware |
