from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase

from apps.dokumente.models import Dokument

from .forms import NoteForm
from .models import Note
from .wikilinks import wikilink_targets


class NoteScopeIsolationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="alice", password="pw")
        self.dok_a = Dokument.objects.create(user=self.user, type=Dokument.NOTIZ, title="Dokument A")
        self.dok_b = Dokument.objects.create(user=self.user, type=Dokument.NOTIZ, title="Dokument B")
        self.ct = ContentType.objects.get_for_model(Dokument)

    def test_notes_do_not_leak_between_parents(self):
        Note.objects.create(**Note.scope_for(self.dok_a), title="Nur in A", body="x")
        Note.objects.create(**Note.scope_for(self.dok_b), title="Nur in B", body="y")

        titles_a = set(Note.objects.filter(**Note.scope_for(self.dok_a)).values_list("title", flat=True))
        titles_b = set(Note.objects.filter(**Note.scope_for(self.dok_b)).values_list("title", flat=True))

        self.assertEqual(titles_a, {"Nur in A"})
        self.assertEqual(titles_b, {"Nur in B"})

    def test_wikilink_targets_only_cover_same_scope(self):
        target = Note.objects.create(**Note.scope_for(self.dok_a), title="Ziel-Notiz", body="Inhalt")
        Note.objects.create(**Note.scope_for(self.dok_b), title="Fremd", body="x")

        targets = wikilink_targets(self.ct, self.dok_a.pk)

        self.assertEqual(set(targets), {"ziel-notiz"})
        self.assertIn(f"/notizen/{target.pk}/", targets["ziel-notiz"])

    def test_current_note_resolves_but_is_not_clickable(self):
        note = Note.objects.create(**Note.scope_for(self.dok_a), title="Selbstbezug", body="[[Selbstbezug]]")
        targets = wikilink_targets(self.ct, self.dok_a.pk, current_note_id=note.pk)
        self.assertIn("selbstbezug", targets)
        self.assertIsNone(targets["selbstbezug"])


class NoteFormTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="bob", password="pw")
        self.dok = Dokument.objects.create(user=self.user, type=Dokument.NOTIZ, title="Dokument")
        self.ct = ContentType.objects.get_for_model(Dokument)
        self.scope = Note.scope_for(self.dok)

    def test_duplicate_title_in_same_scope_is_rejected(self):
        Note.objects.create(**self.scope, title="Mein Titel", body="x")
        form = NoteForm(
            data={"title": "mein titel", "body": "y"},
            content_type=self.scope["content_type"],
            object_id=self.scope["object_id"],
        )
        self.assertFalse(form.is_valid())
        self.assertIn("title", form.errors)

    def test_same_title_allowed_in_different_scope(self):
        other_dok = Dokument.objects.create(user=self.user, type=Dokument.NOTIZ, title="Anderes Dokument")
        Note.objects.create(**Note.scope_for(other_dok), title="Mein Titel", body="x")

        form = NoteForm(
            data={"title": "Mein Titel", "body": "y"},
            content_type=self.scope["content_type"],
            object_id=self.scope["object_id"],
        )
        self.assertTrue(form.is_valid())


class NoteViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="carol", password="pw")
        self.other_user = User.objects.create_user(username="dave", password="pw")
        self.dok = Dokument.objects.create(user=self.user, type=Dokument.NOTIZ, title="Mein Dokument")
        self.client.force_login(self.user)

    def test_create_note_then_delete(self):
        response = self.client.post(f"/dokumente/{self.dok.pk}/notizen/add/")
        self.assertEqual(response.status_code, 200)
        note = Note.objects.get(**Note.scope_for(self.dok))

        response = self.client.post(f"/dokumente/{self.dok.pk}/notizen/{note.pk}/delete/")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Note.objects.filter(pk=note.pk).exists())

    def test_other_user_cannot_access_note(self):
        note = Note.objects.create(**Note.scope_for(self.dok), title="Geheim", body="x")
        other_client = self.client_class()
        other_client.force_login(self.other_user)

        response = other_client.get(f"/dokumente/{self.dok.pk}/notizen/{note.pk}/")
        self.assertEqual(response.status_code, 404)

    def test_dokument_delete_cascades_to_notes(self):
        note = Note.objects.create(**Note.scope_for(self.dok), title="Wird geloescht", body="x")
        self.dok.delete()
        self.assertFalse(Note.objects.filter(pk=note.pk).exists())


class NoteEditorTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="erin", password="pw")
        self.dok = Dokument.objects.create(user=self.user, type=Dokument.NOTIZ, title="Dokument")
        self.client.force_login(self.user)
        self.note = Note.objects.create(**Note.scope_for(self.dok), title="Formeln", body="")
        self.url = f"/dokumente/{self.dok.pk}/notizen/{self.note.pk}/"

    def test_editor_embeds_raw_markdown_as_json(self):
        self.note.body = "# Titel\n$a<b$ </script><script>alert(1)</script>"
        self.note.save()
        response = self.client.get(self.url)
        content = response.content.decode()
        self.assertIn("notes-cm-mount", content)
        self.assertNotIn("<script>alert(1)", content)
        self.assertIn("\\u003C/script\\u003E", content)

    def test_autosave_returns_status_and_sidebar_only(self):
        response = self.client.post(
            self.url, {"title": "Formeln", "body": "$$x^2$$"}, HTTP_X_NOTES_AUTOSAVE="1"
        )
        content = response.content.decode()
        self.note.refresh_from_db()
        self.assertEqual(self.note.body, "$$x^2$$")
        self.assertIn("Gespeichert", content)
        self.assertIn("notes-sidebar-list", content)
        self.assertNotIn("notes-cm-mount", content)

    def test_autosave_keeps_body_when_title_is_duplicate(self):
        Note.objects.create(**Note.scope_for(self.dok), title="Vergeben", body="x")
        response = self.client.post(
            self.url, {"title": "Vergeben", "body": "neuer Text"}, HTTP_X_NOTES_AUTOSAVE="1"
        )
        self.note.refresh_from_db()
        self.assertEqual(self.note.title, "Formeln")
        self.assertEqual(self.note.body, "neuer Text")
        self.assertIn("Titel nicht", response.content.decode())
