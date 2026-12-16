from .base import *  # noqa: F401,F403

SECRET_KEY = "django-insecure-dev-only-secret-key-do-not-use-in-production"

DEBUG = True

ALLOWED_HOSTS = ["*"]

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "config.storages.VersionedStaticFilesStorage"},
}
