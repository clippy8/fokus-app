"""Lookup of books and films in external databases, used to pre-fill the
Dokument form.

Books: Open Library (no key needed), plus Google Books if GOOGLE_BOOKS_API_KEY
is configured. Films: TMDB (needs TMDB_API_KEY, free at themoviedb.org).

Every search returns a list of plain dicts in one shape, so the frontend does
not care which source a result came from:
    {source, title, subtitle, year, genre, url, image_url, thumb_url}
"""

import hashlib
import io
import json
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings
from django.core.cache import cache
from django.core.files.base import ContentFile

TIMEOUT_SECONDS = 6
SEARCH_CACHE_SECONDS = 60 * 60 * 24
MAX_RESULTS = 8
MAX_IMAGE_BYTES = 8 * 1024 * 1024
USER_AGENT = "FokusApp/1.0 (personal media library)"

# Only images from these hosts are downloaded server-side (no open proxy / SSRF).
ALLOWED_IMAGE_HOSTS = {
    "image.tmdb.org",
    "covers.openlibrary.org",
    "books.google.com",
    "books.googleusercontent.com",
}

# Open Library / Google Books subjects are English and very noisy; map the
# common ones to a short German genre, first match wins.
BOOK_GENRE_MAP = [
    ("science fiction", "Science-Fiction"),
    ("fantasy", "Fantasy"),
    ("thriller", "Thriller"),
    ("crime", "Krimi"),
    ("detective", "Krimi"),
    ("mystery", "Krimi"),
    ("horror", "Horror"),
    ("romance", "Liebesroman"),
    ("love stories", "Liebesroman"),
    ("historical fiction", "Historischer Roman"),
    ("biography", "Biografie"),
    ("autobiography", "Biografie"),
    ("philosophy", "Philosophie"),
    ("psychology", "Psychologie"),
    ("self-help", "Ratgeber"),
    ("business", "Wirtschaft"),
    ("economics", "Wirtschaft"),
    ("history", "Geschichte"),
    ("science", "Sachbuch"),
    ("cooking", "Kochbuch"),
    ("poetry", "Lyrik"),
    ("comic", "Comic"),
    ("graphic novel", "Comic"),
    ("juvenile fiction", "Jugendbuch"),
    ("children", "Kinderbuch"),
    ("fiction", "Roman"),
    ("roman", "Roman"),
]


class MediaLookupError(Exception):
    """Raised when a source is not usable (e.g. missing API key)."""


def _get_json(url, headers=None):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        return json.loads(response.read())


def _year(date_str):
    date_str = str(date_str or "")
    return date_str[:4] if date_str[:4].isdigit() else ""


GENERIC_BOOK_GENRES = {"Roman"}
# Non-fiction genres must not be triggered by tags like "Psychological fiction".
NONFICTION_BOOK_GENRES = {"Biografie", "Philosophie", "Psychologie", "Ratgeber", "Wirtschaft", "Geschichte", "Sachbuch"}


def _is_fiction_tag(subject):
    return "fiction" in subject and "nonfiction" not in subject and "non-fiction" not in subject


def _book_genre(subjects):
    """Pick the genre most subjects agree on. Subject lists are long and mixed
    (one stray "Fantasy" tag on a Kafka novel), so a specific genre needs at
    least two subjects; otherwise fall back to a generic "Roman" for fiction."""
    lowered = [s.lower() for s in subjects or []]
    is_fiction = sum(_is_fiction_tag(s) for s in lowered) >= 2
    needles_by_genre = {}
    for needle, genre in BOOK_GENRE_MAP:
        needles_by_genre.setdefault(genre, []).append(needle)

    scores = {}
    for genre, needles in needles_by_genre.items():
        candidates = lowered
        if genre in NONFICTION_BOOK_GENRES:
            if is_fiction:
                continue
            candidates = [s for s in lowered if not _is_fiction_tag(s)]
        elif genre in GENERIC_BOOK_GENRES:
            candidates = [s for s in lowered if _is_fiction_tag(s) or s == "roman"]
        # Each subject counts once per genre; an exact tag like "Fantasy" twice.
        hits = sum(
            2 if s in needles else 1 for s in candidates if any(needle in s for needle in needles)
        )
        if hits:
            scores[genre] = hits
    specific = {g: n for g, n in scores.items() if g not in GENERIC_BOOK_GENRES and n >= 2}
    if "Biografie" in specific:
        # A biography of a businessman is a biography, not an economics book.
        return "Biografie"
    if specific:
        # max() keeps the first of equal scores, i.e. BOOK_GENRE_MAP order.
        return max(specific, key=specific.get)
    return "Roman" if "Roman" in scores and is_fiction else ""


