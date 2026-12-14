from django.urls import path

from . import views

app_name = "goals"

urlpatterns = [
    path("", views.goals_overview, name="list"),
    path("jahresziele/", views.jahresziele_list, name="jahresziele-list"),
    path("add/", views.jahresziel_add, name="jahresziel-add"),
    path("<int:pk>/card/", views.jahresziel_card, name="jahresziel-card"),
    path("<int:pk>/edit/", views.jahresziel_edit, name="jahresziel-edit"),
    path("<int:pk>/archive/", views.jahresziel_archive, name="jahresziel-archive"),
    path("<int:jahresziel_pk>/meilensteine/", views.meilensteine_row, name="meilensteine-row"),
    path("<int:jahresziel_pk>/meilensteine/add/", views.meilenstein_add, name="meilenstein-add"),
    path("meilensteine/<int:pk>/card/", views.meilenstein_card, name="meilenstein-card"),
    path("meilensteine/<int:pk>/edit/", views.meilenstein_edit, name="meilenstein-edit"),
    path("meilensteine/<int:meilenstein_pk>/projekte/", views.projekte_list, name="projekte-list"),
    path("meilensteine/<int:meilenstein_pk>/projekte/add/", views.projekt_add, name="projekt-add"),
    path("projekte/neu/", views.projekt_create, name="projekt-create"),
    path("projekte/uebersicht/", views.projekt_timeline, name="projekt-timeline"),
    path("projekte/<int:pk>/row/", views.projekt_row, name="projekt-row"),
    path("projekte/<int:pk>/edit/", views.projekt_edit, name="projekt-edit"),
    path("projekte/<int:pk>/delete/", views.projekt_delete, name="projekt-delete"),
    path("projekte/<int:pk>/toggle-focus/", views.projekt_toggle_focus, name="projekt-toggle-focus"),
    path("projekte/<int:pk>/update-dates/", views.projekt_update_dates, name="projekt-update-dates"),
    path("projekte/<int:pk>/notizen/add/", views.projekt_notiz_add, name="projekt-notiz-add"),
    path("projekte/<int:pk>/notizen/export/", views.projekt_notizen_export, name="projekt-notizen-export"),
    path("projekte/<int:pk>/notizen/<int:note_pk>/", views.projekt_notiz_detail, name="projekt-notiz-detail"),
    path("projekte/<int:pk>/notizen/<int:note_pk>/delete/", views.projekt_notiz_delete, name="projekt-notiz-delete"),
    path("todos/", views.todo_list, name="todo-list"),
    path("todos/add/", views.todo_add, name="todo-add"),
    path("todos/<int:pk>/edit/", views.todo_edit, name="todo-edit"),
    path("todos/<int:pk>/toggle-done/", views.todo_toggle_done, name="todo-toggle-done"),
]
