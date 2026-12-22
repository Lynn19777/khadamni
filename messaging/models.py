import uuid
from pathlib import Path

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone


class Conversation(models.Model):
    """Chat between a client and a handyman (started by the client from a listing)."""

    client = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="conversations_started")
    handyman = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="conversations_joined")
    listing = models.ForeignKey("listings.Listing", null=True, blank=True, on_delete=models.SET_NULL,
                                related_name="conversations")
    started_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "conversation"
        unique_together = [("client", "handyman")]
        ordering = ["-started_at"]

    def __str__(self):
        return f"{self.client} ↔ {self.handyman}"

    def get_absolute_url(self):
        return reverse("messaging:conversation", args=[self.pk])

    def other(self, user):
        return self.handyman if user.pk == self.client_id else self.client

    def has_member(self, user):
        return user.pk in (self.client_id, self.handyman_id)

    def show_conversation(self):
        """showConversation(): the messages in order."""
        return self.messages.select_related("sender").order_by("sent_at", "id")

    @property
    def last_message(self):
        return self.messages.order_by("-sent_at", "-id").first()

    def unread_for(self, user):
        return self.messages.filter(is_read=False).exclude(sender=user).count()


def message_photo_path(instance, filename):
    ext = Path(filename).suffix.lower()[:6] or ".jpg"
    return f"messages/{instance.conversation_id}/{uuid.uuid4().hex[:12]}{ext}"


class Message(models.Model):
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="messages")
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="messages_sent")
    content = models.TextField(blank=True)
    image = models.ImageField(upload_to=message_photo_path, blank=True)
    sent_at = models.DateTimeField(default=timezone.now)
    is_read = models.BooleanField(default=False)
    is_removed = models.BooleanField(default=False)

    class Meta:
        db_table = "message"
        ordering = ["sent_at", "id"]

    def __str__(self):
        return (self.content or "[picture]")[:60]

    def send_message(self):
        """sendMessage(): stores the message."""
        self.sent_at = timezone.now()
        self.save()
        return self

    def mark_as_read(self):
        if not self.is_read:
            self.is_read = True
            self.save(update_fields=["is_read"])
