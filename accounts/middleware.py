from django.contrib import messages
from django.contrib.auth import logout

from .models import User


class AccountStatusMiddleware:
    """A suspended or banned user can't stay signed in."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated and user.status in (User.Status.SUSPENDED, User.Status.BANNED):
            logout(request)
            messages.error(request, "Your account has been suspended. Contact support@khadamni.tn.")
        return self.get_response(request)
