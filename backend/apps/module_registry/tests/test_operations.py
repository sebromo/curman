"""Operations checks for monitoring, JSON logs and error e-mails without local variables."""

import datetime
import io
import json
import logging
import sys
from pathlib import Path
from typing import Any

import pytest
from django.core import mail
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import RequestFactory, override_settings
from django.utils import timezone
from django.utils.log import AdminEmailHandler

from apps.identity.models import User
from apps.module_registry import operations
from apps.notifications.models import Notification
from common.logging import JsonFormatter

pytestmark = pytest.mark.django_db
PRODUCTION_LIKE: dict[str, Any] = {
    "DEBUG": False,
    "ADMINS": ["ops@example.org"],
    "EMAIL_HOST_CONFIGURED": True,
}


def test_healthy_installation_passes(tmp_path: Path) -> None:
    with override_settings(PRIVATE_STORAGE_ROOT=tmp_path, **PRODUCTION_LIKE):
        out = io.StringIO()
        call_command("ops_check", "--json", "--min-free-gb", "0", stdout=out)
    results = {r["check"]: r["status"] for r in json.loads(out.getvalue())}
    assert results == {"database": "ok", "email": "ok", "storage": "ok", "configuration": "ok"}


def test_stale_email_and_missing_storage_fail(make_user: Any, tmp_path: Path) -> None:
    user: User = make_user("someone")
    row = Notification.objects.create(
        recipient=user, kind="assignment", title="x", email_status="pending"
    )
    Notification.objects.filter(pk=row.pk).update(
        created_at=timezone.now() - datetime.timedelta(hours=3)
    )
    with override_settings(PRIVATE_STORAGE_ROOT=tmp_path / "missing", **PRODUCTION_LIKE):
        results = {name: status for name, status, _ in operations.run()}
        with pytest.raises(CommandError) as failed:
            call_command("ops_check", stdout=io.StringIO())
    assert results["email"] == "fail" and results["storage"] == "fail"
    assert failed.value.returncode == 1


def test_warnings_fail_only_in_strict_mode(make_user: Any, tmp_path: Path) -> None:
    user: User = make_user("someone")
    Notification.objects.create(recipient=user, kind="assignment", title="x", email_status="failed")
    with override_settings(PRIVATE_STORAGE_ROOT=tmp_path, **PRODUCTION_LIKE):
        call_command("ops_check", "--min-free-gb", "0", stdout=io.StringIO())
        with pytest.raises(CommandError) as strict:
            call_command("ops_check", "--strict", "--min-free-gb", "0", stdout=io.StringIO())
    assert strict.value.returncode == 2


def test_debug_on_fails_configuration() -> None:
    with override_settings(DEBUG=True):
        assert operations.configuration()[0] == "fail"


def test_json_log_lines() -> None:
    record = logging.LogRecord("curman", logging.WARNING, __file__, 1, "hello %s", ("you",), None)
    record.request_id = "abc"
    entry = json.loads(JsonFormatter().format(record))
    assert entry["message"] == "hello you" and entry["request_id"] == "abc"
    assert entry["level"] == "WARNING"


@override_settings(ADMINS=["ops@example.org"], DEBUG=False)
def test_error_mail_leaves_out_local_variables() -> None:
    password = "s3cret-value-never-mailed"
    try:
        raise RuntimeError("boom")
    except RuntimeError:
        exc_info = sys.exc_info()
    assert password
    request = RequestFactory().get("/api/v1/boom/")
    record = logging.LogRecord(
        "django.request", logging.ERROR, __file__, 1, "Internal Server Error", (), exc_info
    )
    record.request = request
    record.status_code = 500
    AdminEmailHandler(include_html=False).emit(record)
    assert len(mail.outbox) == 1
    body = mail.outbox[0].body
    assert "RuntimeError" in body and "s3cret-value-never-mailed" not in body
