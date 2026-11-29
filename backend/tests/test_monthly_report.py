"""Rahbarga oylik hisobot (schools/monthly_report.py, owner 2026-11-29): the
month's Statistika figures + journal fill by the timetable + lesson visits,
as a PDF — downloadable by the administration, sent by the bot on the 1st."""

from datetime import date, datetime, time

import pytest
from django.utils import timezone

from journal.models import AttendanceEntry, ClassDay, GradeEntry, JournalClass, Student
from schools import monthly_report as mr
from schools.models import AcademicYear
from telegrambot.bot import monthly_report as bot_mr
from telegrambot.models import BotMeta
from timetable.models import TimetableSlot

pytestmark = pytest.mark.django_db
NOV = (2026, 11)


@pytest.fixture(autouse=True)
def school_days(monkeypatch):
    # every weekday of the month counts as a school day here
    monkeypatch.setattr('staffroom.calendar.place', lambda day: {'chorak': 2, 'week': 1, 'exact': True})


@pytest.fixture
def journal(teacher):
    year, _ = AcademicYear.objects.get_or_create(start_year=2026)
    jc = JournalClass.objects.create(teacher=teacher, name='8-A', school='Iftixor', subject='fizika', year=year)
    pupils = [Student.objects.create(journal_class=jc, full_name=n) for n in ('Ali', 'Vali')]
    # Mondays of November 2026: 2, 9, 16, 23, 30 — four written, the 30th not
    for d in (2, 9, 16, 23):
        day = ClassDay.objects.create(journal_class=jc, date=date(2026, 11, d), chorak=2)
        GradeEntry.objects.create(student=pupils[0], day=day, mark=5, level=5)
        GradeEntry.objects.create(student=pupils[1], day=day, mark=3, level=3)
    AttendanceEntry.objects.create(student=pupils[1], day=ClassDay.objects.get(date=date(2026, 11, 2)), status='n')
    # a day of another month stays out
    ClassDay.objects.create(journal_class=jc, date=date(2026, 10, 26), chorak=1)
    TimetableSlot.objects.create(teacher=teacher, day_index=0, period_index=1, maktab='Iftixor', sinf='8-A')
    return jc


def test_the_months_figures(journal, teacher):
    d = mr.fan_data('fizika', mr.month_span(*NOV))
    assert d['total']['days'] == 4 and d['total']['students'] == 2
    assert d['total']['attendance'] == round(100 - 100 * 1 / 8, 1)   # one absence in 2 pupils x 4 days
    assert d['total']['sifat'] == 50.0          # marks of 4-5: Ali's four 5s of eight marks
    assert d['total']['uzlashtirish'] == 100.0  # marks of 3 and up: all eight
    assert d['fill'] == (5, 4)                                           # 5 Mondays by the timetable, 4 written
    (t,) = d['teachers']
    assert t['fill'] == (5, 4) and t['observed'] == (0, None)
    assert mr.fan_data('steam', mr.month_span(*NOV)) is None


def test_the_pdf(journal):
    pdf = mr.build_pdf(*NOV)
    assert pdf.startswith(b'%PDF') and len(pdf) > 2000
    assert mr.build_pdf(2026, 3) is None  # a month of another school year: nothing


def test_download_for_the_administration_only(journal, as_user, make_user, teacher):
    rahbar = make_user('r@x.uz', role='boshliq', approved=True)
    resp = as_user(rahbar).get('/api/schools/monthly-report/?month=2026-11')
    assert resp.status_code == 200 and resp['Content-Type'] == 'application/pdf'
    assert 'oylik-hisobot-2026-11.pdf' in resp['Content-Disposition']
    assert as_user(teacher).get('/api/schools/monthly-report/?month=2026-11').status_code == 403
    assert as_user(rahbar).get('/api/schools/monthly-report/?month=2026-03').status_code == 404


def at(y, m, d, h):
    return timezone.make_aware(datetime.combine(date(y, m, d), time(h)))


def test_sent_on_the_first_from_eight_once(journal, make_user):
    rahbar = make_user('r2@x.uz', role='boshliq', approved=True)
    rahbar.telegram_linked, rahbar.telegram_chat_id = True, 4242
    rahbar.save()
    assert bot_mr._prepare_if_due_sync(at(2026, 12, 1, 7)) is None     # before 08:00
    caption, name, deliveries = bot_mr._prepare_if_due_sync(at(2026, 12, 1, 8))
    assert 'Noyabr 2026' in caption and name == 'oylik-hisobot-2026-11.pdf'
    assert [c for c, _ in deliveries] == [4242] and deliveries[0][1].startswith(b'%PDF')
    assert bot_mr._prepare_if_due_sync(at(2026, 12, 1, 9)) is None     # once a month
    assert BotMeta.objects.get(key='monthly_report').value['month'] == '2026-11'


def test_not_caught_up_late_in_the_month(journal, make_user):
    admin = make_user('a2@x.uz', role='admin', approved=True)
    admin.telegram_linked, admin.telegram_chat_id = True, 5151
    admin.save()
    # deployed on the 29th: no surprise report for the month before
    assert bot_mr._prepare_if_due_sync(at(2026, 11, 29, 12)) is None
    assert bot_mr._prepare_if_due_sync(at(2026, 12, 3, 10)) is not None  # a missed 1st, caught up that week
