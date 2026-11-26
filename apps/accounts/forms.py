from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User

from .models import Profile


class ProfilbildInput(forms.ClearableFileInput):
    template_name = "accounts/widgets/profilbild_input.html"
    clear_checkbox_label = "Entfernen"


class RegisterForm(UserCreationForm):
    first_name = User._meta.get_field("first_name").formfield(required=False)
    last_name = User._meta.get_field("last_name").formfield(required=False)
    email = User._meta.get_field("email").formfield(required=False)

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ["username", "first_name", "last_name", "email"]


class OnboardingProfileForm(forms.ModelForm):
    class Meta:
        model = Profile
        fields = ["groesse_cm", "gewicht_kg", "kalorienziel_kcal"]
        labels = {
            "groesse_cm": "Größe (cm)",
            "gewicht_kg": "Gewicht (kg)",
            "kalorienziel_kcal": "Tägliches Kalorienziel (kcal)",
        }


class UserDetailsForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ["first_name", "last_name", "email"]
        labels = {
            "first_name": "Vorname",
            "last_name": "Nachname",
            "email": "E-Mail",
        }


class ProfileForm(forms.ModelForm):
    class Meta:
        model = Profile
        fields = ["profilbild", "geburtstag", "groesse_cm", "gewicht_kg", "kalorienziel_kcal"]
        widgets = {
            "profilbild": ProfilbildInput(),
            "geburtstag": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }
        labels = {
            "profilbild": "Profilbild",
            "geburtstag": "Geburtstag",
            "groesse_cm": "Größe (cm)",
            "gewicht_kg": "Gewicht (kg)",
            "kalorienziel_kcal": "Tägliches Kalorienziel (kcal)",
        }
