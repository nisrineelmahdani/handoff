"""Data-only issue desk view. User input is always text, never HTML or executable code."""

import json

from .analyst import diagnose
from .ai import valid_path, contract_id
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
        box(element("brand"), element("h1", "Handoff"), css="brand"),
        element("nav", *(button(name, "tab", name, disabled=bool(app.task), aria_current="page" if app.tab == name else None)
                         for name in ("Workspace", "Incidents", "Settings")), aria_label="Main"),
        element("span", "Local session" if app.online else "Offline", css="session" if app.online else "session offline"), css="workspace-header")


def model_step(app):
    context = app.intake or {}
    busy = bool(app.task)
    cloud = app.task == "reason" and app.pending["state"] == "cloud"
    ready = app.online and app.cloud_ready
    title = ("Loading reviewed source…" if app.task == "context" else
             "Analyzing the incident and preparing a repair…" if busy else "Review before sending")
    return element("section",
        progress(1, "Running" if busy else "Needs attention"),
        heading(title, "model-step"),
        message(context.get("notice")),
        disclosure("On-device suggestion", context["local"]["change"]) if context.get("local") else None,
        element("p", ("gemini-3.5-flash-lite · Cloud" if cloud else "Gemini Nano · On-device")
                if busy else "Firebase Gemini · gemini-3.5-flash-lite") if app.task != "context" else None,
        element("progress", value=app.progress, max=1, aria_label="Model download")
        if app.progress is not None else None,
        None if busy else box(
            element("p", "Check the exact incident data below. Cancel to remove sensitive details before sharing."),
            element("pre", context["payload"], tabIndex=0),
            message("Cloud unavailable. Check your connection and Firebase App Check." if not ready else None)),
        box(button("Approve and send", "consent-model", disabled=not ready, css="primary") if not busy else None,
            button("Continue locally", "local-only", css="primary" if not ready else "quiet") if not busy else None,
            button("Cancel", "cancel-model"), css="actions"), css="run inference")


def inputs(app):
    source = app.source
    data = source.inputs
    selector = element("select", *(element("option", s, value=s) for s in ("Local workspace", "GitHub")),
                       bind="provider", value=app.provider, aria_label="Repository")
    return element("section",
        box(element("brand"), "Handoff", css="wordmark", aria_hidden=True),
        heading("What went wrong?", "logs-stage-heading"),

        box(box(element("label", "Incident logs", htmlFor="logs"),
                element("span", "Processed in this browser", css="privacy"), css="spread"),
            element("textarea", id="logs", rows=4, spellCheck=False, placeholder="Paste logs, a stack trace or a failing request…",
                    bind="logs", value=data["logs"], disabled=app.loading),
            element("file"), css="composer"),
        box(box(element("span", "Repository"), selector, css="repo-select"),
            box(element("span", "AI mode"),
                element("select", *(element("option", name, value=name) for name in ("On-device", "Cloud", "Hybrid")),
                        bind="mode", aria_label="AI mode", value=app.mode, disabled=app.loading), css="repo-select"),
            button("Starting…" if app.loading else "Analyze incident", "preview", css="primary",
                   id="preview-redaction-action", disabled=app.loading or not data["logs"].strip()), css="spread submit"),
        element("p", {"On-device": "Gemini Nano runs in your browser. Local rules take over if unavailable.",
                      "Cloud": "Review what goes to Gemini before sending anything.",
                      "Hybrid": "Try Gemini Nano first. Cloud escalation always asks for consent."}[app.mode], css="mode-note"),
        message("Reviewed webhook fixture · Runs locally before any GitHub action." if app.demo
                else source.status),
        message("Browser demo · Analyze logs and draft reports here. QA and GitHub require the local app." if app.browser_only else ""),
        box(button("Load demo incident", "sample", "Duplicate webhook", disabled=app.loading),
            element("details", element("summary", "More options"),
                    box(*(button(label, "sample", label) for label in EXAMPLES if label != "Duplicate webhook"),
                        button("Resolution lab", "lab"), css="actions"),
                    box(*field("Reproduction notes", "notes", "notes", data["notes"], 3),
                        *field("Baseline logs", "baseline-logs", "baseline", data["baseline"], 3), css="field")),
            css="extras"),
        element("details", element("summary", "Repository access"), repository_controls(app)) if app.provider == "GitHub" else None, css="intake")


