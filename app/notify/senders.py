"""The small sender interface, and one class per provider.

Every sender returns a SendResult instead of raising, so the outbox code can treat all
providers the same way. Error texts are short and never contain the API key or password.
Tests use fake senders and never spend SMS credits.
"""

from __future__ import annotations

import smtplib
import socket
import ssl
from dataclasses import dataclass
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Protocol

import requests


@dataclass(frozen=True)
class SendResult:
    ok: bool
    provider_id: str | None = None
    error: str | None = None
    permanent: bool = False      # True: retrying cannot help (bad number, unknown mailbox)
    delivered: bool = False      # True: nothing more to wait for (file mode, email accepted)


class SmsSender(Protocol):
    name: str

    def send(self, to: str, text: str) -> SendResult: ...

    def delivery(self, provider_id: str) -> str | None:
        """'delivered', 'undelivered', or None while unknown."""


class EmailSender(Protocol):
    name: str

    def send(self, to: str, subject: str, text: str) -> SendResult: ...


def _short(message: str, secret: str | None = None) -> str:
    if secret:
        message = message.replace(secret, "***")
    return message[:300]


# ---------- practice mode ----------

class FileSender:
    """Writes messages to a log file instead of sending them. Costs nothing; for practice and demos."""

    def __init__(self, path: Path, name: str) -> None:
        self.path, self.name = path, name

    def _write(self, header: str, text: str) -> SendResult:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        with self.path.open("a", encoding="utf-8") as f:
            f.write(f"--- {stamp} {header}\n{text}\n\n")
        return SendResult(ok=True, provider_id=f"file-{stamp}", delivered=True)

    def send(self, to: str, *parts: str) -> SendResult:
        if len(parts) == 2:  # email: subject, text
            return self._write(f"EMAIL to {to}: {parts[0]}", parts[1])
        return self._write(f"SMS to {to}", parts[0])

    def delivery(self, provider_id: str) -> str | None:
        return "delivered"


# ---------- Arkesel (Ghana) ----------

class ArkeselSms:
    """Arkesel SMS API v2. Written from Arkesel's public API description; check it once with the
    'Send test SMS' button on the Messages page before the pilot, because it has not yet been run
    against a real Arkesel account."""

    name = "arkesel"
    SEND_URL = "https://sms.arkesel.com/api/v2/sms/send"
    STATUS_URL = "https://sms.arkesel.com/api/v2/sms/{id}"
    TIMEOUT = 20

    def __init__(self, api_key: str, sender_id: str, http=None) -> None:
        self.api_key, self.sender_id = api_key, sender_id
        self.http = http or requests

    def _headers(self):
        return {"api-key": self.api_key, "Accept": "application/json"}

    def send(self, to: str, text: str) -> SendResult:
        number = to.lstrip("+")  # Arkesel takes 233XXXXXXXXX
        try:
            r = self.http.post(self.SEND_URL, headers=self._headers(), timeout=self.TIMEOUT,
                               json={"sender": self.sender_id, "message": text, "recipients": [number]})
        except (requests.RequestException, OSError) as exc:
            return SendResult(ok=False, error=_short(f"Could not reach Arkesel: {type(exc).__name__}"))
        try:
            data = r.json()
        except ValueError:
            data = {}
        if r.status_code == 200 and str(data.get("status", "")).lower() == "success":
            items = data.get("data") or []
            message_id = next((str(i.get("id")) for i in items if isinstance(i, dict) and i.get("id")), None)
            return SendResult(ok=True, provider_id=message_id)
        reason = _short(str(data.get("message") or f"HTTP {r.status_code}"), self.api_key)
        # 401/403: wrong key or sender name; 402: no credit; 5xx: their side. All can be fixed and retried.
        # 422: the gateway rejected this message itself (for example an invalid number).
        return SendResult(ok=False, error=f"Arkesel refused the message: {reason}", permanent=r.status_code == 422)

    def delivery(self, provider_id: str) -> str | None:
        try:
            r = self.http.get(self.STATUS_URL.format(id=provider_id), headers=self._headers(), timeout=self.TIMEOUT)
            data = r.json().get("data") or {}
        except (requests.RequestException, OSError, ValueError, AttributeError):
            return None
        status = str(data.get("status", "") if isinstance(data, dict) else "").lower()
        if status in ("delivered", "delivrd", "success"):
            return "delivered"
        if status in ("failed", "undelivered", "undeliv", "rejected", "expired"):
            return "undelivered"
        return None


# ---------- SMTP (Gmail or KTU mail) ----------

class SmtpEmail:
    name = "smtp"
    TIMEOUT = 30

    def __init__(self, host: str, port: int, security: str, username: str, password: str, sender: str,
                 smtp_factory=None) -> None:
        self.host, self.port, self.security = host, port, security
        self.username, self.password, self.sender = username, password, sender
        self.smtp_factory = smtp_factory

    def _connect(self):
        if self.smtp_factory:
            return self.smtp_factory(self)
        if self.security == "ssl":
            return smtplib.SMTP_SSL(self.host, self.port, timeout=self.TIMEOUT, context=ssl.create_default_context())
        server = smtplib.SMTP(self.host, self.port, timeout=self.TIMEOUT)
        if self.security == "starttls":
            server.starttls(context=ssl.create_default_context())
        return server

    def send(self, to: str, subject: str, text: str) -> SendResult:
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = self.sender, to, subject
        msg.set_content(text)
        try:
            server = self._connect()
            try:
                if self.username:
                    server.login(self.username, self.password)
                refused = server.send_message(msg)
            finally:
                try:
                    server.quit()
                except Exception:  # noqa: BLE001  (closing a broken connection must not hide the real error)
                    pass
        except smtplib.SMTPRecipientsRefused:
            return SendResult(ok=False, error="The mail server refused this address.", permanent=True)
        except smtplib.SMTPAuthenticationError:
            return SendResult(ok=False, error="The mail server rejected the username or password "
                                              "(for Gmail use an App Password).")
        except (smtplib.SMTPException, OSError, socket.timeout) as exc:
            return SendResult(ok=False, error=_short(f"Could not send email: {type(exc).__name__}: {exc}",
                                                     self.password or None))
        if refused:
            return SendResult(ok=False, error="The mail server refused this address.", permanent=True)
        return SendResult(ok=True, provider_id=msg.get("Message-ID"), delivered=True)


def build_senders(config, instance_path: str) -> tuple[SmsSender | None, EmailSender | None]:
    """The senders chosen in .env. None means that channel is switched off."""
    log = Path(instance_path) / "logs" / "outbox.log"
    sms = {"": None, "file": lambda: FileSender(log, "file"),
           "arkesel": lambda: ArkeselSms(config["SMS_API_KEY"], config["SMS_SENDER_ID"])}[config["SMS_PROVIDER"]]
    email = {"": None, "file": lambda: FileSender(log, "file"),
             "smtp": lambda: SmtpEmail(config["SMTP_HOST"], config["SMTP_PORT"], config["SMTP_SECURITY"],
                                       config["SMTP_USERNAME"], config["SMTP_PASSWORD"], config["MAIL_FROM"])
             }[config["EMAIL_PROVIDER"]]
    return (sms() if sms else None), (email() if email else None)
