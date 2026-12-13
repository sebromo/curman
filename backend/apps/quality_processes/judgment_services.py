"""Individual assessments, committee deliberation and formal academic judgments.

Three distinct records with distinct rules:

* an individual assessment is one person's valuation, with arguments; assessors are process
  participants linked to their login account, and once assignments exist only assigned people
  may assess;
* a deliberation is the committee's append-only discussion of one requirement, closed with the
  kind of agreement reached and, for majority decisions, the dissent;
* a formal judgment is written by people and approved after a closed deliberation. It is never
  computed from individual values. Approved judgments are immutable; corrections create a new
  version with a reason and supersede the previous one only when they are approved.
"""

from datetime import date
from decimal import Decimal
from statistics import median
from typing import Any

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.access_control.services import has_permission, require
from apps.audit import services as audit
from apps.identity.models import User
from apps.organization import selectors as org_selectors

from .models import (
    AcademicJudgment,
    AssessmentAssignment,
    AssessmentRevision,
    AssessmentStatus,
    ConsensusKind,
    Deliberation,
    DeliberationEntry,
    DeliberationStatus,
    EntryKind,
    IndividualAssessment,
    JudgmentStatus,
    Participant,
    ParticipantRole,
    ProcessStatus,
    QualityProcess,
    Requirement,
)

S = ProcessStatus
PERM_ASSIGN = "quality_processes.add_assessmentassignment"
PERM_ASSESS = "quality_processes.add_individualassessment"
PERM_REVIEW = "quality_processes.review_individualassessment"
PERM_DELIBERATE = "quality_processes.add_deliberationentry"
PERM_OPEN = "quality_processes.add_deliberation"
PERM_CLOSE = "quality_processes.close_deliberation"
PERM_JUDGE = "quality_processes.add_academicjudgment"
PERM_APPROVE = "quality_processes.approve_academicjudgment"

ASSESSMENT_STATUSES = frozenset({S.EVIDENCE_COLLECTION, S.EVALUATION, S.CONSOLIDATION})
DELIBERATION_STATUSES = frozenset({S.EVALUATION, S.CONSOLIDATION, S.REVIEW})
ASSESSOR_ROLES = (
    ParticipantRole.EVALUATOR,
    ParticipantRole.MEMBER,
    ParticipantRole.REVIEWER,
    ParticipantRole.COORDINATOR,
    ParticipantRole.EXTERNAL_PEER,
)
_ASSESSMENT_FIELDS = (
    "value",
    "level_label",
    "argument",
    "strengths",
    "weaknesses",
    "evidence_gaps",
    "improvement_proposals",
)
_JUDGMENT_FIELDS = (
    "value",
    "level_label",
    "scale_description",
    "justification",
    "strengths",
    "findings",
    "opportunities",
    "decided_on",
    "deciding_committee",
    "deliberation",
)


def _process(process_id: int) -> QualityProcess:
    return (
        QualityProcess.objects.select_for_update(of=("self",))
        .select_related("responsible_unit", "evaluation_model")
        .get(pk=process_id)
    )


def _status_in(process: QualityProcess, allowed: frozenset[str], message: str) -> None:
    if process.status not in allowed:
        raise ValidationError(message)


def check_value(process: QualityProcess, value: Decimal | None) -> None:
    """A value must fit the process's evaluation model: one of its levels when it defines
    levels, otherwise within its scale. Without a model, only the qualitative label is used."""
    if value is None:
        return
    model = process.evaluation_model
    if model is None:
        raise ValidationError(
            {"value": _("The process has no evaluation model; record a qualitative level.")}
        )
    levels = list(model.levels.values_list("value", flat=True))
    if levels and value not in levels:
        raise ValidationError(
            {
                "value": _("The value must be one of the scale levels: %(levels)s.")
                % {"levels": ", ".join(str(v) for v in levels)}
            }
        )
    if not model.scale_min <= value <= model.scale_max:
        raise ValidationError(
            {
                "value": _("The value must be between %(min)s and %(max)s.")
                % {"min": model.scale_min, "max": model.scale_max}
            }
        )


def _person(actor: User) -> Any:
    person = org_selectors.person_for_user(actor)
    if person is None:
        raise ValidationError(
            _("Your account is not linked to an institutional person; ask an administrator.")
        )
    return person


# --- Assignments -----------------------------------------------------------------------------


