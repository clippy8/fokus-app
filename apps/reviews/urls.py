from django.urls import path

from . import views

app_name = "reviews"

urlpatterns = [
    path("", views.current, name="current"),
    path("history/", views.history, name="history"),
    path("<int:iso_year>/<int:iso_week>/", views.detail, name="detail"),
    path(
        "<int:iso_year>/<int:iso_week>/habit-reflection/",
        views.save_habit_reflection,
        name="save-habit-reflection",
    ),
    path(
        "<int:iso_year>/<int:iso_week>/fitness-reflection/",
        views.save_fitness_reflection,
        name="save-fitness-reflection",
    ),
    path(
        "<int:iso_year>/<int:iso_week>/wochenziel-review/",
        views.save_weekly_goal_review,
        name="save-weekly-goal-review",
    ),
    path(
        "<int:iso_year>/<int:iso_week>/wochenziel-neu/",
        views.save_new_weekly_goal,
        name="save-new-weekly-goal",
    ),
    path("<int:iso_year>/<int:iso_week>/status/", views.save_status, name="save-status"),
    path(
        "<int:iso_year>/<int:iso_week>/confirm/<str:kind>/<int:object_pk>/",
        views.toggle_confirmation,
        name="toggle-confirmation",
    ),
]
