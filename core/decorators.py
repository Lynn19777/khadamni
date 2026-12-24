from functools import wraps

from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.utils.translation import gettext_lazy as _


def signed_in(message=_("Please sign in to do that.")):
    """Like login_required, but tells the visitor why they have to sign in."""

    def deco(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if not request.user.is_authenticated:
                messages.info(request, message)
                return redirect_to_login(request.get_full_path())
            return view(request, *args, **kwargs)

        return wrapper

    return deco


def handyman_required(view):
    @wraps(view)
    @signed_in(_("Please sign in to your handyman account."))
    def wrapper(request, *args, **kwargs):
        if not request.user.is_handyman:
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return wrapper


def admin_required(view):
    @wraps(view)
    @signed_in(_("The back-office is for administrators."))
    def wrapper(request, *args, **kwargs):
        if not request.user.is_admin:
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return wrapper
