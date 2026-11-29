"""JWT authentication + a central, role-based portal gate.

Every DRF view authenticates through this class (DEFAULT_AUTHENTICATION_
CLASSES), so the checks below apply even to an endpoint whose own
permission_classes forgot about a role — a second line of defence behind
the per-view permissions in common/permissions.py:

  * revoked sessions: any token issued before user.tokens_valid_after
    (password change/reset, block, "log out everywhere") is refused;
  * students: only the student-portal prefixes are reachable at all;
  * Kuzatuvchi (observer): read-only everywhere except their own profile;
  * must_change_password: nothing but the profile/password endpoints until
    the generated password has been replaced;
  * Dasturchi → Rol (X-View-As-User, common/viewas.py): the developer's
    request runs as the viewed account, read-only.
"""

from rest_framework.exceptions import AuthenticationFailed, PermissionDenied
from rest_framework.permissions import SAFE_METHODS
from rest_framework_simplejwt.authentication import JWTAuthentication

from . import viewas
from .presence import touch
from .security import token_predates_revocation

STUDENT_ALLOWED_PREFIXES = (
    '/api/auth/',
    '/api/accounts/me/',
    '/api/student/',
    '/api/common/modules/',  # which sections the portal shows
    '/api/common/protection-event/',  # the screenshot guard's report
    '/api/games/play/',
    '/api/games/mini/',
    '/api/push/',
)
SELF_SERVICE_PREFIXES = ('/api/auth/', '/api/accounts/me/', '/api/push/', '/api/notifications/',
                         '/api/common/protection-event/', '/api/help/tickets/',
                         '/api/kits/requests/', '/api/shop/orders/',
                         # Dars kuzatuvi: the Kuzatuvchi observes too (observations/views.py decides)
                         '/api/observations/')
PASSWORD_CHANGE_PREFIXES = ('/api/auth/', '/api/accounts/me/')


def enforce_portal(user, path: str, method: str, viewing: bool = False) -> None:
    # (looking through someone: their pending password change isn't the developer's)
    if (not viewing and getattr(user, 'must_change_password', False)
            and not path.startswith(PASSWORD_CHANGE_PREFIXES)):
        raise PermissionDenied("Avval vaqtinchalik parolni o'zgartiring.", code='password_change_required')
    if getattr(user, 'is_student', False) and not path.startswith(STUDENT_ALLOWED_PREFIXES):
        raise PermissionDenied("Bu bo'lim o'quvchilar uchun emas.", code='wrong_portal')
    if (
        getattr(user, 'is_observer', False)
        and method not in SAFE_METHODS
        and not path.startswith(SELF_SERVICE_PREFIXES)
    ):
        raise PermissionDenied("Kuzatuvchi faqat ko'ra oladi.", code='read_only_role')
    if (
        getattr(user, 'is_school_admin', False)
        and method not in SAFE_METHODS
        and not path.startswith(SELF_SERVICE_PREFIXES)
    ):
        raise PermissionDenied("Maktab ma'muriyati faqat ko'ra oladi.", code='read_only_role')


class RoleAwareJWTAuthentication(JWTAuthentication):
    def get_user(self, validated_token):
        user = super().get_user(validated_token)
        if token_predates_revocation(user, validated_token.get('iat')):
            raise AuthenticationFailed("Sessiya bekor qilingan, qaytadan kiring.", code='token_revoked')
        return user

    def authenticate(self, request):
        result = super().authenticate(request)
        if result is None:
            return None
        user, token = result
        key = request.META.get(viewas.HEADER)
        if key and user.is_dev_superuser and not request.path.startswith(viewas.EXEMPT_PREFIXES):
            viewed = viewas.resolve(user, key)
            if viewed is None:
                raise PermissionDenied("Bu ko'rinish endi yo'q — rolni qayta tanlang.", code='view_gone')
            if request.method not in SAFE_METHODS:
                raise PermissionDenied(viewas.MESSAGE, code='view_only')
            enforce_portal(viewed, request.path, request.method, viewing=True)
            touch(user)  # the developer is the one online, not the viewed person
            return viewed, token
        enforce_portal(user, request.path, request.method)
        touch(user)
        return result
