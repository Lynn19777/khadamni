import datetime as dt

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.text import capfirst
from django.utils.translation import gettext as _, gettext_lazy, ngettext
from django.views.decorators.http import require_POST

from core.decorators import handyman_required, signed_in
from listings.models import Listing

from .forms import BookingForm, CompleteForm, DayOffForm, ReasonForm, SingleSlotForm, SlotGeneratorForm
from .models import Booking, TimeSlot
from .services import BookingManager


@signed_in(gettext_lazy("Sign in or create an account to book a handyman."))
def book(request, listing_pk):
    """Book a listing «include» Choose available slot, «extend» Attach photos."""
    listing = get_object_or_404(Listing.objects.select_related("handyman", "trade"), pk=listing_pk)
    if request.user.pk == listing.handyman_id:
        messages.error(request, _("You can't book your own listing."))
        return redirect(listing)
    if not listing.is_bookable_by(request.user):
        messages.error(request, _("This listing can't be booked right now."))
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
        messages.success(request, _("Your request is sent. The handyman has 48 hours to answer; "
                                    "the slot is held for you meanwhile."))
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
    # the three tab counts in one query
    counts = qs.aggregate(**{k: Count("id", filter=Q(status__in=v)) for k, v in groups.items()})
    qs = qs.filter(status__in=groups.get(show, groups["open"])).select_related(
        "listing__trade", "listing__handyman", "client", "time_slot").order_by("time_slot__date", "time_slot__start_time")
    if show != "open":
        qs = qs.order_by("-time_slot__date")
    page = Paginator(qs, 20).get_page(request.GET.get("page"))
    return render(request, "bookings/list.html", {"bookings": page, "page": page, "side": side, "show": show,
                                                  "counts": counts})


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
                _("Booking accepted. The client has been told, and you can now discuss the details in the chat."))


@signed_in()
@require_POST
def refuse(request, pk):
    reason = request.POST.get("reason", "").strip()
    return _act(request, pk, lambda b: BookingManager.refuse_booking(request.user, b, reason),
                _("Request refused. The slot is free again."))


@signed_in()
@require_POST
def cancel(request, pk):
    reason = request.POST.get("reason", "").strip()
    return _act(request, pk, lambda b: BookingManager.cancel_booking(request.user, b, reason),
                _("The booking is cancelled and the other party has been told."))


@signed_in()
@require_POST
def start(request, pk):
    return _act(request, pk, lambda b: BookingManager.start_job(request.user, b), _("Job started. Good work!"))


@signed_in()
@require_POST
def complete(request, pk):
    form = CompleteForm(request.POST)
    if not form.is_valid():
        messages.error(request, _("Enter the final price agreed with the client."))
        return redirect("bookings:detail", pk)
    price = form.cleaned_data["final_price"]
    return _act(request, pk, lambda b: BookingManager.complete_job(request.user, b, price),
                _("Job completed. Final price recorded: %(price)s TND.") % {"price": price})


@signed_in()
@require_POST
def answer_terms(request, pk):
    accepted = request.POST.get("answer") == "accept"
    return _act(request, pk, lambda b: BookingManager.answer_new_terms(request.user, b, accepted),
                _("You accepted the new terms: the booking goes on.") if accepted
                else _("You refused the new terms: the booking is cancelled."))


