from typing import Any

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext as _
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView

from apps.access_control.drf import ScopedViewSet, convert_errors
from apps.audit import services as audit

from . import services
from .models import Option, Question, Section, Survey, SurveyVersion, VersionStatus

MODULE = "surveys"


def _domain(fn: Any) -> Any:
    try:
        return fn()
    except DjangoValidationError as exc:
        raise convert_errors(exc) from exc


class OptionSerializer(serializers.ModelSerializer[Option]):
    class Meta:
        model = Option
        fields = ["id", "value", "label", "numeric_value", "position"]


class QuestionSerializer(serializers.ModelSerializer[Question]):
    options = OptionSerializer(many=True, required=False)

    class Meta:
        model = Question
        fields = [
            "id",
            "version",
            "section",
            "code",
            "position",
            "text",
            "help_text",
            "kind",
            "required",
            "min_value",
            "max_value",
            "max_length",
            "show_if_question",
            "show_if_values",
            "options",
        ]

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        version = attrs.get("version", getattr(self.instance, "version", None))
        for name in ("section", "show_if_question"):
            ref = attrs.get(name)
            if ref is not None and version is not None and ref.version_id != version.pk:
                raise serializers.ValidationError({name: "Belongs to another version."})
        return attrs

    @transaction.atomic
    def create(self, validated_data: dict[str, Any]) -> Question:
        options = validated_data.pop("options", [])
        question = super().create(validated_data)
        for i, o in enumerate(options):
            Option.objects.create(question=question, **{"position": i, **o})
        return question

    @transaction.atomic
    def update(self, instance: Question, validated_data: dict[str, Any]) -> Question:
        options = validated_data.pop("options", None)
        question = super().update(instance, validated_data)
        if options is not None:
            question.options.all().delete()
            for i, o in enumerate(options):
                Option.objects.create(question=question, **{"position": i, **o})
        return question

    def get_fields(self) -> dict[str, Any]:
        fields = super().get_fields()
        if self.instance is not None:
            fields["version"].read_only = True
        return fields


class SectionSerializer(serializers.ModelSerializer[Section]):
    class Meta:
        model = Section
        fields = ["id", "version", "position", "title", "description"]


class SurveyVersionSerializer(serializers.ModelSerializer[SurveyVersion]):
    sections = SectionSerializer(many=True, read_only=True)
    questions = QuestionSerializer(many=True, read_only=True)
    survey_title = serializers.CharField(source="survey.title", read_only=True)
    response_count = serializers.IntegerField(source="responses.count", read_only=True)
    invitation_count = serializers.IntegerField(source="invitations.count", read_only=True)

    class Meta:
        model = SurveyVersion
        fields = [
            "id",
            "survey",
            "survey_title",
            "number",
            "status",
            "anonymous",
            "target_population",
            "sampling_notes",
            "introduction",
            "privacy_notice",
            "opens_on",
            "closes_on",
            "min_group_size",
            "requirements",
            "indicators",
            "published_at",
            "closed_at",
            "response_count",
            "invitation_count",
            "sections",
            "questions",
        ]
        read_only_fields = ["survey", "number", "status", "published_at", "closed_at"]


class SurveySerializer(serializers.ModelSerializer[Survey]):
    latest_version = serializers.SerializerMethodField()
    latest_status = serializers.SerializerMethodField()
    unit_label = serializers.CharField(source="responsible_unit.__str__", read_only=True)

    class Meta:
        model = Survey
        fields = [
            "id",
            "code",
            "title",
            "description",
            "purpose",
            "responsible_unit",
            "unit_label",
            "process",
            "latest_version",
            "latest_status",
            "created_at",
        ]
        read_only_fields = ["created_at"]

    def _latest(self, obj: Survey) -> SurveyVersion | None:
        return obj.versions.order_by("-number").first()

    def get_latest_version(self, obj: Survey) -> int | None:
        latest = self._latest(obj)
        return latest.pk if latest else None

    def get_latest_status(self, obj: Survey) -> str | None:
        latest = self._latest(obj)
        return latest.status if latest else None


