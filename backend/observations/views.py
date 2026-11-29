"""Dars kuzatuvi (/api/observations/).

  criteria/        GET the checklist; PUT the whole list (Admin, Rahbar, the developer)
  teachers/        GET whom the administration may observe in this window, with their classes
  ''               GET visits — the administration: all of the window's (?teacher=, ?mine=1 for
                   one's own as a teacher); a teacher: the visits to their lessons
                   POST a visit (the administration: Rahbar, Admin, Kuzatuvchi, the developer)
  <id>/            GET one (the teacher's first look marks it seen); PATCH (its observer);
                   DELETE (Admin, Rahbar, the developer)
  <id>/reply/      POST {reply} — the observed teacher's answer

The read-only Kuzatuvchi observes too (owner, 2026-11-29), so the path is in
common/authentication.py's SELF_SERVICE_PREFIXES; who may do what is decided
here.
"""

from datetime import date as date_cls

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User
from common.security import log_event
from common.subjects import main_subject, window, window_people
from journal.models import JournalClass
from notifications.models import Kind as NotifyKind
from notifications.service import notify
from schools.models import AcademicYear

from .models import MAX_SCORE, MIN_SCORE, Criterion, Observation

MAX_TEXT = 5000
MAX_CRITERIA = 20
TEACHING_ROLES = [User.Role.TEACHER, User.Role.ADMIN]


def observes(user) -> bool:
    """Rahbar, Admin, Kuzatuvchi and the developer sit in on lessons."""
    return bool(user and user.is_authenticated and user.is_oversight and not user.is_student)


def _staff(user):
    if not (user and user.is_authenticated and user.is_staff_member):
        raise PermissionDenied("Bu bo'lim xodimlar uchun.")


def _name(user) -> str:
    return (user.name if user else '') or ''


def _class_label(jc) -> str:
    school = jc.partner_school.name if jc.partner_school_id else (jc.school or '')
    return f'{jc.name} · {school}' if school else jc.name


def _out(o: Observation, user) -> dict:
    return {
        'id': o.id,
        'teacher': {'id': o.teacher_id, 'name': _name(o.teacher)},
        'observer': {'id': o.observer_id, 'name': _name(o.observer) or o.observer_name},
        'date': o.date.isoformat(),
        'journal_class': o.journal_class_id,
        'class_label': o.class_label,
        'topic': o.topic,
        'fan': o.fan,
        'items': o.items,
        'average': o.average,
        'strengths': o.strengths,
        'recommendations': o.recommendations,
        'reply': o.reply,
        'replied_at': o.replied_at.isoformat() if o.replied_at else None,
        'seen_at': o.seen_at.isoformat() if o.seen_at else None,
        'created_at': o.created_at.isoformat(),
        'updated_at': o.updated_at.isoformat(),
        'can_edit': observes(user) and o.observer_id == user.id,
        'can_delete': bool(user.is_admin),
        'can_reply': o.teacher_id == user.id,
    }


def _text(data, key, limit=MAX_TEXT) -> str:
    return str(data.get(key) or '').strip()[:limit]


def _date(value) -> date_cls:
    try:
        day = date_cls.fromisoformat(str(value or ''))
    except ValueError:
        raise ValidationError({'date': 'Sanani kiriting.'})
    if day > timezone.localdate():
        raise ValidationError({'date': "Kelajakdagi darsni kuzatib bo'lmaydi."})
    return day


def _scores(raw, criteria) -> list[dict]:
    """[{id, text, score}] for every criterion — each must be scored 1–5."""
    raw = raw if isinstance(raw, dict) else {}
    items, missing = [], []
    for c in criteria:
        value = raw.get(str(c['id']), raw.get(c['id']))
        try:
            score = int(value)
        except (TypeError, ValueError):
            score = None
        if score is None or not MIN_SCORE <= score <= MAX_SCORE:
            missing.append(c['text'])
            continue
        items.append({'id': c['id'], 'text': c['text'], 'score': score})
    if missing:
        raise ValidationError({'scores': f'Barcha mezonlarni {MIN_SCORE}–{MAX_SCORE} oralig\'ida baholang.'})
    return items


def _one(qs, pk):
    """qs's row with this id (user ids are UUIDs), None for a bad one."""
    if not pk:
        return None
    try:
        return qs.filter(pk=pk).first()
    except (ValueError, DjangoValidationError):
        return None


