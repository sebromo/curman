"""Read models for the regulatory framework (public to other modules)."""

from typing import Any

from django.db.models import Count, Q, QuerySet
from django.utils.translation import gettext as _

from .models import (
    FrameworkNode,
    FrameworkVersion,
    LegalStatus,
    RegulatoryInstrument,
    VerificationStatus,
    meets_verification_standard,
    required_verification,
)


def instruments() -> QuerySet[RegulatoryInstrument]:
    return RegulatoryInstrument.objects.prefetch_related(
        "sources",
        "documents",
        "outgoing_relations__source",
        "outgoing_relations__target",
        "incoming_relations__source",
        "incoming_relations__target",
    )


def versions() -> QuerySet[FrameworkVersion]:
    return FrameworkVersion.objects.select_related("framework").annotate(
        node_count=Count("nodes", distinct=True),
        pending_node_count=Count(
            "nodes",
            filter=Q(nodes__verification_status=VerificationStatus.PENDING_VALIDATION),
            distinct=True,
        ),
    )


def version_tree(version: FrameworkVersion) -> list[dict[str, Any]]:
    """The version's structure, depth-first (parents before children), with each node's depth."""
    nodes = list(
        FrameworkNode.objects.filter(version=version)
        .select_related("node_type")
        .order_by("position", "code")
    )
    by_parent: dict[int | None, list[FrameworkNode]] = {}
    for node in nodes:
        by_parent.setdefault(node.parent_id, []).append(node)
    flat: list[dict[str, Any]] = []

    def walk(parent_id: int | None, depth: int) -> None:
        for n in by_parent.get(parent_id, []):
            flat.append(
                {
                    "id": n.pk,
                    "parent_id": n.parent_id,
                    "depth": depth,
                    "code": n.code,
                    "name": n.name,
                    "name_en": n.name_en,
                    "node_type_code": n.node_type.code,
                    "source_reference": n.source_reference,
                    "verification_status": n.verification_status,
                }
            )
            walk(n.pk, depth + 1)

    walk(None, 0)
    return flat


def is_published(version_id: int) -> bool:
    """For other modules that pin a version: only published/superseded versions are official."""
    return FrameworkVersion.objects.filter(
        pk=version_id, status__in=["published", "superseded"]
    ).exists()


def publication_blockers(version: FrameworkVersion) -> list[str]:
    """Everything that keeps `version` from meeting the configured verification standard:
    the version itself, every structure element, its source instruments and the instruments
    cited by its structure."""
    level = VerificationStatus(required_verification()).label
    problems: list[str] = []
    if not meets_verification_standard(version.verification_status):
        problems.append(
            _("The version must be at least “%(level)s” to be published.") % {"level": level}
        )
    nodes = list(version.nodes.values_list("code", "verification_status"))
    weak_nodes = [code for code, status in nodes if not meets_verification_standard(status)]
    if weak_nodes:
        problems.append(
            _("%(count)s structure elements are below “%(level)s”: %(codes)s.")
            % {"count": len(weak_nodes), "level": level, "codes": ", ".join(weak_nodes[:10])}
        )
    if not version.instruments.exists():
        problems.append(_("The version must cite at least one source instrument."))
    instruments = RegulatoryInstrument.objects.filter(
        Q(framework_versions=version)
        | Q(pk__in=version.nodes.exclude(source_instrument=None).values("source_instrument"))
    ).distinct()
    instruments = instruments.annotate(
        verified_documents=Count(
            "documents", filter=Q(documents__verified_at__isnull=False), distinct=True
        )
    )
    weak: list[str] = []
    no_document: list[str] = []
    no_legal_status: list[str] = []
    undated: list[str] = []
    for instrument in instruments:
        name = str(instrument)
        if not meets_verification_standard(instrument.verification_status):
            weak.append(name)
        if not instrument.verified_documents:
            no_document.append(name)
        if instrument.legal_status == LegalStatus.UNVERIFIED:
            no_legal_status.append(name)
        if instrument.issue_date is None:
            undated.append(name)
    if weak:
        problems.append(
            _("Source instruments below “%(level)s”: %(names)s.")
            % {"level": level, "names": "; ".join(weak)}
        )
    if no_document:
        problems.append(
            _("Source instruments without a verified copy of their text: %(names)s.")
            % {"names": "; ".join(no_document)}
        )
    if no_legal_status:
        problems.append(
            _("Source instruments whose legal status has not been established: %(names)s.")
            % {"names": "; ".join(no_legal_status)}
        )
    if undated:
        problems.append(
            _("Source instruments without an issue date: %(names)s.")
            % {"names": "; ".join(undated)}
        )
    return problems
