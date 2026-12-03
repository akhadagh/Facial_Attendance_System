# Stage 9: SMS results and lecturer emails

When a lecturer clicks **Finalise**, the app puts one SMS per student and one summary email for the lecturer
into the **outbox** (a database table). A background sender, started by `python run.py`, sends them. Sending never
touches attendance data, so a missing internet connection or a broken gateway can never change or block a result.

## Switching it on (`.env`)

| Setting | Values | Meaning |
| --- | --- | --- |
| `SMS_PROVIDER` | empty, `file`, `arkesel` | empty = off (messages wait in the queue); `file` = practice mode, written to `instance/logs/outbox.log` |
| `SMS_API_KEY` | from the Arkesel dashboard | secret: only in `.env` |
| `SMS_SENDER_ID` | e.g. `KTU-ATTEND` (max 11 characters) | must be approved by Arkesel first |
| `EMAIL_PROVIDER` | empty, `file`, `smtp` | as above |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_SECURITY` | `smtp.gmail.com`, `587`, `starttls` | Gmail; `ssl` with port 465 also works |
| `SMTP_USERNAME`, `SMTP_PASSWORD`, `MAIL_FROM` | Gmail address, 16-letter **App Password** | the App Password needs 2-step verification on the Google account |
| `NOTIFY_INTERVAL_SECONDS` | 30 | how often the sender checks the queue |

Restart the app after changing `.env`. The start-up line shows `Messages: SMS: ..., email: ...`.

**Recommended order:** start with `file` for both and finalise a practice session, then read
`instance/logs/outbox.log`. Then switch email to `smtp` and use **Messages → Send a test**. Do the same for SMS once
the Arkesel account, credit and sender ID are ready.

## What the statuses mean

| Status | Meaning |
| --- | --- |
| Waiting (queued) | not tried yet, or that channel is off |
| With gateway (submitted) | Arkesel accepted the SMS; waiting for the delivery report |
| Delivered | the phone network confirmed the SMS reached the phone |
| Sent | the mail server accepted the email (this does **not** prove it was read) |
| Retrying (failed) | it failed; the next try is shown. Retries after 1, 5, 15, 60 and 240 minutes |
| Failed, stopped | 5 tries failed, or a permanent error (wrong number or address). Shown on the dashboard |
| Not delivered | the network gave up on the SMS (phone off for days, number not in use) |

**Retry** (admin, or the lecturer of that session) starts a fresh set of 5 tries. Each message is claimed before it is
sent, so it is never sent twice; a message left half-sent by a crash is sent again after 10 minutes. Every failure
that stops, every retry and every test is in the audit log.

## The texts

SMS (one 160-character message, one credit):

```text
KTU Attendance: Ama Owusu (B202312345), CSC 401, 03 Feb 2027 08:00: LATE (12 min). Queries: your lecturer.
```

Long names are shortened so the SMS always fits. The lecturer email lists every student with their result, arrival
time and minutes late, plus totals. No photos are ever sent.

## Honest limits

- The **Arkesel** connection is written from Arkesel's public API description and tested only against a fake
  gateway. Check it with **Send a test** before the pilot; if Arkesel's reply format differs, the error shows on
  the Messages page.
- Delivery reports are fetched by asking Arkesel (the laptop is not reachable from the internet, so Arkesel
  cannot call us). If Arkesel does not report a status, the SMS stays "With gateway".
- Email "Sent" only means the mail server accepted it.

## Files

`app/notify/senders.py` (providers), `app/notify/outbox.py` (sending rules), `app/workers/notify_worker.py`
(background thread), `app/blueprints/messages.py`, `templates/messages/*`, `tests/test_messages.py` (18 tests).
