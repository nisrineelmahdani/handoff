"""Dispatch exact revisions and validate the provenance of Actions evidence."""

import io
import json
import zipfile
from urllib.parse import urlsplit

import httpx

from backend.developer import TARGETS
from backend.pipeline.approval import material, checkpoint
from backend.verification.github import matches_revision
from backend.verification.native import PINNED
from backend.verification.engine import REVIEWED
from .auth import API, Problem
from .pulls import OID, ref
from .reviews import correction_request, retrieve

WORKFLOW = "verify-fix.yml"
WORKFLOW_PATH = ".github/workflows/" + WORKFLOW
LIMIT = 128 * 1024


def extract_archive(raw):
    if len(raw) > LIMIT:
        raise Problem("Unexpected Actions artifact size.")
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            entries = archive.infolist()
            if len(entries) != 1 or entries[0].filename != "verify-fix-evidence.json" or entries[0].file_size > LIMIT:
                raise Problem("Unexpected Actions artifact.")
            data = json.loads(archive.read(entries[0]))
            if not isinstance(data, dict):
                raise ValueError
            return data
    except (zipfile.BadZipFile, ValueError, RuntimeError, RecursionError):
        raise Problem("Invalid Actions evidence.", 502) from None


def download(api, artifact):
    if not isinstance(artifact, int):
        raise Problem("Invalid artifact identifier.")
    url = f"{API}{api.root}/actions/artifacts/{artifact}/zip"
    # Do not forward the GitHub installation token to the signed storage URL.
    with httpx.Client(follow_redirects=False, trust_env=False, timeout=15) as client:
        response = client.get(url, headers={"Authorization": "Bearer " + api.token})
        location = response.headers.get("location", "")
        dest = urlsplit(location)
        if (response.status_code != 302 or dest.scheme != "https" or dest.username or dest.password
                or dest.port not in (None, 443) or not (dest.hostname or "").endswith(
                    (".blob.core.windows.net", ".actions.githubusercontent.com", ".githubusercontent.com"))):
            raise Problem("Unexpected artifact storage response.", 502)
        raw = bytearray()
        with client.stream("GET", location) as stream:
            stream.raise_for_status()
            for chunk in stream.iter_bytes():
                if len(raw) + len(chunk) > LIMIT:
                    raise Problem("Oversized Actions artifact.")
                raw.extend(chunk)
    return extract_archive(raw)


def validate_evidence(target, run, data):
    identity = dict(target, version=1, run=str(run["id"]), attempt=str(run["run_attempt"]),
                    workflowSha=run["head_sha"], testPath=TARGETS[target["scenario"]].test_path)
    if any(data.get(k) != v for k, v in identity.items()):
        return {"status": "outdated"}
    status = data.get("status")
    if status not in {"verified", "inconclusive", "failed", "not_reproduced", "outdated"}:
        return {"status": "inconclusive"}
    if status in ("inconclusive", "outdated"):
        return {"status": status}
    original, fixed, test = PINNED[target["scenario"]]
    allowed = {fixed}
    if target["scenario"] == "webhook":
        allowed.add(REVIEWED)
    before, after = data.get("before"), data.get("after")
    if (data.get("originalSha256") != original or data.get("testSha256") != test
            or not isinstance(before, dict) or not isinstance(after, dict)
            or before.get("controls") is not True or after.get("controls") is not True):
        return {"status": "inconclusive"}
    if status == "verified" and (run["conclusion"] != "success" or data.get("candidateSha256") not in allowed
                                 or before.get("reproduced") is not True or before.get("pass") is not False
                                 or after.get("pass") is not True or after.get("reproduced") is not False):
        return {"status": "inconclusive"}
    return data


def latest(api, default, target):
    runs = api(f"/actions/workflows/{WORKFLOW}/runs?event=workflow_dispatch&per_page=100")
    title = f"Verify PR #{target['number']} at {target['head']}"
    for run in runs["workflow_runs"]:
        if (run["display_title"] != title or run["head_branch"] != default or run["path"] != WORKFLOW_PATH
                or run["event"] != "workflow_dispatch" or run["repository"]["id"] != target["repository"]):
            continue
        if run["head_sha"] != ref(api, default):
            return {"status": "outdated"}
        if run["status"] != "completed":
            return {"status": run["status"]}
        name = f"verify-fix-{run['id']}-{run['run_attempt']}"
        files = api(f"/actions/runs/{run['id']}/artifacts")["artifacts"]
        matches = [f for f in files if f["name"] == name and not f["expired"]]
        if len(matches) != 1:
            return {"status": "inconclusive"}
        return validate_evidence(target, run, download(api, matches[0]["id"]))
    return {"status": "not_run"}


