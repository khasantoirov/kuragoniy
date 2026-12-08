"""
/start <token> and /stop — account linking, ported from the old bot/index.js.
Writes directly to the Django ORM (same db.sqlite3 file as the web app,
WAL mode enabled — see config/settings/base.py DATABASES).

The deep-link payload is a single-use TelegramLinkToken issued by
POST /api/accounts/me/telegram-link/, never the raw user id: ids are
visible to colleagues, and a linked chat receives password-reset codes.
"""

import html
import logging
from datetime import timedelta

from aiogram import F, Router
from aiogram.filters import CommandStart, Command
from aiogram.types import (
    CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, Message, ReplyKeyboardMarkup,
)
from asgiref.sync import sync_to_async
from django.db import transaction
from django.utils import timezone

from accounts import phone_auth
from accounts.models import TelegramLinkToken, User

from .library import LIBRARY_BUTTON_TEXT, SUPPORT_BUTTON_TEXT, main_menu_keyboard
from .parents import START_PREFIX as PARENT_PREFIX, link_code

logger = logging.getLogger(__name__)
router = Router(name="linking")


@sync_to_async
def _link_account(token: str, chat_id: int, username: str | None) -> bool:
    if not token:
        return False
    fresh_after = timezone.now() - timedelta(seconds=TelegramLinkToken.MAX_AGE_SECONDS)
    with transaction.atomic():
        # Conditional update = atomic "claim": of two chats racing on the
        # same token, exactly one sees updated == 1.
        claimed = TelegramLinkToken.objects.filter(
            token=token, used_at__isnull=True, created_at__gte=fresh_after,
        ).update(used_at=timezone.now())
        if not claimed:
            return False
        link = TelegramLinkToken.objects.select_related('user').get(token=token)
        user = link.user
        previous = user.telegram_chat_id if user.telegram_linked else None
        User.objects.filter(pk=link.user_id).update(
            telegram_linked=True,
            telegram_chat_id=chat_id,
            telegram_username=username or "",
        )
    if previous and previous != chat_id:
        _warn_moved(user, previous)
    return True


def _warn_moved(user, previous_chat: int) -> None:
    """The account moved to another Telegram: the old one is told (it held
    the reset codes until now), the app's inbox keeps a record."""
    from common.audit import send_telegram_message
    from common.security import log_event
    from notifications.models import Kind
    from notifications.service import notify

    log_event('telegram_linked', actor=user, detail='bot · moved from another Telegram')
    send_telegram_message(previous_chat, (
        f"⚠️ {user.login_name} hisobi boshqa Telegram akkauntiga ulandi — xabarlar endi u yerga boradi.\n\n"
        "Agar buni siz qilmagan bo'lsangiz, darhol parolni almashtiring va ma'muriyatga xabar bering."
    ))
    notify(user, Kind.XAVFSIZLIK, "Telegram boshqa akkauntga almashtirildi",
           "Agar buni siz qilmagan bo'lsangiz, parolni almashtiring va ma'muriyatga xabar bering.",
           url='/settings/integrations', channels=('app',))


@sync_to_async
def _unlink_by_chat(chat_id: int) -> int:
    return User.objects.filter(telegram_chat_id=chat_id).update(
        telegram_linked=False, telegram_chat_id=None
    )


START_KEYBOARD = ReplyKeyboardMarkup(
    keyboard=[[KeyboardButton(text="📱 Raqamni yuborish", request_contact=True)],
              [KeyboardButton(text=LIBRARY_BUTTON_TEXT), KeyboardButton(text=SUPPORT_BUTTON_TEXT)]],
    resize_keyboard=True,
)

CONTACT_KEYBOARD = ReplyKeyboardMarkup(
    keyboard=[[KeyboardButton(text="📱 Raqamni yuborish", request_contact=True)]],
    resize_keyboard=True, one_time_keyboard=True,
)


@sync_to_async
def _claim_phone(link_token: str, chat_id: int, username: str | None) -> bool:
    return phone_auth.claim_from_bot(link_token, chat_id, username) is not None


