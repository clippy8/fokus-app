import urllib.parse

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


class DokumentListGenreFilterTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="alice", password="pw")
        self.client.force_login(self.user)
        self.fantasy = Genre.objects.create(user=self.user, type=Dokument.BUCH, name="Fantasy")
        self.krimi = Genre.objects.create(user=self.user, type=Dokument.BUCH, name="Krimi")
        self.film_fantasy = Genre.objects.create(user=self.user, type=Dokument.FILM, name="Fantasy")
        self.unused = Genre.objects.create(user=self.user, type=Dokument.FILM, name="Western")
        Dokument.objects.create(user=self.user, type=Dokument.BUCH, title="Hobbit", genre=self.fantasy)
        Dokument.objects.create(user=self.user, type=Dokument.BUCH, title="Tatort", genre=self.krimi)
        Dokument.objects.create(user=self.user, type=Dokument.BUCH, title="Ohne", genre=None)
        Dokument.objects.create(user=self.user, type=Dokument.FILM, title="Herr der Ringe", genre=self.film_fantasy)

    def _get(self, **params):
        return self.client.get(reverse("dokumente:list"), params)

    def _titles(self, response):
        return sorted(d.title for group in response.context["type_groups"] for d in group["documents"])

    def test_filter_by_genre(self):
        response = self._get(type=Dokument.BUCH, genre=self.fantasy.pk)
        self.assertEqual(self._titles(response), ["Hobbit"])
        self.assertEqual(response.context["selected_genre"], str(self.fantasy.pk))

    def test_filter_without_genre(self):
        self.assertEqual(self._titles(self._get(type=Dokument.BUCH, genre="none")), ["Ohne"])

    def test_options_are_limited_to_selected_type_and_used_genres(self):
        response = self._get(type=Dokument.FILM)
        self.assertEqual([g.name for g in response.context["genre_options"]], ["Fantasy"])
        self.assertContains(response, 'name="genre"')

    def test_no_genre_filter_without_type(self):
        response = self._get(genre=self.fantasy.pk)
        self.assertNotContains(response, 'name="genre"')
        self.assertEqual(len(self._titles(response)), 4)

    def test_genre_of_other_type_is_ignored(self):
        response = self._get(type=Dokument.FILM, genre=self.fantasy.pk)
        self.assertEqual(self._titles(response), ["Herr der Ringe"])
        self.assertEqual(response.context["selected_genre"], "")

    def test_foreign_genre_is_ignored(self):
        other = User.objects.create_user(username="bob", password="pw")
        foreign = Genre.objects.create(user=other, type=Dokument.BUCH, name="Fremd")
        Dokument.objects.create(user=other, type=Dokument.BUCH, title="Fremdbuch", genre=foreign)
        self.assertEqual(len(self._titles(self._get(type=Dokument.BUCH, genre=foreign.pk))), 3)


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

    def _fake_wikimedia(self, url, headers=None):
        params = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        if "www.wikidata.org" in url and params.get("list") == ["search"]:
            self.assertIn("haswbstatement:P31=Q11424", params["srsearch"][0])
            return {"query": {"search": [{"title": "Q25188"}]}}
        if "www.wikidata.org" in url and params.get("props") == ["labels|claims|sitelinks"]:
            item = lambda qid: {"mainsnak": {"datavalue": {"value": {"id": qid}}}}  # noqa: E731
            return {"entities": {"Q25188": {
                "labels": {"de": {"value": "Inception"}},
                "claims": {
                    "P577": [{"mainsnak": {"datavalue": {"value": {"time": "+2010-07-08T00:00:00Z"}}}}],
                    "P1476": [{"mainsnak": {"datavalue": {"value": {"text": "Inception"}}}}],
                    "P57": [item("Q25191")],
                    "P136": [item("Q319221"), item("Q471839")],
                },
                "sitelinks": {"dewiki": {"title": "Inception"}, "enwiki": {"title": "Inception"}},
            }}}
        if "www.wikidata.org" in url:  # labels of director + genres
            names = {"Q25191": "Christopher Nolan", "Q319221": "Abenteuerfilm", "Q471839": "Science-Fiction-Film"}
            return {"entities": {q: {"labels": {"de": {"value": names[q]}}} for q in params["ids"][0].split("|")}}
        if "en.wikipedia.org" in url:
            return {"query": {"pages": [{"title": "Inception", "thumbnail": {
                "source": "https://upload.wikimedia.org/wikipedia/en/2/2e/Inception.jpg?utm_source=x"}}]}}
        return {"query": {"pages": []}}

    def test_film_lookup_maps_wikidata_result_with_wikipedia_poster(self):
        from unittest import mock

        with mock.patch("apps.dokumente.media_lookup._get_json", side_effect=self._fake_wikimedia):
            response = self.client.get(reverse("dokumente:lookup"), {"type": "film", "q": "inception"})
        result = response.json()["results"][0]
        self.assertEqual(result["title"], "Inception")
        self.assertEqual(result["year"], "2010")
        self.assertEqual(result["genre"], "Science-Fiction")
        self.assertEqual(result["creator"], "Christopher Nolan")
        self.assertEqual(result["creator_label"], "Regie")
        self.assertEqual(result["url"], "https://de.wikipedia.org/wiki/Inception")
        self.assertEqual(result["image_url"], "https://upload.wikimedia.org/wikipedia/en/2/2e/Inception.jpg")

    def test_film_labels_are_cached_between_searches(self):
        from unittest import mock

        with mock.patch("apps.dokumente.media_lookup._get_json", side_effect=self._fake_wikimedia) as get:
            self.client.get(reverse("dokumente:lookup"), {"type": "film", "q": "inception"})
            first = get.call_count
            self.client.get(reverse("dokumente:lookup"), {"type": "film", "q": "inception 2010"})
        self.assertEqual(get.call_count - first, first - 1)  # second search skips the label request

    def test_film_lookup_reports_unreachable_database(self):
        from unittest import mock

        with mock.patch("apps.dokumente.media_lookup._get_json", side_effect=OSError("down")):
            response = self.client.get(reverse("dokumente:lookup"), {"type": "film", "q": "inception"})
        self.assertEqual(response.json()["results"], [])
        self.assertIn("nicht erreichbar", response.json()["error"])

    def test_film_lookup_reports_rate_limit(self):
        import urllib.error
        from unittest import mock

        error = urllib.error.HTTPError("https://www.wikidata.org", 429, "Too Many Requests", {}, None)
        with mock.patch("apps.dokumente.media_lookup._get_json", side_effect=error):
            response = self.client.get(reverse("dokumente:lookup"), {"type": "film", "q": "inception"})
        self.assertIn("kurz warten", response.json()["error"])

    def test_film_lookup_needs_three_characters(self):
        response = self.client.get(reverse("dokumente:lookup"), {"type": "film", "q": "in"})
        self.assertEqual(response.json(), {"results": []})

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

    def test_exact_film_title_match_comes_first(self):
        from unittest import mock

        def fake(url, headers=None):
            params = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
            if params.get("list") == ["search"]:
                return {"query": {"search": [{"title": "Q3"}, {"title": "Q1"}]}}
            if params.get("props") == ["labels|claims|sitelinks"]:
                return {"entities": {
                    "Q3": {"labels": {"de": {"value": "Der Pate III"}}, "claims": {}, "sitelinks": {}},
                    "Q1": {"labels": {"de": {"value": "Der Pate"}}, "claims": {},
                           "sitelinks": {"dewiki": {"title": "Der Pate (Film)"}}},
                }}
            return {"query": {"pages": []}}

        with mock.patch("apps.dokumente.media_lookup._get_json", side_effect=fake):
            results = self.client.get(reverse("dokumente:lookup"), {"type": "film", "q": "Der Pate"}).json()["results"]
        self.assertEqual([r["title"] for r in results], ["Der Pate", "Der Pate III"])
        self.assertEqual(results[0]["url"], "https://de.wikipedia.org/wiki/Der_Pate_(Film)")
