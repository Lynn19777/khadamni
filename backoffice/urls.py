from django.urls import path

from . import views

app_name = "backoffice"
urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("verifications/", views.verifications, name="verifications"),
    path("verifications/<int:pk>/", views.verification_detail, name="verification_detail"),
    path("reports/", views.reports, name="reports"),
    path("reports/<int:pk>/", views.report_detail, name="report_detail"),
    path("users/", views.users, name="users"),
    path("users/<int:pk>/", views.user_detail, name="user_detail"),
    path("content/", views.content, name="content"),
    path("content/<str:kind>/<int:pk>/remove/", views.remove, name="remove"),
    path("trades/", views.trades, name="trades"),
    path("trades/<int:pk>/", views.trade_action, name="trade_action"),
    path("log/", views.log, name="log"),
]
