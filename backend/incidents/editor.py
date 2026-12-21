"""Pure editor operations with offsets in browser UTF-16 code units."""

from difflib import SequenceMatcher
import re

from .ai import clean
from .engine import utf16_length

MASK = "[MANUALLY_REDACTED]"
FIELDS = (
    ("Observed behavior", r"observed behavior"),
    ("Reproduction steps", r"(?:known )?reproduction steps|steps to reproduce"),
    ("Expected behavior", r"expected behavior"),
)


def sections(markdown):
    headings = []
    offset = 0
    fence = None
    for line in markdown.split("\n"):
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if marker and not fence:
            fence = marker[1]
        elif marker and marker[1].startswith(fence) and not line[marker.end():].strip():
            fence = None
        elif not fence:
            heading = re.match(r"^ {0,3}(#{1,6})[ \t]+(.+)", line)
            if heading:
                headings.append((heading[2].strip().rstrip("#").strip(), len(heading[1]),
                                 offset, min(len(markdown), offset + len(line) + 1)))
        offset += len(line) + 1
    result = []
    for label, pattern in FIELDS:
        item = dict(label=label, present=False, range=None)
        for index, (title, level, _, start) in enumerate(headings):
            if not re.fullmatch(pattern, title, re.I):
                continue
            end = next((pos for _, depth, pos, _ in headings[index+1:] if depth <= level), len(markdown))
            text = re.sub(r"^(?:[-*+]\s+|\d+[.)]\s+)", "", markdown[start:end].strip()).lstrip("*_")
            item.update(present=bool(text and not re.match(r"unknown\b", text, re.I)),
                        range=dict(start=utf16_length(markdown[:start]), end=utf16_length(markdown[:end])))
            break
        result.append(item)
    return result


def mask(preview, start, end, all_matches=False):
    text = preview["text"]
    encoded = text.encode("utf-16-le")
    if not 0 <= start < end <= len(encoded)//2:
        raise ValueError("Invalid selection")
    selected = encoded[start*2:end*2].decode("utf-16-le")
    first = len(encoded[:start*2].decode("utf-16-le"))
    positions = [first]
    if all_matches:
        positions = [m.start() for m in re.finditer(re.escape(selected), text)]
    cursor = line = units = 0
    lines, chunks, offsets = set(), [], []
    for pos in positions:
        part = text[cursor:pos]
        line += part.count("\n")
        lines.add(line)
        chunks.extend([part, MASK])
        units += utf16_length(part)
        offsets.append(units)
        units += end - start
        cursor = pos + len(selected)
    chunks.append(text[cursor:])

    def move(value):
        if value is None:
            return None
        return value + sum(len(MASK) - min(end-start, value-pos) for pos in offsets if pos < value)

    updated = dict(preview, text="".join(chunks), maskCount=preview["maskCount"]+len(offsets))
    for key in ("logsStart", "logsEnd", "notesStart"):
        updated[key] = move(preview[key])
    if preview["baselineRange"]:
        updated["baselineRange"] = {k: move(v) for k, v in preview["baselineRange"].items()}
    return dict(preview=updated, lines=sorted(lines), count=len(offsets))


def diff(before, after):
    old, new = before.split("\n"), after.split("\n")
    prefix = 0
    while prefix < min(len(old), len(new)) and old[prefix] == new[prefix]:
        prefix += 1
    left, right = len(old), len(new)
    while min(left, right) > prefix and old[left-1] == new[right-1]:
        left -= 1
        right -= 1
    result = []

    def emit(kind, lines):
        result.extend(dict(kind=kind, text=line) for line in lines)

    emit("unchanged", old[:prefix])
    a, b = old[prefix:left], new[prefix:right]
    if len(a) * len(b) > 1000000:
        emit("removed", a)
        emit("added", b)
    else:
        for tag, i, j, x, y in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
            if tag == "equal":
                emit("unchanged", a[i:j])
            else:
                emit("removed", a[i:j])
                emit("added", b[x:y])
    emit("unchanged", old[left:])
    return result


def review(markdown, source, has_notes=False):
    candidate = clean(markdown, source, has_notes)
    return dict(markdown=candidate, changes=diff(source, candidate))


def document(markdown):
    """Project one immutable editor snapshot into checklist and export operations."""
    heading = re.search(r"^ {0,3}#[ \t]+([^\r\n]+)", markdown, re.M)
    first = next((line.strip() for line in markdown.splitlines() if line.strip()), "")
    title = (heading[1].strip() if heading else first) or "Untitled draft"
    body = markdown if not heading else markdown[:heading.start()] + markdown[heading.end():]
    slug = re.sub("[^a-z0-9]+", "-", title.lower())[:80].strip("-") or "issue-draft"
    fields = sections(markdown)
    for field in fields:
        if not field["range"]:
            updated = (markdown.rstrip() + "\n\n## " + field["label"] + "\n\n").lstrip()
            field["updated"] = updated
            field["range"] = dict.fromkeys(("start", "end"), utf16_length(updated))
    return dict(title=title, body=body.strip(), filename=slug + ".md", sections=fields,
                canSuggest=fields[0]["present"])


def save_document(markdown, review_required):
    from .engine import redact
    if review_required or not markdown.strip() or redact(markdown) != markdown.replace("\r\n", "\n").replace("\r", "\n"):
        return None
    return dict(title=document(markdown)["title"], markdown=markdown)


def draft_index(drafts):
    """Normalize Firestore records without trusting persisted labels or timestamps."""
    index = []
    for record in drafts:
        markdown = record.get("markdown")
        if not isinstance(markdown, str) or not markdown.strip():
            continue
        title = record.get("title")
        if not isinstance(title, str) or not title.strip():
            title = document(markdown)["title"]
        index.append(dict(id=record["id"], title=title, markdown=markdown,
                          updatedAt=record.get("updatedAt"), search=title.lower()))
    return index


def append_fix(markdown, suggestion):
    from .reports import _MARKDOWN
    fields = (("verify", "What to verify"), ("change", "Suggested change"), ("test", "Regression test"))
    parts = [markdown.rstrip(), "## Suggested fix · " + suggestion["origin"]]
    for key, heading in fields:
        parts.extend(["### " + heading, _MARKDOWN.sub(r"\\\g<0>", suggestion[key])])
    return "\n\n".join(parts) + "\n"
