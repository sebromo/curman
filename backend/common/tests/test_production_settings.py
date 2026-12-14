import os
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[2]

VALID_ENV = {
    "DJANGO_SETTINGS_MODULE": "config.settings.production",
    "DJANGO_SECRET_KEY": "k" * 60,
    "DJANGO_ALLOWED_HOSTS": "quality.example.org",
    "DJANGO_CSRF_TRUSTED_ORIGINS": "https://quality.example.org",
    "CURMAN_DB_PASSWORD": "not-a-real-password",
}


def load_production_settings(**overrides: str) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("DJANGO_", "CURMAN_"))}
    env.update(VALID_ENV | overrides)
    code = "import django.conf as c; print(c.settings.SESSION_COOKIE_SECURE)"
    return subprocess.run(  # noqa: S603
        [sys.executable, "-c", code], cwd=BACKEND_DIR, env=env, capture_output=True, text=True
    )


def test_valid_production_configuration_enables_secure_cookies() -> None:
    result = load_production_settings()
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "True"


@pytest.mark.parametrize(
    ("override", "expected_message"),
    [
        ({"DJANGO_SECRET_KEY": "short"}, "DJANGO_SECRET_KEY"),
        ({"DJANGO_SECRET_KEY": "insecure-" + "x" * 60}, "DJANGO_SECRET_KEY"),
        ({"DJANGO_ALLOWED_HOSTS": "*"}, "DJANGO_ALLOWED_HOSTS"),
        ({"DJANGO_CSRF_TRUSTED_ORIGINS": ""}, "DJANGO_CSRF_TRUSTED_ORIGINS"),
        ({"CURMAN_DB_PASSWORD": ""}, "CURMAN_DB_PASSWORD"),
    ],
)
def test_insecure_production_configuration_is_rejected(
    override: dict[str, str], expected_message: str
) -> None:
    result = load_production_settings(**override)
    assert result.returncode != 0
    assert expected_message in result.stderr


def test_deploy_check_reports_no_errors() -> None:
    """`manage.py check --deploy` must not report errors for a valid production configuration
    (warnings such as HSTS preload are institutional decisions and allowed)."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("DJANGO_", "CURMAN_"))}
    env.update(VALID_ENV)
    result = subprocess.run(
        [sys.executable, "manage.py", "check", "--deploy", "--fail-level", "ERROR"],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_production_sends_a_csp_and_does_not_route_the_admin() -> None:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("DJANGO_", "CURMAN_"))}
    env.update(VALID_ENV)
    code = (
        "import django; django.setup()\n"
        "from django.test import Client\n"
        "c = Client(HTTP_HOST='quality.example.org')\n"
        "live = c.get('/api/health/', secure=True)\n"
        "print(live.status_code, live.headers.get('Content-Security-Policy'))\n"
        "print(c.get('/admin/login/', secure=True).status_code)\n"
    )
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-c", code], cwd=BACKEND_DIR, env=env, capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr
    health, admin = result.stdout.strip().splitlines()
    assert health.startswith("200 ") and "default-src 'none'" in health
    assert "frame-ancestors 'none'" in health
    assert admin == "404"