class InviteSerializer(serializers.Serializer[None]):
    persons = serializers.ListField(child=serializers.IntegerField(), required=False, default=list)
    emails = serializers.ListField(child=serializers.EmailField(), required=False, default=list)
    group = serializers.CharField(required=False, allow_blank=True, default="", max_length=100)


class SendSerializer(serializers.Serializer[None]):
    reminder = serializers.BooleanField(default=False)


class CountsSerializer(serializers.Serializer[None]):
    sent = serializers.IntegerField()
    failed = serializers.IntegerField()


class ResultOptionSerializer(serializers.Serializer[None]):
    value = serializers.CharField()
    option_label = serializers.CharField(source="label")
    count = serializers.IntegerField()


class ResultQuestionSerializer(serializers.Serializer[None]):
    code = serializers.CharField()
    text = serializers.CharField()
    kind = serializers.CharField()
    answered = serializers.IntegerField()
    options = ResultOptionSerializer(many=True, required=False)
    mean = serializers.CharField(required=False)
    median = serializers.CharField(required=False)
    min = serializers.CharField(required=False)
    max = serializers.CharField(required=False)
    texts = serializers.ListField(child=serializers.CharField(), required=False)


class ResultGroupSerializer(serializers.Serializer[None]):
    group = serializers.CharField()
    responses = serializers.IntegerField(allow_null=True)
    suppressed = serializers.BooleanField()


class SurveyResultsSerializer(serializers.Serializer[dict[str, Any]]):
    version = serializers.IntegerField()
    anonymous = serializers.BooleanField()
    group = serializers.CharField()
    responses = serializers.IntegerField()
    invited = serializers.IntegerField()
    response_rate = serializers.FloatField(allow_null=True)
    min_group_size = serializers.IntegerField()
    groups = ResultGroupSerializer(many=True)
    suppressed = serializers.BooleanField()
    questions = ResultQuestionSerializer(many=True)


class ComparedVersionSerializer(serializers.Serializer[None]):
    version = serializers.IntegerField()
    version_label = serializers.CharField(source="label")
    responses = serializers.IntegerField()
    suppressed = serializers.BooleanField()


class ComparedQuestionSerializer(serializers.Serializer[None]):
    code = serializers.CharField()
    comparable = serializers.BooleanField()
    reason = serializers.CharField()
    a = ResultQuestionSerializer(allow_null=True)
    b = ResultQuestionSerializer(allow_null=True)


class SurveyComparisonSerializer(serializers.Serializer[dict[str, Any]]):
    a = ComparedVersionSerializer()
    b = ComparedVersionSerializer()
    questions = ComparedQuestionSerializer(many=True)


class CreatedSerializer(serializers.Serializer[None]):
    created = serializers.IntegerField()


class SurveyViewSet(ScopedViewSet):
    module_code = MODULE
    queryset = Survey.objects.select_related("responsible_unit")
    serializer_class = SurveySerializer
    unit_field = "responsible_unit"
    search_fields = ("code", "title")
    filter_fields = ("process", "responsible_unit")
    action_permissions = {"new_version": services.PERM_CHANGE}

    def perform_create(self, serializer: Any) -> None:
        serializer.instance = _domain(
            lambda: services.create_survey(data=dict(serializer.validated_data), actor=self.actor)
        )

    @extend_schema(request=None, responses={201: SurveyVersionSerializer})
    @action(detail=True, methods=["post"], url_path="new-version")
    def new_version(self, request: Request, pk: str | None = None) -> Response:
        version = _domain(
            lambda: services.new_version(survey_id=self.get_object().pk, actor=self.actor)
        )
        return Response(SurveyVersionSerializer(version).data, status=status.HTTP_201_CREATED)


