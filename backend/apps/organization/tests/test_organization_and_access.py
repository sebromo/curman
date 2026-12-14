import datetime
from collections.abc import Callable
from typing import Any

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction

from apps.access_control import services as access
from apps.identity.models import User
from apps.organization import services
from apps.organization.models import OrganizationalUnit, Person

pytestmark = pytest.mark.django_db
UNITS = "/api/v1/organization/units/"


class TestHierarchy:
    def test_paths_are_materialized(
        self, faculty: OrganizationalUnit, dept: OrganizationalUnit
    ) -> None:
        assert faculty.path == f"/{faculty.pk}/"
        assert dept.path == f"/{faculty.pk}/{dept.pk}/"

    def test_reassign_moves_subtree_and_records_history(
        self,
        admin: User,
        faculty: OrganizationalUnit,
        dept: OrganizationalUnit,
        other_faculty: OrganizationalUnit,
        make_unit: Callable[..., OrganizationalUnit],
    ) -> None:
        child = make_unit("PRG", dept)
        services.reassign_unit(
            unit_id=dept.pk,
            new_parent_id=other_faculty.pk,
            effective_date=datetime.date(2026, 1, 1),
            reason="restructuring",
            actor=admin,
        )
        dept.refresh_from_db()
        child.refresh_from_db()
        assert dept.parent == other_faculty
        assert dept.path == f"/{other_faculty.pk}/{dept.pk}/"
        assert child.path == f"{dept.path}{child.pk}/"
        move = dept.moves.get()
        assert (move.old_parent, move.new_parent) == (faculty, other_faculty)

    def test_cycles_are_rejected(
        self, admin: User, faculty: OrganizationalUnit, dept: OrganizationalUnit
    ) -> None:
        with pytest.raises(ValidationError):
            services.reassign_unit(
                unit_id=faculty.pk,
                new_parent_id=dept.pk,
                effective_date=datetime.date.today(),
                reason="",
                actor=admin,
            )

    def test_database_rejects_self_parent(self, faculty: OrganizationalUnit) -> None:
        with pytest.raises(IntegrityError), transaction.atomic():
            OrganizationalUnit.objects.filter(pk=faculty.pk).update(parent=faculty)

    def test_deactivation_needs_inactive_children(
        self, admin: User, faculty: OrganizationalUnit, dept: OrganizationalUnit
    ) -> None:
        with pytest.raises(ValidationError):
            services.deactivate_unit(unit_id=faculty.pk, actor=admin)
        services.deactivate_unit(unit_id=dept.pk, actor=admin)
        services.deactivate_unit(unit_id=faculty.pk, actor=admin)
        faculty.refresh_from_db()
        assert not faculty.is_active
        assert faculty.effective_until is not None


class TestPersonAccount:
    """`Person.user` (ADR 0003): explicit, one account per person and person per account."""

    def test_account_is_attached_explicitly_and_audited(
        self, admin: User, make_user: Callable[..., User], person: Person
    ) -> None:
        # The same e-mail does not link anything by itself.
        account = make_user("ana@example.org")
        Person.objects.filter(user=account).delete()  # drop the test fixture's own person
        person.email = "ana@example.org"
        person.save()
        assert services.person_account(person.pk) is None
        services.attach_account(person_id=person.pk, user_id=account.pk, actor=admin)
        assert services.person_account(person.pk) == account.pk
        other = Person.objects.create(
            person_type="teacher", first_name="B", last_name="C", email="b@example.org"
        )
        with pytest.raises(ValidationError):  # the account already belongs to a person
            services.attach_account(person_id=other.pk, user_id=account.pk, actor=admin)
        with pytest.raises(ValidationError):  # the person already has an account
            services.attach_account(person_id=person.pk, user_id=make_user("x").pk, actor=admin)

    def test_one_account_per_person_in_database(
        self, make_user: Callable[..., User], person: Person
    ) -> None:
        account = make_user("a")
        Person.objects.filter(user=account).delete()
        Person.objects.filter(pk=person.pk).update(user=account, email="a@example.org")
        other = Person.objects.create(
            person_type="teacher", first_name="B", last_name="C", email="b@example.org"
        )
        with pytest.raises(IntegrityError), transaction.atomic():
            Person.objects.filter(pk=other.pk).update(user=account)

    def test_people_need_distinct_lower_case_emails(self, person: Person) -> None:
        Person.objects.filter(pk=person.pk).update(email="ana@example.org")
        with pytest.raises(IntegrityError), transaction.atomic():
            Person.objects.create(
                person_type="teacher", first_name="B", last_name="C", email="Ana@example.org"
            )
        with pytest.raises(IntegrityError), transaction.atomic():
            Person.objects.create(
                person_type="teacher", first_name="B", last_name="C", email="ANA@example.org"
            )

    def test_service_reports_duplicate_email(self, admin: User, person: Person) -> None:
        Person.objects.filter(pk=person.pk).update(email="ana@example.org")
        with pytest.raises(ValidationError) as caught:
            services.create_person(
                data={
                    "person_type": "teacher",
                    "first_name": "B",
                    "last_name": "C",
                    "email": " ANA@Example.org ",
                },
                actor=admin,
            )
        assert "email" in caught.value.message_dict


