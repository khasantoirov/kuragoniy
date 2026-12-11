"""
Base settings shared by dev.py and prod.py.
"""

from datetime import timedelta
from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env()
env_file = BASE_DIR / '.env'
if env_file.exists():
    environ.Env.read_env(env_file)

SECRET_KEY = env('DJANGO_SECRET_KEY', default='django-insecure-dev-key-change-in-prod')

DEV_SUPERUSER_EMAILS = env.list('DEV_SUPERUSER_EMAILS', default=['khasantoirov@gmail.com'])


# Application definition

INSTALLED_APPS = [
    # 'daphne' must be the very first app for its runserver override
    # (ASGI + WebSocket support in `manage.py runserver`) to take effect.
    'daphne',

    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',

    'channels',

    'rest_framework',
    'rest_framework_simplejwt',
    'rest_framework_simplejwt.token_blacklist',
    'corsheaders',

    'common',
    'accounts',
    'lessons',
    'journal',
    'timetable',
    'library',
    'announcements',
    'telegrambot',
    'realtime',
    'webpush',
    'dashboard',
    'globalsearch',
    'migration_tools',
    'learning',
    'games',
    'shop',
    'schools',
    'notifications',
    'training',
    'staffroom',
    'helpdesk',
    'observations',
    'parents',
    'kits',
    'achievements',
    'feed',
    'circuits',
    'website',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'corsheaders.middleware.CorsMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'
ASGI_APPLICATION = 'config.asgi.application'


# Database
# SQLite with WAL journal mode so the Django server process and the
# Telegram bot process (a separate OS process, see telegrambot app) can
# both hold open connections without "database is locked" errors.
# DATABASE_URL (e.g. postgres://user:pass@127.0.0.1:5432/kuragoniy)
# switches to PostgreSQL once the user base outgrows SQLite — see
# DEPLOY.md "Kengaytirish". Unset = the SQLite setup below, unchanged.
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        # DB_PATH lets Docker/VPS deployments point this at a mounted
        # volume (e.g. /app/data/db.sqlite3) shared between the backend
        # and bot containers; defaults to the repo-local file for dev.
        'NAME': env('DB_PATH', default=str(BASE_DIR / 'db.sqlite3')),
        'OPTIONS': {
            'timeout': 20,
            'init_command': (
                'PRAGMA journal_mode=WAL;'
                'PRAGMA synchronous=NORMAL;'
                'PRAGMA foreign_keys=ON;'
            ),
        },
    }
}
if env('DATABASE_URL', default=''):
    DATABASES['default'] = env.db('DATABASE_URL')
    DATABASES['default']['CONN_MAX_AGE'] = 60

AUTH_USER_MODEL = 'accounts.User'


# Password validation

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]


# Internationalization
# Uzbek is the primary content language; Asia/Tashkent matches the old
# bot's cron schedule (backup jobs, etc.) and the school's real timezone.

LANGUAGE_CODE = 'uz'
TIME_ZONE = 'Asia/Tashkent'
USE_I18N = True
USE_TZ = True


# Static / media files

STATIC_URL = 'static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'

MEDIA_URL = 'media/'
MEDIA_ROOT = BASE_DIR / 'media'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'


# Django REST Framework