def disclosure(title, content):
    return element("details", element("summary", title), element("pre", content, tabIndex=0))


def patch_view(diff):
    import re
    lines = []
    for line in diff.splitlines():
        style = "meta" if line.startswith(("+++", "---", "@@")) else (
            "plus" if line.startswith("+") else "minus" if line.startswith("-") else "")
        tokens = re.split(r"\b(const|return|if|def|function|export|None|let|new)\b", line)
        lines.append(element("span", *(element("b", word) if i % 2 else word for i, word in enumerate(tokens)),
                             css=style))
    return element("details", element("summary", "Inspect complete patch"),
                   element("pre", *lines, css="code-diff", tabIndex=0))


STEPS = ("Incident", "Analyze", "Repair", "Verify", "Review", "Approve", "Protect")
PROGRESS = {"RECEIVED": 1, "ANALYZED": 2, "PREPARED": 3, "VERIFIED": 4, "APPROVED": 4,
            "REVIEW": 5, "PROTECT": 6, "COMPLETE": 7}


def progress(index, state, targets=None):
    def step(i, label):
        status = "Completed" if i < index else state if i == index else "Pending"
        target = (targets or {}).get(i)
        caption = element("span", element("b", str(i + 1), aria_hidden=True), label)
        item = element("a" if target else "div", caption, element("small", status),
                       href="#" + target if target else None)
        return element("li", item,
                       aria_current="step" if i == index else None, css=status.split()[0].lower())
    return element("ol", *(step(i, label) for i, label in enumerate(STEPS)), css="rail", aria_label="Incident progress")


def comparison(case, qa):
    def result(side, label):
        row = qa.get(side) or {}
        passed = row.get("pass") is True and row.get("controls") is True
        reproduced = row.get("reproduced") is True and row.get("controls") is True
        value = row.get("observed", "No result")
        if case == "webhook" and "records" in row:
            value = str(row["records"]) + (" record" if row["records"] == 1 else " records")
        elif passed:
            value = "HTTP 400" if case == "profile" else "HTTP 200"
        return box(element("small", label), element("strong", str(value)),
                   element("p", "Regression reproduced" if reproduced else "Regression test passed" if passed
                           else "Inconclusive"), css="metric " + ("good" if passed else "bad" if reproduced else ""))
    controls = all((qa.get(k) or {}).get("controls") is True for k in ("before", "after"))
    return element("section", box(heading("Regression verification", "verification"),
                                  element("span", qa["status"], css="result-" + qa["status"]), css="spread"),
                   box(result("before", "BEFORE"), result("after", "AFTER"), css="compare"),
                   element("p", ("Controls passed on both runs" if controls else "Controls unconfirmed") + "  ·  " +
                           ("Docker isolation" if qa.get("executor") == "docker" else
                            "Native execution" if qa.get("executor") == "native" else "Executor unavailable")),
                   disclosure("Test evidence and execution details", json.dumps(qa, indent=2)), css="verification")


def advisory(app):
    busy = bool(app.task or app.loading)
    if app.disclosure:
        return box(heading("Review cloud request", "cloud-advice", "h3"),
                   element("p", "Only the synthetic case and patch below will be sent to Firebase AI."),
                   element("pre", app.disclosure, tabIndex=0),
                   message("Cloud AI unavailable · Firebase App Check is not configured." if not app.cloud_ready else None),
                   box(button("Cancel", "advice", "dismiss"),
                       button("Approve and send", "advice", "cloud", css="primary", disabled=busy or not app.online or not app.cloud_ready),
                       css="actions"), css="flow")
    advice = app.advice
    return element("details", element("summary", "AI second opinion"),
        element("p", "Advisory only. A model cannot change the verified patch or approve it."),
        box(button("Analyze on device", "advice", "device", disabled=busy),
            button("Review cloud request", "advice", "preview", disabled=busy or not app.online), css="actions"),
        message("Requesting model response…" if app.task=="advisory" else app.advice_status),
        *(element("p", element("strong", label + " · "), advice[key]) for label,key in
          (("Analyst hypothesis","hypothesis"),("Next check","verify"),("Developer suggestion","change"),
           ("Regression idea","test")) if advice))


