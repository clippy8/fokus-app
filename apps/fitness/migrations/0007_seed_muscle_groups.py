from django.db import migrations

MUSCLE_GROUPS = [
    ("beinstrecker", "Beinstrecker"),
    ("ganzkoerper", "Ganzkörper"),
    ("gesaess", "Gesäß"),
    ("beinbeuger", "Beinbeuger"),
    ("waden", "Waden"),
    ("trizeps", "Trizeps"),
    ("bizeps", "Bizeps"),
    ("vordere_schulter", "Vordere Schulter"),
    ("brust", "Brust"),
    ("rueckenstrecker", "Rückenstrecker"),
    ("latissimus", "Latissimus"),
    ("trapezius", "Trapezius"),
    ("schraege_bauch", "Schräge Bauchmuskulatur"),
    ("gerade_bauch", "Gerade Bauchmuskulatur"),
    ("seitliche_schulter", "Seitliche Schulter"),
]


def seed_muscle_groups(apps, schema_editor):
    MuscleGroup = apps.get_model("fitness", "MuscleGroup")
    for code, name in MUSCLE_GROUPS:
        MuscleGroup.objects.get_or_create(code=code, defaults={"name": name})


def unseed_muscle_groups(apps, schema_editor):
    MuscleGroup = apps.get_model("fitness", "MuscleGroup")
    MuscleGroup.objects.filter(code__in=[code for code, _ in MUSCLE_GROUPS]).delete()


class Migration(migrations.Migration):
    dependencies = [("fitness", "0006_musclegroup_exercisemusclegroup_and_more")]
    operations = [migrations.RunPython(seed_muscle_groups, unseed_muscle_groups)]
