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
        now = time.time()
        last = cache.get("khadamni:housekeeping")
        if last is None or now - last > self.INTERVAL:
            cache.set("khadamni:housekeeping", now, None)
            try:
                from bookings.services import BookingManager

                BookingManager.run_scheduled_tasks()
            except Exception:  # never block a page because of background work
                pass
        return self.get_response(request)
