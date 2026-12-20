import os
import subprocess
from hashlib import sha256
from pathlib import Path

import pytest

from backend.verification.engine import CONTRACT, compare, verify
from backend.verification.github import evaluate, matches_revision

BUGGY = b"""export function handleWebhook(records, event) {
  const record = { id: records.length, eventId: event.id };
  records.push(record);
  return record;
}"""
TARGET = {"number": 2, "repository": 10, "base": "a" * 40, "head": "b" * 40}
PR = {"number": 2, "state": "open",
      "base": {"ref": "demo/duplicate-webhook", "repo": {"id": 10}, "sha": TARGET["base"]},
      "head": {"repo": {"id": 10}, "sha": TARGET["head"]}}


@pytest.fixture(scope="session")
def suite():
    content = subprocess.check_output([
        "node", "--input-type=module", "-e",
        'import { webhookTest } from "./scripts/webhook-contract.mjs"; process.stdout.write(webhookTest.content)',
    ])
    assert sha256(content).hexdigest() == CONTRACT
    return content


def test_identical_buggy_handlers(suite):
    assert compare(BUGGY, BUGGY, suite)["status"] == "failed"


@pytest.mark.parametrize("broken", [
    BUGGY.replace(b"const record", b"if (records.length) return records[0]; const record"),
    BUGGY.replace(b"event.id", b"null"),
])
def test_unrelated_failure_or_suppressed_event(suite, broken):
    assert compare(BUGGY, broken, suite)["status"] == "failed"
    assert compare(broken, BUGGY, suite)["status"] == "inconclusive"


def test_unapproved_sources_and_test_changes(suite):
    assert verify(BUGGY, BUGGY, suite)["status"] == "inconclusive"
    for changed in (b"", suite.replace(b"test(", b"test.skip("), suite + b"// changed"):
        assert compare(BUGGY, BUGGY, changed)["status"] == "inconclusive"


@pytest.mark.parametrize("invalid", [b"export {", b'import "./missing.mjs";', BUGGY + b"while(true){}"],
                         ids=["syntax", "missing-import", "timeout"])
def test_runtime_errors(suite, invalid):
    for args in [(invalid, BUGGY), (BUGGY, invalid)]:
        assert compare(*args, suite, timeout=0.75)["status"] == "inconclusive"


def test_missing_node(suite, monkeypatch):
    monkeypatch.setenv("PATH", "")
    assert compare(BUGGY, BUGGY, suite)["status"] == "inconclusive"


def test_revision_identity():
    assert matches_revision(PR, TARGET)
    for change in [{"base": "c"}, {"head": "c"}, {"number": 3}, {"repository": 11}]:
        assert not matches_revision(PR, TARGET | change)
    assert not matches_revision(PR | {"state": "closed"}, TARGET)
    assert not matches_revision(PR | {"head": {"repo": None}}, TARGET)


def test_changed_head_discards_result(suite):
    class MovingPull:
        reads = 0

        def get(self, path):
            self.reads += 1
            return PR if self.reads == 1 else PR | {"head": PR["head"] | {"sha": "c" * 40}}

        def file(self, path, sha):
            return suite if path.endswith(".test.mjs") else BUGGY

    assert evaluate(MovingPull(), TARGET) == {"status": "outdated"}


@pytest.fixture(scope="session")
def handlers():
    if os.getenv("DEMO_SOURCES"):
        root = Path(os.environ["DEMO_SOURCES"])
        return (root / "before/webhook.mjs").read_bytes(), (root / "after/webhook.mjs").read_bytes()
    # The reviewed public fix removed the leading documentation comment.
    from backend.developer import TARGETS, ROOT
    from backend.verification.engine import REVIEWED
    target = TARGETS["webhook"]
    after = (ROOT / target.path).read_bytes().removeprefix(
        b"// Node.js module. Tests can use the built-in node:test runner.\n")
    assert sha256(after).hexdigest() == REVIEWED
    return target.original, after


def test_original_github_handlers(suite, handlers):
    before, after = handlers
    result = verify(before, after, suite)
    print(result)
    assert result["status"] == "verified"
    assert result["before"] == dict(records=2, controls=True, reproduced=True, **{"pass": False})
    assert result["after"] == dict(records=1, controls=True, reproduced=False, **{"pass": True})
    assert compare(after, after, suite)["status"] == "not_reproduced"


def test_invalid_dispatch_writes_inconclusive_artifact(tmp_path, monkeypatch):
    import json
    from backend.verification.github import main

    monkeypatch.chdir(tmp_path)
    for key, value in {
        "GITHUB_REPOSITORY_ID": "10", "BASE": "bad", "HEAD_SHA": TARGET["head"],
        "GITHUB_SHA": "c" * 40, "GITHUB_RUN_ID": "9", "GITHUB_RUN_ATTEMPT": "2",
        "GITHUB_REPOSITORY": "owner/repo", "PR": "2", "GH_TOKEN": "secret-test-marker",
        "GITHUB_STEP_SUMMARY": "summary",
    }.items():
        monkeypatch.setenv(key, value)
    assert main() == 1
    body = Path("verify-fix-evidence.json").read_text()
    assert json.loads(body)["status"] == "inconclusive"
    assert "inconclusive" in Path("summary").read_text()
    assert "secret-test-marker" not in body


@pytest.mark.parametrize("interrupted", [False, True])
def test_dispatch_evidence(tmp_path, monkeypatch, suite, interrupted, handlers):
    import base64
    import json
    from http.client import IncompleteRead

    from backend.verification.github import GitHub, SOURCE, TEST, main

    before, after = handlers
    monkeypatch.chdir(tmp_path)
    for key, value in {
        "GITHUB_REPOSITORY_ID": "10", "BASE": TARGET["base"], "HEAD_SHA": TARGET["head"],
        "GITHUB_SHA": "c" * 40, "GITHUB_RUN_ID": "9", "GITHUB_RUN_ATTEMPT": "2",
        "GITHUB_REPOSITORY": "owner/repo", "PR": "2", "GH_TOKEN": "secret-test-marker",
        "GITHUB_STEP_SUMMARY": "summary",
    }.items():
        monkeypatch.setenv(key, value)

    reads = []

    def get(self, path):
        if interrupted:
            raise IncompleteRead(b"secret-test-marker")
        if path == "/pulls/2":
            reads.append(path)
            return PR
        blob = {
            f"/contents/{SOURCE}?ref={TARGET['base']}": before,
            f"/contents/{SOURCE}?ref={TARGET['head']}": after,
            f"/contents/{TEST}?ref={TARGET['head']}": suite,
        }[path]
        return {"type": "file", "encoding": "base64", "size": len(blob),
                "content": base64.encodebytes(blob).decode()}

    monkeypatch.setattr(GitHub, "get", get)
    assert main() == int(interrupted)
    body = Path("verify-fix-evidence.json").read_text()
    summary = Path("summary").read_text()
    assert "secret-test-marker" not in body + summary
    artifact = json.loads(body)
    assert artifact.items() >= (TARGET | {"version": 1, "run": "9", "attempt": "2",
                                          "workflowSha": "c" * 40, "testPath": TEST}).items()
    status = "inconclusive" if interrupted else "verified"
    assert artifact["status"] == status and status in summary
    if not interrupted:
        assert len(reads) == 2
        assert artifact["testSha256"] == CONTRACT
        assert artifact["before"]["records"] == 2
        assert artifact["after"]["records"] == 1
