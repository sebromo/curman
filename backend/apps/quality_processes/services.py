"""Write use cases for quality processes. Each checks permissions over the process's responsible
unit, runs in a transaction and is audited. Other modules are reached only through their public
services (regulatory applicability records, evaluation engine, improvement plans)."""

from datetime import date
from typing import Any

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils.translation import gettext as _

from apps.access_control.services import has_permission, require
from apps.audit import services as audit
from apps.curriculum.models import AcademicProgram
from apps.evaluation_engine import services as evaluation_services
from apps.evaluation_engine.models import EvaluationModel, EvaluationStatus, ModelStatus
from apps.identity.models import User
from apps.improvement_plans import services as plan_services
from apps.organization.models import OrganizationalUnit
from apps.regulatory_framework import selectors as regulatory_selectors
from apps.regulatory_framework import services as regulatory_services
from apps.regulatory_framework.models import (
    FrameworkNode,
    FrameworkVersion,
    ProcessType,
    VersionStatus,
)

from .models import (
    EXTERNAL_KINDS,
    LOCKED_STATUSES,
    PIN_EDITABLE_STATUSES,
    AcademicJudgment,
    ExternalDecision,
    Finding,
    FindingKind,
    FindingSource,
    JudgmentStatus,
    ParticipantRole,
    ProcessKind,
    ProcessRelationType,
    ProcessSnapshot,
    ProcessStatus,
    QualityProcess,
    QualityProcessRelation,
    Requirement,
    RequirementStatus,
    StatusChange,
    SubjectKind,
)

PERM_ADD = "quality_processes.add_qualityprocess"
PERM_CHANGE = "quality_processes.change_qualityprocess"
PERM_TRANSITION = "quality_processes.transition_qualityprocess"
PERM_APPROVE = "quality_processes.approve_qualityprocess"
PERM_DECISION = "quality_processes.add_externaldecision"

_KIND_DOMAIN = {ProcessKind.ACCREDITATION: "cna", ProcessKind.QUALIFIED_REGISTRATION: "men"}
_OFFICIAL_VERSION = (VersionStatus.PUBLISHED, VersionStatus.SUPERSEDED)
S = ProcessStatus
_ORDER: list[str] = [
    S.DRAFT,
    S.PLANNING,
    S.ACTIVE,
    S.EVIDENCE_COLLECTION,
    S.EVALUATION,
    S.CONSOLIDATION,
    S.REVIEW,
]


def _lock(process_id: int) -> QualityProcess:
    return (
        QualityProcess.objects.select_for_update(of=("self",))
        .select_related("responsible_unit", "process_type", "framework_version")
        .get(pk=process_id)
    )


def _snapshot_changes(before: dict[str, Any], process: QualityProcess) -> dict[str, Any]:
    return audit.diff(before, audit.snapshot(process))


# --- Creation and editing ------------------------------------------------------------------


def _check_subject(data: dict[str, Any]) -> None:
    kind = data["kind"]
    process_type: ProcessType | None = data.get("process_type")
    if kind in EXTERNAL_KINDS:
        if process_type is None:
            raise ValidationError(
                {"process_type": _("Accreditation and registration need the external procedure.")}
            )
        if process_type.domain != _KIND_DOMAIN[kind]:
            raise ValidationError(
                {"process_type": _("The procedure does not belong to this kind of process.")}
            )
    program: AcademicProgram | None = data.get("program")
    if data["subject_kind"] == SubjectKind.PROGRAM and program is None:
        raise ValidationError({"program": _("Choose the academic program.")})
    if data["subject_kind"] == SubjectKind.INSTITUTION and program is not None:
        raise ValidationError({"program": _("An institutional process has no program.")})


