"""Apply only the reviewed full-file patch, preserving masked context verbatim."""

import re

from backend.incidents.ai import MASK, NO_NEWLINE, valid_path
from backend.incidents.engine import redact
from .auth import Problem


def matches_context(line, original):
    if line == original or line == redact(original):
        return True
    chunks = MASK.split(line)
    if len(chunks) < 2 or not original.startswith(chunks[0]) or not original.endswith(chunks[-1]):
        return False
    cursor = len(chunks[0])
    end = len(original) - len(chunks[-1])
    for chunk in chunks[1:-1]:
        position = original.find(chunk, cursor + 1)
        if position < 0:
            return False
        cursor = position + len(chunk)
    return cursor < end


def validate(path, original, patch):
    def reject():
        raise Problem("The patch must match the fetched file and change only the reviewed path.")

    lines = patch.removesuffix("\n").split("\n")
    if not valid_path(path) or len(lines) < 4:
        reject()
    if lines[0].removesuffix("\t") != "--- a/" + path or lines[1].removesuffix("\t") != "+++ b/" + path:
        reject()
    counts = re.fullmatch(r"@@ -1,([0-9]{1,6}) \+1,([0-9]{1,6}) @@", lines[2])
    newline = original.endswith("\n")
    before = original.replace("\r\n", "\n").removesuffix("\n").split("\n")
    if not counts or int(counts[1]) != len(before):
        reject()
    expected = int(counts[2])
    after = []
    cursor = 0
    header = "\t" if " " in path else ""
    review = ["--- a/" + path + header, "+++ b/" + path + header]
    block = []
    old_start = new_start = 0

    def flush():
        if block:
            removed, added = cursor - old_start, len(after) - new_start
            review.append(f"@@ -{old_start + bool(removed)},{removed} +{new_start + bool(added)},{added} @@")
            review.extend(block)
            block.clear()

    index = 3
    while index < len(lines):
        line = lines[index]
        mark, text = line[:1], line[1:]
        index += 1
        if mark not in (" ", "-", "+") or (mark != "+" and cursor >= len(before)):
            reject()
        if mark == " ":
            if not matches_context(text, before[cursor]):
                reject()
            flush()
            after.append(before[cursor])
            cursor += 1
        else:
            if not block:
                old_start, new_start = cursor, len(after)
            if MASK.search(text) or "\r" in text or "\0" in text or redact(text) != text:
                raise Problem("Changed lines cannot contain secrets or redaction placeholders.")
            if mark == "-":
                if before[cursor] != text:
                    reject()
                cursor += 1
            else:
                after.append(text)
            block.append(line)
        marker = index < len(lines) and lines[index] == NO_NEWLINE
        required = not newline and ((mark != "+" and cursor == len(before)) or
                                    (mark != "-" and len(after) == expected))
        if marker != required:
            reject()
        if marker:
            index += 1
            if mark != " ":
                block.append(NO_NEWLINE)
    flush()
    if cursor != len(before) or len(after) != expected or not after or before == after:
        reject()
    eol = "\r\n" if "\r\n" in original else "\n"
    content = eol.join(after) + (eol if newline else "")
    if not content.strip() or len(content.encode()) > 24000:
        reject()
    return content, "\n".join(review) + "\n"
