from django.urls import path

from . import views

app_name = "moderation"
urlpatterns = [
    path("<str:target_type>/<int:target_id>/", views.report, name="report"),
]
