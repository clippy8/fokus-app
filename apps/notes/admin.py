from django.contrib import admin

from .models import Note


@admin.register(Note)
class NoteAdmin(admin.ModelAdmin):
    list_display = ("title", "content_type", "object_id", "updated_at")
    list_filter = ("content_type",)
    search_fields = ("title", "body")
