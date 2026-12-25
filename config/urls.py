from django.conf import settings
from django.contrib import admin
from django.urls import include, path, re_path
from django.views.static import serve

from .views import manifest

urlpatterns = [
    path("", include("apps.dailydash.urls")),
    path("habits/", include("apps.habits.urls")),
    path("goals/", include("apps.goals.urls")),
    path("reviews/", include("apps.reviews.urls")),
    path("fitness/", include("apps.fitness.urls")),
    path("finanzen/", include("apps.finanzen.urls")),
    path("dokumente/", include("apps.dokumente.urls")),
    path("accounts/", include("apps.accounts.urls")),
    path("accounts/", include("django.contrib.auth.urls")),
    path("admin/", admin.site.urls),
    path("api/v1/", include("apps.api.urls")),
    path("manifest.webmanifest", manifest, name="manifest"),
]

# Media wird bewusst auch außerhalb von DEBUG direkt von Django ausgeliefert
# (Single-User-Homeserver, kein separater Webserver/CDN vorgesehen). Dafür nicht
# django.conf.urls.static.static() verwenden — die schaltet sich bei DEBUG=False
# intern selbst ab (no-op), egal was außen herum steht.
urlpatterns += [
    re_path(r"^%s(?P<path>.*)$" % settings.MEDIA_URL.lstrip("/"), serve, {"document_root": settings.MEDIA_ROOT}),
]
