import datetime as dt

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.decorators import handyman_required, signed_in
from listings.models import Listing

from .forms import BookingForm, CompleteForm, DayOffForm, ReasonForm, SlotGeneratorForm
from .models import Booking, TimeSlot
from .services import BookingManager


@signed_in("Sign in or create an account to book a handyman.")
def book(request, listing_pk):
    """Book a listing «include» Choose available slot, «extend» Attach photos."""
    listing = get_object_or_404(Listing.objects.select_related("handyman", "trade"), pk=listing_pk)
    if request.user.pk == listing.handyman_id:
        messages.error(request, "You can't book your own listing.")
        return redirect(listing)
    if not listing.is_bookable_by(request.user):
        messages.error(request, "This listing can't be booked right now.")
        return redirect(listing)
    free = BookingManager.get_free_slots(listing)
    form = BookingForm(free, request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            booking = BookingManager.book(request.user, listing, d["slot"], d["address"], d["problem"], d["photos"])
        except ValidationError as e:
            messages.error(request, " ".join(e.messages))
            return redirect("bookings:book", listing.pk)
        messages.success(request, "Your request is sent. The handyman has 48 hours to answer; "
                                  "the slot is held for you meanwhile.")
        return redirect(booking)
    return render(request, "bookings/book.html", {"listing": listing, "form": form})


@signed_in()
def my_bookings(request):
    side = request.GET.get("side") or ("jobs" if request.user.is_handyman else "mine")
    if side == "jobs" and request.user.is_handyman:
        qs = Booking.objects.for_handyman(request.user)
    else:
        side = "mine"
        qs = Booking.objects.filter(client=request.user)
    groups = {
        "open": [Booking.Status.PENDING, Booking.Status.ACCEPTED, Booking.Status.AWAITING_CONFIRMATION,
                 Booking.Status.IN_PROGRESS],
        "done": [Booking.Status.COMPLETED],
        "closed": [Booking.Status.CANCELLED, Booking.Status.REFUSED, Booking.Status.EXPIRED],
    }
    show = request.GET.get("show", "open")
    counts = {k: qs.filter(status__in=v).count() for k, v in groups.items()}
    qs = qs.filter(status__in=groups.get(show, groups["open"])).select_related(
        "listing__trade", "listing__handyman", "client", "time_slot").order_by("time_slot__date", "time_slot__start_time")
    if show != "open":
        qs = qs.order_by("-time_slot__date")
    return render(request, "bookings/list.html", {"bookings": qs, "side": side, "show": show, "counts": counts})


@signed_in()
def detail(request, pk):
    booking = get_object_or_404(Booking.objects.select_related(
        "listing__handyman__handyman_profile", "listing__trade", "client", "time_slot", "terms"), pk=pk)
    if not (booking.is_party(request.user) or request.user.is_admin):
        return render(request, "core/404.html", status=404)
    is_client = request.user.pk == booking.client_id
    is_handyman = request.user.pk == booking.listing.handyman_id
    review = getattr(booking, "review", None)
    return render(request, "bookings/detail.html", {
        "b": booking, "is_client": is_client, "is_handyman": is_handyman, "review": review,
        "reason_form": ReasonForm(), "complete_form": CompleteForm(),
        "can_start": is_handyman and booking.status == Booking.Status.ACCEPTED
                     and timezone.localdate() >= booking.time_slot.date,
        "can_review": is_client and booking.status == Booking.Status.COMPLETED and review is None,
    })


def _act(request, pk, fn, ok):
    booking = get_object_or_404(Booking, pk=pk)
    try:
        fn(booking)
        messages.success(request, ok)
    except ValidationError as e:
        messages.error(request, " ".join(e.messages))
    return redirect(booking)


@signed_in()
@require_POST
def accept(request, pk):
    return _act(request, pk, lambda b: BookingManager.accept_booking(request.user, b),
                "Booking accepted. The client has been told, and you can now discuss the details in the chat.")


@signed_in()
@require_POST
def refuse(request, pk):
    reason = request.POST.get("reason", "").strip()
    return _act(request, pk, lambda b: BookingManager.refuse_booking(request.user, b, reason),
                "Request refused. The slot is free again.")


@signed_in()
@require_POST
def cancel(request, pk):
    reason = request.POST.get("reason", "").strip()
    return _act(request, pk, lambda b: BookingManager.cancel_booking(request.user, b, reason),
                "The booking is cancelled and the other party has been told.")


@signed_in()
@require_POST
def start(request, pk):
    return _act(request, pk, lambda b: BookingManager.start_job(request.user, b), "Job started. Good work!")


@signed_in()
@require_POST
def complete(request, pk):
    form = CompleteForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Enter the final price agreed with the client.")
        return redirect("bookings:detail", pk)
    price = form.cleaned_data["final_price"]
    return _act(request, pk, lambda b: BookingManager.complete_job(request.user, b, price),
                f"Job completed. Final price recorded: {price} TND.")


@signed_in()
@require_POST
def answer_terms(request, pk):
    accepted = request.POST.get("answer") == "accept"
    return _act(request, pk, lambda b: BookingManager.answer_new_terms(request.user, b, accepted),
                "You accepted the new terms: the booking goes on." if accepted
                else "You refused the new terms: the booking is cancelled.")


# --- « Manage availability calendar » -----------------------------------------
@handyman_required
def availability(request):
    today = timezone.localdate()
    try:
        week = int(request.GET.get("week", 0))
    except ValueError:
        week = 0
    week = max(0, min(week, 8))
    monday = today - dt.timedelta(days=today.weekday()) + dt.timedelta(weeks=week)
    days = [monday + dt.timedelta(days=i) for i in range(7)]
    slots = (TimeSlot.objects.filter(handyman=request.user, date__in=days)
             .prefetch_related("bookings__client", "bookings__listing"))
    by_day = {d: [] for d in days}
    for s in slots:
        b = next((x for x in s.bookings.all() if x.status in Booking.ACTIVE_STATUSES), None)
        s.current = b
        by_day[s.date].append(s)
    gen = SlotGeneratorForm(initial={"date_from": today, "date_to": today + dt.timedelta(days=13)})
    return render(request, "bookings/availability.html", {
        "days": [(d, by_day[d]) for d in days], "week": week, "today": today, "gen": gen,
        "dayoff": DayOffForm(initial={"date": today + dt.timedelta(days=1)}),
        "upcoming": TimeSlot.objects.filter(handyman=request.user, date__gte=today).count(),
    })


@handyman_required
@require_POST
def add_slots(request):
    form = SlotGeneratorForm(request.POST)
    if not form.is_valid():
        for errs in form.errors.values():
            messages.error(request, " ".join(errs))
        return redirect("bookings:availability")
    d = form.cleaned_data
    created = 0
    day = d["date_from"]
    while day <= d["date_to"]:
        if day.weekday() in d["weekdays"]:
            t = dt.datetime.combine(day, d["start"])
            end = dt.datetime.combine(day, d["end"])
            while t + dt.timedelta(hours=d["length"]) <= end:
                _, made = TimeSlot.objects.get_or_create(
                    handyman=request.user, date=day, start_time=t.time(),
                    defaults={"end_time": (t + dt.timedelta(hours=d["length"])).time()})
                created += made
                t += dt.timedelta(hours=d["length"])
        day += dt.timedelta(days=1)
    messages.success(request, f"{created} new slot(s) added to your calendar.")
    return redirect("bookings:availability")


@handyman_required
@require_POST
def day_off(request):
    form = DayOffForm(request.POST)
    if form.is_valid():
        date = form.cleaned_data["date"]
        slots = TimeSlot.objects.filter(handyman=request.user, date=date)
        free = [s for s in slots if not s.bookings.exists()]
        held = sum(1 for s in slots if s.bookings.filter(status__in=Booking.ACTIVE_STATUSES).exists())
        for s in free:
            s.delete()
        msg = f"{date:%A %d %B} is now a day off ({len(free)} slot(s) removed)."
        if held:
            msg += f" {held} booked slot(s) stay: cancel those bookings first if you can't come."
        messages.info(request, msg)
    return redirect("bookings:availability")


@handyman_required
@require_POST
def delete_slot(request, pk):
    slot = get_object_or_404(TimeSlot, pk=pk, handyman=request.user)
    if slot.bookings.exists():
        messages.error(request, "This slot has a booking, so it stays in your calendar.")
    else:
        slot.delete()
        messages.info(request, "Slot removed.")
    return redirect(request.POST.get("next") or "bookings:availability")