def linked_panel(app):
    run, preview = app.run, app.remote_preview
    link = run.get("remote")
    locked = bool(app.task or app.loading or app.run_error or not app.online)
    if preview:
        return box(heading("Review GitHub draft", "github-plan"),
                   element("p", preview["repository"] + " · " + preview["base"] + " · " + preview["sha"][:10]),
                   element("pre", preview["description"]), patch_view(preview["diff"]),
                   box(button("Cancel", "discard-preview", disabled=bool(app.task)),
                       button("Approve and create draft PR", "remote", "open", css="primary", disabled=locked),
                       css="actions"), css="flow")
    if not link:
        return element("details", element("summary", "Review with GitHub"),
                       element("p", "Match an open PR against this exact repair and test. Linking makes no GitHub changes."),
                       box(element("label", "Existing PR", htmlFor="link-pr"),
                           element("input", id="link-pr", bind="link-number", value=app.link_number,
                                   inputMode="numeric", placeholder="Number", disabled=locked),
                           button("Link and inspect", "remote", "attach", disabled=locked or not app.link_number,
                                  css="primary" if app.link_number else "quiet"), css="bind-pr"),
                       box(element("a", "Sign in with GitHub", href="/api/github/auth?start=1", target="_blank",
                               rel="noopener noreferrer"),
                           button("Prepare GitHub draft", "remote", "review", disabled=locked), css="actions"),
                       open=app.provider=="GitHub")
    rows, actions, findings_rows = [], [], []
    fresh = bool(app.remote_panel)
    for i, row in enumerate(app.remote_panel):
        if row.get("body"):
            (findings_rows if row.get("finding") else rows).append(disclosure(row.get("title") or row.get("details") or "Details", row["body"]))
        if row.get("text") and not row["text"].startswith(("Base ", "Verification · ", "Greptile · ")):
            rows.append(element("p", row["text"]))
        kind = row.get("request", {}).get("action")
        if kind in ("approve-final","dispatch") and not link.get("decision"):
            if kind == "dispatch" and link.get("verification") == "verified":
                continue
            actions.append(button(row["label"], "remote", i, disabled=locked, css="primary"))
    head = link.get("head", "")
    reviewed = (head and link.get("reviewedHead")==head and link.get("review")=="reviewed")
    score = str(link["score"]) + "/5" if reviewed else link.get("review") or "Pending"
    if not reviewed and link.get("check"):
        score = f"{score} · check {link['check']}"
    findings = link.get("pending")
    verification = link.get("verification") or "Pending"
    artifact = None
    if link.get("run"):
        url = link["url"].split("/pull/")[0] + "/actions/runs/" + str(link["run"])
        artifact = element("a", "Actions run #" + str(link["run"]), href=url, target="_blank", rel="noopener noreferrer")
    gate = link.get("gate") or {}
    protection = None
    if gate.get("run"):
        gate_url = link["url"].split("/pull/")[0] + "/actions/runs/" + str(gate["run"])
        protection = element("p", "Default branch regression check · ",
                             element("a", gate["branch"] + " " + gate["sha"][:8] + " · " + gate["status"],
                                     href=gate_url, target="_blank", rel="noopener noreferrer"))
    return element("section", box(heading("GitHub evidence" if fresh else "Last recorded GitHub evidence", "outcome", "h3"),
                           element("a", "PR #" + str(link["number"]) + " ↗", href=link["url"], target="_blank",
                                   rel="noopener noreferrer"), css="spread"),
                   element("p", "Revision ", element("code", head[:12] or "awaiting inspection"),
                           " · Read-only access" if link.get("readOnly") else ""),
                   box(element("p", "Verify Fix ", element("strong", verification)),artifact, css="spread"),
                   element("p", "Greptile ", element("strong", score),
                           f" · {findings} unresolved" if findings is not None else ""),
                   *findings_rows, message(link.get("reason")),
                   message("Review findings need another iteration." if findings else None),
                   message("Refresh before relying on these results." if not fresh else None),

                   element("a", "Sign in for approval options", href="/api/github/auth?start=1", target="_blank",
                           rel="noopener noreferrer") if link.get("readOnly") else None,
                   element("p", "Local approval recorded. Merge remains manual.") if link.get("decision") else None,
                   element("details", element("summary", "Review packet and test details"), *rows) if rows else None,
                   box(protection, id="protection", tabIndex=-1),
                   element("p", "Test committed and executed on this PR. Approval and merge remain separate. Enforcement unconfirmed."
                           if verification=="verified" else "Local QA passed. Remote protection unconfirmed."),
                   box(*actions, button("Refresh GitHub evidence", "remote", "inspect", disabled=locked),css="actions", id="approval", tabIndex=-1),
                   css="external")