class TestScopedAccessApi:
    def test_anonymous_and_unprivileged_users_are_rejected(
        self, client_for: Callable[..., Any], make_user: Callable[..., User]
    ) -> None:
        assert client_for(None).get(UNITS).status_code == 403
        assert client_for(make_user("nobody")).get(UNITS).status_code == 403

    def test_scoped_user_only_sees_and_touches_their_subtree(
        self,
        client_for: Callable[..., Any],
        make_user: Callable[..., User],
        grant: Callable[..., Any],
        faculty: OrganizationalUnit,
        dept: OrganizationalUnit,
        other_faculty: OrganizationalUnit,
    ) -> None:
        user = make_user("director")
        grant(
            user,
            [
                "organization.view_organizationalunit",
                "organization.change_organizationalunit",
                "organization.add_organizationalunit",
            ],
            faculty,
        )
        client = client_for(user)
        listed = {u["code"] for u in client.get(UNITS).json()["results"]}
        assert listed == {"FAC", "DEP"}
        assert client.get(f"{UNITS}{other_faculty.pk}/").status_code == 404
        patch = client.patch(f"{UNITS}{dept.pk}/", {"name": "Renamed"}, format="json")
        assert patch.status_code == 200
        outside = client.post(
            UNITS,
            {"type": faculty.type_id, "code": "X", "name": "X", "parent": other_faculty.pk},
            format="json",
        )
        assert outside.status_code == 403
        root = client.post(
            UNITS, {"type": faculty.type_id, "code": "Y", "name": "Y"}, format="json"
        )
        assert root.status_code == 403  # root units need an institution-wide grant
        inside = client.post(
            UNITS,
            {"type": faculty.type_id, "code": "Z", "name": "Z", "parent": dept.pk},
            format="json",
        )
        assert inside.status_code == 201

    def test_tree_is_nested_scoped_and_matches_its_schema(
        self,
        client_for: Callable[..., Any],
        make_user: Callable[..., User],
        grant: Callable[..., Any],
        admin: User,
        faculty: OrganizationalUnit,
        dept: OrganizationalUnit,
        other_faculty: OrganizationalUnit,
    ) -> None:
        full = client_for(admin).get(f"{UNITS}tree/")
        assert full.status_code == 200
        roots = {node["code"]: node for node in full.json()}
        assert set(roots) == {"FAC", "OTH"}
        child = roots["FAC"]["children"][0]
        # Exactly the fields of UnitTreeNodeSerializer, which documents the response.
        assert set(child) == {"id", "code", "name", "type", "is_active", "children"}
        assert (child["id"], child["code"], child["children"]) == (dept.pk, "DEP", [])

        user = make_user("director")
        grant(user, ["organization.view_organizationalunit"], dept)
        scoped = client_for(user).get(f"{UNITS}tree/").json()
        assert [node["code"] for node in scoped] == ["DEP"]  # their subtree becomes the root
        assert client_for(make_user("nobody")).get(f"{UNITS}tree/").status_code == 403

    def test_view_permission_does_not_allow_changes(
        self,
        client_for: Callable[..., Any],
        make_user: Callable[..., User],
        grant: Callable[..., Any],
        faculty: OrganizationalUnit,
    ) -> None:
        user = make_user("viewer")
        grant(user, ["organization.view_organizationalunit"])
        response = client_for(user).patch(f"{UNITS}{faculty.pk}/", {"name": "x"}, format="json")
        assert response.status_code == 403

    def test_parent_cannot_be_changed_by_plain_update(
        self,
        client_for: Callable[..., Any],
        admin: User,
        dept: OrganizationalUnit,
        other_faculty: OrganizationalUnit,
    ) -> None:
        response = client_for(admin).patch(
            f"{UNITS}{dept.pk}/", {"parent": other_faculty.pk}, format="json"
        )
        assert response.status_code == 400

    def test_expired_and_revoked_assignments_grant_nothing(
        self, make_user: Callable[..., User], grant: Callable[..., Any], faculty: OrganizationalUnit
    ) -> None:
        user = make_user("temp")
        assignment = grant(user, ["organization.view_organizationalunit"])
        assert access.has_permission(user, "organization.view_organizationalunit")
        assignment.start_date = datetime.date.today() - datetime.timedelta(days=10)
        assignment.end_date = datetime.date.today() - datetime.timedelta(days=1)
        assignment.save()
        assert not access.has_permission(user, "organization.view_organizationalunit")
        assignment.end_date = None
        assignment.is_active = False
        assignment.save()
        assert not access.has_permission(user, "organization.view_organizationalunit")

    def test_inactive_users_have_no_permissions(
        self, make_user: Callable[..., User], grant: Callable[..., Any]
    ) -> None:
        user = make_user("gone", is_active=False)
        grant(user, ["organization.view_organizationalunit"])
        assert not access.has_permission(user, "organization.view_organizationalunit")

    def test_role_assignment_service_checks_permission_and_dates(
        self,
        admin: User,
        make_user: Callable[..., User],
        grant: Callable[..., Any],
        faculty: OrganizationalUnit,
    ) -> None:
        from apps.access_control.models import Role

        role = Role.objects.create(code="r", name="R")
        target = make_user("target")
        with pytest.raises((PermissionDenied, ValidationError)):
            access.assign_role(
                user_id=target.pk,
                role_id=role.pk,
                scope_unit_id=None,
                start_date=None,
                end_date=None,
                actor=make_user("nobody"),
            )
        assignment = access.assign_role(
            user_id=target.pk,
            role_id=role.pk,
            scope_unit_id=faculty.pk,
            start_date=None,
            end_date=None,
            actor=admin,
        )
        assert assignment.scope_type == "unit"
        with pytest.raises(ValidationError):
            access.assign_role(
                user_id=target.pk,
                role_id=role.pk,
                scope_unit_id=None,
                start_date=datetime.date(2026, 5, 1),
                end_date=datetime.date(2026, 4, 1),
                actor=admin,
            )

    def test_context_endpoint_reports_permissions_and_modules(
        self,
        client_for: Callable[..., Any],
        make_user: Callable[..., User],
        grant: Callable[..., Any],
    ) -> None:
        user = make_user("ctx")
        grant(user, ["evidence.view_evidenceitem"])
        data = client_for(user).get("/api/v1/context/").json()
        assert data["permissions"] == ["evidence.view_evidenceitem"]
        assert {m["code"] for m in data["modules"]} >= {"organization", "evidence"}

    def test_seed_roles_command(self) -> None:
        from django.core.management import call_command

        from apps.access_control.models import Role

        call_command("seed_roles", verbosity=0)
        reviewer = Role.objects.get(code="reviewer")
        assert reviewer.permissions.exists()
        assert not reviewer.permissions.filter(codename__startswith="change_").exists()
        # Identified survey answers are never granted by a prefix or a wildcard.
        assert not Role.objects.filter(permissions__codename="view_identified_responses").exists()
        coordinator = Role.objects.get(code="quality_coordinator")
        assert coordinator.permissions.filter(codename="approve_mastertablesnapshot").exists()
