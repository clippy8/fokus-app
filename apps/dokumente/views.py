from itertools import groupby

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.notes import panel as notes_panel
from apps.notes.models import Note

from . import media_lookup
from .forms import DokumentForm
from .models import Dokument, Genre

TYPE_META = {
    Dokument.BUCH: {"icon": "bi-book", "color": "#2156c9", "label": "Bücher"},
    Dokument.FILM: {"icon": "bi-film", "color": "#8b5cf6", "label": "Filme"},
    Dokument.REZEPT: {"icon": "bi-cup-hot", "color": "#ea8a2c", "label": "Rezepte"},
    Dokument.NOTIZ: {"icon": "bi-sticky", "color": "#6b7280", "label": "Notizen"},
    Dokument.PODCAST: {"icon": "bi-mic", "color": "#178a4c", "label": "Podcasts"},
    Dokument.ARTIKEL: {"icon": "bi-newspaper", "color": "#0ea5b7", "label": "Artikel"},
    Dokument.COMPUTERSPIEL: {"icon": "bi-controller", "color": "#c2293f", "label": "Computerspiele"},
}

STATUS_PILL = {
    Dokument.GEPLANT: "pill-neutral",
    Dokument.KONSUMIEREND: "pill-info",
    Dokument.KONSUMIERT: "pill-success",
}

DEFAULT_TYPE_META = {"icon": "bi-journal-plus", "color": "#6b7280"}

GENRE_PLACEHOLDERS = {
    Dokument.BUCH: "z. B. Fantasy",
    Dokument.FILM: "z. B. Komödie",
    Dokument.REZEPT: "z. B. Frühstück",
    Dokument.NOTIZ: "z. B. Idee",
    Dokument.PODCAST: "z. B. True Crime",
    Dokument.ARTIKEL: "z. B. Technologie",
    Dokument.COMPUTERSPIEL: "z. B. RTS",
}

DEFAULT_GENRE_PLACEHOLDER = "z. B. Genre"

GENRE_NONE = "none"

SORT_FIELDS = {
    "title": {"key": lambda d: d.title.lower(), "default_dir": "asc"},
    "genre": {"key": lambda d: d.genre.name.lower() if d.genre else "", "default_dir": "asc"},
    "rating": {"key": lambda d: d.rating or 0, "default_dir": "desc"},
}


def _genres_by_type(user):
    return [
        {
            "type": type_value,
            "names": list(Genre.objects.filter(user=user, type=type_value).values_list("name", flat=True)),
        }
        for type_value, _ in Dokument.TYPE_CHOICES
    ]


def _group_genre_options(genres):
    """Genres for the list filter, grouped by document type in type order."""
    groups = []
    for type_value, _ in Dokument.TYPE_CHOICES:
        items = [g for g in genres if g.type == type_value]
        if items:
            groups.append({"label": TYPE_META[type_value]["label"], "genres": items})
    return groups


def _apply_genre_widget(form, current_type):
    form.fields["genre"].widget.attrs["placeholder"] = GENRE_PLACEHOLDERS.get(
        current_type, DEFAULT_GENRE_PLACEHOLDER
    )


@login_required
def dokument_list(request):
    dokumente = Dokument.objects.filter(user=request.user).select_related("genre")

    selected_type = request.GET.get("type", "")
    selected_status = request.GET.get("status", "")
    favorite_only = request.GET.get("favorite") == "1"
    show_archived = request.GET.get("archiviert") == "1"

    if selected_type:
        dokumente = dokumente.filter(type=selected_type)

    # Genres belong to a type, so the dropdown only offers genres that are in use
    # for the selected type (or all types, grouped, when no type is selected).
    genre_options = (
        Genre.objects.filter(user=request.user, dokumente__isnull=False)
        .distinct()
        .order_by("name")
    )
    if selected_type:
        genre_options = genre_options.filter(type=selected_type)
    genre_options = list(genre_options)
    valid_genre_ids = {str(g.pk) for g in genre_options}

    selected_genre = request.GET.get("genre", "")
    if selected_genre == GENRE_NONE:
        dokumente = dokumente.filter(genre__isnull=True)
    elif selected_genre in valid_genre_ids:
        dokumente = dokumente.filter(genre_id=selected_genre)
    else:
        # Unknown id or a genre of another type (e.g. after switching the type): ignore.
        selected_genre = ""
    if selected_status:
        dokumente = dokumente.filter(status=selected_status)
    if favorite_only:
        dokumente = dokumente.filter(favorite=True)
    if not show_archived:
        dokumente = dokumente.exclude(archiviert=True)

    sort_field = request.GET.get("sort", "")
    sort_config = SORT_FIELDS.get(sort_field)
    sort_dir = request.GET.get("dir", "")
    if sort_dir not in ("asc", "desc"):
        sort_dir = sort_config["default_dir"] if sort_config else ""

    dokumente_list = list(dokumente)
    if sort_config:
        dokumente_list.sort(key=sort_config["key"], reverse=sort_dir == "desc")

    type_order = [value for value, _ in Dokument.TYPE_CHOICES]
    dokumente_sorted = sorted(dokumente_list, key=lambda d: type_order.index(d.type))
    for d in dokumente_sorted:
        d.status_pill_class = STATUS_PILL[d.status]

    type_groups = []
    for type_value, items in groupby(dokumente_sorted, key=lambda d: d.type):
        meta = TYPE_META[type_value]
        items = list(items)
        type_groups.append(
            {
                "value": type_value,
                "label": meta["label"],
                "icon": meta["icon"],
                "color": meta["color"],
                "documents": items,
                "count": len(items),
            }
        )

    sort_links = {}
    for field, config in SORT_FIELDS.items():
        if sort_field == field:
            sort_links[field] = "asc" if sort_dir == "desc" else "desc"
        else:
            sort_links[field] = config["default_dir"]

    context = {
        "type_groups": type_groups,
        "type_choices": Dokument.TYPE_CHOICES,
        "status_choices": Dokument.STATUS_CHOICES,
        "selected_type": selected_type,
        "selected_status": selected_status,
        "genre_groups": _group_genre_options(genre_options),
        "selected_genre": selected_genre,
        "genre_none": GENRE_NONE,
        "favorite_only": favorite_only,
        "show_archived": show_archived,
        "sort_field": sort_field,
        "sort_dir": sort_dir,
        "sort_links": sort_links,
        "next": request.get_full_path(),
    }
    return render(request, "dokumente/dokument_list.html", context)


