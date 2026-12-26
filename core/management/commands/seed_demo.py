"""
Fills the database with a realistic demo: trades, an administrator, handymen with
listings and calendars, clients, bookings in every status, chats, reviews and reports.

    python manage.py seed_demo          # on an empty database
    python manage.py seed_demo --reset  # wipes the data first
"""
import datetime as dt
import random
import shutil
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext_noop as noop

from accounts.models import HandymanProfile, User
from core.images import make_thumb, thumb_name
from bookings.models import Booking, BookingPhoto, ListingDescription, TimeSlot
from listings.models import Listing, Photo
from messaging.models import Conversation, Message
from moderation.models import AdminAction, Report
from notifications.models import Notification
from reviews.models import Review
from trades.models import ProofDocument, Qualification, Trade, VerificationRequest

ASSETS = Path(__file__).resolve().parents[2] / "demo_assets"
PASSWORD = "khadamni2026"

# Stored in English; Trade.display_name shows them in the page's language (gettext_noop marks them for that)
TRADES = [
    (noop("Carpenter"), "carpenter"), (noop("Electrician"), "electrician"), (noop("Mechanic"), "mechanic"),
    (noop("Welder"), "welder"), (noop("Ironworker"), "ironworker"), (noop("Interior decorator"), "decorator"),
    (noop("Plumber"), "plumber"), (noop("House painter"), "painter"), (noop("Glazier"), "glazier"),
    (noop("Tile installer"), "tiler"), (noop("Builder"), "builder"), (noop("HVAC technician"), "hvac"),
    (noop("Locksmith"), "locksmith"),
]

HANDYMEN = [
    # first, last, email, phone, governorate, city, bio, [(trade, years, status)]
    ("Mohamed", "Ben Salah", "mohamed.bensalah@demo.tn", "22145870", "Tunis", "La Marsa",
     "Plumber for 14 years, mostly in La Marsa, Carthage and Gammarth. Leaks, water heaters, bathroom renovations. "
     "I always bring the common spare parts so most jobs are finished in one visit.",
     [("Plumber", 14, "verified"), ("Tile installer", 6, "unverified")]),
    ("Karim", "Trabelsi", "karim.trabelsi@demo.tn", "23561204", "Ariana", "La Soukra",
     "Licensed electrician. Panels, rewiring of old flats, lighting and electric water heaters. Clean work, "
     "I explain what I do before I do it.",
     [("Electrician", 11, "verified")]),
    ("Hichem", "Jaziri", "hichem.jaziri@demo.tn", "24890317", "Sousse", "Hammam Sousse",
     "Carpenter in my own workshop in Hammam Sousse: made-to-measure wardrobes, kitchen fronts, doors and repairs.",
     [("Carpenter", 18, "verified")]),
    ("Sami", "Gharbi", "sami.gharbi@demo.tn", "25118743", "Ben Arous", "El Mourouj",
     "House painter. Interior walls, ceilings, damp-proofing and decorative finishes. I protect furniture and floors.",
     [("House painter", 9, "unverified")]),
    ("Walid", "Mansouri", "walid.mansouri@demo.tn", "26437095", "Sfax", "Sakiet Ezzit",
     "Air-conditioning installation and servicing, all brands. Gas refill, cleaning, moving a unit.",
     [("HVAC technician", 8, "pending")]),
    ("Anis", "Bouazizi", "anis.bouazizi@demo.tn", "27304618", "Nabeul", "Hammamet",
     "Builder and tiler. Small masonry work, terraces, floor and wall tiles.",
     [("Builder", 15, "unverified"), ("Tile installer", 12, "rejected")]),
    ("Yassine", "Chaabane", "yassine.chaabane@demo.tn", "28795432", "Tunis", "El Menzah",
     "Locksmith, 24/7 for lock-outs in Tunis. Lock changes, armoured doors, and glass replacement.",
     [("Locksmith", 10, "pending"), ("Glazier", 4, "unverified")]),
    ("Leila", "Ferchichi", "leila.ferchichi@demo.tn", "29651280", "Tunis", "Lac 2",
     "Interior decorator. I help you choose colours, light and furniture, and I follow the works with your craftsmen.",
     [("Interior decorator", 7, "pending")]),
    ("Nabil", "Hamdi", "nabil.hamdi@demo.tn", "50213478", "Monastir", "Ksar Hellal",
     "Welder and ironworker: gates, window grilles, railings and repairs on site.",
     [("Welder", 20, "verified"), ("Ironworker", 20, "verified")]),
]

