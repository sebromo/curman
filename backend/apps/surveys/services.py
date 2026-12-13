"""Survey use cases: design, publication, distribution, answering and analysis."""

import csv
import hashlib
import io
import secrets
from decimal import Decimal, InvalidOperation
from statistics import mean, median
from typing import Any

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Count
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from apps.access_control.services import has_permission, require
from apps.audit import services as audit
from apps.identity.models import User
from apps.notifications import services as notifications
from apps.organization import selectors as org_selectors
from common.exports import safe_cell

from .models import (
    CHOICE_KINDS,
    Answer,
    Invitation,
    InvitationStatus,
    Option,
    Question,
    QuestionKind,
    Response,
    Section,
    Survey,
    SurveyVersion,
    VersionStatus,
)

PERM_ADD = "surveys.add_survey"
PERM_CHANGE = "surveys.change_surveyversion"
PERM_PUBLISH = "surveys.publish_surveyversion"
PERM_RESULTS = "surveys.view_response"
PERM_IDENTIFIED = "surveys.view_identified_responses"
PERM_EXPORT = "surveys.export_responses"


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _unit(version: SurveyVersion) -> Any:
    return version.survey.responsible_unit


@transaction.atomic
def create_survey(*, data: dict[str, Any], actor: User) -> Survey:
    require(actor, PERM_ADD, data["responsible_unit"])
    process = data.get("process")
    if process is not None and not has_permission(
        actor, "quality_processes.view_qualityprocess", process.responsible_unit
    ):
        raise PermissionDenied
    survey = Survey(created_by=actor, **data)
    survey.full_clean()
    survey.save()
    SurveyVersion.objects.create(survey=survey, number=1)
    audit.record(actor=actor, action="create", entity=survey, changes=audit.snapshot(survey))
    return survey


@transaction.atomic
def new_version(*, survey_id: int, actor: User) -> SurveyVersion:
    """Copy the latest version's structure into a new draft (published versions never change)."""
    survey = Survey.objects.select_for_update().select_related("responsible_unit").get(pk=survey_id)
    require(actor, PERM_CHANGE, survey.responsible_unit)
    source = survey.versions.order_by("-number").first()
    if source is not None and source.status == VersionStatus.DRAFT:
        raise ValidationError(_("A draft version already exists."))
    number = (source.number if source else 0) + 1
    target = SurveyVersion.objects.create(
        survey=survey,
        number=number,
        anonymous=source.anonymous if source else True,
        target_population=source.target_population if source else "",
        introduction=source.introduction if source else "",
        privacy_notice=source.privacy_notice if source else "",
        min_group_size=source.min_group_size if source else 5,
    )
    if source is not None:
        sections = {}
        for s in source.sections.all():
            sections[s.pk] = Section.objects.create(
                version=target, position=s.position, title=s.title, description=s.description
            )
        questions: dict[int, Question] = {}
        for q in source.questions.order_by("position", "id"):
            copy = Question.objects.create(
                version=target,
                section=sections.get(q.section_id) if q.section_id else None,
                code=q.code,
                position=q.position,
                text=q.text,
                help_text=q.help_text,
                kind=q.kind,
                required=q.required,
                min_value=q.min_value,
                max_value=q.max_value,
                max_length=q.max_length,
                show_if_question=questions.get(q.show_if_question_id)
                if q.show_if_question_id
                else None,
                show_if_values=q.show_if_values,
            )
            questions[q.pk] = copy
            for o in q.options.all():
                Option.objects.create(
                    question=copy,
                    value=o.value,
                    label=o.label,
                    numeric_value=o.numeric_value,
                    position=o.position,
                )
        target.requirements.set(source.requirements.all())
        target.indicators.set(source.indicators.all())
    audit.record(actor=actor, action="surveys.new_version", entity=target)
    return target


