"""Working through the outbox: send, record the result, retry with back-off (plan section 7).

Rules:
* Picks rows that are QUEUED, or FAILED with next_attempt_at in the past and attempts left.
* Each row is marked SENDING and committed before the provider is called, so two passes can
  never send the same row twice. Rows stuck in SENDING for 10 minutes (a crash) go back to QUEUED.
* SMS accepted by the gateway -> SUBMITTED, later DELIVERED or UNDELIVERED from the delivery report.
  Email accepted by the mail server -> SENT (this does not prove it was read).
* Failure -> FAILED, attempts + 1, retry after 1, 5, 15, 60, 240 minutes; after 5 attempts it stops
  and waits for a person to press Retry. Permanent errors (bad number or address) stop at once.
* A channel that is switched off (provider empty) leaves its messages QUEUED: nothing is lost.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from ..extensions import db
from ..models import (Channel, ClassSession, Course, NotificationOutbox, NotificationStatus, User, audit, utcnow)
from .senders import EmailSender, SendResult, SmsSender

BACKOFF_MINUTES = (1, 5, 15, 60, 240)
MAX_ATTEMPTS = len(BACKOFF_MINUTES)
STUCK_AFTER = timedelta(minutes=10)
DELIVERY_CHECK_AFTER = timedelta(minutes=2)
DELIVERY_GIVE_UP_AFTER = timedelta(hours=48)
BATCH = 50

PROBLEM = (NotificationStatus.FAILED, NotificationStatus.UNDELIVERED)


@dataclass
class PassReport:
    sent: int = 0
    failed: int = 0
    delivered: int = 0
    undelivered: int = 0
    reclaimed: int = 0
    skipped_channels: list[str] = field(default_factory=list)


def email_subject(row: NotificationOutbox) -> str:
    session = db.session.get(ClassSession, row.session_id)
    course = db.session.get(Course, session.course_id)
    return f"Attendance summary: {course.code}, {session.scheduled_start:%d %b %Y %H:%M}"


def _due(channel: Channel, now: datetime):
    return db.session.scalars(
        db.select(NotificationOutbox)
        .where(NotificationOutbox.channel == channel,
               db.or_(NotificationOutbox.status == NotificationStatus.QUEUED,
                      db.and_(NotificationOutbox.status == NotificationStatus.FAILED,
                              NotificationOutbox.attempts < MAX_ATTEMPTS,
                              NotificationOutbox.next_attempt_at <= now)))
        .order_by(NotificationOutbox.next_attempt_at, NotificationOutbox.id).limit(BATCH)).all()


def reclaim_stuck(now: datetime) -> int:
    rows = db.session.scalars(db.select(NotificationOutbox).where(
        NotificationOutbox.status == NotificationStatus.SENDING,
        NotificationOutbox.updated_at < now - STUCK_AFTER)).all()
    for row in rows:
        # Back in the queue. It may or may not have gone out before the crash; sending again is
        # the safer choice for an attendance result (the plan's "retried, not lost").
        row.status, row.next_attempt_at = NotificationStatus.QUEUED, now
        row.last_error = "Interrupted while sending (the app stopped?). Sent again."
    db.session.commit()
    return len(rows)


def _record(row: NotificationOutbox, result: SendResult, now: datetime) -> bool:
    row.attempts += 1
    if result.ok:
        row.provider_message_id = (result.provider_id or "")[:100] or None
        row.sent_at, row.last_error = now, None
        if row.channel == Channel.EMAIL:
            row.status = NotificationStatus.SENT
        else:
            row.status = NotificationStatus.DELIVERED if result.delivered else NotificationStatus.SUBMITTED
        return True
    row.status = NotificationStatus.FAILED
    row.last_error = (result.error or "Unknown error")[:500]
    if result.permanent or row.attempts >= MAX_ATTEMPTS:
        row.attempts = max(row.attempts, MAX_ATTEMPTS)  # no more automatic tries
        audit("notification.failed", entity="notification", entity_id=row.id,
              details={"channel": row.channel.value, "attempts": row.attempts, "permanent": result.permanent})
    else:
        row.next_attempt_at = now + timedelta(minutes=BACKOFF_MINUTES[row.attempts - 1])
    return False


def _send_one(row: NotificationOutbox, sms: SmsSender | None, email: EmailSender | None) -> SendResult:
    try:
        if row.channel == Channel.SMS:
            return sms.send(row.recipient, row.body or "")
        return email.send(row.recipient, email_subject(row), row.body or "")
    except Exception as exc:  # noqa: BLE001  (a bug in one provider must not stop the other messages)
        return SendResult(ok=False, error=f"Unexpected error: {type(exc).__name__}")


def run_pass(sms: SmsSender | None, email: EmailSender | None, now: datetime | None = None) -> PassReport:
    """One pass of the background sender. Safe to call at any time."""
    now = now or utcnow()
    report = PassReport(reclaimed=reclaim_stuck(now))
    for channel, sender in ((Channel.SMS, sms), (Channel.EMAIL, email)):
        if sender is None:
            report.skipped_channels.append(channel.value)
            continue
        for row in _due(channel, now):
            # Claim the row first, so nothing else can send it at the same time.
            claimed = db.session.execute(
                db.update(NotificationOutbox).where(NotificationOutbox.id == row.id,
                                                    NotificationOutbox.status == row.status)
                .values(status=NotificationStatus.SENDING, updated_at=now)).rowcount
            db.session.commit()
            if not claimed:
                continue
            db.session.refresh(row)
            ok = _record(row, _send_one(row, sms, email), now)
            db.session.commit()
            report.sent += ok
            report.failed += not ok
    if sms is not None:
        report.delivered, report.undelivered = check_deliveries(sms, now)
    return report


def check_deliveries(sms: SmsSender, now: datetime) -> tuple[int, int]:
    """Ask the gateway what happened to SMS it accepted a little while ago."""
    rows = db.session.scalars(db.select(NotificationOutbox).where(
        NotificationOutbox.channel == Channel.SMS, NotificationOutbox.status == NotificationStatus.SUBMITTED,
        NotificationOutbox.provider_message_id.is_not(None),
        NotificationOutbox.sent_at <= now - DELIVERY_CHECK_AFTER,
        NotificationOutbox.sent_at >= now - DELIVERY_GIVE_UP_AFTER).limit(BATCH)).all()
    delivered = undelivered = 0
    for row in rows:
        try:
            outcome = sms.delivery(row.provider_message_id)
        except Exception:  # noqa: BLE001
            outcome = None
        if outcome == "delivered":
            row.status, delivered = NotificationStatus.DELIVERED, delivered + 1
        elif outcome == "undelivered":
            row.status, undelivered = NotificationStatus.UNDELIVERED, undelivered + 1
            row.last_error = "The network could not deliver this SMS (phone off for days, or number not in use)."
    db.session.commit()
    return delivered, undelivered


# ---------- people's actions ----------

def can_see(user: User, row: NotificationOutbox) -> bool:
    if user.is_admin:
        return True
    session = db.session.get(ClassSession, row.session_id)
    return session is not None and session.lecturer_id == user.id


def retry(row: NotificationOutbox, *, actor: User, ip: str | None = None) -> None:
    """Send a failed or undelivered message again, with a fresh set of attempts."""
    if row.status not in PROBLEM:
        raise ValueError("Only failed or undelivered messages can be retried.")
    previous = row.status
    row.status, row.attempts, row.next_attempt_at = NotificationStatus.QUEUED, 0, utcnow()
    audit("notification.retried", user_id=actor.id, entity="notification", entity_id=row.id,
          details={"from": previous.value, "channel": row.channel.value}, ip_address=ip)
    db.session.commit()


def counts(session_id: int | None = None, user: User | None = None) -> dict[str, int]:
    query = db.select(NotificationOutbox.status, db.func.count()).group_by(NotificationOutbox.status)
    if session_id is not None:
        query = query.where(NotificationOutbox.session_id == session_id)
    if user is not None and not user.is_admin:
        query = query.join(ClassSession, NotificationOutbox.session_id == ClassSession.id).where(
            ClassSession.lecturer_id == user.id)
    return {status.value: n for status, n in db.session.execute(query)}


def needs_attention(user: User) -> int:
    """Messages that have stopped trying and need a person: shown on the dashboard."""
    query = (db.select(db.func.count()).select_from(NotificationOutbox)
             .where(db.or_(NotificationOutbox.status == NotificationStatus.UNDELIVERED,
                           db.and_(NotificationOutbox.status == NotificationStatus.FAILED,
                                   NotificationOutbox.attempts >= MAX_ATTEMPTS))))
    if not user.is_admin:
        query = query.join(ClassSession, NotificationOutbox.session_id == ClassSession.id).where(
            ClassSession.lecturer_id == user.id)
    return db.session.scalar(query)
