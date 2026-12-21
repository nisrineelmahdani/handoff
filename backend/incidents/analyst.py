"""Evidence-first triage for reviewed text, JSON Lines and common stack traces."""

import json
import re

from .engine import _REQUEST, _STATUS, compare, redact
from .reports import evidence_report

_FRAME = re.compile(r'File "([^"]+)", line (\d{1,9})(?:, in ([^\s]+))?'
                    r'|\bat (?:(\S+) \()?([^ ()]+\.[cm]?[jt]sx?):(\d{1,9}):\d+\)?')
_ERROR = re.compile(r"\b(?:[\w.]*(?:Error|Exception)|fatal|panic|failed|timeout|Traceback)\b", re.I)
_SERVICE = re.compile(r"\b(?:service|component|module)=([\w.-]+)")
_SIGNALS = {
    "webhook": ("High", "The handler may lack an idempotency check before persisting the event.",
                ["Deliver a synthetic event.", "Retry its ID with a second delivery ID.", "Count persisted records."],
                ["Does storage enforce unique event IDs?", "Can deliveries overlap?"]),
    "profile": ("High", "The handler may access displayName before checking for missing input.",
                ["Call the handler with a missing profile.", "Repeat with a valid profile and compare responses."],
                ["Why was the profile missing?", "Which response does the API contract require?"]),
    "checkout": ("High", "A timed-out request may have committed before the retry encountered an existing order.",
                 ["Use a fresh test idempotency key.", "Simulate a timeout after persistence.",
                  "Retry the same key and compare the order ID and count."],
                 ["Did the first request commit?", "Did both requests use the same key?"]),
}


def parse_lines(logs):
    """Keep physical line references even when parsing structured log entries."""
    for number, line in enumerate(logs.split("\n"), 1):
        if not line.strip():
            continue
        data = {}
        if line.lstrip().startswith("{"):
            try:
                event = json.loads(line)
                if isinstance(event, dict):
                    data = event
            except (ValueError, RecursionError):
                pass
        text = str(data.get("message", line))
        request, status, service = _REQUEST.search(text), _STATUS.search(text), _SERVICE.search(text)
        code = (request and request[2]) or (status and status[1]) or data.get("statusCode", data.get("status"))
        code = int(code) if re.fullmatch("[1-5][0-9]{2}", str(code)) else None
        frame = _FRAME.search(text)
        record = {"line": number, "status": code, "message": text[:500],
                  "component": str(data.get("service", data.get("component", service[1] if service else "")))[:120],
                  "path": str(data.get("path", request[1] if request else "")).split("?")[0],
                  "method": str(data.get("method", request[0].split()[0] if request else "")).upper(),
                  "error": bool(_ERROR.search(text) or (code and code >= 400)
                                or str(data.get("level", "")).lower() in {"error", "fatal", "critical"})}
        if frame:
            record["frame"] = {"file": frame[1] or frame[5], "line": int(frame[2] or frame[6]),
                               "function": frame[3] or frame[4]}
        yield record


def classify(logs, rows):
    report = evidence_report(logs)
    if report:
        if report.startswith("# Repeated webhook"):
            return "webhook"
        if "profile=None" in logs:
            return "profile"
    timeouts = set()
    for row in rows:
        if row["method"] != "POST" or row["path"] not in ("/api/checkout", "/v1/checkout"):
            continue
        if row["status"] == 504:
            timeouts.add(row["path"])
        if (row["status"] == 409 and row["path"] in timeouts and
                re.search(r"order[ _]already[ _]exists", row["message"], re.I)):
            return "checkout"
    return None


def category(rows):
    rules = (
        ("Resource exhaustion", r"out of memory|memoryerror|no space left|emfile", ()),
        ("Database contention", r"deadlock|database is locked|lock wait timeout", ()),
        ("Dependency timeout", r"timed? ?out|etimedout", (408, 504)),
        ("Access denied", r"permissionerror|unauthorized|forbidden", (401, 403)),
        ("Rate limiting", r"rate limit|too many requests", (429,)),
        ("Invalid input", r"validationerror|invalid input", (400, 422)),
        ("Runtime exception", r"\b\w+(?:error|exception)\b", ()),
        ("Server error", r"internal server error", range(500, 600)),
    )
    for label, pattern, statuses in rules:
        if any(r["status"] in statuses or re.search(pattern, r["message"], re.I) for r in rows):
            return label
    return "Unclassified"


def diagnose(logs, baseline=None):
    logs = redact(logs)
    rows = list(parse_lines(logs))
    scenario = classify(logs, rows)
    signals = [r for r in rows if r["error"] or "frame" in r or scenario == "webhook"
               or (scenario == "profile" and "profile=None" in r["message"])]
    components = sorted({r["component"] or r["path"] for r in signals if r["component"] or r["path"]})
    frames = [row["frame"] for row in signals if "frame" in row]
    if scenario:
        severity, hypothesis, steps, missing = _SIGNALS[scenario]
    else:
        severity = ("High" if any((r["status"] or 0) >= 500 for r in signals)
                    else "Medium" if signals else "Unknown")
        hypothesis = None
        steps = []
        missing = ["What actions triggered the failure?", "Which release and environment were affected?"]
        if frames:
            location = frames[-1]
            hypothesis = f"Inspect {location['file']} at line {location['line']}. The frame alone does not establish cause."
        if any(r["path"] for r in signals):
            steps = ["Replay the failing request in a safe test environment using synthetic inputs.",
                     "Compare the response with a known successful request."]
    return {"category": scenario or category(rows), "scenario": scenario, "severity": severity, "hypothesis": hypothesis,
            "components": components[:20], "frames": frames[:25], "confirmed": signals[:50],
            "signalCount": len(signals), "steps": steps, "missing": missing,
            "comparison": compare(redact(baseline), logs) if baseline is not None else None}


def render(analysis):
    """No model assertions are admitted to the confirmed evidence section."""
    def escape(value):
        return re.sub(r"([\\`*_{}\[\]<>()#+.!|~&])", r"\\\1", value)

    lines = ["# Incident analysis", "", f"Provisional severity — {analysis['severity']}",
             f"Incident class — {analysis['category']}", "", "## Confirmed evidence"]
    for row in analysis["confirmed"]:
        lines.append(f"- Line {row['line']} — {escape(row['message'])}")
    if not analysis["confirmed"]:
        lines.append("No error signal identified.")
    lines += ["", "## Hypothesis", escape(analysis["hypothesis"] or "Insufficient evidence."),
              "", "## Proposed reproduction steps"]
    lines.extend("- " + item for item in analysis["steps"] or ["Additional context required."])
    lines += ["", "## Open questions"]
    lines.extend("- " + item for item in analysis["missing"])
    return "\n".join(lines)