# --- « Manage availability calendar » -----------------------------------------
def _week_of(day):
    """Which page of the week view (0 = this week) shows that day."""
    today = timezone.localdate()
    return max(0, (day - (today - dt.timedelta(days=today.weekday()))).days // 7)


def _availability_page(request, week=0, one=None):
    today = timezone.localdate()
    week = max(0, min(week, SingleSlotForm.WEEKS_AHEAD))
    monday = today - dt.timedelta(days=today.weekday()) + dt.timedelta(weeks=week)
    days = [monday + dt.timedelta(days=i) for i in range(7)]
    slots = (TimeSlot.objects.filter(handyman=request.user, date__in=days)
             .prefetch_related("bookings__client", "bookings__listing"))
    by_day = {d: [] for d in days}
    for s in slots:
        b = next((x for x in s.bookings.all() if x.status in Booking.ACTIVE_STATUSES), None)
        s.current = b
        by_day[s.date].append(s)
    if one is None:
        try:
            day = dt.date.fromisoformat(request.GET.get("day", ""))
        except ValueError:
            day = today + dt.timedelta(days=1)
        one = SingleSlotForm(request.user, initial={"date": day, "start": dt.time(9, 0), "end": dt.time(11, 0)})
    gen = SlotGeneratorForm(initial={"date_from": today, "date_to": today + dt.timedelta(days=13)})
    return render(request, "bookings/availability.html", {
        "days": [(d, by_day[d]) for d in days], "week": week, "today": today, "gen": gen, "one": one,
        "last_week": SingleSlotForm.WEEKS_AHEAD,
        "dayoff": DayOffForm(initial={"date": today + dt.timedelta(days=1)}),
        "upcoming": TimeSlot.objects.filter(handyman=request.user, date__gte=today).count(),
    })


@handyman_required
def availability(request):
    try:
        week = int(request.GET.get("week", 0))
    except ValueError:
        week = 0
    return _availability_page(request, week)


@handyman_required
@require_POST
def add_slot(request):
    """Add one slot on one day, at any time and of any length."""
    form = SingleSlotForm(request.user, request.POST)
    if not form.is_valid():
        try:
            week = int(request.POST.get("week", 0))
        except ValueError:
            week = 0
        return _availability_page(request, week, one=form)
    d = form.cleaned_data
    TimeSlot.objects.create(handyman=request.user, date=d["date"], start_time=d["start"], end_time=d["end"])
    messages.success(request, _("Slot added on %(day)s, %(start)s–%(end)s.") % {
        "day": date_format(d["date"], "l j F"), "start": f"{d['start']:%H:%M}", "end": f"{d['end']:%H:%M}"})
    return redirect(f"{reverse('bookings:availability')}?week={_week_of(d['date'])}")


@handyman_required
@require_POST
def add_slots(request):
    form = SlotGeneratorForm(request.POST)
    if not form.is_valid():
        for errs in form.errors.values():
            messages.error(request, " ".join(errs))
        return redirect("bookings:availability")
    d = form.cleaned_data
    created = skipped = 0
    day = d["date_from"]
    while day <= d["date_to"]:
        if day.weekday() in d["weekdays"]:
            t = dt.datetime.combine(day, d["start"])
            end = dt.datetime.combine(day, d["end"])
            while t + dt.timedelta(hours=d["length"]) <= end:
                s, e = t.time(), (t + dt.timedelta(hours=d["length"])).time()
                if TimeSlot.objects.overlapping(request.user, day, s, e).exists():
                    skipped += 1  # keeps the slots he already has, including ones added by hand
                else:
                    TimeSlot.objects.create(handyman=request.user, date=day, start_time=s, end_time=e)
                    created += 1
                t += dt.timedelta(hours=d["length"])
        day += dt.timedelta(days=1)
    msg = ngettext("%(n)d new slot added to your calendar.", "%(n)d new slots added to your calendar.",
                   created) % {"n": created}
    if skipped:
        msg += " " + ngettext("%(n)d skipped because it overlaps a slot you already have.",
                              "%(n)d skipped because they overlap slots you already have.", skipped) % {"n": skipped}
    messages.success(request, msg)
    return redirect("bookings:availability")


@handyman_required
@require_POST
def day_off(request):
    form = DayOffForm(request.POST)
    if form.is_valid():
        date = form.cleaned_data["date"]
        slots = TimeSlot.objects.filter(handyman=request.user, date=date).annotate(
            n_bookings=Count("bookings"),
            n_active=Count("bookings", filter=Q(bookings__status__in=Booking.ACTIVE_STATUSES)))
        free = [s.pk for s in slots if not s.n_bookings]
        held = sum(1 for s in slots if s.n_active)
        TimeSlot.objects.filter(pk__in=free).delete()
        msg = capfirst(ngettext("%(day)s is now a day off (%(n)d slot removed).",
                       "%(day)s is now a day off (%(n)d slots removed).", len(free)) % {
            "day": date_format(date, "l j F"), "n": len(free)})
        if held:
            msg += " " + ngettext("%(n)d booked slot stays: cancel that booking first if you can't come.",
                                  "%(n)d booked slots stay: cancel those bookings first if you can't come.",
                                  held) % {"n": held}
        messages.info(request, msg)
    return redirect("bookings:availability")


@handyman_required
@require_POST
def delete_slot(request, pk):
    slot = get_object_or_404(TimeSlot, pk=pk, handyman=request.user)
    if slot.bookings.exists():
        messages.error(request, _("This slot has a booking, so it stays in your calendar."))
    else:
        slot.delete()
        messages.info(request, _("Slot removed."))
    return redirect(request.POST.get("next") or "bookings:availability")
