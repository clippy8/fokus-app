from django.db import migrations
from django.utils.text import slugify


def migrate_forward(apps, schema_editor):
    Dokument = apps.get_model("dokumente", "Dokument")
    Notizeintrag = apps.get_model("dokumente", "Notizeintrag")
    Note = apps.get_model("notes", "Note")
    ContentType = apps.get_model("contenttypes", "ContentType")

    content_type = ContentType.objects.get_for_model(Dokument)

    for eintrag in Notizeintrag.objects.select_related("dokument").order_by("dokument_id", "created_at"):
        title = f"Notiz vom {eintrag.created_at:%d.%m.%Y %H:%M}"
        base_slug = slugify(title) or "notiz"
        slug = base_slug
        suffix = 2
        while Note.objects.filter(content_type=content_type, object_id=eintrag.dokument_id, slug=slug).exists():
            slug = f"{base_slug}-{suffix}"
            suffix += 1

        note = Note.objects.create(
            content_type=content_type,
            object_id=eintrag.dokument_id,
            title=title,
            slug=slug,
            body=eintrag.text,
        )
        Note.objects.filter(pk=note.pk).update(created_at=eintrag.created_at, updated_at=eintrag.created_at)


def migrate_backward(apps, schema_editor):
    Dokument = apps.get_model("dokumente", "Dokument")
    Note = apps.get_model("notes", "Note")
    ContentType = apps.get_model("contenttypes", "ContentType")

    content_type = ContentType.objects.get_for_model(Dokument)
    Note.objects.filter(content_type=content_type).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("dokumente", "0007_dokument_calories_kcal_per_100g_and_more"),
        ("notes", "0001_initial"),
        ("contenttypes", "0002_remove_content_type_name"),
    ]

    operations = [
        migrations.RunPython(migrate_forward, migrate_backward),
    ]
