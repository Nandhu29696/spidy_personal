"""Sending email (ADR 0054): `off`, `mock` or `smtp`, from SPIDY_EMAIL_PROVIDER.

Callers decide who may be emailed (the person's own verified address only);
this module only sends. `mock` sends nothing: it keeps the message in memory
(`MockSender.outbox`) and reports status "mock", which the app labels.
"""

import asyncio
import dataclasses
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

from app.core.config import get_settings


@dataclasses.dataclass
class Attachment:
    filename: str
    mime_type: str  # e.g. "text/calendar"
    content: bytes


@dataclasses.dataclass
class Email:
    to: str
    subject: str
    text: str
    attachments: list[Attachment] = dataclasses.field(default_factory=list)


class SendFailed(Exception):
    """The provider refused or could not be reached. The message says which, never a secret."""


class MockSender:
    """Sends nothing. For tests and the judge demo."""

    status = "mock"

    def __init__(self) -> None:
        self.outbox: list[Email] = []

    async def send(self, email: Email) -> None:
        self.outbox.append(email)


class SmtpSender:
    status = "sent"

    def __init__(self, *, host: str, port: int, username: str | None, password: str | None, sender: str,
                 use_ssl: bool, timeout: float = 20.0) -> None:
        self._host, self._port, self._username, self._password = host, port, username, password
        self._sender, self._ssl, self._timeout = sender, use_ssl, timeout

    def _message(self, email: Email) -> EmailMessage:
        msg = EmailMessage()
        msg["From"] = formataddr(("SPIDY", self._sender))
        msg["To"] = email.to
        msg["Subject"] = email.subject
        msg["Message-ID"] = make_msgid(domain=self._sender.split("@")[-1])
        msg.set_content(email.text)
        for item in email.attachments:
            main, _, sub = item.mime_type.partition("/")
            msg.add_attachment(item.content, maintype=main, subtype=sub or "octet-stream", filename=item.filename)
        return msg

    def _send_now(self, msg: EmailMessage) -> None:
        context = ssl.create_default_context()
        if self._ssl:
            server: smtplib.SMTP = smtplib.SMTP_SSL(self._host, self._port, timeout=self._timeout, context=context)
        else:
            server = smtplib.SMTP(self._host, self._port, timeout=self._timeout)
        with server:
            if not self._ssl:
                server.starttls(context=context)
            if self._username:
                server.login(self._username, self._password or "")
            server.send_message(msg)

    async def send(self, email: Email) -> None:
        msg = self._message(email)
        try:
            await asyncio.to_thread(self._send_now, msg)
        except smtplib.SMTPAuthenticationError as exc:
            raise SendFailed("the mailbox refused the sign-in") from exc
        except smtplib.SMTPRecipientsRefused as exc:
            raise SendFailed("the mailbox refused the address") from exc
        except (smtplib.SMTPException, OSError) as exc:
            raise SendFailed(f"could not send ({type(exc).__name__})") from exc


_override: object | None = None
_overridden = False


def set_email_sender(sender) -> None:
    """For tests: use `sender` (None means off), whatever the settings say."""
    global _override, _overridden
    _override, _overridden = sender, True


def reset_email_sender() -> None:
    global _override, _overridden
    _override, _overridden = None, False


_mock = MockSender()


def get_email_sender() -> MockSender | SmtpSender | None:
    """The configured sender, or None when email is off."""
    if _overridden:
        return _override  # type: ignore[return-value]
    settings = get_settings()
    if settings.email_provider == "mock":
        return _mock
    if settings.email_provider == "smtp" and settings.smtp_host and settings.email_from:
        if settings.deployment == "judge_demo" and not settings.email_in_demo:
            return _mock
        return SmtpSender(host=settings.smtp_host, port=settings.smtp_port, username=settings.smtp_username,
                          password=settings.smtp_password, sender=settings.email_from, use_ssl=settings.smtp_ssl)
    return None
