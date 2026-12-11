"""Sxema yig'ish — a teacher's own electric circuits from the lab's circuit
sandbox (frontend features/circuits). The drawing is kept as it is (parts
and wires, `data`); the browser does the simulation. A shared one can be
opened by colleagues of the same fan window and copied into their own."""

from django.conf import settings
from django.db import models

from common.subjects import CHOICES as SUBJECT_CHOICES


class Circuit(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, related_name='circuits', on_delete=models.CASCADE)
    title = models.CharField(max_length=120)
    # Fizika or STEAM window (common/subjects.py) it was made in; it lists there
    fan = models.CharField(max_length=10, choices=SUBJECT_CHOICES, default='steam', db_index=True)
    # {"v": 1, "parts": [{id, type, x, y, rot, props}], "wires": [{id, a: [part, pin], b: [part, pin]}]}
    data = models.JSONField(default=dict)
    # colleagues may open it (read-only) and copy it — set when it goes to the lenta
    shared = models.BooleanField(default=False)
    copied_from = models.ForeignKey('self', null=True, blank=True, related_name='copies', on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at']

    def __str__(self):
        return self.title
