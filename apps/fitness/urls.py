from django.urls import path

from . import views

app_name = "fitness"

urlpatterns = [
    path("", views.fitness_index, name="index"),
    path("woche/<int:iso_year>/<int:iso_week>/", views.fitness_week, name="week"),

    path("exercises/", views.exercise_list, name="exercise-list"),
    path("exercises/add/", views.exercise_add, name="exercise-add"),
    path("exercises/<int:pk>/edit/", views.exercise_edit, name="exercise-edit"),
    path("exercises/<int:pk>/deactivate/", views.exercise_deactivate, name="exercise-deactivate"),
    path("exercises/<int:pk>/history/", views.exercise_history, name="exercise-history"),

    path("training/<str:date>/", views.workout_day, name="workout-day"),
    path("training/<str:date>/<int:exercise_id>/delete/", views.workout_group_delete, name="workout-group-delete"),

    path("koerperwerte/", views.body_measurement_list, name="body-measurement-list"),
    path("koerperwerte/add/", views.body_measurement_add, name="body-measurement-add"),
    path("gewicht/add/", views.weight_entry_add, name="weight-entry-add"),
    path("koerperwerte/<int:pk>/edit/", views.body_measurement_edit, name="body-measurement-edit"),
    path("koerperwerte/<int:pk>/delete/", views.body_measurement_delete, name="body-measurement-delete"),

    path("essen/<str:date>/", views.food_day, name="food-day"),
    path("essen/<str:date>/add/", views.food_entry_add, name="food-entry-add"),
    path("essen/eintrag/<int:pk>/edit/", views.food_entry_edit, name="food-entry-edit"),
    path("essen/eintrag/<int:pk>/delete/", views.food_entry_delete, name="food-entry-delete"),
]
