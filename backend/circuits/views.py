"""Sxema yig'ish (/api/circuits/).

  ''            — one's own circuits of the window (?shared=1: colleagues' shared ones); POST a new one
  <id>/         — GET (own, or a colleague's shared one), PATCH / DELETE (own only)
  <id>/copy/    — POST: a copy of it (own, or a shared one) becomes one's own
"""

from django.db.models import Q
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from common.permissions import IsApproved
from common.subjects import main_subject, window

from .models import Circuit
from .serializers import CircuitSerializer

MAX_PER_PERSON = 200


class CircuitViewSet(viewsets.ModelViewSet):
    serializer_class = CircuitSerializer
    permission_classes = [IsApproved]
    pagination_class = None

    def get_queryset(self):
        user = self.request.user
        qs = Circuit.objects.select_related('owner')
        fan = window(self.request)
        if self.action == 'list':
            if self.request.query_params.get('shared'):
                qs = qs.filter(shared=True).exclude(owner=user)
            else:
                qs = qs.filter(owner=user)
            return qs.filter(fan=fan) if fan else qs
        # one circuit: one's own, or a shared one of a window this person may see
        return qs.filter(Q(owner=user) | Q(shared=True))

    def _check_room(self):
        if Circuit.objects.filter(owner=self.request.user).count() >= MAX_PER_PERSON:
            raise ValidationError({'detail': f"Ko'pi bilan {MAX_PER_PERSON} ta sxema saqlash mumkin. Keraksizlarini o'chiring."})

    def perform_create(self, serializer):
        self._check_room()
        user = self.request.user
        serializer.save(owner=user, fan=window(self.request) or main_subject(user))

    def _own(self, obj):
        if obj.owner_id != self.request.user.id:
            raise PermissionDenied("Bu sxema sizniki emas — nusxa olib, o'zingiznikida o'zgartiring.")

    def perform_update(self, serializer):
        self._own(serializer.instance)
        serializer.save()

    def perform_destroy(self, instance):
        self._own(instance)
        instance.delete()

    @action(detail=True, methods=['post'])
    def copy(self, request, pk=None):
        src = self.get_object()
        self._check_room()
        c = Circuit.objects.create(owner=request.user, title=f'{src.title} (nusxa)'[:120], data=src.data,
                                   fan=window(request) or src.fan, copied_from=src)
        return Response(CircuitSerializer(c, context={'request': request}).data, status=status.HTTP_201_CREATED)
