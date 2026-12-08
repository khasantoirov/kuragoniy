"""🛠 Texnik yordam — a reply-keyboard button (both menus: handlers.START_KEYBOARD
and library.main_menu_keyboard) and /yordam: a short note with a button that
opens a chat with the developer (owner, 2026-12-08). Open to everyone, linked
or not — a teacher who can't sign in needs it most.

Registered before replies.router in main.py: that catch-all would otherwise
relay the button's text to the admins as a teacher's message."""

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message

from .library import SUPPORT_BUTTON_TEXT

router = Router(name="support")

DEV_URL = "https://t.me/HasanToirov"  # the same link as «Dasturchi» on the About page

SUPPORT_TEXT = (
    "🛠 Texnik yordam\n\n"
    "Bot yoki sayt bo'yicha savol va muammolar bo'yicha dasturchiga yozing. "
    "Iloji bo'lsa, skrinshot ham yuboring."
)


@router.message(F.text == SUPPORT_BUTTON_TEXT)
@router.message(Command("yordam"))
async def support(message: Message):
    await message.answer(
        SUPPORT_TEXT, parse_mode=None,
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="✍️ Dasturchiga yozish", url=DEV_URL),
        ]]),
    )
