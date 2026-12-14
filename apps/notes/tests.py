from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase

from apps.dokumente.models import Dokument

from .forms import NoteForm
from .models import Note
from .rendering import render_markdown_for_scope, render_note_blocks, split_into_blocks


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

    def test_wikilink_resolves_within_same_scope(self):
        target = Note.objects.create(**Note.scope_for(self.dok_a), title="Ziel-Notiz", body="Inhalt")
        html = render_markdown_for_scope(self.ct, self.dok_a.pk, "Siehe [[Ziel-Notiz]]")

        self.assertIn('class="wikilink"', html)
        self.assertIn(f"/notizen/{target.pk}/", html)
        self.assertNotIn("wikilink-broken", html)

    def test_wikilink_does_not_resolve_across_different_parents(self):
        Note.objects.create(**Note.scope_for(self.dok_b), title="Ziel-Notiz", body="anderes Dokument")
        html = render_markdown_for_scope(self.ct, self.dok_a.pk, "Siehe [[Ziel-Notiz]]")

        self.assertIn("wikilink-broken", html)
        self.assertNotIn("hx-get", html)

    def test_wikilink_with_custom_display_text(self):
        target = Note.objects.create(**Note.scope_for(self.dok_a), title="Ziel-Notiz", body="Inhalt")
        html = render_markdown_for_scope(self.ct, self.dok_a.pk, "Siehe [[Ziel-Notiz|hier]]")

        self.assertIn(">hier<", html)
        self.assertIn(f"/notizen/{target.pk}/", html)

    def test_script_tags_are_stripped(self):
        html = render_markdown_for_scope(self.ct, self.dok_a.pk, "Hallo <script>alert(1)</script> Welt")

        self.assertNotIn("<script", html)
        self.assertIn("Hallo", html)
        self.assertIn("Welt", html)

    def test_self_link_does_not_render_as_clickable(self):
        note = Note.objects.create(**Note.scope_for(self.dok_a), title="Selbstbezug", body="[[Selbstbezug]]")
        html = render_markdown_for_scope(self.ct, self.dok_a.pk, note.body, exclude_note_id=note.pk)

        self.assertIn('class="wikilink"', html)
        self.assertNotIn("hx-get", html)
        self.assertNotIn("wikilink-broken", html)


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


class BlockSplittingTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="erin", password="pw")
        self.dok = Dokument.objects.create(user=self.user, type=Dokument.NOTIZ, title="Dokument")
        self.ct = ContentType.objects.get_for_model(Dokument)

    def test_each_line_becomes_its_own_block(self):
        body = "# Titel\n\nErster Absatz\n\n- Punkt eins\n- Punkt zwei"
        blocks = split_into_blocks(body)
        self.assertEqual(blocks, ["# Titel", "Erster Absatz", "- Punkt eins", "- Punkt zwei"])

    def test_fenced_code_block_stays_together(self):
        body = "Text davor\n\n```python\nprint('hi')\n\nprint('blank line inside')\n```\n\nText danach"
        blocks = split_into_blocks(body)
        self.assertEqual(
            blocks,
            [
                "Text davor",
                "```python\nprint('hi')\n\nprint('blank line inside')\n```",
                "Text danach",
            ],
        )

    def test_table_rows_stay_together(self):
        body = "| A | B |\n|---|---|\n| 1 | 2 |"
        blocks = split_into_blocks(body)
        self.assertEqual(blocks, [body])

    def test_blank_lines_are_ignored(self):
        self.assertEqual(split_into_blocks("\n\nHallo\n\n\n"), ["Hallo"])

    def test_empty_body_has_no_blocks(self):
        self.assertEqual(split_into_blocks(""), [])

    def test_render_note_blocks_resolves_wikilink_within_scope(self):
        target = Note.objects.create(**Note.scope_for(self.dok), title="Ziel", body="x")
        blocks = render_note_blocks(self.ct, self.dok.pk, "[[Ziel]]\n\nzweite Zeile")
        self.assertEqual(len(blocks), 2)
        self.assertIn(f"/notizen/{target.pk}/", blocks[0]["html"])
        self.assertIn("zweite Zeile", blocks[1]["html"])

    def test_render_note_blocks_strips_script_tags(self):
        blocks = render_note_blocks(self.ct, self.dok.pk, "<script>alert(1)</script>")
        self.assertNotIn("<script", blocks[0]["html"])
