from django.core.management.base import BaseCommand, CommandParser

from apps.notifications.services import deliver_pending_emails
from apps.workspace.reminders import send_reminders


class Command(BaseCommand):
    help = (
        "Creates deadline and overdue reminders (idempotent) and sends pending notification "
        "e-mails. Schedule it daily, e.g. from cron or a systemd timer."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--no-email", action="store_true")

    def handle(self, *args: object, **options: object) -> None:
        created = send_reminders()
        self.stdout.write("reminders " + " ".join(f"{k}={v}" for k, v in created.items()))
        if not options.get("no_email"):
            stats = deliver_pending_emails()
            self.stdout.write(f"emails sent={stats['sent']} failed={stats['failed']}")
