import time

from django.core.cache import cache


class HousekeepingMiddleware:
    """Runs the scheduled booking rules (48 h expirations, automatic cancellations, 24 h reminders).

    In production these run from a cron job (``python manage.py run_scheduled_tasks``);
    in the prototype they also run at most once a minute while people use the site.
    """

    INTERVAL = 60

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # add() only succeeds when the key is absent, atomically: one request claims the run, and the
        # key expires after INTERVAL so the next minute's first request claims the next one
        if cache.add("khadamni:housekeeping", time.time(), self.INTERVAL):
            try:
                from bookings.services import BookingManager

                BookingManager.run_scheduled_tasks()
            except Exception:  # never block a page because of background work
                pass
        return self.get_response(request)
