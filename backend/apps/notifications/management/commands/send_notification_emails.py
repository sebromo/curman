from django.core.management.base import BaseCommand

from apps.notifications.services import deliver_pending_emails


class Command(BaseCommand):
    help = "Sends pending notification e-mails (retries failed ones up to three times)."

    def handle(self, *args: object, **options: object) -> None:
        stats = deliver_pending_emails()
        self.stdout.write(
            f"sent={stats['sent']} failed={stats['failed']} skipped={stats['skipped']}"
        )
