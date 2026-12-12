from django.apps import AppConfig


class RegulatoryFrameworkConfig(AppConfig):
    name = "apps.regulatory_framework"
    label = "regulatory_framework"

    def ready(self) -> None:
        from .models import required_verification

        required_verification()  # fail fast on an invalid CURMAN_REGULATORY_MIN_VERIFICATION
