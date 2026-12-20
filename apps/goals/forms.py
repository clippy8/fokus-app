from django import forms

from .models import Jahresziel, Meilenstein, Projekt, Todo


# HTML5 <input type="date"> requires the value attribute in ISO format (YYYY-MM-DD)
# regardless of UI locale. Without an explicit format, Django renders the value in the
# active locale's date format (e.g. German DD.MM.YYYY) when pre-filling an existing
# instance, which the browser then can't parse — the field silently shows up empty.
ISO_DATE_FORMAT = "%Y-%m-%d"

DATE_WIDGETS = {
    "start_date": forms.DateInput(attrs={"type": "date"}, format=ISO_DATE_FORMAT),
    "end_date": forms.DateInput(attrs={"type": "date"}, format=ISO_DATE_FORMAT),
}


def title_input_widget(placeholder, aria_label):
    return forms.TextInput(
        attrs={"class": "goal-title-input", "placeholder": placeholder, "aria-label": aria_label}
    )


class JahreszielForm(forms.ModelForm):
    class Meta:
        model = Jahresziel
        fields = [
            "title",
            "description",
            "start_date",
            "end_date",
            "start_value",
            "target_value",
            "current_value",
            "status",
        ]
        widgets = {
            **DATE_WIDGETS,
            "description": forms.Textarea(attrs={"rows": 3}),
        }


class OnboardingGoalForm(forms.ModelForm):
    class Meta:
        model = Jahresziel
        fields = ["title", "description", "start_date", "end_date", "start_value", "target_value"]
        widgets = {
            "title": title_input_widget("Titel, z. B. „Sportlich werden“", "Titel des Ziels"),
            **DATE_WIDGETS,
            "description": forms.Textarea(attrs={"rows": 2}),
        }
        labels = {
            "start_value": "Start",
            "target_value": "Ziel",
        }


class MeilensteinForm(forms.ModelForm):
    class Meta:
        model = Meilenstein
        fields = [
            "title",
            "description",
            "deadline",
            "start_value",
            "target_value",
            "current_value",
            "status",
        ]
        widgets = {
            "deadline": forms.DateInput(attrs={"type": "date"}, format=ISO_DATE_FORMAT),
            "description": forms.Textarea(attrs={"rows": 3}),
        }


class OnboardingMeilensteinForm(forms.ModelForm):
    class Meta:
        model = Meilenstein
        fields = ["title", "description", "deadline", "start_value", "target_value"]
        widgets = {
            "title": title_input_widget("Name des Meilensteins", "Name des Meilensteins"),
            "deadline": forms.DateInput(attrs={"type": "date"}, format=ISO_DATE_FORMAT),
            "description": forms.Textarea(attrs={"rows": 2}),
        }
        labels = {
            "start_value": "Start",
            "target_value": "Ziel",
        }


class ProjektForm(forms.ModelForm):
    class Meta:
        model = Projekt
        fields = ["title", "description", "next_step", "start_date", "end_date", "status"]
        widgets = {
            **DATE_WIDGETS,
            "description": forms.Textarea(attrs={"rows": 3}),
        }


class ProjektCreateForm(forms.ModelForm):
    class Meta:
        model = Projekt
        fields = ["meilenstein", "title", "description", "next_step", "start_date", "end_date", "status"]
        widgets = {
            "title": forms.TextInput(
                attrs={"class": "form-title-input", "placeholder": "Neues Projekt", "autofocus": True}
            ),
            **DATE_WIDGETS,
            "description": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        queryset = Meilenstein.objects.filter(jahresziel__user=user, jahresziel__archived=False)
        instance = kwargs.get("instance")
        if instance and instance.pk and instance.meilenstein_id not in queryset.values_list("pk", flat=True):
            queryset = Meilenstein.objects.filter(pk=instance.meilenstein_id) | queryset
        queryset = queryset.select_related("jahresziel").order_by(
            "jahresziel__end_date", "jahresziel__order", "jahresziel_id", "deadline", "order", "id"
        )
        field = self.fields["meilenstein"]
        field.queryset = queryset
        field.choices = self._grouped_meilenstein_choices(queryset, field.empty_label)

    @staticmethod
    def _grouped_meilenstein_choices(meilensteine, empty_label):
        """Group the dropdown by Jahresziel (<optgroup>), Meilensteine by deadline within."""
        groups = []
        for meilenstein in meilensteine:
            ziel = meilenstein.jahresziel
            if not groups or groups[-1][0] != ziel.pk:
                label = f"{ziel.title} (archiviert)" if ziel.archived else ziel.title
                groups.append((ziel.pk, label, []))
            groups[-1][2].append((meilenstein.pk, f"{meilenstein.title} · bis {meilenstein.deadline:%d.%m.%Y}"))
        choices = [("", empty_label)] if empty_label is not None else []
        return choices + [(label, options) for _, label, options in groups]


class OnboardingProjektIdeaForm(forms.ModelForm):
    class Meta:
        model = Projekt
        fields = ["title", "next_step", "start_date", "end_date"]
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "Projektidee"}),
            "next_step": forms.TextInput(attrs={"placeholder": "Nächster Schritt (optional)"}),
            **DATE_WIDGETS,
        }
        labels = {
            "start_date": "Von",
            "end_date": "Bis",
        }


class TodoForm(forms.ModelForm):
    class Meta:
        model = Todo
        fields = ["title", "description", "due_date", "projekt"]
        labels = {
            "description": "Beschreibung",
            "due_date": "Fällig am",
        }
        widgets = {
            "title": forms.TextInput(
                attrs={"class": "form-title-input", "placeholder": "Neues ToDo", "autofocus": True}
            ),
            "description": forms.Textarea(attrs={"rows": 3}),
            "due_date": forms.DateInput(attrs={"type": "date"}, format=ISO_DATE_FORMAT),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if user is not None:
            self.fields["projekt"].queryset = Projekt.objects.filter(meilenstein__jahresziel__user=user)