def publication_problems(version: SurveyVersion) -> list[str]:
    problems: list[str] = []
    questions = list(version.questions.prefetch_related("options"))
    if not questions:
        problems.append(_("Add at least one question."))
    if not version.privacy_notice.strip():
        problems.append(_("Write the data-protection notice shown to respondents."))
    positions = {q.pk: q.position for q in questions}
    for q in questions:
        options = list(q.options.all())
        if q.kind in (QuestionKind.SINGLE, QuestionKind.MULTIPLE) and len(options) < 2:
            problems.append(_("%(code)s needs at least two options.") % {"code": q.code})
        if q.kind == QuestionKind.SCALE and (
            len(options) < 2 or any(o.numeric_value is None for o in options)
        ):
            problems.append(
                _("%(code)s: a rating scale needs at least two options with numeric values.")
                % {"code": q.code}
            )
        if q.show_if_question_id is not None:
            parent = next((p for p in questions if p.pk == q.show_if_question_id), None)
            if parent is None or parent.kind not in CHOICE_KINDS:
                problems.append(
                    _("%(code)s depends on a question that is not a choice question.")
                    % {"code": q.code}
                )
            elif positions[parent.pk] >= q.position:
                problems.append(
                    _("%(code)s must come after the question it depends on.") % {"code": q.code}
                )
            else:
                valid = {o.value for o in parent.options.all()}
                if not q.show_if_values or not set(q.show_if_values) <= valid:
                    problems.append(
                        _("%(code)s: the condition uses values that are not options.")
                        % {"code": q.code}
                    )
    return problems


@transaction.atomic
def publish(*, version_id: int, actor: User) -> SurveyVersion:
    version = (
        SurveyVersion.objects.select_for_update(of=("self",))
        .select_related("survey__responsible_unit")
        .get(pk=version_id)
    )
    require(actor, PERM_PUBLISH, _unit(version))
    if version.status != VersionStatus.DRAFT:
        raise ValidationError(_("Only drafts can be published."))
    problems = publication_problems(version)
    if problems:
        raise ValidationError(problems)
    version.status = VersionStatus.PUBLISHED
    version.published_at = timezone.now()
    version.published_by = actor
    version.save()
    audit.record(actor=actor, action="surveys.publish", entity=version)
    return version


@transaction.atomic
def close(*, version_id: int, actor: User) -> SurveyVersion:
    version = (
        SurveyVersion.objects.select_for_update(of=("self",))
        .select_related("survey__responsible_unit")
        .get(pk=version_id)
    )
    require(actor, PERM_PUBLISH, _unit(version))
    if version.status != VersionStatus.PUBLISHED:
        raise ValidationError(_("Only published surveys can be closed."))
    version.status = VersionStatus.CLOSED
    version.closed_at = timezone.now()
    version.save()
    Invitation.objects.filter(
        version=version, status__in=[InvitationStatus.PENDING, InvitationStatus.SENT]
    ).update(status=InvitationStatus.REVOKED)
    audit.record(actor=actor, action="surveys.close", entity=version)
    return version


@transaction.atomic
def invite(
    *,
    version_id: int,
    actor: User,
    person_ids: list[int] | None = None,
    emails: list[str] | None = None,
    group: str = "",
) -> int:
    version = SurveyVersion.objects.select_related("survey__responsible_unit").get(pk=version_id)
    require(actor, PERM_PUBLISH, _unit(version))
    if version.status == VersionStatus.CLOSED:
        raise ValidationError(_("The survey is closed."))
    created = 0
    existing_people = set(
        Invitation.objects.filter(version=version, person__isnull=False).values_list(
            "person_id", flat=True
        )
    )
    existing_emails = set(
        Invitation.objects.filter(version=version).exclude(email="").values_list("email", flat=True)
    )
    for pid in person_ids or []:
        if pid in existing_people:
            continue
        Invitation.objects.create(
            version=version, person_id=pid, group=group, token_hash=_hash(secrets.token_urlsafe())
        )
        created += 1
    for email in emails or []:
        email = email.strip().lower()
        if not email or email in existing_emails:
            continue
        Invitation.objects.create(
            version=version, email=email, group=group, token_hash=_hash(secrets.token_urlsafe())
        )
        existing_emails.add(email)
        created += 1
    audit.record(actor=actor, action="surveys.invite", entity=version, changes={"created": created})
    return created


