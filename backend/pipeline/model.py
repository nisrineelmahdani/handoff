"""Revision-bound workflow. A transition records intent, never a synthetic pass."""

from datetime import datetime, timezone
from enum import StrEnum
from hashlib import sha256
import json
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from backend.developer import TARGETS
from backend.incidents.ai import contract_id


class Stage(StrEnum):
    RECEIVED = "Incident received"
    ANALYZED = "Evidence analyzed"
    PREPARED = "Patch and regression prepared"
    VERIFIED = "Verified locally · awaiting draft approval"
    APPROVED = "Draft approved for simulation"
    REVIEW = "Mock review · awaiting human decision"
    PROTECT = "Approved for local regression check"
    COMPLETE = "Regression protection demonstrated"
    MISSING = "Missing evidence"
    FAILED = "Stage failed"
    CANCELLED = "Cancelled"
    OUTDATED = "Revision changed"


WORK = {Stage.RECEIVED, Stage.ANALYZED, Stage.PREPARED, Stage.APPROVED, Stage.PROTECT}
RETRYABLE = {Stage.MISSING, Stage.FAILED, Stage.OUTDATED, Stage.CANCELLED}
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
    stage: Stage = Stage.RECEIVED
    revision: int = 0
    attempt: int = 1
    history: list[Event] = Field(default_factory=list)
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
        payload = [self.scenario, self.attempt, self.report, self.analysis, self.proposal, self.verification]
        return sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()

    def current(self):
        if not self.proposal or not self.verification:
            return False
        target = TARGETS[self.scenario]
        original = sha256(target.original).hexdigest()
        test = sha256(target.test).hexdigest()
        candidate = sha256(self.proposal["content"].encode()).hexdigest()
        return ((not self.contract or contract_id(self.proposal["patch"]) == self.contract) and
                self.verification.get("status") == "verified" and
                self.review_digest == self.fingerprint() and
                self.verification.get("originalSha256") == original and
                self.verification.get("testSha256") == test and
                self.verification.get("candidateSha256") == candidate)

    def act(self, action):
        if action == "cancel" and self.stage not in (Stage.COMPLETE, Stage.CANCELLED):
            self.approval = self.decision = None
            self.checkpoint(Stage.CANCELLED, "Cancelled by the local operator.")
        elif action == "retry" and self.stage in RETRYABLE:
            self.attempt += 1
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
            if (not self.review or self.review["status"] != "reviewed" or self.review["pending"]
                    or self.review["head"] != self.verification["candidateSha256"][:40]):
                raise ValueError("Missing current review or unresolved findings")
            self.decision = self.review_digest
            self.checkpoint(Stage.PROTECT, "Approved local CI demonstration. No merge authorized.")
        else:
            raise ValueError("This action is not available at the current stage")

    def invalidate(self):
        self.approval = self.decision = None
        self.checkpoint(Stage.OUTDATED, "Source, test or proposal changed. Re-verification required.")
