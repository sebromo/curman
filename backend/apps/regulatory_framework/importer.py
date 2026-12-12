"""Repeatable import of regulatory datasets (JSON files under version control or supplied by an
operator). See docs/REGULATORY-FRAMEWORK.md for the file format.

Guarantees:

* Everything created is ``pending_validation``; versions are created as drafts. The file cannot
  set a verification status or publish anything.
* Re-running the same file changes nothing (natural keys; a run without changes is recorded as
  ``unchanged``).
* Records that were validated, or belong to a version that is no longer a draft, are never
  overwritten: a difference is reported as a conflict for a person to resolve.
* Nothing is deleted. Records missing from the file are reported, not removed.
* Each non-dry run is recorded as an ``ImportBatch`` (and in the audit trail).
"""

import hashlib
import json
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.utils.translation import gettext as _

from apps.access_control.services import require
from apps.audit import services as audit
from apps.identity.models import User

from .models import (
    AccessKind,
    ApplicabilityRule,
    DateBasis,
    FrameworkDomain,
    FrameworkNode,
    FrameworkNodeType,
    FrameworkVersion,
    ImportBatch,
    ImportStatus,
    InstrumentRelation,
    InstrumentSource,
    InstrumentType,
    LegalStatus,
    ProcessType,
    RegulatoryFramework,
    RegulatoryInstrument,
    RelationType,
    RuleBasis,
    RuleEffect,
    SourceKind,
    SubjectKind,
    VerificationStatus,
    VersionStatus,
)

IMPORT_PERMISSION = "regulatory_framework.import_dataset"
PENDING = VerificationStatus.PENDING_VALIDATION


class DatasetError(ValidationError):
    """The dataset file is malformed; nothing was imported."""


@dataclass
class ImportReport:
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    changes: list[dict[str, str]] = field(default_factory=list)
    conflicts: list[dict[str, str]] = field(default_factory=list)
    batch: ImportBatch | None = None

    @property
    def counts(self) -> dict[str, int]:
        return {
            "created": self.created,
            "updated": self.updated,
            "unchanged": self.unchanged,
            "conflicts": len(self.conflicts),
        }

    def note(self, kind: str, key: str, action: str) -> None:
        if action == "created":
            self.created += 1
        elif action == "updated":
            self.updated += 1
        else:
            self.unchanged += 1
            return
        self.changes.append({"kind": kind, "key": key, "action": action})

    def conflict(self, kind: str, key: str, reason: str) -> None:
        self.conflicts.append({"kind": kind, "key": key, "reason": reason})


class _Rollback(Exception):
    pass


# ---------------------------------------------------------------------------------------------
# Parsing helpers: strict, with the path of the offending value in the message.


def _req(obj: dict[str, Any], key: str, where: str) -> Any:
    if key not in obj or obj[key] in (None, ""):
        raise DatasetError(f"{where}: missing '{key}'")
    return obj[key]


def _date(value: Any, where: str) -> date | None:
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(str(value))
    except ValueError as exc:
        raise DatasetError(f"{where}: invalid date {value!r}") from exc


def _choice(value: Any, choices: type[models.TextChoices], where: str) -> str:
    if value not in choices.values:
        raise DatasetError(f"{where}: {value!r} is not one of {sorted(choices.values)}")
    return str(value)


def _only(obj: dict[str, Any], allowed: set[str], where: str) -> None:
    unknown = set(obj) - allowed
    if unknown:
        raise DatasetError(f"{where}: unknown fields {sorted(unknown)}")
    if "verification_status" in obj:
        raise DatasetError(f"{where}: datasets cannot set a verification status")


# ---------------------------------------------------------------------------------------------


def _differences(instance: models.Model, values: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in values.items() if getattr(instance, k) != v}


