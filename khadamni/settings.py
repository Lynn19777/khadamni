"""
Settings for the Khadamni project.

Prototype of the Khadamni handyman-booking platform.
Database: SQLite by default (db.sqlite3); MySQL or PostgreSQL work by changing DATABASES.
"""
from pathlib import Path
import os

BASE_DIR = Path(__file__).resolve().parent.parent

ON_RENDER = "RENDER" in os.environ  # Render sets this variable on every service

SECRET_KEY = os.environ.get("SECRET_KEY") or os.environ.get(
    "KHADAMNI_SECRET_KEY", "dev-only-0b5f1c2e9a7d4e38b6c1f0a9d2e7c4b8-change-me-in-production")
DEBUG = os.environ.get("KHADAMNI_DEBUG", "0" if ON_RENDER else "1") == "1"

ALLOWED_HOSTS = ["localhost", "127.0.0.1"] + [h for h in os.environ.get("KHADAMNI_HOSTS", "").split(",") if h]
RENDER_EXTERNAL_HOSTNAME = os.environ.get("RENDER_EXTERNAL_HOSTNAME")
if RENDER_EXTERNAL_HOSTNAME:
    ALLOWED_HOSTS.append(RENDER_EXTERNAL_HOSTNAME)
if DEBUG:
    ALLOWED_HOSTS = ["*"]
CSRF_TRUSTED_ORIGINS = [f"https://{h}" for h in ALLOWED_HOSTS if h not in ("*", "localhost", "127.0.0.1")]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    # Khadamni apps (one app per functional area)
    "core",
    "accounts",
    "trades",
    "listings",
    "bookings",
    "messaging",
    "reviews",
    "moderation",
    "notifications",
    "backoffice",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "accounts.middleware.UserLanguageMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "accounts.middleware.AccountStatusMiddleware",
    "core.middleware.HousekeepingMiddleware",
]

ROOT_URLCONF = "khadamni.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.template.context_processors.i18n",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "core.context_processors.khadamni",
            ],
        },
    },
]

WSGI_APPLICATION = "khadamni.wsgi.application"

# PostgreSQL on Render (DATABASE_URL is set by the blueprint); SQLite everywhere else.
if os.environ.get("DATABASE_URL"):
    import dj_database_url

    DATABASES = {"default": dj_database_url.config(conn_max_age=600, conn_health_checks=True)}
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

AUTH_USER_MODEL = "accounts.User"
AUTHENTICATION_BACKENDS = ["accounts.backends.EmailOrPhoneBackend"]

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "core:home"
LOGOUT_REDIRECT_URL = "core:home"

LANGUAGE_CODE = "en-gb"
TIME_ZONE = "Africa/Tunis"
USE_I18N = True
# The app speaks English (British formats) and French. A visitor gets the language of the browser
# until they pick one with the EN / FR switch; the choice is kept in a cookie and, once signed in,
# on the account (so e-mails and SMS reach each user in their own language).
LANGUAGES = [("en-gb", "English"), ("fr", "Français")]
LOCALE_PATHS = [BASE_DIR / "locale"]
LANGUAGE_COOKIE_AGE = 365 * 24 * 3600
LANGUAGE_COOKIE_SAMESITE = "Lax"
USE_TZ = True

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    # WhiteNoise serves the static files in production, compressed and with cache-busting names
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage" if DEBUG
                    else "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}

# User uploads (listing photos, booking and message photos).
# On a host with an ephemeral disk (Render's free plan), point these at a persistent disk.
MEDIA_URL = "/media/"
MEDIA_ROOT = Path(os.environ.get("KHADAMNI_MEDIA_ROOT", BASE_DIR / "media"))
# Verification proofs: kept outside the public folder and served by a protected view
PRIVATE_MEDIA_ROOT = Path(os.environ.get("KHADAMNI_PRIVATE_MEDIA_ROOT", BASE_DIR / "private_media"))
# Django serves the uploaded files itself (fine for a prototype; use a CDN or object storage at scale)
SERVE_MEDIA = os.environ.get("KHADAMNI_SERVE_MEDIA", "1") == "1"

DATA_UPLOAD_MAX_MEMORY_SIZE = 25 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# E-mails are printed to the console during development
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
DEFAULT_FROM_EMAIL = "Khadamni <no-reply@khadamni.tn>"

# Sign-in is kept in a signed cookie (nothing stored on the server), so it survives a restart of the
# free Render server. Without "Remember me" the cookie ends when the browser closes; with it, it lasts
# REMEMBER_ME_DAYS. Signing out deletes it.
SESSION_ENGINE = "django.contrib.sessions.backends.signed_cookies"
REMEMBER_ME_DAYS = 30
SESSION_COOKIE_AGE = REMEMBER_ME_DAYS * 24 * 3600
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = True
CSRF_FAILURE_VIEW = "core.views.csrf_failure"  # reload an out-of-date form with a message
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
if not DEBUG:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")  # Render ends HTTPS at its proxy

# Business rules (from the concept)
KHADAMNI = {
    "RESPONSE_DELAY_HOURS": 48,      # handyman must answer within 48 h
    "CHANGE_DELAY_HOURS": 48,        # client must answer changed terms within 48 h
    "CHANGE_CUTOFF_HOURS": 24,       # ... and at the latest 24 h before the appointment
    "REMINDER_HOURS": 24,            # reminder before the appointment
    "MAX_LISTING_PHOTOS": 10,
    "MIN_LISTING_PHOTOS": 1,
    # Demo mode: activation codes and reset links are shown on screen, because the prototype
    # sends no real e-mail or SMS. Set KHADAMNI_DEMO_MODE=0 once a real gateway is configured.
    "SHOW_DEMO_CODES": os.environ.get("KHADAMNI_DEMO_MODE", "1") == "1",
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {"khadamni": {"handlers": ["console"], "level": "INFO"}},
}
