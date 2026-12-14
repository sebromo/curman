"""Database guarantees of the identity model (ADR 0003)."""

import importlib
from collections.abc import Callable

import pytest
from django.apps import apps
from django.db import IntegrityError, connection, transaction

from apps.identity.models import AccountStatus, ExternalIdentity, User
from apps.organization.models import Person, UserPersonLink

pytestmark = pytest.mark.django_db

migration = importlib.import_module(
    "apps.organization.migrations.0004_person_email_verified_at_person_user_and_more"
)


def check_now() -> None:
    """Runs the deferred checks now, as a commit would."""
    with connection.cursor() as cursor:
        cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
        cursor.execute("SET CONSTRAINTS ALL DEFERRED")


def test_ordinary_account_without_person_is_refused_at_commit() -> None:
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.create_user("orphan", password=None)
        check_now()


def test_superuser_needs_no_person() -> None:
    User.objects.create_superuser("root", password=None)
    check_now()


def test_account_and_person_may_be_created_in_either_order() -> None:
    user = User.objects.create_user("ana", password=None)
    Person.objects.create(
        person_type="teacher", first_name="A", last_name="B", email="ana@example.org", user=user
    )
    check_now()


def test_a_person_cannot_drop_their_account() -> None:
    user = User.objects.create_user("ana", password=None)
    person = Person.objects.create(
        person_type="teacher", first_name="A", last_name="B", email="ana@example.org", user=user
    )
    check_now()
    with pytest.raises(IntegrityError), transaction.atomic():
        Person.objects.filter(pk=person.pk).update(user=None)
        check_now()


def test_losing_superuser_status_requires_a_person() -> None:
    root = User.objects.create_superuser("root", password=None)
    check_now()
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.filter(pk=root.pk).update(is_superuser=False)
        check_now()


def test_is_active_always_matches_the_status(make_user: Callable[..., User]) -> None:
    user = make_user("ana")
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.filter(pk=user.pk).update(account_status=AccountStatus.SUSPENDED)
    user.account_status = AccountStatus.SUSPENDED
    user.save(update_fields=["account_status"])
    user.refresh_from_db()
    assert user.is_active is False
    # Code that only knows Django's flag still produces a consistent status.
    user.is_active = True
    user.save()
    assert User.objects.get(pk=user.pk).account_status == AccountStatus.ACTIVE
    user.is_active = False
    user.save()
    assert User.objects.get(pk=user.pk).account_status == AccountStatus.DEACTIVATED


def test_external_identity_is_unique_per_issuer_and_subject(
    make_user: Callable[..., User],
) -> None:
    a, b = make_user("a"), make_user("b")
    ExternalIdentity.objects.create(user=a, provider="idp", issuer="https://idp", subject="s1")
    with pytest.raises(IntegrityError), transaction.atomic():
        ExternalIdentity.objects.create(user=b, provider="idp", issuer="https://idp", subject="s1")
    ExternalIdentity.objects.create(user=a, provider="idp", issuer="https://idp", subject="s2")
    with pytest.raises(IntegrityError), transaction.atomic():
        ExternalIdentity.objects.create(user=a, provider="idp", issuer="", subject="s3")


def test_migration_adopts_active_links_and_normalizes_emails(
    admin: User, make_user: Callable[..., User]
) -> None:
    user = make_user("legacy")
    check_now()  # flush pending trigger events before altering the table
    with connection.cursor() as cursor:  # the old, non-normalized state
        cursor.execute(
            "ALTER TABLE organization_person DROP CONSTRAINT org_person_email_lower_case"
        )
    Person.objects.filter(user=user).delete()
    person = Person.objects.create(
        person_type="teacher", first_name="A", last_name="B", email="legacy@example.org"
    )
    Person.objects.filter(pk=person.pk).update(email=" Legacy@Example.org ")
    UserPersonLink.objects.create(user=user, person=person, linked_by=admin)
    migration.adopt_legacy_links(apps, None)
    person.refresh_from_db()
    assert person.user == user and person.email == "legacy@example.org"


def test_migration_refuses_duplicate_emails_and_names_them(admin: User) -> None:
    with connection.cursor() as cursor:
        cursor.execute("DROP INDEX org_person_unique_email")
        cursor.execute(
            "ALTER TABLE organization_person DROP CONSTRAINT org_person_email_lower_case"
        )
    first = Person.objects.create(
        person_type="teacher", first_name="A", last_name="B", email="dup@example.org"
    )
    second = Person.objects.create(
        person_type="teacher", first_name="C", last_name="D", email="DUP@example.org"
    )
    with pytest.raises(RuntimeError) as caught:
        migration.adopt_legacy_links(apps, None)
    assert str(first.pk) in str(caught.value) and str(second.pk) in str(caught.value)
