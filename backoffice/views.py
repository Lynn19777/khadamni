"""Administrator back-office (separate web interface, as in the concept)."""
import datetime as dt

from django import forms
from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Avg, Count, Q, Sum
from django.db.models.functions import TruncDate
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.translation import gettext as _, gettext_noop as noop
from django.views.decorators.http import require_POST

from accounts.models import User
from bookings.models import Booking
from bookings.services import BookingManager
from core.constants import TRADE_ICON_CHOICES
from core.decorators import admin_required
from listings.models import Listing
from messaging.models import Message
from moderation.models import AdminAction, Report
from notifications.models import Notification, notify
from reviews.models import Review
from trades.models import Qualification, Trade, VerificationRequest


# --- View statistics -----------------------------------------------------------
@admin_required
def dashboard(request):
    now = timezone.now()
    since = now - dt.timedelta(days=30)
    users = User.objects.filter(is_deleted=False).exclude(role=User.Role.ADMIN)
    by_status = dict(Booking.objects.values_list("status").annotate(n=Count("id")))
    statuses = [(s.label, by_status.get(s.value, 0), s.value) for s in Booking.Status]
    max_status = max([n for _, n, _ in statuses] + [1])
    per_day = {r["d"]: r["n"] for r in Booking.objects.filter(created_at__gte=now - dt.timedelta(days=13))
               .annotate(d=TruncDate("created_at")).values("d").annotate(n=Count("id"))}
    days = [(timezone.localdate() - dt.timedelta(days=i)) for i in range(13, -1, -1)]
    series = [(d, per_day.get(d, 0)) for d in days]
    max_day = max([n for _, n in series] + [1])
    # distinct: the two counts join the same tables, so without it each listing is counted once per booking
    trades = (Trade.objects.annotate(n=Count("listings", filter=Q(listings__status=Listing.Status.PUBLISHED),
                                             distinct=True),
                                     b=Count("listings__bookings", distinct=True)).order_by("-b", "-n")[:6])
    completed = Booking.objects.filter(status=Booking.Status.COMPLETED)
    ctx = {
        "clients": users.filter(role=User.Role.CLIENT).count(),
        "handymen": users.filter(role=User.Role.HANDYMAN).count(),
        "new_users": users.filter(created_at__gte=since).count(),
        "suspended": users.filter(status__in=[User.Status.SUSPENDED, User.Status.BANNED]).count(),
        "published": Listing.objects.filter(status=Listing.Status.PUBLISHED).count(),
        "bookings": Booking.objects.count(),
        "completed": completed.count(),
        "volume": completed.aggregate(v=Sum("final_price"))["v"] or 0,
        "avg_rating": Review.objects.filter(is_removed=False).aggregate(a=Avg("rating"))["a"] or 0,
        "pending_verifications": VerificationRequest.objects.filter(status=VerificationRequest.Status.PENDING).count(),
        "open_reports": Report.objects.filter(status=Report.Status.OPEN).count(),
        "verified_share": _share(Qualification.objects.filter(
            verification_status=Qualification.VerificationStatus.VERIFIED).count(), Qualification.objects.count()),
        "statuses": statuses, "max_status": max_status, "series": series, "max_day": max_day, "trades": trades,
        "recent_actions": AdminAction.objects.select_related("admin")[:6],
    }
    return render(request, "backoffice/dashboard.html", ctx)


def _share(a, b):
    return round(100 * a / b) if b else 0


# --- Process verification requests ---------------------------------------------
@admin_required
def verifications(request):
    status = request.GET.get("status", "pending")
    qs = VerificationRequest.objects.select_related("qualification__trade", "qualification__handyman").annotate(
        docs=Count("documents"))
    if status in VerificationRequest.Status.values:
        qs = qs.filter(status=status)
    return render(request, "backoffice/verifications.html", {"rows": qs, "status": status})


@admin_required
def verification_detail(request, pk):
    vr = get_object_or_404(VerificationRequest.objects.select_related(
        "qualification__trade", "qualification__handyman__handyman_profile"), pk=pk)
    if request.method == "POST":
        decision = request.POST.get("decision")
        if decision == "approve":
            vr.approve(request.user)
            AdminAction.log(request.user, noop("verification approved"),
                            f"{vr.qualification.handyman} verified as {vr.qualification.trade.name}")
            messages.success(request, _("Request approved: the trade is now verified."))
            return redirect("backoffice:verifications")
        if decision == "reject":
            reason = request.POST.get("reason", "").strip()
            if not reason:
                messages.error(request, _("Give the handyman a reason for the rejection."))
            else:
                vr.reject(request.user, reason)
                AdminAction.log(request.user, noop("verification rejected"),
                                f"{vr.qualification.handyman}, {vr.qualification.trade.name}: {reason}")
                messages.info(request, _("Request rejected. The handyman can send a new one."))
                return redirect("backoffice:verifications")
    history = vr.qualification.verification_requests.exclude(pk=vr.pk)
    return render(request, "backoffice/verification_detail.html", {"vr": vr, "docs": vr.documents.all(),
                                                                    "history": history})


