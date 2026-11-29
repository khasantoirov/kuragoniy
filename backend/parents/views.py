"""Jurnal › Ota-onalar (/api/parents/) — the class's teacher hands out the
codes.

  classes/<id>/                 GET the pupils with their codes (made on the first look) and how
                                many parents follow each
  pupils/<id>/code/             POST a new code (the old one stops working)
  pupils/<id>/links/            DELETE: no parent follows this pupil any more
"""

from django.conf import settings
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from common.permissions import IsTeacher
from common.security import log_event
from journal.models import JournalClass, Student

from .models import ParentLink
from .services import code_for, pupil_line


def _own_class(request, class_id) -> JournalClass:
    jc = get_object_or_404(JournalClass.objects.select_related('partner_school'), pk=class_id)
    if jc.teacher_id != request.user.id:
        raise PermissionDenied("Bu sinf sizniki emas.")
    return jc


def _own_pupil(request, student_id) -> Student:
    student = get_object_or_404(Student.objects.select_related('journal_class__partner_school'), pk=student_id)
    if student.journal_class.teacher_id != request.user.id:
        raise PermissionDenied("Bu o'quvchi sizning sinfingizda emas.")
    return student


def _row(student, parents: int) -> dict:
    return {'id': student.id, 'name': student.full_name, 'code': code_for(student).code, 'parents': parents}


class ClassCodesView(APIView):
    permission_classes = [IsTeacher]

    def get(self, request, class_id):
        jc = _own_class(request, class_id)
        pupils = list(jc.students.filter(active=True).order_by('order', 'full_name')
                      .annotate(parents=Count('parent_links', filter=Q(parent_links__active=True))))
        school = jc.partner_school.name if jc.partner_school_id else jc.school
        return Response({
            'class': {'id': jc.id, 'name': jc.name, 'school': school, 'subject': jc.subject,
                      'line': pupil_line(pupils[0]) if pupils else jc.name},
            'bot': settings.TELEGRAM_BOT_USERNAME,
            'pupils': [_row(s, s.parents) for s in pupils],
        })


class NewCodeView(APIView):
    permission_classes = [IsTeacher]

    def post(self, request, student_id):
        student = _own_pupil(request, student_id)
        code_for(student, renew=True)
        parents = ParentLink.objects.filter(student=student, active=True).count()
        return Response(_row(student, parents))


class LinksView(APIView):
    permission_classes = [IsTeacher]

    def delete(self, request, student_id):
        student = _own_pupil(request, student_id)
        n = ParentLink.objects.filter(student=student, active=True).update(active=False)
        code_for(student, renew=True)  # the old slip no longer links anyone either
        log_event('parent_links_removed', actor=request.user, request=request, detail=f'{student.full_name}: {n}')
        return Response(_row(student, 0))
