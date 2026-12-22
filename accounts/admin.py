from django.contrib import admin

from .models import HandymanProfile, User


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    list_display = ("email", "first_name", "last_name", "role", "status", "governorate", "created_at")
    list_filter = ("role", "status", "governorate")
    search_fields = ("email", "first_name", "last_name", "phone")
    exclude = ("password",)


admin.site.register(HandymanProfile)