def _upsert[M: models.Model](
    report: ImportReport,
    model: type[M],
    lookup: dict[str, Any],
    values: dict[str, Any],
    *,
    kind: str,
    key: str,
    editable: Any = None,
) -> M:
    """Create, update (only if `editable(instance)`), or report a conflict."""
    instance = model._default_manager.select_for_update().filter(**lookup).first()
    if instance is None:
        instance = model(**lookup, **values)
        instance.full_clean(validate_unique=False, validate_constraints=False)
        instance.save()
        report.note(kind, key, "created")
        return instance
    diff = _differences(instance, values)
    if not diff:
        report.note(kind, key, "unchanged")
        return instance
    if editable is not None and not editable(instance):
        report.conflict(
            kind, key, _("Locked record differs from the dataset: %s") % ", ".join(sorted(diff))
        )
        return instance
    for name, value in diff.items():
        setattr(instance, name, value)
    instance.full_clean(validate_unique=False, validate_constraints=False)
    instance.save()
    report.note(kind, key, "updated")
    return instance


def _pending(instance: Any) -> bool:
    return bool(instance.verification_status == PENDING)


INSTRUMENT_FIELDS = {
    "key",
    "issuing_authority",
    "document_type",
    "number",
    "year",
    "official_name",
    "official_name_en",
    "summary",
    "summary_en",
    "issue_date",
    "publication_date",
    "gazette_reference",
    "effective_from",
    "effective_until",
    "source_url",
    "source_kind",
    "legal_status",
    "provenance_notes",
    "sources",
}


def _import_instruments(
    data: list[dict[str, Any]], report: ImportReport
) -> dict[str, RegulatoryInstrument]:
    by_key: dict[str, RegulatoryInstrument] = {}
    for i, item in enumerate(data):
        where = f"instruments[{i}]"
        _only(item, INSTRUMENT_FIELDS, where)
        key = str(_req(item, "key", where))
        lookup = {
            "issuing_authority": _req(item, "issuing_authority", where),
            "document_type": _choice(
                _req(item, "document_type", where), InstrumentType, f"{where}.document_type"
            ),
            "number": str(_req(item, "number", where)),
            "year": int(_req(item, "year", where)),
        }
        values = {
            "official_name": _req(item, "official_name", where),
            "official_name_en": item.get("official_name_en", ""),
            "summary": item.get("summary", ""),
            "summary_en": item.get("summary_en", ""),
            "issue_date": _date(item.get("issue_date"), f"{where}.issue_date"),
            "publication_date": _date(item.get("publication_date"), f"{where}.publication_date"),
            "gazette_reference": item.get("gazette_reference", ""),
            "effective_from": _date(item.get("effective_from"), f"{where}.effective_from"),
            "effective_until": _date(item.get("effective_until"), f"{where}.effective_until"),
            "source_url": item.get("source_url", ""),
            "source_kind": _choice(
                item.get("source_kind", SourceKind.OFFICIAL_INSTRUMENT),
                SourceKind,
                f"{where}.source_kind",
            ),
            "legal_status": _choice(
                item.get("legal_status", LegalStatus.UNVERIFIED),
                LegalStatus,
                f"{where}.legal_status",
            ),
            "provenance_notes": item.get("provenance_notes", ""),
        }
        instrument = _upsert(
            report,
            RegulatoryInstrument,
            lookup,
            values,
            kind="instrument",
            key=key,
            editable=_pending,
        )
        by_key[key] = instrument
        for j, src in enumerate(item.get("sources", [])):
            swhere = f"{where}.sources[{j}]"
            _only(src, {"url", "publisher", "access_kind", "accessed_on", "notes"}, swhere)
            _upsert(
                report,
                InstrumentSource,
                {"instrument": instrument, "url": _req(src, "url", swhere)},
                {
                    "publisher": src.get("publisher", ""),
                    "access_kind": _choice(
                        _req(src, "access_kind", swhere), AccessKind, f"{swhere}.access_kind"
                    ),
                    "accessed_on": _date(src.get("accessed_on"), f"{swhere}.accessed_on"),
                    "notes": src.get("notes", ""),
                },
                kind="instrument_source",
                key=f"{key}:{src['url']}",
                editable=lambda _s, inst=instrument: _pending(inst),
            )
    return by_key


