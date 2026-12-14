import xml.etree.ElementTree as etree

from django.urls import reverse
from markdown.extensions import Extension
from markdown.inlinepatterns import InlineProcessor

WIKILINK_RE = r"\[\[([^\[\]|]+)(?:\|([^\[\]]+))?\]\]"

NOTE_URL_NAMES = {
    "dokument": "dokumente:notiz-detail",
    "projekt": "goals:projekt-notiz-detail",
}


def build_note_url(content_type, note):
    url_name = NOTE_URL_NAMES.get(content_type.model)
    if not url_name:
        return None
    return reverse(url_name, kwargs={"pk": note.object_id, "note_pk": note.pk})


class WikiLinkInlineProcessor(InlineProcessor):
    def __init__(self, pattern, md, notes_by_title, content_type, exclude_note_id=None):
        super().__init__(pattern, md)
        self.notes_by_title = notes_by_title
        self.content_type = content_type
        self.exclude_note_id = exclude_note_id

    def handleMatch(self, m, data):
        title = m.group(1).strip()
        display = (m.group(2) or title).strip()
        note = self.notes_by_title.get(title.lower())

        if note is None:
            el = etree.Element("span")
            el.set("class", "wikilink wikilink-broken")
            el.text = display
            return el, m.start(0), m.end(0)

        if note.pk == self.exclude_note_id:
            el = etree.Element("span")
            el.set("class", "wikilink")
            el.text = display
            return el, m.start(0), m.end(0)

        url = build_note_url(self.content_type, note)
        el = etree.Element("a")
        el.set("href", url or "#")
        el.set("class", "wikilink")
        if url:
            el.set("hx-get", url)
            el.set("hx-target", "#notes-editor-pane")
            el.set("hx-push-url", "false")
        el.text = display
        return el, m.start(0), m.end(0)


class WikiLinkExtension(Extension):
    def __init__(self, notes_by_title, content_type, exclude_note_id=None):
        self.notes_by_title = notes_by_title
        self.content_type = content_type
        self.exclude_note_id = exclude_note_id
        super().__init__()

    def extendMarkdown(self, md):
        processor = WikiLinkInlineProcessor(
            WIKILINK_RE, md, self.notes_by_title, self.content_type, self.exclude_note_id
        )
        md.inlinePatterns.register(processor, "wikilink", 175)
