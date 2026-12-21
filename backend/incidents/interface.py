"""Data-only issue desk view. User input is always text, never HTML or executable code."""

import json
import re

from .ai import valid_path
from .engine import utf16_length
from .workspace import Workspace, EXAMPLES


def element(tag, *children, css=None, **props):
    if css:
        props["className"] = css
    return dict(tag=tag, props={k.replace("aria_", "aria-"): v for k, v in props.items() if v is not None},
                children=list(children))


def box(*children, css=None, **props):
    return element("div", *children, css=css, **props)


def button(title, action, value=None, **props):
    return element("button", title, action=action, argument=value, type="button", **props)


def heading(title, identifier, level="h2", **props):
    return element(level, title, id=identifier, tabIndex=-1, **props)


def message(text, role="status"):
    return element("p", text, role=role, css="muted status") if text else None


def field(label, identifier, name, value, rows=None, **props):
    return [element("label", label, htmlFor=identifier),
            element("textarea" if rows else "input", id=identifier, bind=name,
                    value=value, rows=rows, **props)]


def header(app):
    return element("header",
        box(box(element("brand"), element("h1", "Handoff"), css="brand"),
            element("p", element("strong", "The Issue Desk"), " ",
                    element("span", "From raw logs to a shareable issue."), css="tagline"), css="brand-block"),
        box(button("Resolution lab", "lab", aria_expanded=bool(app.lab)),
            element("span", "#BuildHybridAI", css="demo-tag"),
            None if app.online else element("span", "Offline", css="offline-label", role="status"),
            button("Saved drafts", "toggle-saved", aria_expanded=app.saved_open, aria_controls="workspace-saved-drafts"),
            css="header-tools"), css="workspace-header")


def navigation(app):
    stages = [("logs", "Add logs", True), ("mask", "Review & mask", bool(app.source.preview)),
              ("draft", "Draft report", app.source.accepted)]
    current = next(i for i, item in enumerate(stages) if item[0] == app.stage)
    items = []
    for i, (key, title, enabled) in enumerate(stages):
        badge = element("span", "✓" if i < current else str(i+1), css="step-number", aria_hidden=True)
        items.append(element("li", element("button", badge, title, action="navigate", argument=key,
                                           disabled=not enabled or current == i, type="button"),
                             aria_current="step" if i == current else None))
    return element("nav", element("ol", *items), css="workflow", aria_label="Report workflow")


def stage_card(key, title, subtitle, icon, *children):
    identifier = key + "-stage-heading"
    return element("section",
        box(element("span", icon, aria_hidden=True, css="stage-icon" + (" amber" if key == "mask" else "")),
            box(heading(title, identifier), element("p", subtitle)), css="stage-heading"),
        box(*children, css="panel-body flow stage-body"),
        css="panel stage-card", aria_labelledby=identifier, key=key)


def inputs(source):
    data = source.inputs
    examples = element("details", element("summary", "Try an example", css="text-action"),
                       box(*(button(label, "sample", label) for label in EXAMPLES), css="disclosure-options"),
                       css="disclosure example-menu")
    return stage_card("logs", "Add logs", "Turn a failing run into a clear issue report.", "›_",
        box(element("label", "Developer logs", htmlFor="logs"), examples, css="input-heading"),
        element("textarea", id="logs", css="log-input", rows=8, placeholder="Paste request logs here…",
                bind="logs", value=data["logs"]),
        element("file"),
        element("details", element("summary", "Add context"),
                box(*field("Reproduction notes", "notes", "notes", data["notes"], 3,
                           placeholder="Enter one action per line."),
                    *field("Baseline logs", "baseline-logs", "baseline", data["baseline"], 3,
                           placeholder="Paste logs from a working run."), css="field"), css="context-panel"),
        box(message(source.status), button("Preview redaction →", "preview", css="primary",
            id="preview-redaction-action", disabled=not data["logs"].strip()), css="stage-footer"))


def masking(source):
    preview = source.preview
    comparison = None
    if preview["baselineRange"]:
        comparison = element("section", element("h3", "Baseline vs. failing logs", id="comparison-heading"),
            element("comparison", comparison=source.comparison),
            element("label", element("input", type="checkbox", checked=source.include, bind="comparison"),
                    " Include comparison in local draft", css="comparison-option"),
            css="flow baseline-comparison", aria_labelledby="comparison-heading")
    return stage_card("mask", "Review & mask", "Check what will go into your draft.", "▧",
        element("section",
            box(element("h3", element("label", "Redaction preview", htmlFor="redaction-preview"), id="preview-heading"),
                element("span", f"Manual masks: {preview['maskCount']}", css="mask-count"), css="preview-heading"),
            element("p", "Select sensitive text to mask it here or across all exact matches.",
                    id="mask-help", css="muted"),
            element("transcript", text=preview["text"], lines=source.highlights, revision=source.revision),
            box(button("Mask selection", "mask", selection="redaction-preview"),
                button("Mask all matches", "mask-all", selection="redaction-preview"),
                button("Undo", "undo") if len(source.history) > 1 else None, css="actions"),
            message(source.status), comparison, css="flow compact", aria_labelledby="preview-heading"),
        box(button("← Back to logs", "navigate", "logs", css="text-action"),
            button("Done masking →", "accept-masks", css="primary"), css="stage-footer"))


