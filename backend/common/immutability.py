from collections.abc import Collection
from typing import Any

from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext as _


class LockedRecordError(ValidationError):
    """A record that belongs to a published/closed parent cannot be modified."""


def ensure_parent_editable(
    parent_model: type[models.Model], pk: Any, allowed: Collection[str] = ("draft",)
) -> None:
    """Checks the *stored* parent status so stale in-memory objects cannot bypass the lock."""
    status = parent_model._default_manager.filter(pk=pk).values_list("status", flat=True).first()
    if status not in allowed:
        raise LockedRecordError(_("This record can only be changed while its parent is a draft."))
