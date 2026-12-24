from django.conf import settings
from django.db.models import Count, Q
from django.shortcuts import render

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
