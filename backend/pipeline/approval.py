"""Build a final human review packet. This module never merges or writes to GitHub."""

import hashlib
import hmac
import time

from backend.developer import TARGETS
from backend.github.auth import Problem, canonical
from backend.github.pulls import read_file
from backend.incidents.engine import redact
from .model import RISKS


def material(api, pull, result):
    """Read the exact target tree and reject unverified changes outside the contract."""
    scenario = result["scenario"]
    target = TARGETS.get(scenario)
    if not target:
        return {"blockers": ["No reviewed test contract for this PR."]}
    verification, review = result["verification"], result["review"]
    blockers = []
    if verification["status"] != "verified":
        blockers.append("Verify the exact base and head using the trusted workflow.")
    if review["status"] != "reviewed" or review["head"] != result["head"]:
        blockers.append("A matching Greptile review is unavailable.")
    elif review.get("pending") or any(f["resolved"] is not True for f in review["findings"]):
        blockers.append("Resolve or confirm outstanding review threads.")
    report = pull.get("body") or ""
    if not report.strip():
        blockers.append("Missing incident report.")
    packet = {"report": redact(report), "risk": RISKS[scenario], "blockers": blockers}
    if verification["status"] != "verified":
        return packet
    changes = api(f"/compare/{result['base']}...{result['head']}").get("files", [])
    names = {item["filename"] for item in changes}
    if (target.path not in names or names - {target.path, target.test_path} or
            len(names) != len(changes) or any(not item.get("patch") for item in changes)):
        blockers.append("Changed files cannot be completely reviewed under this contract.")
        return packet
    for path, key in ((target.path, "candidateSha256"), (target.test_path, "testSha256")):
        _, _, source = read_file(api, result["head"], path)
        if hashlib.sha256(source.encode()).hexdigest() != verification.get(key):
            blockers.append("Published source or tests do not match the verification evidence.")
            return packet
        if path == target.test_path:
            packet["test"] = source
    packet["diff"] = "\n".join(item["filename"] + "\n" + item["patch"] for item in changes)
    if redact(packet["diff"]) != packet["diff"]:
        packet.pop("diff")
        blockers.append("The patch contains sensitive content. Review it privately.")
    return packet


def fingerprint(access, snapshot, expiry):
    payload = ["handoff-final", access.user["id"], access.repository["id"], snapshot, expiry]
    return hmac.digest(access.config.secret, canonical(payload), "sha256").hex()


def checkpoint(access, snapshot, payload):
    """Approval is local, short-lived and bound to a fresh second read of all evidence."""
    result = dict(snapshot)
    blocked = result["packet"]["blockers"]
    if payload["action"] != "approve-final":
        if not blocked:
            expires = int(time.time()) + 600
            result["approvalProof"] = f"{expires}.{fingerprint(access, snapshot, expires)}"
        return result
    supplied = payload.get("proof")
    if blocked or not isinstance(supplied, str) or payload.get("approve") is not True:
        raise Problem("Final approval requires complete, current evidence.", 409)
    expiry, _, signature = supplied.partition(".")
    if (not expiry.isascii() or not expiry.isdigit() or len(expiry) > 12 or int(expiry) <= time.time()
            or not hmac.compare_digest(signature.encode(), fingerprint(access, snapshot, int(expiry)).encode())):
        raise Problem("Evidence changed or expired. Review the current revisions again.", 409)
    result["decision"] = {"approvedBy": access.user["login"], "head": snapshot["head"],
                          "time": int(time.time()), "merged": False}
    return result


def review_panel(snapshot):
    """Build text and explicit, revision-scoped actions. Never treat dispatch as a pass."""
    number = snapshot["number"]
    head, base = snapshot["head"], snapshot["base"]
    verification = snapshot["verification"]
    status = verification["status"]
    rows = [dict(text=f"Base {base}\nHead {head}"), dict(text=f"Verification · {status}")]
    if "before" in verification:
        import json
        rows.append(dict(title="Regression evidence", body=json.dumps(
            {key: verification.get(key) for key in ("before", "after")}, indent=2)))
    review = snapshot.get("review")
    if review:
        score = review.get("score")
        label = "" if score is None else f" {score}/5"
        rows.append(dict(text=f"Greptile · {review['status']}{label} · {review['pending']} unresolved or unconfirmed"))
        for finding in review["findings"]:
            state = {None: "Unknown", True: "Resolved", False: "Unresolved"}[finding["resolved"]]
            revision = (finding.get("commit") or "unknown")[:10]
            location = str(finding.get("path") or "Review") + (f":{finding['line']}" if finding.get("line") else "")
            row = dict(title=f"{location} · {revision} · {state}", body=finding["body"], finding=True)
            if finding["resolved"] is not True:
                row.update(label="Review correction request", request=dict(
                    action="correction", number=number, head=head, finding=finding["id"]))
            rows.append(row)
    else:
        rows.append(dict(text="Refresh to retrieve review and verification evidence."))
    packet = snapshot.get("packet")
    if packet:
        rows.append(dict(title="Final human review", body=packet.get("report")))
        for key, title in (("diff", "Code changes"), ("test", "Preserved regression test")):
            if packet.get(key):
                rows.append(dict(details=title, body=packet[key]))
        if packet.get("risk"):
            rows.append(dict(text=packet["risk"]))
        rows.extend(dict(text=reason) for reason in packet["blockers"])
        if snapshot.get("approvalProof") and not packet["blockers"] and status == "verified":
            rows.append(dict(label="Approve reviewed revision locally without merging",
                             request=dict(action="approve-final", number=number,
                                          approve=True, proof=snapshot["approvalProof"])))
        decision = snapshot.get("decision")
        if decision:
            rows.append(dict(text=f"Approved locally by {decision['approvedBy']} for {decision['head']}. Merge remains manual."))
    if snapshot.get("scenario") and status not in {"requested", "queued", "in_progress", "waiting", "pending"}:
        rows.append(dict(label="Approve Verify Fix run for these revisions",
                         request=dict(action="dispatch", approve=True, number=number, base=base, head=head)))
    return rows
