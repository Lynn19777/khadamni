"""Tests of the main business rules of the concept.  Run with:  python manage.py test"""
import datetime as dt
import tempfile
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import HandymanProfile, User
from bookings.models import Booking, TimeSlot
from bookings.services import BookingManager
from listings.models import Listing, Photo
from messaging.services import ChatManager
from notifications.models import Notification
from reviews.models import Review
from trades.models import ProofDocument, Qualification, Trade, VerificationRequest

TMP = tempfile.mkdtemp()


def pic(name="p.png"):
    import io

    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (4, 3), "#a4472b").save(buf, "PNG")
    return SimpleUploadedFile(name.rsplit(".", 1)[0] + ".png", buf.getvalue(), content_type="image/png")


@override_settings(MEDIA_ROOT=TMP, PRIVATE_MEDIA_ROOT=TMP)
class Base(TestCase):
    def setUp(self):
        self.trade = Trade.objects.create(name="Plumber", icon="plumber")
        self.h = User.objects.create_user("h@t.tn", "22000001", "pw-123456!", first_name="Hedi", last_name="H",
                                          governorate="Tunis", city="Tunis", role="handyman", status="active")
        HandymanProfile.objects.create(user=self.h)
        self.q = Qualification.objects.create(handyman=self.h, trade=self.trade, years_of_experience=5)
        self.c = User.objects.create_user("c@t.tn", "22000002", "pw-123456!", first_name="Cyrine", last_name="C",
                                          governorate="Tunis", city="Tunis", status="active")
        self.admin = User.objects.create_superuser("a@t.tn", "22000003", "pw-123456!")
        self.l = Listing.objects.create(handyman=self.h, trade=self.trade, title="Leaks", description="Fix leaks",
                                        governorate="Tunis", city="Tunis", radius_km=10, min_price=40, max_price=80)
        Photo.objects.create(listing=self.l, image=pic())
        self.l.publish()
        tomorrow = timezone.localdate() + dt.timedelta(days=3)
        self.slot = TimeSlot.objects.create(handyman=self.h, date=tomorrow, start_time=dt.time(10), end_time=dt.time(12))

    def book(self):
        return BookingManager.book(self.c, self.l, self.slot, "1 rue X", "It leaks")


