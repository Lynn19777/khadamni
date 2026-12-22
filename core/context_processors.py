from django.conf import settings


def khadamni(request):
    ctx = {"SHOW_DEMO_CODES": settings.KHADAMNI["SHOW_DEMO_CODES"]}
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        from messaging.models import Message
        from notifications.models import Notification

        ctx["unread_notifications"] = Notification.objects.filter(
            user=user, channel=Notification.Channel.PUSH, is_read=False).count()
        ctx["unread_messages"] = Message.objects.filter(is_read=False).exclude(sender=user).filter(
            conversation__in=user.conversations_started.all() | user.conversations_joined.all()).count()
        if user.is_admin:
            from moderation.models import Report
            from trades.models import VerificationRequest

            ctx["bo_pending_verifications"] = VerificationRequest.objects.filter(status="pending").count()
            ctx["bo_open_reports"] = Report.objects.filter(status="open").count()
        if user.is_handyman:
            from bookings.models import Booking

            ctx["pending_requests"] = Booking.objects.filter(
                listing__handyman=user, status=Booking.Status.PENDING).count()
    return ctx
