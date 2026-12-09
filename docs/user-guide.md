# User guide

## Lecturer

1. **Log in** at `http://127.0.0.1:5000` with the account the admin gave you. Use **Show** to check the password,
   then change it under Password.
2. **My courses**: open a course assigned to you and press **Set up session**, or use **Sessions → New session**.
   The course, programme, level and classroom are filled in from the offering.
3. On the session page, **Start session** (up to 10 minutes before the start). The camera turns on and the live view
   shows who has been seen. Students arriving more than 10 minutes after the start are marked LATE; more than
   30 minutes late goes to review.
4. **End session** when class is over. Each student is scored PRESENT, LATE, ABSENT or NEEDS REVIEW.
5. For each NEEDS REVIEW student choose PRESENT, LATE or ABSENT. Changing an automatic result needs a short reason.
6. **Finalise**. Results are locked, each student gets an SMS and you get a summary email.
7. **Reports**: attendance per student for a course, late arrivals, CSV downloads. **Messages**: whether the SMS and
   your email went out, with Retry for failures.

## Admin

- **Users**: create lecturer and admin accounts, deactivate them, reset passwords.
- **Academic setup**: faculties, departments, programmes, levels, academic years and semesters, class groups,
  classrooms, lecturer profiles and course offerings. Imported rows stay marked **Needs check** until confirmed.
- **Courses**: create courses, assign the lecturer, enrol students by index number. Courses and students can also
  be linked to a programme, level and class group.
- **Students**: register, edit, import a UTF-8 CSV (all rows are checked before any are saved), export the
  register as CSV, record or withdraw consent (withdrawal deletes the face images). The student CSV is
  admin-only, audited, and includes the phone number needed for re-import; attendance reports never include phones.
- **Capture** (from a student's page): choose Enrolment, Validation or Test, then follow the on-screen prompts.
- **Model**: train a new version, choose its threshold from Validation images, switch versions.
- **Sessions**: everything a lecturer can do, for every course, plus **Reopen** a finalised session with a reason.
- **Messages**: all messages, Retry, and **Send a test** to check the SMS and email settings.
- **Audit**: who did what and when.

## If something goes wrong

| Problem | What to do |
| --- | --- |
| "Address already in use" when starting | the app is already running in another terminal; use that, or stop it with Ctrl+C |
| Session will not start: no threshold | Model page → Choose threshold |
| Camera lost during a session | plug it back in and click **Resume camera**; the round during the outage does not count against anyone |
| Messages stuck in Waiting | sending is off or the laptop is offline; check `.env` and the internet, they will go out on their own |
| A student says the SMS result is wrong | compare with the paper register; an admin reopens the session with the reason and corrects it |
