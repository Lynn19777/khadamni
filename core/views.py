from urllib.parse import urlsplit

from django.conf import settings
from django.contrib import messages
from django.db.models import Count, Q
from django.middleware.csrf import REASON_NO_CSRF_COOKIE
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme

from accounts.models import User
from core.constants import GOVERNORATES
from listings.models import Listing
from trades.models import Trade


def home(request):
    trades = Trade.objects.filter(active=True).annotate(
        n=Count("listings", filter=Q(listings__in=Listing.objects.visible()))).order_by("-n", "name")
    recent = (Listing.objects.visible().with_verification()
              .select_related("handyman__handyman_profile", "trade").prefetch_related("photos")[:6])
    top = (User.objects.filter(role=User.Role.HANDYMAN, status=User.Status.ACTIVE, is_deleted=False,
                               handyman_profile__review_count__gt=0)
           .select_related("handyman_profile").order_by("-handyman_profile__average_rating",
                                                        "-handyman_profile__review_count")[:4])
    return render(request, "core/home.html", {
        "trades": trades, "recent": recent, "top": top, "governorates": GOVERNORATES,
        "listing_count": Listing.objects.visible().count(),
    })


def demo(request):
    """What the demo version does not do, with the demo accounts to try."""
    return render(request, "core/demo.html", {"on_render": settings.ON_RENDER})


def not_found(request, exception=None):
    return render(request, "core/404.html", status=404)


def csrf_failure(request, reason=""):
    """A form was sent with an out-of-date security token (CSRF).

    Signing in or out gives the browser a new token, so a page loaded before that (another tab, the Back
    button) can no longer be sent. Instead of Django's bare 403 page, go back to the page the form came
    from, which now carries a fresh token, and say what happened.
    """
    if reason == REASON_NO_CSRF_COOKIE:
        messages.error(request, "Your browser didn't send this site's security cookie. "
                                "Allow cookies for this site, then try again.")
    else:
        messages.info(request, "This page was out of date because you signed in or out in another tab, "
                               "or came back to an old page. It has been reloaded: please try again.")
    back = request.META.get("HTTP_REFERER", "")
    if not url_has_allowed_host_and_scheme(back, {request.get_host()}, require_https=request.is_secure()):
        return redirect("/")
    page = urlsplit(back)
    return redirect(page.path + (f"?{page.query}" if page.query else ""))
