from collections.abc import Callable
from typing import Any

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, connection, transaction

from apps.audit import services as audit
from apps.audit.models import AuditRecord, ImmutableAuditError
from apps.identity.models import User
from apps.module_registry import selectors, services
from apps.module_registry.definitions import DEFINITIONS, ModuleDefinition, validate_definitions

pytestmark = pytest.mark.django_db


class TestAudit:
    def test_records_cannot_be_changed_or_deleted_through_the_orm(self, admin: User) -> None:
        record = audit.record(actor=admin, action="x", entity_type="t", entity_id="1")
        record.action = "y"
        with pytest.raises(ImmutableAuditError):
            record.save()
        with pytest.raises(ImmutableAuditError):
            record.delete()
        with pytest.raises(ImmutableAuditError):
            AuditRecord.objects.all().update(action="z")
        with pytest.raises(ImmutableAuditError):
            AuditRecord.objects.all().delete()

    def test_database_trigger_blocks_raw_sql_changes(self, admin: User) -> None:
        audit.record(actor=admin, action="x", entity_type="t", entity_id="1")
        with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
            cursor.execute("UPDATE audit_auditrecord SET action = 'tampered'")
        with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
            cursor.execute("DELETE FROM audit_auditrecord")

    def test_snapshots_exclude_credentials(self, admin: User) -> None:
        assert "password" not in audit.snapshot(admin)

    def test_api_changes_are_audited_with_request_id(
        self, client_for: Callable[..., Any], admin: User, unit_type: Any
    ) -> None:
        client = client_for(admin)
        response = client.post(
            "/api/v1/organization/units/",
            {"type": unit_type.pk, "code": "A", "name": "A"},
            format="json",
            HTTP_X_REQUEST_ID="abc123",
        )
        assert response.status_code == 201
        assert response["X-Request-ID"] == "abc123"
        record = AuditRecord.objects.get(
            action="create", entity_type="organization.organizationalunit"
        )
        assert record.actor == admin and record.request_id == "abc123"
        client.patch(
            f"/api/v1/organization/units/{response.json()['id']}/", {"name": "B"}, format="json"
        )
        update = AuditRecord.objects.get(action="update")
        assert update.changes == {"name": ["A", "B"]}

    def test_audit_api_requires_permission(
        self,
        client_for: Callable[..., Any],
        make_user: Callable[..., User],
        grant: Callable[..., Any],
    ) -> None:
        user = make_user("auditor")
        assert client_for(user).get("/api/v1/audit/records/").status_code == 403
        grant(user, ["audit.view_auditrecord"])
        assert client_for(user).get("/api/v1/audit/records/").status_code == 200


class TestModuleRegistry:
    def test_definitions_are_valid(self) -> None:
        validate_definitions()

    def test_circular_and_unknown_dependencies_are_rejected(self) -> None:
        a = ModuleDefinition("a", "A", "A", "", requires=("b",))
        b = ModuleDefinition("b", "B", "B", "", requires=("a",))
        with pytest.raises(ValueError, match="circular"):
            validate_definitions((a, b))
        with pytest.raises(ValueError, match="unknown"):
            validate_definitions((a,))

    def test_foundational_modules_cannot_depend_on_functional_ones(self) -> None:
        func = ModuleDefinition("f", "F", "F", "")
        base = ModuleDefinition("b", "B", "B", "", requires=("f",), foundational=True)
        with pytest.raises(ValueError, match="foundational"):
            validate_definitions((func, base))

    def test_all_modules_are_enabled_by_default(self) -> None:
        assert all(selectors.is_enabled(d.code) for d in DEFINITIONS)
        assert not selectors.is_enabled("unknown")

    def test_dependencies_are_enforced_in_both_directions(self, admin: User) -> None:
        with pytest.raises((PermissionDenied, ValidationError)):
            services.disable_module(code="evidence", actor=admin)  # improvement_plans depends on it
        services.disable_module(code="workspace", actor=admin)
        services.disable_module(code="governance", actor=admin)
        services.disable_module(code="master_tables", actor=admin)
        services.disable_module(code="quality_processes", actor=admin)
        services.disable_module(code="improvement_plans", actor=admin)
        services.disable_module(code="indicators", actor=admin)
        services.disable_module(code="learning_outcomes", actor=admin)  # reads linked evidence
        services.disable_module(code="evidence", actor=admin)
        with pytest.raises((PermissionDenied, ValidationError)):
            services.enable_module(code="improvement_plans", actor=admin)
        services.enable_module(code="evidence", actor=admin)
        services.enable_module(code="indicators", actor=admin)
        services.enable_module(code="improvement_plans", actor=admin)
        services.enable_module(code="quality_processes", actor=admin)
        services.enable_module(code="governance", actor=admin)
        services.enable_module(code="master_tables", actor=admin)
        services.enable_module(code="workspace", actor=admin)
        services.enable_module(code="learning_outcomes", actor=admin)

    def test_foundational_modules_cannot_be_disabled(self, admin: User) -> None:
        with pytest.raises((PermissionDenied, ValidationError)):
            services.disable_module(code="organization", actor=admin)

    def test_disabled_module_blocks_its_api_but_keeps_data(
        self, client_for: Callable[..., Any], admin: User, faculty: Any
    ) -> None:
        from apps.evidence.models import EvidenceItem

        item = EvidenceItem.objects.create(name="E", responsible_unit=faculty, created_by=admin)
        client = client_for(admin)
        assert client.get("/api/v1/evidence/items/").status_code == 200
        services.disable_module(code="workspace", actor=admin)
        services.disable_module(code="governance", actor=admin)
        services.disable_module(code="master_tables", actor=admin)
        services.disable_module(code="quality_processes", actor=admin)
        services.disable_module(code="improvement_plans", actor=admin)
        services.disable_module(code="indicators", actor=admin)
        services.disable_module(code="learning_outcomes", actor=admin)
        assert client.post("/api/v1/modules/evidence/disable/").status_code == 200
        assert client.get("/api/v1/evidence/items/").status_code == 403
        assert EvidenceItem.objects.filter(pk=item.pk).exists()
        assert any(
            m["code"] == "evidence" and not m["enabled"]
            for m in client.get("/api/v1/modules/").json()
        )

    def test_changing_modules_requires_permission_and_is_audited(
        self, client_for: Callable[..., Any], make_user: Callable[..., User], admin: User
    ) -> None:
        assert (
            client_for(make_user("nobody")).post("/api/v1/modules/curriculum/disable/").status_code
            == 403
        )
        assert client_for(admin).post("/api/v1/modules/curriculum/disable/").status_code == 400
        assert AuditRecord.objects.filter(action="module.disable").count() == 0
        assert (
            client_for(admin).post("/api/v1/modules/learning_outcomes/disable/").status_code == 200
        )
        assert AuditRecord.objects.filter(action="module.disable").count() == 1
