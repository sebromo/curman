from typing import Any

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Q, QuerySet
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext as _
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.request import Request
from rest_framework.response import Response

from apps.access_control.drf import ScopedViewSet, convert_errors
from apps.access_control.services import require, scope_q

from . import judgment_services as js
from .judgment_serializers import (
    AcademicJudgmentSerializer,
    AssessmentAssignmentSerializer,
    AssessmentRevisionSerializer,
    AssessmentSummarySerializer,
    CloseDeliberationSerializer,
    CorrectionReasonSerializer,
    DeliberationEntryRequestSerializer,
    DeliberationEntrySerializer,
    DeliberationSerializer,
    IndividualAssessmentSerializer,
    NotesSerializer,
)
from .models import (
    AcademicJudgment,
    AssessmentAssignment,
    Deliberation,
    IndividualAssessment,
    Requirement,
)

MODULE = "quality_processes"
UNIT = "process__responsible_unit"


def _domain(fn: Any) -> Any:
    try:
        return fn()
    except DjangoValidationError as exc:
        raise convert_errors(exc) from exc


class AssessmentAssignmentViewSet(ScopedViewSet):
    module_code = MODULE
    queryset = AssessmentAssignment.objects.select_related(
        "assessor", "requirement", "process__responsible_unit"
    )
    serializer_class = AssessmentAssignmentSerializer
    unit_field = UNIT
    filter_fields = ("process", "assessor", "requirement", "is_active")
    http_method_names = ["get", "post", "head", "options"]
    action_permissions = {"end": js.PERM_ASSIGN}

    def perform_create(self, serializer: Any) -> None:
        d = serializer.validated_data
        req = d.get("requirement")
        serializer.instance = _domain(
            lambda: js.assign_assessor(
                process_id=d["process"].pk,
                person_id=d["assessor"].pk,
                requirement_id=req.pk if req else None,
                due_date=d.get("due_date"),
                instructions=d.get("instructions", ""),
                actor=self.actor,
            )
        )

    @extend_schema(request=None, responses=AssessmentAssignmentSerializer)
    @action(detail=True, methods=["post"])
    def end(self, request: Request, pk: str | None = None) -> Response:
        assignment = self.get_object()
        done = _domain(
            lambda: js.end_assessment_assignment(assignment_id=assignment.pk, actor=self.actor)
        )
        return Response(self.get_serializer(done).data)


