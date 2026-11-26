from django import forms

from .models import Dokument, Genre, Notizeintrag


class DokumentImageInput(forms.ClearableFileInput):
    template_name = "dokumente/widgets/dokument_image_input.html"


class DokumentForm(forms.ModelForm):
    genre = forms.CharField(
        max_length=100,
        required=False,
        label="Genre",
        widget=forms.TextInput(
            attrs={"autocomplete": "off", "placeholder": "z. B. Fantasy", "class": "genre-combobox-input"}
        ),
    )
    field_order = [
        "type",
        "title",
        "genre",
        "status",
        "favorite",
        "archiviert",
        "calories_kcal_per_100g",
        "protein_g_per_100g",
        "rating",
        "comment",
        "url",
        "image",
    ]

    class Meta:
        model = Dokument
        fields = [
            "type",
            "title",
            "status",
            "favorite",
            "archiviert",
            "calories_kcal_per_100g",
            "protein_g_per_100g",
            "rating",
            "comment",
            "url",
            "image",
        ]
        widgets = {
            "title": forms.TextInput(
                attrs={"placeholder": "Neues Dokument", "autofocus": True, "class": "form-title-input"}
            ),
            "rating": forms.NumberInput(attrs={"min": 1, "max": 5}),
            "comment": forms.Textarea(attrs={"rows": 4}),
            "url": forms.URLInput(attrs={"placeholder": "https://..."}),
            "calories_kcal_per_100g": forms.NumberInput(attrs={"min": 0}),
            "protein_g_per_100g": forms.NumberInput(attrs={"min": 0, "step": "0.1"}),
            "image": DokumentImageInput(),
        }

    def __init__(self, *args, user=None, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.genre_id:
            self.fields["genre"].initial = self.instance.genre.name

    def save(self, commit=True):
        dokument = super().save(commit=False)
        dokument.genre = Genre.get_or_create_by_name(self.user, dokument.type, self.cleaned_data.get("genre"))
        if commit:
            dokument.save()
        return dokument


class NotizeintragForm(forms.ModelForm):
    class Meta:
        model = Notizeintrag
        fields = ["text"]
        widgets = {
            "text": forms.Textarea(attrs={"rows": 3, "placeholder": "Neue Notiz..."}),
        }
        labels = {"text": ""}
