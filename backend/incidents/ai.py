"""Local AI policy. Only the browser adapter has access to model SDKs."""

import json
import re
from difflib import SequenceMatcher

from . import prompts
from .analyst import diagnose
from .repairs import repair
from .engine import compare, evidence, redact
from .reports import _MARKDOWN, evidence_report

MASK = re.compile(r"\[(?:INTERNAL_HOST|MANUALLY_REDACTED|REDACTED_(?:TOKEN|KEY|EMAIL|IP))\]")
NO_NEWLINE = r"\ No newline at end of file"
_RESPONSE = re.compile(r"^\s*(?:[-*+]\s+|\d+[.)]\s+)?(?:\*\*|__)?Response(?:\s+body)?(?:\*\*|__)?\s*:\s*(?:\*\*|__)?\s*(.*?)\s*$", re.I)
_QUESTIONS = re.compile(r"^##[ \t]+Open questions[ \t]*\r?$", re.M | re.I)
_OBSERVED = re.compile(r"^## Observed behavior[ \t]*\r?$", re.M | re.I)


def comparison_prompt(baseline, logs):
    diff = compare(baseline, logs)
    if not diff:
        return "Baseline comparison: the redacted runs are identical."
    lines = [f"Baseline comparison (first change at line {diff['firstLine']}; nearby redacted lines):"]
    for row in diff["rows"]:
        for key in ("baseline", "failing"):
            lines.append(f"{key.title()} line {row['number']}: {row.get(key, '(no line)')}")
    return "\n".join(lines)


def reproduction(notes):
    steps = ["- " + _MARKDOWN.sub(r"\\\g<0>", line.strip())
             for line in notes.splitlines() if line.strip()]
    return "## Known reproduction steps\n\n" + ("\n".join(steps) or
        "Unknown. The supplied logs do not describe the actions that triggered the requests.")


def insert_steps(markdown, notes):
    section = _QUESTIONS.search(markdown)
    if not section:
        return None
    return "\n\n".join((markdown[:section.start()].rstrip(), reproduction(notes), markdown[section.start():]))


def plan(logs, notes="", baseline=None, include=False):
    if baseline is None:
        report = evidence_report(logs)
        if report:
            return {"report": insert_steps(report, notes)}
    label = "Failing logs:\n" if baseline is not None else "Developer logs:\n" if notes else ""
    parts = [label + logs]
    if notes:
        parts.append("Reproduction notes:\n" + notes)
    if include and baseline is not None:
        parts.append(comparison_prompt(baseline, logs))
    analysis = diagnose(logs)
    fallback = grounded_draft(logs, notes, analysis)
    return {"source": "\n\n".join(parts), "instructions": prompts.DRAFT, "fallback": fallback}


def clean(markdown, source, has_notes=False):
    bodies = {match[1] for line in source.splitlines() if (match := _RESPONSE.match(line)) and match[1]}
    kept = []
    for line in markdown.split("\n"):
        plain = re.sub(r"^(?:[-*+]|\d+[.)])\s+", "", line.strip()).lower()
        if plain == "[redacted]" or (has_notes and plain == "what user actions triggered the logged requests?"):
            continue
        match = _RESPONSE.match(line)
        if not match or match[1] in bodies:
            kept.append(line)
    return "\n".join(kept)


def finish(markdown, logs, notes=""):
    markdown = clean(markdown, logs, bool(notes)).strip()
    index = evidence(logs)
    missing = []
    for line in logs.split("\n"):
        if re.match(r"CSV import failed at row \d+: .+", line) and line not in markdown:
            missing.append(line)
    for path in ("/api/checkout", "/v1/checkout"):
        requests = [row for row in index.get(path, []) if re.search(r"\bPOST\s+/", row["text"], re.I)]
        timeout = next((r for r in requests if r in index.get("504", [])), None)
        conflict = next((r for r in requests if timeout and r["number"] > timeout["number"]
                         and r in index.get("409", [])), None)
        if timeout and conflict:
            for line in logs.split("\n"):
                if (line in (timeout["text"], conflict["text"]) or MASK.search(line)) and line not in markdown:
                    missing.append("- " + _MARKDOWN.sub(r"\\\g<0>", line))
            break
    if missing:
        markdown = _OBSERVED.sub(lambda m: m[0] + "\n\n" + "\n".join(missing), markdown, count=1)
    return insert_steps(markdown, notes)


def valid_path(path):
    return (isinstance(path, str) and 0 < len(path) <= 240 and path == path.strip()
            and bool(re.fullmatch(r"[\w@.+()/ -]+", path, re.ASCII))
            and all(part.strip() not in ("", ".", "..") for part in path.split("/")))