def _teachers(fan):
    qs = User.objects.filter(is_active=True, approved=True, role__in=TEACHING_ROLES)
    return window_people(qs, fan)


class CriteriaView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        _staff(request.user)
        everything = request.query_params.get('all') == '1' and request.user.is_admin
        qs = Criterion.objects.all() if everything else Criterion.objects.filter(active=True)
        return Response([{'id': c.id, 'text': c.text, 'order': c.order, 'active': c.active} for c in qs])

    def put(self, request):
        if not request.user.is_admin:
            raise PermissionDenied("Mezonlarni Admin yoki Rahbar o'zgartiradi.")
        rows = request.data.get('items')
        if not isinstance(rows, list) or not rows:
            raise ValidationError({'items': 'Kamida bitta mezon kerak.'})
        if len(rows) > MAX_CRITERIA:
            raise ValidationError({'items': f'Ko\'pi bilan {MAX_CRITERIA} ta mezon.'})
        cleaned = []
        for row in rows:
            text = str((row or {}).get('text') or '').strip()[:200]
            if not text:
                raise ValidationError({'items': "Mezon matnini yozing."})
            cleaned.append((row.get('id'), text, row.get('active', True) is not False))
        if not any(active for _, _, active in cleaned):
            raise ValidationError({'items': 'Kamida bitta faol mezon kerak.'})
        with transaction.atomic():
            known = {c.id: c for c in Criterion.objects.select_for_update()}
            kept = set()
            for order, (cid, text, active) in enumerate(cleaned):
                c = known.get(cid) if isinstance(cid, int) else None
                if c is None:
                    c = Criterion(text=text, order=order, active=active)
                else:
                    c.text, c.order, c.active = text, order, active
                c.save()
                kept.add(c.id)
            # gone from the list: switched off (old visits keep their own copy)
            Criterion.objects.exclude(id__in=kept).update(active=False)
        log_event('observation_criteria', actor=request.user, request=request, detail=f'{len(cleaned)} ta mezon')
        return self.get(request)


class TeachersView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not observes(request.user):
            raise PermissionDenied("Bu bo'lim ma'muriyat uchun.")
        fan = window(request)
        teachers = list(_teachers(fan).exclude(pk=request.user.pk))
        classes = JournalClass.objects.filter(teacher__in=teachers, year=AcademicYear.current()).select_related(
            'partner_school').order_by('name')
        if fan:
            classes = classes.filter(subject=fan)
        by_teacher: dict = {}
        for jc in classes:
            by_teacher.setdefault(jc.teacher_id, []).append({'id': jc.id, 'label': _class_label(jc), 'fan': jc.subject})
        out = [{'id': t.id, 'name': _name(t), 'classes': by_teacher.get(t.id, [])} for t in teachers]
        out.sort(key=lambda t: t['name'].lower())
        return Response(out)


class ObservationsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        _staff(user)
        qs = Observation.objects.select_related('teacher', 'observer')
        fan = window(request)
        if fan:
            qs = qs.filter(fan=fan)
        if observes(user) and request.query_params.get('mine') != '1':
            teacher = _one(User.objects.all(), request.query_params.get('teacher'))
            if teacher is not None:
                qs = qs.filter(teacher=teacher)
        else:
            qs = qs.filter(teacher=user)
        return Response([_out(o, user) for o in qs[:300]])

    def post(self, request):
        user = request.user
        if not observes(user):
            raise PermissionDenied("Darsni ma'muriyat kuzatadi.")
        data = request.data
        fan_window = window(request)
        teacher = _one(_teachers(fan_window), data.get('teacher'))
        if teacher is None:
            raise ValidationError({'teacher': "O'qituvchini tanlang."})
        if teacher.pk == user.pk:
            raise ValidationError({'teacher': "O'z darsingizni kuzata olmaysiz."})
        jc = None
        if data.get('journal_class'):
            jc = _one(JournalClass.objects.filter(teacher=teacher).select_related('partner_school'),
                      data.get('journal_class'))
            if jc is None:
                raise ValidationError({'journal_class': "Bu sinf shu o'qituvchiniki emas."})
        criteria = [{'id': c.id, 'text': c.text} for c in Criterion.objects.filter(active=True)]
        o = Observation(
            teacher=teacher, observer=user, observer_name=_name(user), date=_date(data.get('date')),
            journal_class=jc, class_label=_class_label(jc) if jc else _text(data, 'class_label', 200),
            topic=_text(data, 'topic', 300),
            fan=jc.subject if jc else (fan_window or main_subject(teacher)),
            items=_scores(data.get('scores'), criteria),
            strengths=_text(data, 'strengths'), recommendations=_text(data, 'recommendations'),
        )
        o.recount()
        o.save()
        log_event('observation_created', actor=user, request=request, detail=f'#{o.id} {_name(teacher)}')
        when = o.date.strftime('%d.%m.%Y')
        what = ' · '.join(x for x in (when, o.class_label, f"o'rtacha {o.average:g}" if o.average else '') if x)
        notify(teacher, NotifyKind.KUZATUV, 'Darsingiz kuzatildi', what, url=f'/kuzatuv/{o.id}', fan=o.fan,
               telegram_text=f"👁 Darsingiz kuzatildi\n{what}\nKuzatuvchi: {_name(user)}")
        return Response(_out(o, user), status=status.HTTP_201_CREATED)


