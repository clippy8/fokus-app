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
