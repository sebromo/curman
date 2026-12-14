from typing import Any

from django.core.exceptions import ValidationError as DjangoValidationError
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response

from apps.organization import selectors as org_selectors

from . import people
from .drf import ScopedBase, convert_errors
from .people_serializers import (
    OpenAccountSerializer,
    PersonStatusSerializer,
    PersonWithAccountSerializer,
    RegisterAccountHolderSerializer,
)
from .services import has_permission


class PeopleViewSet(
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.DestroyModelMixin,
    ScopedBase,
):
    """People and their accounts, managed in one place. The services authorize every step
    (account operations need institution-wide user administration) and audit it."""

    module_code = "organization"
    queryset = org_selectors.people_with_accounts()
    serializer_class = PersonWithAccountSerializer
    search_fields = ("first_name", "last_name", "institutional_code", "email")
    filter_fields = ("person_type", "is_active")
    action_permissions = {
        "activate": "organization.change_person",
        "deactivate": "organization.change_person",
        "open_account": "organization.change_person",
        "register_account_holder": "organization.add_person",
    }

    def get_serializer_context(self) -> dict[str, Any]:
        return {
            **super().get_serializer_context(),
            "show_accounts": has_permission(self.request.user, "identity.view_user"),
        }

    def _run(self, call: Any) -> Any:
        try:
            return call()
        except DjangoValidationError as exc:
            raise convert_errors(exc) from exc

    def _fresh(self, pk: int) -> Response:
        person = org_selectors.people_with_accounts().get(pk=pk)
        return Response(self.get_serializer(person).data)

    def perform_create(self, serializer: Any) -> None:
        self._run(serializer.save)

    def perform_update(self, serializer: Any) -> None:
        self._run(serializer.save)

    def perform_destroy(self, instance: Any) -> None:
        self._run(lambda: people.delete_person(person_id=instance.pk, actor=self.actor))

    def _toggle(self, request: Request, active: bool) -> Response:
        pk = self.get_object().pk
        data = PersonStatusSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        self._run(
            lambda: people.set_person_active(
                person_id=pk, active=active, actor=self.actor, reason=data.validated_data["reason"]
            )
        )
        return self._fresh(pk)

    @extend_schema(request=PersonStatusSerializer, responses=PersonWithAccountSerializer)
    @action(detail=True, methods=["post"])
    def activate(self, request: Request, pk: str | None = None) -> Response:
        """Reactivates the person. Their account keeps its own status (a suspension stays)."""
        return self._toggle(request, True)

    @extend_schema(request=PersonStatusSerializer, responses=PersonWithAccountSerializer)
    @action(detail=True, methods=["post"])
    def deactivate(self, request: Request, pk: str | None = None) -> Response:
        """Deactivates the person (reason required): they can no longer sign in."""
        return self._toggle(request, False)

    @extend_schema(request=OpenAccountSerializer, responses=PersonWithAccountSerializer)
    @action(detail=True, methods=["post"], url_path="account")
    def open_account(self, request: Request, pk: str | None = None) -> Response:
        person_pk = self.get_object().pk
        data = OpenAccountSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        self._run(
            lambda: people.open_account(
                person_id=person_pk,
                language=data.validated_data.get("preferred_language"),
                actor=self.actor,
            )
        )
        return self._fresh(person_pk)

    @extend_schema(request=RegisterAccountHolderSerializer, responses=PersonWithAccountSerializer)
    @action(detail=False, methods=["post"], url_path="from-account")
    def register_account_holder(self, request: Request) -> Response:
        """Registers as a person an account that has none (e.g. the operator's superuser)."""
        data = RegisterAccountHolderSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        person = self._run(
            lambda: people.register_account_holder(
                user_id=data.validated_data["user"].pk,
                person_type=data.validated_data["person_type"],
                email=data.validated_data["email"],
                actor=self.actor,
            )
        )
        return Response(
            self.get_serializer(org_selectors.people_with_accounts().get(pk=person.pk)).data,
            status=status.HTTP_201_CREATED,
        )