@sync_to_async
def _contact(chat_id, phone, contact_user_id, from_user_id, username):
    status, v, code = phone_auth.contact_from_bot(chat_id, phone, contact_user_id, from_user_id, username)
    return status, (phone_auth.code_message(v, code) if code else None)


async def _start_phone(message: Message, link_token: str):
    """/start ph_<token> from the site's phone sign-in: ask for the number."""
    username = message.from_user.username if message.from_user else None
    if not await _claim_phone(link_token, message.chat.id, username):
        await message.answer("❌ Havola yaroqsiz yoki muddati o'tgan. Saytda raqamingizni qaytadan kiriting.")
        return
    await message.answer(
        "Telefon raqamingizni tasdiqlash uchun pastdagi «📱 Raqamni yuborish» tugmasini bosing.\n\n"
        "Raqam saytda kiritilgan raqam bilan bir xil bo'lishi kerak.",
        reply_markup=CONTACT_KEYBOARD,
    )


@router.message(F.contact)
async def contact_shared(message: Message):
    c = message.contact
    status, text = await _contact(message.chat.id, c.phone_number, c.user_id,
                                  message.from_user.id if message.from_user else None,
                                  message.from_user.username if message.from_user else None)
    if status == 'sent':
        await message.answer(text, reply_markup=main_menu_keyboard())
    elif status == 'not_own':
        await message.answer("Faqat o'zingizning raqamingizni yuboring — «📱 Raqamni yuborish» tugmasi orqali.",
                             reply_markup=CONTACT_KEYBOARD)
    elif status == 'mismatch':
        await message.answer("Bu raqam saytda kiritilgan raqamga mos kelmadi. Saytda raqamni tekshirib, qaytadan boshlang.",
                             reply_markup=main_menu_keyboard())
    else:
        # no sign-in waiting on the site: the number finds the account itself
        await _give_login(message, c)


@sync_to_async
def _account(chat_id, phone, contact_user_id, from_user_id, username):
    from accounts.bot_access import account_for_contact, login_message

    status, user, password = account_for_contact(chat_id, phone, contact_user_id, from_user_id, username)
    return status, (login_message(user, password) if status in ('login', 'new') else None)


NEW_PASSWORD = 'newpw'
NEW_PASSWORD_MARKUP = InlineKeyboardMarkup(inline_keyboard=[[
    InlineKeyboardButton(text="🔑 Yangi vaqtinchalik parol", callback_data=NEW_PASSWORD),
]])

ACCOUNT_REPLIES = {
    'none': "Bu raqam platformadagi hech bir akkauntga biriktirilmagan. Ma'muriyatga murojaat qiling — "
            "akkauntingizga shu raqamni yozib qo'yishadi.",
    'many': "Bu raqam bir nechta akkauntda turibdi. Ma'muriyatga murojaat qiling.",
    'pending': "Akkauntingiz hali tasdiqlanmagan. Ma'muriyat tasdiqlagach, qayta urinib ko'ring.",
    'elsewhere': "Akkauntingiz boshqa Telegram akkauntiga ulangan. O'sha Telegram'dan foydalaning "
                 "yoki ma'muriyatga murojaat qiling.",
}


async def _give_login(message: Message, c):
    status, text = await _account(message.chat.id, c.phone_number, c.user_id,
                                  message.from_user.id if message.from_user else None,
                                  message.from_user.username if message.from_user else None)
    if status == 'not_own':
        await message.answer("Faqat o'zingizning raqamingizni yuboring — «📱 Raqamni yuborish» tugmasi orqali.",
                             reply_markup=CONTACT_KEYBOARD, parse_mode=None)
    elif text:
        # the menu first (it replaces the contact button), then the login
        await message.answer("Hisobingiz shu Telegram'ga ulandi ✅", reply_markup=main_menu_keyboard(), parse_mode=None)
        await message.answer(text, parse_mode=None, reply_markup=NEW_PASSWORD_MARKUP if status == 'login' else None)
    else:
        await message.answer(ACCOUNT_REPLIES.get(status, "Akkaunt topilmadi."), reply_markup=main_menu_keyboard(),
                             parse_mode=None)


