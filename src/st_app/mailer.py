"""Outgoing email (stdlib smtplib). Configured by SMTP_* environment variables.

Without SMTP_HOST the message is written to a local outbox folder (ST_MAIL_OUTBOX, default ``.st_mail``) and the
link is logged, so invitations and password resets still work on a developer machine. Delivery failures never
leak to the caller as a 500: the result says whether the message was SENT, written to the OUTBOX or FAILED.
"""
from __future__ import annotations

import logging
import os
import re
import smtplib
import ssl
from dataclasses import dataclass
from datetime import UTC, datetime
from email.message import EmailMessage
from pathlib import Path

logger = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class MailResult:
    status: str  # SENT | OUTBOX | FAILED
    detail: str = ""


def _setting(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


def configured() -> bool:
    return bool(_setting("SMTP_HOST"))


def app_url() -> str:
    return _setting("ST_APP_URL", "http://localhost:5173").rstrip("/")


def send(to: str, subject: str, text: str) -> MailResult:
    """Never raises: every failure becomes MailResult('FAILED')."""
    try:
        return _send(to, subject, text)
    except Exception as exc:  # noqa: BLE001 - mail must never break the calling request
        logger.error("email to %s failed: %s", to, exc)
        return MailResult("FAILED", type(exc).__name__)


def _send(to: str, subject: str, text: str) -> MailResult:
    message = EmailMessage()
    message["From"] = _setting("SMTP_FROM", "Secure Token <no-reply@localhost>")
    message["To"] = to
    message["Subject"] = subject
    message.set_content(text)
    if not configured():
        outbox = Path(_setting("ST_MAIL_OUTBOX", str(ROOT / ".st_mail")))
        outbox.mkdir(parents=True, exist_ok=True)
        path = outbox / f"{datetime.now(UTC):%Y%m%dT%H%M%S%f}-{re.sub(r'[^A-Za-z0-9._-]', '_', to)}.eml"
        path.write_bytes(bytes(message))
        logger.warning("SMTP is not configured; email to %s written to %s", to, path)
        return MailResult("OUTBOX", str(path))
    host, port = _setting("SMTP_HOST"), int(_setting("SMTP_PORT", "587"))
    security = _setting("SMTP_SECURITY", "starttls").lower()  # starttls | ssl | none
    timeout = float(_setting("SMTP_TIMEOUT_SECONDS", "20"))
    try:
        context = ssl.create_default_context()
        if security == "ssl":
            client: smtplib.SMTP = smtplib.SMTP_SSL(host, port, timeout=timeout, context=context)
        else:
            client = smtplib.SMTP(host, port, timeout=timeout)
        with client:
            if security == "starttls":
                client.starttls(context=context)
            if _setting("SMTP_USERNAME"):
                client.login(_setting("SMTP_USERNAME"), _setting("SMTP_PASSWORD"))
            client.send_message(message)
        return MailResult("SENT")
    except (OSError, smtplib.SMTPException) as exc:
        logger.error("SMTP delivery to %s failed: %s", to, exc)
        return MailResult("FAILED", type(exc).__name__)


def send_invitation(to: str, project_name: str, role: str, inviter: str, token: str) -> MailResult:
    link = f"{app_url()}/?invitation={token}"
    return send(to, f"You're invited to {project_name} on Secure Token",
                f"{inviter} invited you to join {project_name} as {role}.\n\nAccept the invitation:\n{link}\n\n"
                "The link expires in 48 hours. If you did not expect this email you can ignore it.\n")


def send_password_reset(to: str, token: str) -> MailResult:
    link = f"{app_url()}/?reset={token}"
    return send(to, "Reset your Secure Token password",
                f"Someone asked to reset the password for {to}.\n\nChoose a new password:\n{link}\n\n"
                "The link works once and expires in 30 minutes. If this was not you, ignore this email.\n")


def send_mfa_enabled(to: str) -> MailResult:
    return send(to, "Two-factor sign-in was turned on",
                f"Two-factor sign-in (authenticator app) is now required for {to}.\n"
                "If you did not do this, reset your password and contact your project owner.\n")