# --- Books -------------------------------------------------------------------


def _search_open_library(query):
    params = urllib.parse.urlencode(
        {
            "q": query,
            "limit": MAX_RESULTS,
            "lang": "de",
            "fields": "key,title,author_name,first_publish_year,cover_i,subject,"
            "editions,editions.key,editions.title,editions.cover_i,editions.language",
        }
    )
    data = _get_json(f"https://openlibrary.org/search.json?{params}")
    results = []
    for doc in data.get("docs", []):
        # With lang=de Open Library attaches the best matching edition; prefer
        # its German title and cover over the (often English) work's.
        edition = next(iter((doc.get("editions") or {}).get("docs") or []), {})
        if "ger" in (edition.get("language") or []):
            doc["title"] = edition.get("title") or doc.get("title")
            doc["cover_i"] = edition.get("cover_i") or doc.get("cover_i")
            doc["key"] = edition.get("key") or doc.get("key")
        cover_id = doc.get("cover_i")
        authors = ", ".join((doc.get("author_name") or [])[:2])
        year = str(doc.get("first_publish_year") or "")
        results.append(
            {
                "source": "Open Library",
                "title": doc.get("title", ""),
                "subtitle": " · ".join(p for p in (authors, year) if p),
                "year": year,
                "creator": ", ".join(doc.get("author_name") or []),
                "genre": _book_genre(doc.get("subject")),
                "url": f"https://openlibrary.org{doc['key']}" if doc.get("key") else "",
                "image_url": f"https://covers.openlibrary.org/b/id/{cover_id}-L.jpg" if cover_id else "",
                "thumb_url": f"https://covers.openlibrary.org/b/id/{cover_id}-S.jpg" if cover_id else "",
            }
        )
    return results


def _search_google_books(query):
    api_key = getattr(settings, "GOOGLE_BOOKS_API_KEY", "")
    if not api_key:
        return []
    params = urllib.parse.urlencode({"q": query, "maxResults": MAX_RESULTS, "key": api_key, "printType": "books"})
    data = _get_json(f"https://www.googleapis.com/books/v1/volumes?{params}")
    results = []
    for item in data.get("items", []):
        info = item.get("volumeInfo", {})
        links = info.get("imageLinks", {})
        thumb = (links.get("thumbnail") or links.get("smallThumbnail") or "").replace("http://", "https://")
        authors = ", ".join((info.get("authors") or [])[:2])
        year = _year(info.get("publishedDate"))
        results.append(
            {
                "source": "Google Books",
                "title": info.get("title", ""),
                "subtitle": " · ".join(p for p in (authors, year) if p),
                "year": year,
                "creator": ", ".join(info.get("authors") or []),
                "genre": _book_genre(info.get("categories")),
                "url": (info.get("infoLink") or "").replace("http://", "https://"),
                # zoom=0 / no edge curl gives the largest available cover.
                "image_url": thumb.replace("&edge=curl", "").replace("zoom=1", "zoom=0") if thumb else "",
                "thumb_url": thumb,
            }
        )
    return results


def search_books(query):
    results, errors = [], 0
    for source in (_search_google_books, _search_open_library):
        try:
            results.extend(source(query))
        except (urllib.error.URLError, ValueError, KeyError, OSError):
            errors += 1
    if errors == 2 or (errors and not results):
        raise MediaLookupError("Buchdatenbank gerade nicht erreichbar.")
    # Drop duplicates (same title + author line) across sources, keep order.
    seen, unique = set(), []
    for r in results:
        key = (r["title"].lower(), r["subtitle"].split(" · ")[0].lower())
        if key not in seen:
            seen.add(key)
            unique.append(r)
    return unique[: MAX_RESULTS + 4]


# --- Films -------------------------------------------------------------------


def _tmdb_get(path, **params):
    api_key = getattr(settings, "TMDB_API_KEY", "")
    if not api_key:
        raise MediaLookupError("Für die Filmsuche fehlt ein TMDB-API-Key (TMDB_API_KEY).")
    headers = {}
    # v4 "API Read Access Token" (a JWT) goes into the header, v3 key into the URL.
    if api_key.startswith("eyJ"):
        headers["Authorization"] = f"Bearer {api_key}"
    else:
        params["api_key"] = api_key
    params.setdefault("language", "de-DE")
    return _get_json(f"https://api.themoviedb.org/3{path}?{urllib.parse.urlencode(params)}", headers)


