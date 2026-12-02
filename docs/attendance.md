# Class sessions and the attendance engine (Stage 7)

Covers FR8 (sessions), FR9 (one row per student), FR10 (verification rounds) and FR11 (finalisation), following
plan section 5.

## A lecture, step by step

1. **Create the session**: Sessions, then New session. Pick the course, date, start and end (Ghana time). Lecturers
   can only pick their own courses.
2. **Start the session**, from 10 minutes before the start time. In one database transaction the app creates one
   PENDING attendance row for every active student enrolled in the course, then switches on the camera. It also
   stores the rules in force and the model version with the session, so results can always be explained later.
   Starting is refused, with a plain message, if any of these is true:
   - there is no active model;
   - no recognition threshold is chosen (Model page → Choose threshold, or `RECOGNITION_THRESHOLD` in `.env`);
   - another session is running;
   - the camera is busy with a face capture.
3. **Live view**:
   - the camera preview, with green boxes and first names for confirmed students and grey "Unknown" boxes;
   - the round countdown ("Next check in 3:12") and how many students are checked in;
   - each student's arrival and last-seen time, with a **Late N min** chip as soon as a late student is seen;
   - a red banner if the camera has a problem.
4. **End session**: the camera stops and every student is scored.
5. **Review**: students marked NEEDS REVIEW are listed first, with the reason. Pick PRESENT, LATE or ABSENT for
   each one. Changing an automatic result (for example PRESENT to ABSENT) **requires a reason**.
6. **Finalise**: this is only possible when no reviews are left, and it asks for confirmation first. In one
   transaction the results are locked and the messages are queued: **one SMS per student** and **one summary
   email to the lecturer**. They are sent in Stage 9. A second click cannot queue them twice, because the
   database refuses duplicates.

## How evidence is collected (the engine)

- Faces are detected (Haar) and recognised (LBPH) about 2.5 times per second. A face counts as a student only when
  **3 of the last 5 looks** agree **and** each distance is within the threshold (frame voting).
- **Arrival** is the first confirmed sighting, whenever it happens.
- **Verification rounds**: every `ROUND_INTERVAL_MINUTES` (5), for `ROUND_DURATION_SECONDS` (60). A student confirmed
  during the round is "seen in that round". Seeing them again only updates the same record (best distance, number
  of confirmations). The database also refuses a second record for the same student and round.
- A face recognised as a student who is **not enrolled in this course** is shown as Unknown and never recorded.
- **Camera problem**: the round in progress becomes *invalid*, a red banner appears, and the camera is retried
  every 5 seconds. Rounds missed entirely are recorded as invalid. Invalid rounds don't count for anyone.
- **Suspicious round**: if a round sees fewer than 30% of the students already checked in (with at least 3 checked
  in), it is *degraded* (blocked view or lights off?) and does not count. A note appears on the live page.
- **Database hiccup**: writes are kept in memory and retried with the next write.
- **App restarted mid-lecture**: the session stays "running". Click **Resume camera**. Rounds missed while the app was
  down are recorded as invalid, and numbering continues.
- At the scheduled end time the camera stops by itself. The lecturer then clicks End session.

## Scoring rules (plan section 5.3)

*Coverage* = valid rounds the student was seen in, divided by valid rounds held after they arrived.

| Situation | Result |
| --- | --- |
| Arrived by start + 10 min, coverage of at least 60%, and seen in one of the last 2 valid rounds | PRESENT |
| Arrived 11 to 30 min after the start, same coverage rule | LATE, with the minutes late |
| Arrived more than 30 min after the start | NEEDS REVIEW |
| Coverage between 20% and 60% | NEEDS REVIEW |
| Coverage below 20% | NEEDS REVIEW |
| Not seen in the last 2 valid rounds | NEEDS REVIEW ("left early?") |
| Never recognised | ABSENT |
| Not in the recognition model (no consent or no face images) and never recognised | NEEDS REVIEW ("mark manually") |
| No valid rounds after arrival (camera problem) | NEEDS REVIEW |

All the numbers come from `.env` (`GRACE_PERIOD_MINUTES`, `LATE_LIMIT_MINUTES`, `PRESENT_COVERAGE_PERCENT`,
`REVIEW_COVERAGE_PERCENT`, `ROUND_INTERVAL_MINUTES`, `ROUND_DURATION_SECONDS`). The values used are saved with each
session.

## Access

Admins manage every session. Lecturers see and manage only sessions of courses they teach. Any other session
gives 403, including the live data and the camera preview.

## Audit log entries

`session.created`, `session.cancelled`, `session.started`, `session.ended`, `attendance.decided`, `session.finalised`.

## Files

| File | Job |
| --- | --- |
| `app/attendance/rules.py` | The scoring rules. Pure functions, one test per table row. |
| `app/attendance/engine.py` | The live engine: rounds, voting, arrival, camera loss, degraded rounds. No Flask or database code. |
| `app/workers/camera_worker.py` | Now also keeps a session going through camera failures (retries every 5 s). |
| `app/services/sessions.py` | Create, start, save the evidence (`DbSink`), end and score, decide, finalise. |
| `app/blueprints/sessions.py` | The pages and the live status and preview. |
| `app/static/js/live.js` | Updates the live page every 2 seconds. |
| `tests/test_attendance.py` | 29 tests. |

## Before the first real session

1. Capture **Validation** images (another day) for the enrolled students, and for 2 or 3 people who are not enrolled
   (add them as students with consent, Validation purpose only).
2. On the Model page, open **Choose threshold**, check the table and save the suggested value. Until then, sessions
   refuse to start.
3. Run a 10-minute mock lecture with 2 or 3 volunteers. Check the live view, then End, Review and Finalise.

## Honest limitation

Being recognised in several rounds shows that a student's face was in front of the camera at those moments. It
does not prove they stayed the whole time, and a printed photo or a phone video could fool Haar and LBPH. The
lecturer's review is the safeguard.
