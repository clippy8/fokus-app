from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import Dokument, Genre


class DokumentListSortTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="alice", password="pw")
        self.client.force_login(self.user)
        self.fantasy = Genre.objects.create(user=self.user, type=Dokument.BUCH, name="Fantasy")
        self.krimi = Genre.objects.create(user=self.user, type=Dokument.BUCH, name="Krimi")
        self.b = Dokument.objects.create(user=self.user, type=Dokument.BUCH, title="Buch B", genre=self.krimi, rating=3)
        self.a = Dokument.objects.create(user=self.user, type=Dokument.BUCH, title="Buch A", genre=self.fantasy, rating=5)
        self.c = Dokument.objects.create(user=self.user, type=Dokument.BUCH, title="Buch C", genre=None, rating=None)

    def _titles(self, response):
        return [d.title for group in response.context["type_groups"] for d in group["documents"]]

    def test_default_order_is_unsorted(self):
        response = self.client.get(reverse("dokumente:list"))
        self.assertEqual(response.context["sort_field"], "")

    def test_sort_by_title_ascending(self):
        response = self.client.get(reverse("dokumente:list"), {"sort": "title", "dir": "asc"})
        self.assertEqual(self._titles(response), ["Buch A", "Buch B", "Buch C"])

    def test_sort_by_title_descending(self):
        response = self.client.get(reverse("dokumente:list"), {"sort": "title", "dir": "desc"})
        self.assertEqual(self._titles(response), ["Buch C", "Buch B", "Buch A"])

    def test_sort_by_rating_defaults_to_best_first(self):
        response = self.client.get(reverse("dokumente:list"), {"sort": "rating"})
        self.assertEqual(self._titles(response), ["Buch A", "Buch B", "Buch C"])
        self.assertEqual(response.context["sort_dir"], "desc")

    def test_sort_by_rating_ascending_puts_worst_first(self):
        response = self.client.get(reverse("dokumente:list"), {"sort": "rating", "dir": "asc"})
        self.assertEqual(self._titles(response), ["Buch C", "Buch B", "Buch A"])

    def test_sort_by_genre_ascending(self):
        response = self.client.get(reverse("dokumente:list"), {"sort": "genre", "dir": "asc"})
        self.assertEqual(self._titles(response), ["Buch C", "Buch A", "Buch B"])

    def test_sort_links_toggle_direction_for_active_column(self):
        response = self.client.get(reverse("dokumente:list"), {"sort": "title", "dir": "asc"})
        self.assertEqual(response.context["sort_links"]["title"], "desc")

    def test_sort_links_default_direction_for_inactive_column(self):
        response = self.client.get(reverse("dokumente:list"), {"sort": "title", "dir": "asc"})
        self.assertEqual(response.context["sort_links"]["rating"], "desc")


class DokumentNotesAPITests(TestCase):
    def setUp(self):
        from rest_framework.test import APIClient

        self.user = User.objects.create_user(username="alice", password="pw")
        self.other = User.objects.create_user(username="bob", password="pw")
        self.api = APIClient()
        self.api.force_authenticate(user=self.user)
        self.doc = Dokument.objects.create(user=self.user, type=Dokument.NOTIZ, title="Ideen")
        self.foreign_doc = Dokument.objects.create(user=self.other, type=Dokument.NOTIZ, title="Fremd")

    def _url(self, doc):
        return f"/api/v1/dokumente/{doc.pk}/notes/"

    def test_create_and_list_notes(self):
        response = self.api.post(self._url(self.doc), {"title": "Diktat", "body": "Hallo Welt"}, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["title"], "Diktat")

        response = self.api.get(self._url(self.doc))
        self.assertEqual(response.status_code, 200)
        self.assertEqual([n["body"] for n in response.data], ["Hallo Welt"])

    def test_create_without_title_uses_default(self):
        response = self.api.post(self._url(self.doc), {}, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["title"], "Neue Notiz")

    def test_foreign_dokument_is_not_accessible(self):
        self.assertEqual(self.api.get(self._url(self.foreign_doc)).status_code, 404)
        self.assertEqual(self.api.post(self._url(self.foreign_doc), {"title": "x"}, format="json").status_code, 404)

    def test_list_includes_notes_count_and_archiviert(self):
        self.api.post(self._url(self.doc), {"title": "A"}, format="json")
        response = self.api.get("/api/v1/dokumente/")
        doc = next(d for d in response.data if d["id"] == self.doc.pk)
        self.assertEqual(doc["notes_count"], 1)
        self.assertFalse(doc["archiviert"])

    def test_created_note_is_editable_via_notes_api(self):
        note_id = self.api.post(self._url(self.doc), {"title": "A"}, format="json").data["id"]
        response = self.api.patch(f"/api/v1/notes/{note_id}/", {"body": "neu"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["body"], "neu")

    def test_patch_updates_fields_and_clears_rating_and_genre(self):
        url = f"/api/v1/dokumente/{self.doc.pk}/"
        response = self.api.patch(
            url,
            {"type": "rezept", "genre": "Frühstück", "rating": 4, "calories_kcal_per_100g": 120, "protein_g_per_100g": "7.5"},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["genre"], "Frühstück")
        self.assertEqual(response.data["protein_g_per_100g"], "7.5")

        response = self.api.patch(url, {"type": "rezept", "genre": None, "rating": None}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIsNone(response.data["genre"])
        self.assertIsNone(response.data["rating"])
