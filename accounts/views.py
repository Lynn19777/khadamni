from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth import views as auth_views
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils.encoding import force_bytes
from django.utils.http import url_has_allowed_host_and_scheme, urlsafe_base64_encode
from django.utils import translation
from django.utils.translation import gettext as _, gettext_noop
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from core.decorators import signed_in
from listings.models import Listing
from notifications.models import Notification, notify
from reviews.models import Review

from .backends import EmailOrPhoneBackend
from .forms import (ActivationForm, DeleteAccountForm, PasswordResetRequestForm, ProfileForm, SignInForm,
                    SignUpForm)
from .models import User


@never_cache  # no stale copy with an old security token (Back button, old tabs)
def sign_up(request):
    if request.user.is_authenticated:
        return redirect("core:home")
    form = SignUpForm(request.POST or None, initial={"role": request.GET.get("as", "client")})
    if request.method == "POST" and form.is_valid():
        user = form.save()
        request.session["activation_user"] = user.pk
        if user.activation_channel == "email":
            messages.success(request, _("Your account is created. We sent a 6-digit code by e-mail."))
        else:
            messages.success(request, _("Your account is created. We sent a 6-digit code by SMS."))
        return redirect("accounts:activate")
    return render(request, "accounts/sign_up.html", {"form": form})


@never_cache  # no stale copy with an old security token (Back button, old tabs)
def activate(request):
    user = User.objects.filter(pk=request.session.get("activation_user")).first()
    if user is None:
        messages.info(request, _("Sign in to activate your account."))
        return redirect("accounts:login")
    if user.status != User.Status.INACTIVE:
        return redirect("accounts:login")
    form = ActivationForm(request.POST or None)
    if request.method == "POST":
        if "resend" in request.POST:
            user.sign_up()
            messages.info(request, _("We sent you a new code."))
            return redirect("accounts:activate")
        if form.is_valid():
            if user.check_activation_code(form.cleaned_data["code"]):
                user.activate()
                del request.session["activation_user"]
                login(request, user, backend="accounts.backends.EmailOrPhoneBackend")
                notify(user, Notification.Type.ACCOUNT, gettext_noop("Welcome to Khadamni, %(name)s!"),
                       params={"name": user.first_name})
                messages.success(request, _("Your account is active. Welcome!"))
                return redirect("listings:my_listings" if user.is_handyman else "core:home")
            form.add_error("code", _("This code isn't right. Check the last message we sent you."))
    return render(request, "accounts/activate.html", {"form": form, "pending_user": user})


@never_cache  # no stale copy with an old security token (Back button, old tabs)
def sign_in(request):
    if request.user.is_authenticated:
        return redirect("core:home")
    form = SignInForm(request.POST or None)
    nxt = request.GET.get("next") or request.POST.get("next") or ""
    if request.method == "POST" and form.is_valid():
        user = EmailOrPhoneBackend().authenticate(request, username=form.cleaned_data["identifier"],
                                                  password=form.cleaned_data["password"])
        if user is None:
            form.add_error(None, _("Wrong e-mail, phone number or password."))
        elif user.status == User.Status.INACTIVE:
            request.session["activation_user"] = user.pk
            messages.info(request, _("Your account isn't active yet: enter the code we sent you."))
            return redirect("accounts:activate")
        elif user.status in (User.Status.SUSPENDED, User.Status.BANNED):
            form.add_error(None, _("This account is suspended or banned. You can't sign in. "
                                   "Contact support@khadamni.tn."))
        else:
            login(request, user, backend="accounts.backends.EmailOrPhoneBackend")
            if not user.language:  # first sign-in since the language switch exists: keep the current one
                user.language = translation.get_language() or ""
                user.save(update_fields=["language"])
            # Remember me: keep the sign-in cookie for 30 days; otherwise it ends with the browser
            request.session.set_expiry(settings.SESSION_COOKIE_AGE if form.cleaned_data["remember"] else 0)
            if nxt and url_has_allowed_host_and_scheme(nxt, {request.get_host()}):
                return redirect(nxt)
            if user.is_admin:
                return redirect("backoffice:dashboard")
            return redirect("core:home")
    return render(request, "accounts/sign_in.html", {"form": form, "next": nxt})


@require_POST
def sign_out(request):
    logout(request)
    messages.info(request, _("You are signed out."))
    return redirect("core:home")


@never_cache  # no stale copy with an old security token (Back button, old tabs)
def password_reset(request):
    form = PasswordResetRequestForm(request.POST or None)
    demo_link = None
    sent = False
    if request.method == "POST" and form.is_valid():
        user = User.objects.filter(email__iexact=form.cleaned_data["email"], is_deleted=False).first()
        if user:
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            token = default_token_generator.make_token(user)
            link = request.build_absolute_uri(reverse("accounts:password_reset_confirm", args=[uid, token]))
            notify(user, Notification.Type.ACCOUNT, gettext_noop("Reset your Khadamni password here: %(link)s"),
                   channels=("email",), params={"link": link})
            demo_link = link
        sent = True  # same answer whether the account exists or not
    return render(request, "accounts/password_reset.html", {"form": form, "sent": sent, "demo_link": demo_link})


class PasswordResetConfirm(auth_views.PasswordResetConfirmView):
    template_name = "accounts/password_reset_confirm.html"
    success_url = reverse_lazy("accounts:login")

    def form_valid(self, form):
        messages.success(self.request, _("Your password has been changed. You can sign in."))
        return super().form_valid(form)


@signed_in()
def profile(request):
    if request.user.is_admin:
        return redirect("backoffice:dashboard")
    form = ProfileForm(request.POST or None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, _("Your profile is saved."))
        return redirect("accounts:profile")
    return render(request, "accounts/profile.html", {"form": form})


@signed_in()
def change_password(request):
    view = auth_views.PasswordChangeView.as_view(template_name="accounts/change_password.html",
                                                 success_url=reverse_lazy("accounts:profile"))
    if request.method == "POST":
        resp = view(request)
        if resp.status_code == 302:
            messages.success(request, _("Your password has been changed."))
        return resp
    return view(request)


@signed_in()
def delete_account(request):
    if request.user.is_admin:
        raise PermissionDenied
    form = DeleteAccountForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        if not request.user.check_password(form.cleaned_data["password"]):
            form.add_error("password", _("This isn't your password."))
        else:
            user = request.user
            logout(request)
            user.delete_account()
            messages.info(request, _("Your account has been deleted. Your active bookings were cancelled."))
            return redirect("core:home")
    return render(request, "accounts/delete_account.html", {"form": form})


def handyman_profile(request, pk):
    """Public profile of a handyman, with his trades, listings and reviews (visible to visitors)."""
    handyman = get_object_or_404(User, pk=pk, role=User.Role.HANDYMAN, is_deleted=False)
    if handyman.status != User.Status.ACTIVE and not (request.user.is_authenticated and request.user.is_admin):
        return render(request, "core/404.html", status=404)
    listings = (Listing.objects.visible().with_verification().filter(handyman=handyman)
                .select_related("trade", "handyman__handyman_profile").prefetch_related("photos"))
    reviews = (Review.objects.filter(booking__listing__handyman=handyman, is_removed=False)
               .select_related("booking__client", "booking__listing__trade", "booking__listing__handyman"))
    reviews = Paginator(reviews, 10).get_page(request.GET.get("page"))  # newest first, 10 a page
    return render(request, "accounts/handyman_profile.html", {
        "handyman": handyman, "profile": handyman.handyman_profile,
        "qualifications": handyman.qualifications.select_related("trade"),
        "listings": listings, "reviews": reviews,
    })
