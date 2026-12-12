from django.conf import settings
from django.db import models


class ModuleState(models.Model):
    """Persisted enabled flag of a functional module. Absent row = enabled (the default)."""

    code = models.SlugField(max_length=60, unique=True)
    enabled = models.BooleanField(default=True)
    changed_at = models.DateTimeField(auto_now=True)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+"
    )

    class Meta:
        default_permissions = ("view", "change")

    def __str__(self) -> str:
        return f"{self.code}: {'enabled' if self.enabled else 'disabled'}"
