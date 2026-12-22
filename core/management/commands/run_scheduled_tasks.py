from django.core.management.base import BaseCommand

from bookings.services import BookingManager


class Command(BaseCommand):
    help = "Expires unanswered requests, cancels unconfirmed changes and sends the 24 h reminders."

    def handle(self, *args, **options):
        done = BookingManager.run_scheduled_tasks()
        self.stdout.write(self.style.SUCCESS(
            f"{done['expired']} expired, {done['auto_cancelled']} cancelled automatically, "
            f"{done['reminders']} reminders sent."))
