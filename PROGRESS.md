# Project progress

Updated at the end of every stage and every Sunday checkpoint. Full plan: [docs/project-plan.md](docs/project-plan.md).

**Working dates:** classroom pilot 1 to 5 February 2027; submission 26 February 2027 (to be confirmed).

| Stage | Dates | Status |
| --- | --- | --- |
| 1. Foundation | 2 to 6 Dec 2026 | Code done and tested in the cloud on Python 3.14; waiting for bb's laptop checks (gate) |
| 2. Recognition spike | 7 to 13 Dec (started early, 2 Dec) | Code done and tested with synthetic images; waiting for experiments on the laptop |
| 3. Database, 4. Login and roles | 14 to 20 Dec | Not started |
| 5. Students, courses, consent; 6. Face enrolment | 21 Dec to 3 Jan 2027 | Not started |
| 7. Attendance engine + wall camera | 4 to 17 Jan | Not started |
| 8. Dashboard and reports, 9. SMS and email | 18 to 24 Jan | Not started |
| 10. Integration, security review, pilot readiness | 25 to 31 Jan | Not started |
| Classroom pilot | 1 to 5 Feb | Not started |
| 11. Evaluation and documentation | 8 to 19 Feb | Not started |
| Buffer and submission | 22 to 26 Feb | Not started |

## Stage 1: Foundation

**Done (verified in the cloud, Python 3.14.6):**

- Project structure, app factory, settings with validation, security headers, rotating log file.
- Private `instance/` folders created with owner-only permissions.
- `scripts/check_environment.py`, `scripts/check_camera.py`, `scripts/setup_mysql.sql`, pre-commit safety hook.
- 28 automated tests passing.

**Gate still open (needs bb's laptop):** app starts with MySQL, `/health` shows the database OK,
camera check prints resolution and FPS. Follow [docs/installation.md](docs/installation.md).

**Not yet verified:** anything involving the real webcam or MySQL. The cloud machine has neither.

## Stage 2: Recognition spike (laptop camera)

bb decided on 2 Dec to use the laptop camera until the wall camera is bought.

**Done (verified in the cloud with synthetic images, 67 tests passing):**

- Vision engine in `app/vision/`: Haar detector, preprocessing (crop, resize, CLAHE), enrolment quality checks,
  LBPH recogniser with threshold and save/load, frame voting with face tracking, batch-based dataset split, metrics.
- Experiment scripts: `spike_capture.py`, `spike_evaluate.py`, `spike_live.py`; guide in [docs/experiments.md](docs/experiments.md).

**Gate still open (needs the laptop and volunteers):** measured FPS, detection and recognition time, first
threshold, FAR and FRR, recorded in `docs/experiments.md`.

## Open items

- [ ] Give Claude push access to GitHub (install the Claude GitHub App on this repository).
- [ ] Confirm the official pilot and submission dates.
- [ ] Choose the SMS provider and request the sender name by 11 Dec.
- [ ] Buy the wall camera by 18 Dec.
