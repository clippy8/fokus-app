from django.contrib.auth.models import User
from django.test import TestCase, override_settings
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


class MediaLookupTests(TestCase):
    """External databases are mocked; only our glue code is tested here."""

    def setUp(self):
        from django.core.cache import cache

        cache.clear()
        self.user = User.objects.create_user(username="lookup", password="pw")
        self.client.force_login(self.user)

    def _png_bytes(self, size=(40, 60)):
        import io

        from PIL import Image

        buf = io.BytesIO()
        Image.new("RGB", size, "red").save(buf, format="PNG")
        return buf.getvalue()

    def test_book_lookup_maps_open_library_result(self):
        from unittest import mock

        payload = {
            "docs": [
                {
                    "key": "/works/OL1W",
                    "title": "Der Schwarm",
                    "author_name": ["Frank Schätzing"],
                    "first_publish_year": 2004,
                    "cover_i": 123,
                    "subject": ["Fiction", "Thriller"],
                }
            ]
        }
        with mock.patch("apps.dokumente.media_lookup._get_json", return_value=payload):
            response = self.client.get(reverse("dokumente:lookup"), {"type": "buch", "q": "schwarm"})
        result = response.json()["results"][0]
        self.assertEqual(result["title"], "Der Schwarm")
        self.assertEqual(result["genre"], "Thriller")
        self.assertEqual(result["url"], "https://openlibrary.org/works/OL1W")
        self.assertEqual(result["image_url"], "https://covers.openlibrary.org/b/id/123-L.jpg")

    @override_settings(TMDB_API_KEY="")
    def test_film_lookup_without_key_reports_error(self):
        response = self.client.get(reverse("dokumente:lookup"), {"type": "film", "q": "inception"})
        self.assertIn("TMDB", response.json()["error"])

    @override_settings(TMDB_API_KEY="abc")
    def test_film_lookup_maps_tmdb_result(self):
        from unittest import mock

        def fake(url, headers=None):
            if "/genre/" in url:
                return {"genres": [{"id": 878, "name": "Science Fiction"}]}
            return {
                "results": [
                    {"id": 27205, "title": "Inception", "original_title": "Inception",
                     "release_date": "2010-07-15", "genre_ids": [878], "poster_path": "/p.jpg"}
                ]
            }

        with mock.patch("apps.dokumente.media_lookup._get_json", side_effect=fake):
            response = self.client.get(reverse("dokumente:lookup"), {"type": "film", "q": "inception"})
        result = response.json()["results"][0]
        self.assertEqual(result["genre"], "Science Fiction")
        self.assertEqual(result["url"], "https://www.themoviedb.org/movie/27205")
        self.assertEqual(result["image_url"], "https://image.tmdb.org/t/p/w500/p.jpg")

    def test_other_types_return_nothing(self):
        response = self.client.get(reverse("dokumente:lookup"), {"type": "rezept", "q": "pasta"})
        self.assertEqual(response.json(), {"results": []})

    def test_add_downloads_cover_from_image_url(self):
        from unittest import mock

        fake_response = mock.MagicMock()
        fake_response.__enter__.return_value.read.return_value = self._png_bytes()
        with mock.patch("apps.dokumente.media_lookup.urllib.request.urlopen", return_value=fake_response):
            response = self.client.post(
                reverse("dokumente:add"),
                {"type": "buch", "title": "Der Schwarm", "status": "geplant", "genre": "Thriller",
                 "image_url": "https://covers.openlibrary.org/b/id/123-L.jpg"},
            )
        self.assertEqual(response.status_code, 200)
        dok = Dokument.objects.get(title="Der Schwarm")
        self.assertTrue(dok.image.name.startswith("dokumente/cover_"))
        self.assertTrue(dok.image.name.endswith(".png"))
        dok.image.delete(save=False)

    def test_add_rejects_foreign_image_host(self):
        response = self.client.post(
            reverse("dokumente:add"),
            {"type": "buch", "title": "X", "status": "geplant", "image_url": "https://127.0.0.1/evil.png"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Dokument.objects.filter(title="X").exists())


class MediaLookupCreatorTests(TestCase):
    def setUp(self):
        from django.core.cache import cache

        cache.clear()
        self.user = User.objects.create_user(username="creator", password="pw")
        self.client.force_login(self.user)

    def test_book_result_carries_all_authors(self):
        from unittest import mock

        payload = {"docs": [{"key": "/works/OL1W", "title": "Good Omens",
                             "author_name": ["Terry Pratchett", "Neil Gaiman"]}]}
        with mock.patch("apps.dokumente.media_lookup._get_json", return_value=payload):
            result = self.client.get(reverse("dokumente:lookup"), {"type": "buch", "q": "good omens"}).json()
        self.assertEqual(result["results"][0]["creator"], "Terry Pratchett, Neil Gaiman")

    @override_settings(TMDB_API_KEY="abc")
    def test_director_lookup(self):
        from unittest import mock

        crew = {"crew": [{"job": "Producer", "name": "Emma Thomas"},
                         {"job": "Director", "name": "Christopher Nolan"}]}
        with mock.patch("apps.dokumente.media_lookup._get_json", return_value=crew) as get:
            response = self.client.get(reverse("dokumente:lookup"), {"director_of": "27205"})
        self.assertEqual(response.json(), {"director": "Christopher Nolan"})
        self.assertIn("/movie/27205/credits", get.call_args[0][0])

    def test_director_lookup_rejects_non_numeric_id(self):
        response = self.client.get(reverse("dokumente:lookup"), {"director_of": "../x"})
        self.assertEqual(response.json(), {"director": ""})