@sync_to_async
def _new_password(chat_id):
    from accounts.bot_access import login_message, new_password_for_chat

    user, password = new_password_for_chat(chat_id)
    return login_message(user, password) if user else None


@router.callback_query(F.data == NEW_PASSWORD)
async def new_password(query: CallbackQuery):
    text = await _new_password(query.message.chat.id) if query.message else None
    await query.answer()
    if query.message:
        await query.message.edit_reply_markup(reply_markup=None)
        await query.message.answer(text or "Bu Telegram hech bir akkauntga ulanmagan.", parse_mode=None)


@router.message(CommandStart(deep_link=True))
async def start_with_uid(message: Message, command):
    token = (command.args or '').strip()
    if token.startswith(phone_auth.LINK_PREFIX):
        await _start_phone(message, token[len(phone_auth.LINK_PREFIX):])
        return
    if token.startswith(PARENT_PREFIX):
        # a parent's slip (parents/): t.me/<bot>?start=p_<code>
        await link_code(message, token[len(PARENT_PREFIX):])
        return
    ok = await _link_account(token, message.chat.id, message.from_user.username if message.from_user else None)
    if ok:
        await message.answer("✅ Hisobingiz ulandi. Endi e'lonlarni shu yerda olasiz.", reply_markup=main_menu_keyboard())
    else:
        await message.answer(
            "❌ Havola yaroqsiz yoki muddati o'tgan (15 daqiqa amal qiladi). "
            "Platformada «Telegramni ulash» tugmasini qayta bosing."
        )


@sync_to_async
def _linked_name(chat_id: int) -> str | None:
    """The linked account's first name, or None when this chat has none."""
    user = User.objects.filter(telegram_chat_id=chat_id, telegram_linked=True, is_active=True).first()
    if user is None:
        return None
    return (user.first_name or user.get_full_name() or user.username or '').strip() or user.username


@router.message(CommandStart())
async def start_plain(message: Message):
    name = await _linked_name(message.chat.id)
    if name:
        await message.answer(
            f"Salom, {html.escape(name)}! Hisobingiz shu Telegram'ga ulangan ✅\n\n"
            "🚀 <b>Ochish</b> (pastda chapda) — platforma shu yerning o'zida, parolsiz\n"
            "📅 <b>Bugungi darslarim</b> — bugungi jadvalingiz\n"
            "📚 <b>Kutubxona</b> — darsliklar va qo'llanmalar\n"
            "🛠 <b>Texnik yordam</b> — dasturchi bilan bog'lanish",
            reply_markup=main_menu_keyboard(),
        )
        return
    await message.answer(
        "Assalomu alaykum! Bu kuragoniy.uz — KO'RAGONIY EDU platformasining rasmiy boti.\n\n"
        "👩‍🏫 O'qituvchilar: pastdagi «📱 Raqamni yuborish» tugmasini bosing. Raqamingiz platformadagi "
        "tasdiqlangan akkauntga tegishli bo'lsa, login va parolingizni shu yerga yuboramiz.\n\n"
        "👨‍👩‍👧 Ota-onalar: o'qituvchi bergan farzandingiz kodini yuboring.",
        reply_markup=START_KEYBOARD, parse_mode=None,
    )


@sync_to_async
def _stop_parent(chat_id: int) -> int:
    from parents.services import stop as stop_parent

    return stop_parent(chat_id)


@router.message(Command("stop"))
async def stop(message: Message):
    n = await _unlink_by_chat(message.chat.id)
    kids = await _stop_parent(message.chat.id)
    said = []
    if n:
        said.append("Hisobingiz uzildi. E'lonlar endi kelmaydi.")
    if kids:
        said.append("Ota-ona xabarlari to'xtatildi.")
    await message.answer("\n".join(said) if said else "Ulangan hisob topilmadi.")
