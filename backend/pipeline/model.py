"""Revision-bound workflow. A transition records intent, never a synthetic pass."""

from datetime import datetime, timezone
from enum import StrEnum
from hashlib import sha256
import json
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from backend.developer import ROOT, TARGETS
from backend.incidents.ai import contract_id, excerpt_patch


class Stage(StrEnum):
    RECEIVED = "Incident received"
    ANALYZED = "Evidence analyzed"
    PREPARED = "Patch and regression prepared"
    LINKED = "GitHub draft linked"
    VERIFIED = "Verified locally · awaiting draft approval"
    APPROVED = "Draft approved for simulation"
    REVIEW = "Mock review · awaiting human decision"
    PROTECT = "Approved for local regression check"
    COMPLETE = "Regression protection demonstrated"
    MISSING = "Missing evidence"
    FAILED = "Stage failed"
    REJECTED = "Rejected by operator"
    CANCELLED = "Cancelled"
    OUTDATED = "Revision changed"


WORK = {Stage.RECEIVED, Stage.ANALYZED, Stage.PREPARED, Stage.APPROVED, Stage.PROTECT}
RETRYABLE = {Stage.MISSING, Stage.FAILED, Stage.OUTDATED, Stage.CANCELLED, Stage.REJECTED}
RISKS = {
    "webhook": "Sequential in-memory deliveries only. Concurrent writes still require a durable uniqueness constraint.",
    "checkout": "A timeout after persistence is one possible explanation. Validate idempotency key scope and expiry.",
    "profile": "The 400 contract applies to missing profiles. Other malformed inputs still need separate coverage.",
}


class Event(BaseModel):
    stage: Stage
    at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    reason: str


class Pipeline(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(default_factory=lambda: uuid4().hex)
    scenario: str
    contract: str | None = None
    remote: dict | None = None
    attempts: list[dict] = Field(default_factory=list)
    stage: Stage = Stage.RECEIVED
    revision: int = 0
    attempt: int = 1
    history: list[Event] = Field(default_factory=list)
    incident_digest: str | None = None
    analysis: dict | None = None
    report: str | None = None
    proposal: dict | None = None
    verification: dict | None = None
    review: dict | None = None
    protection: dict | None = None
    review_digest: str | None = None
    approval: str | None = None
    decision: str | None = None

    def checkpoint(self, stage, reason):
        self.stage = stage
        self.history.append(Event(stage=stage, reason=reason))

    def fingerprint(self):
        payload = [self.scenario, self.attempt, self.incident_digest, self.report, self.analysis, self.proposal, self.verification]
        return sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()

    def current(self):
        try:
            return self.matches_files()
        except (OSError, KeyError, TypeError, AttributeError):
            return False

    def matches_files(self):
        if not self.proposal or not self.verification:
            return False
        target = TARGETS[self.scenario]
        original_bytes = target.original
        original = sha256(original_bytes).hexdigest()
        test = sha256(target.test).hexdigest()
        candidate = sha256(self.proposal["content"].encode()).hexdigest()
        evidence = (ROOT / target.path).with_name("incident.log").read_bytes()
        before, after = self.verification["before"], self.verification["after"]
        return (before["controls"] is True and after["controls"] is True
                and before["reproduced"] is True and before["pass"] is False
                and after["pass"] is True and after["reproduced"] is False
                and self.proposal["test"].encode() == target.test
                and self.proposal["patch"] == excerpt_patch(target.path, original_bytes.decode(), self.proposal["content"])
                and self.incident_digest == sha256(evidence).hexdigest() and
                (ROOT / target.path).read_bytes() == self.proposal["content"].encode() and
                (not self.contract or contract_id(self.proposal["patch"]) == self.contract) and
                self.verification.get("status") == "verified" and
                self.review_digest == self.fingerprint() and
                self.verification.get("originalSha256") == original and
                self.verification.get("testSha256") == test and
                self.verification.get("candidateSha256") == candidate)

    def review_ready(self):
        review = self.review or {}
        return bool(self.verification and review.get("provider") == "Mock Greptile"
                    and review.get("status") == "reviewed" and review.get("pending") == 0
                    and review.get("head") == self.verification.get("candidateSha256", "")[:40]
                    and all(item.get("resolved") is True for item in review.get("findings", [])))

    def review_signature(self):
        return sha256(json.dumps([self.review_digest, self.review], sort_keys=True).encode()).hexdigest()

    def act(self, action):
        if action == "retry" and self.stage in (Stage.VERIFIED, Stage.REVIEW, Stage.COMPLETE, Stage.LINKED) and not self.current():
            self.invalidate()
        if action == "reject" and self.stage in (Stage.VERIFIED, Stage.REVIEW):
            self.approval = self.decision = None
            self.checkpoint(Stage.REJECTED, "Operator rejected this attempt. No further work scheduled.")
        elif action == "cancel" and self.stage not in (Stage.COMPLETE, Stage.CANCELLED, Stage.REJECTED):
            self.approval = self.decision = None
            self.checkpoint(Stage.CANCELLED, "Cancelled by the local operator.")
        elif action == "retry" and self.stage in RETRYABLE:
            self.attempts.append(dict(attempt=self.attempt, stage=self.stage.value,
                                      incident=self.incident_digest, verification=self.verification,
                                      remote=self.remote, fingerprint=self.review_digest))
            self.remote = None
            self.attempt += 1
            self.incident_digest = None
            self.report = self.analysis = self.proposal = self.verification = None
            self.review = self.protection = self.review_digest = self.approval = self.decision = None
            self.checkpoint(Stage.RECEIVED, "New attempt. Prior evidence and approvals invalidated.")
        elif action == "approve-draft" and self.stage == Stage.VERIFIED:
            if not self.current():
                self.invalidate()
                return
            self.approval = self.review_digest
            self.checkpoint(Stage.APPROVED, "Approved the displayed draft for a mock repository only.")
        elif action == "approve-protection" and self.stage == Stage.REVIEW:
            if not self.current() or self.approval != self.review_digest:
                self.invalidate()
                return
            if not self.review_ready():
                raise ValueError("Missing current review or unresolved findings")
            self.decision = self.review_signature()
            self.checkpoint(Stage.PROTECT, "Approved local CI demonstration. No merge authorized.")
        else:
            raise ValueError("This action is not available at the current stage")

    def invalidate(self):
        self.approval = self.decision = None
        self.checkpoint(Stage.OUTDATED, "Source, test or proposal changed. Re-verification required.")