@login_required
def dokument_add(request):
    next_url = request.POST.get("next") or request.GET.get("next") or reverse("dokumente:list")
    if request.method == "POST":
        form = DokumentForm(request.POST, request.FILES, instance=Dokument(user=request.user), user=request.user)
        if form.is_valid():
            form.save()
            return render(request, "dokumente/_close_tab.html", {"next": next_url})
    else:
        initial = {}
        preselected_type = request.GET.get("type")
        if preselected_type in dict(Dokument.TYPE_CHOICES):
            initial["type"] = preselected_type
        form = DokumentForm(user=request.user, initial=initial)
    current_type = form["type"].value()
    _apply_genre_widget(form, current_type)
    context = {
        "form": form,
        "genres_by_type": _genres_by_type(request.user),
        "form_type_meta": TYPE_META.get(current_type, DEFAULT_TYPE_META),
        "next": next_url,
    }
    return render(request, "dokumente/dokument_form.html", context)


@login_required
def dokument_lookup(request):
    """JSON suggestions from external book/film databases for the add form."""
    doc_type = request.GET.get("type", "")
    query = request.GET.get("q", "").strip()
    if doc_type not in media_lookup.SEARCHERS or len(query) < (3 if doc_type == "film" else 2):
        return JsonResponse({"results": []})
    try:
        results = media_lookup.search(doc_type, query[:200])
    except media_lookup.MediaLookupError as exc:
        return JsonResponse({"results": [], "error": str(exc)})
    return JsonResponse({"results": results})


@login_required
def dokument_edit(request, pk):
    dokument = get_object_or_404(Dokument, pk=pk, user=request.user)
    next_url = request.POST.get("next") or request.GET.get("next") or reverse("dokumente:list")
    if request.method == "POST":
        form = DokumentForm(request.POST, request.FILES, instance=dokument, user=request.user)
        if form.is_valid():
            form.save()
            return redirect(next_url)
    else:
        form = DokumentForm(instance=dokument, user=request.user)
    current_type = form["type"].value()
    _apply_genre_widget(form, current_type)
    context = {
        "form": form,
        "dokument": dokument,
        "genres_by_type": _genres_by_type(request.user),
        "notes": notes_panel.notes_for_parent(dokument),
        "note_url_names": DOKUMENT_NOTE_URLS,
        "form_type_meta": TYPE_META.get(current_type, DEFAULT_TYPE_META),
        "next": next_url,
    }
    return render(request, "dokumente/dokument_form.html", context)


@require_POST
@login_required
def dokument_delete(request, pk):
    dokument = get_object_or_404(Dokument, pk=pk, user=request.user)
    dokument.delete()
    return redirect(request.POST.get("next") or reverse("dokumente:list"))


@require_POST
@login_required
def dokument_archive(request, pk):
    dokument = get_object_or_404(Dokument, pk=pk, user=request.user)
    dokument.archiviert = True
    dokument.save(update_fields=["archiviert", "updated_at"])
    return redirect(request.POST.get("next") or reverse("dokumente:list"))


DOKUMENT_NOTE_URLS = {
    "add": "dokumente:notiz-add",
    "detail": "dokumente:notiz-detail",
    "delete": "dokumente:notiz-delete",
    "export": "dokumente:notizen-export",
}


@require_POST
@login_required
def dokument_notiz_add(request, pk):
    dokument = get_object_or_404(Dokument, pk=pk, user=request.user)
    return notes_panel.render_note_create(request, dokument, DOKUMENT_NOTE_URLS)


@login_required
def dokument_notiz_detail(request, pk, note_pk):
    dokument = get_object_or_404(Dokument, pk=pk, user=request.user)
    note = get_object_or_404(Note, pk=note_pk, **Note.scope_for(dokument))
    return notes_panel.render_note_detail(request, dokument, note, DOKUMENT_NOTE_URLS)


@require_POST
@login_required
def dokument_notiz_delete(request, pk, note_pk):
    dokument = get_object_or_404(Dokument, pk=pk, user=request.user)
    note = get_object_or_404(Note, pk=note_pk, **Note.scope_for(dokument))
    return notes_panel.render_note_delete(request, dokument, note, DOKUMENT_NOTE_URLS)


@login_required
def dokument_notizen_export(request, pk):
    dokument = get_object_or_404(Dokument, pk=pk, user=request.user)
    return notes_panel.render_notes_export(dokument)


