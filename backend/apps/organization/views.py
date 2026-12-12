from typing import Any

from drf_spectacular.utils import extend_schema
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.request import Request
from rest_framework.response import Response

from apps.access_control.drf import ScopedReadOnlyViewSet, ScopedViewSet
from apps.access_control.services import has_institution_scope, has_permission, scope_q

from . import selectors, services
from .models import (
    Appointment,
    Committee,
    CommitteeMembership,
    OrganizationalUnit,
    Person,
    UnitReorganization,
    UnitType,
    UserPersonLink,
)
from .serializers import (
    AppointmentSerializer,
    CommitteeMembershipSerializer,
    CommitteeSerializer,
    OrganizationalUnitSerializer,
    PersonSerializer,
    ReassignSerializer,
    UnitReorganizationSerializer,
    UnitTypeSerializer,
    UserPersonLinkSerializer,
)

MODULE = "organization"


class UnitTypeViewSet(ScopedViewSet):
    module_code = MODULE
    queryset = UnitType.objects.all()
    serializer_class = UnitTypeSerializer
    search_fields = ("name", "code")
    filter_fields = ("is_active",)


class OrganizationalUnitViewSet(ScopedViewSet):
    module_code = MODULE
    queryset = OrganizationalUnit.objects.select_related("type")
    serializer_class = OrganizationalUnitSerializer
    unit_field = "self"
    search_fields = ("name", "code", "name_en")
    filter_fields = ("type", "parent", "is_active")
    action_permissions = {
        "reassign": "organization.change_organizationalunit",
        "deactivate": "organization.change_organizationalunit",
        "tree": "organization.view_organizationalunit",
    }

    def perform_create(self, serializer: Any) -> None:
        parent = serializer.validated_data.get("parent")
        perm = "organization.add_organizationalunit"
        allowed = (
            has_permission(self.request.user, perm, parent)
            if parent
            else has_institution_scope(self.request.user, perm)
        )
        if not allowed:
            raise PermissionDenied
        super().perform_create(serializer)

    @extend_schema(request=ReassignSerializer, responses=OrganizationalUnitSerializer)
    @action(detail=True, methods=["post"])
    def reassign(self, request: Request, pk: str | None = None) -> Response:
        unit = self.get_object()
        data = ReassignSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        new_parent = data.validated_data["new_parent"]
        if new_parent is not None:
            self.check_object_permissions(request, new_parent)
        moved = services.reassign_unit(
            unit_id=unit.pk,
            new_parent_id=new_parent.pk if new_parent else None,
            effective_date=data.validated_data["effective_date"],
            reason=data.validated_data["reason"],
            actor=self.actor,
        )
        return Response(self.get_serializer(moved).data)

    @extend_schema(request=None, responses=OrganizationalUnitSerializer)
    @action(detail=True, methods=["post"])
    def deactivate(self, request: Request, pk: str | None = None) -> Response:
        unit = self.get_object()
        done = services.deactivate_unit(unit_id=unit.pk, actor=self.actor)
        return Response(self.get_serializer(done).data)

    @extend_schema(request=None, responses={200: {"type": "array", "items": {"type": "object"}}})
    @action(detail=False, methods=["get"])
    def tree(self, request: Request) -> Response:
        units: Any = self.get_queryset()
        q = scope_q(request.user, "organization.view_organizationalunit", "path")
        if q is not None:
            units = units.filter(q)
        return Response(selectors.unit_tree(units))


class UnitReorganizationViewSet(ScopedReadOnlyViewSet):
    module_code = MODULE
    queryset = UnitReorganization.objects.all()
    serializer_class = UnitReorganizationSerializer
    unit_field = "unit"
    filter_fields = ("unit",)


class PersonViewSet(ScopedViewSet):
    module_code = MODULE
    queryset = Person.objects.all()
    serializer_class = PersonSerializer
    search_fields = ("first_name", "last_name", "institutional_code")
    filter_fields = ("person_type", "is_active")


class AppointmentViewSet(ScopedViewSet):
    module_code = MODULE
    queryset = Appointment.objects.select_related("unit", "person")
    serializer_class = AppointmentSerializer
    unit_field = "unit"
    filter_fields = ("person", "unit")


class CommitteeViewSet(ScopedViewSet):
    module_code = MODULE
    queryset = Committee.objects.select_related("responsible_unit")
    serializer_class = CommitteeSerializer
    unit_field = "responsible_unit"
    search_fields = ("name", "name_en")
    filter_fields = ("committee_type", "responsible_unit", "is_active")


class CommitteeMembershipViewSet(ScopedViewSet):
    module_code = MODULE
    queryset = CommitteeMembership.objects.select_related("committee__responsible_unit", "person")
    serializer_class = CommitteeMembershipSerializer
    unit_field = "committee__responsible_unit"
    filter_fields = ("committee", "person", "role")


class UserPersonLinkViewSet(ScopedViewSet):
    module_code = MODULE
    queryset = UserPersonLink.objects.all()
    serializer_class = UserPersonLinkSerializer
    filter_fields = ("user", "person")
    http_method_names = ["get", "post", "head", "options"]
    action_permissions = {"unlink": "organization.change_userpersonlink"}

    def perform_create(self, serializer: Any) -> None:
        d = serializer.validated_data
        serializer.instance = services.link_user_to_person(
            user_id=d["user"].pk, person_id=d["person"].pk, actor=self.actor
        )

    @extend_schema(request=None, responses=UserPersonLinkSerializer)
    @action(detail=True, methods=["post"])
    def unlink(self, request: Request, pk: str | None = None) -> Response:
        link = self.get_object()
        done = services.unlink_user_from_person(link_id=link.pk, actor=self.actor)
        return Response(self.get_serializer(done).data)
