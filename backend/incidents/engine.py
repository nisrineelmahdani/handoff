"""Pure local incident processing shared by CPython and the browser worker."""

import ipaddress
import re

from .privacy import structured

_HOST = re.compile(r"^([ \t]*Host:[ \t]*)[a-z0-9.-]+\.internal\.example(?=[: \t\r\n]|$)", re.I | re.M)
_BEARER = re.compile(r"""(\bAuthorization\b["']?[ \t]*:[ \t]*["']?Bearer[ \t]+)(\[(?:MANUALLY_REDACTED|REDACTED_TOKEN)\]|[^\s"',;\]}]+)""", re.I)
_CREDENTIAL = re.compile(
    r"""(\b(?:x[-_])?(?:password|passwd|client[-_]?secret|secret|api[-_]?key|(?:access|refresh|auth)[-_]?token|idempotency[-_]?key|token)\b["']?[ \t]*[:=][ \t]*)"""
    r"""("(?:\\.|[^"\\\r\n])*"|'(?:\\.|[^'\\\r\n])*'|\[(?:MANUALLY_REDACTED|REDACTED_(?:TOKEN|KEY))\]|[^\s,;\]}]+)""",
    re.I,
)
_EMAIL = re.compile(
    r"(?<![a-z0-9.!#$%&'*+/=?^_`{|}~-])(\b(?:e-?mail|user)=)?"
    r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)+", re.I,
)
_IP = re.compile(
    r"(?<![\w:])(?:[a-f\d]{0,4}:){2,}(?:(?:\d{1,3}\.){3}\d{1,3}|[a-f\d]{0,4})(?![\w:])"
    r"|(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?!\w|\.\d)", re.I | re.ASCII,
)
_REQUEST = re.compile(
    r"""\b(?:GET|HEAD|POST|PUT|PATCH|DELETE|OPTIONS|CONNECT|TRACE)[ \t]+(/[^\s"'<>]*)"""
    r"(?:[ \t]+(?:(?:→|->|HTTP/\d(?:\.\d)?)[ \t]+)?([1-5]\d{2})\b)?", re.I | re.ASCII,
)
_STATUS = re.compile(r"\b(?:HTTP/\d(?:\.\d)?[ \t]+|status(?:Code)?[ \t]*[=:][ \t]*)([1-5]\d{2})\b", re.I | re.ASCII)


def _credential(match):
    prefix, value = match.groups()
    quote = value[0] if value[0] in "\"'" else ""
    if value == quote + "[MANUALLY_REDACTED]" + quote:
        return match[0]
    mask = "[REDACTED_KEY]" if "key" in prefix.lower() else "[REDACTED_TOKEN]"
    return prefix + quote + mask + quote


def _address(match):
    value = match[0]
    if ":" in value:
        try:
            ipaddress.IPv6Address(value)
        except ValueError:
            return value
    elif any(int(part) > 255 for part in value.split(".")):
        return value
    return "[REDACTED_IP]"


def redact(text: str) -> str:
    text = structured(text.replace("\r\n", "\n").replace("\r", "\n"))
    text = re.sub(r"(?im)^([ \t]*(?:cookie|set-cookie|authorization(?!:[ \t]*bearer\b))[ \t]*:[ \t]*).+$",
                  r"\1[REDACTED_TOKEN]", text)
    text = re.sub(r"(?i)\b(?:gh[pousr]_[a-z0-9]{20,}|github_pat_[a-z0-9_]{20,})\b", "[REDACTED_TOKEN]", text)
    text = re.sub(r"(?i)(\b[a-z][a-z0-9+.-]*://)[^/\s@:]+:[^/\s@]+@", r"\1[REDACTED_TOKEN]@", text)
    text = _HOST.sub(r"\1[INTERNAL_HOST]", text)
    text = _BEARER.sub(lambda m: m[0] if m[2] == "[MANUALLY_REDACTED]" else m[1] + "[REDACTED_TOKEN]", text)
    text = _CREDENTIAL.sub(_credential, text)
    text = _EMAIL.sub(r"\1[REDACTED_EMAIL]", text)
    return _IP.sub(_address, text)


def utf16_length(text: str) -> int:
    """DOM selections count UTF-16 code units, including two per astral character."""
    return len(text.encode("utf-16-le", "surrogatepass")) // 2


def preview(logs: str, baseline: str = "", notes: str = "") -> dict:
    logs, baseline, notes = redact(logs), redact(baseline), redact(notes).strip()
    heading = "Failing logs:\n" if baseline.strip() else "Developer logs:\n" if notes else ""
    text = heading + logs
    result = dict(logsStart=len(heading), logsEnd=utf16_length(text), maskCount=0,
                  baselineRange=None, notesStart=None)
    if baseline.strip():
        text += "\n\nBaseline logs:\n"
        start = utf16_length(text)
        text += baseline
        result["baselineRange"] = dict(start=start, end=utf16_length(text))
    if notes:
        text += "\n\nReproduction notes:\n"
        result["notesStart"] = utf16_length(text)
    return dict(result, text=text + notes)


def evidence(logs: str) -> dict[str, list[dict]]:
    """Index reviewed lines by request path, status and human-readable citation."""
    index = {}
    start = 0
    for number, text in enumerate(logs.split("\n"), 1):
        request = _REQUEST.search(text)
        status = request and request[2]
        if not status:
            fallback = _STATUS.search(text)
            status = fallback and fallback[1]
        if text.strip():
            line = dict(number=number, start=start, text=text)
            for token in (request and request[1], status, f"Line {number}"):
                if token:
                    index.setdefault(token, []).append(line)
        start += utf16_length(text) + 1
    return index


def compare(baseline: str, failing: str) -> dict | None:
    before, after = baseline.split("\n"), failing.split("\n")
    total = max(len(before), len(after))
    for first in range(total):
        if first >= len(before) or first >= len(after) or before[first] != after[first]:
            break
    else:
        return None
    rows = []
    for i in range(max(0, first - 2), min(total, first + 3)):
        row = dict(number=i + 1, changed=i == first)
        if i < len(before):
            row["baseline"] = before[i]
        if i < len(after):
            row["failing"] = after[i]
        rows.append(row)
    return dict(firstLine=first + 1, rows=rows)