# --- Process reports -------------------------------------------------------------
# English names of the decisions, kept in notifications and the log (translated when shown)
DECISIONS_EN = [("no_action", noop("No action")), ("content_removed", noop("Content removed")),
                ("user_suspended", noop("User suspended"))]
@admin_required
def reports(request):
    status = request.GET.get("status", "open")
    qs = Report.objects.select_related("reporter", "processed_by")
    if status in Report.Status.values:
        qs = qs.filter(status=status)
    page = Paginator(qs, 15).get_page(request.GET.get("page"))
    return render(request, "backoffice/reports.html", {"rows": page, "page": page, "status": status})


@admin_required
def report_detail(request, pk):
    rep = get_object_or_404(Report.objects.select_related("reporter"), pk=pk)
    target, owner = rep.target, rep.target_owner
    if request.method == "POST" and rep.status == Report.Status.OPEN:
        decision = request.POST.get("decision")
        if decision == Report.Decision.CONTENT_REMOVED and target is not None:
            _remove_content(request.user, rep.target_type, target, f"after report #{rep.pk}")
        elif decision == Report.Decision.USER_SUSPENDED and owner is not None:
            _set_status(request.user, owner, User.Status.SUSPENDED, f"after report #{rep.pk}: {rep.reason}")
        elif decision != Report.Decision.NO_ACTION:
            messages.error(request, _("Choose a decision."))
            return redirect("backoffice:report_detail", pk)
        rep.close(request.user, decision)
        decision_en = dict(DECISIONS_EN).get(rep.decision, rep.decision)
        AdminAction.log(request.user, noop("report closed"), f"Report #{rep.pk}: {decision_en}")
        notify(rep.reporter, Notification.Type.MODERATION,
               noop("Your report #%(n)s was processed (%(decision)s). Thank you."),
               params={"n": rep.pk, "decision": decision_en})
        messages.success(request, _("Report #%(n)s is closed (%(decision)s).")
                         % {"n": rep.pk, "decision": rep.get_decision_display()})
        return redirect("backoffice:reports")
    others = Report.objects.filter(target_type=rep.target_type, target_id=rep.target_id).exclude(pk=rep.pk)
    return render(request, "backoffice/report_detail.html", {"r": rep, "target": target, "owner": owner,
                                                              "others": others})


# --- Suspend or ban account ------------------------------------------------------
@admin_required
def users(request):
    q = request.GET.get("q", "").strip()
    role = request.GET.get("role", "")
    status = request.GET.get("status", "")
    qs = User.objects.filter(is_deleted=False).exclude(role=User.Role.ADMIN).select_related("handyman_profile")
    if q:
        qs = qs.filter(Q(first_name__icontains=q) | Q(last_name__icontains=q) | Q(email__icontains=q)
                       | Q(phone__icontains=q))
    if role in User.Role.values:
        qs = qs.filter(role=role)
    if status in User.Status.values:
        qs = qs.filter(status=status)
    page = Paginator(qs, 15).get_page(request.GET.get("page"))
    return render(request, "backoffice/users.html", {"page": page, "q": q, "role": role, "status": status})


@admin_required
def user_detail(request, pk):
    u = get_object_or_404(User.objects.exclude(role=User.Role.ADMIN), pk=pk)
    if request.method == "POST":
        action = request.POST.get("action")
        reason = request.POST.get("reason", "").strip() or noop("Breach of the terms of use.")
        new = {"suspend": User.Status.SUSPENDED, "ban": User.Status.BANNED, "reactivate": User.Status.ACTIVE}.get(action)
        if new:
            _set_status(request.user, u, new, reason)
            messages.success(request, _("%(name)s is now %(status)s.")
                             % {"name": u.full_name, "status": u.get_status_display().lower()})
        return redirect("backoffice:user_detail", pk)
    bookings = Booking.objects.filter(Q(client=u) | Q(listing__handyman=u)).select_related(
        "listing", "time_slot", "client")[:10]
    return render(request, "backoffice/user_detail.html", {
        "u": u, "bookings": bookings,
        "listings": Listing.objects.filter(handyman=u).exclude(status=Listing.Status.DELETED),
        "reports_about": Report.objects.filter(target_type="user", target_id=u.pk),
        "quals": u.qualifications.select_related("trade") if u.is_handyman else [],
    })


def _set_status(admin, user, status, reason):
    user.status = status
    user.save(update_fields=["status"])
    if status in (User.Status.SUSPENDED, User.Status.BANNED):
        # A suspended user can't sign in, his listings are hidden and his active bookings are cancelled
        if status == User.Status.BANNED:
            why, msg = noop("Account banned by the moderation team."), noop("Your account was banned. Reason: %(reason)s")
        else:
            why, msg = (noop("Account suspended by the moderation team."),
                        noop("Your account was suspended. Reason: %(reason)s"))
        BookingManager.cancel_all_for_suspended(user, why)
        notify(user, Notification.Type.ACCOUNT, msg, channels=("email",), params={"reason": reason})
    action = {User.Status.SUSPENDED: noop("account suspended"), User.Status.BANNED: noop("account banned"),
              User.Status.ACTIVE: noop("account active")}.get(status, f"account {status}")
    AdminAction.log(admin, action, f"{user.full_name} ({user.email}): {reason}")