REST_FRAMEWORK = {
    # Role-aware subclass of simplejwt's JWTAuthentication — also enforces
    # the student/observer portal split and revoked sessions centrally.
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'common.authentication.RoleAwareJWTAuthentication',
    ),
    'DEFAULT_PERMISSION_CLASSES': (
        'rest_framework.permissions.IsAuthenticated',
    ),
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 50,
    # Blanket per-user/per-IP ceilings on top of the scoped auth limits —
    # generous enough for the admin lesson import (one request per lesson)
    # and a live quiz, low enough to blunt scraping or a runaway client.
    'DEFAULT_THROTTLE_CLASSES': (
        'rest_framework.throttling.AnonRateThrottle',
        'rest_framework.throttling.UserRateThrottle',
    ),
    # Per-IP limits stay loose on purpose: a whole school logs in from
    # behind one NAT address, and mobile carriers put thousands of pupils
    # behind shared CGNAT addresses. Per-account lockout (accounts/views.py)
    # is what actually stops password guessing.
    'DEFAULT_THROTTLE_RATES': {
        'anon': '600/min',
        'user': '600/min',
        'login': '120/min',
        'register': '5/hour',
        'student_register': '200/hour',
        'password_reset': '30/hour',
        'lead': '10/hour',
        'phone_start': '30/hour',
        'phone_verify': '120/hour',
        'password_reset_confirm': '60/hour',
        'game_answer': '120/min',
        # the public forms' challenges (common/formguard.py) — a class
        # behind one school address opens the sign-in page at once
        'guard': '600/hour',
        'protection_event': '20/hour',
    },
    # None = trust X-Forwarded-For as-is (dev, no proxy). prod.py sets 1:
    # nginx appends the real peer address last, and anything before it is
    # client-supplied — otherwise a forged header gives every request a
    # fresh throttle identity.
    'NUM_PROXIES': None,
}

# Session policy (owner, 2026-12-08: «Eslab qolish»ga bog'lash). With
# «Eslab qolish» ticked (and in the Telegram mini app) a session lasts 30
# days and never ends for idleness — a teacher's own phone. Without it: 24
# hours at most, and 12 hours without touching the screen end it (the
# frontend's idle tracker logs out; accounts/views.py RefreshView backs it
# up) — a shared computer.
SESSION_MAX_AGE = timedelta(hours=24)
SESSION_REMEMBER_MAX_AGE = timedelta(days=30)
SESSION_IDLE_TIMEOUT = timedelta(hours=12)

SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(minutes=15),
    # No rotation (below), so a refresh token's expiry is fixed at sign-in:
    # this is the absolute session length.
    'REFRESH_TOKEN_LIFETIME': SESSION_REMEMBER_MAX_AGE,
    # Rotation made every refresh token single-use (old one blacklisted the
    # moment a new one is issued). The refresh cookie is shared across every
    # tab/device on the same browser, so two tabs refreshing within
    # milliseconds of each other — a normal occurrence, e.g. reopening a PWA
    # on a phone while a laptop tab is also open — could each redeem the
    # same token; the loser's request then carries an already-blacklisted
    # one and gets logged out, even though the user typed nothing wrong.
    # The refresh cookie is httpOnly + Secure + SameSite=Lax already, so
    # single-use rotation was only adding narrow extra protection against a
    # stolen cookie — not worth this recurring false "please log in again".
    'AUTH_HEADER_TYPES': ('Bearer',),
    'USER_ID_FIELD': 'id',
    'USER_ID_CLAIM': 'user_id',
}

# Refresh token is carried in an httpOnly cookie (see accounts.api.views)
# rather than response JSON, to reduce XSS exposure in the PWA.
JWT_REFRESH_COOKIE_NAME = 'refresh_token'
JWT_REFRESH_COOKIE_PATH = '/api/auth/'

# Brute-force lockout per account (accounts/views.py LoginView).
LOGIN_LOCKOUT_THRESHOLD = env.int('LOGIN_LOCKOUT_THRESHOLD', default=5)
LOGIN_LOCKOUT_MINUTES = env.int('LOGIN_LOCKOUT_MINUTES', default=15)

# Public bot username (no @) for the Telegram link deep link, and the
# frontend origin used in password-reset messages.
TELEGRAM_BOT_USERNAME = env('TELEGRAM_BOT_USERNAME', default='kuragoniybot')

