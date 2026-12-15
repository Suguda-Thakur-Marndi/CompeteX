"""Provider-independent Phase 5 notification infrastructure."""

from app.notifications.provider import (
    BaseEmailProvider,
    DisabledEmailProvider,
    EmailPayload,
    EmailSendResult,
    SMTPEmailProvider,
    build_email_provider,
)
from app.notifications.service import NotificationDispatcher, is_in_quiet_hours

__all__ = [
    "BaseEmailProvider",
    "DisabledEmailProvider",
    "EmailPayload",
    "EmailSendResult",
    "NotificationDispatcher",
    "SMTPEmailProvider",
    "build_email_provider",
    "is_in_quiet_hours",
]
