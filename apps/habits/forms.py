from django import forms

from .models import Habit


class HabitForm(forms.ModelForm):
    frequency = forms.ChoiceField(choices=Habit.FREQUENCY_CHOICES, widget=forms.RadioSelect)

    class Meta:
        model = Habit
        fields = ["name", "frequency"]
        widgets = {
            "name": forms.TextInput(
                attrs={"class": "form-title-input", "placeholder": "Neuer Habit", "autofocus": True}
            ),
        }