def flow(app):
    r = app.run
    state, case = r["state"], r["scenario"]
    index = PROGRESS.get(state, 0)
    if state == "LINKED":
        remote = r["remote"]
        index = (3 if remote.get("verification") not in ("verified",None) else 4 if not app.remote_panel else 6 if remote.get("decision") else 5 if remote.get("review") == "reviewed"
                 and not remote.get("pending") and remote.get("verification") == "verified" else 4)
    elif state not in PROGRESS:
        index = 1 if not r["analysis"] else 2 if not r["proposal"] else 3 if not r["review"] else 5
    if r["active"]:
        status = "Running" if r["running"] else "Pending"
    else:
        status = "Failed" if state == "FAILED" else "Needs attention"
    if state=="LINKED" and (app.task=="linked" or r["remote"].get("verification")=="in_progress"):
        status = "Running"
    if app.run_error:
        status = "Needs attention"
    analysis, proposal, qa = r["analysis"], r["proposal"], r["verification"]
    service, observation, explanation = {
        "webhook": ("Webhook handler", "One event was delivered twice and created two records.",
                    "Reuse the existing record when an event ID is delivered again."),
        "checkout": ("Checkout", "A retry returned a conflict after a timeout.",
                     "Return the persisted order when the checkout key is reused."),
        "profile": ("Profile handler", "A missing profile triggered an attribute error.",
                    "Validate the profile before reading its display name.")
    }[case]
    # Navigation only exposes rendered evidence. It never sends a workflow event.
    targets = {0: "run-title"}
    sections = [box(element("span", ("LINKED CASE   /   " if state=="LINKED" else "LOCAL DEMO   /   ") + r["id"][:8] + "   /   Attempt " + str(r["attempt"]), css="kicker"),
                    button("Back to workspace", "back", disabled=bool(app.task)), css="spread"),
                heading(r["title"], "run-title"),
                element("p", "GitHub PR linked" if state=="LINKED" else r["stage"], role="status", css="state")]
    insight = app.insight or {}
    if insight.get("notice"):
        sections.append(message(insight["notice"]))
    model = insight.get("origin")
    if analysis:
        targets[1] = "analysis"
        sections.append(element("section", box(heading("Incident analysis", "analysis", "h3"),
                        element("span", service + "  ·  " + analysis["severity"] + " severity", css="severity"), css="spread"),
                        element("p", observation),
                        element("p", "AI hypothesis · " + insight["hypothesis"] if model else
                                "Likely cause · " + (analysis["hypothesis"] or "Unknown")),
                        element("small", model or "Deterministic analysis", css="muted"),
                        disclosure("Next check", insight["verify"]) if model else None,
                        disclosure("Evidence and redacted logs", r["report"])))
    if proposal:
        targets[2] = "repair"
        matched = bool(model and insight.get("accepted") and
                       contract_id(proposal["patch"]) == insight.get("contract"))
        sections.append(element("section", box(heading("Proposed repair", "repair", "h3"),
                                element("span", model or "Deterministic", css="muted"), css="spread"),
                                element("p", insight["change"] if model else explanation),
                                box(element("p", "AI suggestion · unverified"),
                                    disclosure("Inspect AI patch", insight["patch"]) if insight.get("patch") else
                                    element("p", "No usable code change was returned."),
                                    element("h4", "Deterministic repair for QA"),
                                    element("p", "Only the reviewed repair below enters regression testing."),
                                    element("p", explanation)) if model and not matched else None,
                                disclosure("AI test idea · unverified", insight["test"]) if model else None,
                                element("code", proposal["path"]),
                                patch_view(proposal["diff"]), disclosure(proposal["testPath"], proposal["test"])))
    if r["active"]:
        next_step = {"RECEIVED": "Analyzing the local fixture", "ANALYZED": "Preparing the repair and test",
                     "PREPARED": "Testing the original and repaired handlers",
                     "APPROVED": "Processing simulated review", "PROTECT": "Replaying the regression gate"}
        sections.append(message(next_step[state] if r["running"] else "Queued · Waiting for the local worker"))
    if r["stale"]:
        sections.append(message("Stale evidence. Retry before relying on results.", "alert"))
    elif qa:
        targets[3] = "verification"
        sections.append(comparison(case, qa))
    if r["review"] and not r["stale"]:
        targets[4] = "fixture-review"
        review = r["review"]
        sections.append(element("section", heading("Simulated Greptile review", "fixture-review", "h3"),
                        element("p", f"Fixture score {review['score']}/5 · {review['pending']} unresolved · No live review"),
                        *(disclosure(f["path"], f["body"]) for f in review["findings"]), id="outcome" if state=="REVIEW" else None))
    if state == "COMPLETE":
        targets[6] = "outcome"
        sections.append(element("section", element("h3", "Fixed in the local fixture"),
            element("p", "Patch verified · Regression test created and executed · Reintroduced defect rejected"),
            element("p", "No pull request or test commit created. Remote enforcement unconfirmed."),
            disclosure("CI evidence · protected and deliberately regressed copies", json.dumps(r["protection"], indent=2)),
            css="resolution", id="outcome"))
    sections.extend([disclosure("Scope and attempt history", r["risk"] + "\n\n" + "\n".join(e["at"][:19] + " UTC · " + e["reason"] for e in r["history"]))])
    if r.get("attempts"):
        sections.append(disclosure("Previous attempts · historical only", json.dumps(r["attempts"], indent=2)))
    if state == "VERIFIED" and not app.remote_preview:
        sections.append(advisory(app))
    if state in ("VERIFIED", "LINKED") and not app.disclosure:
        panel = linked_panel(app)
        panel["props"].update(id="github-review", tabIndex=-1)
        targets[4] = "github-review"
        if state == "LINKED" and index >= 5:
            targets[5] = "approval"
            if index == 6:
                targets[6] = "protection"
        sections.append(panel)
        if app.task == "linked":
            sections.append(message("Checking GitHub…"))
    if r.get("contract"):
        sections.append(disclosure("Requested patch SHA-256", r["contract"]))
    if r["controls"] and not app.remote_preview and not app.disclosure:
        if state == "REVIEW":
            targets[5] = "decisions"
        sections.append(box(element("span", "Local simulation only · No GitHub writes" if (state == "VERIFIED" and app.provider != "GitHub") or state == "REVIEW" else
                                    "", css="muted"),
                        *(button(name, "decide", action, css="primary" if action.startswith("approve") or action=="retry"
                                 else "quiet", disabled=app.loading or bool(app.run_error or app.task)) for action,name in r["controls"]
                          if action != "approve-draft" or app.provider != "GitHub"),
                        css="decisions", id="decisions", tabIndex=-1))
    return element("article", progress(index, status, targets), *sections, css="run" + (" resolved" if state == "COMPLETE" else ""))