@transaction.atomic
def assign_assessor(
    *,
    process_id: int,
    person_id: int,
    actor: User,
    requirement_id: int | None = None,
    due_date: date | None = None,
    instructions: str = "",
) -> AssessmentAssignment:
    process = _process(process_id)
    require(actor, PERM_ASSIGN, process.responsible_unit)
    if process.is_locked:
        raise ValidationError(_("The process can no longer change."))
    if not Participant.objects.filter(
        process=process, person_id=person_id, role__in=ASSESSOR_ROLES
    ).exists():
        raise ValidationError(
            {"assessor": _("Add the person as an evaluator, member or reviewer of the process.")}
        )
    if (
        requirement_id is not None
        and not Requirement.objects.filter(pk=requirement_id, process=process).exists()
    ):
        raise ValidationError({"requirement": _("The requirement belongs to another process.")})
    assignment = AssessmentAssignment.objects.create(
        process=process,
        requirement_id=requirement_id,
        assessor_id=person_id,
        due_date=due_date,
        instructions=instructions.strip(),
        assigned_by=actor,
    )
    audit.record(
        actor=actor,
        action="quality.assign_assessor",
        entity=assignment,
        changes=audit.snapshot(assignment),
    )
    return assignment


@transaction.atomic
def end_assessment_assignment(*, assignment_id: int, actor: User) -> AssessmentAssignment:
    assignment = (
        AssessmentAssignment.objects.select_for_update(of=("self",))
        .select_related("process__responsible_unit")
        .get(pk=assignment_id)
    )
    require(actor, PERM_ASSIGN, assignment.process.responsible_unit)
    if not assignment.is_active:
        raise ValidationError(_("The assignment has already ended."))
    assignment.is_active = False
    assignment.ended_at = timezone.now()
    assignment.save(update_fields=["is_active", "ended_at"])
    audit.record(actor=actor, action="quality.end_assessor_assignment", entity=assignment)
    return assignment


def _ancestors(requirement: Requirement) -> list[int]:
    ids: list[int] = []
    current: Requirement | None = requirement
    while current is not None:
        ids.append(current.pk)
        current = current.parent
    return ids


def _ensure_may_assess(process: QualityProcess, requirement: Requirement, person: Any) -> None:
    if not Participant.objects.filter(
        process=process, person=person, role__in=ASSESSOR_ROLES
    ).exists():
        raise PermissionDenied(_("Only participants of the process can assess it."))
    active = AssessmentAssignment.objects.filter(process=process, is_active=True)
    if active.exists():
        covered = active.filter(assessor=person).filter(
            Q(requirement__isnull=True) | Q(requirement_id__in=_ancestors(requirement))
        )
        if not covered.exists():
            raise PermissionDenied(_("You are not assigned to assess this requirement."))


# --- Individual assessments ------------------------------------------------------------------


@transaction.atomic
def save_assessment(
    *, requirement_id: int, data: dict[str, Any], actor: User
) -> IndividualAssessment:
    """Create or update the actor's own working draft for a requirement."""
    requirement = Requirement.objects.select_related("process").get(pk=requirement_id)
    process = _process(requirement.process_id)
    require(actor, PERM_ASSESS, process.responsible_unit)
    _status_in(
        process,
        ASSESSMENT_STATUSES,
        _("Individual assessments are recorded during evidence collection and evaluation."),
    )
    person = _person(actor)
    _ensure_may_assess(process, requirement, person)
    check_value(process, data.get("value"))
    assessment = (
        IndividualAssessment.objects.select_for_update(of=("self",))
        .filter(requirement=requirement, assessor=actor)
        .exclude(status=AssessmentStatus.WITHDRAWN)
        .first()
    )
    if assessment is None:
        assessment = IndividualAssessment(
            process=process, requirement=requirement, assessor=actor, assessor_person=person
        )
        before: dict[str, Any] = {}
    else:
        if assessment.status == AssessmentStatus.SUBMITTED:
            raise ValidationError(
                _("The assessment was submitted; it can change only if a revision is requested.")
            )
        before = audit.snapshot(assessment)
    for field in _ASSESSMENT_FIELDS:
        if field in data:
            value = data[field]
            setattr(assessment, field, value.strip() if isinstance(value, str) else value)
    assessment.save()
    audit.record(
        actor=actor,
        action="quality.save_assessment",
        entity=assessment,
        changes=audit.diff(before, audit.snapshot(assessment)),
    )
    return assessment