def _tmdb_genres():
    genres = cache.get("dokumente:tmdb_genres")
    if genres is None:
        data = _tmdb_get("/genre/movie/list")
        genres = {g["id"]: g["name"] for g in data.get("genres", [])}
        cache.set("dokumente:tmdb_genres", genres, SEARCH_CACHE_SECONDS * 7)
    return genres


def search_films(query):
    try:
        data = _tmdb_get("/search/movie", query=query, include_adult="false")
        genres = _tmdb_genres()
    except urllib.error.HTTPError as exc:
        if exc.code == 401:
            raise MediaLookupError("TMDB-API-Key ist ungültig.") from exc
        raise MediaLookupError("Filmdatenbank gerade nicht erreichbar.") from exc
    except (urllib.error.URLError, ValueError, OSError) as exc:
        raise MediaLookupError("Filmdatenbank gerade nicht erreichbar.") from exc

    results = []
    for movie in data.get("results", [])[:MAX_RESULTS]:
        poster = movie.get("poster_path")
        year = _year(movie.get("release_date"))
        original = movie.get("original_title", "")
        title = movie.get("title", "") or original
        subtitle_parts = [year]
        if original and original != title:
            subtitle_parts.append(original)
        genre_ids = movie.get("genre_ids") or []
        results.append(
            {
                "source": "TMDB",
                "title": title,
                "subtitle": " · ".join(p for p in subtitle_parts if p),
                "year": year,
                # The search has no crew; the director is fetched on selection.
                "creator": "",
                "tmdb_id": movie["id"],
                "genre": genres.get(genre_ids[0], "") if genre_ids else "",
                "url": f"https://www.themoviedb.org/movie/{movie['id']}",
                "image_url": f"https://image.tmdb.org/t/p/w500{poster}" if poster else "",
                "thumb_url": f"https://image.tmdb.org/t/p/w92{poster}" if poster else "",
            }
        )
    return results


def film_director(tmdb_id):
    """Director name(s) of a TMDB movie, cached. Raises MediaLookupError."""
    cache_key = f"dokumente:tmdb_director:{int(tmdb_id)}"
    director = cache.get(cache_key)
    if director is None:
        try:
            data = _tmdb_get(f"/movie/{int(tmdb_id)}/credits")
        except (urllib.error.URLError, ValueError, OSError) as exc:
            raise MediaLookupError("Filmdatenbank gerade nicht erreichbar.") from exc
        names = [c["name"] for c in data.get("crew", []) if c.get("job") == "Director" and c.get("name")]
        director = ", ".join(dict.fromkeys(names))
        cache.set(cache_key, director, SEARCH_CACHE_SECONDS * 7)
    return director


SEARCHERS = {"buch": search_books, "film": search_films}


def search(doc_type, query):
    """Cached search. Raises MediaLookupError with a user-facing German message."""
    searcher = SEARCHERS.get(doc_type)
    if searcher is None:
        return []
    query = " ".join(query.split())
    cache_key = "dokumente:lookup:" + hashlib.sha1(f"{doc_type}:{query.lower()}".encode()).hexdigest()
    results = cache.get(cache_key)
    if results is None:
        results = searcher(query)
        cache.set(cache_key, results, SEARCH_CACHE_SECONDS)
    return results


# --- Cover download ----------------------------------------------------------


def is_allowed_image_url(url):
    parsed = urllib.parse.urlparse(url or "")
    return parsed.scheme == "https" and parsed.hostname in ALLOWED_IMAGE_HOSTS


def download_image(url):
    """Fetch a cover from one of the known databases and return it as a
    ContentFile ready for an ImageField, or None if anything is off."""
    if not is_allowed_image_url(url):
        return None
    try:
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            data = response.read(MAX_IMAGE_BYTES + 1)
    except (urllib.error.URLError, ValueError, OSError):
        return None
    if not data or len(data) > MAX_IMAGE_BYTES:
        return None

    from PIL import Image

    try:
        with Image.open(io.BytesIO(data)) as img:
            img.verify()
            fmt = (img.format or "").lower()
            width, height = img.size
    except Exception:
        return None
    # Open Library answers a missing cover with a 1x1 placeholder.
    if width < 10 or height < 10:
        return None
    ext = {"jpeg": "jpg", "png": "png", "webp": "webp", "gif": "gif"}.get(fmt)
    if not ext:
        return None
    name = hashlib.sha1(url.encode()).hexdigest()[:16]
    return ContentFile(data, name=f"cover_{name}.{ext}")
