from rest_framework import serializers

from .models import Note


class NoteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Note
        fields = ["id", "content_type", "object_id", "title", "slug", "body", "created_at", "updated_at"]
        read_only_fields = ["id", "slug", "created_at", "updated_at"]
