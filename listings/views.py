from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _, ngettext
from django.views.decorators.http import require_POST

from bookings.models import Booking
from core.constants import ALL_CITIES
from core.decorators import handyman_required
from reviews.models import Review
from trades.models import Trade

from .forms import ListingForm, SearchForm
from .models import Listing, Photo


def search(request):
    """Browse and search listings (visitors included)."""
    form = SearchForm(request.GET or None)
    qs = (Listing.objects.visible().with_verification()
          .select_related("handyman__handyman_profile", "trade").prefetch_related("photos"))
    if form.is_valid():
        d = form.cleaned_data
        if d.get("q"):
            # Trade names are matched in the page's language too ("plomb" finds the plumbers in French)
            words = d["q"].lower()
            trades = [t.pk for t in Trade.objects.all() if words in t.display_name.lower()]
            qs = qs.filter(Q(title__icontains=d["q"]) | Q(description__icontains=d["q"])
                           | Q(trade__name__icontains=d["q"]) | Q(trade__in=trades))
        if d.get("trade"):
            qs = qs.filter(trade=d["trade"])
        if d.get("governorate"):
            qs = qs.filter(governorate=d["governorate"])
        if d.get("city"):
            qs = qs.filter(city__icontains=d["city"].strip())
        if d.get("min_price") is not None:
            qs = qs.filter(max_price__gte=d["min_price"])
        if d.get("max_price") is not None:
            qs = qs.filter(min_price__lte=d["max_price"])
        if d.get("pricing_unit"):
            qs = qs.filter(pricing_unit=d["pricing_unit"])
        if d.get("rating"):
            qs = qs.filter(handyman__handyman_profile__average_rating__gte=float(d["rating"]))
        if d.get("verified"):
            # Unverified listings are hidden when the client filters on verified handymen only
            qs = qs.filter(is_verified=True)
        sort = d.get("sort") or "recent"
        qs = qs.order_by({"rating": "-handyman__handyman_profile__average_rating", "price_asc": "min_price",
                          "price_desc": "-max_price"}.get(sort, "-created_at"), "-created_at")
    page = Paginator(qs, 9).get_page(request.GET.get("page"))
    return render(request, "listings/search.html", {"form": form, "page": page, "cities": ALL_CITIES})


def detail(request, pk):
    listing = get_object_or_404(Listing.objects.select_related("handyman__handyman_profile", "trade"), pk=pk)
    owner = request.user.is_authenticated and request.user.pk == listing.handyman_id
    admin = request.user.is_authenticated and request.user.is_admin
    visible = Listing.objects.visible().filter(pk=pk).exists()
    if not (visible or owner or admin):
        return render(request, "core/404.html", status=404)
    reviews = (Review.objects.filter(booking__listing__handyman=listing.handyman, is_removed=False)
               .select_related("booking__client", "booking__listing__trade", "booking__listing__handyman")[:6])
    return render(request, "listings/detail.html", {
        "listing": listing, "photos": listing.photos.all(), "owner": owner, "reviews": reviews,
        "qualification": listing.qualification, "profile": listing.handyman.handyman_profile,
        "can_book": request.user.is_authenticated and listing.is_bookable_by(request.user),
        "others": (Listing.objects.visible().with_verification().filter(handyman=listing.handyman).exclude(pk=pk)
                   .select_related("handyman__handyman_profile", "trade").prefetch_related("photos")[:3]),
    })


# --- handyman space: « Manage listings » ---------------------------------------
@handyman_required
def my_listings(request):
    listings = (Listing.objects.filter(handyman=request.user).exclude(status=Listing.Status.DELETED)
                .select_related("trade").prefetch_related("photos"))
    active = {row["listing"]: row["n"] for row in
              Booking.objects.filter(listing__handyman=request.user, status__in=Booking.ACTIVE_STATUSES)
              .values("listing").annotate(n=Count("id"))}
    for listing in listings:
        listing.active_bookings = active.get(listing.pk, 0)
    has_trades = request.user.qualifications.exists()
    return render(request, "listings/my_listings.html", {"listings": listings, "has_trades": has_trades})


def _save_photos(listing, form, request):
    removed = request.POST.getlist("remove_photo")
    changed = False
    if removed:
        Photo.objects.filter(listing=listing, pk__in=removed).delete()
        changed = True
    start = (listing.photos.order_by("-position").values_list("position", flat=True).first() or 0) + 1
    for i, f in enumerate(form.cleaned_data.get("new_photos") or []):
        Photo.objects.create(listing=listing, image=f, position=start + i)
        changed = True
    return changed


@handyman_required
def create(request):
    if not request.user.qualifications.exists():
        messages.info(request, _("Declare a trade first: a listing belongs to one of your trades."))
        return redirect("trades:my_trades")
    form = ListingForm(request.user, request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            listing = form.save(commit=False)
            listing.handyman = request.user
            listing.status = Listing.Status.DRAFT
            listing.save()
            _save_photos(listing, form, request)
            if "publish" in request.POST:
                listing.publish()
        q = listing.qualification
        msg = _("Your listing is published.") if listing.status == Listing.Status.PUBLISHED else _("Saved as a draft.")
        if q and not q.is_verified():
            msg += " " + _("It shows an “Unverified” label until your trade is verified.")
        messages.success(request, msg)
        return redirect("listings:my_listings")
    return render(request, "listings/form.html", {"form": form, "creating": True})


@handyman_required
def edit(request, pk):
    listing = get_object_or_404(Listing, pk=pk, handyman=request.user)
    if listing.status == Listing.Status.DELETED:
        return redirect("listings:my_listings")
    old = listing.snapshot_values()
    form = ListingForm(request.user, request.POST or None, request.FILES or None, instance=listing)
    impacted = listing.bookings.filter(status__in=[Booking.Status.PENDING, Booking.Status.ACCEPTED]).count()
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            listing = form.save(commit=False)
            photos_changed = _save_photos(listing, form, request)
            result = listing.update(old, photos_changed)
            if "publish" in request.POST and listing.status != Listing.Status.PUBLISHED:
                listing.publish()
        if result["held"]:
            messages.warning(request, ngettext(
                "Saved. %(n)d booking is on hold until the client accepts the new terms.",
                "Saved. %(n)d bookings are on hold until the clients accept the new terms.",
                result["held"]) % {"n": result["held"]})
        elif result["notified"]:
            messages.success(request, ngettext(
                "Saved. %(n)d client was told about the change.",
                "Saved. %(n)d clients were told about the change.",
                result["notified"]) % {"n": result["notified"]})
        else:
            messages.success(request, _("Your listing is saved."))
        return redirect("listings:my_listings")
    return render(request, "listings/form.html", {"form": form, "listing": listing, "impacted": impacted,
                                                  "photos": listing.photos.all()})


@handyman_required
@require_POST
def set_status(request, pk, action):
    listing = get_object_or_404(Listing, pk=pk, handyman=request.user)
    try:
        if action == "publish":
            listing.publish()
            messages.success(request, _("“%(title)s” is published.") % {"title": listing.title})
        elif action == "unpublish":
            listing.unpublish()
            messages.info(request, _("“%(title)s” is no longer visible. Its bookings stay as they are.") % {"title": listing.title})
        elif action == "delete":
            listing.delete_listing()
            messages.info(request, _("“%(title)s” is deleted.") % {"title": listing.title})
    except ValidationError as e:
        messages.error(request, " ".join(e.messages))
    return redirect("listings:my_listings")
