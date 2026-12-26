"""One incident desk per browser worker. No I/O, credentials or implicit model calls."""

import json
from dataclasses import dataclass, field

from . import ai, desk, editor, engine
from .analyst import diagnose, render
from .inspection import inspect_source
from .repository import Repository
from .library import Library

WEBHOOK = 'Webhook delivery received event_id=evt_1 delivery_id=delivery_1\nWebhook record created event_id=evt_1 delivery_id=delivery_1 record_id=record_1\nWebhook delivery received event_id=evt_1 delivery_id=delivery_2\nWebhook record created event_id=evt_1 delivery_id=delivery_2 record_id=record_2\n'

EXAMPLES = {
    "Duplicate webhook": (WEBHOOK, ""),
    "Checkout": ("POST /api/checkout → 504\nPOST /api/checkout → 409 ORDER_ALREADY_EXISTS\n"
                 "Host: payments.internal.example\nAuthorization: Bearer demo_fake_token_123\n"
                 "Customer ID: demo_customer_8427", "Clicked Pay\nWaited for the timeout\nClicked Pay again"),
    "CSV import": ("POST /api/imports/csv → 422\n"
                   "CSV import failed at row 17: INVALID_DATE (Expected YYYY-MM-DD)\n"
                   "Email: demo.import@example.test", ""),
}

MANUAL = """# Issue title

## Observed behavior

## Reproduction steps

## Expected behavior

## Open questions
"""


def portion(text, start, end=None):
    """Read an interval measured in browser UTF-16 code units."""
    return text.encode("utf-16-le")[2*start:None if end is None else 2*end].decode("utf-16-le")


@dataclass
class Transcript:
    inputs: dict = field(default_factory=lambda: dict(logs="", baseline="", notes=""))
    history: list = field(default_factory=list)
    highlights: list = field(default_factory=list)
    revision: int = 0
    accepted: bool = False
    include: bool = False
    status: str = ""
    logs: str = ""
    notes: str = ""
    baseline: str | None = None
    analysis: str = ""
    scenario: str | None = None
    evidence: dict = field(default_factory=dict)
    comparison: dict | None = None

    @property
    def preview(self):
        return self.history[-1] if self.history else None

    def replace(self, values, message):
        self.inputs.update(values)
        self.revision += 1
        self.history.clear()
        self.highlights.clear()
        self.include = self.accepted = False
        self.logs = self.notes = self.analysis = ""
        self.baseline = self.scenario = self.comparison = None
        self.evidence = {}
        self.status = message

    def analyze(self):
        preview = self.preview
        text = preview["text"]
        self.logs = portion(text, preview["logsStart"], preview["logsEnd"])
        notes = preview["notesStart"]
        self.notes = portion(text, notes).strip() if notes is not None else ""
        bounds = preview["baselineRange"]
        self.baseline = portion(text, **bounds) if bounds else None
        diagnosis = diagnose(self.logs, self.baseline)
        self.analysis = render(diagnosis)
        self.scenario = diagnosis["scenario"]
        self.comparison = diagnosis["comparison"]
        self.evidence = engine.evidence(self.logs)

    def prepare(self):
        if not self.history:
            self.history.append(engine.preview(**self.inputs))
            self.analyze()
            self.status = "Redaction preview ready."

    def change(self, action, selection):
        if action == "undo":
            if len(self.history) < 2:
                return
            self.history.pop()
            self.highlights.clear()
            self.status = "Last mask undone."
        elif action == "comparison":
            self.include = bool(selection and self.baseline is not None)
            self.status = ("The redacted comparison will be included in the next local draft."
                           if self.include else "The comparison will be omitted from the next local draft.")
        else:
            result = editor.mask(self.preview, **selection, all_matches=action == "mask-all")
            self.history.append(result["preview"])
            self.highlights = result["lines"]
            self.status = f"{result['count']} masked. {self.preview['maskCount']} total."
        self.revision += 1
        self.accepted = False
        self.analyze()