def _own(assessment_id: int, actor: User) -> IndividualAssessment:
    assessment = (
        IndividualAssessment.objects.select_for_update(of=("self",))
        .select_related("process__responsible_unit", "process__evaluation_model", "requirement")
        .get(pk=assessment_id)
    )
    if assessment.assessor_id != actor.pk:
        raise PermissionDenied(_("Only the author can change an individual assessment."))
    return assessment


@transaction.atomic
def submit_assessment(*, assessment_id: int, actor: User) -> IndividualAssessment:
    assessment = _own(assessment_id, actor)
    process = assessment.process
    require(actor, PERM_ASSESS, process.responsible_unit)
    _status_in(process, ASSESSMENT_STATUSES, _("The process no longer accepts assessments."))
    if assessment.status not in (AssessmentStatus.DRAFT, AssessmentStatus.REVISION_REQUESTED):
        raise ValidationError(_("Only drafts or assessments under revision can be submitted."))
    problems: dict[str, str] = {}
    if not assessment.argument.strip():
        problems["argument"] = _("Write the argument that supports your valuation.")
    if assessment.value is None and not assessment.level_label.strip():
        problems["value"] = _("Record a value or a qualitative level.")
    if problems:
        raise ValidationError(problems)
    check_value(process, assessment.value)
    _ensure_may_assess(process, assessment.requirement, assessment.assessor_person)
    assessment.status = AssessmentStatus.SUBMITTED
    assessment.revision += 1
    assessment.submitted_at = timezone.now()
    assessment.save()
    AssessmentRevision.objects.create(
        assessment=assessment,
        revision=assessment.revision,
        data={f: audit.snapshot(assessment).get(f) for f in _ASSESSMENT_FIELDS},
        submitted_by=actor,
    )
    audit.record(
        actor=actor,
        action="quality.submit_assessment",
        entity=assessment,
        changes={"revision": assessment.revision},
    )
    return assessment


@transaction.atomic
def request_assessment_revision(
    *, assessment_id: int, notes: str, actor: User
) -> IndividualAssessment:
    assessment = (
        IndividualAssessment.objects.select_for_update(of=("self",))
        .select_related("process__responsible_unit")
        .get(pk=assessment_id)
    )
    require(actor, PERM_REVIEW, assessment.process.responsible_unit)
    if assessment.assessor_id == actor.pk:
        raise PermissionDenied(_("You cannot review your own assessment."))
    _status_in(
        assessment.process, ASSESSMENT_STATUSES, _("The process no longer accepts assessments.")
    )
    if assessment.status != AssessmentStatus.SUBMITTED:
        raise ValidationError(_("Only submitted assessments can be returned."))
    if not notes.strip():
        raise ValidationError({"notes": _("Explain what must be revised.")})
    assessment.status = AssessmentStatus.REVISION_REQUESTED
    assessment.review_notes = notes.strip()
    assessment.save(update_fields=["status", "review_notes", "updated_at"])
    audit.record(
        actor=actor,
        action="quality.request_assessment_revision",
        entity=assessment,
        context=notes[:200],
    )
    return assessment


@transaction.atomic
def withdraw_assessment(*, assessment_id: int, reason: str, actor: User) -> IndividualAssessment:
    assessment = _own(assessment_id, actor)
    if assessment.process.is_locked:
        raise ValidationError(_("The process can no longer change."))
    if assessment.status == AssessmentStatus.WITHDRAWN:
        raise ValidationError(_("The assessment is already withdrawn."))
    if not reason.strip():
        raise ValidationError({"reason": _("Explain why.")})
    assessment.status = AssessmentStatus.WITHDRAWN
    assessment.review_notes = reason.strip()
    assessment.save(update_fields=["status", "review_notes", "updated_at"])
    audit.record(
        actor=actor, action="quality.withdraw_assessment", entity=assessment, context=reason[:200]
    )
    return assessment