class VersionViewSet(ScopedViewSet):
    module_code = MODULE
    queryset = SurveyVersion.objects.select_related("survey__responsible_unit").prefetch_related(
        "sections", "questions__options"
    )
    serializer_class = SurveyVersionSerializer
    unit_field = "survey__responsible_unit"
    filter_fields = ("survey", "status")
    http_method_names = ["get", "put", "patch", "head", "options", "post"]
    action_permissions = {
        "publish": services.PERM_PUBLISH,
        "close": services.PERM_PUBLISH,
        "invite": services.PERM_PUBLISH,
        "send": services.PERM_PUBLISH,
        "results": services.PERM_RESULTS,
        "compare": services.PERM_RESULTS,
        "export": services.PERM_EXPORT,
        "problems": "surveys.view_surveyversion",
    }

    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return Response(status=status.HTTP_405_METHOD_NOT_ALLOWED)

    def perform_update(self, serializer: Any) -> None:
        if serializer.instance.status != VersionStatus.DRAFT:
            raise serializers.ValidationError("A published survey cannot change.")
        super().perform_update(serializer)

    @extend_schema(request=None, responses=SurveyVersionSerializer)
    @action(detail=True, methods=["post"])
    def publish(self, request: Request, pk: str | None = None) -> Response:
        v = _domain(lambda: services.publish(version_id=self.get_object().pk, actor=self.actor))
        return Response(self.get_serializer(v).data)

    @extend_schema(request=None, responses=SurveyVersionSerializer)
    @action(detail=True, methods=["post"])
    def close(self, request: Request, pk: str | None = None) -> Response:
        v = _domain(lambda: services.close(version_id=self.get_object().pk, actor=self.actor))
        return Response(self.get_serializer(v).data)

    @extend_schema(responses=serializers.ListSerializer(child=serializers.CharField()))
    @action(detail=True, methods=["get"])
    def problems(self, request: Request, pk: str | None = None) -> Response:
        return Response(services.publication_problems(self.get_object()))

    @extend_schema(request=InviteSerializer, responses=CreatedSerializer)
    @action(detail=True, methods=["post"])
    def invite(self, request: Request, pk: str | None = None) -> Response:
        body = InviteSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        d = body.validated_data
        created = _domain(
            lambda: services.invite(
                version_id=self.get_object().pk,
                person_ids=d["persons"],
                emails=d["emails"],
                group=d["group"],
                actor=self.actor,
            )
        )
        return Response({"created": created})

    @extend_schema(request=SendSerializer, responses=CountsSerializer)
    @action(detail=True, methods=["post"])
    def send(self, request: Request, pk: str | None = None) -> Response:
        body = SendSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        stats = _domain(
            lambda: services.send_invitations(
                version_id=self.get_object().pk,
                reminder=body.validated_data["reminder"],
                actor=self.actor,
            )
        )
        return Response(stats)

    @extend_schema(
        parameters=[OpenApiParameter("group", str, required=False)],
        responses=SurveyResultsSerializer,
    )
    @action(detail=True, methods=["get"])
    def results(self, request: Request, pk: str | None = None) -> Response:
        group = request.query_params.get("group") or None
        data = services.results(version=self.get_object(), group=group, actor=self.actor)
        return Response(SurveyResultsSerializer(data).data)

    @extend_schema(
        parameters=[OpenApiParameter("other", int, required=True)],
        responses=SurveyComparisonSerializer,
    )
    @action(detail=True, methods=["get"])
    def compare(self, request: Request, pk: str | None = None) -> Response:
        try:
            other_id = int(request.query_params.get("other", ""))
        except ValueError as exc:
            message = _("Choose the version to compare with.")
            raise serializers.ValidationError({"other": message}) from exc
        other = get_object_or_404(self.get_queryset(), pk=other_id)
        data = services.compare(a=self.get_object(), b=other, actor=self.actor)
        return Response(SurveyComparisonSerializer(data).data)

    @extend_schema(responses={(200, "text/csv"): OpenApiTypes.STR})
    @action(detail=True, methods=["get"])
    def export(self, request: Request, pk: str | None = None) -> HttpResponse:
        version = self.get_object()
        content = services.export_csv(version=version, actor=self.actor)
        response = HttpResponse(content, content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = (
            f'attachment; filename="{version.survey.code}-v{version.number}.csv"'
        )
        return response


class QuestionViewSet(ScopedViewSet):
    module_code = MODULE
    queryset = Question.objects.select_related(
        "version__survey__responsible_unit"
    ).prefetch_related("options")
    serializer_class = QuestionSerializer
    unit_field = "version__survey__responsible_unit"
    filter_fields = ("version", "section")
    http_method_names = ["get", "post", "put", "patch", "delete", "head", "options"]

    def perform_destroy(self, instance: Question) -> None:
        _domain(lambda: (instance.options.all().delete(), instance.delete()))
        audit.record(
            actor=self.actor,
            action="delete",
            entity_type="surveys.question",
            entity_id=str(instance.pk),
        )

    def destroy(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        self.perform_destroy(self.get_object())
        return Response(status=status.HTTP_204_NO_CONTENT)


class SectionViewSet(ScopedViewSet):
    module_code = MODULE
    queryset = Section.objects.select_related("version__survey__responsible_unit")
    serializer_class = SectionSerializer
    unit_field = "version__survey__responsible_unit"
    filter_fields = ("version",)


class PublicQuestionSerializer(serializers.Serializer[None]):
    code = serializers.CharField()
    text = serializers.CharField()
    hint = serializers.CharField()
    kind = serializers.CharField()
    is_required = serializers.BooleanField()
    section = serializers.CharField(allow_null=True)
    min_value = serializers.CharField(allow_null=True)
    max_value = serializers.CharField(allow_null=True)
    max_length = serializers.IntegerField(allow_null=True)
    show_if_question = serializers.CharField(allow_null=True)
    show_if_values = serializers.ListField(child=serializers.CharField())
    options = OptionSerializer(many=True)


class PublicSurveySerializer(serializers.Serializer[None]):
    title = serializers.CharField()
    introduction = serializers.CharField()
    privacy_notice = serializers.CharField()
    anonymous = serializers.BooleanField()
    questions = PublicQuestionSerializer(many=True)


class PublicAnswersSerializer(serializers.Serializer[None]):
    """Answers keyed by question code: a choice value, a list of values, a number, a date or
    text, depending on the question."""

    answers = serializers.DictField(child=serializers.JSONField())


class SurveyResponseThrottle(AnonRateThrottle):
    rate = "30/hour"


class RespondView(APIView):
    """Public answering endpoint: the invitation token is the only credential."""

    permission_classes = [AllowAny]
    authentication_classes: list[Any] = []
    throttle_classes = [SurveyResponseThrottle]

    @extend_schema(responses=PublicSurveySerializer)
    def get(self, request: Request, token: str) -> Response:
        inv = services.invitation_for(token)
        version = inv.version
        codes = {q.pk: q.code for q in version.questions.all()}
        questions = [
            {
                "code": q.code,
                "text": q.text,
                "hint": q.help_text,
                "kind": q.kind,
                "is_required": q.required,
                "section": q.section.title if q.section else None,
                "min_value": None if q.min_value is None else str(q.min_value),
                "max_value": None if q.max_value is None else str(q.max_value),
                "max_length": q.max_length,
                "show_if_question": codes.get(q.show_if_question_id)
                if q.show_if_question_id
                else None,
                "show_if_values": q.show_if_values,
                "options": OptionSerializer(q.options.all(), many=True).data,
            }
            for q in version.questions.select_related("section").prefetch_related("options")
        ]
        return Response(
            {
                "title": version.survey.title,
                "introduction": version.introduction,
                "privacy_notice": version.privacy_notice,
                "anonymous": version.anonymous,
                "questions": questions,
            }
        )

    @extend_schema(request=PublicAnswersSerializer, responses={204: None})
    def post(self, request: Request, token: str) -> Response:
        answers = request.data.get("answers") if isinstance(request.data, dict) else None
        if not isinstance(answers, dict):
            raise serializers.ValidationError({"answers": _("Answer the survey.")})
        _domain(lambda: services.respond(token=token, answers=answers))
        return Response(status=status.HTTP_204_NO_CONTENT)
