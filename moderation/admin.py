from django.contrib import admin

from .models import AdminAction, Report

admin.site.register(Report)
admin.site.register(AdminAction)
