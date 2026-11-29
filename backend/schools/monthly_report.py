"""Rahbarga oylik hisobot (owner, 2026-11-29: «PDF, Rahbar + Admin») — on
the 1st of each month the previous month's figures go to the Rahbar and the
Admins as one PDF over Telegram (telegrambot/bot/monthly_report.py), Fizika
and STEAM in sections of their own. The administration can also download
any month from Statistika (GET /api/schools/monthly-report/?month=YYYY-MM).

The figures over the month's journal days: Davomat as Statistika counts it
(schools/stats.py); O'zlashtirish (marks of 3 and up) and Sifat (marks of 4
and 5) as shares of all marks — the Monitoring chart's definitions
(dashboard/monitoring.py _monthly), so the Rahbar sees one number in both
places; plus:
  Jurnal to'ldirilishi — of the lesson hours the timetable gives a teacher
      on the month's school days (Mon–Fri inside a chorak), the share whose
      class has a journal day on that date (the evening reminder's matching,
      staffroom/services._match_class; today's timetable is used for the
      whole month);
  Dars kuzatuvi — the month's visits and their average (observations/).
"""

import io
import os
from calendar import monthrange
from collections import defaultdict
from datetime import date, timedelta

from django.db.models import Avg, Count
from django.http import HttpResponse
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from common.permissions import IsOversight
from common.subjects import FIZIKA, STEAM, window
from journal.models import ClassDay, JournalClass
from schools.models import AcademicYear, school_year_of
from schools.stats import class_raw, class_rows, derive, grouped, pool

FANS = (FIZIKA, STEAM)
FAN_LABEL = {FIZIKA: 'Fizika', STEAM: 'STEAM'}
MONTHS = ['Yanvar', 'Fevral', 'Mart', 'Aprel', 'May', 'Iyun', 'Iyul', 'Avgust', 'Sentabr', 'Oktabr', 'Noyabr',
          'Dekabr']


def month_span(year: int, month: int) -> tuple[date, date]:
    return date(year, month, 1), date(year, month, monthrange(year, month)[1])


def previous_month(today: date) -> tuple[int, int]:
    first = today.replace(day=1) - timedelta(days=1)
    return first.year, first.month


def month_title(year: int, month: int) -> str:
    return f'{MONTHS[month - 1]} {year}'


def _school_days(span):
    from staffroom.calendar import place

    day = span[0]
    while day <= span[1]:
        if day.weekday() < 5 and place(day)['chorak'] is not None:
            yield day
        day += timedelta(days=1)


def journal_fill(classes, span) -> dict:
    """{teacher id: (expected lesson days, written ones)} by the timetable."""
    from staffroom.services import _match_class
    from timetable.models import TimetableSlot

    by_teacher = defaultdict(list)
    for jc in classes:
        by_teacher[jc.teacher_id].append(jc)
    slots = defaultdict(list)  # (teacher, weekday) -> slots
    for s in TimetableSlot.objects.filter(teacher_id__in=list(by_teacher), band=False).exclude(sinf=''):
        slots[(s.teacher_id, s.day_index)].append(s)
    expected = defaultdict(set)
    for day in _school_days(span):
        for (tid, weekday), rows in slots.items():
            if weekday != day.weekday():
                continue
            for s in rows:
                jc = _match_class(by_teacher[tid], s)
                if jc is not None:
                    expected[tid].add((jc.id, day))
    written = set(ClassDay.objects.filter(journal_class__in=classes, date__gte=span[0], date__lte=span[1])
                  .values_list('journal_class_id', 'date'))
    return {tid: (len(pairs), len(pairs & written)) for tid, pairs in expected.items()}


def mark_shares(classes, span) -> dict:
    """{class id: [marks, of 3 and up, of 4 and 5]} — on the 0-5 footing."""
    from django.db.models import Q

    from journal.models import GradeEntry

    out = {c.id: [0, 0, 0] for c in classes}
    rows = (GradeEntry.objects.filter(day__journal_class__in=classes, student__active=True,
                                      day__date__gte=span[0], day__date__lte=span[1])
            .values('day__journal_class')
            .annotate(n=Count('id'), passed=Count('id', filter=Q(level__gte=3)), good=Count('id', filter=Q(level__gte=4))))
    for r in rows:
        out[r['day__journal_class']] = [r['n'], r['passed'], r['good']]
    return out


