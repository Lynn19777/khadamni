# Khadamni: handyman booking platform (Django prototype)

Khadamni helps clients find a qualified handyman in Tunisia, book a free slot in his calendar,
chat with him, and review the job. Handymen publish listings, manage one availability calendar
and get each trade verified. Administrators run a separate web back-office.

This prototype implements the conception documents of the project: the use case diagram,
the level 1 DFD, the class diagram and the two sequence diagrams.

**Author:** Ahmed BelHassan, ESSTHS (École Supérieure des Sciences et de la Technologie de Hammam Sousse),
mini-project for the course *Conception de systèmes informatiques*, academic year 2026–2027.

**Live demo:** <https://khadamni-7ikr.onrender.com>. It runs in **demo mode**: see the list below.

**English or French:** the EN / FR switch at the top of every page (and in the back-office menu) changes the
language of the whole app. A visitor first gets the language of the browser; the choice is then kept in a
cookie, and on the account once signed in, so it follows the user to other devices.

## Help for users: the FAQ

The **FAQ** button in the nav bar (beside the language switch on phones) opens `/faq/`: 27 questions in
four groups (getting started, booking a handyman, offering your services, account and safety), in English
and French. The time limits it quotes (48 h to answer, 24 h reminder…) are read from the settings, so the
answers stay true if a rule changes.

## Demo mode: what does not work

The site runs in demo mode (`KHADAMNI_DEMO_MODE=1`, the default). A banner on every page says so
and links to the page `/demo/`, which lists the same limits:

- **E-mails are not sent.** Activation codes, password-reset links and e-mail notifications are not
  delivered: the code or the link appears on the page instead (and the e-mail is printed in the terminal).
- **SMS are not sent.** An activation code asked for by SMS also appears on screen.
- **No notifications on the phone.** Notifications are only kept on the site, under the bell icon.
- **No online payment.** As in the project concept, the client pays the handyman directly; the site
  only records the final price.
- **Timed rules run when the site is used.** The 48-hour expiry of requests, the cancellation of
  unanswered changes and the 24-hour reminders are applied at the next visit, not at the exact minute
  (in production, schedule `python manage.py run_scheduled_tasks` every few minutes).
- **On Render's free plan:** uploaded pictures and documents are deleted when the server restarts (the
  demo pictures come back by themselves), test data can be reset, and the first visit after 15 minutes
  without visitors takes about a minute.

Everything else works: sign-up and sign-in, search and filters, listings, the availability calendar,
bookings with the 48-hour rule, changed terms, chat, reviews and replies, reports, trade verification
and the whole back-office. Once a real e-mail and SMS gateway is connected, set `KHADAMNI_DEMO_MODE=0`
to hide the banner and the on-screen codes.

---

## 1. Run it on your computer (Windows)

You need **Python 3.10 or newer** (python.org, tick “Add python.exe to PATH”).

The quickest way: double-click **`run_demo.bat`**. It creates a virtual environment, installs the
dependencies, builds the database, loads the demo data and opens the site at
<http://127.0.0.1:8000/>.

Or by hand, in a terminal opened in this folder:

```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

On macOS / Linux use `source .venv/bin/activate` instead of `.venv\Scripts\activate`.
Locally the app uses SQLite (`db.sqlite3`); nothing else to install.

## 1 bis. Deploy it on Render

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/Lynn19777/khadamni)

The repository is ready for [Render](https://render.com): `render.yaml` describes a free web
service and a free PostgreSQL database, and `build.sh` installs the dependencies, collects the
static files, applies the migrations and loads the demo data the first time.

1. Sign in to Render with your GitHub account.
2. Click the button above, or in the dashboard choose **New → Blueprint** and pick this repository.
3. Confirm. The first build takes a few minutes; the site is then at `https://khadamni-xxxx.onrender.com`.

| Variable | Set by | Purpose |
|---|---|---|
| `DATABASE_URL` | the blueprint (database) | PostgreSQL connection |
| `SECRET_KEY` | the blueprint (random) | Django secret key |
| `KHADAMNI_DEBUG` | `0` | production mode |
| `KHADAMNI_DEMO_MODE` | `1` | shows activation codes and reset links on screen, since no real e-mail or SMS is sent |
| `KHADAMNI_RESEED` | `0` | set to `1` and redeploy to start again from fresh demo data, then set back to `0` |
| `KHADAMNI_MEDIA_ROOT`, `KHADAMNI_PRIVATE_MEDIA_ROOT` | optional | where uploaded files go (a persistent disk path) |

What the **free plan** means for this app:

