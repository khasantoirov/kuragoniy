from .base import *  # noqa: F401,F403

DEBUG = False
ALLOWED_HOSTS = env.list('DJANGO_ALLOWED_HOSTS')  # noqa: F405
# admin.kuragoniy.uz answers too, without a separate .env line
ALLOWED_HOSTS += [h for h in ADMIN_HOSTS if h not in ALLOWED_HOSTS]  # noqa: F405

SECURE_SSL_REDIRECT = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
# one year — the same as nginx sends on the pages (an API answer carries
# both headers, and a browser keeps the first)
SECURE_HSTS_SECONDS = 60 * 60 * 24 * 365
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')

# Exactly one trusted proxy (nginx) in front of daphne — see base.py.
REST_FRAMEWORK['NUM_PROXIES'] = 1  # noqa: F405

# nginx sends protected uploads from its internal /protected-media/
# location (common/protected_media.py); its /media/<those folders>/ answer 404.
PROTECTED_MEDIA_ACCEL = env.bool('PROTECTED_MEDIA_ACCEL', default=True)  # noqa: F405

MAILERS = {
    'default': {
        'BACKEND': 'django.core.mail.backends.smtp.EmailBackend',
        'OPTIONS': {
            'host': env('EMAIL_HOST', default=''),  # noqa: F405
            'port': env.int('EMAIL_PORT', default=587),  # noqa: F405
            'username': env('EMAIL_HOST_USER', default=''),  # noqa: F405
            'password': env('EMAIL_HOST_PASSWORD', default=''),  # noqa: F405
            'use_tls': True,
        },
    },
}
