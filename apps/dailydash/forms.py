from django import forms

from .models import RoutineItem


class RoutineItemForm(forms.ModelForm):
    timing = forms.ChoiceField(choices=RoutineItem.TIMING_CHOICES, widget=forms.RadioSelect, initial=RoutineItem.MORNING)

    class Meta:
        model = RoutineItem
        fields = ["name", "timing", "order"]
        labels = {
            "name": "Name",
            "timing": "Zeitpunkt",
            "order": "Reihenfolge",
        }
        widgets = {
            "name": forms.TextInput(
                attrs={"class": "form-title-input", "placeholder": "Neuer Punkt", "autofocus": True}
            ),
            "order": forms.NumberInput(attrs={"min": 0}),
        }


class OnboardingRoutineItemForm(forms.ModelForm):
    class Meta:
        model = RoutineItem
        fields = ["name"]
        widgets = {
            "name": forms.TextInput(attrs={"placeholder": "Punkt der Routine"}),
        }
