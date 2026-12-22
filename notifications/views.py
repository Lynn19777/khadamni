from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core.decorators import signed_in

from .models import Notification


@signed_in()
def inbox(request):
    items = Notification.objects.filter(user=request.user, channel=Notification.Channel.PUSH)[:60]
    return render(request, "notifications/list.html", {"items": items})


@signed_in()
def open_notification(request, pk):
    n = get_object_or_404(Notification, pk=pk, user=request.user)
    n.mark_as_read()
    return redirect(n.link or "notifications:list")


@signed_in()
@require_POST
def mark_all(request):
    Notification.objects.filter(user=request.user, is_read=False).update(is_read=True)
    return redirect("notifications:list")
