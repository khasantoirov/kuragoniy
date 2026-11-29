"""Ota-onalar: codes, linking a parent's chat, and the messages they get
(parents/models.py). The bot (telegrambot/bot/parents.py) and its watcher
call these; all plain text (no HTML) — names are free text."""

import re
import secrets
from datetime import date, timedelta

from django.db import IntegrityError, transaction

from common.subjects import FIZIKA
from journal.models import AttendanceEntry, ClassDay, GradeEntry, Student

from .models import ALPHABET, CODE_LENGTH, MAX_PARENTS, ParentCode, ParentLink

SUBJECT = {FIZIKA: 'Fizika', 'steam': 'STEAM'}
WEEKDAYS = ['Du', 'Se', 'Ch', 'Pa', 'Ju', 'Sh', 'Ya']
ABSENT = ('n', 'x')  # kelmadi, kirmadi — the unexcused ones a parent should hear of
ATT_LABEL = {'n': 'kelmadi', 'x': 'darsga kirmadi', 's': 'sababli kelmadi', 'k': 'kechikdi'}
CODE_RE = re.compile(f'[{ALPHABET}]{{{CODE_LENGTH}}}')


def normalize(text: str) -> str:
    return re.sub(r'[\s\-_]', '', str(text or '')).upper()


def looks_like_code(text: str) -> bool:
    return bool(CODE_RE.fullmatch(normalize(text)))


def _new_code() -> str:
    return ''.join(secrets.choice(ALPHABET) for _ in range(CODE_LENGTH))


def code_for(student, *, renew=False) -> ParentCode:
    """The pupil's code — made the first time; `renew`: a new one (the old
    stops working; parents already following stay)."""
    pc = ParentCode.objects.filter(student=student).first()
    if pc and not renew:
        return pc
    for _ in range(10):
        try:
            with transaction.atomic():
                if pc:
                    pc.code = _new_code()
                    pc.save(update_fields=['code'])
                    return pc
                return ParentCode.objects.create(student=student, code=_new_code())
        except IntegrityError:  # the same code twice — another try
            continue
    raise RuntimeError('could not make a unique parent code')


def pupil_line(student) -> str:
    jc = student.journal_class
    school = jc.partner_school.name if jc.partner_school_id else jc.school
    parts = [SUBJECT.get(jc.subject, jc.subject), jc.name] + ([school] if school else [])
    return ' · '.join(parts)


def link(code: str, chat_id: int, name: str = '', username: str = '') -> tuple[str, Student | None]:
    """'linked' | 'again' (already following) | 'full' | 'bad'."""
    pc = (ParentCode.objects.select_related('student__journal_class__partner_school', 'student__journal_class__teacher')
          .filter(code=normalize(code)).first())
    if pc is None or not pc.student.active:
        return 'bad', None
    student = pc.student
    existing = ParentLink.objects.filter(student=student, chat_id=chat_id).first()
    if existing:
        if not existing.active:
            existing.active = True
            existing.save(update_fields=['active'])
            return 'linked', student
        return 'again', student
    if ParentLink.objects.filter(student=student, active=True).count() >= MAX_PARENTS:
        return 'full', student
    ParentLink.objects.create(student=student, chat_id=chat_id, tg_name=(name or '')[:120],
                              tg_username=(username or '')[:64])
    return 'linked', student


def stop(chat_id: int) -> int:
    return ParentLink.objects.filter(chat_id=chat_id, active=True).update(active=False)


def chats_of(student) -> list[int]:
    return list(ParentLink.objects.filter(student=student, active=True).values_list('chat_id', flat=True))


def _mark(value, scale) -> str:
    return str(value) if scale == 5 else f'{value}/{scale}'


def week_of(day: date) -> tuple[date, date]:
    """Monday … Saturday of the week `day` is in."""
    monday = day - timedelta(days=day.weekday())
    return monday, monday + timedelta(days=5)


def weekly_text(student, monday: date, saturday: date) -> str | None:
    """The week in one message; None when the class had no lesson then."""
    jc = student.journal_class
    days = list(ClassDay.objects.filter(journal_class=jc, date__gte=monday, date__lte=saturday).order_by('date'))
    if not days:
        return None
    marks = dict(GradeEntry.objects.filter(student=student, day__in=days).values_list('day_id', 'mark'))
    att = dict(AttendanceEntry.objects.filter(student=student, day__in=days).values_list('day_id', 'status'))
    lines = []
    for d in days:
        what = []
        if d.id in marks:
            what.append(f'baho {_mark(marks[d.id], jc.scale)}')
        if d.id in att:
            what.append(ATT_LABEL.get(att[d.id], att[d.id]))
        topic = (d.topic or '').strip() or 'mavzu yozilmagan'
        lines.append(f"• {d.date:%d.%m} {WEEKDAYS[d.date.weekday()]} — {topic}" + (f": {', '.join(what)}" if what else ''))
    missed = sum(1 for d in days if att.get(d.id) in ('n', 'x', 's'))
    late = sum(1 for d in days if att.get(d.id) == 'k')
    got = [marks[d.id] for d in days if d.id in marks]
    summary = [f"Darslar: {len(days)} ta, qatnashdi: {len(days) - missed} ta" + (f", kechikdi: {late}" if late else '')]
    if got:
        listed = ', '.join(_mark(m, jc.scale) for m in got)
        avg = f"{sum(got) / len(got):.1f}".replace('.', ',')
        summary.append(f"Baholar: {listed} — o'rtacha {avg}" if jc.scale == 5 else f"Baholar: {listed}")
    else:
        summary.append("Bu hafta baho qo'yilmagan")
    return '\n'.join([
        f"📘 Haftalik hisobot — {student.full_name}",
        pupil_line(student),
        f"{monday:%d.%m} – {saturday:%d.%m.%Y}",
        '',
        *summary,
        '',
        *lines,
    ])


def absence_text(entry) -> str:
    student = entry.student
    jc = student.journal_class
    subject = SUBJECT.get(jc.subject, jc.subject)
    when = f", {entry.day.period}-soat" if entry.day.period else ''
    if entry.status == 'x':
        head = f"⚠️ {student.full_name} bugun maktabda bo'lgan, lekin {subject} darsiga kirmadi."
    else:
        head = f"⚠️ {student.full_name} bugun {subject} darsiga kelmadi."
    teacher = jc.teacher.name if jc.teacher_id else ''
    tail = f"Sababi bo'lsa, o'qituvchiga ({teacher}) xabar bering." if teacher else "Sababi bo'lsa, o'qituvchiga xabar bering."
    return f"{head}\n{pupil_line(student)}{when}\n\n{tail}"
