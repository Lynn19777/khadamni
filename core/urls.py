from django.urls import path

from . import views

app_name = "core"
urlpatterns = [
    path("", views.home, name="home"),
    path("demo/", views.demo, name="demo"),
    path("faq/", views.faq, name="faq"),
    path("language/", views.set_language, name="set_language"),
]
