# Development decision log

Newest first. Each entry says what was decided, by whom, and why.

| Date | Decision | By | Why |
| --- | --- | --- | --- |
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
