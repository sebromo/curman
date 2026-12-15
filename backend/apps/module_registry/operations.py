"""Operational health of a running installation, for the institution's monitoring.

`manage.py ops_check` runs these checks; a scheduler or monitoring agent alerts on its exit code.
Each check returns (status, detail) with status ok, warn or fail. They read state only."""

import datetime
import shutil
from collections.abc import Callable
from pathlib import Path

from django.conf import settings
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone

from apps.notifications.models import DeliveryStatus, Notification

OK, WARN, FAIL = "ok", "warn", "fail"
Result = tuple[str, str]


def database() -> Result:
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
    executor = MigrationExecutor(connection)
    pending = executor.migration_plan(executor.loader.graph.leaf_nodes())
    if pending:
        return FAIL, f"{len(pending)} migrations not applied (run the migrate service)"
    return OK, "reachable, migrations applied"


def email_delivery(stale_minutes: int = 60) -> Result:
    """Pending e-mails older than the threshold mean send_notification_emails is not running or
    the mail server refuses them; failures in the last day mean messages were lost."""
    now = timezone.now()
    stale = Notification.objects.filter(
        email_status=DeliveryStatus.PENDING,
        created_at__lt=now - datetime.timedelta(minutes=stale_minutes),
    ).count()
    failed = Notification.objects.filter(
        email_status=DeliveryStatus.FAILED, created_at__gte=now - datetime.timedelta(days=1)
    ).count()
    if stale:
        return FAIL, f"{stale} e-mails pending for more than {stale_minutes} min"
    if failed:
        return WARN, f"{failed} e-mails failed in the last 24 h"
    return OK, "no stale or failed e-mails"


def storage(min_free_gb: float = 5.0) -> Result:
    root = Path(settings.PRIVATE_STORAGE_ROOT)
    if not root.is_dir():
        return FAIL, f"private storage {root} does not exist"
    probe = root / ".ops-check"
    try:
        probe.write_bytes(b"ok")
        probe.unlink()
    except OSError as exc:
        return FAIL, f"private storage is not writable: {exc.strerror}"
    free_gb = shutil.disk_usage(root).free / 1024**3
    if free_gb < min_free_gb:
        return WARN, f"{free_gb:.1f} GB free on the private storage volume"
    return OK, f"writable, {free_gb:.1f} GB free"


def configuration() -> Result:
    if settings.DEBUG:
        return FAIL, "DEBUG is on"
    problems = []
    if not settings.ADMINS:
        problems.append("no CURMAN_ADMINS for error e-mails")
    if not getattr(settings, "EMAIL_HOST_CONFIGURED", False):
        problems.append("no outgoing e-mail (CURMAN_EMAIL_HOST)")
    if problems:
        return WARN, "; ".join(problems)
    return OK, "production settings"


CHECKS: dict[str, Callable[[], Result]] = {
    "database": database,
    "email": email_delivery,
    "storage": storage,
    "configuration": configuration,
}


def run(stale_minutes: int = 60, min_free_gb: float = 5.0) -> list[tuple[str, str, str]]:
    checks: dict[str, Callable[[], Result]] = {
        **CHECKS,
        "email": lambda: email_delivery(stale_minutes),
        "storage": lambda: storage(min_free_gb),
    }
    results = []
    for name, check in checks.items():
        try:
            status, detail = check()
        except Exception as exc:  # a broken check is itself a failure to report
            status, detail = FAIL, f"{type(exc).__name__}: {str(exc).splitlines()[0]}"
        results.append((name, status, detail))
    return results