def alternate(app):
    if app.tab == "Settings":
        return box(heading("Settings", "settings"),
            element("p", "Raw logs stay in this tab. Only reviewed text can be shared. Unsaved edits clear on reload."),
            element("p", "Device API detected · Model availability checked on use" if app.device else "On-device API unavailable"),
            element("p", "Only reviewed fixtures can run. Local execution details appear with each result."),
            button("Resolution lab", "lab"), element("diagnostics") if app.development else None, css="preferences flow")
    return box(heading("Incidents", "incidents"), message("Loading…" if app.loading else None),
               *(button(f"{case.title()} · {state} · {identifier[:8]}", "resume", identifier)
                 for identifier,state,case in app.recent),
               message("No recent local runs." if not app.loading and not app.recent else None),
               button("Saved drafts", "library-toggle"), css="preferences flow")


def stage_card(key, title, subtitle, icon, *children):
    identifier = key + "-stage-heading"
    return element("section",
        box(element("span", icon, aria_hidden=True, css="stage-icon" + (" amber" if key == "mask" else "")),
            box(heading(title, identifier), element("p", subtitle)), css="stage-heading"),
        box(*children, css="panel-body flow stage-body"),
        css="panel stage-card", aria_labelledby=identifier, key=key)


def masking(source):
    preview = source.preview
    comparison = None
    if preview["baselineRange"]:
        comparison = element("section", element("h3", "Baseline vs. failing logs", id="comparison-heading"),
            element("comparison", comparison=source.comparison),
            element("label", element("input", type="checkbox", checked=source.include, bind="comparison"),
                    " Include comparison in local draft", css="comparison-option"),
            css="flow baseline-comparison", aria_labelledby="comparison-heading")
    analysis = diagnose(source.logs)
    summary = analysis["confirmed"]
    return stage_card("mask", "Review & mask", "Check what will go into your draft.", "▧",
        box(element("h3", analysis["category"].title() + " · " + analysis["severity"] + " severity"),
            element("p", "Observed · " + (summary[0]["message"][:250] if summary else "No confirmed error signal")),
            element("p", "Service · " + (", ".join(analysis["components"][:3]) or "Unknown")),
            element("p", "Hypothesis · " + (analysis["hypothesis"] or "More evidence needed.")), css="flow compact"),
        disclosure("Local evidence and provisional diagnosis", source.analysis),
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
                element("p", "Start with masked evidence. Include source for a proposed patch.", css="muted")),
            element("details", element("summary", "Add source code"),
                    box(*field("File path", "model-path", "path", app.path, type="text", maxLength=240),
                        *field("Relevant source", "model-excerpt", "excerpt", app.excerpt, 6, maxLength=24000),
                        css="field")) if app.provider == "Local workspace" else
            message("Using " + app.github["path"] if app.github else "No repository file selected."),
            box(button("Analyze · " + app.mode, "analyze-masked", disabled=bool(app.task), css="primary"),
                button("Generate draft locally", "generate", disabled=bool(app.task)),
                button("Write manually", "manual", css="text-action"), css="actions"), css="draft-start flow")
    return box(element("editor", editor_actions(app), evidenceIndex=app.source.evidence),
               css="report-reveal" if app.origin.startswith("Generated on-device") else None)


