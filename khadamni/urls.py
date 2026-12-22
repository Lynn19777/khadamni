from django.conf import settings
from django.contrib import admin
from django.urls import include, path, re_path
from django.views.static import serve

urlpatterns = [
    path("", include("core.urls")),
    path("account/", include("accounts.urls")),
    path("trades/", include("trades.urls")),
    path("listings/", include("listings.urls")),
    path("bookings/", include("bookings.urls")),
    path("messages/", include("messaging.urls")),
    path("reviews/", include("reviews.urls")),
    path("reports/", include("moderation.urls")),
    path("notifications/", include("notifications.urls")),
    path("backoffice/", include("backoffice.urls")),
    path("django-admin/", admin.site.urls),
]

if settings.DEBUG or settings.SERVE_MEDIA:
    urlpatterns += [re_path(r"^media/(?P<path>.*)$", serve, {"document_root": settings.MEDIA_ROOT})]

handler404 = "core.views.not_found"
