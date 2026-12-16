from django import forms

from . import media_lookup
from .models import Dokument, Genre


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
    # Set by the book/film suggestion picker: cover is downloaded on save,
    # unless the user uploaded an own image.
    image_url = forms.URLField(required=False, widget=forms.HiddenInput, assume_scheme="https")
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

    def clean_image_url(self):
        url = self.cleaned_data.get("image_url")
        if url and not media_lookup.is_allowed_image_url(url):
            raise forms.ValidationError("Bildquelle wird nicht unterstützt.")
        return url

    def save(self, commit=True):
        dokument = super().save(commit=False)
        dokument.genre = Genre.get_or_create_by_name(self.user, dokument.type, self.cleaned_data.get("genre"))
        image_url = self.cleaned_data.get("image_url")
        if image_url and not self.files.get(self.add_prefix("image")):
            cover = media_lookup.download_image(image_url)
            if cover:
                dokument.image = cover
        if commit:
            dokument.save()
        return dokument
