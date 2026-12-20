import io
import json
import zipfile
from types import SimpleNamespace

import pytest

from backend.github import actions
from backend.github.auth import Problem
from backend.github.reviews import BOT, correction_request, parse_review
from backend.verification.native import PINNED

HEAD = "a" * 40
BASE = "b" * 40
USER = dict(login=BOT, type="Bot")
TARGET = dict(head=HEAD, base=BASE, repository=123, number=3, scenario="checkout")
RUN = dict(id=42, run_attempt=1, head_sha="c" * 40, conclusion="success")


def summary(head, score=3):
    return dict(user=USER, body=f"<!-- greptile_summary -->\nConfidence Score: {score}/5\n"
                f"Last reviewed commit: [fix](https://github.com/o/r/commit/{head})")


def test_only_current_bot_results():
    comment = dict(user=USER, body="Check empty input", commit_id=HEAD, id=42, path="a.py")
    result = parse_review("o/r", HEAD, [summary(HEAD)], [comment], {})
    assert result["score"] == 3 and result["pending"] == 1
    assert "Check empty input" in correction_request(result, HEAD, 42)
    with pytest.raises(Problem):
        correction_request(result, BASE, 42)
    assert parse_review("o/r", HEAD, [], [], {})["score"] is None
    assert parse_review("o/r", HEAD, [summary(BASE)], [], {})["status"] == "outdated"
    spoof = summary(HEAD) | {"user": {"login": BOT, "type": "User"}}
    assert parse_review("o/r", HEAD, [spoof], [], {})["score"] is None
    assert parse_review("o/r", HEAD, [summary(HEAD)], [comment], {42: True})["pending"] == 0


def artifact():
    base, fixed, test = PINNED["checkout"]
    return dict(TARGET, version=1, run="42", attempt="1", workflowSha=RUN["head_sha"],
                testPath=actions.TARGETS["checkout"].test_path, status="verified",
                originalSha256=base, candidateSha256=fixed, testSha256=test,
                before={"controls": True, "pass": False, "reproduced": True},
                after={"controls": True, "pass": True, "reproduced": False})


@pytest.mark.parametrize("field", ["head", "base", "number", "repository", "workflowSha", "attempt",
                                   "testSha256", "candidateSha256", "testPath", "before", "after"])
def test_artifact_binding(field):
    valid = artifact()
    assert actions.validate_evidence(TARGET, RUN, valid)["status"] == "verified"
    valid[field] = "other"
    assert actions.validate_evidence(TARGET, RUN, valid)["status"] != "verified"


def test_artifact_archive():
    for filename in ("verify-fix-evidence.json", "../bad"):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as archive:
            archive.writestr(filename, json.dumps(artifact()))
        if filename.startswith("."):
            with pytest.raises(Problem):
                actions.extract_archive(data.getvalue())
        else:
            assert actions.extract_archive(data.getvalue()) == artifact()


def test_dispatch_and_refresh(monkeypatch):
    writes = []
    repo = {"id": 123, "full_name": "o/r", "default_branch": "main"}
    pull = dict(state="open", number=3, head=dict(sha=HEAD, repo=repo),
                base=dict(sha=BASE, ref="demo/checkout-504-409", repo=repo))

    def api(path, data=None):
        if data:
            writes.append((path, data))
            return {}
        if path == "/pulls/3":
            return pull
        if path.startswith("/actions/workflows/"):
            return dict(workflow_runs=[dict(RUN, display_title=f"Verify PR #3 at {HEAD}",
                        head_branch="main", path=actions.WORKFLOW_PATH, event="workflow_dispatch",
                        repository=repo, status="completed")])
        if path.startswith("/git/ref"):
            return {"object": {"sha": RUN["head_sha"]}}
        if path.endswith("/artifacts"):
            return dict(artifacts=[dict(name="verify-fix-42-1", expired=False, id=4)])
        if path.startswith("/issues/"):
            return [summary(HEAD)]
        return []

    monkeypatch.setattr(actions, "download", lambda api, identifier: artifact())
    access = SimpleNamespace(client=lambda permissions: api, repository=repo)
    request = dict(TARGET, action="dispatch")
    with pytest.raises(Problem):
        actions.inspect(access, request)
    assert not writes
    actions.inspect(access, request | dict(approve=True))
    assert writes[0][1]["inputs"]["head"] == HEAD
    result = actions.inspect(access, dict(number=3, action="inspect"))
    assert result["review"]["score"] == 3 and result["verification"]["status"] == "verified"
    assert len(writes) == 1