class KhadamniRules(Base):

    # --- accounts -----------------------------------------------------------
    def test_sign_up_needs_the_activation_code(self):
        r = self.client.post(reverse("accounts:sign_up"), {
            "role": "client", "first_name": "Sana", "last_name": "B", "email": "sana@t.tn", "phone": "22 111 222",
            "governorate": "Sfax", "city": "Sfax", "password1": "Tapis-Vert-77", "password2": "Tapis-Vert-77",
            "activation_channel": "sms"})
        self.assertRedirects(r, reverse("accounts:activate"))
        u = User.objects.get(email="sana@t.tn")
        self.assertEqual(u.status, User.Status.INACTIVE)
        self.assertTrue(Notification.objects.filter(user=u, channel="sms", type="activation").exists())
        self.client.post(reverse("accounts:activate"), {"code": "000000" if u.activation_code() != "000000" else "111111"})
        u.refresh_from_db()
        self.assertEqual(u.status, User.Status.INACTIVE)
        self.client.post(reverse("accounts:activate"), {"code": u.activation_code()})
        u.refresh_from_db()
        self.assertEqual(u.status, User.Status.ACTIVE)

    def test_email_and_phone_are_unique(self):
        r = self.client.post(reverse("accounts:sign_up"), {
            "role": "client", "first_name": "X", "last_name": "Y", "email": "c@t.tn", "phone": "22000002",
            "governorate": "Tunis", "city": "Tunis", "password1": "Tapis-Vert-77", "password2": "Tapis-Vert-77",
            "activation_channel": "email"})
        self.assertContains(r, "already uses this e-mail")
        self.assertContains(r, "already uses this phone")

    def test_handyman_must_declare_a_trade(self):
        r = self.client.post(reverse("accounts:sign_up"), {
            "role": "handyman", "first_name": "X", "last_name": "Y", "email": "x@t.tn", "phone": "22000099",
            "governorate": "Tunis", "city": "Tunis", "password1": "Tapis-Vert-77", "password2": "Tapis-Vert-77",
            "activation_channel": "email"})
        self.assertContains(r, "declares at least one trade")

    def test_suspended_user_cannot_sign_in(self):
        self.c.status = User.Status.SUSPENDED
        self.c.save()
        r = self.client.post(reverse("accounts:login"), {"identifier": "c@t.tn", "password": "pw-123456!"})
        self.assertContains(r, "suspended")

    # --- visitors -----------------------------------------------------------
    def test_visitor_is_asked_to_sign_in_to_book(self):
        r = self.client.get(reverse("bookings:book", args=[self.l.pk]))
        self.assertEqual(r.status_code, 302)
        self.assertIn(reverse("accounts:login"), r.url)

    def test_verified_filter_hides_unverified_listings(self):
        r = self.client.get(reverse("listings:search") + "?verified=on")
        self.assertNotContains(r, "Leaks")
        self.q.verification_status = "verified"
        self.q.save()
        r = self.client.get(reverse("listings:search") + "?verified=on")
        self.assertContains(r, "Leaks")

    # --- bookings -----------------------------------------------------------
    def test_booking_holds_the_slot_and_notifies_the_handyman(self):
        b = self.book()
        self.assertEqual(b.status, Booking.Status.PENDING)
        self.assertFalse(self.slot.is_free())
        self.assertEqual(b.terms.min_price, Decimal("40"))
        self.assertTrue(Notification.objects.filter(user=self.h, type="booking_request").exists())
        with self.assertRaises(ValidationError):
            BookingManager.book(self.c, self.l, self.slot, "2 rue Y", "Again")  # same slot twice

    def test_handyman_cannot_book_his_own_listing(self):
        with self.assertRaises(ValidationError):
            BookingManager.book(self.h, self.l, self.slot, "x", "y")

    def test_unanswered_request_expires_after_48_hours(self):
        b = self.book()
        BookingManager.run_scheduled_tasks(now=timezone.now() + dt.timedelta(hours=49))
        b.refresh_from_db()
        self.assertEqual(b.status, Booking.Status.EXPIRED)
        self.assertTrue(self.slot.is_free())

    def test_reminder_is_sent_once_the_day_before_only(self):
        b = self.book()
        BookingManager.accept_booking(self.h, b)
        start = b.time_slot.starts_at
        BookingManager.run_scheduled_tasks(now=start - dt.timedelta(days=2))  # too early: nothing
        self.assertFalse(Notification.objects.filter(type=Notification.Type.REMINDER).exists())
        BookingManager.run_scheduled_tasks(now=start - dt.timedelta(hours=5))
        BookingManager.run_scheduled_tasks(now=start - dt.timedelta(hours=4))  # sent once, not twice
        self.assertEqual(Notification.objects.filter(type=Notification.Type.REMINDER, user=self.c).count(), 2)  # push + sms
        b.refresh_from_db()
        self.assertTrue(b.reminder_sent)

    def test_accept_start_complete_review_reply(self):
        b = self.book()
        BookingManager.accept_booking(self.h, b)
        with self.assertRaises(ValidationError):
            BookingManager.start_job(self.h, b)  # not the day of the appointment yet
        b.time_slot.date = timezone.localdate()
        b.time_slot.save()
        BookingManager.start_job(self.h, b)
        BookingManager.complete_job(self.h, b, Decimal("65"))
        self.assertEqual(b.status, Booking.Status.COMPLETED)
        self.client.force_login(self.c)
        self.client.post(reverse("reviews:write", args=[b.pk]), {"rating": 4, "comment": "Good"})
        self.client.post(reverse("reviews:write", args=[b.pk]), {"rating": 1, "comment": "Twice"})
        self.assertEqual(Review.objects.filter(booking=b).count(), 1)
        self.h.handyman_profile.refresh_from_db()
        self.assertEqual(self.h.handyman_profile.review_count, 1)
        self.assertEqual(self.h.handyman_profile.average_rating, 4)
        r = Review.objects.get(booking=b)
        r.add_reply("Thanks")
        with self.assertRaises(ValidationError):
            r.add_reply("Again")

    def test_either_side_cancels_with_a_reason_before_the_start(self):
        b = self.book()
        with self.assertRaises(ValidationError):
            BookingManager.cancel_booking(self.c, b, "")
        BookingManager.cancel_booking(self.h, b, "Sick")
        self.assertEqual(b.status, Booking.Status.CANCELLED)

    def test_substantial_change_puts_bookings_on_hold(self):
        b = self.book()
        BookingManager.accept_booking(self.h, b)
        old = self.l.snapshot_values()
        self.l.title = "Leaks and taps"  # minor: only a notification
        self.l.update(old)
        b.refresh_from_db()
        self.assertEqual(b.status, Booking.Status.ACCEPTED)
        old = self.l.snapshot_values()
        self.l.max_price = Decimal("120")  # substantial
        self.l.update(old)
        b.refresh_from_db()
        self.assertEqual(b.status, Booking.Status.AWAITING_CONFIRMATION)
        BookingManager.answer_new_terms(self.c, b, accepted=True)
        b.refresh_from_db()
        self.assertEqual(b.status, Booking.Status.ACCEPTED)
        self.assertEqual(b.terms.max_price, Decimal("120"))

    def test_hold_is_cancelled_without_an_answer(self):
        b = self.book()
        old = self.l.snapshot_values()
        self.l.description = "New terms"
        self.l.update(old)
        BookingManager.run_scheduled_tasks(now=timezone.now() + dt.timedelta(hours=49))
        b.refresh_from_db()
        self.assertEqual(b.status, Booking.Status.CANCELLED)

    def test_listing_with_active_bookings_cannot_be_deleted(self):
        self.book()
        with self.assertRaises(ValidationError):
            self.l.delete_listing()

    def test_listing_trade_cannot_change(self):
        other = Trade.objects.create(name="Painter", icon="painter")
        Qualification.objects.create(handyman=self.h, trade=other, years_of_experience=2)
        self.client.force_login(self.h)
        self.client.post(reverse("listings:edit", args=[self.l.pk]), {
            "trade": other.pk, "title": "Leaks", "description": "Fix leaks", "governorate": "Tunis", "city": "Tunis",
            "radius_km": 10, "min_price": 40, "max_price": 80, "pricing_unit": "per_job"})
        self.l.refresh_from_db()
        self.assertEqual(self.l.trade, self.trade)

    # --- verification, chat, moderation ----------------------------------------
    def test_verification_and_private_proofs(self):
        vr = VerificationRequest.objects.create(qualification=self.q)
        doc = ProofDocument.objects.create(request=vr, type="diploma", file=pic("d.gif"), original_name="d.gif")
        self.client.force_login(self.c)
        self.assertEqual(self.client.get(reverse("trades:proof_file", args=[doc.pk])).status_code, 403)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("trades:proof_file", args=[doc.pk])).status_code, 200)
        vr.reject(self.admin, "Blurry")
        self.q.refresh_from_db()
        self.assertTrue(self.q.can_request_verification)
        vr2 = VerificationRequest.objects.create(qualification=self.q)
        vr2.approve(self.admin)
        self.q.refresh_from_db()
        self.assertTrue(self.q.is_verified())

    def test_chat_one_conversation_per_pair(self):
        a = ChatManager.get_conversation(self.c, self.h, self.l)
        b = ChatManager.get_conversation(self.c, self.h, self.l)
        self.assertEqual(a.pk, b.pk)
        ChatManager.send_message(a, self.h, "Hello")
        self.assertTrue(Notification.objects.filter(user=self.c, type="new_message").exists())

    def test_suspension_hides_listings_and_cancels_bookings(self):
        b = self.book()
        self.client.force_login(self.admin)
        self.client.post(reverse("backoffice:user_detail", args=[self.h.pk]), {"action": "suspend", "reason": "x"})
        b.refresh_from_db()
        self.assertEqual(b.status, Booking.Status.CANCELLED)
        self.assertFalse(Listing.objects.visible().filter(pk=self.l.pk).exists())