def _apply_shares(row, shares, class_ids):
    n = sum(shares[c][0] for c in class_ids)
    row['uzlashtirish'] = round(100 * sum(shares[c][1] for c in class_ids) / n, 1) if n else None
    row['sifat'] = round(100 * sum(shares[c][2] for c in class_ids) / n, 1) if n else None
    return row


def observations_of(teacher_ids, span, fan) -> dict:
    from observations.models import Observation

    rows = (Observation.objects.filter(teacher_id__in=teacher_ids, fan=fan, date__gte=span[0], date__lte=span[1])
            .values('teacher').annotate(n=Count('id'), avg=Avg('average')))
    return {r['teacher']: (r['n'], r['avg']) for r in rows}


def fan_data(fan: str, span) -> dict | None:
    """The month's figures of one fan window — None when it has no journal."""
    year = AcademicYear.objects.filter(start_year=school_year_of(span[0])).first()
    if year is None:
        return None
    classes = list(JournalClass.objects.filter(year=year, subject=fan).select_related('teacher', 'partner_school')
                   .order_by('partner_school__name', 'school', 'name'))
    if not classes:
        return None
    raw = class_raw(classes, None, span)
    shares = mark_shares(classes, span)
    total = _apply_shares(derive(pool(raw.values())), shares, [c.id for c in classes])
    fill = journal_fill(classes, span)
    teachers = sorted(grouped(classes, None, lambda c: c.teacher_id, lambda c: c.teacher.name, span),
                      key=lambda r: r['name'].lower())
    seen = observations_of([t['id'] for t in teachers], span, fan)
    by_teacher, by_school = defaultdict(list), defaultdict(list)
    for c in classes:
        by_teacher[c.teacher_id].append(c.id)
        by_school[c.partner_school_id or f'txt:{c.school}'].append(c.id)
    for t in teachers:
        _apply_shares(t, shares, by_teacher[t['id']])
        t['fill'] = fill.get(t['id'], (0, 0))
        t['observed'] = seen.get(t['id'], (0, None))
    expected = sum(e for e, _ in fill.values())
    written = sum(w for _, w in fill.values())
    observed = sum(n for n, _ in seen.values())
    if not total['days'] and not expected and not observed:
        return None  # nothing happened in this window that month
    schools = sorted(grouped(
        classes, None,
        lambda c: c.partner_school_id or f'txt:{c.school}',
        lambda c: c.partner_school.name if c.partner_school_id else (c.school or "Maktab ko'rsatilmagan"),
        span), key=lambda r: r['name'].lower())
    for row in schools:
        _apply_shares(row, shares, by_school[row['id']])
    return {
        'fan': fan,
        'total': total,
        'classes_n': len(classes),
        'fill': (expected, written),
        'observed': observed,
        'schools': schools,
        'teachers': teachers,
        'classes': [_apply_shares(r, shares, [r['class_id']]) for r in class_rows(classes, None, span)],
    }


# ── the PDF ──────────────────────────────────────────────────────────────

FONT_PATHS = [
    ('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'),
    ('C:/Windows/Fonts/arial.ttf', 'C:/Windows/Fonts/arialbd.ttf'),
]


def _fonts() -> tuple[str, str]:
    """A Unicode TrueType pair (o'zbek ʻ, Cyrillic names), else Helvetica."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    if 'KE' in pdfmetrics.getRegisteredFontNames():
        return 'KE', 'KE-Bold'
    for regular, bold in FONT_PATHS:
        if os.path.exists(regular) and os.path.exists(bold):
            pdfmetrics.registerFont(TTFont('KE', regular))
            pdfmetrics.registerFont(TTFont('KE-Bold', bold))
            return 'KE', 'KE-Bold'
    return 'Helvetica', 'Helvetica-Bold'


def _pct(v) -> str:
    return '—' if v is None else f'{v:.0f}%'


def _tone(v):
    """≥80 green, ≥60 amber, below red — the cell's tint."""
    from reportlab.lib import colors

    if v is None:
        return None
    return colors.HexColor('#dcfce7') if v >= 80 else colors.HexColor('#fef3c7') if v >= 60 else colors.HexColor('#fee2e2')


