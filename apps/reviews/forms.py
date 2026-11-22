from django import forms

from apps.goals.models import Projekt

from .models import WeeklyReview


class HabitReflectionForm(forms.ModelForm):
    class Meta:
        model = WeeklyReview
        fields = ["habit_reflection_good", "habit_reflection_improve"]
        widgets = {
            "habit_reflection_good": forms.Textarea(attrs={"rows": 3}),
            "habit_reflection_improve": forms.Textarea(attrs={"rows": 3}),
        }
        labels = {
            "habit_reflection_good": "Was war gut?",
            "habit_reflection_improve": "Was könnte diese Woche besser sein?",
        }


class FitnessReflectionForm(forms.ModelForm):
    class Meta:
        model = WeeklyReview
        fields = ["fitness_reflection_good", "fitness_reflection_improve"]
        widgets = {
            "fitness_reflection_good": forms.Textarea(attrs={"rows": 3}),
            "fitness_reflection_improve": forms.Textarea(attrs={"rows": 3}),
        }
        labels = {
            "fitness_reflection_good": "Was war gut?",
            "fitness_reflection_improve": "Was könnte diese Woche besser sein?",
        }


class WeeklyGoalReviewForm(forms.ModelForm):
    class Meta:
        model = WeeklyReview
        fields = ["weekly_goal_achieved", "weekly_goal_reflection"]
        widgets = {"weekly_goal_reflection": forms.Textarea(attrs={"rows": 3})}
        labels = {
            "weekly_goal_achieved": "Wochenziel erreicht?",
            "weekly_goal_reflection": "Warum ja, warum nein?",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["weekly_goal_achieved"].choices = [("", "---------"), *WeeklyReview.ACHIEVED_CHOICES]


class NewWeeklyGoalForm(forms.ModelForm):
    class Meta:
        model = WeeklyReview
        fields = ["weekly_goal_projekt"]
        labels = {"weekly_goal_projekt": "Wochenziel (Projekt)"}

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["weekly_goal_projekt"].queryset = (
            Projekt.objects.filter(meilenstein__jahresziel__user=user)
            .exclude(status__in=[Projekt.COMPLETED, Projekt.ABANDONED])
            .select_related("meilenstein", "meilenstein__jahresziel")
        )
        self.fields["weekly_goal_projekt"].label_from_instance = (
            lambda p: f"{p.meilenstein.jahresziel.title} › {p.meilenstein.title} › {p.title}"
        )
        self.fields["weekly_goal_projekt"].empty_label = "— kein Wochenziel —"


class StatusForm(forms.ModelForm):
    class Meta:
        model = WeeklyReview
        fields = ["status"]
