import logging

from django.conf import settings
from django.core.mail import send_mail
from django.db import models
from django.utils import timezone

log = logging.getLogger("khadamni")


class Notification(models.Model):
    """A notification sent to a user (Notification class of the class diagram)."""

    class Channel(models.TextChoices):
        PUSH = "push", "Push notification"
        EMAIL = "email", "E-mail"
        SMS = "sms", "SMS"

    class Type(models.TextChoices):
        ACTIVATION = "activation", "Activation code"
        BOOKING_REQUEST = "booking_request", "New booking request"
        BOOKING_ACCEPTED = "booking_accepted", "Booking accepted"
        BOOKING_REFUSED = "booking_refused", "Booking refused"
        BOOKING_CANCELLED = "booking_cancelled", "Booking cancelled"
        BOOKING_EXPIRED = "booking_expired", "Request expired"
        BOOKING_STARTED = "booking_started", "Job started"
        BOOKING_COMPLETED = "booking_completed", "Job completed"
        LISTING_CHANGED = "listing_changed", "Listing changed"
        TERMS_ANSWER = "terms_answer", "Answer to new terms"
        REMINDER = "reminder", "Appointment reminder"
        NEW_MESSAGE = "new_message", "New message"
        NEW_REVIEW = "new_review", "New review"
        VERIFICATION = "verification", "Verification result"
        ACCOUNT = "account", "Account"
        MODERATION = "moderation", "Moderation"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    type = models.CharField(max_length=30, choices=Type.choices)
    content = models.CharField(max_length=500)
    channel = models.CharField(max_length=10, choices=Channel.choices, default=Channel.PUSH)
    link = models.CharField(max_length=200, blank=True)
    sent_at = models.DateTimeField(default=timezone.now)
    is_read = models.BooleanField(default=False)

    class Meta:
        ordering = ["-sent_at", "-id"]
        db_table = "notification"

    def __str__(self):
        return f"[{self.channel}] {self.content}"

    def send(self):
        """Saves the notification and delivers it through its channel."""
        self.sent_at = timezone.now()
        self.save()
        if self.channel == self.Channel.EMAIL and self.user.email:
            send_mail(
                subject=f"Khadamni – {self.get_type_display()}",
                message=self.content,
                from_email=None,
                recipient_list=[self.user.email],
                fail_silently=True,
            )
        elif self.channel == self.Channel.SMS:
            # The SMS gateway is simulated in the prototype: the text goes to the log.
            log.info("SMS to %s: %s", self.user.phone, self.content)
        return self

    def mark_as_read(self):
        if not self.is_read:
            self.is_read = True
            self.save(update_fields=["is_read"])


def notify(user, type, content, link="", channels=("push",)):
    """Creates and sends one notification per requested channel.

    Push notifications appear in the in-app notification centre; e-mail and SMS
    copies are logged as already read so they don't count twice in the bell.
    """
    sent = []
    for channel in channels:
        n = Notification(user=user, type=type, content=content, channel=channel, link=link,
                         is_read=channel != Notification.Channel.PUSH)
        sent.append(n.send())
    return sent
