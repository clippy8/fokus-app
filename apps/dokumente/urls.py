from django.urls import path

from . import views

app_name = "dokumente"

urlpatterns = [
    path("", views.dokument_list, name="list"),
    path("add/", views.dokument_add, name="add"),
    path("lookup/", views.dokument_lookup, name="lookup"),
    path("<int:pk>/edit/", views.dokument_edit, name="edit"),
    path("<int:pk>/delete/", views.dokument_delete, name="delete"),
    path("<int:pk>/archive/", views.dokument_archive, name="archive"),
    path("<int:pk>/notizen/add/", views.dokument_notiz_add, name="notiz-add"),
    path("<int:pk>/notizen/export/", views.dokument_notizen_export, name="notizen-export"),
    path("<int:pk>/notizen/<int:note_pk>/", views.dokument_notiz_detail, name="notiz-detail"),
    path("<int:pk>/notizen/<int:note_pk>/delete/", views.dokument_notiz_delete, name="notiz-delete"),
]
