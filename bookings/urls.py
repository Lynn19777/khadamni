from django.urls import path

from . import views

app_name = "bookings"
urlpatterns = [
    path("", views.my_bookings, name="list"),
    path("new/<int:listing_pk>/", views.book, name="book"),
    path("<int:pk>/", views.detail, name="detail"),
    path("<int:pk>/accept/", views.accept, name="accept"),
    path("<int:pk>/refuse/", views.refuse, name="refuse"),
    path("<int:pk>/cancel/", views.cancel, name="cancel"),
    path("<int:pk>/start/", views.start, name="start"),
    path("<int:pk>/complete/", views.complete, name="complete"),
    path("<int:pk>/terms/", views.answer_terms, name="answer_terms"),
    path("availability/", views.availability, name="availability"),
    path("availability/add/", views.add_slots, name="add_slots"),
    path("availability/add-one/", views.add_slot, name="add_slot"),
    path("availability/day-off/", views.day_off, name="day_off"),
    path("availability/slot/<int:pk>/delete/", views.delete_slot, name="delete_slot"),
]
