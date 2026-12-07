# User guide

## Lecturer

1. **Log in** at `http://127.0.0.1:5000` with the account the admin gave you. Change your password under Password.
2. **Sessions → New session**: choose your course, date, start and end time.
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
- **Courses**: create courses, assign the lecturer, enrol students by index number.
- **Students**: register, edit, record or withdraw consent (withdrawal deletes the face images).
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
