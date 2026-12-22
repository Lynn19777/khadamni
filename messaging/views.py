from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Max, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core.decorators import signed_in
from listings.forms import ALLOWED_IMG
from listings.models import Listing

from .models import Conversation
from .services import ChatManager


@signed_in()
def inbox(request):
    convs = (Conversation.objects.filter(Q(client=request.user) | Q(handyman=request.user))
             .select_related("client", "handyman", "listing").annotate(last=Max("messages__sent_at"))
             .order_by("-last", "-started_at"))
    rows = [{"c": c, "other": c.other(request.user), "last": c.last_message,
             "unread": c.unread_for(request.user)} for c in convs]
    return render(request, "messaging/inbox.html", {"rows": rows})


@signed_in("Sign in to contact a handyman.")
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
            messages.error(request, "Pictures must be JPG, PNG or WEBP and under 5 MB.")
            return redirect(conv)
        try:
            ChatManager.send_message(conv, request.user, request.POST.get("text", ""), photo)
        except ValidationError as e:
            messages.error(request, " ".join(e.messages))
        return redirect(f"{conv.get_absolute_url()}#bottom")
    msgs = conv.show_conversation()
    for m in msgs:
        if m.sender_id != request.user.pk and not m.is_read:
            m.mark_as_read()
    other = conv.other(request.user)
    from bookings.models import Booking

    bookings = Booking.objects.filter(client=conv.client, listing__handyman=conv.handyman).select_related(
        "time_slot", "listing").order_by("-created_at")[:3]
    return render(request, "messaging/conversation.html", {"conv": conv, "msgs": msgs, "other": other,
                                                           "bookings": bookings})