@override_settings(MEDIA_ROOT=TMP, PRIVATE_MEDIA_ROOT=TMP)
class KhadamniScreens(Base):
    """The same scenarios through the web pages (forms and buttons)."""

    def test_book_through_the_form_then_answer(self):
        self.client.force_login(self.c)
        r = self.client.post(reverse("bookings:book", args=[self.l.pk]), {
            "slot": self.slot.pk, "address": "1 rue X", "problem": "It leaks", "photos": [pic("a.gif")]})
        b = Booking.objects.get()
        self.assertRedirects(r, b.get_absolute_url())
        self.assertEqual(b.photos.count(), 1)
        self.client.force_login(self.h)
        self.client.post(reverse("bookings:accept", args=[b.pk]))
        b.refresh_from_db()
        self.assertEqual(b.status, Booking.Status.ACCEPTED)
        self.client.force_login(self.c)
        self.client.post(reverse("bookings:cancel", args=[b.pk]), {"reason": "Plans changed"})
        b.refresh_from_db()
        self.assertEqual(b.status, Booking.Status.CANCELLED)

    def test_calendar_listing_and_chat_pages(self):
        self.client.force_login(self.h)
        start = timezone.localdate() + dt.timedelta(days=7)
        self.client.post(reverse("bookings:add_slots"), {
            "date_from": start, "date_to": start + dt.timedelta(days=6), "weekdays": [0, 1, 2, 3, 4],
            "start": "08:00", "end": "12:00", "length": 2})
        self.assertEqual(TimeSlot.objects.filter(handyman=self.h, date__gte=start).count(), 10)
        self.client.post(reverse("listings:create"), {
            "trade": self.trade.pk, "title": "Heaters", "description": "Install", "governorate": "Tunis",
            "city": "Tunis", "radius_km": 10, "min_price": 80, "max_price": 120, "pricing_unit": "per_job",
            "new_photos": [pic("b.gif")], "publish": "1"})
        self.assertTrue(Listing.objects.filter(title="Heaters", status="published").exists())
        self.client.force_login(self.c)
        r = self.client.get(reverse("messaging:start", args=[self.l.pk]))
        self.client.post(r.url, {"text": "Hello, are you free on Monday?"})
        self.assertEqual(self.client.get(r.url).status_code, 200)

    def test_faq_page_in_both_languages_with_the_real_rules(self):
        home = self.client.get("/").content.decode()
        self.assertIn('href="/faq/"', home)  # in the nav bar
        r = self.client.get("/faq/")
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        self.assertEqual(html.count("<details>"), 27)
        self.assertIn(f"{settings.KHADAMNI['RESPONSE_DELAY_HOURS']} hours", html)
        self.assertIn(f"{settings.KHADAMNI['REMINDER_HOURS']} hours before the appointment", html)
        self.client.post("/language/", {"language": "fr", "next": "/faq/"})
        fr = self.client.get("/faq/").content.decode()
        self.assertIn("Questions fréquentes", fr)
        self.assertIn("Réserver un créneau", fr)

    def test_uploaded_photos_are_shrunk_cleaned_and_checked(self):
        import io

        from PIL import Image
        buf = io.BytesIO()
        exif = Image.Exif()
        exif[0x0112] = 6  # taken sideways: must be turned upright
        exif[0x8825] = {1: "N", 2: (36.0, 49.0, 0.0)}  # GPS position: must be removed
        Image.new("RGB", (4000, 3000), "#5a7d6a").save(buf, "JPEG", quality=95, exif=exif.tobytes())
        big = SimpleUploadedFile("phone.jpg", buf.getvalue(), content_type="image/jpeg")
        fake = SimpleUploadedFile("notes.jpg", b"<html>not a picture</html>", content_type="image/jpeg")
        self.client.force_login(self.h)
        url = reverse("listings:edit", args=[self.l.pk])
        r = self.client.get(url)
        data = {k: v for k, v in r.context["form"].initial.items() if v is not None}
        data["trade"] = self.trade.pk
        self.client.post(url, {**data, "new_photos": [fake]})
        self.assertEqual(self.l.photos.count(), 1)  # the fake picture was refused
        self.client.post(url, {**data, "new_photos": [big]})
        p = self.l.photos.order_by("-id").first()
        with Image.open(p.image.path) as im:
            self.assertEqual(im.size, (1200, 1600))  # upright and at most 1600 px
            self.assertNotIn(0x8825, im.getexif())
        self.assertLess(p.image.size, 300 * 1024)
        self.assertIn(".thumb.jpg", p.thumb_url)
        with Image.open(p.image.path.replace(".jpg", ".thumb.jpg")) as t:
            self.assertEqual(max(t.size), 640)
        self.assertIn("max-age", self.client.get(p.thumb_url)["Cache-Control"])

    def test_backoffice_decisions(self):
        vr = VerificationRequest.objects.create(qualification=self.q)
        self.client.force_login(self.c)
        self.client.post(reverse("moderation:report", args=["listing", self.l.pk]), {"kind": "Spam or advertising"})
        from moderation.models import AdminAction, Report
        rep = Report.objects.get()
        self.client.force_login(self.admin)
        self.client.post(reverse("backoffice:verification_detail", args=[vr.pk]), {"decision": "approve"})
        self.client.post(reverse("backoffice:report_detail", args=[rep.pk]), {"decision": "content_removed"})
        self.q.refresh_from_db()
        self.l.refresh_from_db()
        rep.refresh_from_db()
        self.assertTrue(self.q.is_verified())
        self.assertEqual(self.l.status, Listing.Status.DELETED)
        self.assertEqual(rep.status, "closed")
        self.assertTrue(AdminAction.objects.filter(action_type="report closed").exists())
        self.client.post(reverse("backoffice:trades"), {"name": "Roofer", "icon": "builder"})
        self.assertTrue(Trade.objects.filter(name="Roofer").exists())


