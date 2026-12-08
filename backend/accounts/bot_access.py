"""@kuragoniybot: «📱 Raqamni yuborish» → the login (owner, 2026-12-08).

A staff member taps /start, shares their own Telegram number, and when an
approved, active account carries that number the bot links this chat to it
and gives the login. A temporary password comes with it when the account
has none the person could know yet (none at all, or the administration's
own temporary one); an account with a password of its own gets the login
only and a «Yangi vaqtinchalik parol» button. Every temporary password must
be changed at the first sign-in and ends all open sessions.

The number is Telegram's own (the contact must be the sender's), the same
proof the phone sign-in rests on (accounts/phone_auth.py). An account
already linked to another Telegram is not moved here.
"""

from common.security import generate_readable_password, log_event, revoke_all_tokens

from .models import User
from .phone_auth import users_with_phone


def _login(user) -> str:
    return user.username or user.email


def account_for_contact(chat_id: int, phone: str, contact_user_id, from_user_id, username: str | None):
    """(status, user, temporary password or None). Status: 'not_own' |
    'none' | 'many' | 'pending' | 'elsewhere' | 'login' | 'new'."""
    if not contact_user_id or contact_user_id != from_user_id:
        return 'not_own', None, None
    people = [u for u in users_with_phone(phone) if not u.is_student]
    if not people:
        return 'none', None, None
    if len(people) > 1:
        return 'many', None, None
    user = people[0]
    if not user.is_approved_effective:
        return 'pending', user, None
    if user.telegram_linked and user.telegram_chat_id and user.telegram_chat_id != chat_id:
        return 'elsewhere', user, None
    User.objects.filter(pk=user.pk).update(telegram_linked=True, telegram_chat_id=chat_id,
                                           telegram_username=(username or user.telegram_username or '')[:64])
    user.refresh_from_db()
    if not user.has_usable_password() or user.must_change_password:
        return 'new', user, issue_temp_password(user, why='first')
    return 'login', user, None


def issue_temp_password(user, *, why: str = 'asked') -> str:
    password = generate_readable_password()
    user.set_password(password)
    user.must_change_password = True
    user.failed_login_count = 0
    user.locked_until = None
    user.save(update_fields=['password', 'must_change_password', 'failed_login_count', 'locked_until'])
    revoke_all_tokens(user)
    log_event('bot_temp_password', actor=user, detail=f'Telegram · {why}')
    if why == 'asked':
        from notifications.models import Kind
        from notifications.service import notify

        notify(user, Kind.XAVFSIZLIK, 'Telegram orqali vaqtinchalik parol olindi',
               "Agar buni siz qilmagan bo'lsangiz, ma'muriyatga darhol xabar bering.",
               url='/settings/profile?tab=security', channels=('app',))
    return password


def new_password_for_chat(chat_id: int):
    """«Yangi vaqtinchalik parol»: only for the account linked to this chat."""
    user = User.objects.filter(telegram_chat_id=chat_id, telegram_linked=True, is_active=True).first()
    if user is None or user.is_student or not user.is_approved_effective:
        return None, None
    return user, issue_temp_password(user)


def login_message(user, password: str | None) -> str:
    lines = [f"✅ Hisobingiz topildi: {user.name}", '', f"Login: {_login(user)}"]
    if password:
        lines += [f"Vaqtinchalik parol: {password}", '',
                  "kuragoniy.uz'ga shu login va parol bilan kiring — birinchi kirishda parolni o'zingiz almashtirasiz. "
                  "Parolni hech kimga bermang."]
    else:
        lines += ['', "Parolingiz bilan kiring. Parolni unutgan bo'lsangiz, pastdagi tugmani bosing."]
    lines += ['', "Platformani shu yerda ochish: pastda chapdagi «Ochish»."]
    return '\n'.join(lines)
