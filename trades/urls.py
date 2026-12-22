from django.urls import path

from . import views

app_name = "trades"
urlpatterns = [
    path("mine/", views.my_trades, name="my_trades"),
    path("mine/declare/", views.declare_trade, name="declare"),
    path("mine/<int:pk>/verification/", views.request_verification, name="request_verification"),
    path("proofs/<int:pk>/", views.proof_file, name="proof_file"),
]