def source_summary(source):
    count = source.preview["maskCount"]
    label = f"{source.logs.count(chr(10))+1} log lines · {count} manual " + ("mask" if count == 1 else "masks")
    return element("aside", box(heading("Redacted source", "source-summary-heading"),
        button(f"Check {source.scenario} reference regression", "reference") if source.scenario else None,
        element("details", element("summary", "Local incident analysis"),
                element("pre", source.analysis, css="source-preview")),
        element("p", "✓ Masks reviewed", css="source-label"), element("p", label, css="muted"),
        element("details", element("summary", "View redacted transcript"),
                element("pre", source.preview["text"], tabIndex=0, css="source-preview")),
        button("← Back to masking", "navigate", "mask", css="text-action"),
        css="panel-body flow compact"), css="panel source-summary", aria_labelledby="source-summary-heading")


def editor_actions(app):
    locked = bool(app.task)
    more = element("details", element("summary", "More actions", css="button"),
        box(button("Polish in cloud", "polish", id="cloud-trigger", aria_haspopup="dialog",
                   disabled=locked or not app.online or app.outdated or not app.draft.strip()),
            button("Suggest a fix", "show-fix", disabled=locked or not app.can_fix),
            button("Regenerate locally", "generate", disabled=locked), css="disclosure-options"),
        css="disclosure more-actions")
    return box(element("save", reviewRequired=app.outdated, revision=app.source.revision),
               element("export"), more, css="actions editor-actions")


def draft_editor(app):
    if app.draft is None:
        art = [element("span", css="desk-" + icon) for icon in ("log-lines", "arrow", "issue-page")]
        return box(box(*art, css="desk-illustration", aria_hidden=True),
            box(element("h3", "Make an issue from your logs"),
                element("p", "Generate a draft on this device, then edit it before sharing.", css="muted")),
            box(button("Generate draft locally", "generate", disabled=bool(app.task), css="primary"),
                button("Write manually", "manual", css="text-action"), css="actions"), css="draft-start flow")
    return box(element("editor", editor_actions(app), evidenceIndex=app.source.evidence),
               css="report-reveal" if app.origin == "Generated on-device" else None)


def proposal(app):
    fix = app.repair
    if not fix:
        return None
    fields = [("verify", "What to verify"), ("change", "Suggested change"), ("test", "Regression test")]
    changes = [box(element("dt", label), element("dd", fix[key])) for key, label in fields]
    patch = fix.get("patch")
    verification = None
    if patch and app.contracts is not None:
        verification = (button("Verify this exact patch locally", "verify") if app.contract else
                        element("p", "No matching local QA contract available. This proposal remains unverified."))
    return element("section",
        heading(fix["origin"] + " · review required", "fix-result-heading", "h4"),
        element("dl", *changes, css="flow compact"),
        element("p", fix["needed"], css="fix-needed") if fix.get("needed") else None,
        verification,
        heading("Suggested patch against the reviewed excerpt", "fix-patch-heading", "h4") if patch else None,
        element("pre", patch, tabIndex=0, css="source-preview", aria_labelledby="fix-patch-heading") if patch else None,
        box(button("Add to report", "append"), button("Copy patch", "copy", patch) if patch else None,
            css="actions"), css="flow compact", aria_labelledby="fix-result-heading")


def repairs(app):
    busy = bool(app.task)
    contexts = [("logs", "Logs only"), ("paste", "Paste a code excerpt"), ("github", "GitHub file")]
    options = [element("label", element("input", type="radio", name="fix-context", bind="context", value=key,
                                      checked=key == app.context, disabled=busy), " " + label)
               for key, label in contexts]
    selected = app.code
    valid = bool(selected and selected["excerpt"].strip())
    invalid = bool(app.path.strip() and not valid_path(app.path.strip()))
    paste = None
    if app.context == "paste":
        paste = box(*field("Repository-relative file path", "fix-path", "path", app.path, type="text",
                           maxLength=240, disabled=busy, aria_invalid=invalid),
            message("Enter a repository-relative path such as src/checkout.ts.", "alert") if invalid else None,
            *field("Source excerpt", "fix-excerpt", "excerpt", app.excerpt, 5, disabled=busy), css="field")
        valid = valid and not invalid
    with_code = app.context != "logs"
    return element("section", heading("Suggest a fix", "suggested-fix-heading", "h3"),
        element("fieldset", element("legend", "Code context"), *options, css="flow compact fix-context"),
        box(element("github", logs=app.source.logs, candidate=(app.repair or {}).get("candidate"),
                    source=app.github, busy=busy or not app.online), hidden=app.context != "github"),
        paste,
        button("Identify affected functions", "inspect", disabled=busy or not valid) if with_code else None,
        element("pre", app.inspection, css="source-preview") if app.inspection else None,
        button("Check for a local repair", "deterministic", disabled=busy) if with_code else None,
        button("Propose with on-device AI", "device",
               disabled=busy or not valid or not selected["path"]) if with_code else None,
        button("Review fix request", "fix", id="fix-trigger", aria_haspopup="dialog",
               disabled=busy or not app.online or (with_code and not valid)),
        proposal(app), message(app.feedback), css="flow fix-panel", aria_labelledby="suggested-fix-heading")


