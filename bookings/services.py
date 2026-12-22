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

from notifications.models import Notification, notify

from .models import Booking, BookingPhoto, ListingDescription, TimeSlot

N = Notification.Type


class BookingManager:
    # --- Book a listing (sequence diagram « Book a listing ») ---------------
    @staticmethod
    def get_free_slots(listing, days=14):
        today = timezone.localdate()
        slots = TimeSlot.objects.filter(handyman=listing.handyman, date__gte=today,
                                        date__lte=today + dt.timedelta(days=days))
        return [s for s in slots if s.is_free()]

    @staticmethod
    @transaction.atomic
    def book(client, listing, slot, address, problem, photos=()):
        if not listing.is_bookable_by(client):
            raise ValidationError("This listing can't be booked from your account.")
        # The slot is checked again inside the transaction: someone may have taken it meanwhile.
        slot = TimeSlot.objects.select_for_update().get(pk=slot.pk)
        if slot.handyman_id != listing.handyman_id or not slot.is_free():
            raise ValidationError("Slot no longer available. Please pick another one.")
        booking = Booking.objects.create(
            client=client, listing=listing, time_slot=slot, address=address, problem_description=problem,
            response_deadline=timezone.now() + dt.timedelta(hours=settings.KHADAMNI["RESPONSE_DELAY_HOURS"]),
        )
        ListingDescription.take(booking, listing)
        for f in photos:
            BookingPhoto.objects.create(booking=booking, image=f)
        notify(listing.handyman, N.BOOKING_REQUEST,
               f"New booking request from {client.short_name} for “{listing.title}” on {slot}. "
               f"Please answer within 48 hours.",
               link=booking.get_absolute_url(), channels=("push", "email"))
        return booking

    # --- Accept a booking and do the job (second sequence diagram) ------------
    @staticmethod
    def accept_booking(handyman, booking):
        BookingManager._check_handyman(handyman, booking)
        booking.accept_booking()
        notify(booking.client, N.BOOKING_ACCEPTED,
               f"{handyman.short_name} accepted your booking for {booking.time_slot}.",
               link=booking.get_absolute_url(), channels=("push", "email"))

    @staticmethod
    def refuse_booking(handyman, booking, reason=""):
        BookingManager._check_handyman(handyman, booking)
        booking.refuse_booking(reason)
        msg = f"{handyman.short_name} can't take your booking for {booking.time_slot}."
        if reason:
            msg += f" Reason: {reason}"
        notify(booking.client, N.BOOKING_REFUSED, msg, link=booking.get_absolute_url(), channels=("push", "email"))

    @staticmethod
    def cancel_booking(user, booking, reason):
        if not booking.is_party(user):
            raise ValidationError("You are not part of this booking.")
        booking.cancel_booking(by=user, reason=reason)
        other = booking.handyman if user.pk == booking.client_id else booking.client
        notify(other, N.BOOKING_CANCELLED,
               f"{user.short_name} cancelled the booking {booking.reference} ({booking.time_slot}). "
               f"Reason: {reason}", link=booking.get_absolute_url(), channels=("push", "email"))

    @staticmethod
    def start_job(handyman, booking):
        BookingManager._check_handyman(handyman, booking)
        booking.start_booking()
        notify(booking.client, N.BOOKING_STARTED, f"{handyman.short_name} has started the job.",
               link=booking.get_absolute_url())

    @staticmethod
    def complete_job(handyman, booking, final_price):
        BookingManager._check_handyman(handyman, booking)
        booking.complete(final_price)
        notify(booking.client, N.BOOKING_COMPLETED,
               f"The job is completed. Final price: {final_price} TND. You can now rate {handyman.short_name}.",
               link=booking.get_absolute_url())

    @staticmethod
    def answer_new_terms(client, booking, accepted):
        if client.pk != booking.client_id:
            raise ValidationError("Only the client can answer the new terms.")
        booking.confirm_change(accepted, by=client)
        verb = "accepted" if accepted else "refused"
        notify(booking.handyman, N.TERMS_ANSWER,
               f"{client.short_name} {verb} the new terms for booking {booking.reference}.",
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
                       f"The terms of “{listing.title}” changed. Your booking {b.reference} is on hold "
                       f"until you accept or refuse the new terms.", link=b.get_absolute_url(),
                       channels=("push", "email"))
            else:
                notified += 1
                notify(b.client, N.LISTING_CHANGED,
                       f"“{listing.title}” was updated (title or pictures). Nothing changes for your booking.",
                       link=b.get_absolute_url())
        return {"held": held, "notified": notified}

    # --- Scheduled work: expirations, automatic cancellations, reminders -----
    @staticmethod
    def run_scheduled_tasks(now=None):
        now = now or timezone.now()
        done = {"expired": 0, "auto_cancelled": 0, "reminders": 0}
        for b in Booking.objects.filter(status=Booking.Status.PENDING, response_deadline__lt=now):
            b.expire()
            done["expired"] += 1
            notify(b.client, N.BOOKING_EXPIRED,
                   f"{b.handyman.short_name} didn't answer within 48 hours: your request {b.reference} expired "
                   f"and the slot was freed.", link=b.get_absolute_url())
            notify(b.handyman, N.BOOKING_EXPIRED, f"The request {b.reference} expired without an answer.",
                   link=b.get_absolute_url())
        for b in Booking.objects.filter(status=Booking.Status.AWAITING_CONFIRMATION, response_deadline__lt=now):
            b._set(Booking.Status.CANCELLED, previous_status="", response_deadline=None,
                   cancellation_reason="The client didn't answer the new terms in time.")
            done["auto_cancelled"] += 1
            for u in (b.client, b.handyman):
                notify(u, N.BOOKING_CANCELLED,
                       f"Booking {b.reference} was cancelled automatically: the new terms weren't accepted in time.",
                       link=b.get_absolute_url(), channels=("push", "email"))
        soon = now + dt.timedelta(hours=settings.KHADAMNI["REMINDER_HOURS"])
        for b in Booking.objects.filter(status=Booking.Status.ACCEPTED, reminder_sent=False).select_related(
                "time_slot", "listing__handyman", "client"):
            if now < b.appointment <= soon:
                for u in (b.client, b.handyman):
                    notify(u, N.REMINDER, f"Reminder: appointment {b.reference} on {b.time_slot}.",
                           link=b.get_absolute_url(), channels=("push", "sms"))
                b.reminder_sent = True
                b.save(update_fields=["reminder_sent"])
                done["reminders"] += 1
        return done

    @staticmethod
    def cancel_all_for_suspended(user, reason):
        """A suspended or banned user's active bookings are cancelled."""
        from django.db.models import Q

        for b in Booking.objects.filter(Q(client=user) | Q(listing__handyman=user),
                                        status__in=Booking.CANCELLABLE_STATUSES):
            b._set(Booking.Status.CANCELLED, cancellation_reason=reason, response_deadline=None)
            other = b.handyman if user.pk == b.client_id else b.client
            notify(other, N.BOOKING_CANCELLED,
                   f"Booking {b.reference} was cancelled: the other party's account was suspended.",
                   link=b.get_absolute_url(), channels=("push", "email"))

    @staticmethod
    def _check_handyman(handyman, booking):
        if handyman.pk != booking.listing.handyman_id:
            raise ValidationError("Only the handyman of this listing can do that.")


def reverse_booking(b):
    return reverse("bookings:detail", args=[b.pk])
