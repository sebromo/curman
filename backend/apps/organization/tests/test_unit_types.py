from collections.abc import Callable
from typing import Any

import pytest

from apps.identity.models import User
from apps.organization.models import UnitType

pytestmark = pytest.mark.django_db

UNIT_TYPES = "/api/v1/organization/unit-types/"
UNITS = "/api/v1/organization/units/"


def test_unit_type_crud_requires_permissions(
    client_for: Callable[..., Any],
    make_user: Callable[..., User],
    grant: Callable[..., Any],
) -> None:
    user = make_user("unit-type-admin")
    client = client_for(user)
    assert client.get(UNIT_TYPES).status_code == 403
    unauthorized = client.post(UNIT_TYPES, {"code": "school", "name": "School"}, format="json")
    assert unauthorized.status_code == 403

    grant(
        user,
        [
            "organization.view_unittype",
            "organization.add_unittype",
            "organization.change_unittype",
        ],
    )
    created = client.post(
        UNIT_TYPES,
        {"code": "school", "name": "School", "name_en": "School"},
        format="json",
    )
    assert created.status_code == 201, created.json()
    unit_type_id = created.json()["id"]

    changed = client.patch(
        f"{UNIT_TYPES}{unit_type_id}/", {"name": "Academic school"}, format="json"
    )
    assert changed.status_code == 200
    assert changed.json()["name"] == "Academic school"

    deactivated = client.patch(f"{UNIT_TYPES}{unit_type_id}/", {"is_active": False}, format="json")
    assert deactivated.status_code == 200
    assert deactivated.json()["is_active"] is False
    assert UnitType.objects.get(pk=unit_type_id).name == "Academic school"


def test_unit_type_is_mandatory_and_inactive_types_cannot_be_assigned(
    admin: User,
    client_for: Callable[..., Any],
    unit_type: UnitType,
) -> None:
    client = client_for(admin)
    missing_type = client.post(UNITS, {"code": "UNT1", "name": "Unit"}, format="json")
    assert missing_type.status_code == 400
    assert "type" in missing_type.json()

    unit_type.is_active = False
    unit_type.save(update_fields=["is_active"])
    inactive_type = client.post(
        UNITS,
        {"type": unit_type.pk, "code": "UNT2", "name": "Unit"},
        format="json",
    )
    assert inactive_type.status_code == 400
    assert "type" in inactive_type.json()
