import hashlib
import hmac

from django.conf import settings
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext, gettext_lazy as _, gettext_noop

from core.constants import GOVERNORATE_CHOICES


class UserManager(BaseUserManager):
    use_in_migrations = True

    def _create_user(self, email, phone, password, **extra):
        if not email:
            raise ValueError("An e-mail address is required.")
        email = self.normalize_email(email).lower()
        user = self.model(email=email, phone=phone, **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email, phone, password=None, **extra):
        extra.setdefault("role", User.Role.CLIENT)
        return self._create_user(email, phone, password, **extra)

    def create_superuser(self, email, phone, password=None, **extra):
        extra.update(role=User.Role.ADMIN, status=User.Status.ACTIVE, is_staff=True, is_superuser=True)
        extra.setdefault("first_name", "Admin")
        extra.setdefault("last_name", "Khadamni")
        extra.setdefault("governorate", "Tunis")
        extra.setdefault("city", "Tunis")
        return self._create_user(email, phone, password, **extra)


class User(AbstractBaseUser, PermissionsMixin):
    """
    The abstract « User » class of the class diagram.

    The inheritance User → Client → Handyman and User → Administrator is stored as one
    « user » table with a role column, plus a « handyman_profile » table for the
    attributes only a handyman has (bio, averageRating, reviewCount).
    """

    class Role(models.TextChoices):
        CLIENT = "client", _("Client")
        HANDYMAN = "handyman", _("Handyman")
        ADMIN = "admin", _("Administrator")

    class Status(models.TextChoices):  # AccountStatus
        INACTIVE = "inactive", _("Inactive")
        ACTIVE = "active", _("Active")
        SUSPENDED = "suspended", _("Suspended")
        BANNED = "banned", _("Banned")

    class ActivationChannel(models.TextChoices):
        EMAIL = "email", _("By e-mail")
        SMS = "sms", _("By SMS")

    first_name = models.CharField(_("first name"), max_length=60)
    last_name = models.CharField(_("last name"), max_length=60)
    email = models.EmailField(_("e-mail"), unique=True)
    phone = models.CharField(_("phone number"), max_length=20, unique=True)
    governorate = models.CharField(_("governorate"), max_length=40, choices=GOVERNORATE_CHOICES)
    city = models.CharField(_("city"), max_length=60)
    role = models.CharField(_("role"), max_length=10, choices=Role.choices, default=Role.CLIENT)
    status = models.CharField(_("status"), max_length=10, choices=Status.choices, default=Status.INACTIVE)
    activation_channel = models.CharField(max_length=5, choices=ActivationChannel.choices,
                                          default=ActivationChannel.EMAIL)
    created_at = models.DateTimeField(_("created at"), default=timezone.now)
    is_staff = models.BooleanField(default=False)
    is_deleted = models.BooleanField(default=False)
    # Language picked with the EN / FR switch (empty: the browser's language)
    language = models.CharField(_("language"), max_length=10, choices=settings.LANGUAGES, blank=True)

    objects = UserManager()

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS = ["phone"]

    class Meta:
        db_table = "user"
        verbose_name = _("user")
        ordering = ["-created_at"]

    def __str__(self):
        return self.full_name

    # --- helpers --------------------------------------------------------------
    @property
    def full_name(self):
        if self.is_deleted:
            return gettext("Deleted account")
        return f"{self.first_name} {self.last_name}".strip()

    @property
    def short_name(self):
        if self.is_deleted:
            return gettext("Deleted account")
        return f"{self.first_name} {self.last_name[:1]}." if self.last_name else self.first_name

    @property
    def initials(self):
        return (self.first_name[:1] + self.last_name[:1]).upper()

    @property
    def is_handyman(self):
        return self.role == self.Role.HANDYMAN

    @property
    def is_admin(self):
        return self.role == self.Role.ADMIN

    @property
    def is_client(self):
        # A handyman can do everything a client can (Handyman inherits from Client)
        return self.role in (self.Role.CLIENT, self.Role.HANDYMAN)

    @property
    def is_active(self):
        return self.status == self.Status.ACTIVE and not self.is_deleted

    @property
    def area(self):
        return f"{self.city}, {self.governorate}"

    def get_absolute_url(self):
        if self.is_handyman:
            return reverse("accounts:handyman_profile", args=[self.pk])
        return "#"

    # --- activation code (sent by e-mail or SMS) -----------------------------
    def activation_code(self):
        """6-digit code derived from the account with an HMAC (nothing stored in clear)."""
        msg = f"{self.pk}:{self.email}:{self.created_at.timestamp()}".encode()
        digest = hmac.new(settings.SECRET_KEY.encode(), msg, hashlib.sha256).hexdigest()
        return f"{int(digest[:10], 16) % 1_000_000:06d}"

    def check_activation_code(self, code):
        return hmac.compare_digest(self.activation_code(), (code or "").strip())

    # --- operations of the class diagram ---------------------------------------
    def sign_up(self):
        """signUp(): saves the (inactive) account and sends the activation code."""
        from notifications.models import Notification, notify

        self.status = self.Status.INACTIVE
        self.save()
        notify(
            self,
            Notification.Type.ACTIVATION,
            gettext_noop("Your Khadamni activation code: %(code)s"),
            channels=(self.activation_channel,),
            params={"code": self.activation_code()},
        )

    def activate(self):
        self.status = self.Status.ACTIVE
        self.save(update_fields=["status"])

    def delete_account(self):
        """deleteAccount(): anonymises the account but keeps the booking history of others."""
        from bookings.models import Booking
        from listings.models import Listing

        for booking in Booking.objects.active_for_user(self):
            booking.cancel_booking(by=self, reason=gettext_noop("The account was deleted by its owner."))
        Listing.objects.filter(handyman=self).exclude(status=Listing.Status.DELETED).update(
            status=Listing.Status.DELETED)
        self.first_name = "Deleted"
        self.last_name = "account"
        self.email = f"deleted-{self.pk}@khadamni.invalid"
        self.phone = f"deleted-{self.pk}"
        self.is_deleted = True
        self.status = self.Status.INACTIVE
        self.set_unusable_password()
        self.save()


class HandymanProfile(models.Model):
    """Attributes of the Handyman class (bio, averageRating, reviewCount)."""

    user = models.OneToOneField(User, on_delete=models.CASCADE, primary_key=True, related_name="handyman_profile")
    bio = models.TextField(_("about me"), blank=True)
    average_rating = models.FloatField(default=0)
    review_count = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "handyman_profile"

    def __str__(self):
        return f"Handyman profile of {self.user}"

    def refresh_rating(self):
        from reviews.models import Review

        agg = Review.objects.filter(booking__listing__handyman=self.user, is_removed=False).aggregate(
            avg=models.Avg("rating"), n=models.Count("id"))
        self.average_rating = round(agg["avg"] or 0, 2)
        self.review_count = agg["n"] or 0
        self.save(update_fields=["average_rating", "review_count"])