# The public forms' own bot check (common/formguard.py): a hidden bot trap
# and a small proof of work — Google reCAPTCHA is gone. FORM_GUARD_ENFORCE=0
# is the emergency switch: still checked and logged, nobody refused.
FORM_GUARD_ENABLED = env.bool('FORM_GUARD_ENABLED', default=True)
FORM_GUARD_ENFORCE = env.bool('FORM_GUARD_ENFORCE', default=True)
FORM_GUARD_BITS = env.int('FORM_GUARD_BITS', default=16)
FORM_GUARD_MIN_SECONDS = env.float('FORM_GUARD_MIN_SECONDS', default=1.0)
FORM_GUARD_TTL_SECONDS = 900
# Password spraying from one address (common/loginguard.py): this many
# different logins failing within the window block sign-in from it.
LOGIN_IP_THRESHOLD = env.int('LOGIN_IP_THRESHOLD', default=25)
LOGIN_IP_WINDOW_MINUTES = 15
LOGIN_IP_BLOCK_MINUTES = env.int('LOGIN_IP_BLOCK_MINUTES', default=15)
FRONTEND_URL = env('FRONTEND_URL', default='http://localhost:5173')
# The site's public address, for links inside Telegram messages (the bot
# reminders open the right page with one tap).
SITE_URL = env('SITE_URL', default='https://kuragoniy.uz').rstrip('/')
# The administration's own panel (common/adminhost.py): only an Admin or
# the developer may sign in at these addresses.
ADMIN_HOSTS = [h.lower() for h in env.list('ADMIN_HOSTS', default=['admin.kuragoniy.uz'])]

# Password-reset codes go out by email too, but only when SMTP is actually
# configured (EMAIL_HOST in .env) — Telegram is the primary channel.
EMAIL_ENABLED = bool(env('EMAIL_HOST', default=''))
# Shown in notification emails and messages.
PLATFORM_NAME = env('PLATFORM_NAME', default="KO'RAGONIY EDU")
DEFAULT_FROM_EMAIL = env('DEFAULT_FROM_EMAIL', default="KO'RAGONIY EDU <noreply@kuragoniy.uz>")

# Django admin lives at an unguessable path in production when set
# (e.g. DJANGO_ADMIN_URL=boshqaruv-7f3k/); default keeps the old URL.
DJANGO_ADMIN_URL = env('DJANGO_ADMIN_URL', default='admin/')

X_FRAME_OPTIONS = 'DENY'
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = 'strict-origin-when-cross-origin'


# Channels — Redis-backed channel layer so the Django ASGI server and the
# separate Telegram bot process can publish/receive on the same groups.
# Falls back to the in-process in-memory layer when REDIS_URL isn't set
# (e.g. local dev without Redis installed) — fine for single-process
# `runserver` testing, but the bot process (Milestone 6) needs real Redis
# since it runs in a separate OS process.
_redis_url = env('REDIS_URL', default=None)

# Shared cache — throttling counters, analytics results. Redis when
# available so every process (and a future second worker) sees the same
# counters; per-process memory otherwise.
if _redis_url:
    CACHES = {
        'default': {
            'BACKEND': 'django.core.cache.backends.redis.RedisCache',
            'LOCATION': _redis_url,
            'KEY_PREFIX': 'af',
        },
    }
else:
    CACHES = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}

if _redis_url:
    CHANNEL_LAYERS = {
        'default': {
            'BACKEND': 'channels_redis.core.RedisChannelLayer',
            'CONFIG': {'hosts': [_redis_url]},
        },
    }
else:
    CHANNEL_LAYERS = {
        'default': {'BACKEND': 'channels.layers.InMemoryChannelLayer'},
    }


# CORS — frontend (Vite dev server / built SPA) runs on a different
# origin than the Django API, unlike the old same-origin Firebase setup.
CORS_ALLOWED_ORIGINS = env.list('CORS_ALLOWED_ORIGINS', default=[
    'http://localhost:5173',
    'http://127.0.0.1:5173',
])
CORS_ALLOW_CREDENTIALS = True


# Web Push (VAPID) — see webpush/send.py. Public key is also served to the
# frontend via GET /api/push/vapid-public-key/ so it never needs to be
# duplicated into a frontend build-time env var.
VAPID_PUBLIC_KEY = env('VAPID_PUBLIC_KEY', default='')
VAPID_PRIVATE_KEY = env('VAPID_PRIVATE_KEY', default='')
VAPID_CONTACT_EMAIL = env('VAPID_CONTACT_EMAIL', default='admin@kuragoniy.uz')  # TODO: your real domain
