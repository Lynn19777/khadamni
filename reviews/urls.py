from django.urls import path

from . import views

app_name = "reviews"
urlpatterns = [
    path("write/<int:booking_pk>/", views.write, name="write"),
    path("mine/", views.mine, name="mine"),
    path("<int:pk>/reply/", views.reply, name="reply"),
]
