from rest_framework import viewsets

from .models import Dokument
from .serializers import DokumentSerializer


class DokumentViewSet(viewsets.ModelViewSet):
    serializer_class = DokumentSerializer
    filterset_fields = ["type", "status", "favorite"]

    def get_queryset(self):
        return Dokument.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)
