from rest_framework import serializers

from .models import WeeklyReview


class WeeklyReviewSerializer(serializers.ModelSerializer):
    class Meta:
        model = WeeklyReview
        fields = [
            "id",
            "iso_year",
            "iso_week",
            "habit_reflection_good",
            "habit_reflection_improve",
            "fitness_reflection_good",
            "fitness_reflection_improve",
            "weekly_goal_projekt",
            "weekly_goal_achieved",
            "weekly_goal_reflection",
            "confirmed_jahresziele",
            "confirmed_meilensteine",
            "confirmed_projekte",
            "status",
            "created_at",
            "completed_at",
        ]
        read_only_fields = ["id", "iso_year", "iso_week", "created_at"]
