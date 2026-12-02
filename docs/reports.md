# Stage 8: history, reports and CSV export

## Pages

| Page | Who | What it shows |
| --- | --- | --- |
| **Sessions** (`/sessions/`) | admin, lecturer | Every session, newest first, 50 per page. Filter by course, From/To date and status. Ended and finalised sessions show how many students were present, late, absent and still in review. |
| **Reports → Attendance by student** (`/reports/`) | admin, lecturer | Pick a course (and optional dates). One row per student: sessions, present, late, absent, attendance % and average minutes late. Lowest attendance first. |
| **Reports → Late arrivals** (`/reports/late`) | admin, lecturer | Every LATE record, plus a "most often late" table (times late, total minutes). Filter by course and dates. |
| **Download CSV** | admin, lecturer | On a finalised session (its register), on the attendance report and on the late report. |

Lecturers only see their own sessions and courses; asking for another lecturer's course gives "page not found".

## Rules

- Reports and CSV files count **finalised sessions only**. Before finalising, results can still change in review.
- Attendance % = (present + late) / sessions counted. The colour bands (75% / 50%) are only a visual guide; KTU's
  own rule decides eligibility.
- "To" dates include the whole day.

## Privacy and safety

- CSV files contain index numbers and names, **never phone numbers**.
- Every download is written to the audit log (`report.exported`) with the filters used and the row count.
- Cells starting with `=`, `+`, `-` or `@` get a leading `'` so a spreadsheet never runs them as a formula
  (CSV injection). Files start with a UTF-8 BOM so Excel shows names with accents correctly.

## Files

- `app/services/reports.py`: filters, history, summaries, late report, CSV builders.
- `app/blueprints/reports.py`, `app/templates/reports/*`; history in `app/blueprints/sessions.py` and
  `templates/sessions/list.html`.
- `tests/test_reports.py` (12 tests).
