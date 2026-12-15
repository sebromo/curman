import json
from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser

from apps.module_registry import operations


class Command(BaseCommand):
    help = (
        "Checks database and migrations, e-mail delivery, private storage and configuration. "
        "Exit code 1 when a check fails (2 with --strict when one warns), for monitoring."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--json", action="store_true", help="One JSON document.")
        parser.add_argument("--strict", action="store_true", help="Treat warnings as failures.")
        parser.add_argument("--stale-email-minutes", type=int, default=60)
        parser.add_argument("--min-free-gb", type=float, default=5.0)

    def handle(self, *args: Any, **options: Any) -> None:
        results = operations.run(options["stale_email_minutes"], options["min_free_gb"])
        if options["json"]:
            self.stdout.write(
                json.dumps([{"check": n, "status": s, "detail": d} for n, s, d in results])
            )
        else:
            for name, status, detail in results:
                self.stdout.write(f"{status.upper():<5} {name}: {detail}")
        statuses = {status for _name, status, _detail in results}
        if operations.FAIL in statuses:
            raise CommandError("At least one check failed.", returncode=1)
        if options["strict"] and operations.WARN in statuses:
            raise CommandError("At least one check warned.", returncode=2)
