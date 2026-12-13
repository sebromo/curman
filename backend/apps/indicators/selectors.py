"""Read queries for the indicator catalog and observation history."""

from django.db.models import Count, Prefetch, QuerySet

from .models import (
    IndicatorDefinition,
    IndicatorObservation,
    IndicatorObservationRevision,
)


def definitions() -> QuerySet[IndicatorDefinition]:
    return IndicatorDefinition.objects.select_related("responsible_unit", "created_by").annotate(
        observation_count=Count("observations", distinct=True)
    )


def observations() -> QuerySet[IndicatorObservation]:
    return IndicatorObservation.objects.select_related(
        "definition", "definition__responsible_unit", "responsible_unit"
    ).prefetch_related(
        Prefetch(
            "revisions",
            queryset=IndicatorObservationRevision.objects.select_related(
                "created_by"
            ).prefetch_related("validations"),
        )
    )


def revisions(observation_id: int) -> QuerySet[IndicatorObservationRevision]:
    return IndicatorObservationRevision.objects.filter(
        observation_id=observation_id
    ).select_related("created_by")
