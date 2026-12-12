from pathlib import Path
from typing import Any

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management.base import BaseCommand, CommandError, CommandParser

from apps.identity.models import User
from apps.regulatory_framework.importer import import_dataset

DEFAULT_DATASET = Path(__file__).resolve().parents[2] / "data" / "baseline-co.json"


class Command(BaseCommand):
    help = (
        "Imports a regulatory dataset (JSON). Imported content is pending validation and "
        "versions stay drafts; nothing is published. Safe to re-run."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "path",
            nargs="?",
            default=str(DEFAULT_DATASET),
            help="Dataset file (default: the bundled baseline).",
        )
        parser.add_argument(
            "--actor",
            required=True,
            help="Username of the person responsible for the import (needs import permission).",
        )
        parser.add_argument(
            "--dry-run", action="store_true", help="Validate and report without saving."
        )

    def handle(self, *args: Any, **options: Any) -> None:
        path = Path(options["path"])
        if not path.is_file():
            raise CommandError(f"Dataset not found: {path}")
        try:
            actor = User.objects.get(username=options["actor"], is_active=True)
        except User.DoesNotExist as exc:
            raise CommandError(f"Unknown or inactive user: {options['actor']}") from exc
        try:
            report = import_dataset(
                path.read_bytes(), file_name=path.name, actor=actor, dry_run=options["dry_run"]
            )
        except PermissionDenied as exc:
            raise CommandError("The actor lacks regulatory_framework.import_dataset.") from exc
        except ValidationError as exc:
            raise CommandError("; ".join(exc.messages)) from exc

        prefix = "[dry run] " if options["dry_run"] else ""
        counts = report.counts
        self.stdout.write(
            f"{prefix}created={counts['created']} updated={counts['updated']} "
            f"unchanged={counts['unchanged']} conflicts={counts['conflicts']}"
        )
        for change in report.changes:
            self.stdout.write(f"  {change['action']}: {change['kind']} {change['key']}")
        for conflict in report.conflicts:
            self.stderr.write(
                f"  CONFLICT {conflict['kind']} {conflict['key']}: {conflict['reason']}"
            )
        if report.batch is not None:
            self.stdout.write(f"Recorded import batch #{report.batch.pk} ({report.batch.status}).")
