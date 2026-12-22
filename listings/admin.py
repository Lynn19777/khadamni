from django.contrib import admin

from .models import Listing, Photo


class PhotoInline(admin.TabularInline):
    model = Photo
    extra = 0


@admin.register(Listing)
class ListingAdmin(admin.ModelAdmin):
    list_display = ("title", "handyman", "trade", "status", "min_price", "max_price", "pricing_unit")
    list_filter = ("status", "trade", "governorate")
    inlines = [PhotoInline]