def send_invitations(*, version_id: int, actor: User, reminder: bool = False) -> dict[str, int]:
    """Issue a fresh token per invitation and deliver it (in-app to linked accounts, e-mail to
    addresses). Reminders go to invitations that are sent but unanswered."""
    version = SurveyVersion.objects.select_related("survey__responsible_unit").get(pk=version_id)
    require(actor, PERM_PUBLISH, _unit(version))
    if version.status != VersionStatus.PUBLISHED:
        raise ValidationError(_("Publish the survey before sending invitations."))
    wanted = InvitationStatus.SENT if reminder else InvitationStatus.PENDING
    stats = {"sent": 0, "failed": 0}
    for inv in Invitation.objects.filter(version=version, status=wanted).select_related("person"):
        token = secrets.token_urlsafe(32)
        link = f"/survey/{token}"
        delivered = False
        users = (
            list(User.objects.filter(pk__in=org_selectors.users_for_person(inv.person_id)))
            if inv.person_id
            else []
        )
        if users:
            delivered = bool(
                notifications.notify(
                    recipients=users,
                    kind="survey",
                    title=gettext_lazy("Survey: %(title)s") % {"title": version.survey.title},
                    body=version.introduction[:500],
                    link=link,
                    entity=version,
                    dedupe_key=f"survey:{inv.pk}:{inv.reminders_sent + (1 if reminder else 0)}",
                )
            )
        email = inv.email or (inv.person.email if inv.person_id and inv.person else "")
        if email and getattr(settings, "EMAIL_HOST_CONFIGURED", False):
            try:
                send_mail(
                    subject=str(version.survey.title),
                    message=f"{version.introduction}\n\n{settings.PUBLIC_ORIGIN}{link}",
                    from_email=None,
                    recipient_list=[email],
                )
                delivered = True
            except Exception:
                stats["failed"] += 1
        if delivered:
            Invitation.objects.filter(pk=inv.pk).update(
                token_hash=_hash(token),
                status=InvitationStatus.SENT,
                sent_at=timezone.now(),
                reminders_sent=inv.reminders_sent + (1 if reminder else 0),
            )
            stats["sent"] += 1
    audit.record(actor=actor, action="surveys.send", entity=version, changes=stats)
    return stats


def invitation_for(token: str) -> Invitation:
    inv = (
        Invitation.objects.select_related("version__survey").filter(token_hash=_hash(token)).first()
    )
    if inv is None or inv.status != InvitationStatus.SENT:
        raise PermissionDenied(_("The link is not valid or was already used."))
    version = inv.version
    today = timezone.localdate()
    if version.status != VersionStatus.PUBLISHED or (
        (version.opens_on and today < version.opens_on)
        or (version.closes_on and today > version.closes_on)
    ):
        raise PermissionDenied(_("The survey is not open."))
    return inv


def _visible(question: Question, given: dict[str, Any], by_id: dict[int, Question]) -> bool:
    if question.show_if_question_id is None:
        return True
    parent = by_id[question.show_if_question_id]
    raw = given.get(parent.code)
    chosen = raw if isinstance(raw, list) else [raw]
    return any(str(v) in question.show_if_values for v in chosen if v not in (None, ""))


def _clean_answer(q: Question, raw: Any) -> dict[str, Any]:
    if q.kind in CHOICE_KINDS:
        values = raw if isinstance(raw, list) else [raw]
        values = [str(v) for v in values if v not in (None, "")]
        valid = set(q.options.values_list("value", flat=True))
        if not set(values) <= valid:
            raise ValidationError({q.code: _("Choose one of the options.")})
        if q.kind != QuestionKind.MULTIPLE and len(values) > 1:
            raise ValidationError({q.code: _("Choose only one option.")})
        return {"choices": values}
    if q.kind == QuestionKind.NUMBER:
        try:
            number = Decimal(str(raw))
        except (InvalidOperation, ValueError) as exc:
            raise ValidationError({q.code: _("Enter a number.")}) from exc
        if (q.min_value is not None and number < q.min_value) or (
            q.max_value is not None and number > q.max_value
        ):
            raise ValidationError({q.code: _("The number is out of range.")})
        return {"number": number}
    if q.kind == QuestionKind.DATE:
        parsed = parse_date(str(raw))
        if parsed is None:
            raise ValidationError({q.code: _("Enter a valid date.")})
        return {"date_value": parsed}
    text = str(raw).strip()
    if q.max_length and len(text) > q.max_length:
        raise ValidationError({q.code: _("The answer is too long.")})
    return {"text": text}