def _validate_previous_processes(
    process: QualityProcess, previous_process_ids: list[int]
) -> list[QualityProcess]:
    if len(previous_process_ids) != len(set(previous_process_ids)):
        raise ValidationError(
            {"previous_processes": _("A previous process can only be selected once.")}
        )
    previous_processes = list(
        QualityProcess.objects.select_for_update().filter(pk__in=previous_process_ids)
    )
    if len(previous_processes) != len(previous_process_ids):
        raise ValidationError(
            {"previous_processes": _("One or more selected processes do not exist.")}
        )
    for previous in previous_processes:
        if previous.pk == process.pk:
            raise ValidationError({"previous_processes": _("A process cannot refer to itself.")})
        if previous.status not in (ProcessStatus.CLOSED, ProcessStatus.ARCHIVED):
            raise ValidationError(
                {
                    "previous_processes": _(
                        "Only closed or archived processes can be linked as history."
                    )
                }
            )
        same_subject = previous.subject_kind == process.subject_kind and (
            previous.program_id == process.program_id
            if process.subject_kind == SubjectKind.PROGRAM
            else previous.responsible_unit_id == process.responsible_unit_id
        )
        if not same_subject:
            raise ValidationError(
                {
                    "previous_processes": _(
                        "Previous processes must have the same institutional subject."
                    )
                }
            )
    return previous_processes


def _create_previous_process_links(
    *,
    process: QualityProcess,
    previous_processes: list[QualityProcess],
    relation_type: str,
    actor: User,
) -> None:
    if relation_type not in ProcessRelationType.values:
        raise ValidationError({"relation_type": _("Choose a valid relationship type.")})
    for previous in previous_processes:
        relation = QualityProcessRelation.objects.create(
            process=process,
            previous_process=previous,
            relation_type=relation_type,
            created_by=actor,
        )
        audit.record(
            actor=actor,
            action="link",
            entity=relation,
            changes={
                "process": process.pk,
                "previous_process": previous.pk,
                "relation_type": relation_type,
            },
        )


@transaction.atomic
def create_process(
    *,
    data: dict[str, Any],
    actor: User,
    previous_process_ids: list[int] | None = None,
    relation_type: str = ProcessRelationType.CONTINUITY,
) -> QualityProcess:
    _check_subject(data)
    program: AcademicProgram | None = data.get("program")
    unit: OrganizationalUnit | None = data.get("responsible_unit")
    if unit is None:
        if program is None:
            raise ValidationError({"responsible_unit": _("Choose the responsible unit.")})
        unit = program.unit
    require(actor, PERM_ADD, unit)
    if program is not None and not has_permission(actor, PERM_ADD, program.unit):
        raise PermissionDenied
    process = QualityProcess(**{**data, "responsible_unit": unit}, created_by=actor)
    process.full_clean()
    process.save()
    audit.record(actor=actor, action="create", entity=process, changes=audit.snapshot(process))
    if previous_process_ids:
        previous_processes = _validate_previous_processes(process, previous_process_ids)
        _create_previous_process_links(
            process=process,
            previous_processes=previous_processes,
            relation_type=relation_type,
            actor=actor,
        )
    return process


EDITABLE_FIELDS = (
    "name",
    "description",
    "reference_date",
    "planned_start",
    "planned_end",
    "observation_start",
    "observation_end",
    "period",
    "objectives",
    "cutoff_date",
    "judgment_depth",
)


@transaction.atomic
def update_process(*, process_id: int, data: dict[str, Any], actor: User) -> QualityProcess:
    process = _lock(process_id)
    require(actor, PERM_CHANGE, process.responsible_unit)
    if process.is_locked:
        raise ValidationError(_("The process can no longer change."))
    before = audit.snapshot(process)
    for field in EDITABLE_FIELDS:
        if field in data:
            setattr(process, field, data[field])
    if "reference_date" in data and process.status not in PIN_EDITABLE_STATUSES:
        raise ValidationError(
            {"reference_date": _("The reference date decides the version; it is fixed now.")}
        )
    process.full_clean()
    process.save()
    audit.record(
        actor=actor, action="update", entity=process, changes=_snapshot_changes(before, process)
    )
    return process


@transaction.atomic
def link_previous_processes(
    *,
    process_id: int,
    previous_process_ids: list[int],
    relation_type: str,
    actor: User,
) -> list[QualityProcessRelation]:
    process = _lock(process_id)
    require(actor, PERM_CHANGE, process.responsible_unit)
    if process.is_locked:
        raise ValidationError(_("The process can no longer change."))
    if relation_type not in ProcessRelationType.values:
        raise ValidationError({"relation_type": _("Choose a valid relationship type.")})
    previous_processes = _validate_previous_processes(process, previous_process_ids)
    existing_ids = set(process.previous_process_links.values_list("previous_process_id", flat=True))
    new_processes = [item for item in previous_processes if item.pk not in existing_ids]
    _create_previous_process_links(
        process=process,
        previous_processes=new_processes,
        relation_type=relation_type,
        actor=actor,
    )
    return list(process.previous_process_links.select_related("previous_process", "created_by"))


