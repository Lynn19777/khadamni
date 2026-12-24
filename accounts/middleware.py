from django.contrib import messages
from django.contrib.auth import logout
from django.utils import translation
from django.utils.translation import gettext as _

from .models import User


class UserLanguageMiddleware:
    """Uses the language saved on the account of a signed-in user (EN / FR switch)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated and user.language:
            translation.activate(user.language)
            request.LANGUAGE_CODE = translation.get_language()
        return self.get_response(request)


class AccountStatusMiddleware:
    """A suspended or banned user can't stay signed in."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated and user.status in (User.Status.SUSPENDED, User.Status.BANNED):
            logout(request)
            messages.error(request, _("Your account has been suspended. Contact support@khadamni.tn."))
        return self.get_response(request)
