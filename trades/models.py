import uuid
from pathlib import Path

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext, gettext_lazy as _, gettext_noop, pgettext_lazy

from core.constants import TRADE_ICON_CHOICES

# Proof documents are never public: separate storage, served by a protected view.
def private_storage():
    return FileSystemStorage(location=settings.PRIVATE_MEDIA_ROOT, base_url=None)


class Trade(models.Model):
    """A trade offered on the platform (list managed by the administrator)."""

    name = models.CharField(_("name"), max_length=60, unique=True)
    icon = models.CharField(_("icon"), max_length=20, choices=TRADE_ICON_CHOICES, default="generic")
    active = models.BooleanField(_("active"), default=True)

    class Meta:
        db_table = "trade"
        ordering = ["name"]
        verbose_name = _("trade")

    def __str__(self):
        return self.display_name

    @property
    def display_name(self):
        """The trade's name in the current language (the stored name is the English one)."""
        return gettext(self.name) if self.name else ""

    def rename(self, new_name):
        self.name = new_name
        self.save(update_fields=["name"])

    def deactivate(self):
        self.active = False
        self.save(update_fields=["active"])

    def reactivate(self):
        self.active = True
        self.save(update_fields=["active"])

    def get_absolute_url(self):
        return reverse("listings:search") + f"?trade={self.pk}"


class Qualification(models.Model):
    """Association class Handyman ↔ Trade (« practises »): each trade is verified separately."""

    class VerificationStatus(models.TextChoices):
        UNVERIFIED = "unverified", _("Unverified")
        PENDING = "pending", _("Verification pending")
        VERIFIED = "verified", _("Verified")
        REJECTED = "rejected", pgettext_lazy("trade", "Rejected")

    handyman = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="qualifications")
    trade = models.ForeignKey(Trade, on_delete=models.PROTECT, related_name="qualifications")
    years_of_experience = models.PositiveSmallIntegerField(_("years of experience"), default=0)
    verification_status = models.CharField(max_length=12, choices=VerificationStatus.choices,
                                           default=VerificationStatus.UNVERIFIED)

    class Meta:
        db_table = "qualification"
        unique_together = [("handyman", "trade")]
        ordering = ["trade__name"]

    def __str__(self):
        return f"{self.handyman}, {self.trade}"

    def is_verified(self):
        return self.verification_status == self.VerificationStatus.VERIFIED

    @property
    def can_request_verification(self):
        return self.verification_status in (self.VerificationStatus.UNVERIFIED, self.VerificationStatus.REJECTED)

    @property
    def last_request(self):
        return self.verification_requests.order_by("-submitted_at").first()


class VerificationRequest(models.Model):
    """A request to verify one trade, with proof documents."""

    class Status(models.TextChoices):  # RequestStatus
        PENDING = "pending", _("Pending")
        APPROVED = "approved", _("Approved")
        REJECTED = "rejected", _("Rejected")

    qualification = models.ForeignKey(Qualification, on_delete=models.CASCADE, related_name="verification_requests")
    submitted_at = models.DateTimeField(default=timezone.now)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    rejection_reason = models.TextField(_("reason for rejection"), blank=True)
    processed_at = models.DateTimeField(null=True, blank=True)
    processed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name="processed_verifications")

    class Meta:
        db_table = "verification_request"
        ordering = ["-submitted_at"]

    def __str__(self):
        return f"Request #{self.pk}: {self.qualification}"

    def approve(self, admin):
        from notifications.models import Notification, notify

        self.status = self.Status.APPROVED
        self.processed_at = timezone.now()
        self.processed_by = admin
        self.save()
        q = self.qualification
        q.verification_status = Qualification.VerificationStatus.VERIFIED
        q.save(update_fields=["verification_status"])
        notify(q.handyman, Notification.Type.VERIFICATION,
               gettext_noop("Your trade “%(trade)s” is now verified."), params={"trade": q.trade.name},
               link=reverse("trades:my_trades"), channels=("push", "email"))

    def reject(self, admin, reason):
        from notifications.models import Notification, notify

        self.status = self.Status.REJECTED
        self.rejection_reason = reason
        self.processed_at = timezone.now()
        self.processed_by = admin
        self.save()
        q = self.qualification
        q.verification_status = Qualification.VerificationStatus.REJECTED
        q.save(update_fields=["verification_status"])
        notify(q.handyman, Notification.Type.VERIFICATION,
               gettext_noop("Your verification request for “%(trade)s” was rejected: %(reason)s"),
               params={"trade": q.trade.name, "reason": reason},
               link=reverse("trades:my_trades"), channels=("push", "email"))


def proof_path(instance, filename):
    ext = Path(filename).suffix.lower()[:6]
    return f"proofs/{instance.request.qualification.handyman_id}/{uuid.uuid4().hex}{ext}"


class ProofDocument(models.Model):
    """A proof attached to a request (diploma, licence, portfolio)."""

    class ProofType(models.TextChoices):
        DIPLOMA = "diploma", _("Diploma or training certificate")
        LICENSE = "license", _("Professional licence")
        PORTFOLIO = "portfolio", _("Portfolio of past work")

    request = models.ForeignKey(VerificationRequest, on_delete=models.CASCADE, related_name="documents")
    type = models.CharField(max_length=10, choices=ProofType.choices)
    file = models.FileField(upload_to=proof_path, storage=private_storage)
    original_name = models.CharField(max_length=200, blank=True)

    class Meta:
        db_table = "proof_document"

    def __str__(self):
        return self.original_name or self.file.name

    @property
    def is_image(self):
        return Path(self.file.name).suffix.lower() in (".jpg", ".jpeg", ".png", ".webp", ".gif")
