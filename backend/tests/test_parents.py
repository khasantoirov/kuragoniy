"""Ota-onalarga Telegram (parents/, owner 2026-11-29): the teacher's codes,
a parent's chat linked by a code, the weekly message and the same-day
absence message."""

from datetime import date, datetime, time

import pytest
from django.core.cache import cache
from django.utils import timezone

from journal.models import AttendanceEntry, ClassDay, GradeEntry, JournalClass, Student
from parents.models import ParentCode, ParentLink, ParentNotice
from parents.services import link, looks_like_code, normalize, stop, weekly_text
from telegrambot.bot import parents_notify as pn

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def clean_cache():
    cache.clear()


@pytest.fixture
def klass(teacher):
    return JournalClass.objects.create(teacher=teacher, name='8-A', school='Iftixor', subject='fizika')


@pytest.fixture
def ali(klass):
    return Student.objects.create(journal_class=klass, full_name='Aliyev Ali')


def at(d, h, m=0):
    return timezone.make_aware(datetime.combine(d, time(h, m)))


def test_teacher_gets_codes_for_the_class(as_user, teacher, klass, ali, make_user):
    resp = as_user(teacher).get(f'/api/parents/classes/{klass.id}/')
    assert resp.status_code == 200
    (row,) = resp.data['pupils']
    assert looks_like_code(row['code']) and row['parents'] == 0 and resp.data['bot']
    # the same code next time; a new one on request
    assert as_user(teacher).get(f'/api/parents/classes/{klass.id}/').data['pupils'][0]['code'] == row['code']
    new = as_user(teacher).post(f'/api/parents/pupils/{ali.id}/code/').data['code']
    assert new != row['code']
    # someone else's class: no
    other = make_user('t9@x.uz', approved=True)
    assert as_user(other).get(f'/api/parents/classes/{klass.id}/').status_code == 403
    assert as_user(other).post(f'/api/parents/pupils/{ali.id}/code/').status_code == 403


def test_a_parent_links_by_code(ali):
    from parents.services import code_for

    code = code_for(ali).code
    messy = f' {code[:4].lower()}-{code[4:]} '
    assert looks_like_code(messy) and normalize(messy) == code
    assert link(messy, 111, 'Ota')[0] == 'linked'
    assert link(code, 111)[0] == 'again'
    assert link('ZZZZZZZZ', 111)[0] == 'bad'
    for chat in (222, 333, 444):
        assert link(code, chat)[0] == 'linked'
    assert link(code, 555)[0] == 'full'          # four parents at most
    assert stop(111) == 1 and link(code, 111)[0] == 'linked'   # /stop, then again


def test_removing_links_also_renews_the_code(as_user, teacher, ali):
    from parents.services import code_for

    old = code_for(ali).code
    link(old, 111)
    resp = as_user(teacher).delete(f'/api/parents/pupils/{ali.id}/links/')
    assert resp.status_code == 200 and resp.data['parents'] == 0 and resp.data['code'] != old
    assert not ParentLink.objects.filter(active=True).exists()
    assert link(old, 222)[0] == 'bad'


def test_weekly_message(ali, klass):
    mon = date(2026, 11, 23)
    d1 = ClassDay.objects.create(journal_class=klass, date=mon, chorak=2, topic='Nyuton qonunlari')
    d2 = ClassDay.objects.create(journal_class=klass, date=date(2026, 11, 25), chorak=2)
    GradeEntry.objects.create(student=ali, day=d1, mark=5)
    AttendanceEntry.objects.create(student=ali, day=d2, status='n')
    text = weekly_text(ali, mon, date(2026, 11, 28))
    assert 'Aliyev Ali' in text and 'Fizika · 8-A · Iftixor' in text
    assert 'Darslar: 2 ta, qatnashdi: 1 ta' in text and "o'rtacha 5,0" in text
    assert '23.11 Du — Nyuton qonunlari: baho 5' in text and '25.11 Ch — mavzu yozilmagan: kelmadi' in text
    assert weekly_text(ali, date(2026, 11, 30), date(2026, 12, 5)) is None


def test_weekly_goes_on_saturday_evening_once(ali, klass):
    ClassDay.objects.create(journal_class=klass, date=date(2026, 11, 23), chorak=2)
    link(ParentCode.objects.create(student=ali, code='K7QM3XPA').code, 111)
    sat = date(2026, 11, 28)
    assert pn.weekly_due(at(sat, 17)) == []
    ((chats, text),) = pn.weekly_due(at(sat, 18, 5))
    assert chats == [111] and 'Haftalik hisobot' in text
    assert pn.weekly_due(at(sat, 19)) == []
    assert pn.weekly_due(at(date(2026, 11, 29), 9)) == []   # Sunday: already sent


def test_absence_goes_the_same_day_after_a_pause(ali, klass):
    link(ParentCode.objects.create(student=ali, code='K7QM3XPA').code, 111)
    today = date(2026, 11, 23)
    day = ClassDay.objects.create(journal_class=klass, date=today, chorak=2, period=2)
    AttendanceEntry.objects.create(student=ali, day=day, status='n')
    assert pn.absences_due(at(today, 9, 0)) == []              # just marked: wait (a quick fix isn't sent)
    ((chats, text),) = pn.absences_due(at(today, 9, 11))
    assert chats == [111] and 'darsiga kelmadi' in text and '2-soat' in text
    assert pn.absences_due(at(today, 9, 30)) == []             # once a day
    assert ParentNotice.objects.filter(kind='absent').count() == 1


def test_a_corrected_mark_or_the_night_sends_nothing(ali, klass):
    link(ParentCode.objects.create(student=ali, code='K7QM3XPA').code, 111)
    today = date(2026, 11, 24)
    day = ClassDay.objects.create(journal_class=klass, date=today, chorak=2)
    entry = AttendanceEntry.objects.create(student=ali, day=day, status='n')
    pn.absences_due(at(today, 10, 0))
    entry.status = 'k'  # the teacher fixed it: late, not absent
    entry.save()
    assert pn.absences_due(at(today, 10, 20)) == []
    entry.status = 'n'
    entry.save()
    assert pn.absences_due(at(today, 22, 0)) == []            # not at night


def test_bot_code_message_is_recognised():
    from telegrambot.bot.parents import _is_code

    assert _is_code('k7qm 3xpa') and not _is_code('Salom') and not _is_code('12345678O')


def test_the_bot_modules_import():
    """A syntax slip in a bot module stops the whole bot at start."""
    import importlib

    for name in ('main', 'handlers', 'replies', 'parents', 'parents_notify', 'monthly_report', 'today', 'library'):
        importlib.import_module(f'telegrambot.bot.{name}')
