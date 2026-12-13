from collections.abc import Sequence
from typing import Any

from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access_control.drf import ScopedReadOnlyViewSet, ScopedViewSet, convert_errors
from apps.access_control.services import has_institution_scope, has_permission, scope_q
from apps.identity.models import User

from . import selectors, services
from .models import (
    AcademicPeriod,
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
    AcademicPeriodSerializer,
    AppointmentSerializer,
    CommitteeMembershipSerializer,
    CommitteeSerializer,
    InstitutionProfileSerializer,
    LogoUploadSerializer,
    OrganizationalUnitSerializer,
    PersonSerializer,
    ReassignSerializer,
    SetupAreaSerializer,
    UnitReorganizationSerializer,
    UnitTreeNodeSerializer,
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

    @extend_schema(request=None, responses=UnitTreeNodeSerializer(many=True))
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


class InstitutionProfileView(APIView):
    """Institution identity and branding. Readable without signing in (login page branding);
    changes need `organization.change_institutionprofile` institution-wide."""

    def get_permissions(self) -> Sequence[Any]:
        if self.request.method in ("GET", "HEAD", "OPTIONS"):
            return [AllowAny()]
        return super().get_permissions()

    def _require_change(self, request: Request) -> None:
        if not has_institution_scope(request.user, "organization.change_institutionprofile"):
            raise PermissionDenied

    @extend_schema(responses=InstitutionProfileSerializer)
    def get(self, request: Request) -> Response:
        profile = services.current_profile()
        if profile is None:
            return Response(status=status.HTTP_204_NO_CONTENT)
        return Response(InstitutionProfileSerializer(profile).data)

    @extend_schema(request=InstitutionProfileSerializer, responses=InstitutionProfileSerializer)
    def put(self, request: Request) -> Response:
        self._require_change(request)
        serializer = InstitutionProfileSerializer(
            services.current_profile(), data=request.data, partial=True
        )
        serializer.is_valid(raise_exception=True)
        user = request.user
        assert isinstance(user, User)  # noqa: S101
        try:
            profile = services.save_institution_profile(
                data=dict(serializer.validated_data), actor=user
            )
        except DjangoValidationError as exc:
            raise convert_errors(exc) from exc
        return Response(InstitutionProfileSerializer(profile).data)


class InstitutionLogoView(APIView):
    parser_classes = [MultiPartParser]

    def get_permissions(self) -> Sequence[Any]:
        if self.request.method in ("GET", "HEAD", "OPTIONS"):
            return [AllowAny()]
        return super().get_permissions()

    @extend_schema(responses={(200, "image/png"): OpenApiTypes.BINARY, 404: None})
    def get(self, request: Request) -> HttpResponse:
        profile = services.current_profile()
        if profile is None or not profile.logo_content_type or profile.logo is None:
            return HttpResponse(status=404)
        response = HttpResponse(bytes(profile.logo), content_type=profile.logo_content_type)
        response["Cache-Control"] = "public, max-age=300"
        response["X-Content-Type-Options"] = "nosniff"
        return response

    @extend_schema(request=LogoUploadSerializer, responses=InstitutionProfileSerializer)
    def put(self, request: Request) -> Response:
        if not has_institution_scope(request.user, "organization.change_institutionprofile"):
            raise PermissionDenied
        serializer = LogoUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        upload = serializer.validated_data["file"]
        user = request.user
        assert isinstance(user, User)  # noqa: S101
        content = upload.read(services.LOGO_MAX_BYTES + 1)
        try:
            profile = services.set_institution_logo(content=content, actor=user)
        except DjangoValidationError as exc:
            raise convert_errors(exc) from exc
        return Response(InstitutionProfileSerializer(profile).data)

    @extend_schema(responses={204: None})
    def delete(self, request: Request) -> Response:
        if not has_institution_scope(request.user, "organization.change_institutionprofile"):
            raise PermissionDenied
        user = request.user
        assert isinstance(user, User)  # noqa: S101
        try:
            services.set_institution_logo(content=None, actor=user)
        except DjangoValidationError as exc:
            raise convert_errors(exc) from exc
        return Response(status=status.HTTP_204_NO_CONTENT)


class AcademicPeriodViewSet(ScopedViewSet):
    module_code = MODULE
    queryset = AcademicPeriod.objects.all()
    serializer_class = AcademicPeriodSerializer
    search_fields = ("code", "name")
    filter_fields = ("is_active", "is_current")
    action_permissions = {"make_current": "organization.change_academicperiod"}

    def perform_create(self, serializer: Any) -> None:
        if not has_institution_scope(self.actor, "organization.add_academicperiod"):
            raise PermissionDenied
        super().perform_create(serializer)

    def perform_update(self, serializer: Any) -> None:
        if not has_institution_scope(self.actor, "organization.change_academicperiod"):
            raise PermissionDenied
        super().perform_update(serializer)

    @extend_schema(request=None, responses=AcademicPeriodSerializer)
    @action(detail=True, methods=["post"], url_path="make-current")
    def make_current(self, request: Request, pk: str | None = None) -> Response:
        if not has_institution_scope(self.actor, "organization.change_academicperiod"):
            raise PermissionDenied
        try:
            period = services.set_current_period(period_id=self.get_object().pk, actor=self.actor)
        except DjangoValidationError as exc:
            raise convert_errors(exc) from exc
        return Response(AcademicPeriodSerializer(period).data)


class SetupStatusView(APIView):
    """Status of the institution's foundational sections, in configuration order, for the
    signed-in user. Counts are limited to the user's organizational scope and omitted for
    sections the user may not view, so the endpoint reveals nothing the lists would not."""

    @extend_schema(responses=SetupAreaSerializer(many=True))
    def get(self, request: Request) -> Response:
        user = request.user
        rows: list[dict[str, Any]] = []
        for area in selectors.SETUP_AREAS:
            can_view = area.view_permission is None or has_permission(user, area.view_permission)
            can_add = (
                has_institution_scope(user, area.add_permission)
                if area.code == "institution"
                else has_permission(user, area.add_permission)
            )
            total: int | None = None
            active: int | None = None
            if can_view:
                scope = (
                    scope_q(user, area.view_permission, area.scope_lookup)
                    if area.scope_lookup and area.view_permission
                    else None
                )
                total, active = selectors.setup_counts(area, scope)
            if not can_view:
                state = "no_permission"
            elif active:
                state = "complete"
            elif total:
                state = "inactive_only"
            else:
                state = "missing"
            rows.append(
                {
                    "code": area.code,
                    "mandatory": area.required,
                    "requires": list(area.requires),
                    "status": state,
                    "total": total,
                    "active": active,
                    "can_view": can_view,
                    "can_add": can_add,
                }
            )
        return Response([SetupAreaSerializer().to_representation(row) for row in rows])
