import re
import tempfile

from django.contrib.auth.models import User
from django.contrib.staticfiles import finders
from django.contrib.staticfiles.storage import staticfiles_storage
from django.core.management import call_command
from django.test import TestCase, override_settings

PROD_STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}


class StaticFilesStorageTests(TestCase):
    def test_dev_static_urls_carry_a_version(self):
        # Changing a CSS/JS file must change its URL, or the browser keeps the old one.
        self.assertRegex(staticfiles_storage.url("css/custom.css"), r"/static/css/custom\.css\?v=\d+$")

    def test_prod_manifest_storage_serves_hashed_names_on_main_pages(self):
        # The manifest storage raises (-> HTTP 500) for any {% static %} path
        # that collectstatic didn't produce, so render the main pages with it.
        user = User.objects.create_user(username="static", password="pw")
        self.client.force_login(user)
        with tempfile.TemporaryDirectory() as static_root:
            with override_settings(STORAGES=PROD_STORAGES, STATIC_ROOT=static_root):
                call_command("collectstatic", interactive=False, verbosity=0)
                for url in ["/", "/dokumente/", "/dokumente/add/?type=buch", "/goals/", "/habits/",
                            "/reviews/", "/fitness/", "/finanzen/",
                            "/finanzen/depot/", "/finanzen/import/", "/finanzen/paypal/"]:
                    response = self.client.get(url, follow=True)
                    self.assertEqual(response.status_code, 200, url)
                    self.assertRegex(
                        response.content.decode(), r"/static/css/custom\.[0-9a-f]{12}\.css", url
                    )


class ManifestTests(TestCase):
    def test_site_is_installable_without_login(self):
        self.assertContains(self.client.get("/accounts/login/"), 'rel="manifest" href="/manifest.webmanifest"')
        response = self.client.get("/manifest.webmanifest")
        self.assertEqual(response["Content-Type"], "application/manifest+json")
        icons = response.json()["icons"]
        self.assertEqual({icon["sizes"] for icon in icons}, {"192x192", "512x512"})
        for icon in icons:
            self.assertIsNotNone(finders.find(icon["src"].split("?")[0].removeprefix("/static/")), icon["src"])
