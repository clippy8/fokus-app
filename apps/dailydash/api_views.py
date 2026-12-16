from datetime import date as date_cls

from django.http import Http404
from django.utils import timezone
from rest_framework import mixins, viewsets
from rest_framework.exceptions import PermissionDenied
from rest_framework.decorators import action
from rest_framework.response import Response

from .models import Day, DayRoutineCheck, RoutineItem
from .serializers import DayRoutineCheckSerializer, DaySerializer, RoutineItemSerializer
from .services import get_or_create_day, is_day_editable


class DayViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.UpdateModelMixin, viewsets.GenericViewSet):
    """Tage inkl. Routine-Checks. Schreibbar ist nur das Tagebuch (journal_text), und wie im
    Web (dailydash.views.save_journal) nur für heute und gestern."""

    serializer_class = DaySerializer
    lookup_field = "date"

    def get_queryset(self):
        return Day.objects.filter(user=self.request.user)

    def get_object(self):
        if self.request.method not in ("PUT", "PATCH"):
            return super().get_object()
        try:
            parsed_date = date_cls.fromisoformat(self.kwargs[self.lookup_field])
        except ValueError:
            raise Http404
        if parsed_date > timezone.localdate() or not is_day_editable(parsed_date):
            raise PermissionDenied("Dieser Tag ist nicht mehr editierbar.")
        # Gestern wurde die App evtl. nicht geöffnet: dann gibt es den Tag noch nicht.
        return get_or_create_day(self.request.user, parsed_date)

    @action(detail=False, methods=["get"])
    def today(self, request):
        day = get_or_create_day(request.user, timezone.localdate())
        return Response(self.get_serializer(day).data)


class RoutineItemViewSet(viewsets.ModelViewSet):
    serializer_class = RoutineItemSerializer
    filterset_fields = ["timing", "active"]

    def get_queryset(self):
        return RoutineItem.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


class DayRoutineCheckViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.UpdateModelMixin, viewsets.GenericViewSet):
    serializer_class = DayRoutineCheckSerializer
    filterset_fields = ["day", "checked"]

    def get_queryset(self):
        return DayRoutineCheck.objects.filter(day__user=self.request.user)

    def perform_update(self, serializer):
        checked = serializer.validated_data.get("checked")
        extra = {"checked_at": timezone.now() if checked else None} if checked is not None else {}
        serializer.save(**extra)