# --- Remove listing or review ----------------------------------------------------
def _remove_content(admin, kind, obj, why):
    if kind == "listing":
        obj.status = Listing.Status.DELETED
        obj.save(update_fields=["status"])
        for b in obj.bookings.filter(status__in=Booking.CANCELLABLE_STATUSES):
            b._set(Booking.Status.CANCELLED, cancellation_reason=noop("The listing was removed by the moderation team."),
                   response_deadline=None)
            notify(b.client, Notification.Type.BOOKING_CANCELLED,
                   noop("Booking %(ref)s was cancelled: the listing was removed."), params={"ref": b.reference},
                   link=b.get_absolute_url())
        notify(obj.handyman, Notification.Type.MODERATION,
               noop("Your listing “%(title)s” was removed because it breaks the rules."), params={"title": obj.title})
        AdminAction.log(admin, noop("listing removed"), f"“{obj.title}” ({why})")
    elif kind == "review":
        obj.is_removed = True
        obj.save(update_fields=["is_removed"])
        obj.handyman.handyman_profile.refresh_rating()
        AdminAction.log(admin, noop("review removed"), f"Review #{obj.pk} on {obj.handyman} ({why})")
    elif kind == "message":
        obj.is_removed = True
        obj.save(update_fields=["is_removed"])
        AdminAction.log(admin, noop("message removed"), f"Message #{obj.pk} by {obj.sender} ({why})")


@admin_required
def content(request):
    tab = request.GET.get("tab", "listings")
    q = request.GET.get("q", "").strip()
    if tab == "reviews":
        rows = Review.objects.filter(is_removed=False).select_related("booking__client", "booking__listing__handyman")
        if q:
            rows = rows.filter(comment__icontains=q)
    else:
        tab = "listings"
        rows = Listing.objects.exclude(status=Listing.Status.DELETED).select_related("handyman", "trade")
        if q:
            rows = rows.filter(Q(title__icontains=q) | Q(handyman__last_name__icontains=q))
    page = Paginator(rows, 15).get_page(request.GET.get("page"))
    return render(request, "backoffice/content.html", {"tab": tab, "page": page, "q": q})


@admin_required
@require_POST
def remove(request, kind, pk):
    model = {"listing": Listing, "review": Review}.get(kind)
    obj = get_object_or_404(model, pk=pk)
    _remove_content(request.user, kind, obj, request.POST.get("reason", "").strip() or "breaks the rules")
    messages.success(request, _("The listing was removed.") if kind == "listing" else _("The review was removed."))
    return redirect(f"/backoffice/content/?tab={kind}s")


# --- Manage trades ----------------------------------------------------------------
class TradeForm(forms.ModelForm):
    class Meta:
        model = Trade
        fields = ["name", "icon"]


@admin_required
def trades(request):
    form = TradeForm(request.POST or None)
    if request.method == "POST":
        if form.is_valid():
            t = form.save()
            AdminAction.log(request.user, noop("trade added"), t.name)
            messages.success(request, _("“%(trade)s” is added to the trades.") % {"trade": t.display_name})
            return redirect("backoffice:trades")
    rows = Trade.objects.annotate(
        handymen=Count("qualifications", distinct=True),
        verified=Count("qualifications", filter=Q(qualifications__verification_status="verified"), distinct=True),
        listings_n=Count("listings", filter=Q(listings__status=Listing.Status.PUBLISHED), distinct=True))
    return render(request, "backoffice/trades.html", {"rows": rows, "form": form, "icons": TRADE_ICON_CHOICES})


@admin_required
@require_POST
def trade_action(request, pk):
    t = get_object_or_404(Trade, pk=pk)
    action = request.POST.get("action")
    if action == "rename":
        name = request.POST.get("name", "").strip()
        if name and not Trade.objects.filter(name__iexact=name).exclude(pk=pk).exists():
            old = t.name
            t.rename(name)
            AdminAction.log(request.user, noop("trade renamed"), f"{old} → {name}")
            messages.success(request, _("Renamed to “%(name)s”.") % {"name": name})
        else:
            messages.error(request, _("Give a new name that isn't used yet."))
    elif action == "deactivate":
        t.deactivate()
        AdminAction.log(request.user, noop("trade deactivated"), t.name)
        messages.info(request, _("“%(trade)s” is deactivated: its listings are hidden from search.")
                      % {"trade": t.display_name})
    elif action == "reactivate":
        t.reactivate()
        AdminAction.log(request.user, noop("trade reactivated"), t.name)
        messages.success(request, _("“%(trade)s” is active again.") % {"trade": t.display_name})
    return redirect("backoffice:trades")


@admin_required
def log(request):
    page = Paginator(AdminAction.objects.select_related("admin"), 25).get_page(request.GET.get("page"))
    return render(request, "backoffice/log.html", {"page": page})