def excerpt_patch(path, excerpt, replacement):
    """One full-file hunk with the original final newline convention."""
    old = excerpt.removesuffix("\n")
    new = replacement.replace("\r\n", "\n").replace("\r", "\n").removesuffix("\n")
    if not valid_path(path) or not new.strip() or old == new or "\0" in new:
        return None
    if sorted(MASK.findall(old)) != sorted(MASK.findall(new)):
        return None
    before, after = old.split("\n"), new.split("\n")
    suffix = "\t" if " " in path else ""
    lines = [f"--- a/{path}{suffix}", f"+++ b/{path}{suffix}", f"@@ -1,{len(before)} +1,{len(after)} @@"]
    for kind, i, j, a, b in SequenceMatcher(None, before, after).get_opcodes():
        chunks = [(" ", before[i:j])] if kind == "equal" else [("-", before[i:j]), ("+", after[a:b])]
        for mark, chunk in chunks:
            if not chunk:
                continue
            lines.extend(mark + value for value in chunk)
            if not excerpt.endswith("\n") and ((mark != "+" and j == len(before)) or
                                               (mark != "-" and b == len(after))):
                lines.append(NO_NEWLINE)
    return "\n".join(lines) + "\n"


def suggestion(text, source=None):
    raw = re.sub(r"^```(?:json)?\s*(.*?)\s*```$", r"\1", text.strip(), flags=re.S | re.I)
    fields = json.loads(raw)
    result = {}
    for key in ("verify", "change", "test"):
        if not isinstance(fields, dict) or not isinstance(fields.get(key), str) or not fields[key].strip():
            raise ValueError("Missing fix guidance")
        result[key] = fields[key].strip()
    if source:
        patch = None
        if isinstance(fields.get("replacement"), str):
            patch = excerpt_patch(source["path"], source["excerpt"], fields["replacement"])
        if patch:
            result["patch"] = patch
        elif not source["path"]:
            result["needed"] = "Provide the excerpt’s repository-relative file path for a patch."
        else:
            reason = fields.get("needed")
            result["needed"] = reason.strip() if isinstance(reason, str) and reason.strip() else (
                "Provide the code that handles the failing request and the relevant retry or persistence logic.")
    return result


def cloud_plan(kind, approved, version, current):
    """Reject stale approvals. Never mutate the bytes the user has approved."""
    if kind not in {"fix", "polish"} or version != current or not approved.strip():
        return None
    if redact(approved) != approved:
        return None
    return {"kind": kind, "payload": approved, "json": kind == "fix",
            "instructions": prompts.FIX if kind == "fix" else prompts.POLISH}


def grounded_draft(logs, notes, analysis):
    """A model-free alternative when the browser cannot perform device inference."""
    if not analysis["confirmed"]:
        return None
    lines = ["# Incident report", "", "## Observed behavior", ""]
    for record in analysis["confirmed"]:
        message = _MARKDOWN.sub(r"\\\g<0>", record["message"])
        lines.append(f"- Line {record['line']} — {message}")
    if analysis["hypothesis"]:
        lines.extend(["", "## Hypothesis to verify", "", analysis["hypothesis"]])
    lines.extend(["", reproduction(notes), "", "## Open questions", ""])
    lines.extend("- " + item for item in analysis["missing"])
    return "\n".join(lines)


def local_repair(logs, path, source):
    analysis = diagnose(logs)
    scenario = analysis["scenario"]
    expected = {"checkout": ("checkout.mjs", "checkout("), "webhook": ("webhook.mjs", "handleWebhook("),
                "profile": ("profile.py", "def handle_profile(")}
    if scenario not in expected or not valid_path(path):
        raise ValueError("Insufficient evidence for a local repair")
    filename, symbol = expected[scenario]
    if path.split("/")[-1] != filename or symbol not in source:
        raise ValueError("Select the affected handler")
    masked = redact(source)
    changed = repair(scenario, masked)
    patch = excerpt_patch(path, masked, changed)
    if not patch:
        raise ValueError("Cannot safely construct the change")
    return {"verify": analysis["missing"][0],
            "change": {"profile": "Return a validation response before accessing the missing profile.",
                       "checkout": "Return the persisted order for retries of the same checkout key.",
                       "webhook": "Return the matching record on repeated delivery of the same event."}[scenario],
            "test": " ".join(analysis["steps"]) + " " + {
                "profile": "Expect status 400 for missing input and preserve valid names.",
                "checkout": "Expect status 200 on retry, one order and distinct keys unaffected.",
                "webhook": "Expect one record per event ID, with distinct events preserved."}[scenario],
            "patch": patch}
