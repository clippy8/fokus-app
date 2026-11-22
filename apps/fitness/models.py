from django.conf import settings
from django.db import models


class ExerciseCategory(models.Model):
    BEINE = "beine"
    BRUST = "brust"
    BIZEPS = "bizeps"
    TRIZEPS = "trizeps"
    RUECKEN = "ruecken"
    SCHULTER = "schulter"
    CODE_CHOICES = [
        (BEINE, "Beine"),
        (BRUST, "Brust"),
        (BIZEPS, "Bizeps"),
        (TRIZEPS, "Trizeps"),
        (RUECKEN, "Rücken"),
        (SCHULTER, "Schulter"),
    ]

    code = models.CharField(max_length=10, choices=CODE_CHOICES, unique=True)
    name = models.CharField(max_length=50)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "exercise categories"

    def __str__(self):
        return self.name


class MuscleGroup(models.Model):
    BEINSTRECKER = "beinstrecker"
    GANZKOERPER = "ganzkoerper"
    GESAESS = "gesaess"
    BEINBEUGER = "beinbeuger"
    WADEN = "waden"
    TRIZEPS = "trizeps"
    BIZEPS = "bizeps"
    VORDERE_SCHULTER = "vordere_schulter"
    BRUST = "brust"
    RUECKENSTRECKER = "rueckenstrecker"
    LATISSIMUS = "latissimus"
    TRAPEZIUS = "trapezius"
    SCHRAEGE_BAUCH = "schraege_bauch"
    GERADE_BAUCH = "gerade_bauch"
    SEITLICHE_SCHULTER = "seitliche_schulter"
    CODE_CHOICES = [
        (BEINSTRECKER, "Beinstrecker"),
        (GANZKOERPER, "Ganzkörper"),
        (GESAESS, "Gesäß"),
        (BEINBEUGER, "Beinbeuger"),
        (WADEN, "Waden"),
        (TRIZEPS, "Trizeps"),
        (BIZEPS, "Bizeps"),
        (VORDERE_SCHULTER, "Vordere Schulter"),
        (BRUST, "Brust"),
        (RUECKENSTRECKER, "Rückenstrecker"),
        (LATISSIMUS, "Latissimus"),
        (TRAPEZIUS, "Trapezius"),
        (SCHRAEGE_BAUCH, "Schräge Bauchmuskulatur"),
        (GERADE_BAUCH, "Gerade Bauchmuskulatur"),
        (SEITLICHE_SCHULTER, "Seitliche Schulter"),
    ]

    code = models.CharField(max_length=20, choices=CODE_CHOICES, unique=True)
    name = models.CharField(max_length=50)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Exercise(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="exercises")
    name = models.CharField(max_length=200)
    equipment_number = models.CharField(max_length=50, blank=True, verbose_name="Gerätenummer")
    comment = models.TextField(blank=True, verbose_name="Kommentar")
    image = models.ImageField(upload_to="fitness/exercises/", null=True, blank=True, verbose_name="Bild/GIF")
    categories = models.ManyToManyField(ExerciseCategory, related_name="exercises", blank=True)
    muscle_groups = models.ManyToManyField(
        MuscleGroup, through="ExerciseMuscleGroup", related_name="exercises", blank=True
    )
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class ExerciseMuscleGroup(models.Model):
    PRIMARY = "primary"
    SECONDARY = "secondary"
    ROLE_CHOICES = [
        (PRIMARY, "Hauptmuskelgruppe"),
        (SECONDARY, "Nebenmuskelgruppe"),
    ]

    exercise = models.ForeignKey(Exercise, on_delete=models.CASCADE, related_name="muscle_group_links")
    muscle_group = models.ForeignKey(MuscleGroup, on_delete=models.CASCADE, related_name="exercise_links")
    role = models.CharField(max_length=10, choices=ROLE_CHOICES, default=PRIMARY)

    class Meta:
        unique_together = ("exercise", "muscle_group")

    def __str__(self):
        return f"{self.exercise.name} / {self.muscle_group.name} ({self.get_role_display()})"


