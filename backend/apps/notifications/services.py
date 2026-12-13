"""Creating, reading and delivering notifications.

`notify` is idempotent per (recipient, dedupe_key): scheduled reminders can run repeatedly
without flooding anyone. E-mail delivery is a separate, retried step (`send_notification_emails`)
so a mail-server outage never rolls back business work."""

from collections.abc import Iterable
from typing import Any

from django.conf import settings
from django.core.mail import send_mail
from django.db import IntegrityError, models, transaction
from django.utils import timezone, translation

from apps.identity.models import User

from .models import DeliveryStatus, Notification, NotificationPreference

MAX_EMAIL_ATTEMPTS = 3


def _preference(user: User, kind: str) -> tuple[bool, bool]:
    pref = NotificationPreference.objects.filter(user=user, kind=kind).first()
    return (pref.in_app, pref.email) if pref else (True, False)


def notify(
    *,
    recipients: Iterable[User],
    kind: str,
    title: Any,
    body: Any = "",
    link: str = "",
    entity: models.Model | None = None,
    dedupe_key: str = "",
) -> list[Notification]:
    """`title` and `body` may be lazy translations: they are rendered in each recipient's
    preferred language."""
    created: list[Notification] = []
    for user in {u.pk: u for u in recipients if u is not None and u.is_active}.values():
        in_app, email = _preference(user, kind)
        if not in_app and not email:
            continue
        with translation.override(getattr(user, "preferred_language", None) or "es"):
            text_title, text_body = str(title)[:300], str(body)
        row = Notification(
            recipient=user,
            kind=kind,
            title=text_title,
            body=text_body,
            link=link[:300],
            entity_type=f"{entity._meta.app_label}.{entity._meta.model_name}" if entity else "",
            entity_id=str(entity.pk) if entity is not None else "",
            dedupe_key=dedupe_key[:200],
            email_status=DeliveryStatus.PENDING
            if email and user.email
            else DeliveryStatus.NOT_REQUESTED,
            # An e-mail-only preference: the in-app copy is created already read.
            read_at=None if in_app else timezone.now(),
        )
        try:
            with transaction.atomic():
                row.save()
        except IntegrityError:
            continue  # already notified for this dedupe key
        created.append(row)
    return created


def mark_read(*, user: User, ids: list[int] | None = None) -> int:
    qs = Notification.objects.filter(recipient=user, read_at__isnull=True)
    if ids is not None:
        qs = qs.filter(pk__in=ids)
    return qs.update(read_at=timezone.now())


def unread_count(user: User) -> int:
    return Notification.objects.filter(recipient=user, read_at__isnull=True).count()


def set_preference(*, user: User, kind: str, in_app: bool, email: bool) -> NotificationPreference:
    pref, _created = NotificationPreference.objects.update_or_create(
        user=user, kind=kind, defaults={"in_app": in_app, "email": email}
    )
    return pref


def deliver_pending_emails(limit: int = 200) -> dict[str, int]:
    """Send pending e-mails; failures are retried up to MAX_EMAIL_ATTEMPTS and then marked
    failed with the error (no message content or credentials are logged)."""
    stats = {"sent": 0, "failed": 0, "skipped": 0}
    if not getattr(settings, "EMAIL_HOST_CONFIGURED", False) and not settings.DEBUG:
        return stats
    rows = list(
        Notification.objects.select_related("recipient")
        .filter(email_status=DeliveryStatus.PENDING)
        .order_by("created_at")[:limit]
    )
    origin = settings.PUBLIC_ORIGIN
    for row in rows:
        with transaction.atomic():
            locked = (
                Notification.objects.select_for_update(skip_locked=True)
                .filter(pk=row.pk, email_status=DeliveryStatus.PENDING)
                .first()
            )
            if locked is None:
                stats["skipped"] += 1
                continue
            locked.email_attempts += 1
            try:
                send_mail(
                    subject=locked.title,
                    message=f"{locked.body}\n\n{origin}{locked.link}".strip(),
                    from_email=None,
                    recipient_list=[row.recipient.email],
                )
            except Exception as exc:
                locked.email_error = type(exc).__name__[:300]
                if locked.email_attempts >= MAX_EMAIL_ATTEMPTS:
                    locked.email_status = DeliveryStatus.FAILED
                    stats["failed"] += 1
            else:
                locked.email_status = DeliveryStatus.SENT
                locked.email_sent_at = timezone.now()
                locked.email_error = ""
                stats["sent"] += 1
            locked.save()
    return stats