- The service sleeps after 15 minutes without visits; the next visit takes about a minute.
- Its disk is wiped at every deploy, restart or sleep: pictures uploaded by users disappear
  (the demo pictures are put back automatically). For lasting uploads, use a paid instance with a
  persistent disk and point `KHADAMNI_MEDIA_ROOT` / `KHADAMNI_PRIVATE_MEDIA_ROOT` at it.
- The free PostgreSQL database expires 30 days after it is created.

The demo dates (pending requests, appointments) are relative to the day the data was loaded:
before a presentation, set `KHADAMNI_RESEED=1`, click **Manual Deploy**, then set it back to `0`.

> **Before a demo or a presentation**, reload fresh data with
> `python manage.py seed_demo --reset`. The demo dates are relative to the day you load them
> (pending requests expire after 48 hours, like in the real rules).

## 2. Demo accounts

Every demo account uses the password **`khadamni2026`**.

| Role | E-mail | What to try |
|---|---|---|
| Administrator | `admin@khadamni.tn` | Back-office: statistics, verification requests, reports, accounts, trades |
| Handyman | `mohamed.bensalah@demo.tn` | My workshop: listings, requests & jobs, availability, trades, reviews |
| Handyman | `walid.mansouri@demo.tn` | A listing whose terms changed (a booking is on hold) |
| Client | `amira.khelifi@demo.tn` | Bookings, chat, a completed job to review |
| Client | `omar.zouari@demo.tn` | A booking waiting for him to accept new terms |

You can also sign in with the phone number of an account. New accounts get a 6-digit
activation code; in demo mode the code is shown on the activation page (and printed in the
terminal), because no real e-mail or SMS is sent.

## 3. What each actor can do

**Visitor**: browse and search listings (trade, governorate, city, price range, rating,
verified only), view a listing and the handyman's public profile with reviews. Booking,
contacting, reviewing or reporting asks him to sign in.

**Client**: everything a visitor does, plus: sign up with an activation code, book a listing
(choose a free slot, address, problem, photos), cancel with a reason, accept or refuse changed
terms, chat with handymen (text and pictures), review a completed job (1–5 stars, once),
report a listing, a user, a message or a review, edit the profile, reset the password, delete
the account.

**Handyman**: everything a client does (but never on his own listings), plus: declare trades
with years of experience, request a verification with proofs (diploma, licence, portfolio),
manage listings (draft / published / unpublished, 1–10 pictures, trade fixed after creation),
manage one availability calendar (working hours over a period, or one slot on a single day at
any time and length; slots never overlap), accept or refuse requests within 48 h, start and
complete a job with the final price, reply once to each review.

**Administrator** (`/backoffice/`): statistics, process verification requests (approve, or
reject with a reason), process reports, suspend or ban accounts, remove listings and reviews,
manage trades (add, rename, deactivate). Every action is written to the actions log.

**Everyone** can use the app in English or French (EN / FR switch). Notifications, e-mails and SMS reach each
user in their own language, so a French-speaking client and an English-speaking handyman can deal with each
other. What people write themselves (listings, messages, reviews) stays in the language they wrote it in.

## 4. Business rules that are enforced

- E-mail and phone number are unique; an account is inactive until its code is entered.
- "Remember me" on the sign-in page keeps the user signed in on that device for 30 days; without it
  the sign-in ends when the browser closes. Signing out always ends it.
- A booking is *pending* and holds its slot; without an answer in 48 h it *expires* and the slot is freed.
- A slot can only have one active booking; a handyman can't be booked twice at the same time.
- Each booking keeps a copy of the listing's terms (`ListingDescription`).
- Changing the description, prices, pricing unit or service area puts pending/accepted bookings
  *on hold*: the client must accept the new terms within 48 h (and at least 24 h before the
  appointment), otherwise the booking is cancelled. Changing the title or pictures only notifies.
- A listing with active bookings can't be deleted.
- Unverified listings show an “Unverified” label and are hidden by the “verified only” filter.
- Proof documents are only visible to their handyman and to administrators.
- A suspended or banned user can't sign in, his listings are hidden and his active bookings are cancelled.
- Reminders are sent 24 h before each appointment.

The timed rules run from `python manage.py run_scheduled_tasks` (put it in a scheduled task /
cron every 15 minutes in production). The prototype also runs them at most once a minute while
the site is used.

## 5. From the diagrams to the code