class IndividualAssessmentViewSet(ScopedViewSet):
    """Assessors see their own assessments; reviewers (review permission) see every assessment
    in their scope. Assessments are independent until submitted."""

    module_code = MODULE
    queryset = IndividualAssessment.objects.select_related(
        "requirement", "assessor_person", "process__responsible_unit"
    )
    serializer_class = IndividualAssessmentSerializer
    unit_field = UNIT
    filter_fields = ("process", "requirement", "status")
    http_method_names = ["get", "post", "put", "patch", "head", "options"]
    action_permissions = {
        "submit": js.PERM_ASSESS,
        "withdraw": js.PERM_ASSESS,
        "request_revision": js.PERM_REVIEW,
        "revisions": "quality_processes.view_individualassessment",
        "summary": "quality_processes.view_individualassessment",
        "mine": "quality_processes.view_individualassessment",
    }

    def get_queryset(self) -> QuerySet[Any]:
        qs = super().get_queryset()
        reviewer = scope_q(self.request.user, js.PERM_REVIEW, f"{UNIT}__path")
        own = Q(assessor=self.request.user)
        if reviewer is None:  # superuser or institution-wide reviewer
            return qs
        return qs.filter(own | reviewer)

    def _save(self, serializer: Any, requirement_id: int) -> None:
        data = dict(serializer.validated_data)
        data.pop("requirement", None)
        serializer.instance = _domain(
            lambda: js.save_assessment(requirement_id=requirement_id, data=data, actor=self.actor)
        )

    def perform_create(self, serializer: Any) -> None:
        self._save(serializer, serializer.validated_data["requirement"].pk)

    def perform_update(self, serializer: Any) -> None:
        if serializer.instance.assessor_id != self.actor.pk:
            raise ValidationError(_("Only the author can change an individual assessment."))
        self._save(serializer, serializer.instance.requirement_id)

    @extend_schema(request=None, responses=IndividualAssessmentSerializer)
    @action(detail=True, methods=["post"])
    def submit(self, request: Request, pk: str | None = None) -> Response:
        item = self.get_object()
        done = _domain(lambda: js.submit_assessment(assessment_id=item.pk, actor=self.actor))
        return Response(self.get_serializer(done).data)

    @extend_schema(request=CorrectionReasonSerializer, responses=IndividualAssessmentSerializer)
    @action(detail=True, methods=["post"])
    def withdraw(self, request: Request, pk: str | None = None) -> Response:
        body = CorrectionReasonSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        item = self.get_object()
        done = _domain(
            lambda: js.withdraw_assessment(
                assessment_id=item.pk, reason=body.validated_data["reason"], actor=self.actor
            )
        )
        return Response(self.get_serializer(done).data)

    @extend_schema(request=NotesSerializer, responses=IndividualAssessmentSerializer)
    @action(detail=True, methods=["post"], url_path="request-revision")
    def request_revision(self, request: Request, pk: str | None = None) -> Response:
        body = NotesSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        item = self.get_object()
        done = _domain(
            lambda: js.request_assessment_revision(
                assessment_id=item.pk, notes=body.validated_data["notes"], actor=self.actor
            )
        )
        return Response(self.get_serializer(done).data)

    @extend_schema(responses=AssessmentRevisionSerializer(many=True))
    @action(detail=True, methods=["get"], pagination_class=None)
    def revisions(self, request: Request, pk: str | None = None) -> Response:
        item = self.get_object()
        rows = item.revisions.select_related("submitted_by")
        return Response(AssessmentRevisionSerializer(rows, many=True).data)

    @extend_schema(
        parameters=[OpenApiParameter("requirement", int, required=True)],
        responses=AssessmentSummarySerializer,
    )
    @action(detail=False, methods=["get"])
    def summary(self, request: Request) -> Response:
        """Descriptive statistics for the deliberation. Visible to reviewers only, so assessors
        cannot see their peers' values before the committee meets."""
        try:
            requirement_id = int(request.query_params.get("requirement", ""))
        except ValueError as exc:
            raise ValidationError({"requirement": "required"}) from exc
        requirement = get_object_or_404(
            Requirement.objects.select_related("process__responsible_unit"), pk=requirement_id
        )
        require(self.actor, js.PERM_REVIEW, requirement.process.responsible_unit)
        return Response(js.assessment_summary(requirement))


class DeliberationViewSet(ScopedViewSet):
    module_code = MODULE
    queryset = Deliberation.objects.select_related(
        "requirement", "committee", "process__responsible_unit"
    ).prefetch_related("entries__author")
    serializer_class = DeliberationSerializer
    unit_field = UNIT
    filter_fields = ("process", "requirement", "status", "committee")
    http_method_names = ["get", "post", "head", "options"]
    action_permissions = {"contribute": js.PERM_DELIBERATE, "close": js.PERM_CLOSE}

    def perform_create(self, serializer: Any) -> None:
        d = serializer.validated_data
        committee = d.get("committee")
        serializer.instance = _domain(
            lambda: js.open_deliberation(
                requirement_id=d["requirement"].pk,
                committee_id=committee.pk if committee else None,
                actor=self.actor,
            )
        )

    @extend_schema(
        request=DeliberationEntryRequestSerializer,
        responses={201: DeliberationEntrySerializer},
    )
    @action(detail=True, methods=["post"])
    def contribute(self, request: Request, pk: str | None = None) -> Response:
        body = DeliberationEntryRequestSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        d = body.validated_data
        item = self.get_object()
        entry = _domain(
            lambda: js.add_entry(
                deliberation_id=item.pk,
                kind=d["kind"],
                text=d["text"],
                proposed_value=d.get("proposed_value"),
                actor=self.actor,
            )
        )
        return Response(DeliberationEntrySerializer(entry).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=CloseDeliberationSerializer, responses=DeliberationSerializer)
    @action(detail=True, methods=["post"])
    def close(self, request: Request, pk: str | None = None) -> Response:
        body = CloseDeliberationSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        d = body.validated_data
        item = self.get_object()
        _domain(
            lambda: js.close_deliberation(
                deliberation_id=item.pk,
                consensus=d["consensus"],
                conclusion=d["conclusion"],
                dissent_summary=d["dissent_summary"],
                actor=self.actor,
            )
        )
        return Response(self.get_serializer(self.get_queryset().get(pk=item.pk)).data)