CLIENTS = [
    ("Amira", "Khelifi", "amira.khelifi@demo.tn", "52184736", "Tunis", "Le Bardo"),
    ("Sarra", "Ben Amor", "sarra.benamor@demo.tn", "53297148", "Ariana", "Ariana"),
    ("Youssef", "Dridi", "youssef.dridi@demo.tn", "54830219", "Sousse", "Sousse"),
    ("Ines", "Gharsallah", "ines.gharsallah@demo.tn", "55642907", "Tunis", "La Marsa"),
    ("Omar", "Zouari", "omar.zouari@demo.tn", "56071384", "Sfax", "Sfax"),
    ("Rania", "Jebali", "rania.jebali@demo.tn", "58914263", "Ben Arous", "Ezzahra"),
]

LISTINGS = [
    # handyman email, trade, title, description, gov, city, radius, min, max, unit, icon, status
    ("mohamed.bensalah@demo.tn", "Plumber", "Leak repair and tap replacement",
     "Leaking taps, siphons, toilet flush, pipe joints under the sink.\n\n"
     "Included: diagnosis, labour and small joints. Taps and big parts are paid separately "
     "(I can bring them or you buy them).\nUsually done in one hour.",
     "Tunis", "La Marsa", 12, 40, 90, "per_job", "plumber", "published"),
    ("mohamed.bensalah@demo.tn", "Plumber", "Electric water heater: install or replace",
     "Removal of the old heater, installation of the new one (50 to 100 L), safety valve and connection.\n"
     "I check the pressure and the electrical safety before leaving.",
     "Tunis", "Carthage", 15, 80, 140, "per_job", "plumber", "published"),
    ("mohamed.bensalah@demo.tn", "Tile installer", "Bathroom wall and floor tiling",
     "Removal of old tiles, levelling, laying of new tiles and grout. Price per square metre, materials not included.",
     "Tunis", "La Marsa", 10, 25, 40, "per_m2", "tiler", "published"),
    ("karim.trabelsi@demo.tn", "Electrician", "Fault finding and repair",
     "No power in a room, breaker that keeps tripping, sockets that don't work.\n"
     "I find the fault, repair it and check the whole circuit. Hourly rate, travel included in Ariana.",
     "Ariana", "La Soukra", 15, 35, 45, "per_hour", "electrician", "published"),
    ("karim.trabelsi@demo.tn", "Electrician", "New electrical panel with differential breakers",
     "Replacement of an old fuse board by a modern panel with 30 mA differential protection and labelled circuits. "
     "Panel and breakers included in the price range.",
     "Ariana", "Ariana", 20, 450, 900, "per_job", "electrician", "published"),
    ("hichem.jaziri@demo.tn", "Carpenter", "Made-to-measure wardrobes and kitchen fronts",
     "Design, making in the workshop and fitting. Wood or MDF, choice of finishes.\n"
     "I come to measure first; the final price depends on the size and the materials.",
     "Sousse", "Hammam Sousse", 30, 600, 2500, "per_job", "carpenter", "published"),
    ("hichem.jaziri@demo.tn", "Carpenter", "Door repair: hinges, locks, planing",
     "Doors that rub, don't close or have a broken hinge. Repair on site in most cases.",
     "Sousse", "Sousse", 20, 30, 80, "per_job", "carpenter", "published"),
    ("sami.gharbi@demo.tn", "House painter", "Interior painting, walls and ceilings",
     "Preparation (filling, sanding), primer and two coats. Furniture and floors protected.\n"
     "Price per square metre, paint included in the upper range.",
     "Ben Arous", "El Mourouj", 20, 8, 14, "per_m2", "painter", "published"),
    ("walid.mansouri@demo.tn", "HVAC technician", "Air conditioner servicing and gas refill",
     "Full cleaning of the indoor and outdoor units, filter check, gas pressure test and refill if needed.",
     "Sfax", "Sakiet Ezzit", 25, 60, 120, "per_job", "hvac", "published"),
    ("walid.mansouri@demo.tn", "HVAC technician", "Installation of a split air conditioner",
     "Installation of a split unit up to 18 000 BTU, piping up to 3 m, drain and first start-up.",
     "Sfax", "Sfax", 30, 150, 250, "per_job", "hvac", "published"),
    ("anis.bouazizi@demo.tn", "Builder", "Small masonry: walls, plaster, terraces",
     "Building or repairing small walls, plastering, terrace slopes and waterproofing. Quote after a visit.",
     "Nabeul", "Hammamet", 25, 120, 600, "per_job", "builder", "published"),
    ("anis.bouazizi@demo.tn", "Tile installer", "Terrace and floor tiling",
     "Laying of floor tiles indoors and outdoors. Price per m², tiles not included.",
     "Nabeul", "Nabeul", 25, 18, 30, "per_m2", "tiler", "draft"),
    ("yassine.chaabane@demo.tn", "Locksmith", "Door opening and lock change, day and night",
     "Locked out? I open without damage whenever possible, and change the lock cylinder on the spot.",
     "Tunis", "El Menzah", 15, 50, 150, "per_job", "locksmith", "published"),
    ("yassine.chaabane@demo.tn", "Glazier", "Broken window glass replacement",
     "Measuring, cutting and fitting of simple or double glazing. Price per m² of glass.",
     "Tunis", "Tunis", 15, 70, 160, "per_m2", "glazier", "published"),
    ("leila.ferchichi@demo.tn", "Interior decorator", "Decoration advice for your living room",
     "A visit of two hours, a mood board with colours, lighting and furniture, and a shopping list. "
     "Follow-up of the works on request.",
     "Tunis", "Lac 2", 20, 40, 60, "per_hour", "decorator", "published"),
    ("nabil.hamdi@demo.tn", "Ironworker", "Gates, window grilles and railings",
     "Made-to-measure wrought-iron work, painted with anti-rust. Measuring visit included.",
     "Monastir", "Ksar Hellal", 30, 300, 1800, "per_job", "ironworker", "published"),
    ("nabil.hamdi@demo.tn", "Welder", "Welding repairs on site",
     "Broken gate, cracked railing, metal furniture. I come with a portable welding station.",
     "Monastir", "Monastir", 30, 40, 60, "per_hour", "welder", "published"),
]

