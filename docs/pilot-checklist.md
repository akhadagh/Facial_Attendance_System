# Pilot readiness (Stage 10) and pilot week

## A. Before the dress rehearsal

1. Update the laptop: `git checkout main && git pull && source .venv/bin/activate && pip install -r requirements.txt && python scripts/db_upgrade.py && python -m pytest -q` (all tests pass).
2. Courses and lecturers created; every pilot student registered with a correct phone number and consent recorded.
3. **Enrolment** capture for every student (purpose Enrolment), ideally in the classroom with the wall camera.
4. **Validation** capture on another day for every student, plus 2 to 3 people who are not enrolled (Validation only).
5. **Test** capture on a third day, the same way (Test only). Do not look at these results before the threshold is fixed.
6. Model page: **Train and activate**, then **Choose threshold** and save the suggestion.
7. `python scripts/evaluate_model.py --camera "..." --lighting "..." --distance "..."` and keep the file it saves.
8. Messages: set `SMS_PROVIDER` and `EMAIL_PROVIDER`, restart, and use **Send a test** to your own phone and email.
9. Security manual checks in `docs/security-review.md`.

## B. Dress rehearsal (real classroom, volunteers, 30 minutes)

- One volunteer arrives on time, one arrives 15 minutes late, one leaves early, one is absent, one non-enrolled
  person sits in.
- Expected: PRESENT, LATE, NEEDS REVIEW (left early), ABSENT, and the stranger never appears.
- End, review, finalise. Check every SMS and the lecturer email arrive, and the Messages page shows them delivered.

## C. Go / no-go (fill in before 1 Feb)

| Check | Result |
| --- | --- |
| All tests pass on the laptop | |
| Rehearsal results all correct (or every difference explained and fixed) | |
| Test SMS and email received | |
| No open critical defects | |
| Supervisor and KTU data protection approval on file | |
| **Decision (go / no-go), date, who decided** | |

## D. Each pilot session

1. Lecturer creates the session and keeps a **paper register** as usual.
2. Start the session 10 minutes before the class; keep the live view open; End at the end.
3. Review, then compare with the paper register **before** finalising. Download the session CSV.
4. Write every mismatch in the table below, then correct it (lecturer decision) and finalise. If a mistake is found
   after finalising, an admin reopens with the reason, and only the affected students get a correction SMS.

| Session (course, date) | Student index | System said | Paper register | Cause (missed, wrong person, late time) | Fixed how |
| --- | --- | --- | --- | --- | --- |
| | | | | | |

## E. After the pilot

- Reports page: per-student attendance and late arrivals for the report.
- Book the retention purge for 30 days after the last pilot day: `python scripts/purge_biometrics.py`.
- Tag the release: `git tag v1.0 && git push origin v1.0` after the final fixes.
