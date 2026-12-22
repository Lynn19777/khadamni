from django.urls import path

from . import views

app_name = "notifications"
urlpatterns = [
    path("", views.inbox, name="list"),
    path("<int:pk>/", views.open_notification, name="open"),
    path("read-all/", views.mark_all, name="mark_all"),
]
