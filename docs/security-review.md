# Security and privacy review (Stage 10)

Each control from plan section 10 with the evidence that it works. "Test" means an automated test that runs
with `python -m pytest`; "Manual" means a check bb does on the pilot laptop and ticks here with the date.

## Application security (plan 10.3)

| Threat | Control | Evidence |
| --- | --- | --- |
| Stolen or guessed passwords | scrypt hashes, 10+ characters, lockout after 5 failures for 15 min, logins audited | Test: `tests/test_auth.py` (lockout, hashing, inactive accounts) |
| SQL injection | SQLAlchemy parameterised queries only, no string-built SQL | Test: `tests/test_finish.py::test_hostile_text_is_stored_safely_and_escaped` sends `' OR '1'='1` and `DROP TABLE` to every list page and form |
| Cross-site scripting | Jinja autoescaping, no `|safe` on user data, Content-Security-Policy without inline scripts (inline style attributes are allowed for the design system) | Test: the same hostile-text test (`<script>` never comes back raw), `test_security_headers_on_every_page` |
| Spreadsheet formula injection | CSV cells starting with `= + - @` are prefixed with `'` | Test: `tests/test_reports.py::test_csv_is_safe_for_spreadsheets` |
| Cross-site request forgery | Flask-WTF token on every form and JavaScript POST | Test: `tests/test_auth.py` (missing token gives 400) |
| Session theft | HttpOnly, SameSite=Lax cookies, Secure when `HTTPS_ENABLED=1`, 30-minute idle timeout, new session on login | Test: `tests/test_auth.py`; config in `app/config.py` |
| Privilege misuse | `@role_required` on every route plus ownership checks | Test: `tests/test_auth.py` route x role matrix covers every route automatically, including new ones; lecturer-scope tests in reports, messages, sessions |
| Open redirect | `next=` and `back=` only accept paths of this app | Test: `tests/test_auth.py`, `tests/test_messages.py` (`//evil.example` refused) |
| Secrets in code | `.env` only; the app refuses to start with a missing or placeholder `SECRET_KEY`; API key and SMTP password never appear in error messages or the audit log | Test: `tests/test_config.py`, `tests/test_messages.py::test_arkesel_errors_never_leak_the_key`, audit forbids keys like `password`, `api_key` |
| Information leaks | Generic error pages, details only in the private log, debug off | Test: `tests/test_app.py` |
| Network exposure | Listens on 127.0.0.1 by default | `run.py` (`APP_HOST`) |
| Duplicate records or messages | Unique keys: one attendance row per student per session, one message per recipient per session; messages claimed before sending | Test: `tests/test_attendance.py`, `tests/test_messages.py::test_pass_sends_everything_once` |
| Changing finalised results | Locked after finalising; only an admin can reopen, with a reason in the audit log | Test: `tests/test_finish.py` reopen tests |
| Photo or video spoofing | **Not prevented** (LBPH cannot tell a photo from a face) | Documented in `docs/limitations.md`; the lecturer is in the room and reviews surprising results |

## Biometric data (plan 10.2)

| Control | Evidence |
| --- | --- |
| Capture only with recorded consent | Test: `tests/test_enrolment.py::test_capture_needs_consent_and_an_active_student` |
| Withdrawal deletes images and old model files | Test: `tests/test_students.py`, `tests/test_enrolment.py::test_withdrawal_purges_old_model_files_on_retraining` |
| Images outside the web folder, random names, admin-only and audited view | Test: `tests/test_enrolment.py::test_face_images_are_admin_only_and_logged` |
| Never committed to Git | `.gitignore` plus `scripts/git-hooks/pre-commit` (blocks captured images, models and `.env`; public branding images under `app/static/img/` are allowed) |
| Attendance and report exports contain no phone numbers or images; the admin-only student CSV includes the phone number needed for re-import and is audited | Test: `tests/test_reports.py`, `tests/test_students.py`; evaluation report holds counts only (`tests/test_finish.py`) |
| Retention: delete everything 30 days after the pilot | `python scripts/purge_biometrics.py`; Test: `tests/test_finish.py::test_purge_deletes_all_images_and_models_but_keeps_records` |

## Manual checks on the pilot laptop (bb ticks with the date)

- [ ] `git config core.hooksPath scripts/git-hooks` is set (setup script does this), and `git status` shows no images.
- [ ] `.env` has a long random `SECRET_KEY` and is readable only by you: `ls -l .env` shows `-rw-------`.
- [ ] `instance/` is `drwx------`.
- [ ] Disk encryption on, or the encrypted-folder fallback (decision D8).
- [ ] The app is opened only at `http://127.0.0.1:5000` (not shared on the campus Wi-Fi).
- [ ] Wall camera: default password changed, cloud/P2P off, RTSP password only in `.env`.
- [ ] Supervisor approval and KTU's data protection office confirmation are on file; signed consent forms are filed.
- [ ] A date is booked for `scripts/purge_biometrics.py` (30 days after the pilot).
