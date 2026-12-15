"""Provider-independent notification dispatchers and SMTP email delivery."""

from __future__ import annotations

import asyncio
import logging
import smtplib
from abc import ABC, abstractmethod
from dataclasses import dataclass
from email.message import EmailMessage as StdEmailMessage
from typing import Literal

from app.core.config import Settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class EmailPayload:
    """Outbound email payload without embedded provider credentials."""

    to_email: str
    subject: str
    body_text: str


@dataclass(frozen=True, slots=True)
class EmailSendResult:
    """Outcome of a notification email send attempt."""

    status: Literal["delivered", "failed", "unavailable"]
    error: str | None = None


class BaseEmailProvider(ABC):
    """Abstract interface for configurable email notification providers."""

    @abstractmethod
    def is_configured(self) -> bool:
        """Return True if credentials and host settings are ready for delivery."""

    @abstractmethod
    def provider_name(self) -> str:
        """Human-readable provider identifier without secret values."""

    @abstractmethod
    async def send(self, payload: EmailPayload) -> EmailSendResult:
        """Dispatch a single email notification asynchronously."""


class DisabledEmailProvider(BaseEmailProvider):
    """Explicit unconfigured email provider reporting 'unavailable' cleanly."""

    def is_configured(self) -> bool:
        return False

    def provider_name(self) -> str:
        return "unconfigured"

    async def send(self, payload: EmailPayload) -> EmailSendResult:
        _ = payload
        return EmailSendResult(
            status="unavailable",
            error=(
                "Email provider not configured (set SMTP_ENABLED=true, SMTP_HOST, SMTP_FROM_EMAIL)."
            ),
        )


class SMTPEmailProvider(BaseEmailProvider):
    """Configurable SMTP notification provider never logging credentials."""

    def __init__(self, settings: Settings) -> None:
        self._enabled = settings.smtp_enabled
        self._host = (settings.smtp_host or "").strip()
        self._port = int(settings.smtp_port)
        self._username = settings.smtp_username
        self._password = settings.smtp_password
        self._from_email = (settings.smtp_from_email or "").strip()
        self._use_tls = settings.smtp_use_tls
        self._timeout = float(settings.smtp_timeout_seconds)

    def is_configured(self) -> bool:
        return bool(self._enabled and self._host and self._from_email)

    def provider_name(self) -> str:
        return "smtp" if self.is_configured() else "unconfigured"

    async def send(self, payload: EmailPayload) -> EmailSendResult:
        if not self.is_configured():
            return EmailSendResult(
                status="unavailable",
                error="SMTP email delivery is disabled or missing host/sender configuration.",
            )

        msg = StdEmailMessage()
        msg["From"] = self._from_email
        msg["To"] = payload.to_email
        msg["Subject"] = payload.subject
        msg.set_content(payload.body_text)

        try:
            await asyncio.to_thread(self._send_sync, msg)
            return EmailSendResult(status="delivered")
        except (OSError, smtplib.SMTPException) as exc:
            logger.warning(
                "SMTP delivery failed cleanly without leaking secrets: %s", type(exc).__name__
            )
            return EmailSendResult(status="failed", error=f"{type(exc).__name__}: {exc}")

    def _send_sync(self, msg: StdEmailMessage) -> None:
        with smtplib.SMTP(self._host, self._port, timeout=self._timeout) as client:
            if self._use_tls:
                client.starttls()
            if self._username and self._password:
                client.login(self._username, self._password)
            client.send_message(msg)


def build_email_provider(settings: Settings) -> BaseEmailProvider:
    """Instantiate configured email provider cleanly from Settings."""
    provider = SMTPEmailProvider(settings)
    if provider.is_configured():
        return provider
    return DisabledEmailProvider()