@dataclass
class Workspace:
    """The adapter executes explicit effects and returns identified results in event order."""
    source: Transcript = field(default_factory=Transcript)
    stage: str = "logs"
    online: bool = False
    device: bool = False
    development: bool = False
    library: Library = field(default_factory=Library)
    saved: tuple | None = None
    lab: str = ""
    tab: str = "Workspace"
    run: dict | None = None
    recent: list = field(default_factory=list)
    ticket: int = 0
    loading: bool = False
    browser_only: bool = False
    demo: bool = False
    remote_preview: dict | None = None
    remote_panel: list = field(default_factory=list)
    panel_revision: int = -1
    link_number: str = ""
    advice: dict | None = None
    advice_status: str = ""
    disclosure: str = ""
    cloud_ready: bool = False
    refresh_budget: int = 0
    mode: str = "On-device"
    intake: dict | None = None
    incoming: dict | None = None
    insight: dict | None = None
    provider: str = "Local workspace"
    run_error: str = ""
    draft: str | None = None
    draft_revision: int = -1
    version: int = 0
    origin: str = ""
    report: dict | None = None
    context: str = "logs"
    fix_open: bool = False
    path: str = ""
    excerpt: str = ""
    repository: Repository = field(default_factory=Repository)
    github: dict | None = None
    inspection: str = ""
    repair: dict | None = None
    contracts: dict | None = None
    review: dict | None = None
    candidate: dict | None = None
    error: str = ""
    feedback: str = ""
    task: str = ""
    sequence: int = 0
    pending: dict | None = None
    progress: float | None = None
    effects: list = field(default_factory=list)

    @property
    def outdated(self):
        return self.draft is not None and self.draft_revision != self.source.revision

    @property
    def can_fix(self):
        return bool(self.report and self.report["canSuggest"] and not self.outdated)

    @property
    def code(self):
        if self.context == "github":
            return self.github
        if self.context == "paste":
            return dict(path=self.path.strip(), excerpt=self.excerpt)
        return None

    @property
    def contract(self):
        if self.repair and self.contracts:
            return self.contracts.get(self.repair.get("contract"))

    def effect(self, operation, **data):
        self.effects.append(dict(operation=operation, **data))

    def focus(self, identifier, **kwargs):
        self.effect("focus", id=identifier, **kwargs)

    def navigate(self, stage, focus=None):
        if stage == "mask" and not self.source.preview:
            return
        if stage == "draft" and not self.source.accepted:
            return
        if stage not in ("logs", "mask", "draft"):
            return
        self.stage = stage
        self.cancel_task()
        self.review = None
        self.focus(focus or stage + "-stage-heading")

    def cancel_task(self):
        self.pending = None
        self.task = ""
        self.progress = None

    def clear_repair(self):
        self.cancel_task()
        self.repository.review = None
        self.repair = self.review = self.contracts = None
        self.inspection = self.feedback = ""
        if "contract=" in self.lab:
            self.lab = ""

    def update(self, text, origin=None):
        self.clear_repair()
        self.version += 1
        self.candidate = None
        self.error = ""
        self.draft = text
        self.report = editor.document(text) if text is not None else None
        if origin:
            self.origin = origin
            self.draft_revision = self.source.revision

    def replace(self, values, message):
        self.demo = False
        self.source.replace(values, message)
        # A newly supplied incident must never write through to the previous draft.
        self.library.primary_id = None
        self.update(self.draft)
        self.repository = Repository(account=self.repository.account, base=self.repository.base)
        self.github = None
        self.path = self.excerpt = ""
        self.stage = "logs"

    def replace_file(self, action, value):
        if action == "sample":
            logs, notes = EXAMPLES[value]
            self.replace(dict(logs=logs, notes=notes, baseline=""),
                         f"{value} example loaded. Preview redaction to review the masked logs.")
            self.demo = not self.browser_only and value == "Duplicate webhook"
        else:
            self.replace(dict(logs=value["text"]), value["filename"] + " loaded. Preview redaction before drafting.")
        self.focus("preview-redaction-action")

    def request(self, task, operation, state, **payload):
        self.sequence += 1
        self.pending = dict(id=self.sequence, task=task, state=state)
        self.task = task
        self.effect(operation, token=self.sequence, **payload)

    def begin_case(self, case):
        self.insight = None
        if self.mode == "On-device" and not self.device:
            self.start_reviewed(case, {"notice": "Chrome Prompt API missing in this browser. Using deterministic analysis and repair."})
        else:
            self.request("context", "fixture", case, path="workspace/context/" + case)

    def start_reviewed(self, case, result):
        self.incoming = result
        suffix = "?contract=" + result["contract"] if result.get("accepted") else ""
        self.fetch_run("start/" + case + suffix, {})
        self.effect("top")

    def begin_model(self, context):
        self.intake = context
        if self.mode == "Cloud":
            context["review"] = True
        elif self.device:
            self.ask_model("device")
        else:
            self.model_fallback("Chrome Prompt API missing in this browser.")

    def ask_model(self, operation):
        context = self.intake
        if not context or self.task:
            return
        if operation == "cloud" and not (context.get("review") and self.online and self.cloud_ready):
            return
        context["review"] = False
        self.request("reason", operation, operation, instructions=ai.INCIDENT_PROMPT,
                     payload=context["payload"], json=True, schema=ai.response_schema(source=bool(context.get("source"))))

    def model_fallback(self, reason, offer=True):
        if offer and self.mode == "Hybrid":
            self.intake.update(review=True, notice=reason)
            return
        local = self.intake.get("local")
        if local:
            self.finish_model(dict(local, notice=reason + " Keeping the on-device suggestion."))
        else:
            self.finish_model({"notice": reason + " Using deterministic evidence."})

    def finish_model(self, result):
        context, self.intake = self.intake, None
        if context.get("scenario"):
            result["accepted"] = bool(result.get("contract") and result["contract"] in context["contracts"])
            self.start_reviewed(context["scenario"], result)
        else:
            # Keep model claims outside the factual report until the user adds them.
            plan = ai.plan(self.source.logs, self.source.notes, self.source.baseline, self.source.include)
            self.update(plan.get("report") or plan["fallback"], "Local evidence report")
            if result.get("hypothesis"):
                self.fix_open = True
                self.set_repair(result)
            else:
                self.error = result["notice"]

    def generate(self):
        plan = ai.plan(self.source.logs, self.source.notes, self.source.baseline, self.source.include)
        if plan.get("report"):
            self.update(plan["report"], "Local evidence report")
        elif not self.device:
            self.fallback(plan)
        else:
            self.request("draft", "device", plan, instructions=plan["instructions"], payload=plan["source"])

    def fallback(self, plan):
        if plan.get("fallback"):
            self.update(plan["fallback"], "Local evidence report")
        else:
            self.error = "Local drafting unavailable. Check the evidence or write a report manually."

    def set_repair(self, result):
        self.repair = result
        self.feedback = ""
        self.focus("fix-result-heading")
        if result.get("contract"):
            self.effect("contracts", contract=result["contract"])

    def suggest(self, action):
        if not self.code:
            self.feedback = "Choose a GitHub file or paste a source excerpt."
            return
        self.clear_repair()
        args = dict(logs=self.source.logs, path=self.code["path"], source=self.code["excerpt"])
        if action == "inspect":
            self.inspection = inspect_source(**args)
        elif action == "deterministic":
            try:
                self.set_repair(desk.proposal(action, self.draft, self.code,
                                             self.github if self.context == "github" else None, self.source.logs))
            except ValueError:
                self.feedback = "No supported local repair. Review the code context or request model guidance."
        else:
            try:
                if not self.device:
                    raise ValueError()
                plan = ai.device_plan(**args, report=self.draft)
                self.request("device-fix", "device", plan, schema=ai.response_schema(hypothesis=False, source=True),
                             instructions=plan["instructions"], payload=plan["payload"])
            except ValueError:
                self.device_unavailable()

    def device_unavailable(self):
        self.feedback = ("On-device proposal unavailable. Check the source, evidence and model availability. "
                         "No cloud request was made.")

    def open_review(self, kind, guidance=""):
        if not self.online or self.outdated or not self.draft or (kind == "fix" and not self.can_fix):
            return
        self.review = desk.prepare(kind, self.draft, self.version, self.context,
                                   self.path, self.excerpt, self.github, guidance)

    def send(self):
        review = self.review
        if not review or not self.online or self.outdated:
            return
        plan = ai.cloud_plan(review["kind"], review["payload"], review["version"], self.version)
        self.review = None
        if not plan:
            self.error = "Review and mask the outgoing content again."
            return
        self.clear_repair()
        self.candidate = None
        self.request(review["kind"], "cloud", review, **plan)

    def complete(self, message):
        if not self.pending or message["token"] != self.pending["id"]:
            return
        task, state = self.task, self.pending["state"]
        self.cancel_task()
        result = message.get("value")
        failure = message.get("failure")
        if task == "context":
            if not isinstance(result, dict) or result.get("scenario") != state:
                self.error = "Cannot load the reviewed source. Check the local API and try again."
                return
            source = result["source"]
            payload = json.dumps(dict(incident=result["incident"], source=source), indent=2)
            self.begin_model(dict(scenario=state, source=source, payload=payload, contracts=result["contracts"]))
            return
        if task == "reason":
            if not self.intake:
                return
            model = "Gemini Nano · On-device" if state == "device" else "gemini-3.5-flash-lite · Cloud"
            if failure or not result:
                self.model_fallback(model + " · " + ai.failure_reason(failure), state == "device")
                return
            try:
                proposal = ai.incident_result(result, self.intake.get("source"), model)
            except (TypeError, ValueError, RecursionError) as exc:
                reason = "parse" if isinstance(exc, json.JSONDecodeError) else "validation"
                self.model_fallback(model + " · " + ai.failure_reason(reason), state == "device")
                return
            if (not self.intake.get("scenario") and self.context == "github" and self.github
                    and self.intake.get("source") and proposal.get("patch")):
                try:
                    desk.bind_candidate(proposal, render(diagnose(self.source.logs)),
                                        self.intake["source"], self.github)
                except (ValueError, KeyError):
                    self.model_fallback("Source revision unavailable.", False)
                    return
            if state == "device" and self.mode == "Hybrid" and self.intake.get("source"):
                matched = (proposal.get("contract") in self.intake["contracts"]
                           if self.intake.get("scenario") else bool(proposal.get("patch")))
                if not matched:
                    self.intake.update(local=proposal, review=True,
                                       notice="Gemini Nano could not provide a patch ready for local QA.")
                    return
            self.finish_model(proposal)
            return
        if task == "advisory":
            if self.run and state["identity"] == (self.run["id"], self.run["attempt"], self.run["revision"]):
                provider = state["provider"]
                try:
                    self.advice = ai.advisory_result(result)
                    model = "Gemini Nano" if provider == "On-device" else "gemini-3.5-flash-lite"
                    self.advice_status = provider + " AI · " + model + " · Advisory only"
                except (ValueError, TypeError, RecursionError) as exc:
                    reason = ("parse" if isinstance(exc, json.JSONDecodeError) else "validation") if result else failure
                    self.advice_status = provider + " AI · " + ai.failure_reason(reason) + " Existing evidence retained."
            return
        if task == "linked":
            if not self.run or state["caseId"] != self.run["id"] or state["revision"] != self.run["revision"]:
                return
            if not result or "error" in result:
                self.error = (result or {}).get("error") or "Unable to reach GitHub. Refresh before retrying."
                if self.run.get("remote") and (result or {}).get("status")==409:
                    self.run_error = "Evidence changed. Refresh this run before inspecting GitHub again."
                self.effect("top")
                self.remote_panel.clear()
                self.remote_preview = None
                self.refresh_budget = 0
                if self.run.get("remote"):
                    self.run["remote"].update(decision=None, verification="unconfirmed", review="unconfirmed", score=None,
                                              run=None, gate=None, pending=None, check=None)
                return
            response = result["data"]
            self.remote_preview = response.get("preview")
            if self.remote_preview:
                self.focus("github-plan")
            self.remote_panel = response.get("panel", [])
            self.panel_revision = response.get("revision", -1)
            if not self.remote_preview:
                if state["action"] in ("open", "dispatch", "attach"):
                    self.refresh_budget = 3
                self.fetch_run(state["caseId"])
            return
        if task == "repository":
            self.repository.finish(self, state, result)
            return
        if task == "confirm":
            if result is True:
                if state["action"] == "generate":
                    self.generate()
                else:
                    self.replace_file(**state)
            return
        if task == "draft":
            finished = ai.finish(result, self.source.logs, self.source.notes) if result else None
            if finished:
                self.update(finished, "Generated on-device · Gemini Nano")
            else:
                self.fallback(state)
                self.error = ai.failure_reason(failure if not result else "validation")
            return
        if task == "device-fix":
            try:
                fix = desk.proposal("device", self.draft, state["source"],
                                    self.github if self.context == "github" else None, text=result or "")
                self.set_repair(dict(fix, origin="Gemini Nano · On-device"))
            except (ValueError, RecursionError) as exc:
                reason = ("parse" if isinstance(exc, json.JSONDecodeError) else "validation") if result else failure
                self.feedback = ai.failure_reason(reason) + " No cloud request was made."
            return
        if not result:
            self.error = ai.failure_reason(failure) + " Your draft is unchanged."
        elif task == "polish":
            proposal = editor.review(result, state["text"], bool(self.source.notes))
            if not proposal["markdown"].strip():
                self.error = "Empty response. Your draft is unchanged."
            else:
                self.candidate = proposal
                self.focus("candidate-heading")
        elif task == "fix":
            try:
                fix = desk.proposal("cloud", state["text"], state.get("source"),
                                    state.get("github"), text=result)
                self.set_repair(dict(fix, origin="gemini-3.5-flash-lite · Cloud"))
            except (ValueError, RecursionError) as exc:
                reason = "parse" if isinstance(exc, json.JSONDecodeError) else "validation"
                self.error = ai.failure_reason(reason) + " Your draft is unchanged."

    def fetch_run(self, path, form=None, delay=0):
        self.ticket += 1
        self.loading = not delay
        self.run_error = ""
        self.effect("pipeline", token=self.ticket, path=path, form=form, delay=delay)

    def resume(self, identifier):
        import re
        if isinstance(identifier, str) and re.fullmatch("[a-f0-9]{32}", identifier):
            self.tab = "Workspace"
            self.lab = ""
            self.fetch_run(identifier)

    def pipeline(self, value):
        if value["token"] != self.ticket:
            return
        self.loading = False
        result = value.get("result")
        if result is None:
            self.incoming = None
            self.remote_panel.clear()
            self.remote_preview = None
            self.run_error = "Cannot refresh this run. Check the local API or reopen it from Incidents."
            return
        if isinstance(result, list):
            self.recent = result
            return
        if not self.run or (self.run["id"], self.run["attempt"]) != (result["id"], result["attempt"]):
            self.insight, self.incoming = self.incoming, None
            self.advice = None
            self.advice_status = self.disclosure = self.link_number = ""
            self.refresh_budget = 0
            self.remote_panel.clear()
            self.remote_preview = None
        if result["state"] != "LINKED" or result["revision"] != self.panel_revision:
            self.remote_panel.clear()
        changed = not self.run or self.run["state"] != result["state"]
        self.run = result
        if changed and result["state"] in ("VERIFIED", "REVIEW", "COMPLETE", "LINKED"):
            self.effect("reveal", id="verification" if result["state"] == "VERIFIED" else "outcome")
        self.effect("remember", identifier=result["id"])
        link = result.get("remote") or {}
        if (result["state"] == "LINKED" and self.refresh_budget and
                (not link.get("head") or link.get("verification") in ("requested", "in_progress", "queued", "pending")
                 or link.get("check") in ("in_progress", "queued"))):
            self.refresh_budget -= 1
            self.effect("recheck", token=self.ticket, delay=8000 if link.get("head") else 0)
        if result["active"]:
            self.fetch_run(result["id"], delay=250 if result["state"] in ("RECEIVED","ANALYZED") else 650)

    def handle(self, action, value=None):
        """Apply a browser event. Invalid or late actions cannot unlock a later stage."""
        self.effects.clear()
        self.error = ""
        if self.intake or self.task == "context":
            if action == "cancel-model":
                self.cancel_task()
                self.intake = None
            elif action == "local-only" and not self.task:
                self.model_fallback("Cloud skipped.", False)
            elif action == "consent-model":
                self.ask_model("cloud")
            if action not in ("complete", "progress", "online"):
                return
        if action == "mode" and value in ("On-device", "Cloud", "Hybrid") and not self.task:
            self.mode = value
        elif action == "ready":
            self.online, self.device, self.development = value["online"], value["device"], value["development"]
            self.browser_only = value.get("browserOnly", False)
            self.cloud_ready = value.get("cloudReady", False)
            self.resume(value.get("resume"))
        elif action == "recheck" and value == self.ticket and self.tab == "Workspace":
            self.handle("remote", "inspect")
        elif action == "link-number":
            self.link_number = str(value)
        elif action == "advice" and self.run and self.run["state"] == "VERIFIED" and not self.task:
            payload = ai.advisory_request(self.run)
            if value == "preview":
                self.disclosure = payload
                return
            if value == "dismiss":
                self.disclosure = ""
                return
            if value != "device" and not (value == "cloud" and self.online and self.cloud_ready and self.disclosure == payload):
                return
            self.disclosure = self.advice_status = ""
            self.advice = None
            identity = self.run["id"], self.run["attempt"], self.run["revision"]
            self.request("advisory", value, dict(identity=identity, provider="On-device" if value=="device" else "Cloud"),
                         instructions=ai.ADVISORY, payload=payload, json=True, schema=ai.response_schema())
        elif action == "discard-preview":
            self.remote_preview = None
        elif action == "remote" and self.run and not self.task and not self.loading and self.online:
            if value in ("review", "inspect"):
                body = dict(action=value)
            elif value == "attach":
                if not self.link_number.isascii() or not self.link_number.isdigit() or len(self.link_number)>10:
                    self.error = "Enter a valid PR number."
                    return
                body = dict(action=value, number=int(self.link_number))
            elif value == "open" and self.remote_preview:
                body = dict(action="open", proof=self.remote_preview["proof"], approve=True)
            elif type(value) is int and 0 <= value < len(self.remote_panel):
                body = self.remote_panel[value]["request"].copy()
            else:
                return
            body.update(caseId=self.run["id"], revision=self.run["revision"])
            self.request("linked", "github", body, body=body)
        elif action == "pipeline" and isinstance(value, dict):
            self.pipeline(value)
        elif action == "resume":
            self.resume(value)
        elif action == "tab" and not self.task:
            self.incoming = None
            self.tab = value
            self.lab = ""
            self.remote_panel.clear()
            self.remote_preview = None
            self.run_error = ""
            self.refresh_budget = 0
            self.ticket += 1
            self.loading = False
            if value == "Incidents":
                self.fetch_run("workspace/recent")
            elif value == "Workspace" and self.run:
                self.resume(self.run["id"])
            self.effect("top")
        elif action == "back" and not self.task:
            self.refresh_budget = 0
            self.ticket += 1
            self.loading = False
            self.run = None
            self.incoming = self.insight = None
            self.disclosure = ""
            self.remote_preview = None
            self.remote_panel.clear()
            self.run_error = ""
            self.tab = "Workspace"
            self.lab = ""
            self.effect("remember", identifier="")
            self.effect("top")
        elif action == "decide" and self.run and not self.loading:
            if value in [c[0] for c in self.run["controls"]]:
                self.fetch_run(self.run["id"], dict(action=value, revision=self.run["revision"]))
        elif action == "provider" and value in ("Local workspace", "GitHub"):
            self.provider = value
            self.context = "github" if value == "GitHub" else "logs"
        elif action == "online":
            self.online = value
            if self.online:
                self.library.refresh(self)
            else:
                self.library.loading = 0
        elif action.startswith("library-"):
            self.library.handle(self, action[8:], value)
        elif action.startswith("repo-") and self.stage == "logs" and self.provider == "GitHub" and not self.task:
            self.repository.handle(self, action[5:], value)
        elif action == "lab":
            self.tab = "Workspace"
            self.lab = "" if self.lab else "/pipeline"
        elif action == "start-case" and self.lab and not self.loading:
            if value in ("webhook", "checkout", "profile"):
                suffix = "?contract=" + self.repair["contract"] if "contract=" in self.lab and self.contract == value else ""
                if suffix:
                    self.fetch_run("start/" + value + suffix, {})
                else:
                    self.begin_case(value)
                self.effect("top")
        elif action == "reference" and self.source.scenario:
            self.lab = "/pipeline?case=" + self.source.scenario
            self.effect("top")
        elif action == "complete":
            self.complete(value)
        elif action == "progress" and self.pending and value["token"] == self.pending["id"]:
            self.progress = value["value"]
        elif action == "contracts":
            if self.repair and value["contract"] == self.repair.get("contract"):
                self.contracts = value["data"]
        elif action == "navigate":
            self.navigate(value)
        elif self.stage == "logs":
            if action in self.source.inputs:
                message = f"{action.title()} changed. Preview redaction again." if self.source.preview else ""
                self.replace({action: value}, message)
            elif action in ("sample", "import"):
                if self.source.inputs["logs"].strip():
                    self.request("confirm", "confirm", dict(action=action, value=value),
                                 message="Replace the current logs? Your draft edits will be kept.")
                else:
                    self.replace_file(action, value)
            elif (action == "preview" and self.demo
                  and self.source.inputs == dict(logs=WEBHOOK, notes="", baseline="")):
                if not self.loading:
                    self.begin_case("webhook")
                    self.effect("top")
            elif action == "preview" and self.source.inputs["logs"].strip():
                self.source.prepare()
                self.navigate("mask", "redaction-preview")
        elif self.stage == "mask":
            if action in ("mask", "mask-all", "undo", "comparison"):
                self.source.change(action, value)
                self.update(self.draft)
                if action != "comparison":
                    self.focus("redaction-preview", start=0, end=0)
            elif action == "accept-masks":
                self.source.accepted = True
                self.navigate("draft")
        elif self.stage == "draft" and self.source.accepted:
            self.draft_event(action, value)

    def draft_event(self, action, value):
        if action == "edit" and self.draft is not None:
            self.update(value)
        elif action == "manual" and self.draft is None:
            self.update(MANUAL, "Written manually")
            self.focus("issue-draft")
        elif action == "jump":
            start = self.source.preview["logsStart"] + value["start"]
            self.navigate("mask")
            self.focus("redaction-preview", start=start, end=start + engine.utf16_length(value["text"]))
        elif self.task:
            return
        elif self.draft is None and action in ("path", "excerpt") and self.provider == "Local workspace":
            self.context = "paste"
            setattr(self, action, value)
        elif action == "analyze-masked" and self.draft is None:
            data = dict(incident=engine.redact(self.source.logs), notes=engine.redact(self.source.notes))
            source = None
            if self.code and (self.code["excerpt"] or self.code["path"]):
                try:
                    plan = ai.device_plan(self.source.logs, self.code["path"], self.code["excerpt"], "")
                except ValueError:
                    self.error = "Check the source path, excerpt size and failure evidence."
                    return
                data["source"] = source = plan["source"]
            self.begin_model(dict(payload=json.dumps(data, indent=2), source=source))
        elif action == "generate":
            if self.draft is not None and self.saved != (self.source.revision, self.draft):
                self.request("confirm", "confirm", dict(action=action),
                             message="Generate a new local draft and replace the unsaved report?")
            else:
                self.generate()
        elif action == "reviewed" and self.outdated:
            self.draft_revision = self.source.revision
        elif self.outdated or self.draft is None:
            return
        elif action == "polish":
            self.open_review("polish")
        elif action == "dismiss":
            self.review = None
        elif action == "send":
            self.send()
        elif action == "edit-review" and self.review:
            self.review = desk.edit_review(self.review, **value)
        elif action in ("accept", "keep") and self.candidate:
            if action == "accept":
                self.update(self.candidate["markdown"], "Polished in cloud · gemini-3.5-flash-lite")
            self.candidate = None
            self.focus("cloud-trigger")
        elif self.can_fix:
            self.fix_event(action, value)

    def fix_event(self, action, value):
        if action.startswith("repo-") and self.context == "github":
            self.repository.handle(self, action[5:], value)
        elif action == "show-fix":
            self.fix_open = True
            self.focus("suggested-fix-heading")
        elif action in ("context", "path", "excerpt"):
            self.clear_repair()
            if action == "context" and value in ("logs", "github", "paste"):
                self.context = value
            elif action != "context":
                setattr(self, action, value)
        elif action in ("inspect", "deterministic", "device"):
            self.suggest(action)
        elif action == "fix":
            self.open_review("fix", value or "")
        elif action == "append" and self.repair:
            self.update(editor.append_fix(self.draft, self.repair))
            self.focus("fix-trigger")
        elif action == "verify" and self.contract:
            self.lab = "/pipeline?case=" + self.contract + "&contract=" + self.repair["contract"]
            self.effect("top")
        elif action == "copied":
            self.feedback = "Copied patch." if value else "Clipboard unavailable. Select the patch manually."