def assessment_summary(requirement: Requirement) -> dict[str, Any]:
    """Descriptive statistics of the submitted assessments. They inform the deliberation; they
    are not a judgment and are never stored as one."""
    rows = list(
        requirement.individual_assessments.filter(status=AssessmentStatus.SUBMITTED)
        .select_related("assessor_person")
        .order_by("assessor_person__last_name", "id")
    )
    values = [r.value for r in rows if r.value is not None]
    labels: dict[str, int] = {}
    for r in rows:
        if r.level_label:
            labels[r.level_label] = labels.get(r.level_label, 0) + 1
    return {
        "requirement": requirement.pk,
        "submitted": len(rows),
        "pending": requirement.individual_assessments.filter(
            status__in=[AssessmentStatus.DRAFT, AssessmentStatus.REVISION_REQUESTED]
        ).count(),
        "values": [str(v) for v in values],
        "min": str(min(values)) if values else None,
        "max": str(max(values)) if values else None,
        "mean": str(round(sum(values) / len(values), 2)) if values else None,
        "median": str(median(values)) if values else None,
        "spread": str(max(values) - min(values)) if values else None,
        "levels": [{"level": k, "count": v} for k, v in sorted(labels.items())],
    }


# --- Deliberation ----------------------------------------------------------------------------


@transaction.atomic
def open_deliberation(
    *, requirement_id: int, actor: User, committee_id: int | None = None
) -> Deliberation:
    requirement = Requirement.objects.get(pk=requirement_id)
    process = _process(requirement.process_id)
    require(actor, PERM_OPEN, process.responsible_unit)
    _status_in(
        process,
        DELIBERATION_STATUSES,
        _("Deliberations take place during evaluation, consolidation or review."),
    )
    if Deliberation.objects.filter(
        requirement=requirement, status=DeliberationStatus.OPEN
    ).exists():
        raise ValidationError(_("This requirement already has an open deliberation."))
    deliberation = Deliberation.objects.create(
        process=process, requirement=requirement, committee_id=committee_id, opened_by=actor
    )
    audit.record(actor=actor, action="quality.open_deliberation", entity=deliberation)
    return deliberation


def _ensure_may_deliberate(deliberation: Deliberation, actor: User) -> None:
    person = _person(actor)
    if deliberation.committee_id is not None:
        if not org_selectors.is_active_committee_member(person.pk, deliberation.committee_id):
            raise PermissionDenied(_("Only members of the deliberating committee can take part."))
    elif not Participant.objects.filter(
        process_id=deliberation.process_id, person=person, role__in=ASSESSOR_ROLES
    ).exists():
        raise PermissionDenied(_("Only participants of the process can take part."))


@transaction.atomic
def add_entry(
    *,
    deliberation_id: int,
    kind: str,
    text: str,
    actor: User,
    proposed_value: Decimal | None = None,
) -> DeliberationEntry:
    deliberation = (
        Deliberation.objects.select_for_update(of=("self",))
        .select_related("process__responsible_unit", "process__evaluation_model")
        .get(pk=deliberation_id)
    )
    require(actor, PERM_DELIBERATE, deliberation.process.responsible_unit)
    if deliberation.status != DeliberationStatus.OPEN:
        raise ValidationError(_("The deliberation is closed."))
    if kind not in EntryKind.values:
        raise ValidationError({"kind": _("Choose a valid kind of contribution.")})
    if not text.strip():
        raise ValidationError({"text": _("Write the contribution.")})
    if proposed_value is not None and kind != EntryKind.PROPOSAL:
        raise ValidationError({"proposed_value": _("Only proposals carry a value.")})
    check_value(deliberation.process, proposed_value)
    _ensure_may_deliberate(deliberation, actor)
    entry = DeliberationEntry.objects.create(
        deliberation=deliberation,
        kind=kind,
        text=text.strip(),
        proposed_value=proposed_value,
        author=actor,
    )
    audit.record(
        actor=actor,
        action="quality.deliberation_entry",
        entity=deliberation,
        changes={"entry": entry.pk, "kind": kind},
    )
    return entry


