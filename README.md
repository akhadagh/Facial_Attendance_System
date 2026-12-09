# KTU Facial Recognition Attendance System

BTech Computer Science final-year project, Koforidua Technical University.

A Flask web application that takes classroom attendance with a camera. **OpenCV Haar Cascade** detects faces,
and the **LBPH** recogniser identifies registered students. During a lecture the system checks the room every few minutes.
At the end it records each student as **PRESENT**, **LATE** or **ABSENT**, and sends uncertain cases to the lecturer for review.
After the lecturer finalises the session, each student receives their result by **SMS**, and the lecturer receives a class summary by **email**.

> **Status:** all buildable stages are implemented; the pilot captures, threshold and mock lecture are pending on the
> laptop. See [PROGRESS.md](PROGRESS.md).

## Documents

| Document | What it covers |
| --- | --- |
| [docs/project-plan.md](docs/project-plan.md) | Approved plan: requirements, architecture, attendance rules, database, security, schedule |
| [docs/database.md](docs/database.md) | The 24 tables, their rules, the MySQL accounts, and setup steps |
| [docs/installation.md](docs/installation.md) | Step-by-step setup on Ubuntu 26.04, with expected output |
| [docs/decisions.md](docs/decisions.md) | Decision log |
| [docs/experiments.md](docs/experiments.md) | Recognition experiments: how to run them and the measured results |
| [docs/image-credits.md](docs/image-credits.md) | Licences and sources for the educational photographs |
| [PROGRESS.md](PROGRESS.md) | What is done, in progress and next |

## Quick start

Full details are in [docs/installation.md](docs/installation.md).

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # then set SECRET_KEY and DB_PASSWORD
python scripts/check_environment.py
python scripts/db_upgrade.py      # then grant rights and seed (see docs/database.md)
python scripts/seed_academics.py
python scripts/check_camera.py
python -m pytest
python run.py               # http://127.0.0.1:5000
```

## Project layout

| Path | Purpose |
| --- | --- |
| `app/__init__.py` | Builds the Flask app (`create_app`), private folders, logging, security headers |
| `app/config.py` | All settings, read from `.env`; refuses unsafe or contradictory values |
| `app/models/` | The 24 database tables and their rules |
| `app/validation.py` | Checks and tidies input: Ghana phone numbers, index numbers, emails, names, course codes |
| `migrations/` | Versioned database schema (Alembic) |
| `app/extensions.py` | Database, migrations, CSRF and login objects |
| `app/blueprints/` | Web routes: login, users, academics, courses, students, sessions, reports, messages, audit |
| `app/vision/` | Camera, Haar detection, preprocessing, quality checks, LBPH, frame voting, metrics. No Flask dependency, so it is tested alone |
| `app/templates/`, `app/static/` | HTML pages and the CSS design tokens |
| `scripts/` | Setup and check tools (environment, camera, MySQL, Git safety hook) and Stage 2 experiment scripts (`spike_*.py`) |
| `tests/` | Automated tests (`python -m pytest`) |
| `docs/` | Plan, installation guide, decision log; more documents are added stage by stage |
| `instance/` | **Private**, never committed: face images, trained model, logs, backups |

## Privacy

This project processes facial images, which are sensitive personal data. Real student images, the trained model, `.env` and
logs are kept in `instance/` and `.env`, which Git ignores. A pre-commit hook (`scripts/git-hooks/pre-commit`) blocks captured image files and `.env` from being committed;
public branding images in `app/static/img/` are allowed. The system cannot detect a printed photo or a video replay of a face. It does not include
anti-spoofing (liveness detection), and this limitation is documented.
