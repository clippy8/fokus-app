from django.http import JsonResponse
from django.templatetags.static import static


def manifest(request):
    """Makes the site installable as an app. A view rather than a static file, as
    the icons' URLs contain a hash. It must work without a login: browsers fetch
    it without cookies."""
    def icon(name, size, purpose="any"):
        return {"src": static(f"img/{name}"), "sizes": f"{size}x{size}", "type": "image/png", "purpose": purpose}

    return JsonResponse({
        "id": "/",
        "name": "Fokus App",
        "short_name": "Fokus",
        "description": "Tagesplan, Ziele, Fitness und Finanzen an einem Ort.",
        "lang": "de",
        "start_url": "/",
        "scope": "/",
        "display": "fullscreen",
        "background_color": "#0b1220",
        "theme_color": "#0b1220",
        "icons": [
            icon("app-icon-192.png", 192),
            icon("app-icon-512.png", 512),
            icon("app-icon-maskable-512.png", 512, "maskable"),
        ],
    }, content_type="application/manifest+json")
