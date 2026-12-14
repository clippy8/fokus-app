from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.db import models
from django.utils.text import slugify


class Note(models.Model):
    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    object_id = models.PositiveIntegerField()
    parent = GenericForeignKey("content_type", "object_id")
    title = models.CharField(max_length=200, verbose_name="Titel")
    slug = models.SlugField(max_length=220)
    body = models.TextField(blank=True, verbose_name="Inhalt")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["title"]
        unique_together = ("content_type", "object_id", "slug")

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        if not self.slug or self._needs_new_slug():
            self.slug = self._generate_unique_slug()
        super().save(*args, **kwargs)

    def _needs_new_slug(self):
        if not self.pk:
            return True
        current = Note.objects.filter(pk=self.pk).values_list("title", flat=True).first()
        return current != self.title

    def _generate_unique_slug(self):
        base = slugify(self.title) or "notiz"
        slug = base
        suffix = 2
        qs = Note.objects.filter(content_type=self.content_type, object_id=self.object_id)
        if self.pk:
            qs = qs.exclude(pk=self.pk)
        while qs.filter(slug=slug).exists():
            slug = f"{base}-{suffix}"
            suffix += 1
        return slug

    @classmethod
    def scope_for(cls, parent):
        return {
            "content_type": ContentType.objects.get_for_model(parent),
            "object_id": parent.pk,
        }
