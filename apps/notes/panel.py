from django.http import HttpResponse
from django.template.loader import render_to_string
from django.utils.text import slugify

from .forms import NoteForm
from .models import Note
from .rendering import render_note_blocks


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
    blocks = render_note_blocks(scope["content_type"], scope["object_id"], body_text, exclude_note_id=note.pk)
    return render_to_string(
        "notes/_editor.html",
        {
            "parent": parent,
            "note": note,
            "url_names": url_names,
            "form": form,
            "blocks": blocks,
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