def proposal(app):
    fix = app.repair
    if not fix:
        return None
    fields = [("verify", "What to verify"), ("change", "Suggested change"), ("test", "Regression test")]
    if fix.get("hypothesis"):
        fields.insert(0, ("AI hypothesis", "hypothesis"))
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
        button("Propose with on-device AI", "device", css="primary" if app.mode != "Cloud" else None,
               disabled=busy or not valid or not selected["path"]) if with_code else None,
        button("Review fix request", "fix", css="primary" if app.mode == "Cloud" else None, id="fix-trigger", aria_haspopup="dialog",
               disabled=busy or not app.online or (with_code and not valid)),
        proposal(app), message(app.feedback), css="flow fix-panel", aria_labelledby="suggested-fix-heading")


def draft_view(app):
    candidate = None
    if app.candidate:
        keep = "Keep local draft" if app.origin.startswith("Generated on-device") else "Keep current draft"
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
                draft_editor(app), repairs(app) if app.can_fix and app.fix_open else proposal(app) if app.repair else None, css="panel-body flow"),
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
    if app.intake or app.task == "context":
        content = model_step(app)
    elif app.tab != "Workspace":
        content = alternate(app)
    elif app.run:
        content = flow(app)
    elif app.lab:
        names = {"webhook":"duplicate webhook delivery", "profile":"missing Python profile",
                 "checkout":"checkout timeout and retry"}
        content = box(heading("Resolution lab", "lab-heading"),
                      element("p", "Reviewed fixtures only. Your logs stay in this tab."),
                      *(button("Run " + name, "start-case", key, disabled=app.loading) for key,name in names.items()
                        if "?case=" not in app.lab or "?case=" + key in app.lab),
                      button("Back to workspace", "back"), css="preferences flow")
    elif app.stage == "logs":
        content = inputs(app)
    else:
        content = box(progress(1 if app.stage == "mask" else 2 if not app.repair else 3,
                               "Running" if app.task else "Needs attention"),
                      masking(app.source) if app.stage == "mask" else draft_view(app))
    return element("main", header(app),
        message(app.error or app.run_error, "alert"),
        button("Refresh run", "resume", app.run["id"]) if app.run_error and app.run else None,
        content,
        button("Resolution lab", "lab") if app.tab == "Workspace" and not app.lab and not app.run
                and app.stage == "draft" else None,
        box(library_view(app) if app.library.visible else None, id="workspace-saved-drafts", hidden=not app.library.visible or app.tab != "Incidents"),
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
        if row.get("title") and body:
            body = element("details", element("summary", "Inspect details"), body)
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
