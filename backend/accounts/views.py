import re
import secrets
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone

from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.mail import send_mail
from django.core.validators import EmailValidator
from django.core import signing
from django.core.cache import cache
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.crypto import constant_time_compare, salted_hmac
from rest_framework import generics, permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenRefreshView

from common.audit import notify_admin_action, notify_user
from common.presence import mark_logged_out, presence_for, touch
from common.models import AuditLog
from common.permissions import IsAdminOrDevSuperuser, IsApproved, IsDevSuperuser
from common.security import (
    client_ip,
    generate_readable_password,
    log_event,
    revoke_all_tokens,
    token_predates_revocation,
)
from common.throttling import (
    LoginRateThrottle,
    PasswordResetConfirmRateThrottle,
    PasswordResetRateThrottle,
)

from notifications.models import Kind as NotifyKind
from notifications.service import notify

from .models import PasswordResetCode, TelegramLinkToken, User
from .sessions import end_session, idle_limit, idle_window, max_age, session_for_token, start_session, touch_session
from .serializers import AdminUserSerializer, MeSerializer, UserSerializer

REFRESH_COOKIE = settings.JWT_REFRESH_COOKIE_NAME
REFRESH_COOKIE_PATH = settings.JWT_REFRESH_COOKIE_PATH
REMEMBER_CLAIM = 'rmb'


RESET_CODE_SALT = 'accounts.password-reset-code'
RESET_CODES_PER_DAY = 5
RESET_CODE_COOLDOWN_SECONDS = 60

GENERIC_LOGIN_ERROR = "Login yoki parol noto'g'ri."

# A login an administrator types for a staff member; never an "@" — that
# is what tells an email from a login at sign-in.
STAFF_LOGIN_RE = re.compile(r'[a-z][a-z0-9._]{2,29}')


def _cookie_remember(request) -> bool:
    """Whether the session being replaced (password change) was a
    "remember me" one — the new cookie keeps the same kind."""
    try:
        return bool(RefreshToken(request.COOKIES.get(REFRESH_COOKIE, '')).get(REMEMBER_CLAIM, True))
    except TokenError:
        return True


def _wants_remember(request) -> bool:
    """"Eslab qolish" on the login form. Older clients don't send it and
    keep the old behaviour (stay signed in)."""
    raw = request.data.get('remember', True)
    return raw not in (False, 0, '0', 'false', 'False', '')


def _issue_tokens_response(user, request=None, *, remember=True, extra=None) -> Response:
    refresh = RefreshToken.for_user(user)
    # Carried in the token so a rotated refresh keeps the same kind of
    # cookie (RefreshView): persistent when "Eslab qolish" was ticked,
    # gone when the browser closes otherwise.
    refresh[REMEMBER_CLAIM] = bool(remember)
    user.last_login = timezone.now()
    user.last_login_ip = client_ip(request)
    user.failed_login_count = 0
    user.locked_until = None
    user.save(update_fields=['last_login', 'last_login_ip', 'failed_login_count', 'locked_until'])
    log_event('login_ok', actor=user, request=request)
    touch(user)
    start_session(user, refresh, request)
    response = Response({'access': str(refresh.access_token), 'user': MeSerializer(user).data,
                         'remember': bool(remember), **(extra or {})})
    _set_refresh_cookie(response, refresh)
    return response


def _set_refresh_cookie(response, refresh_token):
    remember = refresh_token.get(REMEMBER_CLAIM, True)
    response.set_cookie(
        REFRESH_COOKIE,
        str(refresh_token),
        max_age=int(refresh_token.lifetime.total_seconds()) if remember else None,
        httponly=True,
        secure=not settings.DEBUG,
        samesite='Lax',
        path=REFRESH_COOKIE_PATH,
    )


def _is_locked(user) -> bool:
    return bool(user.locked_until and user.locked_until > timezone.now())


