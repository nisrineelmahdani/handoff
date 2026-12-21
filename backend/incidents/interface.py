"""Data-only issue desk view. User input is always text, never HTML or executable code."""

import json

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
            button("Saved drafts", "library-toggle", aria_expanded=app.library.visible, aria_controls="workspace-saved-drafts"),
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
    return box(save_control(app, True),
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
        repository_controls(app) if app.context == "github" else None,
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
        box(library_view(app) if app.library.visible else None, id="workspace-saved-drafts", hidden=not app.library.visible),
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
                               selected=app.library.selected, revision=app.source.revision, version=app.version, token=(app.pending or {}).get("id")))
    return dispatch


def repository_controls(app):
    repo = app.repository
    locked = bool(app.task or not app.online)
    account = repo.account
    if not account:
        main = box(element("a", "Sign in with GitHub (new tab)", css="button", href="/api/github/auth?start=1",
                           target="_blank", rel="noopener noreferrer"),
                   button("Check GitHub access", "repo-status", disabled=locked), css="actions")
    else:
        matches = []
        if repo.index:
            matches = [button(path, "repo-path", path, disabled=locked) for path in repo.index["matches"]]
            if not matches:
                matches.append(element("p", "No matching source paths. Enter one manually."))
        main = box(element("p", "Signed in as ", element("strong", account["login"]), " for ",
                           element("strong", account["repository"]), "."),
            box(*field("Base branch", "github-base", "repo-base", repo.base, disabled=locked),
                button("Match stack frames locally against GitHub paths", "repo-paths",
                       disabled=locked or not repo.base.strip()), *matches,
                *field("File path", "github-file", "repo-path", repo.path, placeholder="src/checkout.ts", disabled=locked),
                *field("GitHub issue URL (optional)", "github-issue", "repo-issue", repo.issue,
                       type="url", disabled=locked), css="field"),
            box(button("Fetch GitHub file", "repo-fetch", disabled=locked or not repo.base.strip() or not repo.path.strip()),
                button("Clear fetched file", "repo-clear", disabled=locked) if app.github else None, css="actions"),
            css="flow compact")
    source = app.github
    notice = None
    if source:
        notice = element("p", "Using ", element("code", source["path"]), " from ", element("strong", source["repository"]),
                         " on ", element("code", source["base"]), " at ", element("code", source["sha"][:8]),
                         ". Choose Suggest a fix to review it before sending.", role="status")
    review = None
    if repo.review:
        data = repo.review["details"]
        review = element("dialog", box(heading("Review draft pull request", "github-pr-heading", "h3"),
                                        css="panel-header"),
            box(element("p", element("strong", data["repository"]), " · base ", element("code", data["base"])),
                element("p", "Base commit ", element("code", data["sha"])), element("strong", data["title"]),
                element("h4", "PR description"), element("pre", data["description"], css="source-preview", tabIndex=0),
                element("h4", "Exact patch"), element("pre", data["diff"], css="source-preview", tabIndex=0),
                message(repo.error, "alert"), css="panel-body flow github-pr-content", tabIndex=0),
            box(button("Cancel", "repo-cancel", autoFocus=True, disabled=bool(app.task)),
                button("Opening draft PR…" if app.task else "Open draft PR", "repo-open", css="primary", disabled=locked),
                css="actions review-footer"),
            css="cloud-review github-pr-dialog", aria_labelledby="github-pr-heading", cancel="repo-cancel")
    rows = []
    for index, row in enumerate(repo.panel):
        body = element("pre", row["body"], css="source-preview") if row.get("body") else None
        if row.get("details"):
            body = element("details", element("summary", row["details"]), body)
        correction = row.get("request", {}).get("action") == "correction"
        rows.append(box(element("p", row["text"], style=dict(whiteSpace="pre-wrap", overflowWrap="anywhere"))
                        if row.get("text") else None,
                        element("h4", row["title"]) if row.get("title") else None, body,
                        button(row["label"], "repo-decision", index, disabled=locked or (correction and not source))
                        if row.get("request") else None))
    checks = element("details", element("summary", "Verify Fix and Greptile review"),
        box(*field("Pull request number", "pr-number", "repo-number", repo.number, type="number", min=1, disabled=locked),
            button("Refresh review and evidence", "repo-inspect", disabled=locked or not repo.number), css="field"),
        box(*rows, css="flow compact"))
    return box(box(main, notice,
                   button("Review draft PR", "repo-review", id="review-pr", disabled=locked) if repo.candidate(app) else None,
                   checks if account else None, message("Working with GitHub…") if app.task == "repository" else None,
                   message(repo.error, "alert") if not review else None,
                   element("a", "View draft pull request on GitHub", id="pr-result", href=repo.url, target="_blank",
                           rel="noopener noreferrer") if repo.url else None, css="flow compact"),
               review, css="github-draft flow compact")


def save_control(app, primary):
    library = app.library
    identifier = library.primary_id if primary else library.selected["id"]
    markdown = app.draft if primary else library.selected["markdown"]
    saving = identifier in library.pending
    state, saved = library.status.get(identifier, ("idle", None))
    notice = None
    if state == "saved":
        same = markdown == saved
        notice = element("p", "Draft saved." if same else "Draft saved. Newer edits are unsaved.",
                         role="status", css="save-confirmation" if same else "save-pending")
    elif state == "blocked":
        notice = message("Check sensitive content and local masking before saving. Nothing was sent.", "alert")
    elif state == "error" and app.online:
        notice = message("Could not save the draft. Check your connection and try again. Your edits are still here.", "alert")
    return box(button("Saving…" if saving else "Save draft", "library-save", "primary" if primary else "selected",
                      css="primary" if primary else None,
                      disabled=saving or not app.online or not markdown.strip() or (primary and app.outdated)),
               notice, css="action-item")


def library_view(app):
    library = app.library
    matches = library.matches
    selected = library.selected
    rows = []
    for item in matches:
        active = bool(selected and selected["id"] == item["id"])
        row = element("button", element("span", item["title"], css="saved-title"),
                      element("span", "Selected", css="selected-draft") if active else None,
                      element("timestamp", value=item["updatedAt"]) if item["updatedAt"] else None,
                      action="library-open", argument=item["id"], type="button", aria_pressed=active)
        rows.append(element("li", row, key=item["id"]))
    status = None
    if not app.online:
        status = message("Offline. Reconnect to load or save drafts.")
    elif library.failed:
        status = box(message("Could not load saved drafts. Check your connection and Firebase setup.", "alert"),
                     button("Retry", "library-retry"), css="flow compact")
    elif library.items is None:
        status = message("Loading saved drafts…")
    elif not rows:
        status = message("No drafts match that title." if library.items else "No saved drafts yet.")
    editor = None
    if selected:
        controls = box(save_control(app, False), element("export", saved=True), css="actions editor-actions")
        editor = box(element("editor", controls, saved=True, key=selected["id"]), css="saved-draft-editor")
    return element("section",
        box(heading("Saved drafts", "saved-drafts-heading"),
            element("input", type="search", aria_label="Filter drafts by title", placeholder="Filter by title",
                    value=library.query, bind="library-filter"), css="panel-header"),
        box(status, element("ul", *rows, css="draft-list", tabIndex=0, aria_label="Saved draft list") if rows else None,
            editor, css="panel-body flow"), css="panel", aria_labelledby="saved-drafts-heading")
