# Development decision log

Newest first. Each entry says what was decided, by whom, and why.

| Date | Decision | By | Why |
| --- | --- | --- | --- |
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