def _locked_response(user) -> Response:
    minutes = max(1, int((user.locked_until - timezone.now()).total_seconds() // 60) + 1)
    return Response(
        {'detail': f"Juda ko'p noto'g'ri urinish. Hisob vaqtincha bloklandi — {minutes} daqiqadan keyin qayta urining.",
         'locked': True},
        status=status.HTTP_429_TOO_MANY_REQUESTS,
    )


def _register_failed_login(user, request, reason='password') -> None:
    """Counts a wrong password/TOTP code against the account and locks it
    for LOGIN_LOCKOUT_MINUTES once LOGIN_LOCKOUT_THRESHOLD is reached — the
    owner is told over Telegram, since a lock means someone else is
    probably guessing."""
    user.failed_login_count += 1
    fields = ['failed_login_count']
    if user.failed_login_count >= settings.LOGIN_LOCKOUT_THRESHOLD:
        user.locked_until = timezone.now() + timedelta(minutes=settings.LOGIN_LOCKOUT_MINUTES)
        user.failed_login_count = 0
        fields.append('locked_until')
        log_event('login_locked', actor=user, request=request, detail=f'sabab: {reason}')
        notify(
            user, NotifyKind.XAVFSIZLIK, 'Hisob vaqtincha bloklandi',
            f"Bir necha marta noto'g'ri parol kiritildi — {settings.LOGIN_LOCKOUT_MINUTES} daqiqaga bloklandi.",
            '/settings/profile?tab=security',
            telegram_text=("⚠️ KO'RAGONIY EDU: hisobingizga bir necha marta noto'g'ri parol bilan kirishga urinildi. "
                           f"Hisob {settings.LOGIN_LOCKOUT_MINUTES} daqiqaga bloklandi.\n"
                           "Agar bu siz bo'lmasangiz, parolingizni almashtiring."),
        )
    user.save(update_fields=fields)


class LoginView(generics.GenericAPIView):
    """One login endpoint for every portal: `login` is the username. An
    email matches nobody on Ko'ragoniy Edu (UserManager.get_by_natural_key)
    and gets the same plain "Login yoki parol noto'g'ri" as any unknown
    login — no word about email at all (owner's wish). Older cached clients
    still send `email`, which is read as the same field."""

    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    throttle_classes = [LoginRateThrottle]

    def post(self, request, *args, **kwargs):
        from common.formguard import FAILED, guard_ok
        from common.loginguard import BLOCKED, blocked_minutes, note_failed_login

        if not guard_ok(request, 'login'):
            return Response({'detail': FAILED}, status=status.HTTP_400_BAD_REQUEST)
        minutes = blocked_minutes(request)
        if minutes:
            return Response({'detail': BLOCKED.format(minutes=minutes), 'ip_blocked': True},
                            status=status.HTTP_429_TOO_MANY_REQUESTS)
        login = str(request.data.get('login') or request.data.get('email') or '').strip()
        password = str(request.data.get('password') or '')
        if not login or not password:
            return Response({'detail': GENERIC_LOGIN_ERROR}, status=status.HTTP_400_BAD_REQUEST)

        candidate = User.objects.find_by_login(login)
        if candidate and _is_locked(candidate):
            log_event('login_while_locked', actor=candidate, request=request)
            return _locked_response(candidate)

        user = authenticate(request, email=login, password=password)
        if user is None:
            if candidate:
                _register_failed_login(candidate, request)
                if _is_locked(candidate):
                    return _locked_response(candidate)
            log_event('login_failed', actor=candidate, request=request, detail=f'login: {login[:80]}')
            if note_failed_login(request, login):
                return Response({'detail': BLOCKED.format(minutes=settings.LOGIN_IP_BLOCK_MINUTES), 'ip_blocked': True},
                                status=status.HTTP_429_TOO_MANY_REQUESTS)
            return Response({'detail': GENERIC_LOGIN_ERROR}, status=status.HTTP_401_UNAUTHORIZED)

        # admin.kuragoniy.uz: Admin and the developer only (common/adminhost.py)
        from common.adminhost import refusal
        refused = refusal(request, user)
        if refused:
            log_event('admin_panel_refused', actor=user, request=request)
            return refused

        extra = {}
        if user.username and login.lower() != user.username and login.lower() == (user.previous_username or '').lower():
            # Signed in with a login that has since been regenerated — tell
            # them the new one (the old one keeps working meanwhile).
            extra['renamed_login'] = user.username
        return _issue_tokens_response(user, request, remember=_wants_remember(request), extra=extra)


class RefreshView(TokenRefreshView):
    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def _reject(self, detail, code='invalid'):
        # `code` lets the app tell the user why they were signed out
        # ("expired" → the daily re-login, "idle" → 30 minutes untouched).
        response = Response({'detail': detail, 'code': code}, status=status.HTTP_401_UNAUTHORIZED)
        response.delete_cookie(REFRESH_COOKIE, path=REFRESH_COOKIE_PATH)
        return response

    def _end(self, parsed, session):
        """Closes a session that ran past a limit, so its cookie is dead
        even if something replays it."""
        end_session(parsed)
        try:
            parsed.blacklist()
        except Exception:
            pass

    @staticmethod
    def _client_idle_seconds(request) -> float:
        try:
            return max(0.0, float(request.data.get('idle') or 0))
        except (TypeError, ValueError, AttributeError):
            return 0.0

    def post(self, request, *args, **kwargs):
        refresh_raw = request.COOKIES.get(REFRESH_COOKIE)
        if not refresh_raw:
            return Response({'detail': "Refresh token topilmadi."}, status=status.HTTP_401_UNAUTHORIZED)

        # Sessions revoked by a password change/reset, a block, or "log out
        # everywhere" must not be revivable through an old refresh cookie.
        try:
            parsed = RefreshToken(refresh_raw)
        except TokenError:
            return self._reject("Refresh token yaroqsiz.")
        user = User.objects.filter(pk=parsed.get(settings.SIMPLE_JWT['USER_ID_CLAIM'])).first()
        if not user or not user.is_active or token_predates_revocation(user, parsed.get('iat')):
            return self._reject("Sessiya bekor qilingan, qaytadan kiring.", 'revoked')
        from common.adminhost import refusal_reason
        why = refusal_reason(request, user)
        if why:
            # no longer an Admin: the panel's session ends here
            self._end(parsed, session_for_token(parsed))
            return self._reject(*why)

        # Absolute limit: 30 days with «Eslab qolish», else 24 hours — the
        # sign-in time decides, not just `exp`.
        session = session_for_token(parsed)
        remember = bool(parsed.get(REMEMBER_CLAIM, True))
        limit = max_age(remember)
        now = timezone.now()
        try:
            issued = datetime.fromtimestamp(int(parsed.get('iat')), tz=dt_timezone.utc)
        except (TypeError, ValueError):
            issued = None
        if (issued is None or now - issued > limit
                or (session is not None and now - session.created_at > limit)):
            self._end(parsed, session)
            return self._reject("Sessiya muddati tugadi — login va parol bilan qaytadan kiring.", 'expired')

        serializer = self.get_serializer(data={'refresh': refresh_raw})
        try:
            serializer.is_valid(raise_exception=True)
        except TokenError:
            return self._reject("Refresh token yaroqsiz.")

        if session is not None and session.revoked_at:
            return self._reject("Bu qurilmadagi seans yakunlangan, qaytadan kiring.", 'revoked')
        # Idle limit: the app reports how long the screen has been untouched;
        # a session nobody refreshed for that long was closed or asleep.
        idle = idle_limit(remember)
        if idle is not None and (self._client_idle_seconds(request) > idle.total_seconds() or (
                session is not None and now - session.last_seen_at > idle_window())):
            self._end(parsed, session)
            return self._reject("Uzoq vaqt faollik bo'lmagani uchun tizimdan chiqildi. Qaytadan kiring.", 'idle')
        touch_session(session, request)

        response = Response({'access': serializer.validated_data['access'], 'remember': remember})
        new_refresh = serializer.validated_data.get('refresh')
        if new_refresh:
            rotated = RefreshToken(new_refresh)
            if session is not None:
                session.jti = str(rotated['jti'])
                session.save(update_fields=['jti'])
            _set_refresh_cookie(response, rotated)
        return response


class LogoutView(generics.GenericAPIView):
    """Works from the refresh cookie alone: the idle auto-logout fires
    after half an hour, when the access token has long expired, and must
    still end the session on the server."""

    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def post(self, request, *args, **kwargs):
        refresh_raw = request.COOKIES.get(REFRESH_COOKIE)
        if refresh_raw:
            try:
                token = RefreshToken(refresh_raw)
                end_session(token)
                user = User.objects.filter(pk=token.get(settings.SIMPLE_JWT['USER_ID_CLAIM'])).first()
                if user:
                    mark_logged_out(user)
                token.blacklist()
            except TokenError:
                pass
        response = Response(status=status.HTTP_204_NO_CONTENT)
        response.delete_cookie(REFRESH_COOKIE, path=REFRESH_COOKIE_PATH)
        return response


class HeartbeatView(generics.GenericAPIView):
    """Pinged every minute by any open tab; authentication itself records
    the activity (common/authentication.py), so there's nothing else to do."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, *args, **kwargs):
        return Response(status=status.HTTP_204_NO_CONTENT)


class LogoutAllView(generics.GenericAPIView):
    """"Barcha qurilmalardan chiqish" — ends every session of this account,
    including the current one."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, *args, **kwargs):
        revoke_all_tokens(request.user)
        mark_logged_out(request.user)
        log_event('logout_all', actor=request.user, request=request)
        response = Response(status=status.HTTP_204_NO_CONTENT)
        response.delete_cookie(REFRESH_COOKIE, path=REFRESH_COOKIE_PATH)
        return response


class ViewAsView(generics.GenericAPIView):
    """Dasturchi → Rol (common/viewas.py). GET ?role=teacher|admin|boshliq|
    kuzatuvchi|maktab: the people of that role the developer may look
    through (teachers of the fan window the request is in). POST {key}:
    checks the view and writes it to the security log; the app then sends
    the key as X-View-As-User. Always runs as the developer
    (viewas.EXEMPT_PREFIXES)."""

    permission_classes = [IsDevSuperuser]

    def get(self, request):
        from common.subjects import window, window_people
        from common.viewas import PERSON_ROLES

        role = request.query_params.get('role', '')
        if role not in PERSON_ROLES:
            raise ValidationError({'role': "Noma'lum rol."})
        qs = (User.objects.filter(role=role, is_active=True, is_dev_superuser=False)
              .exclude(pk=request.user.pk).order_by('first_name', 'last_name', 'name'))
        if role == 'teacher':
            qs = window_people(qs.filter(approved=True), window(request))
        people = list(qs[:500])
        schools = {}
        if role == 'maktab':
            from schools.models import SchoolManager

            for m in SchoolManager.objects.filter(user__in=people).select_related('school').order_by('school__name'):
                schools.setdefault(m.user_id, []).append(m.school.name)
        return Response([{'id': u.pk, 'name': u.name, 'role': u.role, 'subjects': u.subjects or [],
                          'schools': schools.get(u.pk, [])} for u in people])

    def post(self, request):
        from common.viewas import label, resolve

        key = str(request.data.get('key') or '')
        viewed = resolve(request.user, key)
        if viewed is None:
            raise ValidationError({'detail': "Bu hisobni ko'rib bo'lmaydi (bloklangan, o'chirilgan yoki o'quvchi)."})
        log_event('view_as_user', actor=request.user, request=request, detail=label(viewed))
        return Response({'key': key, 'label': label(viewed)})


class MeView(generics.RetrieveUpdateAPIView):
    serializer_class = MeSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_object(self):
        return self.request.user


class ChangePasswordView(generics.GenericAPIView):
    """Self-service password change for a logged-in user — requires the
    current password (skipped for migrated accounts that still carry an
    unusable password, since there's nothing valid to verify).

    Every other session is ended (a password change is usually a reaction
    to a suspected leak); this one gets fresh tokens so it stays logged in."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, *args, **kwargs):
        user = request.user
        current = request.data.get('current_password', '')
        new = request.data.get('new_password', '')

        if user.has_usable_password() and not user.check_password(current):
            return Response({'detail': "Joriy parol noto'g'ri."}, status=status.HTTP_400_BAD_REQUEST)
        if current and current == new:
            return Response({'detail': "Yangi parol eskisidan farq qilishi kerak."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            validate_password(new, user=user)
        except DjangoValidationError as exc:
            return Response({'detail': ' '.join(exc.messages)}, status=status.HTTP_400_BAD_REQUEST)

        user.set_password(new)
        user.must_change_password = False
        user.save(update_fields=['password', 'must_change_password'])
        revoke_all_tokens(user)
        log_event('password_changed', actor=user, request=request)
        notify(user, NotifyKind.XAVFSIZLIK, "Parol o'zgartirildi", "Boshqa qurilmalardagi seanslar yopildi.",
               '/settings/profile?tab=security',
               telegram_text="🔐 KO'RAGONIY EDU: parolingiz o'zgartirildi. Agar bu siz bo'lmasangiz, darhol parolni tiklang.")

        refresh = RefreshToken.for_user(user)
        refresh[REMEMBER_CLAIM] = _cookie_remember(request)
        start_session(user, refresh, request)
        response = Response({'detail': "Parol yangilandi.", 'access': str(refresh.access_token), 'user': MeSerializer(user).data})
        _set_refresh_cookie(response, refresh)
        return response


def _reset_code_hash(user, code: str) -> str:
    return salted_hmac(RESET_CODE_SALT, f'{user.pk}:{code}', algorithm='sha256').hexdigest()


GENERIC_RESET_RESPONSE = {
    'detail': (
        "Agar bunday hisob mavjud bo'lsa va unga Telegram (yoki email) ulangan bo'lsa, "
        "6 xonali tasdiqlash kodi yuborildi. Kod 10 daqiqa amal qiladi."
    ),
}


class PasswordResetRequestView(generics.GenericAPIView):
    """Step 1 of self-service reset: sends a 6-digit code to the account's
    linked Telegram (and email, when SMTP is configured). The response is
    identical whether or not the account exists or has any channel, so the
    endpoint can't be used to probe which logins are real."""

    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    throttle_classes = [PasswordResetRateThrottle]

    def post(self, request, *args, **kwargs):
        from common.formguard import FAILED, guard_ok

        if not guard_ok(request, 'password_reset'):
            return Response({'detail': FAILED}, status=status.HTTP_400_BAD_REQUEST)
        login = str(request.data.get('login') or request.data.get('email') or '').strip()
        user = User.objects.find_by_login(login)  # an email finds nobody
        if not user or not user.is_active:
            return Response(GENERIC_RESET_RESPONSE)

        now = timezone.now()
        recent = user.reset_codes.filter(created_at__gte=now - timedelta(days=1))
        if recent.count() >= RESET_CODES_PER_DAY or recent.filter(
            created_at__gte=now - timedelta(seconds=RESET_CODE_COOLDOWN_SECONDS)
        ).exists():
            log_event('password_reset_rate_limited', actor=user, request=request)
            return Response(GENERIC_RESET_RESPONSE)

        has_telegram = bool(user.telegram_linked and user.telegram_chat_id)
        has_email = bool(settings.EMAIL_ENABLED and user.email)
        if not (has_telegram or has_email):
            log_event('password_reset_no_channel', actor=user, request=request)
            return Response(GENERIC_RESET_RESPONSE)

        code = f'{secrets.randbelow(1_000_000):06d}'
        # Only the newest code is ever valid.
        user.reset_codes.filter(used_at__isnull=True).update(used_at=now)
        channels = []
        if has_telegram:
            channels.append('telegram')
        if has_email:
            channels.append('email')
        PasswordResetCode.objects.create(
            user=user,
            code_hash=_reset_code_hash(user, code),
            channels=','.join(channels),
            expires_at=now + timedelta(seconds=PasswordResetCode.MAX_AGE_SECONDS),
        )
        text = (
            f"🔑 KO'RAGONIY EDU — parolni tiklash kodi: {code}\n"
            "Kod 10 daqiqa amal qiladi. Uni hech kimga bermang.\n"
            "Agar parolni siz tiklamoqchi bo'lmasangiz, bu xabarga e'tibor bermang."
        )
        if has_telegram:
            notify_user(user, text)
        if has_email:
            try:
                send_mail("Parolni tiklash kodi", text, settings.DEFAULT_FROM_EMAIL, [user.email], fail_silently=True)
            except Exception:
                pass
        log_event('password_reset_requested', actor=user, request=request, detail=','.join(channels))
        return Response(GENERIC_RESET_RESPONSE)


class PasswordResetConfirmView(generics.GenericAPIView):
    """Step 2: login + code + new password. A code survives at most
    MAX_ATTEMPTS wrong guesses, then it's burned."""

    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    throttle_classes = [PasswordResetConfirmRateThrottle]

    def post(self, request, *args, **kwargs):
        login = str(request.data.get('login') or request.data.get('email') or '').strip()
        code = str(request.data.get('code') or '').strip()
        new_password = str(request.data.get('new_password') or '')
        bad = Response({'detail': "Kod noto'g'ri yoki muddati o'tgan."}, status=status.HTTP_400_BAD_REQUEST)

        user = User.objects.find_by_login(login)
        if not user or not user.is_active or not code.isdigit():
            return bad
        now = timezone.now()
        rc = user.reset_codes.filter(used_at__isnull=True, expires_at__gt=now).first()
        if not rc:
            return bad

        rc.attempts += 1
        if not constant_time_compare(rc.code_hash, _reset_code_hash(user, code)):
            if rc.attempts >= PasswordResetCode.MAX_ATTEMPTS:
                rc.used_at = now
            rc.save(update_fields=['attempts', 'used_at'])
            log_event('password_reset_bad_code', actor=user, request=request)
            return bad

        try:
            validate_password(new_password, user=user)
        except DjangoValidationError as exc:
            # The code is still good — let them retry with a stronger password.
            rc.save(update_fields=['attempts'])
            return Response({'detail': ' '.join(exc.messages), 'code_ok': True}, status=status.HTTP_400_BAD_REQUEST)

        rc.used_at = now
        rc.save(update_fields=['attempts', 'used_at'])
        user.set_password(new_password)
        user.must_change_password = False
        user.failed_login_count = 0
        user.locked_until = None
        user.save(update_fields=['password', 'must_change_password', 'failed_login_count', 'locked_until'])
        revoke_all_tokens(user)
        log_event('password_reset_done', actor=user, request=request)
        notify(user, NotifyKind.XAVFSIZLIK, 'Parol tiklandi', 'Barcha qurilmalardagi seanslar yopildi.', '/settings/profile?tab=security',
               telegram_text="🔐 KO'RAGONIY EDU: parolingiz tiklandi. Agar bu siz bo'lmasangiz, darhol administratorga xabar bering.")
        return Response({'detail': "Parol yangilandi. Endi yangi parol bilan kiring."})


PANEL_TICKET_SALT = 'accounts.panel-ticket'
PANEL_TICKET_MAX_AGE = 60  # seconds from «Boshqaruv paneli» to the panel
PANEL_TICKET_GONE = "Havola eskirgan — «Boshqaruv paneli»ni platformadan qaytadan oching."


class PanelTicketView(generics.GenericAPIView):
    """POST — kuragoniy.uz → «Boshqaruv paneli» (owner, 2026-11-28:
    "to'g'ridan to'g'ri kirsin"): a one-time ticket, good for a minute,
    that opens admin.kuragoniy.uz already signed in as the same Admin or
    developer. The two addresses keep separate sessions; this only
    spares the second sign-in."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, *args, **kwargs):
        from common.adminhost import may_use_admin_panel
        from common.viewas import viewing

        user = request.user
        if viewing(request) or not may_use_admin_panel(user):
            raise PermissionDenied("Boshqaruv paneli faqat administratorlar uchun.")
        ticket = signing.TimestampSigner(salt=PANEL_TICKET_SALT).sign(f'{user.pk}:{secrets.token_urlsafe(16)}')
        return Response({'ticket': ticket})


class PanelTicketRedeemView(generics.GenericAPIView):
    """POST {ticket} at admin.kuragoniy.uz — the ticket's account signs
    in there: once, within a minute, and only if it may use the panel."""

    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    throttle_classes = [LoginRateThrottle]

    def post(self, request, *args, **kwargs):
        from common.adminhost import is_admin_host, refusal

        if not is_admin_host(request):
            return Response({'detail': PANEL_TICKET_GONE, 'code': 'wrong_host'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            value = signing.TimestampSigner(salt=PANEL_TICKET_SALT).unsign(
                str(request.data.get('ticket') or ''), max_age=PANEL_TICKET_MAX_AGE)
        except signing.BadSignature:
            return Response({'detail': PANEL_TICKET_GONE, 'code': 'expired'}, status=status.HTTP_401_UNAUTHORIZED)
        user_id, _, nonce = value.partition(':')
        # once only: a ticket seen in a history or a log opens nothing
        if not nonce or not cache.add(f'panel-ticket:{nonce}', 1, PANEL_TICKET_MAX_AGE * 5):
            return Response({'detail': PANEL_TICKET_GONE, 'code': 'used'}, status=status.HTTP_401_UNAUTHORIZED)
        user = User.objects.filter(pk=user_id, is_active=True).first()
        if user is None:
            return Response({'detail': PANEL_TICKET_GONE, 'code': 'expired'}, status=status.HTTP_401_UNAUTHORIZED)
        if _is_locked(user):
            return _locked_response(user)
        refused = refusal(request, user)
        if refused:
            return refused
        log_event('login_panel_ticket', actor=user, request=request)
        return _issue_tokens_response(user, request, remember=True)


TG_BAD = "Telegram ma'lumoti tasdiqlanmadi — ilovani @kuragoniybot orqali qayta oching."
TG_NOT_LINKED = ("Telegram hisobingiz hali kuragoniy.uz akkauntiga ulanmagan. Bir marta login va parol "
                 "bilan kiring — keyingi safar ilova o'zi ochiladi.")


class TelegramWebAppLoginView(generics.GenericAPIView):
    """POST {init_data} — the platform opened as a Telegram mini app
    (accounts/tg_webapp.py): the account linked to that Telegram signs in
    without its password (owner, 2026-11-28). Not linked yet: 404
    `not_linked` and the app asks for the login and password once."""

    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    throttle_classes = [LoginRateThrottle]

    def post(self, request, *args, **kwargs):
        from common.adminhost import refusal

        from .tg_webapp import verify

        tg = verify(str(request.data.get('init_data') or ''))
        if tg is None:
            return Response({'detail': TG_BAD, 'code': 'bad_init_data'}, status=status.HTTP_400_BAD_REQUEST)
        people = list(User.objects.filter(telegram_chat_id=tg['id'], telegram_linked=True, is_active=True)[:2])
        if len(people) != 1:
            # none, or (should never be) two accounts on one Telegram: the password decides
            return Response({'detail': TG_NOT_LINKED, 'code': 'not_linked'}, status=status.HTTP_404_NOT_FOUND)
        user = people[0]
        if _is_locked(user):
            return _locked_response(user)
        refused = refusal(request, user)
        if refused:
            return refused
        log_event('login_telegram', actor=user, request=request)
        return _issue_tokens_response(user, request, remember=True)


class TelegramWebAppLinkView(generics.GenericAPIView):
    """POST {init_data} — signed in with the password inside the mini
    app: this Telegram becomes the account's (bot messages go there, the
    next opening needs no password). Never takes over a Telegram that is
    another account's."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, *args, **kwargs):
        from .tg_webapp import verify

        tg = verify(str(request.data.get('init_data') or ''))
        if tg is None:
            return Response({'detail': TG_BAD, 'code': 'bad_init_data'}, status=status.HTTP_400_BAD_REQUEST)
        user = request.user
        if User.objects.filter(telegram_chat_id=tg['id'], telegram_linked=True).exclude(pk=user.pk).exists():
            return Response({'detail': "Bu Telegram boshqa akkauntga ulangan.", 'code': 'taken'},
                            status=status.HTTP_409_CONFLICT)
        if user.telegram_linked and user.telegram_chat_id and user.telegram_chat_id != tg['id']:
            # Already the account of another Telegram: never moved silently.
            # Someone who only knows the password would otherwise make their
            # own Telegram the account's — and get its reset codes after the
            # owner changes the password. Moving it is Integratsiyalar's job.
            return Response({'detail': "Akkaunt boshqa Telegram'ga ulangan — uni Sozlamalar › Integratsiyalar'da "
                                       "almashtirish mumkin.", 'code': 'linked_elsewhere'},
                            status=status.HTTP_409_CONFLICT)
        if not (user.telegram_linked and user.telegram_chat_id == tg['id']):
            user.telegram_chat_id = tg['id']
            user.telegram_linked = True
            user.telegram_username = str(tg.get('username') or '')[:64]
            user.save(update_fields=['telegram_chat_id', 'telegram_linked', 'telegram_username'])
            log_event('telegram_linked', actor=user, request=request, detail='mini app')
        return Response(MeSerializer(user).data)


class TelegramLinkView(generics.GenericAPIView):
    """Issues a single-use deep link (t.me/<bot>?start=<token>) valid for
    15 minutes — the bot links whichever chat redeems it first."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, *args, **kwargs):
        user = request.user
        user.telegram_link_tokens.filter(used_at__isnull=True).update(used_at=timezone.now())
        token = secrets.token_urlsafe(24)
        TelegramLinkToken.objects.create(user=user, token=token)
        return Response({
            'url': f'https://t.me/{settings.TELEGRAM_BOT_USERNAME}?start={token}',
            'expires_in': TelegramLinkToken.MAX_AGE_SECONDS,
        })


class TelegramUnlinkView(generics.GenericAPIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, *args, **kwargs):
        user = request.user
        user.telegram_linked = False
        user.telegram_chat_id = None
        user.telegram_username = ''
        user.save(update_fields=['telegram_linked', 'telegram_chat_id', 'telegram_username'])
        log_event('telegram_unlinked', actor=user, request=request)
        return Response(MeSerializer(user).data)


class AuditLogPagination(PageNumberPagination):
    page_size = 100


class AuditLogView(generics.ListAPIView):
    """Xavfsizlik jurnali — admin-level only (it shows IPs and logins)."""

    permission_classes = [IsAdminOrDevSuperuser]
    pagination_class = AuditLogPagination

    def get_queryset(self):
        qs = AuditLog.objects.all()
        action_filter = self.request.query_params.get('action')
        if action_filter:
            qs = qs.filter(action=action_filter)
        q = (self.request.query_params.get('q') or '').strip()
        if q:
            qs = qs.filter(Q(actor_label__icontains=q) | Q(detail__icontains=q) | Q(ip__startswith=q))
        return qs

    def list(self, request, *args, **kwargs):
        page = self.paginate_queryset(self.get_queryset())
        rows = [
            {
                'id': e.id, 'created_at': e.created_at, 'action': e.action, 'actor': e.actor_label,
                'actor_id': e.actor_id, 'detail': e.detail, 'ip': e.ip, 'user_agent': e.user_agent,
            }
            for e in page
        ]
        return self.get_paginated_response(rows)


class UserAdminViewSet(viewsets.ReadOnlyModelViewSet):
    """Admin/dev-superuser user management: approve, block, reject
    (delete), promote/demote — mirrors the write branches of
    firestore.rules' users/{uid} rule.

    Student accounts are left out of the list unless ?role=student is
    asked for — there are far more of them than staff, and they're
    managed per class from the learning app's student screens.
    """

    queryset = User.objects.all()
    serializer_class = UserSerializer

    def get_queryset(self):
        qs = User.objects.all()
        user = self.request.user
        role = self.request.query_params.get('role')
        if self.action == 'list':
            if role == User.Role.STUDENT and user.is_oversight:
                qs = qs.filter(role=User.Role.STUDENT)
            else:
                qs = qs.exclude(role=User.Role.STUDENT)
        elif not user.is_admin:
            qs = qs.exclude(role=User.Role.STUDENT)
        q = (self.request.query_params.get('q') or '').strip()
        if q:
            qs = qs.filter(Q(name__icontains=q) | Q(username__icontains=q) | Q(email__icontains=q))
        if self.action == 'list':
            from common.subjects import window, window_people

            qs = window_people(qs, window(self.request))  # the Fizika or STEAM window's staff
        return qs

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        if self.action == 'list' and self.request.user.is_authenticated and self.request.user.is_admin:
            page = getattr(self, '_page_for_presence', None)
            if page is not None:
                ctx['presence'] = presence_for(page)
        return ctx

    def list(self, request, *args, **kwargs):
        page = self.paginate_queryset(self.filter_queryset(self.get_queryset()))
        self._page_for_presence = page
        return self.get_paginated_response(self.get_serializer(page, many=True).data)

    def get_serializer_class(self):
        # Admin-level viewers additionally get telegram_chat_id (shown on
        # the admin panel's staff cards) — a plain teacher hitting this
        # same list/retrieve endpoint stays on the base UserSerializer.
        user = self.request.user
        if user.is_authenticated and user.is_admin:
            return AdminUserSerializer
        return UserSerializer

    def get_permissions(self):
        # Any approved user may list/view colleagues (name/photo/bday —
        # used for the home-page birthday notification and staff lists);
        # promote/demote are dev-superuser only (granting/revoking admin
        # rights); everything else just needs admin/dev-superuser.
        #
        # This override replaces DRF's default get_permissions(), so a
        # per-action @action(permission_classes=[...]) kwarg is silently
        # ignored unless handled here explicitly — promote/demote used to
        # declare IsDevSuperuser that way and it had no effect, letting any
        # plain admin promote/demote other admins.
        if self.action in ('list', 'retrieve'):
            return [IsApproved()]
        if self.action in ('promote', 'demote', 'set_boshliq', 'set_kuzatuvchi', 'edit_profile'):
            return [IsDevSuperuser()]
        return [IsAdminOrDevSuperuser()]

    def _guard_target(self, request, target: User):
        # A plain admin may never touch another admin or the dev superuser
        # — only the dev superuser can (mirrors: "plain admin -> only
        # non-admin target docs").
        if not request.user.is_dev_superuser and (target.is_admin or target.is_observer):
            raise PermissionDenied("Faqat dasturchi boshqa administratorni boshqara oladi.")

    def _label(self, target):
        return f"{target.name} ({target.login_name})"

    @action(detail=False, methods=['post'], url_path='create-staff')
    def create_staff(self, request):
        """New teacher / observer account made by an administrator — the
        login page no longer offers self-registration. The login is built
        from the name like a student's (first name + surname), the
        password is one-time: it has to be changed at the first sign-in."""
        from learning.student_accounts import unique_username

        from .profile import clean_first_name, clean_last_name, clean_phone, full_name, split_full_name

        data = request.data
        if 'first_name' not in data and data.get('name'):  # an older page sends one "Familiya Ism"
            first, last = split_full_name(data['name'])
        else:
            first, last = data.get('first_name'), data.get('last_name')
        errors = {}
        try:
            first = clean_first_name(first)
        except ValidationError as exc:
            errors['first_name'] = exc.detail
        try:
            last = clean_last_name(last)
        except ValidationError as exc:
            errors['last_name'] = exc.detail
        phone = str(data.get('phone') or '').strip()
        if phone:
            try:
                phone = clean_phone(phone)
            except ValidationError as exc:
                errors['phone'] = exc.detail
        if errors:
            raise ValidationError(errors)
        name = full_name(first, last)
        role = request.data.get('role') or User.Role.TEACHER
        if role not in (User.Role.TEACHER, User.Role.KUZATUVCHI, User.Role.MAKTAB):
            raise ValidationError({'role': "Faqat o'qituvchi, kuzatuvchi yoki maktab ma'muriyati yaratish mumkin."})
        manager_school = None
        if role == User.Role.MAKTAB:
            from schools.models import School, SchoolManager

            manager_school = School.objects.filter(pk=request.data.get('school')).first()
            if manager_school is None:
                raise ValidationError({'school': "Maktab ma'muriyati uchun maktabni tanlang."})
            position = request.data.get('position') or SchoolManager.Position.DIREKTOR
            if position not in SchoolManager.Position.values:
                raise ValidationError({'position': "Noma'lum lavozim."})
        if role == User.Role.KUZATUVCHI and not request.user.is_dev_superuser:
            raise PermissionDenied("Kuzatuvchini faqat dasturchi yarata oladi.")
        email = str(request.data.get('email') or '').strip().lower() or None
        if email:
            try:
                EmailValidator()(email)
            except DjangoValidationError:
                raise ValidationError({'email': "Email noto'g'ri."})
            if User.objects.filter(email__iexact=email).exists():
                raise ValidationError({'email': "Bu email bilan hisob allaqachon bor."})
        subjects = self._picked_subjects(request) if role == User.Role.TEACHER else []
        password = generate_readable_password()
        user = User.objects.create_user(
            email=email, password=password, name=name, first_name=first, last_name=last, role=role,
            username=unique_username(name), approved=True, must_change_password=True,
            phone=phone, subjects=subjects,
        )
        if manager_school is not None:
            SchoolManager.objects.create(school=manager_school, user=user, position=position)
        log_event('staff_created', actor=request.user, request=request, detail=f'{user.name} ({user.username})')
        notify_admin_action(request.user, f"Yangi xodim hisobini yaratdi: {self._label(user)}")
        admins = [u for u in User.objects.filter(is_active=True).exclude(pk__in=[request.user.pk, user.pk]) if u.is_admin]
        notify(admins, NotifyKind.JAMOA, f"Jamoaga yangi xodim qo'shildi: {user.name}", user.get_role_display(), '/admin',
               channels=('app', 'email'))
        return Response({'id': user.id, 'name': user.name, 'login': user.username, 'email': user.email,
                         'role': user.role, 'password': password}, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'], url_path='edit-profile')
    def edit_profile(self, request, pk=None):
        """The developer corrects anyone's details: first name, surname,
        phone, birth date and login (accounts/profile.py rules; phone and
        birth date may be left empty here — a profile owner can't)."""
        from .profile import clean_bday, clean_first_name, clean_last_name, clean_phone

        target = self.get_object()
        data, errors, changed = request.data, {}, []

        def take(field, rule, value):
            try:
                setattr(target, field, rule(value))
                changed.append(field)
            except ValidationError as exc:
                errors[field] = exc.detail

        if 'first_name' in data:
            take('first_name', clean_first_name, data['first_name'])
        if 'last_name' in data:
            take('last_name', clean_last_name, data['last_name'])
        if 'phone' in data:
            take('phone', lambda v: clean_phone(v) if str(v or '').strip() else '', data['phone'])
        if 'bday' in data:
            raw = str(data['bday'] or '').strip()
            day = parse_date(raw) if raw else None
            if raw and day is None:
                errors['bday'] = ["Tug'ilgan sanani to'g'ri kiriting."]
            else:
                take('bday', lambda v: clean_bday(v) if v else None, day)
        login = str(data.get('login') or '').strip().lower() if 'login' in data else None
        if login is not None and login != (target.username or ''):
            if not STAFF_LOGIN_RE.fullmatch(login):
                errors['login'] = ["Login 3–30 ta lotin harfi, raqam, nuqta yoki pastki chiziqdan iborat bo'lsin va harf bilan boshlansin."]
            elif User.objects.filter(Q(username__iexact=login) | Q(previous_username__iexact=login)).exclude(pk=target.pk).exists():
                errors['login'] = ["Bu login band."]
            else:
                if target.username:
                    target.previous_username = target.username
                    changed.append('previous_username')
                target.username = login
                changed.append('username')
        if errors:
            raise ValidationError(errors)
        if changed:
            target.save(update_fields=list({*changed, 'name'}))
            log_event('profile_edited', actor=request.user, request=request, detail=f'{target.name}: {", ".join(sorted(set(changed)))}')
        return Response(AdminUserSerializer(target).data)

    @action(detail=True, methods=['post'], url_path='set-login')
    def set_login(self, request, pk=None):
        """A staff member's login chosen by an administrator (the generated
        one is first name + surname). The old login keeps working, like a
        regenerated student login, and the sign-in tells which is new. An
        administrator may change their own login as well."""
        target = self.get_object()
        if target.pk != request.user.pk:
            self._guard_target(request, target)
        if target.is_student:
            raise PermissionDenied("O'quvchi logini o'quvchilar bo'limida o'zgartiriladi.")
        login = str(request.data.get('login') or '').strip().lower()
        if not STAFF_LOGIN_RE.fullmatch(login):
            raise ValidationError({'login': "Login 3–30 ta lotin harfi, raqam, nuqta yoki pastki chiziqdan iborat "
                                            "bo'lsin va harf bilan boshlansin."})
        old = target.username
        if login != old:
            if User.objects.filter(Q(username__iexact=login) | Q(previous_username__iexact=login)).exclude(pk=target.pk).exists():
                raise ValidationError({'login': "Bu login band."})
            target.username = login
            fields = ['username']
            if old:
                target.previous_username = old
                fields.append('previous_username')
            target.save(update_fields=fields)
            log_event('login_changed', actor=request.user, request=request, detail=f'{target.name}: {old or "—"} → {login}')
            notify_admin_action(request.user, f"Loginini o'zgartirdi: {target.name} ({old or '—'} → {login})")
        return Response(AdminUserSerializer(target).data)

    def _picked_subjects(self, request):
        from common.subjects import clean_subjects

        try:
            return clean_subjects(request.data.get('subjects'))
        except ValueError as exc:
            raise ValidationError({'subjects': [str(exc)]})

    @action(detail=True, methods=['post'], url_path='set-subjects')
    def set_subjects(self, request, pk=None):
        """POST {subjects: ['fizika', 'steam']} — the fan(s) this person is
        pointed to: their lessons, library and courses follow it. An empty
        list clears it (they see both again)."""
        from common.subjects import label

        target = self.get_object()
        self._guard_target(request, target)
        picked = self._picked_subjects(request)
        before = list(target.subjects or [])
        if picked != before:
            target.subjects = picked
            target.save(update_fields=['subjects'])
            notify_admin_action(request.user, f"Fanini belgiladi: {self._label(target)} — {label(before)} → {label(picked)}")
            if picked:
                notify(target, NotifyKind.TIZIM, 'Fan biriktirildi', f"Sizning faningiz: {label(picked)}.", '/lessons')
        return Response(AdminUserSerializer(target).data)

    @action(detail=True, methods=['post'])
    def approve(self, request, pk=None):
        target = self.get_object()
        self._guard_target(request, target)
        # the fan(s) can be picked in the same step (Tasdiq kutmoqda)
        if 'subjects' in request.data:
            target.subjects = self._picked_subjects(request)
        target.approved = True
        target.save(update_fields=['approved', 'subjects'])
        from common.subjects import label

        extra = f" — fan: {label(target.subjects)}" if target.subjects else ''
        notify_admin_action(request.user, f"Foydalanuvchini tasdiqladi: {self._label(target)}{extra}")
        notify(target, NotifyKind.TIZIM, 'Hisobingiz tasdiqlandi', 'Endi platformaning barcha bo\'limlaridan foydalanishingiz mumkin.', '/')
        return Response(UserSerializer(target).data)

    @action(detail=True, methods=['post'])
    def block(self, request, pk=None):
        target = self.get_object()
        self._guard_target(request, target)
        target.approved = False
        target.save(update_fields=['approved'])
        # Blocking must take effect now, not when the current access
        # token happens to expire.
        revoke_all_tokens(target)
        notify_admin_action(request.user, f"Foydalanuvchini bloklashi: {self._label(target)}")
        return Response(UserSerializer(target).data)

    @action(detail=True, methods=['post'])
    def reject(self, request, pk=None):
        """Turn a sign-up down — the account is deleted. One with work on it
        (a journal, pupils, a timetable, reports...) never is: a teacher who
        left is blocked, and their classes go to a successor through the
        school's page (accounts/keep.py)."""
        from .keep import work_kept_by

        target = self.get_object()
        self._guard_target(request, target)
        kept = work_kept_by(target)
        if kept:
            raise ValidationError({'detail': "Bu hisobda ma'lumotlar bor (" + ', '.join(kept) + ") — u o'chirilmaydi. "
                                             "Ketgan o'qituvchini «Bloklash» bilan qoldiring; sinflarini maktab sahifasida "
                                             "boshqa o'qituvchiga o'tkazish mumkin."})
        label = self._label(target)
        target.delete()
        notify_admin_action(request.user, f"Foydalanuvchini rad etdi: {label}")
        return Response(status=status.HTTP_204_NO_CONTENT)

    def _set_role(self, request, role, verb):
        target = self.get_object()
        if target.is_student:
            raise PermissionDenied("O'quvchi hisobining roli o'zgartirilmaydi.")
        old_role = target.get_role_display()
        target.role = role
        target.approved = True
        target.save(update_fields=['role', 'approved'])
        notify_admin_action(
            request.user,
            f"{verb}: {self._label(target)}\n• Roli: {old_role} → {target.get_role_display()}",
        )
        return Response(UserSerializer(target).data)

    @action(detail=True, methods=['post'])
    def promote(self, request, pk=None):
        return self._set_role(request, User.Role.ADMIN, "Administrator qildi")

    @action(detail=True, methods=['post'], url_path='set-boshliq')
    def set_boshliq(self, request, pk=None):
        return self._set_role(request, User.Role.BOSHLIQ, "Rahbar qildi")

    @action(detail=True, methods=['post'], url_path='set-kuzatuvchi')
    def set_kuzatuvchi(self, request, pk=None):
        return self._set_role(request, User.Role.KUZATUVCHI, "Kuzatuvchi qildi")

    @action(detail=True, methods=['post'])
    def demote(self, request, pk=None):
        target = self.get_object()
        if target.is_student:
            raise PermissionDenied("O'quvchi hisobining roli o'zgartirilmaydi.")
        old_role = target.get_role_display()
        target.role = User.Role.TEACHER
        target.save(update_fields=['role'])
        notify_admin_action(request.user, f"O'qituvchi darajasiga tushirdi: {self._label(target)}\n• Roli: {old_role} → {target.get_role_display()}")
        return Response(UserSerializer(target).data)

    @action(detail=True, methods=['post'], url_path='reset-password')
    def reset_password(self, request, pk=None):
        """Admin-initiated reset — the fallback when self-service reset
        (Telegram code) isn't available for this person. The generated
        password must be changed at first login."""
        target = self.get_object()
        self._guard_target(request, target)
        new_password = generate_readable_password()
        target.set_password(new_password)
        target.must_change_password = True
        target.failed_login_count = 0
        target.locked_until = None
        target.save(update_fields=['password', 'must_change_password', 'failed_login_count', 'locked_until'])
        revoke_all_tokens(target)
        notify_admin_action(request.user, f"Parolini tiklab berdi: {self._label(target)}")
        return Response({'password': new_password})

    @action(detail=True, methods=['post'])
    def unlock(self, request, pk=None):
        target = self.get_object()
        self._guard_target(request, target)
        target.failed_login_count = 0
        target.locked_until = None
        target.save(update_fields=['failed_login_count', 'locked_until'])
        notify_admin_action(request.user, f"Hisob blokini ochdi: {self._label(target)}")
        return Response(AdminUserSerializer(target).data)
