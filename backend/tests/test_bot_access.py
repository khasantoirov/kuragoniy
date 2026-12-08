"""@kuragoniybot «📱 Raqamni yuborish» → login (accounts/bot_access.py, owner
2026-12-08): an approved account with that number gets this chat and its
login; a temporary password when it has none of its own yet."""

import pytest

from accounts.bot_access import account_for_contact, login_message, new_password_for_chat
from accounts.models import User

pytestmark = pytest.mark.django_db
TG = 5001


def contact(phone, chat=TG, who=TG):
    return account_for_contact(chat, phone, who, who, 'tg_name')


def test_only_ones_own_number(teacher):
    assert contact('+998 90 123 45 67', who=None)[0] == 'not_own'
    assert account_for_contact(TG, '998901234567', 1, 2, '')[0] == 'not_own'


def test_new_account_gets_login_and_temporary_password(teacher):
    teacher.phone, teacher.must_change_password = '90 123-45-67', True
    teacher.save()
    status, user, password = contact('+998901234567')
    assert status == 'new' and user == teacher and password
    teacher.refresh_from_db()
    assert teacher.telegram_chat_id == TG and teacher.telegram_linked
    assert teacher.check_password(password) and teacher.must_change_password
    text = login_message(teacher, password)
    assert f'Login: {teacher.username or teacher.email}' in text and password in text


def test_own_password_is_kept_until_asked(teacher):
    teacher.phone = '998901234567'
    teacher.set_password('Own-Secret-2026')
    teacher.must_change_password = False
    teacher.save()
    status, _, password = contact('998901234567')
    assert status == 'login' and password is None
    teacher.refresh_from_db()
    assert teacher.check_password('Own-Secret-2026')
    # «Yangi vaqtinchalik parol» — only from the linked chat
    assert new_password_for_chat(9999) == (None, None)
    user, new = new_password_for_chat(TG)
    user.refresh_from_db()
    assert user.check_password(new) and user.must_change_password


def test_unknown_unapproved_shared_or_linked_elsewhere(teacher, unapproved_teacher, make_user):
    assert contact('998900000000')[0] == 'none'
    unapproved_teacher.phone = '998911111111'
    unapproved_teacher.save()
    assert contact('998911111111')[0] == 'pending'
    other = make_user('t2@x.uz', approved=True)
    for u in (teacher, other):
        u.phone = '998922222222'
        u.save()
    assert contact('998922222222')[0] == 'many'
    other.phone = ''
    other.save()
    User.objects.filter(pk=teacher.pk).update(telegram_linked=True, telegram_chat_id=777)
    assert contact('998922222222')[0] == 'elsewhere'
    teacher.refresh_from_db()
    assert teacher.telegram_chat_id == 777
