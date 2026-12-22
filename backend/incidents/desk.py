"""Browser-only application state transitions for repair and disclosure review."""

import re

from .ai import device_result, local_repair, suggestion, valid_path
from .editor import mask
from .engine import redact, utf16_length


def outgoing(review):
    source = review.get("source")
    payload = review["text"]
    if source:
        heading = "Source file: " + source["path"] + "\n" if source["path"] else ""
        payload += "\n\n" + heading + "Source excerpt:\n" + source["excerpt"]
    return dict(review, payload=payload)


def prepare(kind, draft, version, context, path="", excerpt="", github=None, guidance=""):
    if kind not in ("fix", "polish") or not draft.strip():
        raise ValueError("No reviewed draft")
    text = redact(draft + ("\n\n" + guidance if guidance else ""))
    review = dict(kind=kind, text=text, version=version, history=[])
    if kind == "polish" or context == "logs":
        return outgoing(review)
    if context == "github" and github:
        path, excerpt = github["path"], github["excerpt"]
        review["github"] = github
    elif context != "paste":
        raise ValueError("GitHub source unavailable")
    path = path.strip()
    if (path and not valid_path(path)) or not excerpt.strip():
        raise ValueError("Check the selected source")
    review["source"] = dict(path=path, excerpt=redact(excerpt))
    return outgoing(review)


def edit_review(review, start=None, end=None, all_matches=False, undo=False):
    """Allow changes only in the excerpt, leaving the reviewed report immutable."""
    source = review["source"]
    excerpt = source["excerpt"]
    history = list(review["history"])
    if undo:
        if not history:
            raise ValueError("Nothing to undo")
        updated = history.pop()
    else:
        offset = utf16_length(review["payload"]) - utf16_length(excerpt)
        preview = dict(text=excerpt, logsStart=0, logsEnd=utf16_length(excerpt),
                       maskCount=0, baselineRange=None, notesStart=None)
        updated = mask(preview, start-offset, end-offset, all_matches)["preview"]["text"]
        history.append(excerpt)
    return outgoing(dict(review, history=history, source=dict(source, excerpt=updated)))


def proposal(provider, report, source=None, github=None, logs="", text=""):
    """Derive PR eligibility from the same immutable response as the displayed patch."""
    if provider == "deterministic":
        result = local_repair(logs, source["path"], source["excerpt"])
    elif provider == "device":
        result = device_result(text, source)
    elif provider == "cloud":
        result = suggestion(text, source)
    else:
        raise ValueError("Unknown provider")
    return bind_candidate(result, report, source, github)


def bind_candidate(result, report, source, github):
    if not github or not result.get("patch"):
        return result
    if (source["path"] != github["path"] or not re.fullmatch("[0-9a-f]{40}", github["sha"])
            or not github["base"] or not github["repository"]):
        raise ValueError("Fetch the selected revision again")
    candidate = {key: github[key] for key in ("path", "repository", "sha", "base")}
    result["candidate"] = dict(candidate, report=redact(report), test=result["test"], patch=result["patch"])
    return result
