"""« Chat manager » control object of the « Accept a booking » sequence diagram."""
from django.core.exceptions import ValidationError

from notifications.models import Notification, notify

from .models import Conversation, Message


class ChatManager:
    @staticmethod
    def get_conversation(client, handyman, listing=None):
        if client.pk == handyman.pk:
            raise ValidationError("You can't start a conversation with yourself.")
        if not handyman.is_handyman:
            raise ValidationError("Conversations are started with a handyman.")
        conv, _created = Conversation.objects.get_or_create(
            client=client, handyman=handyman, defaults={"listing": listing})
        return conv

    @staticmethod
    def send_message(conversation, sender, text, photo=None):
        if not conversation.has_member(sender):
            raise ValidationError("You are not part of this conversation.")
        text = (text or "").strip()
        if not text and not photo:
            raise ValidationError("Write a message or attach a picture.")
        msg = Message(conversation=conversation, sender=sender, content=text)
        if photo:
            msg.image = photo
        msg.send_message()
        other = conversation.other(sender)
        notify(other, Notification.Type.NEW_MESSAGE,
               f"New message from {sender.short_name}: {(text or 'a picture')[:80]}",
               link=conversation.get_absolute_url())
        return msg
