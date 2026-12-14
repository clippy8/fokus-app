import markdown
import nh3

from .models import Note
from .wikilinks import WikiLinkExtension

ALLOWED_TAGS = {
    "p", "br", "hr", "strong", "em", "b", "i", "s", "del", "code", "pre", "blockquote",
    "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "li", "a", "span", "img",
    "table", "thead", "tbody", "tr", "th", "td",
}

ALLOWED_ATTRIBUTES = {
    "a": {"href", "class", "hx-get", "hx-target", "hx-push-url"},
    "span": {"class"},
    "img": {"src", "alt"},
    "code": {"class"},
    "th": {"align"},
    "td": {"align"},
}

MARKDOWN_EXTENSIONS = ["fenced_code", "tables", "sane_lists", "nl2br"]


def _notes_by_title(content_type, object_id):
    notes = Note.objects.filter(content_type=content_type, object_id=object_id)
    return {note.title.lower(): note for note in notes}


def _render_html(text, content_type, notes_by_title, exclude_note_id=None):
    extension = WikiLinkExtension(notes_by_title, content_type, exclude_note_id=exclude_note_id)
    html = markdown.markdown(text or "", extensions=MARKDOWN_EXTENSIONS + [extension])
    return nh3.clean(html, tags=ALLOWED_TAGS, attributes=ALLOWED_ATTRIBUTES, link_rel=None)


def render_markdown_for_scope(content_type, object_id, body, *, exclude_note_id=None):
    notes_by_title = _notes_by_title(content_type, object_id)
    return _render_html(body, content_type, notes_by_title, exclude_note_id=exclude_note_id)


def split_into_blocks(body):
    """Split markdown into independently editable chunks, roughly one per line.

    Fenced code blocks and contiguous table rows are kept together since
    splitting them line-by-line would break their rendering; everything
    else (headings, list items, quote lines, paragraph lines) becomes its
    own block so a single click can target just that line, Obsidian-style.
    """
    lines = (body or "").splitlines()
    blocks = []
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        stripped = line.strip()
        if not stripped:
            i += 1
            continue
        if stripped.startswith("```"):
            fence = [line]
            i += 1
            while i < n and not lines[i].strip().startswith("```"):
                fence.append(lines[i])
                i += 1
            if i < n:
                fence.append(lines[i])
                i += 1
            blocks.append("\n".join(fence))
            continue
        if "|" in stripped:
            table = [line]
            i += 1
            while i < n and lines[i].strip() and "|" in lines[i]:
                table.append(lines[i])
                i += 1
            blocks.append("\n".join(table))
            continue
        blocks.append(line)
        i += 1
    return blocks


def render_note_blocks(content_type, object_id, body, *, exclude_note_id=None):
    notes_by_title = _notes_by_title(content_type, object_id)
    return [
        {"raw": block, "html": _render_html(block, content_type, notes_by_title, exclude_note_id=exclude_note_id)}
        for block in split_into_blocks(body)
    ]
