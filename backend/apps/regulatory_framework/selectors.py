"""Read models for the regulatory framework (public to other modules)."""

from typing import Any

from django.db.models import Count, Q, QuerySet

from .models import FrameworkNode, FrameworkVersion, RegulatoryInstrument, VerificationStatus


def instruments() -> QuerySet[RegulatoryInstrument]:
    return RegulatoryInstrument.objects.prefetch_related(
        "sources",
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
