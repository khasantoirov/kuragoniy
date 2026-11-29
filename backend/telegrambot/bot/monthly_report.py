"""Rahbarga oylik hisobot (schools/monthly_report.py) — on the 1st of each
month, from 08:00 Tashkent time, the previous month's PDF goes to every
linked Rahbar (role boshliq) and Admin; one pointed to a fan gets that fan's
sections only. A 1st the bot was down for is caught up within the first
week; BotMeta remembers the month so it goes once.
"""

import asyncio
import logging
from datetime import time

from aiogram import Bot
from aiogram.types import BufferedInputFile
from asgiref.sync import sync_to_async
from django.utils import timezone

from telegrambot.models import BotMeta

logger = logging.getLogger(__name__)

META_KEY = 'monthly_report'
SEND_FROM = time(8, 0)
CATCH_UP_DAYS = 7
CHECK_EVERY_SECONDS = 30 * 60


def _prepare_if_due_sync(now=None):
    """(caption, filename, [(chat id, pdf bytes), ...]) when the last
    month's report is due, else None."""
    from accounts.models import User
    from common.subjects import assigned
    from schools.monthly_report import FANS, build_pdf, filename, month_title, previous_month

    now = timezone.localtime(now)
    if now.day > CATCH_UP_DAYS or now.time() < SEND_FROM:
        return None
    y, m = previous_month(now.date())
    key = f'{y}-{m:02d}'
    meta, _ = BotMeta.objects.get_or_create(key=META_KEY, defaults={'value': {}})
    if meta.value.get('month') == key:
        return None
    people = list(User.objects.filter(is_active=True, telegram_linked=True, role__in=[User.Role.BOSHLIQ, User.Role.ADMIN])
                  .exclude(telegram_chat_id__isnull=True))
    if not people:
        return None  # not marked: goes once someone links Telegram (this week)
    pdfs, out, chats = {}, [], set()
    for user in people:
        if user.telegram_chat_id in chats:
            continue
        chats.add(user.telegram_chat_id)
        fans = tuple(f for f in FANS if f in (assigned(user) or FANS))
        if fans not in pdfs:
            pdfs[fans] = build_pdf(y, m, fans)
        if pdfs[fans]:
            out.append((user.telegram_chat_id, pdfs[fans]))
    meta.value = {'month': key, 'at': timezone.now().isoformat(), 'sent': len(out)}
    meta.save(update_fields=['value'])
    return f"📊 Oylik hisobot — {month_title(y, m)}", filename(y, m), out


_prepare_if_due = sync_to_async(_prepare_if_due_sync)


async def watch_monthly_report(bot: Bot):
    logger.info("Monthly report scheduler started (the 1st of each month, from %s)", SEND_FROM)
    while True:
        try:
            due = await _prepare_if_due()
            if due:
                caption, name, deliveries = due
                for chat_id, pdf in deliveries:
                    try:
                        await bot.send_document(chat_id, BufferedInputFile(pdf, filename=name), caption=caption)
                    except Exception:
                        logger.exception("Failed to send the monthly report to chat %s", chat_id)
                logger.info("Monthly report sent: %s to %s chats", name, len(deliveries))
        except Exception:
            logger.exception("Monthly report check failed, will retry")
        await asyncio.sleep(CHECK_EVERY_SECONDS)
