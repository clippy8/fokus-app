from django import forms
from django.urls import reverse_lazy

from .models import DepotPosition, FinanceEntry
from .quotes import AmbiguousSecurity, QuoteError, UnknownSecurity
from .services import identify_security

# HTML5 <input type="datetime-local"> requires the value attribute in ISO format
# (YYYY-MM-DDTHH:MM) regardless of UI locale. Without an explicit format, Django renders
# the value in the active locale's format when pre-filling an existing instance, which the
# browser then can't parse — the field silently shows up empty.
ISO_DATETIME_FORMAT = "%Y-%m-%dT%H:%M"


class FinanceEntryForm(forms.ModelForm):
    timestamp = forms.DateTimeField(
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}, format=ISO_DATETIME_FORMAT),
        input_formats=[ISO_DATETIME_FORMAT],
    )

    class Meta:
        model = FinanceEntry
        fields = ["name", "tag", "amount", "timestamp", "category"]
        widgets = {
            "name": forms.TextInput(attrs={"placeholder": "z. B. Netflix"}),
            "tag": forms.TextInput(attrs={"placeholder": "z. B. Unterhaltung"}),
            "amount": forms.NumberInput(attrs={"step": "0.01"}),
        }


class FinanceImportForm(forms.Form):
    MAX_SIZE = 5 * 1024 * 1024

    file = forms.FileField(
        label="CSV-Datei",
        widget=forms.ClearableFileInput(attrs={"accept": ".csv,text/csv"}),
        help_text="Export von Girokonto, Kreditkarte oder PayPal. Das Format wird automatisch erkannt.",
    )

    def clean_file(self):
        file = self.cleaned_data["file"]
        if file.size > self.MAX_SIZE:
            raise forms.ValidationError("Die Datei ist zu groß (höchstens 5 MB).")
        return file


class DepotPositionForm(forms.ModelForm):
    """Adds a position: looks up the security and fills in its data."""

    security = forms.CharField(
        label="WKN, ISIN oder Name",
        max_length=200,
        widget=forms.TextInput(attrs={
            "placeholder": "z. B. A1JX52, IE00B3RBWM25 oder Vanguard All-World",
            "autocomplete": "off",
            "autofocus": True,
            "hx-get": reverse_lazy("finanzen:depot-search"),
            "hx-trigger": "input changed delay:400ms, load",
            "hx-target": "#depot-suggestions",
            "hx-sync": "this:replace",
        }),
    )

    class Meta:
        model = DepotPosition
        fields = ["quantity", "purchase_price"]
        widgets = {
            "quantity": forms.NumberInput(attrs={"step": "any", "min": "0"}),
            "purchase_price": forms.NumberInput(attrs={"step": "any", "min": "0"}),
        }

    field_order = ["security", "quantity", "purchase_price"]

    def clean(self):
        cleaned = super().clean()
        if self.errors:
            return cleaned
        try:
            security = identify_security(cleaned["security"])
        except UnknownSecurity:
            self.add_error("security", "Dazu wurde kein Wertpapier gefunden.")
        except AmbiguousSecurity:
            self.add_error("security", "Das ist nicht eindeutig. Bitte wähle ein Wertpapier aus den Vorschlägen.")
        except QuoteError:
            self.add_error(None, "Für dieses Wertpapier ist gerade kein Euro-Kurs abrufbar. Bitte versuche es später noch einmal.")
        else:
            if DepotPosition.objects.filter(user=self.instance.user, wkn=security["wkn"]).exists():
                self.add_error(
                    "security", f"{security['name']} ist schon in deinem Depot. Bearbeite dort einfach die Position."
                )
            for name, value in security.items():
                setattr(self.instance, name, value)
        return cleaned


class DepotPositionEditForm(forms.ModelForm):
    class Meta:
        model = DepotPosition
        fields = ["quantity", "purchase_price"]
        widgets = {
            "quantity": forms.NumberInput(attrs={"step": "any", "min": "0", "autofocus": True}),
            "purchase_price": forms.NumberInput(attrs={"step": "any", "min": "0"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Show "12.5" rather than "12.50000000"; "f" avoids "1E+2".
        for name in self.Meta.fields:
            value = getattr(self.instance, name)
            if value is not None:
                self.initial[name] = f"{value.normalize():f}"