def _ref[T](refs: dict[str, T], key: Any, where: str) -> T:
    if key not in refs:
        raise DatasetError(f"{where}: unknown reference {key!r}")
    return refs[key]


def _import_relations(
    data: list[dict[str, Any]],
    instruments: dict[str, RegulatoryInstrument],
    report: ImportReport,
) -> None:
    for i, item in enumerate(data):
        where = f"relations[{i}]"
        _only(item, {"source", "target", "relation_type", "notes"}, where)
        source = _ref(instruments, _req(item, "source", where), f"{where}.source")
        target = _ref(instruments, _req(item, "target", where), f"{where}.target")
        relation_type = _choice(
            _req(item, "relation_type", where), RelationType, f"{where}.relation_type"
        )
        _upsert(
            report,
            InstrumentRelation,
            {"source": source, "target": target, "relation_type": relation_type},
            {"notes": item.get("notes", "")},
            kind="relation",
            key=f"{item['source']} {relation_type} {item['target']}",
            editable=lambda _r, s=source, t=target: _pending(s) and _pending(t),
        )


def _import_process_types(
    data: list[dict[str, Any]], report: ImportReport
) -> dict[str, ProcessType]:
    result: dict[str, ProcessType] = {}
    for i, item in enumerate(data):
        where = f"process_types[{i}]"
        _only(item, {"code", "domain", "name", "name_en", "description"}, where)
        code = str(_req(item, "code", where))
        result[code] = _upsert(
            report,
            ProcessType,
            {"code": code},
            {
                "domain": _choice(_req(item, "domain", where), FrameworkDomain, f"{where}.domain"),
                "name": _req(item, "name", where),
                "name_en": item.get("name_en", ""),
                "description": item.get("description", ""),
            },
            kind="process_type",
            key=code,
        )
    return result


def _version_editable(version: FrameworkVersion) -> bool:
    return version.status == VersionStatus.DRAFT and _pending(version)


def _import_frameworks(
    data: list[dict[str, Any]],
    instruments: dict[str, RegulatoryInstrument],
    report: ImportReport,
) -> dict[str, FrameworkVersion]:
    versions: dict[str, FrameworkVersion] = {}
    for i, item in enumerate(data):
        where = f"frameworks[{i}]"
        _only(
            item,
            {"code", "domain", "name", "name_en", "description", "description_en"}
            | {"node_types", "versions"},
            where,
        )
        code = str(_req(item, "code", where))
        framework = _upsert(
            report,
            RegulatoryFramework,
            {"code": code},
            {
                "domain": _choice(_req(item, "domain", where), FrameworkDomain, f"{where}.domain"),
                "name": _req(item, "name", where),
                "name_en": item.get("name_en", ""),
                "description": item.get("description", ""),
                "description_en": item.get("description_en", ""),
            },
            kind="framework",
            key=code,
        )
        node_types: dict[str, FrameworkNodeType] = {}
        for j, nt in enumerate(item.get("node_types", [])):
            nwhere = f"{where}.node_types[{j}]"
            _only(nt, {"code", "name", "name_en", "level"}, nwhere)
            nt_code = str(_req(nt, "code", nwhere))
            node_types[nt_code] = _upsert(
                report,
                FrameworkNodeType,
                {"framework": framework, "code": nt_code},
                {
                    "name": _req(nt, "name", nwhere),
                    "name_en": nt.get("name_en", ""),
                    "level": int(nt.get("level", j)),
                },
                kind="node_type",
                key=f"{code}:{nt_code}",
                # Levels of a type already used by nodes must not move.
                editable=lambda t: not FrameworkNode.objects.filter(node_type=t).exists(),
            )
        for j, v in enumerate(item.get("versions", [])):
            vwhere = f"{where}.versions[{j}]"
            version = _import_version(
                v, framework, node_types, instruments, versions, report, vwhere
            )
            versions[f"{code}:{version.label}"] = version
    return versions


