"""Browser-side GitHub workflow. Server permissions and proofs remain authoritative."""

from dataclasses import dataclass, field
import re

from .engine import redact
from .inspection import match_paths


@dataclass
class Repository:
    account: dict | None = None
    base: str = ""
    path: str = ""
    issue: str = ""
    number: str = ""
    index: dict | None = None
    review: dict | None = None
    panel: list = field(default_factory=list)
    url: str = ""
    error: str = ""

    def reset_source(self, app):
        self.index = None
        self.url = ""
        app.github = None
        app.clear_repair()

    def candidate(self, app):
        item = (app.repair or {}).get("candidate")
        if (not self.account or not item or not app.github or self.url
                or item["repository"] != self.account["repository"]
                or item["path"] != self.path.strip() or item["base"] != self.base.strip()
                or item["sha"] != app.github["sha"]):
            return None
        return dict(item, issue=self.issue)

    def handle(self, app, action, value):
        self.error = ""
        if action == "cancel":
            self.review = None
            app.focus("review-pr")
            return
        if action in ("base", "path", "issue", "number"):
            if action in ("base", "path"):
                previous = self.index
                self.reset_source(app)
                if action == "path":
                    self.index = previous
            if action == "number":
                self.panel.clear()
            self.review = None
            setattr(self, action, value)
            return
        if action == "clear":
            self.reset_source(app)
            return
        if not app.online:
            return
        request = self.make_request(app, action, value)
        if request:
            app.request("repository", "github", request, body=request)

    def make_request(self, app, action, value):
        if action == "status":
            return dict(action=action)
        if not self.account:
            return None
        if action == "paths" and self.base.strip():
            return dict(action=action, base=self.base.strip())
        if action == "fetch" and self.path.strip() and self.base.strip():
            return dict(action=action, base=self.base.strip(), path=self.path.strip(),
                        revision=(self.index or {}).get("sha"))
        if action in ("review", "open"):
            candidate = self.candidate(app)
            if not candidate:
                return None
            outgoing = "\n".join(candidate[k] for k in ("report", "test", "patch"))
            if redact(outgoing) != outgoing:
                self.error = "Check masking before preparing the PR."
                return None
            if action == "review":
                return dict(candidate, action=action)
            if self.review and candidate == self.review["candidate"]:
                return dict(candidate, action=action, proof=self.review["details"]["proof"])
        if action == "inspect":
            self.panel.clear()
            if not re.fullmatch("[1-9][0-9]{0,9}", self.number):
                self.error = "Enter a valid PR number."
                return None
            return dict(action=action, number=int(self.number), panel=True)
        if action == "decision" and isinstance(value, int) and 0 <= value < len(self.panel):
            request = self.panel[value].get("request", {})
            if (request.get("action") in ("dispatch", "correction", "approve-final")
                    and str(request.get("number")) == self.number):
                if request["action"] != "correction":
                    self.panel.clear()
                return dict(request, panel=True)
        return None

    def finish(self, app, request, response):
        if not response or "error" in response:
            self.error = (response or {}).get("error") or "GitHub is unavailable."
            if (response or {}).get("status") == 401:
                self.account = self.review = None
                self.panel.clear()
                self.reset_source(app)
            return
        result = response["data"]
        action = request["action"]
        if action == "status":
            self.account = result
            self.base = self.base or result["base"]
        elif action == "paths":
            self.index = dict(sha=result["sha"], matches=match_paths(app.source.logs, result["paths"]))
        elif action == "fetch":
            if (result["repository"] != self.account["repository"] or result["path"] != request["path"]
                    or result["base"] != request["base"]
                    or (request.get("revision") and request["revision"] != result["sha"])):
                raise ValueError("Stale source")
            app.clear_repair()
            app.github = result
            self.url = ""
        elif action == "review":
            candidate = self.candidate(app)
            if candidate and request == dict(candidate, action="review") and all(
                    result[k] == candidate[k] for k in ("base", "sha", "path", "repository")):
                self.review = dict(details=result, candidate=candidate)
        elif action == "open":
            if not re.fullmatch(r"https://github\.com/[\w.-]+/[\w.-]+/pull/[0-9]+", result["url"]):
                raise ValueError("Unexpected PR URL")
            self.url = result["url"]
            self.number = self.url.split("/")[-1]
            self.review = None
            self.panel.clear()
            app.focus("pr-result")
        elif action == "correction":
            app.open_review("fix", result["guidance"])
        else:
            self.panel = result