| Conception | Code |
|---|---|
| Class `User` (abstract), `Client`, `Handyman`, `Administrator` | `accounts.models.User` (one table with a role) + `HandymanProfile` |
| `Trade`, `Qualification` (association class), `VerificationRequest`, `ProofDocument` | `trades/models.py` |
| `Listing`, `Photo` | `listings/models.py` |
| `TimeSlot`, `Booking`, `ListingDescription` | `bookings/models.py` |
| `Conversation`, `Message` | `messaging/models.py` |
| `Review` | `reviews/models.py` |
| `Report`, `AdminAction` | `moderation/models.py` |
| `Notification` | `notifications/models.py` |
| «control» *Booking manager* (sequence diagrams) | `bookings/services.py` → `BookingManager` |
| «control» *Chat manager* | `messaging/services.py` → `ChatManager` |
| «interface» objects | the Django views and templates |
| DFD data stores D1–D10 | the database tables (`user`, `trade`, `qualification`, `verification_request`, `listing`, `time_slot`, `booking`, `message`, `review`, `report`) |

Method names follow the class diagram (`accept_booking()`, `hold_for_change()`,
`confirm_change()`, `is_free()`, `add_reply()`, `approve()`, `reject()`, …).

## 6. Project layout

```
khadamni/        settings and URLs
core/            home page, shared helpers, demo data (seed_demo), scheduled tasks, tests
accounts/        sign-up, activation, sign-in, profile, public handyman profile
trades/          trades, declared trades, verification requests and private proofs
listings/        search, listing pages, listing management
bookings/        booking, work order, answers, cancellation, availability calendar
messaging/       conversations and messages
reviews/         reviews and replies
moderation/      reports and the administrators' actions log
notifications/   in-app, e-mail and SMS notifications
backoffice/      the administrators' web back-office
templates/       HTML templates      static/   CSS, fonts, icons, script
locale/fr/       French translation of the interface (django.po, compiled into django.mo)
```

## 7. Tests

```bat
python manage.py test core
```

45 tests cover the main rules and the main screens (activation, unique e-mail/phone, 48 h expiry, reminders, slot holding, the FAQ page,
single slots without overlaps, changed terms, one review per booking, private proofs, suspension, Remember me,
out-of-date forms, photo uploads, the English / French switch and notifications in each reader's language…).

## 8. Technical notes

- Django 5.2; SQLite locally, PostgreSQL on Render (read from `DATABASE_URL`).
- Sign-in pages are never cached, and a form sent with an out-of-date security token (CSRF), from an old tab
  or after the Back button, reloads with a message instead of Django's 403 page (`core.views.csrf_failure`).
- In production: Gunicorn serves the app with 2 workers of 4 threads (`gunicorn.conf.py`, read by Gunicorn
  itself), WhiteNoise the static files (compressed, cache-busting names, cached for a year).
- No CSS framework: the interface is a hand-written stylesheet, the icons and illustrations are
  hand-drawn SVG. Fonts (Bitter, Source Sans 3, Anonymous Pro, under the SIL Open Font License) are bundled
  as WOFF2 files cut down to the Latin characters the site uses (240 KB instead of 2 MB).
- Sign-ins are kept in a signed cookie (Django's `signed_cookies` session engine), so they survive a
  restart of the server; nothing about the session is stored in the database.
- E-mails are printed in the terminal and SMS are written to the log (simulated gateway).
- Languages: Django's translation system (`gettext`), with `LocaleMiddleware` for the browser's language and
  `accounts.middleware.UserLanguageMiddleware` for the language saved on the account. Every visible text is
  marked in the templates (`{% translate %}`) and the code (`gettext`). Notifications are stored as the English
  text with its values (`Notification.params`) and translated when they are shown, so switching language
  also switches past notifications. Trade names are stored in English and shown with `Trade.display_name`.
  The compiled `locale/fr/LC_MESSAGES/django.mo` is in the repository, so Render needs no extra build step.
  After changing a text: `python manage.py makemessages -l fr`, translate it in `django.po`, then
  `python manage.py compilemessages` (both need GNU gettext installed).
- Performance: list pages load their related rows in the same query (no query per row); the free slots of a
  listing, the inbox (last message and unread count) and the tab counts each take a single query, and opening
  a chat marks its messages as read with one update. No page runs more queries when there is more data
  (checked on a database ten times the demo size), and long lists are split into pages.
- Pictures: every uploaded photo is re-encoded once (turned upright, EXIF and GPS data removed, at most 1600 px),
  so a 4 MB phone photo is stored as about 200 KB, and a file that is not really a picture is refused. Listing
  photos also get a 640 px copy (`*.thumb.jpg`, see `core/images.py`) for the cards. Uploaded pictures are sent
  with a one-week cache header.
- Scheduled rules: each run locks the bookings it handles and skips those another run is handling, so two
  workers, or the cron job and the once-a-minute check, never send the same notification twice. The tables they
  read are indexed (`booking_status_deadline`, `notification_unread`, `report_status_created`).
- The demo pictures are illustrations generated for the prototype, not real photos.
