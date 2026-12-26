import datetime as dt
import uuid
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext, gettext_lazy as _, gettext_noop

from listings.models import Listing, PricingUnit


class TimeSlotQuerySet(models.QuerySet):
    def overlapping(self, handyman, date, start, end):
        """Slots of this handyman on that day that share some time with [start, end)."""
        return self.filter(handyman=handyman, date=date, start_time__lt=end, end_time__gt=start)


class TimeSlot(models.Model):
    """A slot of the handyman's single availability calendar (shared by all his listings)."""

    handyman = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="time_slots")
    date = models.DateField()
    start_time = models.TimeField()
    end_time = models.TimeField()

    objects = TimeSlotQuerySet.as_manager()

    class Meta:
        db_table = "time_slot"
        ordering = ["date", "start_time"]
        unique_together = [("handyman", "date", "start_time")]

    def __str__(self):
        # Numbers only, so the text reads the same in English and French (it goes into notifications)
        return f"{self.date:%d/%m/%Y} {self.start_time:%H:%M}–{self.end_time:%H:%M}"

    def clean(self):
        if self.start_time and self.end_time and self.start_time >= self.end_time:
            raise ValidationError(gettext("The slot must end after it starts."))

    @property
    def starts_at(self):
        return timezone.make_aware(dt.datetime.combine(self.date, self.start_time))

    @property
    def active_booking(self):
        return self.bookings.filter(status__in=Booking.ACTIVE_STATUSES).first()

    def is_free(self):
        """isFree(): no active booking holds this slot and it is still in the future."""
        return self.starts_at > timezone.now() and not self.bookings.filter(
            status__in=Booking.ACTIVE_STATUSES).exists()


class BookingQuerySet(models.QuerySet):
    def active(self):
        return self.filter(status__in=Booking.ACTIVE_STATUSES)

    def active_for_user(self, user):
        return self.active().filter(models.Q(client=user) | models.Q(listing__handyman=user)).exclude(
            status=Booking.Status.IN_PROGRESS)

    def for_handyman(self, user):
        return self.filter(listing__handyman=user)


