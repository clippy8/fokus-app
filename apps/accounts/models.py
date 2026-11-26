from django.contrib.auth.models import User
from django.db import models

PROFILBILD_MAX_SIZE = (512, 512)


class Profile(models.Model):
    THEME_LIGHT = "light"
    THEME_DARK = "dark"
    THEME_CHOICES = [(THEME_LIGHT, "Hell"), (THEME_DARK, "Dunkel")]

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profile")
    theme = models.CharField(max_length=10, choices=THEME_CHOICES, default=THEME_LIGHT)
    geburtstag = models.DateField(null=True, blank=True)
    groesse_cm = models.PositiveSmallIntegerField(null=True, blank=True)
    gewicht_kg = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    kalorienziel_kcal = models.PositiveIntegerField(null=True, blank=True)
    profilbild = models.ImageField(upload_to="accounts/profilbilder/", null=True, blank=True, verbose_name="Profilbild")

    def __str__(self):
        return f"Profile({self.user.username})"

    def save(self, *args, **kwargs):
        if self.profilbild:
            self._downscale_profilbild()
        super().save(*args, **kwargs)

    def _downscale_profilbild(self):
        from io import BytesIO

        from django.core.files.base import ContentFile
        from PIL import Image, ImageOps

        self.profilbild.open()
        image = Image.open(self.profilbild)
        image.load()
        if image.width <= PROFILBILD_MAX_SIZE[0] and image.height <= PROFILBILD_MAX_SIZE[1]:
            return

        image = ImageOps.exif_transpose(image)
        image.thumbnail(PROFILBILD_MAX_SIZE)
        is_png = image.mode == "RGBA"
        buffer = BytesIO()
        image.convert("RGBA" if is_png else "RGB").save(buffer, format="PNG" if is_png else "JPEG", quality=85)

        name = self.profilbild.name
        self.profilbild = ContentFile(buffer.getvalue(), name=name)
