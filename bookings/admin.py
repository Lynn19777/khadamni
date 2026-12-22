from django.contrib import admin

from .models import Booking, BookingPhoto, ListingDescription, TimeSlot


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = ("id", "listing", "client", "time_slot", "status", "final_price", "created_at")
    list_filter = ("status",)


admin.site.register(TimeSlot)
admin.site.register(ListingDescription)
admin.site.register(BookingPhoto)
