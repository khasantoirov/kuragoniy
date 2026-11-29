"""Ota-onalar' messages (parents/): every few minutes —

  * a pupil marked absent today (kelmadi / kirmadi) — once per pupil row
    and day, between 08:00 and 21:00, and only when the mark has stood for
    ABSENT_DELAY (a teacher's quick correction isn't sent);
  * on Saturday from 18:00 (a missed Saturday: on Sunday from 08:00) the
    week Monday–Saturday, once per pupil row, when the class had lessons.

ParentNotice remembers what went out; a parent who blocked the bot is
switched off.
"""

import asyncio
import logging
from datetime import time, timedelta

from aiogram import Bot
from aiogram.exceptions import TelegramForbiddenError
from asgiref.sync import sync_to_async
from django.core.cache import cache
from django.db import IntegrityError
from django.utils import timezone

logger = logging.getLogger(__name__)

CHECK_EVERY_SECONDS = 300
ABSENT_DELAY = 600
DAY_FROM, DAY_UNTIL = time(8, 0), time(21, 0)
WEEKLY_FROM = time(18, 0)


def absences_due(now=None) -> list[tuple[list[int], str]]:
    from journal.models import AttendanceEntry
    from parents.models import ParentNotice
    from parents.services import ABSENT, absence_text, chats_of

    now = timezone.localtime(now)
    today = now.date()
    if not DAY_FROM <= now.time() < DAY_UNTIL:
        return []
    entries = (AttendanceEntry.objects.filter(day__date=today, status__in=ABSENT, student__active=True,
                                              student__parent_links__active=True)
               .select_related('day', 'student__journal_class__partner_school', 'student__journal_class__teacher')
               .distinct())
    sent = set(ParentNotice.objects.filter(kind=ParentNotice.Kind.ABSENT, date=today).values_list('student_id', flat=True))
    out = []
    for e in entries:
        if e.student_id in sent:
            continue
        key = f'ke:parents:absent-seen:{e.id}'
        cache.add(key, now.timestamp(), 12 * 3600)
        first = cache.get(key)
        if first is None or now.timestamp() - first < ABSENT_DELAY:
            continue
        try:
            ParentNotice.objects.create(student_id=e.student_id, kind=ParentNotice.Kind.ABSENT, date=today)
        except IntegrityError:
            continue
        sent.add(e.student_id)
        out.append((chats_of(e.student), absence_text(e)))
    return out


def weekly_due(now=None) -> list[tuple[list[int], str]]:
    from journal.models import Student
    from parents.models import ParentNotice
    from parents.services import chats_of, weekly_text

    now = timezone.localtime(now)
    day = now.date()
    if day.weekday() == 5 and now.time() >= WEEKLY_FROM:
        saturday = day
    elif day.weekday() == 6 and now.time() >= DAY_FROM:
        saturday = day - timedelta(days=1)
    else:
        return []
    monday = saturday - timedelta(days=5)
    done = set(ParentNotice.objects.filter(kind=ParentNotice.Kind.WEEKLY, date=saturday).values_list('student_id', flat=True))
    students = (Student.objects.filter(active=True, parent_links__active=True).exclude(id__in=done)
                .select_related('journal_class__partner_school', 'journal_class__teacher').distinct())
    out = []
    for s in students:
        try:
            ParentNotice.objects.create(student=s, kind=ParentNotice.Kind.WEEKLY, date=saturday)
        except IntegrityError:
            continue
        text = weekly_text(s, monday, saturday)
        if text:  # no lesson that week: nothing to say
            out.append((chats_of(s), text))
    return out


@sync_to_async
def _due():
    return absences_due() + weekly_due()


@sync_to_async
def _blocked(chat_id: int):
    from parents.services import stop

    stop(chat_id)


async def watch_parents(bot: Bot):
    logger.info("Parents' messages started (every %ss)", CHECK_EVERY_SECONDS)
    while True:
        try:
            for chats, text in await _due():
                for chat_id in chats:
                    try:
                        await bot.send_message(chat_id, text, parse_mode=None)
                    except TelegramForbiddenError:
                        await _blocked(chat_id)  # the parent blocked the bot
                    except Exception:
                        logger.exception("Failed to send a parent message to chat %s", chat_id)
                    await asyncio.sleep(0.05)
        except Exception:
            logger.exception("Parents' messages check failed, will retry")
        await asyncio.sleep(CHECK_EVERY_SECONDS)
