from django.db.models import Count
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.notes import panel as notes_panel
from apps.notes.models import Note
from apps.notes.serializers import NoteSerializer

from .models import Dokument
from .serializers import DokumentSerializer


class DokumentViewSet(viewsets.ModelViewSet):
    serializer_class = DokumentSerializer
    filterset_fields = ["type", "status", "favorite", "archiviert"]

    def get_queryset(self):
        return (
            Dokument.objects.filter(user=self.request.user)
            .select_related("genre")
            .annotate(notes_count=Count("notes"))
        )

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)

    @action(detail=True, methods=["get", "post"])
    def notes(self, request, pk=None):
        """
        Notizen eines Dokuments, ohne dass der Client die interne ContentType-ID kennen muss
        (die generische /notes/-API verlangt sie). Mobile Clients (Android-App) nutzen nur das hier.
        """
        dokument = self.get_object()
        scope = Note.scope_for(dokument)
        if request.method == "GET":
            notes = Note.objects.filter(**scope).order_by("-updated_at")
            return Response(NoteSerializer(notes, many=True).data)

        title = (request.data.get("title") or "").strip() or notes_panel._default_new_title(dokument)
        serializer = NoteSerializer(
            data={
                "content_type": scope["content_type"].pk,
                "object_id": scope["object_id"],
                "title": title,
                "body": request.data.get("body", ""),
            }
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)
