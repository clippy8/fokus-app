from django.contrib.contenttypes.models import ContentType
from django.db.models import Q
from rest_framework import viewsets
from rest_framework.exceptions import PermissionDenied

from apps.dokumente.models import Dokument
from apps.goals.models import Projekt

from .models import Note
from .serializers import NoteSerializer


def _owned_scope_filter(user):
    dokument_ct = ContentType.objects.get_for_model(Dokument)
    projekt_ct = ContentType.objects.get_for_model(Projekt)
    dokument_ids = Dokument.objects.filter(user=user).values_list("pk", flat=True)
    projekt_ids = Projekt.objects.filter(meilenstein__jahresziel__user=user).values_list("pk", flat=True)
    return Q(content_type=dokument_ct, object_id__in=dokument_ids) | Q(
        content_type=projekt_ct, object_id__in=projekt_ids
    )


class NoteViewSet(viewsets.ModelViewSet):
    serializer_class = NoteSerializer
    filterset_fields = ["content_type", "object_id"]

    def get_queryset(self):
        return Note.objects.filter(_owned_scope_filter(self.request.user))

    def perform_create(self, serializer):
        note = serializer.save()
        if not Note.objects.filter(pk=note.pk).filter(_owned_scope_filter(self.request.user)).exists():
            note.delete()
            raise PermissionDenied("Ungültiges Ziel für diese Notiz.")