@transaction.atomic
def close_deliberation(
    *,
    deliberation_id: int,
    consensus: str,
    conclusion: str,
    actor: User,
    dissent_summary: str = "",
) -> Deliberation:
    deliberation = (
        Deliberation.objects.select_for_update(of=("self",))
        .select_related("process__responsible_unit")
        .get(pk=deliberation_id)
    )
    require(actor, PERM_CLOSE, deliberation.process.responsible_unit)
    if deliberation.status != DeliberationStatus.OPEN:
        raise ValidationError(_("The deliberation is already closed."))
    if consensus not in ConsensusKind.values:
        raise ValidationError({"consensus": _("Record the kind of agreement reached.")})
    problems: dict[str, str] = {}
    if not conclusion.strip():
        problems["conclusion"] = _("Record the conclusion reached.")
    has_dissent = deliberation.entries.filter(kind=EntryKind.DISSENT).exists()
    if (consensus == ConsensusKind.MAJORITY or has_dissent) and not dissent_summary.strip():
        problems["dissent_summary"] = _("Summarize the dissenting positions.")
    if consensus == ConsensusKind.UNANIMOUS and has_dissent:
        problems["consensus"] = _("A decision with recorded dissent is not unanimous.")
    if problems:
        raise ValidationError(problems)
    deliberation.status = DeliberationStatus.CLOSED
    deliberation.consensus = consensus
    deliberation.conclusion = conclusion.strip()
    deliberation.dissent_summary = dissent_summary.strip()
    deliberation.closed_by = actor
    deliberation.closed_at = timezone.now()
    deliberation.save()
    audit.record(
        actor=actor,
        action="quality.close_deliberation",
        entity=deliberation,
        changes={"consensus": consensus},
    )
    return deliberation


# --- Formal judgments ------------------------------------------------------------------------


def _check_judgment_links(judgment: AcademicJudgment) -> None:
    deliberation = judgment.deliberation if judgment.deliberation_id is not None else None
    if deliberation is not None and deliberation.requirement_id != judgment.requirement_id:
        raise ValidationError({"deliberation": _("The deliberation is about another requirement.")})


@transaction.atomic
def save_judgment(*, requirement_id: int, data: dict[str, Any], actor: User) -> AcademicJudgment:
    """Create or edit the open (draft) judgment for a requirement."""
    requirement = Requirement.objects.get(pk=requirement_id)
    process = _process(requirement.process_id)
    require(actor, PERM_JUDGE, process.responsible_unit)
    judgment = (
        AcademicJudgment.objects.select_for_update(of=("self",))
        .filter(
            requirement=requirement, status__in=[JudgmentStatus.DRAFT, JudgmentStatus.IN_REVIEW]
        )
        .first()
    )
    if judgment is None:
        if process.is_locked:
            raise ValidationError(_("The process can no longer change."))
        _status_in(
            process,
            DELIBERATION_STATUSES,
            _("Judgments are drafted during evaluation, consolidation or review."),
        )
        if AcademicJudgment.objects.filter(
            requirement=requirement, status=JudgmentStatus.APPROVED
        ).exists():
            raise ValidationError(_("An approved judgment exists; register a correction instead."))
        judgment = AcademicJudgment(process=process, requirement=requirement, created_by=actor)
        before: dict[str, Any] = {}
    else:
        if judgment.status != JudgmentStatus.DRAFT:
            raise ValidationError(_("The judgment is in review; return it to draft to edit it."))
        if process.is_locked and judgment.supersedes_id is None:
            raise ValidationError(_("The process can no longer change."))
        before = audit.snapshot(judgment)
    for field in _JUDGMENT_FIELDS:
        if field in data:
            value = data[field]
            setattr(judgment, field, value.strip() if isinstance(value, str) else value)
    check_value(process, judgment.value)
    _check_judgment_links(judgment)
    judgment.save()
    audit.record(
        actor=actor,
        action="quality.save_judgment",
        entity=judgment,
        changes=audit.diff(before, audit.snapshot(judgment)),
    )
    return judgment


def _judgment(judgment_id: int) -> AcademicJudgment:
    return (
        AcademicJudgment.objects.select_for_update(of=("self",))
        .select_related("process__responsible_unit", "process__evaluation_model", "deliberation")
        .get(pk=judgment_id)
    )


