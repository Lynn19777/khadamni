import logging

from django.conf import settings
from django.core.mail import send_mail
from django.db import models
from django.utils import timezone, translation
from django.utils.translation import gettext, gettext_lazy as _, pgettext_lazy

log = logging.getLogger("khadamni")


class Notification(models.Model):
    """A notification sent to a user (Notification class of the class diagram)."""

    class Channel(models.TextChoices):
        PUSH = "push", _("Push notification")
        EMAIL = "email", _("E-mail")
        SMS = "sms", _("SMS")

    class Type(models.TextChoices):
        ACTIVATION = "activation", _("Activation code")
        BOOKING_REQUEST = "booking_request", _("New booking request")
        BOOKING_ACCEPTED = "booking_accepted", _("Booking accepted")
        BOOKING_REFUSED = "booking_refused", _("Booking refused")
        BOOKING_CANCELLED = "booking_cancelled", _("Booking cancelled")
        BOOKING_EXPIRED = "booking_expired", _("Request expired")
        BOOKING_STARTED = "booking_started", _("Job started")
        BOOKING_COMPLETED = "booking_completed", _("Job completed")
        LISTING_CHANGED = "listing_changed", _("Listing changed")
        TERMS_ANSWER = "terms_answer", _("Answer to new terms")
        REMINDER = "reminder", _("Appointment reminder")
        NEW_MESSAGE = "new_message", _("New message")
        NEW_REVIEW = "new_review", _("New review")
        VERIFICATION = "verification", _("Verification result")
        ACCOUNT = "account", pgettext_lazy("notification type", "Account")
        MODERATION = "moderation", _("Moderation")

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    type = models.CharField(max_length=30, choices=Type.choices)
    # The English text, with %(name)s placeholders when params are given. It is translated when it is
    # shown (text), so each reader sees it in their own language, even after switching language.
    content = models.CharField(max_length=500)
    params = models.JSONField(default=dict, blank=True)
    channel = models.CharField(max_length=10, choices=Channel.choices, default=Channel.PUSH)
    link = models.CharField(max_length=200, blank=True)
    sent_at = models.DateTimeField(default=timezone.now)
    is_read = models.BooleanField(default=False)

    class Meta:
        ordering = ["-sent_at", "-id"]
        db_table = "notification"
        # the unread badge is counted on every page a signed-in user opens
        indexes = [models.Index(fields=["user", "channel", "is_read"], name="notification_unread")]

    def __str__(self):
        return f"[{self.channel}] {self.content}"

    @property
    def text(self):
        """The notification in the current language (values such as trade names are translated too)."""
        msg = gettext(self.content) if self.content else ""
        if not self.params:
            return msg
        values = {k: gettext(v) if isinstance(v, str) and v else v for k, v in self.params.items()}
        try:
            text = msg % values
        except (KeyError, TypeError, ValueError):
            return self.content
        # a value ending with a full stop ("Karim T.") at the end of the sentence
        return text[:-1] if text.endswith("..") and not text.endswith("...") else text

    def send(self):
        """Saves the notification and delivers it through its channel, in the user's language."""
        self.sent_at = timezone.now()
        self.save()
        with translation.override(self.user.language or settings.LANGUAGE_CODE):
            if self.channel == self.Channel.EMAIL and self.user.email:
                send_mail(
                    subject=f"Khadamni: {self.get_type_display()}",
                    message=self.text,
                    from_email=None,
                    recipient_list=[self.user.email],
                    fail_silently=True,
                )
            elif self.channel == self.Channel.SMS:
                # The SMS gateway is simulated in the prototype: the text goes to the log.
                log.info("SMS to %s: %s", self.user.phone, self.text)
        return self

    def mark_as_read(self):
        if not self.is_read:
            self.is_read = True
            self.save(update_fields=["is_read"])


def notify(user, type, content, link="", channels=("push",), params=None):
    """Creates and sends one notification per requested channel.

    content is the English text, marked with gettext_noop so it gets a translation, with
    %(name)s placeholders filled from params when it is shown.
    Push notifications appear in the in-app notification centre; e-mail and SMS
    copies are logged as already read so they don't count twice in the bell.
    """
    params = {k: str(v) for k, v in (params or {}).items()}
    sent = []
    for channel in channels:
        n = Notification(user=user, type=type, content=str(content), params=params, channel=channel, link=link,
                         is_read=channel != Notification.Channel.PUSH)
        sent.append(n.send())
    return sent