def build_pdf(year: int, month: int, fans=FANS) -> bytes | None:
    """The month's report for these fan windows; None when none has data."""
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    span = month_span(year, month)
    sections = [d for d in (fan_data(f, span) for f in fans) if d]
    if not sections:
        return None
    regular, bold = _fonts()
    ink, muted, rule, brand = (colors.HexColor('#1f2937'), colors.HexColor('#6b7280'), colors.HexColor('#e5e7eb'),
                               colors.HexColor('#1d4ed8'))
    h1 = ParagraphStyle('h1', fontName=bold, fontSize=17, leading=21, textColor=ink, spaceAfter=3)
    h2 = ParagraphStyle('h2', fontName=bold, fontSize=12.5, leading=16, textColor=ink, spaceBefore=10, spaceAfter=6)
    small = ParagraphStyle('small', fontName=regular, fontSize=8.5, leading=11, textColor=muted, alignment=TA_LEFT)
    cell = ParagraphStyle('cell', fontName=regular, fontSize=8.5, leading=10.5, textColor=ink)
    kpi_label = ParagraphStyle('kpil', fontName=regular, fontSize=7.5, leading=9, textColor=muted)
    kpi_value = ParagraphStyle('kpiv', fontName=bold, fontSize=14, leading=18, textColor=ink, spaceBefore=2)

    def table(head, rows, widths, pct_cols=(), text_cols=(0,)):
        data = [[Paragraph(f'<b>{h}</b>', cell) for h in head]]
        style = [
            ('FONTNAME', (0, 0), (-1, -1), regular), ('FONTSIZE', (0, 0), (-1, -1), 8.5),
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#f3f4f6')),
            ('LINEBELOW', (0, 0), (-1, -1), 0.4, rule), ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('ALIGN', (1, 1), (-1, -1), 'CENTER'), ('TOPPADDING', (0, 0), (-1, -1), 4), ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ]
        style += [('ALIGN', (c, 1), (c, -1), 'LEFT') for c in text_cols]
        for r, row in enumerate(rows, start=1):
            out = []
            for c, value in enumerate(row):
                if c in pct_cols:
                    tint = _tone(value)
                    if tint is not None:
                        style.append(('BACKGROUND', (c, r), (c, r), tint))
                    out.append(_pct(value))
                else:
                    out.append(Paragraph(str(value), cell) if c in text_cols else str(value))
            data.append(out)
        t = Table(data, colWidths=widths, repeatRows=1)
        t.setStyle(TableStyle(style))
        return t

    story = []
    generated = timezone.localtime().strftime('%d.%m.%Y %H:%M')
    for i, d in enumerate(sections):
        if i:
            story.append(PageBreak())
        total = d['total']
        expected, written = d['fill']
        fill_pct = 100 * written / expected if expected else None
        story += [
            Paragraph(f"KO'RAGONIY EDU · Oylik hisobot — {month_title(year, month)}", h1),
            Paragraph(f"{FAN_LABEL[d['fan']]} · {span[0]:%d.%m.%Y} – {span[1]:%d.%m.%Y} · tayyorlandi {generated}", small),
            Spacer(1, 8),
        ]
        kpis = [
            ('Sinflar', str(d['classes_n'])), ("O'quvchilar", str(total['students'])), ('Darslar', str(total['days'])),
            ('Davomat', _pct(total['attendance'])), ("O'zlashtirish", _pct(total['uzlashtirish'])),
            ('Sifat', _pct(total['sifat'])), ("Jurnal to'ldirilishi", _pct(fill_pct)), ('Dars kuzatuvi', str(d['observed'])),
        ]
        kpi = Table([[[Paragraph(k, kpi_label), Paragraph(v, kpi_value)] for k, v in kpis[:4]],
                     [[Paragraph(k, kpi_label), Paragraph(v, kpi_value)] for k, v in kpis[4:]]], colWidths=[45 * mm] * 4)
        kpi.setStyle(TableStyle([('BOX', (0, 0), (-1, -1), 0.6, rule), ('INNERGRID', (0, 0), (-1, -1), 0.6, rule),
                                 ('TOPPADDING', (0, 0), (-1, -1), 6), ('BOTTOMPADDING', (0, 0), (-1, -1), 7),
                                 ('LEFTPADDING', (0, 0), (-1, -1), 8), ('LINEABOVE', (0, 0), (-1, 0), 2, brand)]))
        story += [kpi, Spacer(1, 6)]

        story.append(Paragraph('Maktablar kesimida', h2))
        story.append(table(
            ['Maktab', 'Sinflar', "O'quvchilar", 'Darslar', 'Davomat', "O'zlashtirish", 'Sifat'],
            [[s['name'], s['classes'], s['students'], s['days'], s['attendance'], s['uzlashtirish'], s['sifat']]
             for s in d['schools']],
            [62 * mm, 17 * mm, 21 * mm, 17 * mm, 20 * mm, 24 * mm, 18 * mm], pct_cols=(4, 5, 6)))

        story.append(Paragraph("O'qituvchilar kesimida", h2))
        rows = []
        for t in d['teachers']:
            exp, wr = t['fill']
            n, avg = t['observed']
            rows.append([t['name'], t['classes'], t['days'], f'{wr}/{exp}' if exp else '—',
                         t['attendance'], t['uzlashtirish'], t['sifat'], f'{n} · {avg:.1f}' if n and avg else (str(n) if n else '—')])
        story.append(table(
            ["O'qituvchi", 'Sinflar', 'Darslar', 'Jurnal (jadval bo\'yicha)', 'Davomat', "O'zlashtirish", 'Sifat', 'Kuzatuv'],
            rows, [46 * mm, 15 * mm, 15 * mm, 24 * mm, 18 * mm, 22 * mm, 16 * mm, 23 * mm], pct_cols=(4, 5, 6)))

        story.append(Paragraph('Sinflar kesimida', h2))
        story.append(table(
            ['Sinf', 'Maktab', "O'qituvchi", "O'quvchi", 'Darslar', 'Davomat', "O'zl.", 'Sifat'],
            [[c['name'], c['school'] or c['school_text'] or '—', c['teacher'], c['students'], c['days'],
              c['attendance'], c['uzlashtirish'], c['sifat']] for c in d['classes']],
            [15 * mm, 45 * mm, 40 * mm, 17 * mm, 15 * mm, 17 * mm, 15 * mm, 15 * mm], pct_cols=(5, 6, 7),
            text_cols=(0, 1, 2)))

    story += [Spacer(1, 10), Paragraph(
        "Davomat — darsga kelganlar ulushi (sababli va sababsiz qoldirishlar hisoblanadi, kechikish emas). "
        "O'zlashtirish — «3» va undan yuqori baholar ulushi. Sifat — «4» va «5» baholar ulushi (Monitoring'dagi bilan "
        "bir xil). Jurnal to'ldirilishi — jadvaldagi dars soatlaridan jurnalga yozilganlari. "
        "Rang: 80% va yuqori — yashil, 60–79% — sariq, 60% dan past — qizil.", small)]

    def page(canvas, doc):
        canvas.saveState()
        canvas.setFont(regular, 7.5)
        canvas.setFillColor(muted)
        canvas.drawString(15 * mm, 10 * mm, f"kuragoniy.uz · Oylik hisobot — {month_title(year, month)}")
        canvas.drawRightString(A4[0] - 15 * mm, 10 * mm, f'{doc.page}-bet')
        canvas.restoreState()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=14 * mm,
                            bottomMargin=16 * mm, title=f'Oylik hisobot — {month_title(year, month)}', author="Ko'ragoniy Edu")
    doc.build(story, onFirstPage=page, onLaterPages=page)
    return buf.getvalue()


def filename(year: int, month: int) -> str:
    return f'oylik-hisobot-{year}-{month:02d}.pdf'


# ── download (Statistika) ────────────────────────────────────────────────

def parse_month(value) -> tuple[int, int] | None:
    try:
        y, m = (int(x) for x in str(value or '').split('-'))
    except ValueError:
        return None
    return (y, m) if 2020 <= y <= 2100 and 1 <= m <= 12 else None


class MonthlyReportView(APIView):
    """GET ?month=YYYY-MM — the month's PDF (default: the last month), the
    open fan window only (both when none is open)."""

    permission_classes = [IsOversight]

    def get(self, request):
        y, m = parse_month(request.query_params.get('month')) or previous_month(timezone.localdate())
        fan = window(request)
        pdf = build_pdf(y, m, [fan] if fan else FANS)
        if pdf is None:
            return Response({'detail': "Bu oy uchun jurnal ma'lumoti yo'q."}, status=404)
        resp = HttpResponse(pdf, content_type='application/pdf')
        resp['Content-Disposition'] = f'attachment; filename="{filename(y, m)}"'
        return resp
