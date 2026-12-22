from django.urls import path

from . import views

app_name = "listings"
urlpatterns = [
    path("", views.search, name="search"),
    path("<int:pk>/", views.detail, name="detail"),
    path("mine/", views.my_listings, name="my_listings"),
    path("mine/new/", views.create, name="create"),
    path("mine/<int:pk>/edit/", views.edit, name="edit"),
    path("mine/<int:pk>/<str:action>/", views.set_status, name="set_status"),
]