class ObservationView(APIView):
    permission_classes = [IsAuthenticated]

    def _get(self, request, pk) -> Observation:
        user = request.user
        _staff(user)
        o = get_object_or_404(Observation.objects.select_related('teacher', 'observer'), pk=pk)
        if o.teacher_id != user.id and not observes(user):
            raise PermissionDenied("Bu kuzatuv sizniki emas.")
        return o

    def get(self, request, pk):
        o = self._get(request, pk)
        if o.teacher_id == request.user.id and o.seen_at is None:
            o.seen_at = timezone.now()
            Observation.objects.filter(pk=o.pk).update(seen_at=o.seen_at)
        return Response(_out(o, request.user))

    def patch(self, request, pk):
        o = self._get(request, pk)
        user = request.user
        if not (observes(user) and o.observer_id == user.id):
            raise PermissionDenied("Kuzatuvni faqat uni yozgan kishi o'zgartiradi.")
        data = request.data
        if 'date' in data:
            o.date = _date(data.get('date'))
        if 'journal_class' in data:
            jc = None
            if data.get('journal_class'):
                jc = _one(JournalClass.objects.filter(teacher_id=o.teacher_id).select_related('partner_school'),
                          data.get('journal_class'))
                if jc is None:
                    raise ValidationError({'journal_class': "Bu sinf shu o'qituvchiniki emas."})
            o.journal_class = jc
            if jc:
                o.class_label, o.fan = _class_label(jc), jc.subject
        if 'class_label' in data and not o.journal_class_id:
            o.class_label = _text(data, 'class_label', 200)
        for key, limit in (('topic', 300), ('strengths', MAX_TEXT), ('recommendations', MAX_TEXT)):
            if key in data:
                setattr(o, key, _text(data, key, limit))
        if 'scores' in data:
            # the checklist as it was on the visit: only its own criteria are scored
            o.items = _scores(data.get('scores'), [{'id': i['id'], 'text': i['text']} for i in o.items])
            o.recount()
        o.save()
        return Response(_out(o, user))

    def delete(self, request, pk):
        o = self._get(request, pk)
        if not request.user.is_admin:
            raise PermissionDenied("Kuzatuvni Admin yoki Rahbar o'chiradi.")
        log_event('observation_deleted', actor=request.user, request=request, detail=f'#{o.id} {_name(o.teacher)}')
        o.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class ReplyView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        user = request.user
        o = get_object_or_404(Observation.objects.select_related('observer'), pk=pk)
        if o.teacher_id != user.id:
            raise PermissionDenied("Javobni kuzatilgan o'qituvchi yozadi.")
        text = _text(request.data, 'reply', 3000)
        if not text:
            raise ValidationError({'reply': 'Javobni yozing.'})
        first = not o.reply
        o.reply, o.replied_at = text, timezone.now()
        o.seen_at = o.seen_at or o.replied_at
        o.save(update_fields=['reply', 'replied_at', 'seen_at', 'updated_at'])
        if first and o.observer_id:
            notify(o.observer, NotifyKind.KUZATUV, "O'qituvchi kuzatuvga javob yozdi",
                   f"{_name(user)} · {o.date.strftime('%d.%m.%Y')}", url=f'/kuzatuv/{o.id}?rol=kuzatuvchi', fan=o.fan)
        return Response(_out(o, user))