class DemoNotice(TestCase):
    def test_demo_page_and_banner(self):
        home = self.client.get("/")
        self.assertContains(home, "What is limited?")
        page = self.client.get("/demo/")
        self.assertContains(page, "E-mails are not sent.")
        self.assertContains(page, "khadamni2026")

    @override_settings(KHADAMNI={**settings.KHADAMNI, "SHOW_DEMO_CODES": False})
    def test_no_banner_outside_demo_mode(self):
        self.assertNotContains(self.client.get("/"), "What is limited?")


class RememberMe(Base):
    def sign_in(self, remember):
        data = {"identifier": "c@t.tn", "password": "pw-123456!"}
        if remember:
            data["remember"] = "on"
        return self.client.post(reverse("accounts:login"), data)

    def test_remember_me_keeps_the_cookie_for_30_days(self):
        r = self.sign_in(remember=True)
        cookie = r.cookies[settings.SESSION_COOKIE_NAME]
        self.assertEqual(int(cookie["max-age"]), 30 * 24 * 3600)
        self.assertEqual(self.client.get(reverse("accounts:profile")).status_code, 200)

    def test_without_remember_me_the_cookie_ends_with_the_browser(self):
        r = self.sign_in(remember=False)
        cookie = r.cookies[settings.SESSION_COOKIE_NAME]
        self.assertEqual(cookie["max-age"], "")
        self.assertEqual(self.client.get(reverse("accounts:profile")).status_code, 200)

    def test_signing_out_forgets_the_account(self):
        self.sign_in(remember=True)
        r = self.client.post(reverse("accounts:logout"))
        self.assertEqual(r.cookies[settings.SESSION_COOKIE_NAME].value, "")
        self.assertNotEqual(self.client.get(reverse("accounts:profile")).status_code, 200)


