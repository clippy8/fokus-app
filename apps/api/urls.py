from django.urls import include, path
from rest_framework.authtoken.views import obtain_auth_token
from rest_framework.routers import DefaultRouter

from apps.accounts.api_views import ProfileDetailAPIView
from apps.dailydash.api_views import DayRoutineCheckViewSet, DayViewSet, RoutineItemViewSet
from apps.dokumente.api_views import DokumentViewSet
from apps.finanzen.api_views import DepotPositionViewSet, FinanceEntryViewSet
from apps.fitness.api_views import (
    BodyMeasurementViewSet,
    ExerciseCategoryViewSet,
    ExerciseViewSet,
    FoodLogEntryViewSet,
    MuscleGroupViewSet,
    PlannedSetViewSet,
    WorkoutSetViewSet,
)
from apps.goals.api_views import (
    JahreszielViewSet,
    MeilensteinViewSet,
    ProjectWeekFocusViewSet,
    ProjektViewSet,
    TodoViewSet,
)
from apps.habits.api_views import DailyHabitCheckViewSet, HabitViewSet, WeeklyHabitCheckViewSet
from apps.notes.api_views import NoteViewSet
from apps.reviews.api_views import WeeklyReviewViewSet

router = DefaultRouter()
router.register("days", DayViewSet, basename="day")
router.register("routine-items", RoutineItemViewSet, basename="routine-item")
router.register("routine-checks", DayRoutineCheckViewSet, basename="routine-check")
router.register("habits", HabitViewSet, basename="habit")
router.register("daily-habit-checks", DailyHabitCheckViewSet, basename="daily-habit-check")
router.register("weekly-habit-checks", WeeklyHabitCheckViewSet, basename="weekly-habit-check")
router.register("jahresziele", JahreszielViewSet, basename="jahresziel")
router.register("meilensteine", MeilensteinViewSet, basename="meilenstein")
router.register("projekte", ProjektViewSet, basename="projekt")
router.register("project-week-focus", ProjectWeekFocusViewSet, basename="project-week-focus")
router.register("todos", TodoViewSet, basename="todo")
router.register("weekly-reviews", WeeklyReviewViewSet, basename="weekly-review")
router.register("exercise-categories", ExerciseCategoryViewSet, basename="exercise-category")
router.register("muscle-groups", MuscleGroupViewSet, basename="muscle-group")
router.register("exercises", ExerciseViewSet, basename="exercise")
router.register("workout-sets", WorkoutSetViewSet, basename="workout-set")
router.register("planned-sets", PlannedSetViewSet, basename="planned-set")
router.register("body-measurements", BodyMeasurementViewSet, basename="body-measurement")
router.register("food-log-entries", FoodLogEntryViewSet, basename="food-log-entry")
router.register("finance-entries", FinanceEntryViewSet, basename="finance-entry")
router.register("depot-positions", DepotPositionViewSet, basename="depot-position")
router.register("dokumente", DokumentViewSet, basename="dokument")
router.register("notes", NoteViewSet, basename="note")

urlpatterns = [
    path("auth/token/", obtain_auth_token, name="api-token-auth"),
    path("profile/", ProfileDetailAPIView.as_view(), name="profile-detail"),
    path("", include(router.urls)),
]
