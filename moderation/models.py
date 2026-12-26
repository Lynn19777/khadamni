from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


class Report(models.Model):
    """A report sent by a signed-in user about a listing, a user, a message or a review."""

    class Target(models.TextChoices):  # ReportTarget
        LISTING = "listing", _("Listing")
        USER = "user", _("User")
        MESSAGE = "message", _("Message")
        REVIEW = "review", _("Review")

    class Status(models.TextChoices):  # ReportStatus
        OPEN = "open", _("Open")
        CLOSED = "closed", _("Closed")

    class Decision(models.TextChoices):  # ReportDecision
        NO_ACTION = "no_action", _("No action")
        CONTENT_REMOVED = "content_removed", _("Content removed")
        USER_SUSPENDED = "user_suspended", _("User suspended")

    reporter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reports_sent")
    target_type = models.CharField(max_length=10, choices=Target.choices)
    target_id = models.PositiveIntegerField()
    reason = models.TextField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN)
    decision = models.CharField(max_length=20, choices=Decision.choices, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    closed_at = models.DateTimeField(null=True, blank=True)
    processed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name="reports_processed")

    class Meta:
        db_table = "report"
        ordering = ["status", "-created_at"]
        indexes = [models.Index(fields=["status", "-created_at"], name="report_status_created")]

    def __str__(self):
        return f"Report #{self.pk} ({self.get_target_type_display()})"

    @property
    def target(self):
        from accounts.models import User
        from listings.models import Listing
        from messaging.models import Message
        from reviews.models import Review

        model = {"listing": Listing, "user": User, "message": Message, "review": Review}[self.target_type]
        return model.objects.filter(pk=self.target_id).first()

    @property
    def target_owner(self):
        t = self.target
        if t is None:
            return None
        return {"listing": lambda: t.handyman, "user": lambda: t, "message": lambda: t.sender,
                "review": lambda: t.author}[self.target_type]()

    def close(self, admin, decision):
        self.status = self.Status.CLOSED
        self.decision = decision
        self.closed_at = timezone.now()
        self.processed_by = admin
        self.save()


class AdminAction(models.Model):
    """Log of every action performed by an administrator."""

    admin = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="admin_actions")
    action_type = models.CharField(max_length=40)
    details = models.TextField()
    performed_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "admin_action"
        ordering = ["-performed_at"]
        indexes = [models.Index(fields=["-performed_at"], name="admin_action_performed")]

    def __str__(self):
        return f"{self.action_type}: {self.details[:60]}"

    @classmethod
    def log(cls, admin, action_type, details):
        return cls.objects.create(admin=admin, action_type=action_type, details=details)