class OneSlot(Base):
    """A handyman adds a single slot on one day, at any time and of any length."""

    def setUp(self):
        super().setUp()
        self.client.force_login(self.h)
        self.day = self.slot.date  # already holds 10:00 to 12:00

    def add(self, day, start, end):
        return self.client.post(reverse("bookings:add_slot"), {"date": day, "start": start, "end": end, "week": 0})

    def test_adds_one_slot_of_any_length(self):
        r = self.add(self.day, "14:30", "15:15")
        self.assertEqual(r.status_code, 302)
        s = TimeSlot.objects.get(handyman=self.h, date=self.day, start_time=dt.time(14, 30))
        self.assertEqual(s.end_time, dt.time(15, 15))
        self.assertTrue(s.is_free())
        page = self.client.get(r.url)
        self.assertContains(page, "14:30")
        self.assertContains(page, "Slot added on")

    def test_refuses_an_overlap_and_keeps_what_was_typed(self):
        r = self.add(self.day, "11:00", "13:00")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "This overlaps your slot 10:00–12:00 on that day.")
        self.assertContains(r, 'value="13:00"')
        self.assertFalse(TimeSlot.objects.filter(handyman=self.h, start_time=dt.time(11)).exists())
        self.assertEqual(self.add(self.day, "12:00", "13:00").status_code, 302)  # touching is fine

    def test_refuses_past_times_wrong_order_and_far_dates(self):
        yesterday = timezone.localdate() - dt.timedelta(days=1)
        self.assertContains(self.add(yesterday, "09:00", "10:00"), "Pick today or a later day.")
        self.assertContains(self.add(self.day, "16:00", "15:00"), "The slot must end after it starts.")
        self.assertContains(self.add(self.day, "16:00", "16:10"), "A slot lasts at least 15 minutes.")
        far = timezone.localdate() + dt.timedelta(weeks=12)
        self.assertContains(self.add(far, "09:00", "10:00"), "You can plan up to 8 weeks ahead.")
        self.assertEqual(TimeSlot.objects.filter(handyman=self.h).count(), 1)

    def test_only_handymen_can_add_slots(self):
        self.client.force_login(self.c)
        self.add(self.day, "14:00", "15:00")
        self.assertFalse(TimeSlot.objects.filter(start_time=dt.time(14)).exists())

    def test_day_link_prefills_the_form(self):
        r = self.client.get(reverse("bookings:availability") + f"?day={self.day:%Y-%m-%d}")
        self.assertContains(r, f'value="{self.day:%Y-%m-%d}"')
        self.assertContains(r, "+ Add a slot")

    def test_working_hours_skip_slots_added_by_hand(self):
        self.add(self.day, "08:30", "09:30")
        self.client.post(reverse("bookings:add_slots"), {
            "date_from": self.day, "date_to": self.day, "weekdays": [self.day.weekday()],
            "start": "08:00", "end": "14:00", "length": 2})
        times = list(TimeSlot.objects.filter(handyman=self.h, date=self.day).values_list("start_time", "end_time"))
        self.assertEqual(times, [(dt.time(8, 30), dt.time(9, 30)), (dt.time(10), dt.time(12)), (dt.time(12), dt.time(14))])


