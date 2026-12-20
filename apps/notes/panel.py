from django.http import HttpResponse
from django.template.loader import render_to_string
from django.utils.text import slugify

from .forms import NoteForm
from .models import Note
from .wikilinks import wikilink_targets


def _scope_kwargs(parent):
    return Note.scope_for(parent)


def notes_for_parent(parent):
    return Note.objects.filter(**_scope_kwargs(parent))


def _default_new_title(parent):
    base = "Neue Notiz"
    existing = set(notes_for_parent(parent).values_list("title", flat=True))
    if base not in existing:
        return base
    n = 2
    while f"{base} {n}" in existing:
        n += 1
    return f"{base} {n}"


def _sidebar_html(request, parent, url_names, active_note_id=None):
    return render_to_string(
        "notes/_sidebar_list.html",
        {
            "notes": notes_for_parent(parent),
            "parent": parent,
            "url_names": url_names,
            "active_note_id": active_note_id,
        },
        request=request,
    )


def _editor_html(request, parent, note, url_names, form=None):
    scope = _scope_kwargs(parent)
    if form is None:
        form = NoteForm(instance=note, content_type=scope["content_type"], object_id=scope["object_id"])
    body_text = form.data.get("body", note.body) if form.is_bound else note.body
    editor_data = {
        "body": body_text,
        "links": wikilink_targets(scope["content_type"], scope["object_id"], current_note_id=note.pk),
    }
    return render_to_string(
        "notes/_editor.html",
        {
            "parent": parent,
            "note": note,
            "url_names": url_names,
            "form": form,
            "editor_data": editor_data,
        },
        request=request,
    )


def _combined_response(editor_html, sidebar_html):
    return HttpResponse(editor_html + sidebar_html)


def render_note_create(request, parent, url_names):
    scope = _scope_kwargs(parent)
    note = Note.objects.create(
        content_type=scope["content_type"], object_id=scope["object_id"], title=_default_new_title(parent)
    )
    editor_html = _editor_html(request, parent, note, url_names)
    sidebar_html = _sidebar_html(request, parent, url_names, active_note_id=note.pk)
    return _combined_response(editor_html, sidebar_html)


def render_note_detail(request, parent, note, url_names):
    scope = _scope_kwargs(parent)

    if request.method == "POST":
        form = NoteForm(request.POST, instance=note, content_type=scope["content_type"], object_id=scope["object_id"])
        if form.is_valid():
            form.save()
        elif "body" not in form.errors:
            # Keep the text even if the title is rejected (e.g. duplicate).
            note.save(update_fields=["body", "updated_at"])
        if request.headers.get("X-Notes-Autosave"):
            # Live editor autosave: only refresh the save status and the
            # sidebar, so the open editor (cursor, undo history) stays intact.
            note.refresh_from_db()
            status_html = render_to_string("notes/_save_status.html", {"note": note, "form": form}, request=request)
            sidebar_html = _sidebar_html(request, parent, url_names, active_note_id=note.pk)
            return _combined_response(status_html, sidebar_html)
    else:
        form = NoteForm(instance=note, content_type=scope["content_type"], object_id=scope["object_id"])

    editor_html = _editor_html(request, parent, note, url_names, form=form)
    sidebar_html = _sidebar_html(request, parent, url_names, active_note_id=note.pk)
    return _combined_response(editor_html, sidebar_html)


def render_note_delete(request, parent, note, url_names):
    note.delete()
    sidebar_html = _sidebar_html(request, parent, url_names, active_note_id=None)
    editor_html = render_to_string("notes/_editor_empty.html", {}, request=request)
    return _combined_response(editor_html, sidebar_html)


def render_notes_export(parent):
    notes = notes_for_parent(parent).order_by("title")
    blocks = [f"# {note.title}\n\n{note.body}".rstrip() for note in notes]
    content = "\n\n---\n\n".join(blocks)
    content = f"{content}\n" if content else ""
    filename = f"{slugify(getattr(parent, 'title', '')) or 'notizen'}-notizen.md"
    response = HttpResponse(content, content_type="text/markdown; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response
