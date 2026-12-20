"""Admit model text as questions or hypotheses only. Cite observed lines verbatim."""

import re

from .engine import redact
from .reports import _MARKDOWN


def selected_lines(logs, analysis, limit=50):
    """Prioritize errors and frames over routine requests in long logs."""
    lines = logs.split("\n")
    top = {item["line"] for item in analysis["confirmed"]}
    if len(lines) > limit:
        for i in sorted(top):
            if i > 1:
                top.add(i - 1)
            if i < len(lines):
                top.add(i + 1)
            if len(top) >= limit:
                break
        if not top:
            top.update(range(1, limit + 1))
    else:
        top.update(range(1, len(lines) + 1))
    for i in sorted(top):
        if lines[i-1].strip():
            yield i, lines[i-1]


def citations(logs, analysis):
    rows = []
    for number, line in selected_lines(logs, analysis):
        # Code spans preserve punctuation and masking tokens without Markdown links.
        longest = max((len(token) for token in re.findall(r"`+", line)), default=0)
        delimiter = "`" * (longest + 1)
        rows.append(f"- Line {number} — {delimiter} {line} {delimiter}")
    return "\n".join(rows)


def suggestions(markdown, logs):
    """Discard unsupported numerical claims, missing citations and unsafe links."""
    lines = logs.split("\n")
    questions = []
    hypothesis = None
    section = None
    for line in markdown.splitlines():
        heading = re.fullmatch(r"##\s+(.+?)\s*", line)
        if heading:
            section = heading[1].casefold()
            continue
        if line.startswith("#"):
            section = None
        if section not in {"open questions", "hypothesis"}:
            continue
        text = re.sub(r"^\s*[-*+]\s+", "", line).strip()
        if not text or len(text) > 500 or "://" in text or redact(text) != text:
            continue
        ids = re.findall(r"\bLine (\d+)\b", text, re.I)
        if any(not 1 <= int(index) <= len(lines) or not lines[int(index)-1].strip() for index in ids):
            continue
        if any(code not in logs for code in re.findall(r"\b[1-5][0-9]{2}\b", text)):
            continue
        if section == "open questions" and text.endswith("?") and text not in questions:
            questions.append(text)
        if section == "hypothesis" and ids and not hypothesis:
            hypothesis = text
    return hypothesis, questions[:6]


def assemble(logs, analysis, steps, model=""):
    hypothesis, questions = suggestions(model, logs)
    title = {"profile": "Profile input failure", "checkout": "Checkout timeout and retry conflict",
             "webhook": "Duplicate webhook delivery"}.get(analysis["scenario"], "Incident report")
    observed = citations(logs, analysis)
    if not observed:
        return None
    sections = ["# " + title, "## Observed behavior", observed]
    if analysis["hypothesis"]:
        sections += ["## Hypothesis to verify", analysis["hypothesis"]]
    if hypothesis:
        sections += ["## Model hypothesis to verify", _MARKDOWN.sub(r"\\\g<0>", hypothesis)]
    missing = list(dict.fromkeys(analysis["missing"] + questions))
    sections += [steps, "## Open questions", "\n".join("- " + _MARKDOWN.sub(r"\\\g<0>", q) for q in missing)]
    return "\n\n".join(sections)