class StaleForms(Base):
    """A form loaded before signing in or out (old tab, Back button) reloads with a message, not a bare 403."""

    def token(self, c, url):
        import re
        return re.search(rb'name="csrfmiddlewaretoken" value="([^"]+)"', c.get(url).content).group(1).decode()

    def sign_in(self, c, token, email="h@t.tn", **extra):
        return c.post(reverse("accounts:login"), {"csrfmiddlewaretoken": token, "identifier": email,
                                                    "password": "pw-123456!"}, **extra)

    def test_sign_in_pages_are_not_kept_by_the_browser(self):
        for name in ("accounts:login", "accounts:sign_up", "accounts:password_reset"):
            self.assertIn("no-store", self.client.get(reverse(name))["Cache-Control"])

    def test_sign_in_from_an_old_tab_reloads_the_page(self):
        c = Client(enforce_csrf_checks=True)
        page = reverse("accounts:login") + "?next=/bookings/"
        old_tab = self.token(c, page)
        self.assertEqual(self.sign_in(c, self.token(c, page), "c@t.tn").status_code, 302)  # other tab
        c.post(reverse("accounts:logout"), {"csrfmiddlewaretoken": self.token(c, "/")})
        r = self.sign_in(c, old_tab, HTTP_REFERER="http://testserver" + page)
        self.assertRedirects(r, page, fetch_redirect_response=False)
        r = c.get(page)
        self.assertContains(r, "This page was out of date")
        self.assertEqual(self.sign_in(c, self.token(c, page)).status_code, 302)  # the reloaded page works

    def test_without_the_cookie_the_message_mentions_cookies(self):
        c = Client(enforce_csrf_checks=True)
        r = c.post(reverse("accounts:login"), {"identifier": "h@t.tn", "password": "x"},
                   HTTP_REFERER="https://evil.example/")
        self.assertRedirects(r, "/", fetch_redirect_response=False)  # never sent to another site
        self.assertContains(c.get("/"), "security cookie")


