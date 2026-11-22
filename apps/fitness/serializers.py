from rest_framework import serializers

from .models import (
    BodyMeasurement,
    Exercise,
    ExerciseCategory,
    ExerciseMuscleGroup,
    FoodLogEntry,
    MuscleGroup,
    PlannedSet,
    Recipe,
    WorkoutSet,
)


class ExerciseCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = ExerciseCategory
        fields = ["id", "code", "name"]
        read_only_fields = ["id"]


class MuscleGroupSerializer(serializers.ModelSerializer):
    class Meta:
        model = MuscleGroup
        fields = ["id", "code", "name"]
        read_only_fields = ["id"]


class ExerciseSerializer(serializers.ModelSerializer):
    primary_muscle_groups = serializers.SerializerMethodField()
    secondary_muscle_groups = serializers.SerializerMethodField()

    class Meta:
        model = Exercise
        fields = [
            "id",
            "name",
            "equipment_number",
            "comment",
            "image",
            "categories",
            "primary_muscle_groups",
            "secondary_muscle_groups",
            "active",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]

    def get_primary_muscle_groups(self, obj):
        return [link.muscle_group.code for link in obj.muscle_group_links.all() if link.role == ExerciseMuscleGroup.PRIMARY]

    def get_secondary_muscle_groups(self, obj):
        return [link.muscle_group.code for link in obj.muscle_group_links.all() if link.role == ExerciseMuscleGroup.SECONDARY]


class WorkoutSetSerializer(serializers.ModelSerializer):
    class Meta:
        model = WorkoutSet
        fields = ["id", "exercise", "day", "set_number", "reps", "weight_kg", "created_at"]
        read_only_fields = ["id", "created_at"]


class PlannedSetSerializer(serializers.ModelSerializer):
    class Meta:
        model = PlannedSet
        fields = ["id", "exercise", "set_number", "reps", "weight_kg"]
        read_only_fields = ["id"]


class BodyMeasurementSerializer(serializers.ModelSerializer):
    class Meta:
        model = BodyMeasurement
        fields = [
            "id",
            "date",
            "height_cm",
            "weight_kg",
            "body_fat_percent",
            "skeletal_muscle_mass_kg",
            "phase_angle_degrees",
            "phase_angle_percentile",
            "water_ratio_percent",
            "muscle_right_arm_kg",
            "muscle_left_arm_kg",
            "muscle_torso_kg",
            "muscle_right_leg_kg",
            "muscle_left_leg_kg",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]


class RecipeSerializer(serializers.ModelSerializer):
    class Meta:
        model = Recipe
        fields = ["id", "name", "text", "image", "calories_kcal_per_100g", "protein_g_per_100g", "created_at"]
        read_only_fields = ["id", "created_at"]


class FoodLogEntrySerializer(serializers.ModelSerializer):
    class Meta:
        model = FoodLogEntry
        fields = ["id", "day", "name", "recipe", "amount_g", "calories_kcal", "protein_g", "created_at"]
        read_only_fields = ["id", "created_at"]