# --- Framework version and evaluation model ------------------------------------------------


@transaction.atomic
def pin_framework_version(
    *,
    process_id: int,
    actor: User,
    version_id: int | None = None,
    reason: str = "",
    include_unvalidated: bool = False,
) -> QualityProcess:
    """Fix the framework version the process works with. The applicability answer used is
    stored as a ResolutionRecord. Choosing a version different from the engine's answer, or
    when the engine gives none, needs a written reason. A version that is not published (or a
    provisional answer) makes the pin provisional, which blocks approval."""
    process = _lock(process_id)
    require(actor, PERM_CHANGE, process.responsible_unit)
    if process.status not in PIN_EDITABLE_STATUSES:
        raise ValidationError(_("The version can only be chosen during draft or planning."))
    if process.requirements.exists():
        raise ValidationError(_("Requirements are already mapped from the current version."))
    record = None
    engine_version: FrameworkVersion | None = None
    if process.process_type is not None and process.reference_date is not None:
        record = regulatory_services.record_resolution(
            process_type_code=process.process_type.code,
            reference_date=process.reference_date,
            subject_kind=process.subject_kind,
            date_basis="filing_date",
            include_unvalidated=include_unvalidated,
            actor=actor,
            subject_reference=str(process)[:200],
            purpose=_("Version pinned for quality process #%(id)s") % {"id": process.pk},
            check_permission=False,
        )
        engine_version = record.version
    chosen = FrameworkVersion.objects.get(pk=version_id) if version_id else engine_version
    if chosen is None:
        raise ValidationError(
            {"version": _("No version could be determined: choose one and explain why.")}
        )
    if (engine_version is None or chosen.pk != engine_version.pk) and not reason.strip():
        raise ValidationError(
            {"reason": _("Explain why this version is used instead of the engine's answer.")}
        )
    before = audit.snapshot(process)
    process.framework_version = chosen
    process.pin_resolution = record
    process.pin_reason = reason.strip()
    process.pin_provisional = chosen.status not in _OFFICIAL_VERSION or bool(
        record and record.provisional and engine_version and chosen.pk == engine_version.pk
    )
    process.save()
    audit.record(
        actor=actor,
        action="quality.pin_version",
        entity=process,
        changes=_snapshot_changes(before, process),
    )
    return process


@transaction.atomic
def set_evaluation_model(*, process_id: int, model_id: int, actor: User) -> QualityProcess:
    process = _lock(process_id)
    require(actor, PERM_CHANGE, process.responsible_unit)
    if process.evaluation_id is not None or process.is_locked:
        raise ValidationError(_("The evaluation model can no longer change."))
    model = EvaluationModel.objects.get(pk=model_id)
    if model.status != ModelStatus.PUBLISHED:
        raise ValidationError(_("Only published evaluation models can be used."))
    if (
        model.framework_version_id is not None
        and process.framework_version_id is not None
        and model.framework_version_id != process.framework_version_id
    ):
        raise ValidationError(_("The model was built for a different framework version."))
    process.evaluation_model = model
    process.save(update_fields=["evaluation_model", "updated_at"])
    audit.record(
        actor=actor,
        action="quality.set_evaluation_model",
        entity=process,
        changes={"model": model.pk},
    )
    return process


# --- Requirements ----------------------------------------------------------------------------


