"""E-mail backend used when no SMTP host is configured.

Sending is guarded upstream (password reset is disabled and notification delivery is skipped
without ``CURMAN_EMAIL_HOST``). Anything that still tries to send fails loudly instead of the
message silently disappearing, as it would with Django's in-memory or dummy backends.
"""

from collections.abc import Sequence

from django.core.exceptions import ImproperlyConfigured
from django.core.mail.backends.base import BaseEmailBackend
from django.core.mail.message import EmailMessage


class DisabledEmailBackend(BaseEmailBackend):
    def send_messages(self, email_messages: Sequence[EmailMessage]) -> int:
        if not email_messages:
            return 0
        raise ImproperlyConfigured(
            "E-mail is not configured: set CURMAN_EMAIL_HOST to send e-mail."
        )