class WorkoutSet(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="workout_sets")
    exercise = models.ForeignKey(Exercise, on_delete=models.CASCADE, related_name="sets")
    day = models.ForeignKey("dailydash.Day", on_delete=models.CASCADE, related_name="workout_sets")
    set_number = models.PositiveSmallIntegerField()
    reps = models.PositiveIntegerField()
    weight_kg = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-day__date", "exercise__name", "set_number"]
        unique_together = ("user", "exercise", "day", "set_number")

    def __str__(self):
        return f"{self.exercise.name} / {self.day.date} / Satz {self.set_number}"


class PlannedSet(models.Model):
    exercise = models.ForeignKey(Exercise, on_delete=models.CASCADE, related_name="planned_sets")
    set_number = models.PositiveSmallIntegerField()
    reps = models.PositiveIntegerField()
    weight_kg = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)

    class Meta:
        ordering = ["set_number"]
        unique_together = ("exercise", "set_number")

    def __str__(self):
        return f"{self.exercise.name} / Plan-Satz {self.set_number}"


class BodyMeasurement(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="body_measurements")
    date = models.DateField(verbose_name="Datum")
    height_cm = models.DecimalField(
        max_digits=5, decimal_places=1, null=True, blank=True, verbose_name="Größe (cm)"
    )
    weight_kg = models.DecimalField(
        max_digits=5, decimal_places=1, null=True, blank=True, verbose_name="Gewicht (kg)"
    )
    body_fat_percent = models.DecimalField(
        max_digits=4, decimal_places=1, null=True, blank=True, verbose_name="Körperfettanteil (%)"
    )
    skeletal_muscle_mass_kg = models.DecimalField(
        max_digits=5, decimal_places=1, null=True, blank=True, verbose_name="Skelettmuskelmasse (kg)"
    )
    phase_angle_degrees = models.DecimalField(
        max_digits=3, decimal_places=1, null=True, blank=True, verbose_name="Phasenwinkel (°)"
    )
    phase_angle_percentile = models.PositiveSmallIntegerField(
        null=True, blank=True, verbose_name="Phasenwinkel-Perzentile"
    )
    water_ratio_percent = models.DecimalField(
        max_digits=4, decimal_places=1, null=True, blank=True, verbose_name="Wasserverhältnis (%)"
    )
    muscle_right_arm_kg = models.DecimalField(
        max_digits=4, decimal_places=2, null=True, blank=True, verbose_name="Skelettmuskelmasse rechter Arm (kg)"
    )
    muscle_left_arm_kg = models.DecimalField(
        max_digits=4, decimal_places=2, null=True, blank=True, verbose_name="Skelettmuskelmasse linker Arm (kg)"
    )
    muscle_torso_kg = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True, verbose_name="Skelettmuskelmasse Torso (kg)"
    )
    muscle_right_leg_kg = models.DecimalField(
        max_digits=4, decimal_places=2, null=True, blank=True, verbose_name="Skelettmuskelmasse rechtes Bein (kg)"
    )
    muscle_left_leg_kg = models.DecimalField(
        max_digits=4, decimal_places=2, null=True, blank=True, verbose_name="Skelettmuskelmasse linkes Bein (kg)"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date"]
        unique_together = ("user", "date")

    def __str__(self):
        return f"{self.user} / {self.date}"


class Recipe(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="recipes")
    name = models.CharField(max_length=200)
    text = models.TextField(blank=True)
    image = models.ImageField(upload_to="fitness/recipes/", null=True, blank=True)
    calories_kcal_per_100g = models.PositiveIntegerField(
        null=True, blank=True, verbose_name="Kalorien pro 100 g (kcal)"
    )
    protein_g_per_100g = models.DecimalField(
        max_digits=6, decimal_places=1, null=True, blank=True, verbose_name="Protein pro 100 g (g)"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class FoodLogEntry(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="food_log_entries")
    day = models.ForeignKey("dailydash.Day", on_delete=models.CASCADE, related_name="food_log_entries")
    name = models.CharField(max_length=200)
    recipe = models.ForeignKey(Recipe, on_delete=models.SET_NULL, null=True, blank=True, related_name="log_entries")
    amount_g = models.PositiveIntegerField(null=True, blank=True, verbose_name="Menge (g)")
    calories_kcal = models.PositiveIntegerField(null=True, blank=True)
    protein_g = models.DecimalField(max_digits=6, decimal_places=1, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-day__date", "created_at"]

    def __str__(self):
        return f"{self.name} ({self.day.date})"
