"""Explicit GitHub handoff for a verified local case. Never promote simulated evidence."""

import re
from hashlib import sha256

from backend.developer import TARGETS
from backend.github import actions, pulls
from backend.github.auth import Problem, canonical
from .approval import review_panel
from .model import Stage
from .store import Conflict, active_store


def linked(access, data):
    store = active_store()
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
    attaching = action == "attach" and not link
    observer = getattr(access, "read_only", False)
    if observer and action not in ("attach", "inspect"):
        raise Problem("Sign in for this action.", 403)
    if attaching:
        number = data.get("number")
        if type(number) is not int or not 0 < number < 10**10:
            raise Problem("Choose an open PR by number.")
        source = pulls.handle(access, dict(action="fetch", base=base, path=target.path))
        if source["excerpt"].encode() != target.original:
            raise Problem("The selected repository does not match the verified original.", 409)
        link = dict(repository=access.repository["id"], number=number, base=source["sha"],
                    evidence=run.review_digest, url=f"https://github.com/{repo}/pull/{number}",
                    candidate=run.verification["candidateSha256"], test=run.verification["testSha256"])
        action = "inspect"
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
                          base=source["sha"], evidence=run.review_digest, openedBy=access.user["id"],
                          candidate=run.verification["candidateSha256"], test=run.verification["testSha256"])
        run.checkpoint(Stage.LINKED, "GitHub draft linked. Remote verification and review pending.")
        panel = []
    elif (link and action in ("inspect", "dispatch", "approve-final")
          and link["repository"] == access.repository["id"] and link["evidence"] == run.review_digest):
        request = dict(data, action=action, number=link["number"], expectedBase=link["base"],
                       expectedCase=run.scenario, expectedCandidate=run.verification["candidateSha256"])
        try:
            result = actions.inspect(access, request)
        except Problem as error:
            if not attaching and error.status == 409:
                link.update(verification="outdated", review="outdated", score=None, gate=None, reviewedHead=None, check=None,
                            pending=None, decision=None, snapshot=None, run=None, workflow=None, attempt=None)
                run.checkpoint(Stage.LINKED, "Revision or approval changed. Refresh before relying on evidence.")
                try:
                    store.save(run)
                except Conflict:
                    pass
            raise
        if attaching:
            # Never attach an unrelated PR merely because its base branch matches.
            reader = access.client({"contents": "read"})
            for path, key in ((target.path, "candidateSha256"), (target.test_path, "testSha256")):
                content = pulls.read_file(reader, result["head"], path)[2]
                if sha256(content.encode()).hexdigest() != run.verification[key]:
                    raise Problem("The PR source or regression suite differs from this case.", 409)
            run.remote = link
            run.checkpoint(Stage.LINKED, "Existing GitHub PR matched the local candidate and regression suite.")
        panel = review_panel(result)
        if observer:
            panel = [{k:v for k,v in row.items() if k != "request"} for row in panel
                     if not row.get("request") or row.get("finding")]
        verification = result["verification"]
        review = result.get("review", {})
        # Store only identifiers and outcomes. Never persist proofs, remote text, or credentials.
        signature = sha256(canonical([result["head"], verification, review, result.get("packet")])).hexdigest()
        decision = result.get("decision")
        if not decision and signature == link.get("snapshot"):
            decision = link.get("decision")
        previous = link.get("head")
        if previous and previous != result["head"]:
            run.checkpoint(Stage.LINKED, "Head changed from " + previous + ". Prior approval discarded.")
            decision = None
        link.update(gate=result.get("protection"), readOnly=observer, reviewedHead=review.get("reviewedHead"), check=review.get("check"),
                    reason=verification.get("reason"), snapshot=signature, head=result["head"], verification=verification["status"], workflow=verification.get("workflowSha"),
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
