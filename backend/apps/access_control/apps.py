from django.apps import AppConfig


class AccessControlConfig(AppConfig):
    name = "apps.access_control"
    label = "access_control"

    def ready(self) -> None:
        from . import checks  # noqa: F401 — registers the system checks
