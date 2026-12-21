"""Read exact GitHub blobs and emit the version 1 Actions evidence contract."""

import base64
import json
import os
import re
from http.client import HTTPException
from pathlib import Path
from urllib.request import HTTPRedirectHandler, Request, build_opener

from backend.developer import TARGETS
from .native import verify_pair

SOURCE = "demo/duplicate-webhook/webhook.mjs"
TEST = "demo/duplicate-webhook/webhook.test.mjs"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class GitHub:
    def __init__(self, repository, token):
        self.url = f"https://api.github.com/repos/{repository}"
        self.token = token
        self.client = build_opener(NoRedirect)

    def get(self, path):
        request = Request(self.url + path, headers={"Authorization": f"Bearer {self.token}"})
        with self.client.open(request, timeout=15) as response:
            return json.load(response)

    def file(self, path, sha):
        entry = self.get(f"/contents/{path}?ref={sha}")
        if entry["type"] != "file" or entry["encoding"] != "base64" or entry["size"] > 24000:
            raise ValueError("Unsupported file")
        data = base64.b64decode(entry["content"].replace("\n", ""), validate=True)
        if len(data) != entry["size"]:
            raise ValueError("Incorrect blob size")
        return data


def matches_revision(pr, target):
    return (
        pr["state"] == "open" and pr["number"] == target["number"]
        and pr["base"]["repo"]["id"] == target["repository"]
        and (pr["head"]["repo"] or {}).get("id") == target["repository"]
        and pr["base"]["ref"] == "demo/" + TARGETS[target.get("scenario", "webhook")].directory
        and pr["base"]["sha"] == target["base"] and pr["head"]["sha"] == target["head"]
    )


def evaluate(api, target):
    if not 1 <= target["number"] <= 2**53 - 1 or not all(re.fullmatch("[a-f0-9]{40}", target[k]) for k in ("base", "head")):
        raise ValueError("Invalid revision")
    path = f"/pulls/{target['number']}"
    if not matches_revision(api.get(path), target):
        return {"status": "outdated"}
    scenario = target.get("scenario", "webhook")
    contract = TARGETS[scenario]
    result = verify_pair(scenario, api.file(contract.path, target["base"]),
                         api.file(contract.path, target["head"]), api.file(contract.test_path, target["head"]))
    return result if matches_revision(api.get(path), target) else {"status": "outdated"}


def main():
    env = os.environ
    evidence = {
        "version": 1, "repository": int(env["GITHUB_REPOSITORY_ID"]),
        "base": env["BASE"], "head": env["HEAD_SHA"], "workflowSha": env["GITHUB_SHA"],
        "run": env["GITHUB_RUN_ID"], "attempt": env["GITHUB_RUN_ATTEMPT"], "testPath": TEST,
    }
    try:
        evidence["scenario"] = env.get("SCENARIO") or "webhook"
        evidence["testPath"] = TARGETS[evidence["scenario"]].test_path
        evidence["number"] = int(env["PR"])
        result = evaluate(GitHub(env["GITHUB_REPOSITORY"], env["GH_TOKEN"]), evidence)
    except (HTTPException, OSError, ValueError, KeyError, TypeError):
        result = {"status": "inconclusive", "reason": "Could not validate the PR and its files."}
    body = json.dumps(evidence | result, indent=2)
    Path("verify-fix-evidence.json").write_text(body)
    with Path(env["GITHUB_STEP_SUMMARY"]).open("a") as summary:
        summary.write(f"## Verify Fix · {result['status']}\n\n    " + body.replace("\n", "\n    ") + "\n")
    return int(result["status"] != "verified")


if __name__ == "__main__":
    raise SystemExit(main())
