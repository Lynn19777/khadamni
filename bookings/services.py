"""
« Booking manager » control object of the sequence diagrams.

The views (interfaces) call these methods; the methods change the entities
(TimeSlot, Booking, ListingDescription, ...) and send the notifications.
"""
import datetime as dt

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _, gettext_noop as noop

from notifications.models import Notification, notify

from .models import Booking, BookingPhoto, ListingDescription, TimeSlot

N = Notification.Type


FREE_SLOT_DAYS = 14  # how far ahead clients see a handyman's free slots


class BookingManager:
    # --- Book a listing (sequence diagram « Book a listing ») ---------------
    @staticmethod
    def get_free_slots(listing, days=None):
        # One query: future slots of the next two weeks that no active booking holds
        days = FREE_SLOT_DAYS if days is None else days
        now = timezone.localtime()
        today = now.date()
        slots = (TimeSlot.objects.filter(handyman=listing.handyman, date__gte=today,
                                         date__lte=today + dt.timedelta(days=days))
                 .exclude(bookings__status__in=Booking.ACTIVE_STATUSES)
                 .exclude(date=today, start_time__lte=now.time()))
        return list(slots)

    @staticmethod
    @transaction.atomic
    def book(client, listing, slot, address, problem, photos=()):
        if not listing.is_bookable_by(client):
            raise ValidationError(_("This listing can't be booked from your account."))
        # The slot is checked again inside the transaction: someone may have taken it meanwhile.
        slot = TimeSlot.objects.select_for_update().get(pk=slot.pk)
        if slot.handyman_id != listing.handyman_id or not slot.is_free():
            raise ValidationError(_("Slot no longer available. Please pick another one."))
        booking = Booking.objects.create(
            client=client, listing=listing, time_slot=slot, address=address, problem_description=problem,
            response_deadline=timezone.now() + dt.timedelta(hours=settings.KHADAMNI["RESPONSE_DELAY_HOURS"]),
        )
        ListingDescription.take(booking, listing)
        for f in photos:
            BookingPhoto.objects.create(booking=booking, image=f)
        notify(listing.handyman, N.BOOKING_REQUEST,
               noop("New booking request from %(name)s for “%(title)s” on %(slot)s. Please answer within 48 hours."),
               params={"name": client.short_name, "title": listing.title, "slot": slot},
               link=booking.get_absolute_url(), channels=("push", "email"))
        return booking

    # --- Accept a booking and do the job (second sequence diagram) ------------
    @staticmethod
    def accept_booking(handyman, booking):
        BookingManager._check_handyman(handyman, booking)
        booking.accept_booking()
        notify(booking.client, N.BOOKING_ACCEPTED, noop("%(name)s accepted your booking for %(slot)s."),
               params={"name": handyman.short_name, "slot": booking.time_slot},
               link=booking.get_absolute_url(), channels=("push", "email"))

    @staticmethod
    def refuse_booking(handyman, booking, reason=""):
        BookingManager._check_handyman(handyman, booking)
        booking.refuse_booking(reason)
        params = {"name": handyman.short_name, "slot": booking.time_slot, "reason": reason}
        msg = (noop("%(name)s can't take your booking for %(slot)s. Reason: %(reason)s") if reason
               else noop("%(name)s can't take your booking for %(slot)s."))
        notify(booking.client, N.BOOKING_REFUSED, msg, params=params, link=booking.get_absolute_url(),
               channels=("push", "email"))

    @staticmethod
    def cancel_booking(user, booking, reason):
        if not booking.is_party(user):
            raise ValidationError(_("You are not part of this booking."))
        booking.cancel_booking(by=user, reason=reason)
        other = booking.handyman if user.pk == booking.client_id else booking.client
        notify(other, N.BOOKING_CANCELLED,
               noop("%(name)s cancelled the booking %(ref)s (%(slot)s). Reason: %(reason)s"),
               params={"name": user.short_name, "ref": booking.reference, "slot": booking.time_slot, "reason": reason},
               link=booking.get_absolute_url(), channels=("push", "email"))

    @staticmethod
    def start_job(handyman, booking):
        BookingManager._check_handyman(handyman, booking)
        booking.start_booking()
        notify(booking.client, N.BOOKING_STARTED, noop("%(name)s has started the job."),
               params={"name": handyman.short_name}, link=booking.get_absolute_url())

    @staticmethod
    def complete_job(handyman, booking, final_price):
        BookingManager._check_handyman(handyman, booking)
        booking.complete(final_price)
        notify(booking.client, N.BOOKING_COMPLETED,
               noop("The job is completed. Final price: %(price)s TND. You can now rate %(name)s."),
               params={"price": final_price, "name": handyman.short_name}, link=booking.get_absolute_url())

    @staticmethod
    def answer_new_terms(client, booking, accepted):
        if client.pk != booking.client_id:
            raise ValidationError(_("Only the client can answer the new terms."))
        booking.confirm_change(accepted, by=client)
        msg = (noop("%(name)s accepted the new terms for booking %(ref)s.") if accepted
               else noop("%(name)s refused the new terms for booking %(ref)s."))
        notify(booking.handyman, N.TERMS_ANSWER, msg, params={"name": client.short_name, "ref": booking.reference},
               link=booking.get_absolute_url())

    # --- Edit listing → Put active bookings on hold («extend») ---------------
    @staticmethod
    def apply_listing_change(listing, old_values, photos_changed=False):
        changed = listing.changed_fields(old_values)
        if not changed and not photos_changed:
            return {"held": 0, "notified": 0}
        substantial = listing.is_substantial_change(old_values)
        held = notified = 0
        # Bookings that have already started or ended are never affected.
        for b in listing.bookings.filter(status__in=[Booking.Status.PENDING, Booking.Status.ACCEPTED,
                                                     Booking.Status.AWAITING_CONFIRMATION]):
            if substantial and b.status != Booking.Status.AWAITING_CONFIRMATION:
                b.hold_for_change()
                held += 1
                notify(b.client, N.LISTING_CHANGED,
                       noop("The terms of “%(title)s” changed. Your booking %(ref)s is on hold "
                            "until you accept or refuse the new terms."),
                       params={"title": listing.title, "ref": b.reference}, link=b.get_absolute_url(),
                       channels=("push", "email"))
            else:
                notified += 1
                notify(b.client, N.LISTING_CHANGED,
                       noop("“%(title)s” was updated (title or pictures). Nothing changes for your booking."),
                       params={"title": listing.title}, link=b.get_absolute_url())
        return {"held": held, "notified": notified}

    # --- Scheduled work: expirations, automatic cancellations, reminders -----
    @staticmethod
    def run_scheduled_tasks(now=None):
        now = now or timezone.now()
        done = {"expired": 0, "auto_cancelled": 0, "reminders": 0}
        # Several runs can overlap (two web workers, or the cron job and a page view). Each run locks
        # the bookings it handles and skips those another run has locked (PostgreSQL), so nobody gets
        # the same notification twice. SQLite runs one writer at a time and ignores the lock.
        claim = lambda qs: qs.select_for_update(skip_locked=True, of=("self",))  # noqa: E731
        with transaction.atomic():
            BookingManager._expire_unanswered(claim, now, done)
        with transaction.atomic():
            BookingManager._cancel_unconfirmed(claim, now, done)
        with transaction.atomic():
            BookingManager._send_reminders(claim, now, done)
        return done

    @staticmethod
    def _expire_unanswered(claim, now, done):
        for b in claim(Booking.objects.filter(status=Booking.Status.PENDING, response_deadline__lt=now)).select_related(
                "listing__handyman", "client"):
            b.expire()
            done["expired"] += 1
            notify(b.client, N.BOOKING_EXPIRED,
                   noop("%(name)s didn't answer within 48 hours: your request %(ref)s expired and the slot was freed."),
                   params={"name": b.handyman.short_name, "ref": b.reference}, link=b.get_absolute_url())
            notify(b.handyman, N.BOOKING_EXPIRED, noop("The request %(ref)s expired without an answer."),
                   params={"ref": b.reference}, link=b.get_absolute_url())

    @staticmethod
    def _cancel_unconfirmed(claim, now, done):
        for b in claim(Booking.objects.filter(status=Booking.Status.AWAITING_CONFIRMATION,
                                              response_deadline__lt=now)).select_related("listing__handyman", "client"):
            b._set(Booking.Status.CANCELLED, previous_status="", response_deadline=None,
                   cancellation_reason=noop("The client didn't answer the new terms in time."))
            done["auto_cancelled"] += 1
            for u in (b.client, b.handyman):
                notify(u, N.BOOKING_CANCELLED,
                       noop("Booking %(ref)s was cancelled automatically: the new terms weren't accepted in time."),
                       params={"ref": b.reference}, link=b.get_absolute_url(), channels=("push", "email"))

    @staticmethod
    def _send_reminders(claim, now, done):
        soon = now + dt.timedelta(hours=settings.KHADAMNI["REMINDER_HOURS"])
        window = (timezone.localdate(now) - dt.timedelta(days=1), timezone.localdate(soon) + dt.timedelta(days=1))
        for b in claim(Booking.objects.filter(status=Booking.Status.ACCEPTED, reminder_sent=False,
                                              time_slot__date__range=window)).select_related(
                "time_slot", "listing__handyman", "client"):
            if now < b.appointment <= soon:
                for u in (b.client, b.handyman):
                    notify(u, N.REMINDER, noop("Reminder: appointment %(ref)s on %(slot)s."),
                           params={"ref": b.reference, "slot": b.time_slot},
                           link=b.get_absolute_url(), channels=("push", "sms"))
                b.reminder_sent = True
                b.save(update_fields=["reminder_sent"])
                done["reminders"] += 1

    @staticmethod
    def cancel_all_for_suspended(user, reason):
        """A suspended or banned user's active bookings are cancelled."""
        from django.db.models import Q

        for b in Booking.objects.filter(Q(client=user) | Q(listing__handyman=user),
                                        status__in=Booking.CANCELLABLE_STATUSES):
            b._set(Booking.Status.CANCELLED, cancellation_reason=reason, response_deadline=None)
            other = b.handyman if user.pk == b.client_id else b.client
            notify(other, N.BOOKING_CANCELLED,
                   noop("Booking %(ref)s was cancelled: the other party's account was suspended."),
                   params={"ref": b.reference}, link=b.get_absolute_url(), channels=("push", "email"))

    @staticmethod
    def _check_handyman(handyman, booking):
        if handyman.pk != booking.listing.handyman_id:
            raise ValidationError(_("Only the handyman of this listing can do that."))


def reverse_booking(b):
    return reverse("bookings:detail", args=[b.pk])
