import datetime
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from django.contrib.auth.models import Permission
from rest_framework.test import APIClient

from apps.access_control.models import Role, RoleAssignment, ScopeType
from apps.identity.models import User
from apps.organization.models import OrganizationalUnit, Person, UnitType

PASSWORD = "A-strong-password-1"  # noqa: S105

LOCALE = Path(__file__).resolve().parent / "locale" / "es" / "LC_MESSAGES"


def pytest_sessionstart(session: pytest.Session) -> None:
    """The Spanish catalog (.mo) is built, not committed: compile it when it is missing or older
    than the .po, if GNU gettext is installed."""
    po, mo = LOCALE / "django.po", LOCALE / "django.mo"
    stale = not mo.exists() or mo.stat().st_mtime < po.stat().st_mtime
    if stale and shutil.which("msgfmt"):
        from django.core.management import call_command

        call_command("compilemessages", locale=["es"], verbosity=0)
        # Catalogs read before the .mo existed are cached; drop them.
        from django.utils.translation.reloader import translation_file_changed

        translation_file_changed(None, mo)


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Tests of Spanish messages need the compiled catalog; without GNU gettext they are
    skipped with the reason, not failed."""
    if (LOCALE / "django.mo").exists():
        return
    skip = pytest.mark.skip(reason="Spanish catalog not compiled: install GNU gettext (msgfmt)")
    for item in items:
        if item.get_closest_marker("spanish_catalog"):
            item.add_marker(skip)


@pytest.fixture(autouse=True)
def private_storage_root(settings: Any, tmp_path: Path) -> None:
    settings.PRIVATE_STORAGE_ROOT = tmp_path / "private"


def account_with_person(username: str, password: str | None = PASSWORD, **kwargs: Any) -> User:
    """A test account. Ordinary accounts belong to a person (ADR 0003; the database checks it
    when each test ends), so one is created for them, active, with the account's names."""
    user = User.objects.create_user(username, password=password, **kwargs)
    if not user.is_superuser:
        Person.objects.create(
            person_type="other",
            first_name=user.first_name or username,
            last_name=user.last_name or username,
            email=(user.email or f"{username}@people.test").lower(),
            user=user,
        )
    return user


@pytest.fixture
def make_user(db: None) -> Callable[..., User]:
    def _make(username: str = "user", **kwargs: Any) -> User:
        return account_with_person(username, **kwargs)

    return _make


@pytest.fixture
def admin(make_user: Callable[..., User]) -> User:
    return make_user("admin", is_superuser=True, is_staff=True)


@pytest.fixture
def client_for() -> Callable[[User | None], APIClient]:
    def _client(user: User | None = None) -> APIClient:
        client = APIClient()
        if user is not None:
            client.force_authenticate(user)
        return client

    return _client


@pytest.fixture
def grant(db: None) -> Callable[..., RoleAssignment]:
    """grant(user, ["app.codename", ...], unit=None) gives the user a one-off role."""

    def _grant(
        user: User, perms: list[str], unit: OrganizationalUnit | None = None
    ) -> RoleAssignment:
        role = Role.objects.create(code=f"role-{Role.objects.count()}", name="Test role")
        for perm in perms:
            app, _sep, code = perm.partition(".")
            role.permissions.add(Permission.objects.get(content_type__app_label=app, codename=code))
        return RoleAssignment.objects.create(
            user=user,
            role=role,
            scope_unit=unit,
            scope_type=ScopeType.UNIT if unit else ScopeType.INSTITUTION,
        )

    return _grant


@pytest.fixture
def unit_type(db: None) -> UnitType:
    return UnitType.objects.create(code="unit", name="Unidad")


@pytest.fixture
def make_unit(unit_type: UnitType) -> Callable[..., OrganizationalUnit]:
    def _make(code: str, parent: OrganizationalUnit | None = None) -> OrganizationalUnit:
        return OrganizationalUnit.objects.create(
            code=code, name=f"Unit {code}", type=unit_type, parent=parent
        )

    return _make


@pytest.fixture
def faculty(make_unit: Callable[..., OrganizationalUnit]) -> OrganizationalUnit:
    return make_unit("FAC")


@pytest.fixture
def dept(
    make_unit: Callable[..., OrganizationalUnit], faculty: OrganizationalUnit
) -> OrganizationalUnit:
    return make_unit("DEP", faculty)


@pytest.fixture
def other_faculty(make_unit: Callable[..., OrganizationalUnit]) -> OrganizationalUnit:
    return make_unit("OTH")


@pytest.fixture
def person(db: None) -> Person:
    return Person.objects.create(person_type="teacher", first_name="Ana", last_name="Pérez")


TODAY = datetime.date.today()