@transaction.atomic
def submit_judgment(*, judgment_id: int, actor: User) -> AcademicJudgment:
    judgment = _judgment(judgment_id)
    require(actor, PERM_JUDGE, judgment.process.responsible_unit)
    if judgment.status != JudgmentStatus.DRAFT:
        raise ValidationError(_("Only draft judgments can be sent to review."))
    problems: dict[str, str] = {}
    if not judgment.justification.strip():
        problems["justification"] = _("Write the academic justification.")
    if judgment.value is None and not judgment.level_label.strip():
        problems["value"] = _("Record the judgment: a value or a qualitative level.")
    deliberation = judgment.deliberation
    if deliberation is None:
        problems["deliberation"] = _("Link the deliberation that supports the judgment.")
    elif deliberation.status != DeliberationStatus.CLOSED:
        problems["deliberation"] = _("Close the deliberation first.")
    if problems:
        raise ValidationError(problems)
    check_value(judgment.process, judgment.value)
    judgment.status = JudgmentStatus.IN_REVIEW
    judgment.save()
    audit.record(actor=actor, action="quality.submit_judgment", entity=judgment)
    return judgment


@transaction.atomic
def return_judgment(*, judgment_id: int, notes: str, actor: User) -> AcademicJudgment:
    judgment = _judgment(judgment_id)
    require(actor, PERM_APPROVE, judgment.process.responsible_unit)
    if judgment.status != JudgmentStatus.IN_REVIEW:
        raise ValidationError(_("Only judgments in review can be returned."))
    if not notes.strip():
        raise ValidationError({"notes": _("Explain what must change.")})
    judgment.status = JudgmentStatus.DRAFT
    judgment.save()
    audit.record(
        actor=actor, action="quality.return_judgment", entity=judgment, context=notes[:200]
    )
    return judgment


@transaction.atomic
def approve_judgment(*, judgment_id: int, actor: User) -> AcademicJudgment:
    judgment = _judgment(judgment_id)
    process = judgment.process
    require(actor, PERM_APPROVE, process.responsible_unit)
    if judgment.status != JudgmentStatus.IN_REVIEW:
        raise ValidationError(_("Only judgments in review can be approved."))
    if process.is_locked and judgment.supersedes_id is None:
        raise ValidationError(_("The process can no longer change."))
    previous = None
    if judgment.supersedes_id is not None:
        previous = AcademicJudgment.objects.select_for_update(of=("self",)).get(
            pk=judgment.supersedes_id
        )
        previous.status = JudgmentStatus.SUPERSEDED
        previous.save()
    judgment.status = JudgmentStatus.APPROVED
    judgment.approved_by = actor
    judgment.approved_at = timezone.now()
    if judgment.decided_on is None:
        judgment.decided_on = timezone.localdate()
    judgment.save()
    audit.record(
        actor=actor,
        action="quality.approve_judgment",
        entity=judgment,
        changes={"supersedes": previous.pk if previous else None},
    )
    return judgment


@transaction.atomic
def correct_judgment(*, judgment_id: int, reason: str, actor: User) -> AcademicJudgment:
    """Open an authorized correction of an approved judgment. The approved version stays in
    force until the correction is approved; both versions are kept."""
    original = _judgment(judgment_id)
    process = original.process
    require(actor, PERM_APPROVE, process.responsible_unit)
    if original.status != JudgmentStatus.APPROVED:
        raise ValidationError(_("Only approved judgments can be corrected."))
    if not reason.strip():
        raise ValidationError({"reason": _("Explain why the judgment must be corrected.")})
    if AcademicJudgment.objects.filter(
        requirement_id=original.requirement_id,
        status__in=[JudgmentStatus.DRAFT, JudgmentStatus.IN_REVIEW],
    ).exists():
        raise ValidationError(_("A correction is already in progress."))
    latest = (
        AcademicJudgment.objects.filter(requirement_id=original.requirement_id)
        .order_by("-version")
        .values_list("version", flat=True)
        .first()
    ) or original.version
    correction = AcademicJudgment.objects.create(
        process=process,
        requirement_id=original.requirement_id,
        version=latest + 1,
        deliberation=original.deliberation,
        deciding_committee=original.deciding_committee,
        value=original.value,
        level_label=original.level_label,
        scale_description=original.scale_description,
        justification=original.justification,
        strengths=original.strengths,
        findings=original.findings,
        opportunities=original.opportunities,
        supersedes=original,
        correction_reason=reason.strip(),
        created_by=actor,
    )
    audit.record(
        actor=actor,
        action="quality.correct_judgment",
        entity=correction,
        changes={"supersedes": original.pk},
        context=reason[:200],
    )
    return correction


def may_view_individual(actor: User, assessment: IndividualAssessment) -> bool:
    return assessment.assessor_id == actor.pk or has_permission(
        actor, PERM_REVIEW, assessment.process.responsible_unit
    )
