"""Ota-onalar in the bot (parents/): a parent sends the pupil's code from
the teacher's slip — as a message, or through t.me/<bot>?start=p_<code> —
and follows that pupil from then on. /stop ends it (handlers.py). No
platform account is involved; wrong codes are limited per chat."""

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import Message
from asgiref.sync import sync_to_async
from django.core.cache import cache

router = Router(name="parents")

START_PREFIX = 'p_'
MAX_TRIES, TRIES_WINDOW = 10, 3600

HELP = (
    "👨‍👩‍👧 Ota-onalar uchun\n\n"
    "Farzandingizning Fizika yoki STEAM baholari va davomatini shu yerda olish uchun o'qituvchi bergan "
    "8 belgili kodni yuboring (masalan: K7QM-3XPA).\n\n"
    "Har shanba kechqurun haftalik hisobot, darsga kelmagan kuni esa o'sha kuni xabar keladi. "
    "To'xtatish: /stop"
)


@sync_to_async
def _link(code, chat_id, name, username):
    from parents.services import link, pupil_line

    status, student = link(code, chat_id, name, username)
    return status, (student.full_name if student else ''), (pupil_line(student) if student else '')


def _tries(chat_id) -> int:
    key = f'ke:parents:tries:{chat_id}'
    cache.add(key, 0, TRIES_WINDOW)
    try:
        return cache.incr(key)
    except ValueError:
        return 1


async def link_code(message: Message, code: str):
    chat_id = message.chat.id
    if (cache.get(f'ke:parents:tries:{chat_id}') or 0) >= MAX_TRIES:
        await message.answer("Juda ko'p noto'g'ri urinish. Bir soatdan keyin qayta urinib ko'ring.", parse_mode=None)
        return
    user = message.from_user
    name = ' '.join(x for x in (user.first_name if user else '', user.last_name if user else '') if x)
    status, pupil, line = await _link(code, chat_id, name, user.username if user else '')
    if status == 'bad':
        _tries(chat_id)
        await message.answer("❌ Bunday kod topilmadi. Kodni o'qituvchi bergan varaqdan tekshirib, qayta yuboring.",
                             parse_mode=None)
    elif status == 'full':
        await message.answer("Bu o'quvchiga ulanishlar soni to'lgan. O'qituvchiga murojaat qiling.", parse_mode=None)
    elif status == 'again':
        await message.answer(f"Siz allaqachon ulangansiz: {pupil}\n{line}", parse_mode=None)
    else:
        await message.answer(
            f"✅ Ulandingiz: {pupil}\n{line}\n\n"
            "Har shanba kechqurun haftalik baho va davomat, darsga kelmagan kuni esa o'sha kuni xabar keladi. "
            "Boshqa farzandingiz bo'lsa, uning kodini ham yuboring. To'xtatish: /stop",
            parse_mode=None,
        )


@router.message(Command("ota"))
async def parents_help(message: Message):
    await message.answer(HELP, parse_mode=None)


def _is_code(text) -> bool:
    from parents.services import looks_like_code

    return looks_like_code(text)


@router.message(F.text.func(_is_code))
async def code_message(message: Message):
    await link_code(message, message.text)