REVIEWS = [
    (5, "Came on time, found the leak under the sink in ten minutes and replaced the joint. Very clean work.",
     "Thank you Madame Khelifi, don't hesitate if the old tap gives you trouble again."),
    (4, "Good job on the water heater. He arrived 30 minutes late but warned me by message.", ""),
    (5, "Explained everything about the panel before starting. Labelled every breaker. I recommend.",
     "Thank you! Remember to test the differential breaker once a month with the T button."),
    (5, "Beautiful wardrobe, exactly the size of the alcove. The fitting took one morning.", ""),
    (3, "The painting is fine, but some paint stains were left on the skirting boards.",
     "Sorry about that, I'll come back on Saturday to clean them, as agreed."),
    (5, "Saved my evening: door opened without damage and lock changed in 20 minutes.", ""),
    (4, "Solid gate, well painted. A few days later than planned.", ""),
]


def ensure_demo_media():
    """Copies the demo pictures to fixed paths (media/demo/, private_media/demo/).

    Fixed paths mean the pictures can be put back after a redeploy on a host whose disk is
    wiped (Render's free plan) without touching the database.
    """
    for root, public in ((settings.MEDIA_ROOT, True), (settings.PRIVATE_MEDIA_ROOT, False)):
        target = Path(root) / "demo"
        target.mkdir(parents=True, exist_ok=True)
        for f in ASSETS.glob("*.jpg"):
            if public and f.name.startswith("proof_"):
                continue  # proof documents never go to the public folder
            if not (target / f.name).exists():
                shutil.copyfile(f, target / f.name)
            if public and not default_storage.exists(thumb_name(f"demo/{f.name}")):
                make_thumb(f"demo/{f.name}")


