from django.contrib import admin

from .models import Dokument, Genre


@admin.register(Dokument)
class DokumentAdmin(admin.ModelAdmin):
    list_display = ("user", "type", "title", "genre", "status", "favorite", "rating")
    list_filter = ("user", "type", "status", "favorite")


@admin.register(Genre)
class GenreAdmin(admin.ModelAdmin):
    list_display = ("user", "type", "name")
    list_filter = ("user", "type")
