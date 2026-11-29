"""Dars kuzatuvi (owner, 2026-11-29) — the administration (Rahbar, Admin,
Kuzatuvchi, the developer) sits in on a lesson and scores it against the
criteria (1–5), with what went well and what to improve; the teacher sees
it and may answer.

  Criterion   — one line of the checklist (the administration edits them)
  Observation — one visit: the scores are kept with each criterion's text
                as it was, so editing the checklist later never rewrites an
                old visit
"""

from django.conf import settings
from django.db import models

from common.subjects import CHOICES as SUBJECT_CHOICES

MIN_SCORE, MAX_SCORE = 1, 5


class Criterion(models.Model):
    text = models.CharField(max_length=200)
    order = models.PositiveSmallIntegerField(default=0)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ['order', 'id']

    def __str__(self):
        return self.text


class Observation(models.Model):
    teacher = models.ForeignKey(settings.AUTH_USER_MODEL, related_name='observations_received', on_delete=models.CASCADE)
    observer = models.ForeignKey(settings.AUTH_USER_MODEL, related_name='observations_made', null=True,
                                 on_delete=models.SET_NULL)
    # kept for when the observer's account is gone
    observer_name = models.CharField(max_length=200, blank=True)
    date = models.DateField()
    journal_class = models.ForeignKey('journal.JournalClass', related_name='observations', null=True, blank=True,
                                      on_delete=models.SET_NULL)
    class_label = models.CharField(max_length=200, blank=True)
    topic = models.CharField(max_length=300, blank=True)
    # Fizika or STEAM window (common/subjects.py): it shows in that one only
    fan = models.CharField(max_length=10, choices=SUBJECT_CHOICES, default='steam', db_index=True)
    # [{"id": criterion id, "text": "...", "score": 1..5}, ...]
    items = models.JSONField(default=list)
    average = models.FloatField(null=True, blank=True)
    strengths = models.TextField(blank=True)
    recommendations = models.TextField(blank=True)
    reply = models.TextField(blank=True)
    replied_at = models.DateTimeField(null=True, blank=True)
    seen_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-date', '-id']
        indexes = [models.Index(fields=['teacher', '-date']), models.Index(fields=['fan', '-date'])]

    def __str__(self):
        return f'{self.date} {self.teacher_id}'

    def recount(self):
        scores = [i.get('score') for i in self.items if isinstance(i.get('score'), int)]
        self.average = round(sum(scores) / len(scores), 2) if scores else None
