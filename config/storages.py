import os

from django.contrib.staticfiles import finders
from django.contrib.staticfiles.storage import StaticFilesStorage


class VersionedStaticFilesStorage(StaticFilesStorage):
    """Dev-only: appends ?v=<mtime> to every {% static %} URL.

    Without it the browser keeps serving e.g. an old custom.css from its
    heuristic cache (the URL never changes), so CSS edits seem to have no
    effect until a hard reload. Prod uses hashed filenames instead
    (CompressedManifestStaticFilesStorage after collectstatic)."""

    def url(self, name):
        url = super().url(name)
        path = finders.find(name)
        if isinstance(path, str):
            try:
                return f"{url}?v={int(os.path.getmtime(path))}"
            except OSError:
                pass
        return url
