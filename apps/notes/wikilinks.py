from django.urls import reverse

NOTE_URL_NAMES = {
    "dokument": "dokumente:notiz-detail",
    "projekt": "goals:projekt-notiz-detail",
}


def build_note_url(content_type, note):
    url_name = NOTE_URL_NAMES.get(content_type.model)
    if not url_name:
        return None
    return reverse(url_name, kwargs={"pk": note.object_id, "note_pk": note.pk})


def wikilink_targets(content_type, object_id, current_note_id=None):
    """Map lower-cased note titles in a scope to their URL, for [[Wikilinks]].

    The current note maps to None: it resolves (no "broken" styling) but is
    not clickable, since it is already open.
    """
    from .models import Note

    targets = {}
    for note in Note.objects.filter(content_type=content_type, object_id=object_id):
        url = None if note.pk == current_note_id else build_note_url(content_type, note)
        targets[note.title.lower()] = url
    return targets
