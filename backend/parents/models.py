"""Ota-onalarga Telegram (owner, 2026-11-29: «Kod + haftalik + yo'qlama").

A parent has no platform account — only @kuragoniybot. The teacher hands
out each pupil's code (a printed slip from Jurnal › Ota-onalar); the parent
sends it to the bot, and from then on gets that pupil's marks and
attendance in that teacher's class: every Saturday evening the week, and on
a day the child missed the lesson, a message the same day.

  ParentCode   — the pupil row's code (journal.Student: one per teacher's
                 class — the same child in Fizika and STEAM has two)
  ParentLink   — a parent's Telegram chat following that pupil row
  ParentNotice — what went out already (one per pupil, kind and date)
"""

from django.db import models

# no 0/O, 1/I/L: read off paper and typed on a phone
ALPHABET = '23456789ABCDEFGHJKMNPQRSTUVWXYZ'
CODE_LENGTH = 8
MAX_PARENTS = 4


class ParentCode(models.Model):
    student = models.OneToOneField('journal.Student', related_name='parent_code', on_delete=models.CASCADE)
    code = models.CharField(max_length=12, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.code


class ParentLink(models.Model):
    student = models.ForeignKey('journal.Student', related_name='parent_links', on_delete=models.CASCADE)
    chat_id = models.BigIntegerField(db_index=True)
    tg_name = models.CharField(max_length=120, blank=True)
    tg_username = models.CharField(max_length=64, blank=True)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['student', 'chat_id'], name='parent_link_once')]

    def __str__(self):
        return f'{self.student_id} → {self.chat_id}'


class ParentNotice(models.Model):
    class Kind(models.TextChoices):
        ABSENT = 'absent', 'Darsga kelmadi'
        WEEKLY = 'weekly', 'Haftalik hisobot'

    student = models.ForeignKey('journal.Student', related_name='+', on_delete=models.CASCADE)
    kind = models.CharField(max_length=8, choices=Kind.choices)
    date = models.DateField()
    sent_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['student', 'kind', 'date'], name='parent_notice_once')]