def _import_version(
    item: dict[str, Any],
    framework: RegulatoryFramework,
    node_types: dict[str, FrameworkNodeType],
    instruments: dict[str, RegulatoryInstrument],
    known: dict[str, FrameworkVersion],
    report: ImportReport,
    where: str,
) -> FrameworkVersion:
    _only(
        item,
        {"label", "description", "description_en", "transitional_provisions"}
        | {"effective_from", "effective_until", "supersedes", "instruments", "nodes"},
        where,
    )
    label = str(_req(item, "label", where))
    key = f"{framework.code}:{label}"
    supersedes = None
    if item.get("supersedes"):
        supersedes = _ref(known, f"{framework.code}:{item['supersedes']}", f"{where}.supersedes")
    is_new = not FrameworkVersion.objects.filter(framework=framework, label=label).exists()
    version = _upsert(
        report,
        FrameworkVersion,
        {"framework": framework, "label": label},
        {
            "description": item.get("description", ""),
            "description_en": item.get("description_en", ""),
            "transitional_provisions": item.get("transitional_provisions", ""),
            "effective_from": _date(item.get("effective_from"), f"{where}.effective_from"),
            "effective_until": _date(item.get("effective_until"), f"{where}.effective_until"),
            "supersedes_id": supersedes.pk if supersedes else None,
        },
        kind="version",
        key=key,
        editable=_version_editable,
    )
    wanted = {_ref(instruments, k, f"{where}.instruments").pk for k in item.get("instruments", [])}
    current = set(version.instruments.values_list("pk", flat=True))
    if wanted != current:
        if _version_editable(version):
            version.instruments.set(wanted)
            if not is_new:
                report.note("version_instruments", key, "updated")
        else:
            report.conflict("version_instruments", key, _("Locked version has other sources."))

    nodes: dict[str, FrameworkNode] = {}
    for n, node in enumerate(item.get("nodes", [])):
        nwhere = f"{where}.nodes[{n}]"
        _only(
            node,
            {"code", "type", "parent", "name", "name_en", "description", "description_en"}
            | {"position", "source", "source_reference"},
            nwhere,
        )
        node_code = str(_req(node, "code", nwhere))
        values = {
            "node_type_id": _ref(node_types, _req(node, "type", nwhere), f"{nwhere}.type").pk,
            "parent_id": (
                _ref(nodes, node["parent"], f"{nwhere}.parent").pk if node.get("parent") else None
            ),
            "name": _req(node, "name", nwhere),
            "name_en": node.get("name_en", ""),
            "description": node.get("description", ""),
            "description_en": node.get("description_en", ""),
            "position": int(node.get("position", n)),
            "source_instrument_id": (
                _ref(instruments, node["source"], f"{nwhere}.source").pk
                if node.get("source")
                else None
            ),
            "source_reference": node.get("source_reference", ""),
        }
        existing = FrameworkNode.objects.filter(version=version, code=node_code).first()
        if version.status != VersionStatus.DRAFT:
            if existing is None or _differences(existing, values):
                report.conflict("node", f"{key}:{node_code}", _("The version is not a draft."))
            else:
                report.note("node", f"{key}:{node_code}", "unchanged")
            if existing is not None:
                nodes[node_code] = existing
            continue
        nodes[node_code] = _upsert(
            report,
            FrameworkNode,
            {"version": version, "code": node_code},
            values,
            kind="node",
            key=f"{key}:{node_code}",
            editable=_pending,
        )
    if "nodes" in item:
        missing = FrameworkNode.objects.filter(version=version).exclude(code__in=list(nodes))
        for code in missing.values_list("code", flat=True):
            report.conflict("node", f"{key}:{code}", _("In the database but not in the dataset."))
    return version


