"""Sends a full lessons+experiments JSON export to every linked
admin/dev-superuser (not boshliq — this backup is admin-only) every day at
00:00 Tashkent time (owner, 2026-11-29; it used to be "24 hours after the
last one", which drifted to whenever the bot had restarted) — a lightweight, always up to date backup of the platform's
actual teaching content (the labor-intensive part to recreate),
independent of the full-database /backup
command (backup_commands.py) which is on-demand and admin-triggered only,
and of lessons.signals.backup_lessons_on_change's on-edit trigger (fires
immediately per change; this one guarantees a backup exists even on a day
with no edits at all).

The export (lessons.backup.build_lessons_backup, shared with the on-edit
trigger) matches AdminPage.tsx's "Darslarni eksport (JSON)" button exactly
(both are just LessonSerializer output), so the file this sends can be fed
straight back into "Darslarni import qilish" if content ever needs
restoring.
"""

import asyncio
import logging
from datetime import datetime, timedelta

from aiogram import Bot
from aiogram.types import BufferedInputFile
from asgiref.sync import sync_to_async
from django.db.models import Q
from django.utils import timezone

from telegrambot.models import BotMeta

logger = logging.getLogger(__name__)

META_KEY = 'lessons_backup'
CHECK_EVERY_SECONDS = 60 * 60  # at least hourly (a retry when nobody was linked yet)


def _due(last_at_raw: str | None, now) -> bool:
    """Once a calendar day (TIME_ZONE, Asia/Tashkent), from 00:00: due when
    the last one went out before today's midnight. A midnight the bot was
    down for is caught up as soon as it is back."""
    if not last_at_raw:
        return True
    last = timezone.localtime(datetime.fromisoformat(last_at_raw))
    return last.date() < timezone.localtime(now).date()


def seconds_to_next_check(now=None) -> float:
    """Until the next midnight (+5 s, so it is surely "tomorrow"), at most
    an hour."""
    now = timezone.localtime(now)
    midnight = (now + timedelta(days=1)).replace(hour=0, minute=0, second=5, microsecond=0)
    return max(1.0, min(float(CHECK_EVERY_SECONDS), (midnight - now).total_seconds()))


def _prepare_if_due_sync(now=None):
    """Returns (json_bytes, filename, [chat_id, ...]) if a backup is due
    right now, or (None, None, None) if today's has gone out already. A
    missing BotMeta row (first ever run) counts as due."""
    from accounts.models import User
    from lessons.backup import build_lessons_backup

    meta, _ = BotMeta.objects.get_or_create(key=META_KEY, defaults={'value': {}})
    now = now or timezone.now()
    if not _due(meta.value.get('at'), now):
        return None, None, None

    recipients = list(
        User.objects.filter(telegram_linked=True)
        .filter(Q(is_dev_superuser=True) | Q(role=User.Role.ADMIN))
        .exclude(telegram_chat_id__isnull=True)
        .values_list('telegram_chat_id', flat=True)
    )
    if not recipients:
        # Nothing to send to — don't mark as sent, so it's retried once
        # someone actually links a Telegram account.
        return None, None, None

    payload, filename = build_lessons_backup()

    meta.value = {'at': now.isoformat()}
    meta.save(update_fields=['value'])

    return payload, filename, recipients


_prepare_if_due = sync_to_async(_prepare_if_due_sync)


async def watch_lessons_backup(bot: Bot):
    logger.info("Lessons backup scheduler started (every day at 00:00)")
    while True:
        try:
            payload, filename, recipients = await _prepare_if_due()
            if payload:
                caption = f"🗂 Darslar zaxirasi — {len(recipients)} ta qabul qiluvchi"
                for chat_id in recipients:
                    try:
                        await bot.send_document(
                            chat_id,
                            BufferedInputFile(payload, filename=filename),
                            caption=caption,
                        )
                    except Exception:
                        logger.exception("Failed to send lessons backup to chat %s", chat_id)
        except Exception:
            logger.exception("Lessons backup check failed, will retry next interval")
        await asyncio.sleep(seconds_to_next_check())
