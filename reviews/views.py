from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _, gettext_noop
from django.views.decorators.http import require_POST

from bookings.models import Booking
from core.decorators import handyman_required, signed_in
from notifications.models import Notification, notify

from .forms import ReplyForm, ReviewForm
from .models import Review


@signed_in()
def write(request, booking_pk):
    """Review completed job: 1 to 5 stars and a comment, once per booking."""
    booking = get_object_or_404(Booking.objects.select_related("listing__handyman"), pk=booking_pk,
                                client=request.user)
    if booking.status != Booking.Status.COMPLETED:
        messages.error(request, _("You can review a job once it is completed."))
        return redirect(booking)
    if hasattr(booking, "review"):
        messages.info(request, _("You have already reviewed this job."))
        return redirect(booking)
    form = ReviewForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        Review.objects.create(booking=booking, rating=form.cleaned_data["rating"],
                              comment=form.cleaned_data["comment"])
        h = booking.listing.handyman
        h.handyman_profile.refresh_rating()
        notify(h, Notification.Type.NEW_REVIEW, gettext_noop("%(name)s rated your work %(rating)s/5."),
               params={"name": request.user.short_name, "rating": form.cleaned_data["rating"]},
               link="/reviews/mine/")
        messages.success(request, _("Thank you, your review is published on the handyman's profile."))
        return redirect(booking)
    return render(request, "reviews/write.html", {"b": booking, "form": form})


@handyman_required
def mine(request):
    reviews = (Review.objects.filter(booking__listing__handyman=request.user, is_removed=False)
               .select_related("booking__client", "booking__listing__trade"))
    reviews = Paginator(reviews, 15).get_page(request.GET.get("page"))
    return render(request, "reviews/mine.html", {"reviews": reviews, "profile": request.user.handyman_profile,
                                                 "form": ReplyForm()})


@handyman_required
@require_POST
def reply(request, pk):
    review = get_object_or_404(Review, pk=pk, booking__listing__handyman=request.user)
    form = ReplyForm(request.POST)
    if form.is_valid():
        try:
            review.add_reply(form.cleaned_data["reply"])
            messages.success(request, _("Your reply is published under the review."))
        except ValidationError as e:
            messages.error(request, " ".join(e.messages))
    return redirect("reviews:mine")
