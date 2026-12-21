"""Generate a local draft only when reviewed lines establish the incident."""

import re
from collections import defaultdict

_PROFILE = {
    ("Profile handler input: profile=None",
     "AttributeError: 'NoneType' object has no attribute 'displayName'"):
        ("Profile handler raises AttributeError on None input", "Why did the handler receive None?"),
    ("Profile handler input: profile=null",
     "TypeError: Cannot read properties of null (reading 'displayName')"):
        ("Profile handler throws on null input", "Why was the profile null?"),
}
_WEBHOOK = re.compile(
    r"Webhook (delivery received|record created) event_id=([\w.-]+) "
    r"delivery_id=([\w.-]+)(?: record_id=([\w.-]+))?(?=\s|$)", re.ASCII,
)
_MARKDOWN = re.compile(r"[\\`*_{}\[\]<>()#+.!|~&]")


def _duplicate(lines):
    deliveries = defaultdict(set)
    records = defaultdict(dict)
    for _, line in lines:
        match = _WEBHOOK.match(line)
        if not match:
            return False
        action, event, delivery, record = match.groups()
        if action == "delivery received":
            if record:
                return False
            deliveries[event].add(delivery)
        else:
            if not record:
                return False
            # Repeated logging of one record cannot prove a duplicate.
            if records[event].setdefault(record, delivery) != delivery:
                return False
    if not deliveries or deliveries.keys() != records.keys():
        return False
    return all(len(ids) > 1 and ids == set(records[event].values())
               for event, ids in deliveries.items())


def evidence_report(logs: str) -> str | None:
    """Preserve original line numbers. Unknown or mixed evidence needs review."""
    lines = [(i, text) for i, text in enumerate(logs.split("\n"), 1) if text.strip()]
    if len(lines) == 3 and lines[0][1].strip() == "POST /api/profile → 500":
        diagnosis = _PROFILE.get((lines[1][1].strip(), lines[2][1].strip()))
        if not diagnosis:
            return None
        title, question = diagnosis
        citations = [(i, text.strip()) for i, text in lines]
    elif _duplicate(lines):
        title = "Repeated webhook deliveries create duplicate records"
        question = "Why was the same webhook event delivered more than once?"
        citations = [(i, _MARKDOWN.sub(r"\\\g<0>", text)) for i, text in lines]
    else:
        return None
    observed = "\n".join(f"- Line {i} — {text}" for i, text in citations)
    return "\n\n".join((f"# {title}", "## Observed behavior", observed,
                         "## Open questions", f"- {question}"))
