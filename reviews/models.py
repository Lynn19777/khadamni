from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext


class Review(models.Model):
    """Rating (1–5) and comment left by the client after a completed booking, once per booking."""

    booking = models.OneToOneField("bookings.Booking", on_delete=models.CASCADE, related_name="review")
    rating = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(5)])
    comment = models.TextField()
    created_at = models.DateTimeField(default=timezone.now)
    reply = models.TextField(blank=True)
    replied_at = models.DateTimeField(null=True, blank=True)
    is_removed = models.BooleanField(default=False)

    class Meta:
        db_table = "review"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.rating}★, {self.booking.reference}"

    @property
    def author(self):
        return self.booking.client

    @property
    def handyman(self):
        return self.booking.listing.handyman

    def add_reply(self, text):
        """addReply(): the handyman can reply once to each review."""
        if self.reply:
            raise ValidationError(gettext("You have already replied to this review."))
        if not text.strip():
            raise ValidationError(gettext("The reply can't be empty."))
        self.reply = text.strip()
        self.replied_at = timezone.now()
        self.save(update_fields=["reply", "replied_at"])

    @property
    def stars(self):
        return "★" * self.rating + "☆" * (5 - self.rating)