def img(name):
    """Name of a demo picture, already copied by ensure_demo_media()."""
    return f"demo/{name}"


class Command(BaseCommand):
    help = "Loads a realistic demo dataset into the database."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Delete the existing data first.")

    @transaction.atomic
    def handle(self, *args, **opts):
        random.seed(2026)
        if opts["reset"]:
            for model in (Notification, AdminAction, Report, Review, Message, Conversation, BookingPhoto,
                          ListingDescription, Booking, TimeSlot, Photo, Listing, ProofDocument,
                          VerificationRequest, Qualification, HandymanProfile, User, Trade):
                model.objects.all().delete()
            for folder in (settings.MEDIA_ROOT, settings.PRIVATE_MEDIA_ROOT):
                shutil.rmtree(folder, ignore_errors=True)
        ensure_demo_media()
        if User.objects.exists():
            self.stdout.write(self.style.WARNING(
                "The database already has data: demo pictures restored, nothing else changed. "
                "Use --reset to start again."))
            return

        now = timezone.now()
        today = timezone.localdate()
        trades = {name: Trade.objects.create(name=name, icon=icon) for name, icon in TRADES}

        admin = User.objects.create_superuser("admin@khadamni.tn", "71000000", PASSWORD,
                                              first_name="Nour", last_name="Saidi", created_at=now - dt.timedelta(days=200))
        users = {}
        for i, (fn, ln, email, phone, gov, city, bio, quals) in enumerate(HANDYMEN):
            u = User.objects.create_user(email, phone, PASSWORD, first_name=fn, last_name=ln, governorate=gov,
                                         city=city, role=User.Role.HANDYMAN, status=User.Status.ACTIVE,
                                         created_at=now - dt.timedelta(days=180 - i * 9))
            HandymanProfile.objects.create(user=u, bio=bio)
            users[email] = u
            for tname, years, status in quals:
                q = Qualification.objects.create(handyman=u, trade=trades[tname], years_of_experience=years,
                                                 verification_status=status)
                self._verification_history(q, status, admin, now, i)
        for i, (fn, ln, email, phone, gov, city) in enumerate(CLIENTS):
            users[email] = User.objects.create_user(email, phone, PASSWORD, first_name=fn, last_name=ln,
                                                    governorate=gov, city=city, status=User.Status.ACTIVE,
                                                    created_at=now - dt.timedelta(days=120 - i * 11))
        # one account still waiting for its activation code, one suspended account
        User.objects.create_user("new.client@demo.tn", "59000111", PASSWORD, first_name="Hela", last_name="Mabrouk",
                                 governorate="Tunis", city="Tunis", created_at=now - dt.timedelta(hours=3))
        suspended = User.objects.create_user("spam.account@demo.tn", "59000222", PASSWORD, first_name="Fake",
                                             last_name="Offers", governorate="Tunis", city="Tunis",
                                             status=User.Status.SUSPENDED, created_at=now - dt.timedelta(days=12))

        listings = []
        for k, (email, tname, title, desc, gov, city, radius, lo, hi, unit, icon, status) in enumerate(LISTINGS):
            l = Listing.objects.create(handyman=users[email], trade=trades[tname], title=title, description=desc,
                                       governorate=gov, city=city, radius_km=radius, min_price=Decimal(lo),
                                       max_price=Decimal(hi), pricing_unit=unit, status=status,
                                       created_at=now - dt.timedelta(days=90 - k * 4))
            order = [0, 1, 2]
            random.shuffle(order)
            for pos, v in enumerate(order[: random.choice([2, 3, 3])]):
                Photo.objects.create(listing=l, image=img(f"{icon}_{v}.jpg"), position=pos)
            listings.append(l)

        # calendars: weekdays 8:00–17:00 (2-hour slots) for the next three weeks
        for u in [u for u in users.values() if u.is_handyman]:
            for d in range(0, 22):
                day = today + dt.timedelta(days=d)
                if day.weekday() == 6:
                    continue
                for h in (8, 10, 13, 15):
                    if day.weekday() == 5 and h >= 13:
                        continue
                    TimeSlot.objects.get_or_create(handyman=u, date=day, start_time=dt.time(h, 0),
                                                   defaults={"end_time": dt.time(h + 2, 0)})

        C = {c[2].split(".")[0]: users[c[2]] for c in CLIENTS}
        L = {i: l for i, l in enumerate(listings)}

        def slot_for(listing, days, hour):
            day = today + dt.timedelta(days=days)
            s, _ = TimeSlot.objects.get_or_create(handyman=listing.handyman, date=day, start_time=dt.time(hour, 0),
                                                  defaults={"end_time": dt.time(hour + 2, 0)})
            return s

        def booking(client, listing, days, hour, status, created_days_ago, problem, address, **extra):
            b = Booking.objects.create(client=client, listing=listing, time_slot=slot_for(listing, days, hour),
                                       address=address, problem_description=problem, status=status,
                                       created_at=now - dt.timedelta(days=created_days_ago, hours=random.randint(1, 8)),
                                       **extra)
            ListingDescription.objects.create(booking=b, title=listing.title, description=listing.description,
                                              min_price=listing.min_price, max_price=listing.max_price,
                                              pricing_unit=listing.pricing_unit, service_area=listing.service_area,
                                              taken_at=b.created_at)
            return b

        # completed jobs with reviews (past dates)
        done = [
            (C["amira"], L[0], -21, 10, "Water is dripping under the kitchen sink, the cupboard is wet.", "12 rue de Marseille, Le Bardo", 60),
            (C["ines"], L[1], -15, 8, "The water heater stopped heating. It is 9 years old.", "5 rue Ibn Khaldoun, La Marsa", 120),
            (C["sarra"], L[4], -18, 13, "Old fuse board, I want a modern panel before moving in.", "Résidence Yasmine, bloc B, Ariana", 780),
            (C["youssef"], L[5], -30, 8, "Wardrobe for an alcove of 2.1 m x 2.5 m, white finish.", "Avenue Hedi Chaker, Sousse", 1650),
            (C["rania"], L[7], -12, 8, "Living room and corridor, about 60 m², some cracks to fill.", "Rue des Roses, Ezzahra", 690),
            (C["amira"], L[12], -9, 15, "Locked out, keys inside. Then change the cylinder please.", "12 rue de Marseille, Le Bardo", 110),
            (C["omar"], L[15], -25, 8, "Garden gate 3 m wide with a small door, painted black.", "Route de Tunis km 4, Sfax", 1450),
        ]
        completed = []
        for (client, listing, days, hour, problem, address, price), (rating, comment, reply) in zip(done, REVIEWS):
            b = booking(client, listing, days, hour, Booking.Status.COMPLETED, abs(days) + 3, problem, address,
                        final_price=Decimal(price))
            r = Review.objects.create(booking=b, rating=rating, comment=comment,
                                      created_at=now + dt.timedelta(days=days + 1), reply=reply,
                                      replied_at=(now + dt.timedelta(days=days + 2)) if reply else None)
            completed.append((b, r))
        # an extra completed job still waiting for its review (to show the "Leave a review" button)
        booking(C["amira"], L[3], -2, 13, Booking.Status.COMPLETED, 6,
                "Two sockets in the bedroom don't work any more.", "12 rue de Marseille, Le Bardo",
                final_price=Decimal("70"))
        for u in users.values():
            if u.is_handyman:
                u.handyman_profile.refresh_rating()

        # ongoing bookings
        pend = booking(C["amira"], L[1], 3, 10, Booking.Status.PENDING, 0,
                       "Water heater makes a loud noise and the water is only lukewarm.", "12 rue de Marseille, Le Bardo",
                       response_deadline=now + dt.timedelta(hours=41))
        BookingPhoto.objects.create(booking=pend, image=img("plumber_1.jpg"))
        booking(C["sarra"], L[0], 5, 15, Booking.Status.PENDING, 1, "The bathroom tap won't stop dripping.",
                "Résidence Yasmine, bloc B, Ariana", response_deadline=now + dt.timedelta(hours=22))
        acc_today = booking(C["ines"], L[0], 0, 15, Booking.Status.ACCEPTED, 3,
                            "Toilet flush keeps running all night.", "5 rue Ibn Khaldoun, La Marsa")
        booking(C["youssef"], L[6], 4, 10, Booking.Status.ACCEPTED, 2, "Bedroom door rubs on the floor.",
                "Avenue Hedi Chaker, Sousse")
        booking(C["amira"], L[3], 6, 8, Booking.Status.ACCEPTED, 1, "Install three ceiling lights in the new kitchen.",
                "12 rue de Marseille, Le Bardo")
        inprog = booking(C["rania"], L[2], 0, 8, Booking.Status.IN_PROGRESS, 4,
                         "Re-tile the shower walls, about 9 m².", "Rue des Roses, Ezzahra")
        hold = booking(C["omar"], L[8], 7, 10, Booking.Status.AWAITING_CONFIRMATION, 2,
                       "Two units to service before the summer.", "Route de Tunis km 4, Sfax",
                       previous_status=Booking.Status.ACCEPTED, response_deadline=now + dt.timedelta(hours=37))
        # the HVAC listing was changed after the booking: the snapshot kept the old prices
        hold.terms.min_price, hold.terms.max_price = Decimal(50), Decimal(100)
        hold.terms.save()
        # closed bookings
        booking(C["sarra"], L[13], -4, 10, Booking.Status.EXPIRED, 7, "Cracked kitchen window, 60 x 90 cm.",
                "Résidence Yasmine, bloc B, Ariana")
        booking(C["youssef"], L[14], 2, 13, Booking.Status.REFUSED, 2, "Advice for a small studio, 35 m².",
                "Avenue Hedi Chaker, Sousse", cancellation_reason="Sorry, I don't work in Sousse this month.")
        booking(C["ines"], L[9], 8, 8, Booking.Status.CANCELLED, 3, "Split unit for the bedroom.",
                "5 rue Ibn Khaldoun, La Marsa", cancellation_reason="I found a unit already installed, sorry.",
                cancelled_by=C["ines"])

        # conversations
        def chat(client, listing, lines, days_ago):
            conv = Conversation.objects.create(client=client, handyman=listing.handyman, listing=listing,
                                               started_at=now - dt.timedelta(days=days_ago))
            t = conv.started_at
            for who, text in lines:
                t += dt.timedelta(minutes=random.randint(4, 90))
                Message.objects.create(conversation=conv, sender=client if who == "c" else listing.handyman,
                                       content=text, sent_at=t, is_read=True)
            return conv

        c1 = chat(C["amira"], L[1], [
            ("c", "Hello, my water heater makes a loud noise and the water is lukewarm. Is it worth repairing?"),
            ("h", "Hello Madame Khelifi. It is often limescale on the heating element. How old is it?"),
            ("c", "About 8 years. I sent a booking request for Thursday morning with a photo."),
            ("h", "I saw it, thank you. I'll confirm today. If it needs a new element I bring one, about 35 TND."),
        ], 1)
        last = Message.objects.filter(conversation=c1).last()
        last.is_read = False
        last.save()
        chat(C["ines"], L[0], [
            ("c", "Bonjour, the toilet flush keeps running. Can you come this week?"),
            ("h", "Yes, I accepted your booking for today at 15:00. It is probably the float valve."),
            ("c", "Perfect, the building code is 1407. Second floor on the right."),
            ("h", "Noted. See you at 15:00."),
        ], 3)
        chat(C["omar"], L[8], [
            ("c", "Salam, I booked a servicing for two units. Is the gas refill included?"),
            ("h", "Hello. I updated the listing: the price now includes the refill for one unit. "
                  "You'll get a message to accept the new terms."),
        ], 2)
        chat(C["rania"], L[2], [
            ("c", "The tiles are delivered, you can start tomorrow morning."),
            ("h", "Great, I'll be there at 8:00. Please empty the shower area."),
            ("c", "Done. Thank you!"),
        ], 4)
        spam_conv = Conversation.objects.create(client=suspended, handyman=users["karim.trabelsi@demo.tn"],
                                                started_at=now - dt.timedelta(days=11))
        spam = Message.objects.create(conversation=spam_conv, sender=suspended, sent_at=now - dt.timedelta(days=11),
                                      content="Earn 500 TND a day from home!!! Send your card number to get started.")

        # verification proofs shown in the back-office are created in _verification_history
        # reports
        Report.objects.create(reporter=users["karim.trabelsi@demo.tn"], target_type="message", target_id=spam.pk,
                              reason="Spam or advertising: asks for my card number.", status="closed",
                              decision="user_suspended", closed_at=now - dt.timedelta(days=10), processed_by=admin,
                              created_at=now - dt.timedelta(days=11))
        Report.objects.create(reporter=C["sarra"], target_type="listing", target_id=L[13].pk,
                              reason="Fake or misleading: the price shown is much lower than what he asked on the phone.",
                              created_at=now - dt.timedelta(days=1, hours=5))
        Report.objects.create(reporter=users["sami.gharbi@demo.tn"], target_type="review",
                              target_id=completed[4][1].pk,
                              reason="Something else: the client agreed I would come back to clean, the review is unfair.",
                              created_at=now - dt.timedelta(hours=20))
        Report.objects.create(reporter=C["youssef"], target_type="user", target_id=users["anis.bouazizi@demo.tn"].pk,
                              reason="Asks to pay outside the agreed price: wanted a deposit in cash before coming.",
                              created_at=now - dt.timedelta(hours=6))

        # notifications
        N = Notification.Type
        # Same English patterns as the app, so each reader sees them in their own language
        notes = [
            (users["mohamed.bensalah@demo.tn"], N.BOOKING_REQUEST,
             noop("New booking request from %(name)s for “%(title)s” on %(slot)s. Please answer within 48 hours."),
             {"name": "Amira K.", "title": L[1].title, "slot": str(pend.time_slot)}, pend.get_absolute_url(), 3),
            (users["mohamed.bensalah@demo.tn"], N.NEW_MESSAGE, noop("New message from %(name)s: %(text)s"),
             {"name": "Amira K.", "text": "About 8 years. I sent a booking request…"}, c1.get_absolute_url(), 2),
            (C["omar"], N.LISTING_CHANGED,
             noop("The terms of “%(title)s” changed. Your booking %(ref)s is on hold "
                  "until you accept or refuse the new terms."),
             {"title": L[8].title, "ref": hold.reference}, hold.get_absolute_url(), 5),
            (C["ines"], N.BOOKING_ACCEPTED, noop("%(name)s accepted your booking for %(slot)s."),
             {"name": "Mohamed B.", "slot": str(acc_today.time_slot)}, acc_today.get_absolute_url(), 60),
            (C["amira"], N.BOOKING_COMPLETED,
             noop("The job is completed. Final price: %(price)s TND. You can now rate %(name)s."),
             {"price": "70", "name": "Karim T."}, "/bookings/", 30),
            (users["walid.mansouri@demo.tn"], N.TERMS_ANSWER, noop("Your listing change put %(n)s booking on hold."),
             {"n": "1"}, hold.get_absolute_url(), 6),
            (C["amira"], N.NEW_MESSAGE, noop("New message from %(name)s: %(text)s"),
             {"name": "Mohamed B.", "text": "I saw it, thank you. I'll confirm today…"}, c1.get_absolute_url(), 1),
            (C["amira"], N.BOOKING_ACCEPTED, noop("%(name)s accepted your booking for the kitchen ceiling lights."),
             {"name": "Karim T."}, "/bookings/", 140),
            (C["amira"], N.REMINDER, noop("Reminder: your appointment with %(name)s is tomorrow."),
             {"name": "Karim T."}, "/bookings/", 900),
            (C["amira"], N.BOOKING_STARTED, noop("%(name)s has started the job."), {"name": "Yassine C."},
             "/bookings/", 14000),
            (users["anis.bouazizi@demo.tn"], N.VERIFICATION,
             noop("Your verification request for “%(trade)s” was rejected: %(reason)s"),
             {"trade": "Tile installer", "reason": noop("the photos don't show tiling work.")}, "/trades/mine/", 2000),
        ]
        for u, t, content, params, link, minutes in notes:
            Notification.objects.create(user=u, type=t, content=content, params=params, link=link,
                                        sent_at=now - dt.timedelta(minutes=minutes))

        for days, kind, details in [(150, "trade added", "Interior decorator"), (40, "verification approved", "Mohamed Ben Salah verified as Plumber"),
                                    (32, "verification approved", "Karim Trabelsi verified as Electrician"),
                                    (10, "account suspended", "Fake Offers (spam.account@demo.tn): spam in the chat"),
                                    (10, "report closed", "Report #1: User suspended"),
                                    (5, "verification rejected", "Anis Bouazizi, Tile installer: the photos don't show tiling work")]:
            AdminAction.objects.create(admin=admin, action_type=kind, details=details,
                                       performed_at=now - dt.timedelta(days=days))

        self.stdout.write(self.style.SUCCESS(
            f"Demo data ready: {User.objects.count()} users, {Listing.objects.count()} listings, "
            f"{Booking.objects.count()} bookings. Password for every demo account: {PASSWORD}"))
        self.stdout.write("  administrator  admin@khadamni.tn")
        self.stdout.write("  handyman       mohamed.bensalah@demo.tn")
        self.stdout.write("  client         amira.khelifi@demo.tn")

    def _verification_history(self, q, status, admin, now, i):
        proof_for = {"Plumber": 0, "Electrician": 1, "HVAC technician": 2, "Carpenter": 3, "Locksmith": 4,
                     "Interior decorator": 5}
        if status == "unverified":
            return
        vr = VerificationRequest.objects.create(qualification=q, submitted_at=now - dt.timedelta(days=50 - i * 4))
        idx = proof_for.get(q.trade.name)
        if idx is not None:
            ProofDocument.objects.create(request=vr, type="diploma" if idx != 1 and idx != 4 else "license",
                                         file=img(f"proof_{idx}.jpg"), original_name=f"certificate_{q.trade.icon}.jpg")
        ProofDocument.objects.create(request=vr, type="portfolio", file=img(f"{q.trade.icon}_2.jpg"),
                                     original_name=f"past_work_{q.trade.icon}.jpg")
        if status == "verified":
            vr.status, vr.processed_at, vr.processed_by = "approved", vr.submitted_at + dt.timedelta(days=2), admin
        elif status == "rejected":
            vr.status, vr.processed_at, vr.processed_by = "rejected", vr.submitted_at + dt.timedelta(days=3), admin
            vr.rejection_reason = "The photos don't show tiling work. Please send pictures of floors or walls you tiled."
        else:  # pending
            vr.submitted_at = now - dt.timedelta(hours=8 + i * 5)
        vr.save()
