"""« Chat manager » control object of the « Accept a booking » sequence diagram."""
from django.core.exceptions import ValidationError
from django.utils.translation import gettext as _, gettext_noop as noop

from notifications.models import Notification, notify

from .models import Conversation, Message


class ChatManager:
    @staticmethod
    def get_conversation(client, handyman, listing=None):
        if client.pk == handyman.pk:
            raise ValidationError(_("You can't start a conversation with yourself."))
        if not handyman.is_handyman:
            raise ValidationError(_("Conversations are started with a handyman."))
        conv, _created = Conversation.objects.get_or_create(
            client=client, handyman=handyman, defaults={"listing": listing})
        return conv

    @staticmethod
    def send_message(conversation, sender, text, photo=None):
        if not conversation.has_member(sender):
            raise ValidationError(_("You are not part of this conversation."))
        text = (text or "").strip()
        if not text and not photo:
            raise ValidationError(_("Write a message or attach a picture."))
        msg = Message(conversation=conversation, sender=sender, content=text)
        if photo:
            msg.image = photo
        msg.send_message()
        other = conversation.other(sender)
        if text:
            notify(other, Notification.Type.NEW_MESSAGE, noop("New message from %(name)s: %(text)s"),
                   params={"name": sender.short_name, "text": text[:80]}, link=conversation.get_absolute_url())
        else:
            notify(other, Notification.Type.NEW_MESSAGE, noop("New picture from %(name)s"),
                   params={"name": sender.short_name}, link=conversation.get_absolute_url())
        return msg