class Booking(models.Model):
    """A booking of a listing by a client, for one slot of the handyman's calendar."""

    class Status(models.TextChoices):  # BookingStatus
        PENDING = "pending", _("Pending")
        ACCEPTED = "accepted", _("Accepted")
        AWAITING_CONFIRMATION = "awaiting_confirmation", _("Awaiting confirmation")
        IN_PROGRESS = "in_progress", _("In progress")
        COMPLETED = "completed", _("Completed")
        CANCELLED = "cancelled", _("Cancelled")
        REFUSED = "refused", _("Refused")
        EXPIRED = "expired", _("Expired")

    ACTIVE_STATUSES = (Status.PENDING, Status.ACCEPTED, Status.AWAITING_CONFIRMATION, Status.IN_PROGRESS)
    CANCELLABLE_STATUSES = (Status.PENDING, Status.ACCEPTED, Status.AWAITING_CONFIRMATION)

    client = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="bookings")
    listing = models.ForeignKey(Listing, on_delete=models.PROTECT, related_name="bookings")
    time_slot = models.ForeignKey(TimeSlot, on_delete=models.PROTECT, related_name="bookings")
    created_at = models.DateTimeField(default=timezone.now)
    address = models.CharField(_("address of the job"), max_length=255)
    problem_description = models.TextField(_("description of the problem"))
    status = models.CharField(max_length=25, choices=Status.choices, default=Status.PENDING)
    previous_status = models.CharField(max_length=25, choices=Status.choices, blank=True)
    cancellation_reason = models.TextField(blank=True)
    cancelled_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name="+")
    final_price = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    # Deadline of the answer that is awaited: the handyman's answer while the booking is
    # pending, the client's answer to new terms while it is awaiting confirmation.
    response_deadline = models.DateTimeField(null=True, blank=True)
    reminder_sent = models.BooleanField(default=False)

    objects = BookingQuerySet.as_manager()

    class Meta:
        db_table = "booking"
        ordering = ["-created_at"]
        # the once-a-minute housekeeping and every status tab filter on these
        indexes = [models.Index(fields=["status", "response_deadline"], name="booking_status_deadline")]

    def __str__(self):
        return f"Booking {self.reference}: {self.listing}"

    def get_absolute_url(self):
        return reverse("bookings:detail", args=[self.pk])

    # --- helpers --------------------------------------------------------------
    @property
    def reference(self):
        return f"KH-{self.created_at:%y%m}-{self.pk:04d}"

    @property
    def handyman(self):
        return self.listing.handyman

    @property
    def appointment(self):
        return self.time_slot.starts_at

    @property
    def is_active(self):
        return self.status in self.ACTIVE_STATUSES

    @property
    def is_cancellable(self):
        return self.status in self.CANCELLABLE_STATUSES

    @property
    def hours_left(self):
        if not self.response_deadline:
            return None
        return max(0, int((self.response_deadline - timezone.now()).total_seconds() // 3600))

    def is_party(self, user):
        return user.pk in (self.client_id, self.listing.handyman_id)

    def _set(self, status, **fields):
        self.status = status
        for k, v in fields.items():
            setattr(self, k, v)
        self.save()

    def _require(self, *statuses):
        if self.status not in statuses:
            raise ValidationError(gettext("This booking is “%(status)s”, so that action isn't possible.")
                                  % {"status": self.get_status_display()})

    # --- operations of the class diagram ---------------------------------------
    def accept_booking(self):
        self._require(self.Status.PENDING)
        if self.response_deadline and timezone.now() > self.response_deadline:
            self.expire()
            raise ValidationError(gettext("The 48-hour answer window is over: the request has expired."))
        self._set(self.Status.ACCEPTED, response_deadline=None)

    def refuse_booking(self, reason=""):
        self._require(self.Status.PENDING)
        self._set(self.Status.REFUSED, cancellation_reason=reason, response_deadline=None)

    def cancel_booking(self, by, reason):
        self._require(*self.CANCELLABLE_STATUSES)
        if not reason:
            raise ValidationError(gettext("Please give a reason for the cancellation."))
        self._set(self.Status.CANCELLED, cancellation_reason=reason, cancelled_by=by, response_deadline=None)

    def start_booking(self):
        self._require(self.Status.ACCEPTED)
        if timezone.localdate() < self.time_slot.date:
            raise ValidationError(gettext("A job can only be started on the day of the appointment."))
        self._set(self.Status.IN_PROGRESS)

    def complete(self, final_price):
        self._require(self.Status.IN_PROGRESS)
        if final_price is None or final_price < 0:
            raise ValidationError(gettext("Please record the final price agreed with the client."))
        self._set(self.Status.COMPLETED, final_price=final_price)

    def hold_for_change(self):
        """holdForChange(): the listing terms changed, the client has to agree to them."""
        self._require(self.Status.PENDING, self.Status.ACCEPTED)
        conf = settings.KHADAMNI
        deadline = min(timezone.now() + dt.timedelta(hours=conf["CHANGE_DELAY_HOURS"]),
                       self.appointment - dt.timedelta(hours=conf["CHANGE_CUTOFF_HOURS"]))
        self._set(self.Status.AWAITING_CONFIRMATION, previous_status=self.status, response_deadline=deadline)

    def confirm_change(self, accepted, by=None):
        """confirmChange(): the client accepts the new terms (booking goes on) or refuses them."""
        self._require(self.Status.AWAITING_CONFIRMATION)
        if accepted:
            self.terms.refresh_from(self.listing)
            back = self.previous_status or self.Status.PENDING
            deadline = None
            if back == self.Status.PENDING:
                deadline = timezone.now() + dt.timedelta(hours=settings.KHADAMNI["RESPONSE_DELAY_HOURS"])
            self._set(back, previous_status="", response_deadline=deadline)
        else:
            self._set(self.Status.CANCELLED, previous_status="", cancelled_by=by, response_deadline=None,
                      cancellation_reason=gettext_noop("The client refused the new terms of the listing."))

    def expire(self):
        self._require(self.Status.PENDING)
        self._set(self.Status.EXPIRED, response_deadline=None)


class ListingDescription(models.Model):
    """Copy of the listing's terms as they were when the booking was made (composition 1–1)."""

    booking = models.OneToOneField(Booking, on_delete=models.CASCADE, primary_key=True, related_name="terms")
    title = models.CharField(max_length=120)
    description = models.TextField()
    min_price = models.DecimalField(max_digits=8, decimal_places=2)
    max_price = models.DecimalField(max_digits=8, decimal_places=2)
    pricing_unit = models.CharField(max_length=10, choices=PricingUnit.choices)
    service_area = models.CharField(max_length=160)
    taken_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "listing_description"

    def __str__(self):
        return f"Terms of {self.booking.reference}"

    @classmethod
    def take(cls, booking, listing):
        snap = cls(booking=booking)
        snap.refresh_from(listing, save=False)
        snap.save()
        return snap

    def refresh_from(self, listing, save=True):
        self.title = listing.title
        self.description = listing.description
        self.min_price = listing.min_price
        self.max_price = listing.max_price
        self.pricing_unit = listing.pricing_unit
        self.service_area = listing.service_area
        self.taken_at = timezone.now()
        if save:
            self.save()

    @property
    def price_label(self):
        lo, hi = int(self.min_price), int(self.max_price)
        rng = f"{lo} TND" if lo == hi else f"{lo}–{hi} TND"
        return f"{rng} {self.get_pricing_unit_display()}"


def booking_photo_path(instance, filename):
    ext = Path(filename).suffix.lower()[:6] or ".jpg"
    return f"bookings/{instance.booking_id}/{uuid.uuid4().hex[:12]}{ext}"


class BookingPhoto(models.Model):
    """Photos the client attaches to a booking request (« Attach photos » use case)."""

    booking = models.ForeignKey(Booking, on_delete=models.CASCADE, related_name="photos")
    image = models.ImageField(upload_to=booking_photo_path)

    class Meta:
        db_table = "booking_photo"