@transaction.atomic
def respond(*, token: str, answers: dict[str, Any]) -> None:
    inv = invitation_for(token)
    inv = (
        Invitation.objects.select_for_update(of=("self",))
        .select_related("version", "person")
        .get(pk=inv.pk)
    )
    if inv.status != InvitationStatus.SENT:
        raise PermissionDenied(_("The link is not valid or was already used."))
    version = inv.version
    questions = list(version.questions.prefetch_related("options"))
    by_id = {q.pk: q for q in questions}
    errors: dict[str, str] = {}
    cleaned: list[tuple[Question, dict[str, Any]]] = []
    for q in questions:
        if not _visible(q, answers, by_id):
            continue
        raw = answers.get(q.code)
        empty = raw in (None, "", []) or (isinstance(raw, str) and not raw.strip())
        if empty:
            if q.required:
                errors[q.code] = _("This question is required.")
            continue
        try:
            cleaned.append((q, _clean_answer(q, raw)))
        except ValidationError as exc:
            errors.update({k: v[0] for k, v in exc.message_dict.items()})
    if errors:
        raise ValidationError(errors)
    response = Response.objects.create(
        version=version,
        group=inv.group,
        respondent=None if version.anonymous else inv.person,
        submitted_on=timezone.localdate(),
    )
    Answer.objects.bulk_create(Answer(response=response, question=q, **v) for q, v in cleaned)
    inv.status = InvitationStatus.USED
    inv.save(update_fields=["status"])
    # Anonymous: the audit record names neither the invitation nor the response.
    audit.record(
        actor=None,
        action="surveys.response",
        entity_type="surveys.surveyversion",
        entity_id=str(version.pk),
        entity_label=str(version)[:300],
    )


# --- Analysis ---------------------------------------------------------------------------------


def _responses(version: SurveyVersion, group: str | None) -> Any:
    qs = Response.objects.filter(version=version)
    return qs.filter(group=group) if group else qs


def results(*, version: SurveyVersion, actor: User, group: str | None = None) -> dict[str, Any]:
    require(actor, PERM_RESULTS, _unit(version))
    responses = _responses(version, group)
    n = responses.count()
    groups = [
        {
            "group": row["group"] or "",
            "responses": row["n"] if row["n"] >= version.min_group_size else None,
            "suppressed": row["n"] < version.min_group_size,
        }
        for row in Response.objects.filter(version=version)
        .values("group")
        .annotate(n=Count("pk"))
        .order_by("group")
    ]
    invited = version.invitations.exclude(status=InvitationStatus.PENDING).count()
    base = {
        "version": version.pk,
        "anonymous": version.anonymous,
        "group": group or "",
        "responses": n,
        "invited": invited,
        "response_rate": round(100 * Response.objects.filter(version=version).count() / invited, 1)
        if invited
        else None,
        "min_group_size": version.min_group_size,
        "groups": groups,
    }
    if n < version.min_group_size:
        return {**base, "suppressed": True, "questions": []}
    out = []
    for q in version.questions.prefetch_related("options").order_by("position", "id"):
        answers = Answer.objects.filter(response__in=responses, question=q)
        item: dict[str, Any] = {
            "code": q.code,
            "text": q.text,
            "kind": q.kind,
            "answered": answers.count(),
        }
        if q.kind in CHOICE_KINDS:
            counts: dict[str, int] = {o.value: 0 for o in q.options.all()}
            numeric: list[Decimal] = []
            scale = {o.value: o.numeric_value for o in q.options.all()}
            for chosen in answers.values_list("choices", flat=True):
                for v in chosen:
                    counts[v] = counts.get(v, 0) + 1
                    if scale.get(v) is not None:
                        numeric.append(scale[v])  # type: ignore[arg-type]
            item["options"] = [
                {"value": o.value, "label": o.label, "count": counts.get(o.value, 0)}
                for o in q.options.all()
            ]
            if q.kind == QuestionKind.SCALE and numeric:
                item["mean"] = str(round(mean(numeric), 2))
                item["median"] = str(median(numeric))
        elif q.kind == QuestionKind.NUMBER:
            values = [v for v in answers.values_list("number", flat=True) if v is not None]
            if values:
                item.update(
                    {
                        "mean": str(round(mean(values), 2)),
                        "median": str(median(values)),
                        "min": str(min(values)),
                        "max": str(max(values)),
                    }
                )
        elif q.kind == QuestionKind.TEXT:
            # Sorted alphabetically: no order that could match submission times.
            item["texts"] = sorted(t for t in answers.values_list("text", flat=True) if t)
        out.append(item)
    return {**base, "suppressed": False, "questions": out}


