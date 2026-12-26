from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Count, Max, OuterRef, Q, Subquery
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _, gettext_lazy

from core.decorators import signed_in
from core.images import shrink_upload
from listings.forms import ALLOWED_IMG
from listings.models import Listing

from .models import Conversation, Message
from .services import ChatManager


@signed_in()
def inbox(request):
    # Last message and unread count come with the conversations (no query per row)
    last = Message.objects.filter(conversation=OuterRef("pk")).order_by("-sent_at", "-id")
    convs = (Conversation.objects.filter(Q(client=request.user) | Q(handyman=request.user))
             .select_related("client", "handyman", "listing")
             .annotate(last=Max("messages__sent_at"), last_id=Subquery(last.values("id")[:1]),
                       unread=Count("messages", filter=Q(messages__is_read=False) & ~Q(messages__sender=request.user)))
             .order_by("-last", "-started_at"))
    convs = list(convs)
    lasts = Message.objects.in_bulk([c.last_id for c in convs if c.last_id])
    rows = [{"c": c, "other": c.other(request.user), "last": lasts.get(c.last_id), "unread": c.unread}
            for c in convs]
    return render(request, "messaging/inbox.html", {"rows": rows})


@signed_in(gettext_lazy("Sign in to contact a handyman."))
def start(request, listing_pk):
    """Start a conversation (the client starts it from a listing)."""
    listing = get_object_or_404(Listing, pk=listing_pk)
    try:
        conv = ChatManager.get_conversation(request.user, listing.handyman, listing)
    except ValidationError as e:
        messages.error(request, " ".join(e.messages))
        return redirect(listing)
    return redirect(conv)


@signed_in()
def conversation(request, pk):
    conv = get_object_or_404(Conversation.objects.select_related("client", "handyman", "listing"), pk=pk)
    if not conv.has_member(request.user):
        return render(request, "core/404.html", status=404)
    if request.method == "POST":
        photo = request.FILES.get("photo")
        if photo and (photo.size > 5 * 1024 * 1024 or not photo.name.lower().endswith(tuple(ALLOWED_IMG))):
            messages.error(request, _("Pictures must be JPG, PNG or WEBP and under 5 MB."))
            return redirect(conv)
        try:
            if photo:
                photo = shrink_upload(photo)
            ChatManager.send_message(conv, request.user, request.POST.get("text", ""), photo)
        except ValidationError as e:
            messages.error(request, " ".join(e.messages))
        return redirect(f"{conv.get_absolute_url()}#bottom")
    # Everything the other person sent is now read: one UPDATE instead of one per message
    conv.messages.filter(is_read=False).exclude(sender=request.user).update(is_read=True)
    msgs = conv.show_conversation()
    other = conv.other(request.user)
    from bookings.models import Booking

    bookings = Booking.objects.filter(client=conv.client, listing__handyman=conv.handyman).select_related(
        "time_slot", "listing").order_by("-created_at")[:3]
    return render(request, "messaging/conversation.html", {"conv": conv, "msgs": msgs, "other": other,
                                                           "bookings": bookings})
