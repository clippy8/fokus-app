from rest_framework import viewsets
from rest_framework.exceptions import PermissionDenied

from .models import BodyMeasurement, Exercise, ExerciseCategory, FoodLogEntry, MuscleGroup, PlannedSet, Recipe, WorkoutSet
from .serializers import (
    BodyMeasurementSerializer,
    ExerciseCategorySerializer,
    ExerciseSerializer,
    FoodLogEntrySerializer,
    MuscleGroupSerializer,
    PlannedSetSerializer,
    RecipeSerializer,
    WorkoutSetSerializer,
)


class ExerciseCategoryViewSet(viewsets.ModelViewSet):
    queryset = ExerciseCategory.objects.all()
    serializer_class = ExerciseCategorySerializer


class MuscleGroupViewSet(viewsets.ModelViewSet):
    queryset = MuscleGroup.objects.all()
    serializer_class = MuscleGroupSerializer


class ExerciseViewSet(viewsets.ModelViewSet):
    serializer_class = ExerciseSerializer
    filterset_fields = ["active"]

    def get_queryset(self):
        return Exercise.objects.filter(user=self.request.user).prefetch_related("muscle_group_links__muscle_group")

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


class WorkoutSetViewSet(viewsets.ModelViewSet):
    serializer_class = WorkoutSetSerializer
    filterset_fields = ["exercise", "day"]

    def get_queryset(self):
        return WorkoutSet.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


class PlannedSetViewSet(viewsets.ModelViewSet):
    serializer_class = PlannedSetSerializer
    filterset_fields = ["exercise"]

    def get_queryset(self):
        return PlannedSet.objects.filter(exercise__user=self.request.user)

    def perform_create(self, serializer):
        exercise = serializer.validated_data["exercise"]
        if exercise.user_id != self.request.user.id:
            raise PermissionDenied("Nicht deine Übung.")
        serializer.save()


class BodyMeasurementViewSet(viewsets.ModelViewSet):
    serializer_class = BodyMeasurementSerializer

    def get_queryset(self):
        return BodyMeasurement.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


class RecipeViewSet(viewsets.ModelViewSet):
    serializer_class = RecipeSerializer

    def get_queryset(self):
        return Recipe.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


class FoodLogEntryViewSet(viewsets.ModelViewSet):
    serializer_class = FoodLogEntrySerializer
    filterset_fields = ["day", "recipe"]

    def get_queryset(self):
        return FoodLogEntry.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)