@transaction.atomic
def map_requirements(*, process_id: int, actor: User) -> int:
    """Create one requirement per element of the pinned version (missing ones only)."""
    process = _lock(process_id)
    require(actor, PERM_CHANGE, process.responsible_unit)
    if process.framework_version is None:
        raise ValidationError(_("Pin a framework version first."))
    if process.is_locked:
        raise ValidationError(_("The process can no longer change."))
    existing = {r.framework_node_id: r for r in Requirement.objects.filter(process=process)}
    by_node: dict[int, Requirement] = dict(existing)
    created = 0
    for position, item in enumerate(regulatory_selectors.version_tree(process.framework_version)):
        node_id = int(item["id"])
        if node_id in by_node:
            continue
        parent_id = item["parent_id"]
        requirement = Requirement.objects.create(
            process=process,
            framework_node=FrameworkNode.objects.get(pk=node_id),
            parent=by_node.get(parent_id) if parent_id else None,
            code=str(item["code"]),
            name=str(item["name"])[:500],
            depth=int(item["depth"]),
            position=position,
        )
        by_node[node_id] = requirement
        created += 1
    audit.record(
        actor=actor, action="quality.map_requirements", entity=process, changes={"created": created}
    )
    return created


# --- Snapshots -------------------------------------------------------------------------------


def configuration_snapshot(process: QualityProcess) -> dict[str, Any]:
    """Everything needed to reconstruct the context the process worked in."""
    model = process.evaluation_model
    version = process.framework_version
    return {
        "process": {
            "id": process.pk,
            "name": process.name,
            "kind": process.kind,
            "subject_kind": process.subject_kind,
            "program": str(process.program) if process.program_id else None,
            "responsible_unit": str(process.responsible_unit),
            "objectives": process.objectives,
            "period": str(process.period) if process.period_id else None,
            "reference_date": str(process.reference_date or ""),
            "observation": [
                str(process.observation_start or ""),
                str(process.observation_end or ""),
            ],
            "cutoff_date": str(process.cutoff_date or ""),
            "judgment_depth": process.judgment_depth,
        },
        "framework_version": None
        if version is None
        else {
            "id": version.pk,
            "label": str(version),
            "status": version.status,
            "provisional_pin": process.pin_provisional,
            "pin_reason": process.pin_reason,
        },
        "evaluation_model": None
        if model is None
        else {
            "id": model.pk,
            "code": model.code,
            "version": model.version,
            "scale": [str(model.scale_min), str(model.scale_max)],
            "missing_policy": model.missing_policy,
            "criteria": [
                {"code": c.code, "name": c.name, "weight": str(c.weight), "parent": c.parent_id}
                for c in model.criteria.all()
            ],
            "levels": [{"value": str(lv.value), "label": lv.label} for lv in model.levels.all()],
            "bands": [
                {"code": b.code, "label": b.label, "min": str(b.min_value), "max": str(b.max_value)}
                for b in model.bands.all()
            ],
        },
        "participants": [
            {
                "person": p.person_id,
                "name": str(p.person),
                "role": p.role,
                "responsibilities": p.responsibilities,
            }
            for p in process.participants.select_related("person")
        ],
        "requirements": process.requirements.count(),
    }


def take_snapshot(
    *, process: QualityProcess, moment: str, actor: User, reason: str = ""
) -> ProcessSnapshot:
    snap = ProcessSnapshot.objects.create(
        process=process,
        moment=moment,
        data=configuration_snapshot(process),
        reason=reason,
        taken_by=actor,
    )
    audit.record(actor=actor, action="quality.snapshot", entity=process, changes={"moment": moment})
    return snap


def judgment_blockers(process: QualityProcess) -> list[str]:
    problems: list[str] = []
    if process.deliberations.filter(status="open").exists():
        problems.append(_("Close the open deliberations."))
    pending = AcademicJudgment.objects.filter(
        process=process, status__in=[JudgmentStatus.DRAFT, JudgmentStatus.IN_REVIEW]
    ).count()
    if pending:
        problems.append(_("%(count)s judgments are not approved yet.") % {"count": pending})
    if process.judgment_depth is not None:
        missing = (
            process.requirements.filter(depth=process.judgment_depth)
            .exclude(status=RequirementStatus.NOT_APPLICABLE)
            .exclude(judgments__status=JudgmentStatus.APPROVED)
            .count()
        )
        if missing:
            problems.append(
                _("%(count)s requirements still need an approved formal judgment.")
                % {"count": missing}
            )
    return problems


# --- Lifecycle -------------------------------------------------------------------------------


