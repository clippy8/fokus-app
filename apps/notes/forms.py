from django import forms

from .models import Note


class NoteForm(forms.ModelForm):
    class Meta:
        model = Note
        fields = ["title", "body"]
        widgets = {
            "title": forms.TextInput(attrs={"class": "form-title-input", "placeholder": "Titel der Notiz"}),
            "body": forms.Textarea(attrs={"hidden": True}),
        }

    def __init__(self, *args, content_type=None, object_id=None, **kwargs):
        self._content_type = content_type
        self._object_id = object_id
        super().__init__(*args, **kwargs)

    def clean_title(self):
        title = self.cleaned_data["title"].strip()
        qs = Note.objects.filter(content_type=self._content_type, object_id=self._object_id, title__iexact=title)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError("Es gibt hier schon eine Notiz mit diesem Titel.")
        return title
