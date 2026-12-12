from typing import Any

from django.db.models import Count, Q, QuerySet
from django.utils import timezone

from .models import FINAL_ACTION_STATUSES, ImprovementAction


def overdue(actions: QuerySet[ImprovementAction]) -> QuerySet[ImprovementAction]:
    return actions.filter(deadline__lt=timezone.localdate()).exclude(
        status__in=FINAL_ACTION_STATUSES
    )


def summary(actions: QuerySet[ImprovementAction]) -> dict[str, Any]:
    by_status = {
        row["status"]: row["n"] for row in actions.values("status").annotate(n=Count("id"))
    }
    total = sum(by_status.values())
    done = by_status.get("verified", 0)
    return {
        "total": total,
        "by_status": by_status,
        "overdue": overdue(actions).count(),
        "completion_rate": (done / total) if total else 0,
    }


def by_unit(actions: QuerySet[ImprovementAction]) -> list[dict[str, Any]]:
    today = timezone.localdate()
    rows = actions.values("plan__responsible_unit__name").annotate(
        total=Count("id"),
        verified=Count("id", filter=Q(status="verified")),
        overdue=Count("id", filter=Q(deadline__lt=today) & ~Q(status__in=FINAL_ACTION_STATUSES)),
    )
    return [
        {
            "unit": r["plan__responsible_unit__name"],
            "total": r["total"],
            "verified": r["verified"],
            "overdue": r["overdue"],
        }
        for r in rows
    ]
