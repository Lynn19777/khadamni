from django.contrib.auth.backends import ModelBackend

from .models import User


class EmailOrPhoneBackend(ModelBackend):
    """Users sign in with their e-mail address or their phone number."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        ident = (username or kwargs.get("email") or "").strip()
        if not ident or not password:
            return None
        user = (User.objects.filter(email__iexact=ident).first()
                or User.objects.filter(phone=ident.replace(" ", "")).first())
        if user and user.check_password(password) and not user.is_deleted:
            return user  # the status is checked by the sign-in view, which explains the refusal
        return None

    def user_can_authenticate(self, user):
        return not user.is_deleted
