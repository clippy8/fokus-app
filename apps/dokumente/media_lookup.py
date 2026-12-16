"""Lookup of books and films in external databases, used to pre-fill the
Dokument form.

Books: Open Library (no key needed), plus Google Books if GOOGLE_BOOKS_API_KEY
is configured. Films: Wikidata + Wikipedia poster images (no key needed).

Every search returns a list of plain dicts in one shape, so the frontend does
not care which source a result came from:
    {source, title, subtitle, year, creator, creator_label, genre, url,
     image_url, thumb_url}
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
    "upload.wikimedia.org",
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
                "creator_label": "Autor",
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
                "creator_label": "Autor",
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
# Wikidata (no key), via its regular action API: the SPARQL query service is
# far too rate-limited for search-as-you-type. Steps: full-text search limited
# to films -> fetch those items -> fetch German labels of their directors and
# genres -> poster from the lead image of the film's Wikipedia article.

WIKIDATA_API_URL = "https://www.wikidata.org/w/api.php"

# Film, animated film, animated feature film, TV film, documentary film.
WIKIDATA_FILM_FILTER = "haswbstatement:P31=Q11424|P31=Q202866|P31=Q24869|P31=Q506240|P31=Q93204"

# Wikidata genre labels ("Science-Fiction-Film", "Filmdrama", "Kriminalfilm",
# several per film) -> one short genre, in this priority order.
FILM_GENRE_MAP = [
    ("science-fiction", "Science-Fiction"),
    ("fantasy", "Fantasy"),
    ("horror", "Horror"),
    ("animation", "Animation"),
    ("zeichentrick", "Animation"),
    ("anime", "Animation"),
    ("dokumentar", "Dokumentarfilm"),
    ("komödie", "Komödie"),
    ("krimi", "Krimi"),
    ("gangster", "Krimi"),
    ("thriller", "Thriller"),
    ("western", "Western"),
    ("kriegsfilm", "Kriegsfilm"),
    ("action", "Action"),
    ("abenteuer", "Abenteuer"),
    ("musical", "Musical"),
    ("musikfilm", "Musical"),
    ("liebesfilm", "Liebesfilm"),
    ("romanti", "Liebesfilm"),
    ("biografi", "Biografie"),
    ("biopic", "Biografie"),
    ("drama", "Drama"),
]


def _film_genre(labels):
    lowered = [label.lower() for label in labels if label]
    for needle, genre in FILM_GENRE_MAP:
        if any(needle in label for label in lowered):
            return genre
    return ""


def _wikidata_api(**params):
    params.update({"format": "json", "formatversion": 2})
    return _get_json(f"{WIKIDATA_API_URL}?{urllib.parse.urlencode(params)}")


def _label(entity, languages=("de", "en")):
    labels = entity.get("labels", {})
    for lang in languages:
        if lang in labels:
            return labels[lang]["value"]
    return ""


def _claim_values(entity, prop):
    values = []
    for statement in entity.get("claims", {}).get(prop, []):
        value = statement.get("mainsnak", {}).get("datavalue", {}).get("value")
        if value is not None:
            values.append(value)
    return values


LABEL_CACHE_SECONDS = 60 * 60 * 24 * 30


def _wikidata_labels(qids):
    """{QID: German (else English) label}. Directors and especially genres
    repeat a lot, so labels are cached long-term and only unknown ones are
    fetched (in chunks of the API's 50 ids) - fewer requests to Wikimedia."""
    qids = list(dict.fromkeys(qids))
    cached = cache.get_many([f"dokumente:wd_label:{q}" for q in qids])
    labels = {key.rsplit(":", 1)[-1]: value for key, value in cached.items()}
    missing = [q for q in qids if q not in labels]
    for i in range(0, len(missing), 50):
        data = _wikidata_api(action="wbgetentities", ids="|".join(missing[i : i + 50]), props="labels",
                             languages="de|en")
        fetched = {qid: _label(entity) for qid, entity in data.get("entities", {}).items()}
        labels.update(fetched)
        cache.set_many({f"dokumente:wd_label:{q}": v for q, v in fetched.items()}, LABEL_CACHE_SECONDS)
    return labels


def _wikipedia_lead_images(host, titles):
    """{article title: image URL} for the lead images of several Wikipedia
    articles in one request. pilicense=any includes non-free film posters."""
    titles = [t for t in titles if t]
    if not titles:
        return {}
    params = urllib.parse.urlencode(
        {
            "action": "query",
            "prop": "pageimages",
            "piprop": "thumbnail",
            "pithumbsize": 500,
            "pilicense": "any",
            "redirects": 1,
            "format": "json",
            "formatversion": 2,
            "titles": "|".join(titles),
        }
    )
    try:
        data = _get_json(f"https://{host}/w/api.php?{params}")
    except (urllib.error.URLError, ValueError, OSError):
        return {}
    query = data.get("query", {})
    # Map requested titles through normalization/redirects to the final page.
    aliases = {}
    for step in query.get("normalized", []) + query.get("redirects", []):
        aliases[step["to"]] = aliases.get(step["from"], step["from"])
    images = {}
    for page in query.get("pages", []):
        source = (page.get("thumbnail") or {}).get("source", "")
        if source:
            source = source.split("?", 1)[0]  # drop utm_* tracking params
            images[aliases.get(page["title"], page["title"])] = source
    return images


def search_films(query):
    try:
        found = _wikidata_api(action="query", list="search", srsearch=f"{query} {WIKIDATA_FILM_FILTER}",
                              srlimit=MAX_RESULTS, srprop="")
        qids = [hit["title"] for hit in found.get("query", {}).get("search", [])]
        if not qids:
            return []
        data = _wikidata_api(action="wbgetentities", ids="|".join(qids), props="labels|claims|sitelinks",
                             languages="de|en", sitefilter="dewiki|enwiki")
        entities = data.get("entities", {})
        linked = []
        for entity in entities.values():
            linked += [v["id"] for v in _claim_values(entity, "P57") + _claim_values(entity, "P136")]
        names = _wikidata_labels(linked)
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            raise MediaLookupError("Wikidata bremst gerade (zu viele Anfragen) – bitte kurz warten.") from exc
        raise MediaLookupError("Filmdatenbank gerade nicht erreichbar.") from exc
    except (urllib.error.URLError, ValueError, KeyError, OSError) as exc:
        raise MediaLookupError("Filmdatenbank gerade nicht erreichbar.") from exc

    rows = []
    for qid in qids:  # keep the search ranking
        entity = entities.get(qid)
        if not entity:
            continue
        sitelinks = entity.get("sitelinks", {})
        years = sorted(_year(v.get("time", "").lstrip("+")) for v in _claim_values(entity, "P577"))
        original = next((v.get("text", "") for v in _claim_values(entity, "P1476")), "")
        rows.append(
            {
                "qid": qid,
                "title": _label(entity) or original,
                "original": original,
                "year": next((y for y in years if y), ""),
                "directors": ", ".join(n for n in (names.get(v["id"]) for v in _claim_values(entity, "P57")) if n),
                "genres": [names.get(v["id"], "") for v in _claim_values(entity, "P136")],
                "de_title": sitelinks.get("dewiki", {}).get("title", ""),
                "en_title": sitelinks.get("enwiki", {}).get("title", ""),
            }
        )

    # Wikipedia's search ranks e.g. "Der Pate III" above "Der Pate"; put
    # exact title matches first, otherwise keep its order.
    wanted = query.strip().lower()
    rows.sort(key=lambda r: wanted not in (r["title"].lower(), r["original"].lower()))

    # Posters: English Wikipedia shows the (non-free) theatrical poster far
    # more often than German Wikipedia, so try it first.
    en_images = _wikipedia_lead_images("en.wikipedia.org", [r["en_title"] for r in rows])
    de_images = _wikipedia_lead_images(
        "de.wikipedia.org", [r["de_title"] for r in rows if not en_images.get(r["en_title"])]
    )

    results = []
    for r in rows:
        image = en_images.get(r["en_title"]) or de_images.get(r["de_title"]) or ""
        subtitle_parts = [r["year"], r["directors"]]
        if r["original"] and r["original"] != r["title"]:
            subtitle_parts.append(r["original"])
        url = f"https://www.wikidata.org/wiki/{r['qid']}"
        if r["de_title"]:
            url = "https://de.wikipedia.org/wiki/" + urllib.parse.quote(r["de_title"].replace(" ", "_"), safe="()_,:'!")
        results.append(
            {
                "source": "Wikidata",
                "title": r["title"],
                "subtitle": " · ".join(p for p in subtitle_parts if p),
                "year": r["year"],
                "creator": r["directors"],
                "creator_label": "Regie",
                "genre": _film_genre(r["genres"]),
                "url": url,
                "image_url": image,
                "thumb_url": image,
            }
        )
    return results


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