def protection(api, default, repository):
    """Describe only the latest push check at the current default SHA, never infer enforcement."""
    try:
        sha = ref(api, default)
        runs = api("/actions/workflows/regression.yml/runs?event=push&head_sha=" + sha)["workflow_runs"]
        for run in runs:
            if (run["head_sha"] == sha and run["head_branch"] == default and run["event"] == "push"
                    and run["path"] == ".github/workflows/regression.yml" and run["repository"]["id"] == repository):
                return dict(branch=default, sha=sha, run=run["id"], status=run["conclusion"] or run["status"])
        return dict(branch=default, status="not_run", sha=sha)
    except (Problem, httpx.HTTPError, KeyError, TypeError, ValueError):
        return dict(branch=default, status="unavailable")


def inspect(access, payload):
    number = payload.get("number")
    if type(number) is not int or number <= 0:
        raise Problem("Enter a valid PR number.")
    dispatch = payload["action"] == "dispatch"
    permissions = dict(contents="read", pull_requests="read")
    if dispatch:
        permissions["actions"] = "write"
    api = access.client(permissions)
    pull = api(f"/pulls/{number}")
    base, head = pull["base"]["sha"], pull["head"]["sha"]
    if (pull["state"] != "open" or pull["base"]["repo"]["id"] != access.repository["id"]
            or (pull["head"]["repo"] or {}).get("id") != access.repository["id"]
            or not OID.fullmatch(base) or not OID.fullmatch(head)):
        raise Problem("Choose an open PR in the installed repository.", 409)
    scenario = next((k for k, t in TARGETS.items() if pull["base"]["ref"] == "demo/" + t.directory), None)
    target = dict(repository=access.repository["id"], number=number, base=base, head=head, scenario=scenario)
    if "caseId" in payload and (base != payload.get("expectedBase") or scenario != payload.get("expectedCase")):
        raise Problem("This pull request no longer matches the verified case.", 409)
    default = access.repository["default_branch"]
    if dispatch:
        if not scenario or payload.get("base") != base or payload.get("head") != head or payload.get("approve") is not True:
            raise Problem("Review the exact supported revisions before dispatch.", 409)
        api(f"/actions/workflows/{WORKFLOW}/dispatches",
            dict(ref=default, inputs=dict(pr=str(number), base=base, head=head, scenario=scenario)))
        return dict(target, verification={"status": "requested"})
    review = retrieve(api, access.repository["full_name"], number, head)
    gate = None
    verification = {"status": "unsupported"}
    if scenario:
        try:
            reader = access.client(dict(permissions, actions="read"))
            verification = latest(reader, default, target)
            if "caseId" in payload and verification["status"] == "verified":
                gate = protection(reader, default, target["repository"])
        except Problem as exc:
            verification = {"status": "inconclusive", "reason": "Actions access unavailable" if exc.status in (401,403,422)
                            else "Evidence unavailable"}
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            verification = {"status": "inconclusive"}
    if ("caseId" in payload and verification["status"] == "verified"
            and verification.get("candidateSha256") != payload.get("expectedCandidate")):
        raise Problem("The remote repair differs from the locally verified revision.", 409)
    snapshot = dict(target, review=review, verification=verification)
    if gate:
        snapshot["protection"] = gate
    if payload["action"] != "correction":
        try:
            snapshot["packet"] = material(api, pull, snapshot)
        except (Problem, KeyError, ValueError, TypeError, httpx.HTTPError):
            snapshot["packet"] = {"blockers": ["Could not validate the full change set."]}
    fresh = api(f"/pulls/{number}")
    if (pull.get("body") != fresh.get("body") or fresh["state"] != "open" or fresh["base"]["sha"] != base or fresh["head"]["sha"] != head
            or (scenario and not matches_revision(fresh, target))):
        raise Problem("Pull request changed. Refresh the review.", 409)
    if payload["action"] == "correction":
        if payload.get("head") != head:
            raise Problem("Review changed. Refresh before requesting a correction.", 409)
        return {"guidance": correction_request(review, head, payload.get("finding"))}
    if getattr(access, "read_only", False):
        return snapshot
    return checkpoint(access, snapshot, payload)
