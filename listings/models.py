import logging
import uuid
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.storage import default_storage
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext, gettext_lazy as _

from core.constants import GOVERNORATE_CHOICES
from core.images import make_thumb, thumb_name, thumb_url
from trades.models import Qualification, Trade

logger = logging.getLogger(__name__)


class PricingUnit(models.TextChoices):
    PER_JOB = "per_job", _("per job")
    PER_HOUR = "per_hour", _("per hour")
    PER_M2 = "per_m2", _("per m²")


class ListingQuerySet(models.QuerySet):
    def visible(self):
        """Visible listings: published, by an active handyman, in an active trade."""
        from accounts.models import User

        return self.filter(
            status=Listing.Status.PUBLISHED,
            handyman__status=User.Status.ACTIVE,
            handyman__is_deleted=False,
            trade__active=True,
        )

    def with_verification(self):
        verified = Qualification.objects.filter(
            handyman=models.OuterRef("handyman"), trade=models.OuterRef("trade"),
            verification_status=Qualification.VerificationStatus.VERIFIED)
        return self.annotate(is_verified=models.Exists(verified))


class Listing(models.Model):
    """A listing published by a handyman for one of his declared trades."""

    class Status(models.TextChoices):  # ListingStatus
        DRAFT = "draft", _("Draft")
        PUBLISHED = "published", _("Published")
        UNPUBLISHED = "unpublished", _("Unpublished")
        DELETED = "deleted", _("Deleted")

    # Changing one of these puts pending/accepted bookings on hold until the client agrees
    SUBSTANTIAL_FIELDS = ("description", "governorate", "city", "radius_km", "min_price", "max_price", "pricing_unit")
    # Changing these only notifies the clients
    MINOR_FIELDS = ("title",)

    handyman = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="listings")
    trade = models.ForeignKey(Trade, on_delete=models.PROTECT, related_name="listings")
    title = models.CharField(_("title"), max_length=120)
    description = models.TextField(_("work specification"))
    governorate = models.CharField(_("governorate"), max_length=40, choices=GOVERNORATE_CHOICES)
    city = models.CharField(_("city"), max_length=60)
    radius_km = models.PositiveSmallIntegerField(_("radius (km)"), default=10)
    min_price = models.DecimalField(_("minimum price (TND)"), max_digits=8, decimal_places=2)
    max_price = models.DecimalField(_("maximum price (TND)"), max_digits=8, decimal_places=2)
    pricing_unit = models.CharField(_("pricing unit"), max_length=10, choices=PricingUnit.choices,
                                    default=PricingUnit.PER_JOB)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    objects = ListingQuerySet.as_manager()

    class Meta:
        db_table = "listing"
        ordering = ["-created_at"]
        verbose_name = _("listing")

    def __str__(self):
        return self.title

    def clean(self):
        if self.min_price is not None and self.max_price is not None and self.min_price > self.max_price:
            raise ValidationError({"max_price": gettext("The maximum price must be at least the minimum price.")})

    def get_absolute_url(self):
        return reverse("listings:detail", args=[self.pk])

    # --- display ---------------------------------------------------------------
    @property
    def service_area(self):
        return f"{self.city}, {self.governorate} (+{self.radius_km} km)"

    @property
    def price_label(self):
        lo, hi = int(self.min_price), int(self.max_price)
        rng = f"{lo} TND" if lo == hi else f"{lo}–{hi} TND"
        return f"{rng} {self.get_pricing_unit_display()}"

    @property
    def cover(self):
        return self.photos.first()

    @property
    def qualification(self):
        return Qualification.objects.filter(handyman=self.handyman, trade=self.trade).first()

    def handyman_is_verified(self):
        if hasattr(self, "is_verified"):
            return self.is_verified
        q = self.qualification
        return bool(q and q.is_verified())

    def is_bookable_by(self, user):
        return (self.status == self.Status.PUBLISHED and user.is_authenticated and user.is_client
                and user.pk != self.handyman_id)

    def has_active_bookings(self):
        from bookings.models import Booking

        return self.bookings.filter(status__in=Booking.ACTIVE_STATUSES).exists()

    # --- operations of the class diagram ---------------------------------------
    def publish(self):
        if self.photos.count() < settings.KHADAMNI["MIN_LISTING_PHOTOS"]:
            raise ValidationError(gettext("Add at least one picture before publishing the listing."))
        self.status = self.Status.PUBLISHED
        self.save(update_fields=["status", "updated_at"])

    def unpublish(self):
        self.status = self.Status.UNPUBLISHED
        self.save(update_fields=["status", "updated_at"])

    def is_substantial_change(self, old_values):
        """True if the description, price range, pricing unit or service area changed."""
        return any(old_values.get(f) != getattr(self, f) for f in self.SUBSTANTIAL_FIELDS)

    def changed_fields(self, old_values):
        return [f for f in self.SUBSTANTIAL_FIELDS + self.MINOR_FIELDS if old_values.get(f) != getattr(self, f)]

    def snapshot_values(self):
        return {f: getattr(self, f) for f in self.SUBSTANTIAL_FIELDS + self.MINOR_FIELDS}

    def update(self, old_values, photos_changed=False):
        """update(): saves the change and applies its effects on the bookings."""
        from bookings.services import BookingManager

        self.save()
        return BookingManager.apply_listing_change(self, old_values, photos_changed)

    def delete_listing(self):
        """delete(): refused while the listing has active bookings."""
        if self.has_active_bookings():
            raise ValidationError(gettext("This listing has active bookings, so it can't be deleted."))
        self.status = self.Status.DELETED
        self.save(update_fields=["status", "updated_at"])


def listing_photo_path(instance, filename):
    ext = Path(filename).suffix.lower()[:6] or ".jpg"
    return f"listings/{instance.listing_id}/{uuid.uuid4().hex[:12]}{ext}"


class Photo(models.Model):
    """A listing picture (composition: 1 to 10 pictures per listing)."""

    listing = models.ForeignKey(Listing, on_delete=models.CASCADE, related_name="photos")
    image = models.ImageField(upload_to=listing_photo_path)
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        db_table = "photo"
        ordering = ["position", "id"]

    def __str__(self):
        return f"Picture {self.position}: {self.listing}"

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.image and not kwargs.get("update_fields"):
            try:
                if not default_storage.exists(thumb_name(self.image.name)):
                    make_thumb(self.image.name)
            except Exception:  # the cards then show the full picture
                logger.warning("No small copy for %s", self.image.name, exc_info=True)

    @property
    def thumb_url(self):
        return thumb_url(self.image.name)