def _forward(current: str) -> str | None:
    if current in _ORDER and _ORDER.index(current) + 1 < len(_ORDER):
        return _ORDER[_ORDER.index(current) + 1]
    return None


def _backward(current: str) -> str | None:
    if current in _ORDER and _ORDER.index(current) > 0:
        return _ORDER[_ORDER.index(current) - 1]
    return None


def allowed_transitions(process: QualityProcess) -> list[str]:
    status = process.status
    allowed: list[str] = []
    if (nxt := _forward(status)) is not None:
        allowed.append(nxt)
    if (prev := _backward(status)) is not None:
        allowed.append(prev)
    if status == S.REVIEW:
        allowed.append(S.APPROVED)
    if status == S.APPROVED:
        allowed.append(S.SUBMITTED if process.kind in EXTERNAL_KINDS else S.CLOSED)
    if status == S.SUBMITTED:
        allowed.append(S.CLOSED)
    if status == S.CLOSED:
        allowed.append(S.ARCHIVED)
    if status not in LOCKED_STATUSES:
        allowed.append(S.CANCELLED)
    return allowed


def transition_blockers(process: QualityProcess, to_status: str) -> list[str]:
    """Why the move is not possible yet (empty list = allowed)."""
    problems: list[str] = []
    requirements = process.requirements.all()
    if to_status == S.ACTIVE and process.status == S.PLANNING:
        if process.kind in EXTERNAL_KINDS and process.framework_version_id is None:
            problems.append(_("Pin the framework version."))
        if not process.participants.filter(role=ParticipantRole.COORDINATOR).exists():
            problems.append(_("Name at least one coordinator."))
    elif to_status == S.EVIDENCE_COLLECTION and process.status == S.ACTIVE:
        if not requirements.exists():
            problems.append(_("Map the requirements of the framework version."))
    elif to_status == S.CONSOLIDATION and process.status == S.EVALUATION:
        if process.evaluation is not None and process.evaluation.status != EvaluationStatus.CLOSED:
            problems.append(_("Close the evaluation first."))
    elif to_status == S.REVIEW and process.status == S.CONSOLIDATION:
        pending = requirements.exclude(
            status__in=[RequirementStatus.READY, RequirementStatus.NOT_APPLICABLE]
        ).count()
        if pending:
            problems.append(
                _("%(count)s requirements are not ready or marked not applicable.")
                % {"count": pending}
            )
        if not process.findings.exclude(source=FindingSource.EXTERNAL_DECISION).exists():
            problems.append(_("Record the strengths and weaknesses found."))
        problems += judgment_blockers(process)
    elif to_status == S.APPROVED:
        problems += judgment_blockers(process)
        if process.pin_provisional:
            problems.append(
                _("The framework version is provisional (not published or not validated).")
            )
    elif (
        to_status == S.CLOSED
        and process.status == S.SUBMITTED
        and not ExternalDecision.objects.filter(process=process).exists()
    ):
        problems.append(_("Record the authority's decision."))
    return problems


@transaction.atomic
def transition(
    *,
    process_id: int,
    to_status: str,
    actor: User,
    notes: str = "",
    submitted_on: date | None = None,
    external_reference: str = "",
) -> QualityProcess:
    process = _lock(process_id)
    unit = process.responsible_unit
    require(actor, PERM_APPROVE if to_status == S.APPROVED else PERM_TRANSITION, unit)
    if to_status not in allowed_transitions(process):
        raise ValidationError(
            _("A process cannot go from %(from)s to %(to)s.")
            % {"from": S(process.status).label, "to": S(to_status).label}
        )
    backwards = to_status == _backward(process.status)
    if (backwards or to_status == S.CANCELLED) and not notes.strip():
        raise ValidationError({"notes": _("Explain why.")})
    if not backwards and to_status != S.CANCELLED:
        problems = transition_blockers(process, to_status)
        if problems:
            raise ValidationError(problems)
    if to_status == S.SUBMITTED:
        if submitted_on is None:
            raise ValidationError({"submitted_on": _("Record the filing date.")})
        process.submitted_on = submitted_on
        process.external_reference = external_reference.strip()
    if to_status == S.EVALUATION and process.evaluation_model_id and process.evaluation is None:
        process.evaluation = evaluation_services.start_evaluation(
            model_id=process.evaluation_model_id,
            name=str(process)[:300],
            period=process.period.code if process.period_id and process.period else "",
            subject_unit_id=unit.pk,
            actor=actor,
        )
    from_status = process.status
    process.status = to_status
    process.save()
    if to_status == S.ACTIVE and from_status == S.PLANNING:
        take_snapshot(process=process, moment=ProcessSnapshot.Moment.ACTIVATION, actor=actor)
    elif to_status == S.APPROVED:
        take_snapshot(process=process, moment=ProcessSnapshot.Moment.APPROVAL, actor=actor)
    StatusChange.objects.create(
        process=process, from_status=from_status, to_status=to_status, notes=notes, actor=actor
    )
    audit.record(
        actor=actor,
        action="quality.transition",
        entity=process,
        changes={"status": [from_status, to_status]},
        context=notes[:200],
    )
    return process