def draft_view(app):
    candidate = None
    if app.candidate:
        keep = "Keep local draft" if app.origin == "Generated on-device" else "Keep current draft"
        candidate = element("section", heading("Cloud suggested edits", "candidate-heading", "h3", css="cloud-heading"),
            box(button(keep, "keep"), button("Accept polished draft", "accept", css="primary"),
                css="actions review-footer"),
            element("changes", changes=app.candidate["changes"]), css="flow cloud-candidate cloud-review",
            aria_labelledby="candidate-heading")
    warning = None
    if app.outdated:
        warning = box(element("strong", "Draft needs review"),
            element("p", "Your edits are intact. Compare the draft with the updated source and remove sensitive "
                         "or outdated details before continuing."),
            box(button("Mark draft reviewed", "reviewed"), button("Regenerate locally", "generate",
                disabled=bool(app.task)), css="actions"), css="outdated-notice flow compact", role="status")
    status = {"draft": "Generating an issue draft on this device…", "device-fix": "Preparing on-device proposal…",
              "fix": "Preparing fix guidance in the cloud…", "polish": "Polishing the approved draft in the cloud…"}
    return box(source_summary(app.source),
        element("section", box(heading("Draft report", "draft-stage-heading"),
            element("span", app.origin, css="source-label", role="status") if app.origin else None, css="panel-header"),
            box(candidate, warning, message(status.get(app.task)),
                element("progress", value=app.progress, max=1, aria_label="Model download")
                if app.progress is not None else None,
                draft_editor(app), repairs(app) if app.can_fix and app.fix_open else None, css="panel-body flow"),
            css="panel issue-panel", aria_labelledby="draft-stage-heading"), css="workspace-grid draft-workspace",
        key="draft")


def confirmation(review, online):
    source = review.get("source")
    payload = review["payload"]
    controls = []
    if source:
        content = element("textarea", value=payload, readOnly=True, rows=12, id="cloud-excerpt",
                          css="source-preview fix-review-field", aria_labelledby="outgoing-markdown")
        boundary = utf16_length(payload) - utf16_length(source["excerpt"])
        controls = [button("Mask excerpt selection", "edit-review", selection="cloud-excerpt", boundary=boundary),
                    button("Mask all excerpt matches", "edit-review", dict(all_matches=True),
                           selection="cloud-excerpt", boundary=boundary),
                    button("Undo excerpt mask", "edit-review", dict(undo=True), disabled=not review["history"])]
    else:
        content = element("pre", payload, css="source-preview", tabIndex=0, aria_labelledby="outgoing-markdown")
    return element("dialog",
        box(heading("Review Markdown before sending", "cloud-review-heading"), css="panel-header"),
        box(element("p", "To: Gemini in the cloud", id="cloud-review-description", css="cloud-heading"),
            element("h3", "What will be sent", id="outgoing-markdown"), content, css="panel-body flow review-content"),
        box(*controls, button("Cancel", "dismiss", autoFocus=True),
            button("Send to cloud", "send", disabled=not online, css="primary"), css="actions review-footer"),
        css="cloud-review", aria_labelledby="cloud-review-heading", aria_describedby="cloud-review-description")


def view(app):
    page = {"logs": inputs, "mask": masking}.get(app.stage)
    return element("main", header(app),
        element("section", element("p", "Reference fixtures only · your logs and patches stay in the desk. "
                "GitHub and Greptile are simulated here."),
                element("iframe", title="Resolution lab", src=app.lab, key=app.lab, referrerPolicy="no-referrer",
                        style=dict(width="100%", height="65vh", border="1px solid #e1ddd5", borderRadius=14)),
                css="flow compact", aria_label="Local verification") if app.lab else None,
        navigation(app), message(app.error, "alert"),
        page(app.source) if page else draft_view(app),
        box(element("saved", refreshVersion=app.saved_version), id="workspace-saved-drafts", hidden=not app.saved_open),
        element("diagnostics") if app.development else None,
        confirmation(app.review, app.online) if app.review else None, css="workspace")


def session():
    """Keep sensitive state inside the worker and return only the active view and effects."""
    app = Workspace()

    def dispatch(message):
        event = json.loads(message)
        try:
            app.handle(event["action"], event.get("value"))
        except (ValueError, KeyError, TypeError, RecursionError):
            app.cancel_task()
            app.effects.clear()
            app.review = None
            app.error = "Could not process this selection or response. Check the source and try again."
        return json.dumps(dict(tree=view(app), effects=app.effects, draft=app.draft, report=app.report,
                               revision=app.source.revision, version=app.version, token=(app.pending or {}).get("id")))
    return dispatch