class AcademicJudgmentViewSet(ScopedViewSet):
    module_code = MODULE
    queryset = AcademicJudgment.objects.select_related(
        "requirement", "deciding_committee", "approved_by", "process__responsible_unit"
    )
    serializer_class = AcademicJudgmentSerializer
    unit_field = UNIT
    filter_fields = ("process", "requirement", "status")
    http_method_names = ["get", "post", "put", "patch", "head", "options"]
    action_permissions = {
        "submit": js.PERM_JUDGE,
        "return_to_draft": js.PERM_APPROVE,
        "approve": js.PERM_APPROVE,
        "correct": js.PERM_APPROVE,
    }

    def _save(self, serializer: Any, requirement_id: int) -> None:
        data = dict(serializer.validated_data)
        data.pop("requirement", None)
        serializer.instance = _domain(
            lambda: js.save_judgment(requirement_id=requirement_id, data=data, actor=self.actor)
        )

    def perform_create(self, serializer: Any) -> None:
        self._save(serializer, serializer.validated_data["requirement"].pk)

    def perform_update(self, serializer: Any) -> None:
        self._save(serializer, serializer.instance.requirement_id)

    @extend_schema(request=None, responses=AcademicJudgmentSerializer)
    @action(detail=True, methods=["post"])
    def submit(self, request: Request, pk: str | None = None) -> Response:
        item = self.get_object()
        return Response(
            self.get_serializer(
                _domain(lambda: js.submit_judgment(judgment_id=item.pk, actor=self.actor))
            ).data
        )

    @extend_schema(request=NotesSerializer, responses=AcademicJudgmentSerializer)
    @action(detail=True, methods=["post"], url_path="return")
    def return_to_draft(self, request: Request, pk: str | None = None) -> Response:
        body = NotesSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        item = self.get_object()
        done = _domain(
            lambda: js.return_judgment(
                judgment_id=item.pk, notes=body.validated_data["notes"], actor=self.actor
            )
        )
        return Response(self.get_serializer(done).data)

    @extend_schema(request=None, responses=AcademicJudgmentSerializer)
    @action(detail=True, methods=["post"])
    def approve(self, request: Request, pk: str | None = None) -> Response:
        item = self.get_object()
        return Response(
            self.get_serializer(
                _domain(lambda: js.approve_judgment(judgment_id=item.pk, actor=self.actor))
            ).data
        )

    @extend_schema(request=CorrectionReasonSerializer, responses={201: AcademicJudgmentSerializer})
    @action(detail=True, methods=["post"])
    def correct(self, request: Request, pk: str | None = None) -> Response:
        body = CorrectionReasonSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        item = self.get_object()
        done = _domain(
            lambda: js.correct_judgment(
                judgment_id=item.pk, reason=body.validated_data["reason"], actor=self.actor
            )
        )
        return Response(self.get_serializer(done).data, status=status.HTTP_201_CREATED)