class Languages(Base):
    """English / French switch: cookie for visitors, saved on the account, notifications per reader."""

    def switch(self, client, lang, next_url="/"):
        return client.post(reverse("core:set_language"), {"language": lang, "next": next_url})

    def test_visitor_switches_to_french_and_back(self):
        r = self.switch(self.client, "fr", reverse("listings:search"))
        self.assertRedirects(r, reverse("listings:search"))
        self.assertEqual(self.client.cookies[settings.LANGUAGE_COOKIE_NAME].value, "fr")
        page = self.client.get(reverse("listings:search")).content.decode()
        self.assertIn('<html lang="fr">', page)
        self.assertIn("Trouver un artisan", page)
        self.assertIn("Plombier", page)  # trade names follow the language
        self.switch(self.client, "en-gb")
        self.assertIn("Find a handyman", self.client.get(reverse("listings:search")).content.decode())

    def test_browser_language_is_the_default(self):
        page = Client(HTTP_ACCEPT_LANGUAGE="fr-FR,fr;q=0.9").get("/").content.decode()
        self.assertIn("Réservez un artisan qualifié", page)
        self.assertIn("Book a qualified handyman", Client(HTTP_ACCEPT_LANGUAGE="en-US").get("/").content.decode())

    def test_choice_is_saved_on_the_account(self):
        self.client.force_login(self.c)
        self.switch(self.client, "fr")
        self.c.refresh_from_db()
        self.assertEqual(self.c.language, "fr")
        other_device = Client()  # no language cookie, English browser: the account wins
        other_device.force_login(self.c)
        self.assertIn("Mes réservations", other_device.get(reverse("bookings:list")).content.decode())

    def test_unknown_language_and_outside_next_are_ignored(self):
        r = self.switch(self.client, "de", "https://evil.example/")
        self.assertRedirects(r, "/", fetch_redirect_response=False)
        self.assertNotIn(settings.LANGUAGE_COOKIE_NAME, r.cookies)

    def test_notifications_follow_each_readers_language(self):
        from django.core import mail
        from django.utils import translation

        self.c.language = "fr"
        self.c.save(update_fields=["language"])
        self.book()
        b = Booking.objects.get()
        BookingManager.accept_booking(self.h, b)
        n = Notification.objects.get(user=self.c, type="booking_accepted", channel="push")
        with translation.override("fr"):
            self.assertTrue(n.text.startswith("Hedi H. a accepté votre réservation du"))
        with translation.override("en-gb"):
            self.assertTrue(n.text.startswith("Hedi H. accepted your booking for"))
        # the e-mail copy went out in the client's language, the handyman's in English
        to_client = [m for m in mail.outbox if m.to == ["c@t.tn"]][-1]
        self.assertIn("Réservation acceptée", to_client.subject)
        self.assertIn("a accepté votre réservation", to_client.body)
        to_handyman = [m for m in mail.outbox if m.to == ["h@t.tn"]][-1]
        self.assertIn("New booking request", to_handyman.subject)

    def test_french_trade_names_are_searchable(self):
        self.switch(self.client, "fr")
        page = self.client.get(reverse("listings:search"), {"q": "plomb"}).content.decode()
        self.assertIn("Leaks", page)

    def test_every_marked_string_has_a_french_translation(self):
        from django.utils import translation

        with translation.override("fr"):
            self.assertEqual(translation.gettext("Sign in"), "Se connecter")
            self.assertEqual(translation.ngettext("%(n)d review", "%(n)d reviews", 2) % {"n": 2}, "2 avis")
            self.assertEqual(translation.pgettext("trade", "Rejected"), "Rejeté")
        po = (settings.BASE_DIR / "locale" / "fr" / "LC_MESSAGES" / "django.po").read_text()
        self.assertNotIn('msgstr ""\n\n', po.split("\n\n", 1)[1])  # no empty translation after the header