RULE_FIELDS = {
    "code",
    "process_type",
    "version",
    "subject_kind",
    "date_basis",
    "applies_from",
    "applies_until",
    "effect",
    "priority",
    "source",
    "source_reference",
    "basis",
    "notes",
    "notes_en",
}


def _import_rules(
    data: list[dict[str, Any]],
    process_types: dict[str, ProcessType],
    versions: dict[str, FrameworkVersion],
    instruments: dict[str, RegulatoryInstrument],
    report: ImportReport,
) -> None:
    for i, item in enumerate(data):
        where = f"rules[{i}]"
        _only(item, RULE_FIELDS, where)
        code = str(_req(item, "code", where))
        _upsert(
            report,
            ApplicabilityRule,
            {"code": code},
            {
                "process_type_id": _ref(
                    process_types, _req(item, "process_type", where), f"{where}.process_type"
                ).pk,
                "framework_version_id": _ref(
                    versions, _req(item, "version", where), f"{where}.version"
                ).pk,
                "subject_kind": _choice(
                    item.get("subject_kind", SubjectKind.ANY), SubjectKind, f"{where}.subject_kind"
                ),
                "date_basis": _choice(
                    item.get("date_basis", DateBasis.FILING_DATE), DateBasis, f"{where}.date_basis"
                ),
                "applies_from": _date(item.get("applies_from"), f"{where}.applies_from"),
                "applies_until": _date(item.get("applies_until"), f"{where}.applies_until"),
                "effect": _choice(_req(item, "effect", where), RuleEffect, f"{where}.effect"),
                "priority": int(item.get("priority", 100)),
                "source_instrument_id": _ref(
                    instruments, _req(item, "source", where), f"{where}.source"
                ).pk,
                "source_reference": item.get("source_reference", ""),
                "basis": _choice(
                    item.get("basis", RuleBasis.INTERPRETATION), RuleBasis, f"{where}.basis"
                ),
                "notes": item.get("notes", ""),
                "notes_en": item.get("notes_en", ""),
            },
            kind="rule",
            key=code,
            editable=_pending,
        )


def parse_dataset(raw: bytes) -> dict[str, Any]:
    try:
        data = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise DatasetError(f"invalid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise DatasetError("the dataset must be a JSON object")
    _only(
        data,
        {"dataset", "instruments", "relations", "process_types", "frameworks", "rules"},
        "dataset file",
    )
    meta = _req(data, "dataset", "dataset file")
    _req(meta, "code", "dataset")
    _req(meta, "version", "dataset")
    return data


def import_dataset(
    raw: bytes, *, file_name: str, actor: User, dry_run: bool = False
) -> ImportReport:
    """Validates and applies a dataset in one transaction (rolled back when `dry_run`)."""
    require(actor, IMPORT_PERMISSION)
    data = parse_dataset(raw)
    report = ImportReport()
    try:
        with transaction.atomic():
            instruments = _import_instruments(data.get("instruments", []), report)
            _import_relations(data.get("relations", []), instruments, report)
            process_types = _import_process_types(data.get("process_types", []), report)
            versions = _import_frameworks(data.get("frameworks", []), instruments, report)
            _import_rules(data.get("rules", []), process_types, versions, instruments, report)
            if dry_run:
                raise _Rollback
            meta = data["dataset"]
            report.batch = ImportBatch.objects.create(
                dataset_code=meta["code"],
                dataset_version=str(meta["version"]),
                file_name=file_name[:300],
                sha256=hashlib.sha256(raw).hexdigest(),
                status=(
                    ImportStatus.APPLIED
                    if report.created or report.updated
                    else ImportStatus.UNCHANGED
                ),
                imported_by=actor,
                counts=report.counts,
                changes=report.changes,
                conflicts=report.conflicts,
            )
            audit.record(
                actor=actor,
                action="regulatory.import",
                entity=report.batch,
                changes=report.counts,
            )
    except _Rollback:
        pass
    return report