def compare(*, a: SurveyVersion, b: SurveyVersion, actor: User) -> dict[str, Any]:
    """Question-by-question comparison. Questions are comparable only when their code, kind and
    option values are identical; otherwise they are listed with the reason."""
    left = results(version=a, actor=actor)
    right = results(version=b, actor=actor)
    lq = {q.code: q for q in a.questions.prefetch_related("options")}
    rq = {q.code: q for q in b.questions.prefetch_related("options")}
    rows = []
    for code in sorted(set(lq) | set(rq)):
        qa, qb = lq.get(code), rq.get(code)
        reason = ""
        if qa is None or qb is None:
            reason = "missing"
        elif qa.kind != qb.kind:
            reason = "kind_differs"
        elif {o.value for o in qa.options.all()} != {o.value for o in qb.options.all()}:
            reason = "options_differ"
        elif qa.text.strip() != qb.text.strip():
            reason = "wording_differs"
        rows.append(
            {
                "code": code,
                "comparable": reason == "",
                "reason": reason,
                "a": next((q for q in left["questions"] if q["code"] == code), None),
                "b": next((q for q in right["questions"] if q["code"] == code), None),
            }
        )
    return {
        "a": {
            "version": a.pk,
            "label": str(a),
            "responses": left["responses"],
            "suppressed": left["suppressed"],
        },
        "b": {
            "version": b.pk,
            "label": str(b),
            "responses": right["responses"],
            "suppressed": right["suppressed"],
        },
        "questions": rows,
    }


def export_csv(*, version: SurveyVersion, actor: User) -> str:
    require(actor, PERM_EXPORT, _unit(version))
    identified = not version.anonymous and has_permission(actor, PERM_IDENTIFIED, _unit(version))
    questions = list(version.questions.order_by("position", "id"))
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    header = (["respondent"] if identified else []) + ["group", "submitted_on"]
    writer.writerow(header + [q.code for q in questions])
    small = {
        row["group"]
        for row in Response.objects.filter(version=version).values("group").annotate(n=Count("pk"))
        if row["n"] < version.min_group_size
    }
    for r in (
        Response.objects.filter(version=version)
        .select_related("respondent")
        .prefetch_related("answers")
    ):
        by_q = {a.question_id: a for a in r.answers.all()}
        cells = []
        for q in questions:
            a = by_q.get(q.pk)
            if a is None:
                cells.append("")
            elif q.kind in CHOICE_KINDS:
                cells.append("|".join(a.choices))
            elif q.kind == QuestionKind.NUMBER:
                cells.append(str(a.number))
            elif q.kind == QuestionKind.DATE:
                cells.append(str(a.date_value))
            else:
                cells.append(a.text)
        # Small groups are not named in anonymous exports.
        group = "" if version.anonymous and r.group in small else r.group
        prefix = [str(r.respondent) if r.respondent else ""] if identified else []
        row = [*prefix, group, "" if version.anonymous else str(r.submitted_on), *cells]
        writer.writerow([safe_cell(c) for c in row])
    audit.record(
        actor=actor,
        action="surveys.export",
        entity=version,
        changes={"identified": identified},
    )
    return buffer.getvalue()
