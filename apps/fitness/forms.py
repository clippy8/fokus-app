from django import forms
from django.forms import inlineformset_factory, modelformset_factory

from .models import (
    BodyMeasurement,
    Exercise,
    ExerciseMuscleGroup,
    FoodLogEntry,
    MuscleGroup,
    PlannedSet,
    Recipe,
    WorkoutSet,
)


class ExerciseForm(forms.ModelForm):
    primary_muscle_groups = forms.ModelMultipleChoiceField(
        queryset=MuscleGroup.objects.all(),
        to_field_name="code",
        required=False,
        widget=forms.CheckboxSelectMultiple,
        label="Hauptmuskelgruppen",
    )
    secondary_muscle_groups = forms.ModelMultipleChoiceField(
        queryset=MuscleGroup.objects.all(),
        to_field_name="code",
        required=False,
        widget=forms.CheckboxSelectMultiple,
        label="Nebenmuskelgruppen",
    )

    class Meta:
        model = Exercise
        fields = ["name", "equipment_number", "comment", "image", "categories"]
        widgets = {
            "name": forms.TextInput(attrs={"class": "goal-title-input", "placeholder": "Name der Übung"}),
            "categories": forms.CheckboxSelectMultiple,
            "comment": forms.Textarea(attrs={"rows": 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            links = list(self.instance.muscle_group_links.all())
            self.fields["primary_muscle_groups"].initial = [
                link.muscle_group.code for link in links if link.role == ExerciseMuscleGroup.PRIMARY
            ]
            self.fields["secondary_muscle_groups"].initial = [
                link.muscle_group.code for link in links if link.role == ExerciseMuscleGroup.SECONDARY
            ]

    def save_muscle_groups(self, exercise):
        primary = list(self.cleaned_data.get("primary_muscle_groups") or [])
        secondary = [
            mg for mg in (self.cleaned_data.get("secondary_muscle_groups") or []) if mg not in primary
        ]
        exercise.muscle_group_links.all().delete()
        ExerciseMuscleGroup.objects.bulk_create(
            [
                ExerciseMuscleGroup(exercise=exercise, muscle_group=mg, role=ExerciseMuscleGroup.PRIMARY)
                for mg in primary
            ]
            + [
                ExerciseMuscleGroup(exercise=exercise, muscle_group=mg, role=ExerciseMuscleGroup.SECONDARY)
                for mg in secondary
            ]
        )


class BodyMeasurementForm(forms.ModelForm):
    class Meta:
        model = BodyMeasurement
        fields = [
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
        ]
        widgets = {
            "date": forms.DateInput(attrs={"type": "date"}),
        }


class RecipeForm(forms.ModelForm):
    class Meta:
        model = Recipe
        fields = ["name", "text", "image", "calories_kcal_per_100g", "protein_g_per_100g"]
        widgets = {
            "text": forms.Textarea(attrs={"rows": 6}),
        }


class FoodLogEntryForm(forms.ModelForm):
    class Meta:
        model = FoodLogEntry
        fields = ["name", "recipe", "amount_g", "calories_kcal", "protein_g"]

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if user is not None:
            self.fields["recipe"].queryset = Recipe.objects.filter(user=user)


class WorkoutSetEntryForm(forms.ModelForm):
    class Meta:
        model = WorkoutSet
        fields = ["reps", "weight_kg"]


WorkoutSetFormSet = modelformset_factory(WorkoutSet, form=WorkoutSetEntryForm, extra=1, can_delete=True)


class PlannedSetEntryForm(forms.ModelForm):
    class Meta:
        model = PlannedSet
        fields = ["reps", "weight_kg"]


PlannedSetFormSet = inlineformset_factory(
    Exercise,
    PlannedSet,
    form=PlannedSetEntryForm,
    fk_name="exercise",
    extra=1,
    can_delete=True,
)
