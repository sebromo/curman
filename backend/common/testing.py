"""Helpers for tests (not used by the application)."""

from typing import Any


def link_account(person: Any, user: Any) -> Any:
    """Makes `user` the account of `person` (ADR 0003: `Person.user`), giving the person an
    e-mail address if they have none, as the database requires for people with accounts."""
    from apps.organization.models import Person

    # Test accounts come with a placeholder person (see conftest); it gives way to this one.
    Person.objects.filter(user=user).exclude(pk=person.pk).delete()
    if not person.email:
        person.email = f"{user.username}@example.org".lower()
    person.user = user
    person.save()
    return person
