"""Explicit GitHub handoff for a verified local case. Never promote simulated evidence."""

import re
from hashlib import sha256

from backend.developer import TARGETS
from backend.github import actions, pulls
from backend.github.auth import Problem, canonical
from .approval import review_panel
from .model import Stage
from .store import Conflict, Store


def linked(access, data):
    store = Store()
    try:
        run = store.read(data["caseId"])
    except (KeyError, TypeError):
        raise Problem("Reopen the selected incident.", 409) from None
    if (run.revision != data.get("revision") or run.stage not in (Stage.VERIFIED, Stage.LINKED)
            or not run.current()):
        raise Problem("Verification changed. Reload this incident.", 409)
    action = data.get("action")
    repo = access.repository["full_name"]
    target = TARGETS[run.scenario]
    base = "demo/" + target.directory
    proposal = run.proposal
    link = run.remote
    if action in ("review", "open") and not link:
        # Derive all outbound content from the verified snapshot, never from free-form browser fields.
        source = pulls.handle(access, dict(action="fetch", base=base, path=target.path))
        if source["excerpt"].encode() != target.original:
            raise Problem("Repository source differs from the verified fixture.", 409)
        request = dict(action=action, caseScope=[run.id, run.revision, run.review_digest], base=base, sha=source["sha"], repository=repo, path=target.path,
                       report=run.report, test=proposal["expected"], patch=proposal["patch"], issue="")
        if action == "review":
            return {"preview": pulls.handle(access, request)}
        if data.get("approve") is not True:
            raise Problem("Confirm the exact draft before publication.", 409)
        result = pulls.handle(access, dict(request, proof=data.get("proof")))
        match = re.fullmatch(r"https://github.com/" + re.escape(repo) + r"/pull/([1-9]\d*)", result["url"])
        if not match:
            raise Problem("Unexpected draft URL.", 502)
        run.remote = dict(repository=access.repository["id"], url=result["url"], number=int(match[1]),
                          base=source["sha"], evidence=run.review_digest, openedBy=access.user["id"])
        run.checkpoint(Stage.LINKED, "GitHub draft linked. Remote verification and review pending.")
        panel = []
    elif (link and action in ("inspect", "dispatch", "approve-final")
          and link["repository"] == access.repository["id"] and link["evidence"] == run.review_digest):
        request = dict(data, number=link["number"], expectedBase=link["base"],
                       expectedCase=run.scenario, expectedCandidate=run.verification["candidateSha256"])
        result = actions.inspect(access, request)
        panel = review_panel(result)
        verification = result["verification"]
        review = result.get("review", {})
        # Store only identifiers and outcomes. Never persist proofs, remote text, or credentials.
        signature = sha256(canonical([result["head"], verification, review, result.get("packet")])).hexdigest()
        decision = result.get("decision")
        if not decision and signature == link.get("snapshot"):
            decision = link.get("decision")
        link.update(snapshot=signature, head=result["head"], verification=verification["status"], workflow=verification.get("workflowSha"),
                    attempt=verification.get("attempt"), run=verification.get("run"), review=review.get("status"),
                    score=review.get("score"), pending=review.get("pending"), decision=decision)
        if action == "approve-final":
            run.checkpoint(Stage.LINKED, "Approved locally at " + result["head"] + ". No merge performed.")
    else:
        raise Problem("Choose a current GitHub action.", 409)
    try:
        updated = store.save(run)
    except Conflict:
        raise Problem("Case changed. Refresh GitHub before retrying.", 409) from None
    return dict(remote=updated.remote, revision=updated.revision, panel=panel)
