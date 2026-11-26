from django import forms
from django.forms import inlineformset_factory, modelformset_factory

from apps.dokumente.models import Dokument

from .models import (
    BodyMeasurement,
    Exercise,
    ExerciseMuscleGroup,
    FoodLogEntry,
    MuscleGroup,
    PlannedSet,
    WorkoutSet,
)


class ExerciseImageInput(forms.ClearableFileInput):
    template_name = "fitness/widgets/exercise_image_input.html"


class ExerciseForm(forms.ModelForm):
    primary_muscle_groups = forms.ModelMultipleChoiceField(
        queryset=MuscleGroup.objects.all(),
        to_field_name="code",
        required=False,
        widget=forms.CheckboxSelectMultiple,
        label="Hauptmuskelgruppen",
        initial=[],
    )
    secondary_muscle_groups = forms.ModelMultipleChoiceField(
        queryset=MuscleGroup.objects.all(),
        to_field_name="code",
        required=False,
        widget=forms.CheckboxSelectMultiple,
        label="Nebenmuskelgruppen",
        initial=[],
    )

    class Meta:
        model = Exercise
        fields = ["name", "equipment_number", "comment", "image", "categories", "is_global"]
        widgets = {
            "name": forms.TextInput(
                attrs={"class": "form-title-input", "placeholder": "Name der Übung", "autofocus": True}
            ),
            "categories": forms.CheckboxSelectMultiple,
            "comment": forms.Textarea(attrs={"rows": 4}),
            "image": ExerciseImageInput(),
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
            "date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }


class WeightEntryForm(forms.ModelForm):
    class Meta:
        model = BodyMeasurement
        fields = ["date", "weight_kg"]
        widgets = {
            "date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }


class FoodLogEntryForm(forms.ModelForm):
    class Meta:
        model = FoodLogEntry
        fields = ["name", "recipe", "amount_g", "calories_kcal", "protein_g"]
        labels = {
            "recipe": "Rezept",
            "calories_kcal": "Kalorien (kcal)",
            "protein_g": "Protein (g)",
        }
        widgets = {
            "name": forms.TextInput(
                attrs={"class": "form-title-input", "placeholder": "z. B. Haferflocken mit Banane", "autofocus": True}
            ),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if user is not None:
            self.fields["recipe"].queryset = Dokument.objects.filter(user=user, type=Dokument.REZEPT)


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