# --- External decision and follow-up ---------------------------------------------------------


@transaction.atomic
def record_decision(
    *, process_id: int, data: dict[str, Any], recommendations: list[str], actor: User
) -> ExternalDecision:
    process = _lock(process_id)
    require(actor, PERM_DECISION, process.responsible_unit)
    if process.kind not in EXTERNAL_KINDS:
        raise ValidationError(_("Only accreditation and registration processes have decisions."))
    if process.status != S.SUBMITTED:
        raise ValidationError(_("Record the decision after the process was submitted."))
    if ExternalDecision.objects.filter(process=process).exists():
        raise ValidationError(_("The decision is already recorded."))
    decision = ExternalDecision(process=process, recorded_by=actor, **data)
    decision.full_clean()
    decision.save()
    for text in recommendations:
        if text.strip():
            Finding.objects.create(
                process=process,
                kind=FindingKind.RECOMMENDATION,
                source=FindingSource.EXTERNAL_DECISION,
                description=text.strip(),
                created_by=actor,
            )
    audit.record(
        actor=actor,
        action="quality.record_decision",
        entity=decision,
        changes=audit.snapshot(decision),
    )
    return decision


_PLAN_ORIGIN = {
    ProcessKind.SELF_EVALUATION: "self_evaluation",
    ProcessKind.ACCREDITATION: "accreditation",
    ProcessKind.QUALIFIED_REGISTRATION: "qualified_registration",
}


@transaction.atomic
def create_improvement_plan(
    *,
    process_id: int,
    finding_ids: list[int],
    title: str,
    start_date: date,
    end_date: date,
    actor: User,
) -> int:
    """Turn weaknesses and recommendations into an improvement plan with one action each.
    Returns the plan id. Findings keep a link to the plan and action they produced."""
    process = _lock(process_id)
    require(actor, PERM_CHANGE, process.responsible_unit)
    findings = list(
        Finding.objects.select_for_update().filter(
            process=process,
            pk__in=finding_ids,
            kind__in=[FindingKind.WEAKNESS, FindingKind.RECOMMENDATION],
            improvement_plan__isnull=True,
        )
    )
    if not findings or len(findings) != len(set(finding_ids)):
        raise ValidationError(
            _("Choose weaknesses or recommendations of this process that have no plan yet.")
        )
    plan = plan_services.create_plan(
        title=title,
        origin=_PLAN_ORIGIN[ProcessKind(process.kind)],
        origin_reference=f"{process.pk}: {process.name}",
        responsible_unit_id=process.responsible_unit_id,
        start_date=start_date,
        end_date=end_date,
        actor=actor,
    )
    for finding in findings:
        action = plan_services.add_action(
            plan_id=plan.pk,
            description=finding.description,
            deadline=end_date,
            actor=actor,
            priority="high" if finding.kind == FindingKind.RECOMMENDATION else "medium",
        )
        # A follow-up link, not a content change: allowed after approval.
        Finding.objects.filter(pk=finding.pk).update(
            improvement_plan=plan, improvement_action=action
        )
    audit.record(
        actor=actor,
        action="quality.create_improvement_plan",
        entity=process,
        changes={"plan": plan.pk, "findings": [f.pk for f in findings]},
    )
    return plan.pk
