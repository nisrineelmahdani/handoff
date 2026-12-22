"""One incident desk per browser worker. No I/O, credentials or implicit model calls."""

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
            self.demo = value == "Duplicate webhook"
        else:
            self.replace(dict(logs=value["text"]), value["filename"] + " loaded. Preview redaction before drafting.")
        self.focus("preview-redaction-action")

    def request(self, task, operation, state, **payload):
        self.sequence += 1
        self.pending = dict(id=self.sequence, task=task, state=state)
        self.task = task
        self.effect(operation, token=self.sequence, **payload)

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
                self.request("device-fix", "device", plan, instructions=plan["instructions"], payload=plan["payload"])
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
        if task == "advisory":
            if self.run and state["identity"] == (self.run["id"], self.run["attempt"], self.run["revision"]):
                provider = state["provider"]
                try:
                    self.advice = ai.advisory_result(result)
                    self.advice_status = provider + " AI · Advisory only"
                except (ValueError, TypeError, RecursionError):
                    self.advice_status = provider + " AI unavailable or response rejected. Deterministic results retained."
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
                self.update(finished, "Generated on-device")
            else:
                self.fallback(state)
            return
        if task == "device-fix":
            try:
                self.set_repair(desk.proposal("device", self.draft, state["source"],
                                             self.github if self.context == "github" else None, text=result or ""))
            except ValueError:
                self.device_unavailable()
            return
        if not result:
            self.error = "Cloud response unavailable. Your draft is unchanged."
        elif task == "polish":
            proposal = editor.review(result, state["text"], bool(self.source.notes))
            if not proposal["markdown"].strip():
                self.error = "Empty response. Your draft is unchanged."
            else:
                self.candidate = proposal
                self.focus("candidate-heading")
        elif task == "fix":
            try:
                self.set_repair(desk.proposal("cloud", state["text"], state.get("source"),
                                             state.get("github"), text=result))
            except ValueError:
                self.error = "Gemini returned incomplete fix guidance. Your draft is unchanged."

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
            self.remote_panel.clear()
            self.remote_preview = None
            self.run_error = "Cannot refresh this run. Check the local API or reopen it from Incidents."
            return
        if isinstance(result, list):
            self.recent = result
            return
        if not self.run or (self.run["id"], self.run["attempt"]) != (result["id"], result["attempt"]):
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
        if action == "ready":
            self.online, self.device, self.development = value["online"], value["device"], value["development"]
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
                         instructions=ai.ADVISORY, payload=payload, json=True)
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
                self.fetch_run("start/" + value + suffix, {})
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
                    self.fetch_run("start/webhook", {})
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
                self.update(self.candidate["markdown"], "Polished in cloud")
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
