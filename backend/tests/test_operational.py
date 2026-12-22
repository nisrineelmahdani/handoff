"""Workspace integration with real worker transitions and no external writes."""
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.developer import ROOT, TARGETS
from backend.github.auth import Problem
from backend.incidents.workspace import WEBHOOK, Workspace
from backend.main import app
from backend.pipeline import linked, worker
from backend.pipeline.model import Stage
from backend.pipeline.store import Store


@pytest.fixture
def database(tmp_path, monkeypatch):
    monkeypatch.setenv("HANDOFF_PIPELINE_DB", str(tmp_path / "test.db"))
    return Store()


def verified(database):
    run = database.create("webhook")
    for _ in range(3):
        assert worker.tick(database)
    run = database.read(run.id)
    assert run.stage == Stage.VERIFIED and run.current()
    return run


def test_demo_is_explicit_and_local():
    assert WEBHOOK == (ROOT / "demo/duplicate-webhook/incident.log").read_text()
    desk = Workspace()
    desk.handle("sample", "Duplicate webhook")
    desk.handle("preview")
    effect = desk.effects[0]
    assert effect["path"] == "start/webhook" and effect["form"] == {}
    assert "evt_1" not in json.dumps(effect)
    desk.handle("back")
    desk.handle("pipeline", dict(token=effect["token"], result={"id": "late"}))
    assert not desk.run
    desk.handle("logs", WEBHOOK + "private-marker")
    desk.handle("preview")
    assert desk.stage == "mask"
    assert not any(e["operation"] == "pipeline" for e in desk.effects)


def test_snapshot_recovery_and_versioned_decision(database):
    url = "http://localhost:3000"
    with TestClient(app, base_url=url, headers={"origin":url, "accept":"application/json"}) as client:
        assert client.get("/pipeline/workspace/recent").json() == []
        r = client.post("/pipeline/start/webhook").json()
        assert r["active"] and r["state"] == "RECEIVED"
        path = "/pipeline/" + r["id"]
        assert client.post(path, data={"revision":0, "action":"approve-draft"}).status_code == 409
        assert client.post(path, data={"revision":0, "action":"cancel"}).json()["state"] == "CANCELLED"
        assert client.post(path, data={"revision":0, "action":"retry"}).status_code == 409
        retry = client.post(path, data={"revision":1, "action":"retry"}).json()
        assert retry["attempt"] == 2 and retry["attempts"][0]["stage"] == "Cancelled"
        assert client.get(path).json()["revision"] == retry["revision"]
        assert client.post(path, headers={"origin":"https://other.invalid"}).status_code == 403


def test_link_requires_current_local_evidence(database, monkeypatch):
    run = verified(database)
    access = SimpleNamespace(repository={"id":7,"full_name":"owner/repo"}, user={"id":2})
    data = dict(caseId=run.id, revision=run.revision, action="review")
    writes = []

    def github(access, request):
        if request["action"] == "fetch":
            return dict(sha="a"*40, excerpt=TARGETS["webhook"].original.decode())
        assert request["patch"] == run.proposal["patch"]
        if request["action"] == "review":
            return dict(proof="signed", diff="preview")
        assert request["proof"] == "signed"
        writes.append(request)
        return {"url":"https://github.com/owner/repo/pull/12"}

    monkeypatch.setattr(linked.pulls, "handle", github)
    assert linked.linked(access, data)["preview"]["proof"] == "signed"
    with pytest.raises(Problem):
        linked.linked(access, dict(data, action="open"))
    assert not writes
    opened = linked.linked(access, dict(data, action="open", approve=True, proof="signed"))
    assert opened["remote"]["number"] == 12 and len(writes) == 1
    with pytest.raises(Problem):
        linked.linked(access, dict(data, action="open", approve=True, proof="signed"))
    assert len(writes) == 1
    assert "signed" not in database.read(run.id).model_dump_json()
    with pytest.raises(ValueError):
        database.action(run.id, opened["revision"], "approve-draft")

    def inspect(access, request):
        assert request["number"] == 12 and request["expectedBase"] == "a"*40
        assert request["expectedCandidate"] == run.verification["candidateSha256"]
        return dict(number=12, scenario="webhook", base="a"*40, head="b"*40,
                    verification=dict(status="inconclusive"), review=dict(status="unavailable",pending=0,findings=[]))

    monkeypatch.setattr(linked.actions, "inspect", inspect)
    actual = linked.linked(access, dict(data, action="inspect", revision=opened["revision"], number=999))
    assert actual["remote"]["verification"] == "inconclusive"
    assert not actual["remote"]["decision"]
    assert database.read(run.id).remote == actual["remote"]


def test_mock_review_never_unlocks_live_approval(database):
    run = verified(database)
    database.action(run.id, run.revision, "approve-draft")
    assert worker.tick(database)
    current = database.read(run.id)
    assert current.review_ready()
    with pytest.raises(Problem):
        linked.linked(None, dict(caseId=run.id, revision=current.revision, action="approve-final", approve=True))


def test_linked_approval_rechecks_remote_evidence(database, monkeypatch):
    """Exercise the real approval proof, with the remote APIs replaced by local data."""
    run = verified(database)
    base, head = "a"*40, "b"*40
    repo = dict(full_name="owner/repo", id=1, default_branch="main")
    run.remote = dict(repository=1, base=base, number=9, evidence=run.review_digest,
                      url="https://github.com/owner/repo/pull/9")
    run.checkpoint(Stage.LINKED, "Test fixture")
    run = database.save(run)
    target = TARGETS["webhook"]
    pull = dict(state="open", number=9, base=dict(sha=base, repo=repo, ref="demo/duplicate-webhook"),
                head=dict(sha=head, repo=repo), body="Reviewed incident")
    dispatches = []

    def github(path, body=None):
        if path == "/git/ref/heads/main":
            return {"object":{"sha":"e"*40}}
        if path.startswith("/actions/workflows/regression.yml/runs?"):
            return {"workflow_runs":[]}
        if path == "/pulls/9":
            return pull
        if path.startswith("/compare/"):
            return {"files":[dict(filename=target.path, patch="+return existing")]}
        assert path == "/actions/workflows/verify-fix.yml/dispatches"
        dispatches.append(body)

    from backend.pipeline import approval
    access = SimpleNamespace(repository=repo, user={"id":42,"login":"operator"},
                             config=SimpleNamespace(secret=b"fixture"), client=lambda scope:github)
    evidence = dict(run.verification, run="10", attempt="1", workflowSha="e"*40)
    review = dict(status="reviewed", head=head, score=4, pending=0, findings=[])
    monkeypatch.setattr(linked.actions, "latest", lambda *_:evidence)
    monkeypatch.setattr(linked.actions, "retrieve", lambda *_:review)
    monkeypatch.setattr(approval, "read_file", lambda api, sha, path: (None,None,
                        run.proposal["content"] if path == target.path else run.proposal["test"]))

    def send(action, **values):
        return linked.linked(access, dict(caseId=run.id, revision=database.read(run.id).revision,
                                         action=action, **values))

    with pytest.raises(Problem):
        send("dispatch", base=base, head=head)
    assert not dispatches
    result = send("dispatch", base=base, head=head, approve=True)
    assert result["remote"]["verification"] == "requested" and len(dispatches) == 1
    panel = send("inspect")["panel"]
    request = next(row["request"] for row in panel if row.get("request",{}).get("action")=="approve-final")
    review["pending"] = 1
    with pytest.raises(Problem):
        send(**request)
    review["pending"] = 0
    assert send(**request)["remote"]["decision"]["merged"] is False
    assert send("inspect")["remote"]["decision"]["head"] == head
    review["pending"] = 1
    assert send("inspect")["remote"]["decision"] is None
    evidence["candidateSha256"] = "0"*64
    with pytest.raises(Problem, match="differs"):
        send("inspect")
    pull["base"]["sha"] = "d"*40
    with pytest.raises(Problem, match="no longer matches"):
        send("inspect")


def test_running_requires_live_revision_lease(database):
    from backend.pipeline.views import snapshot
    queued = database.create("profile")
    running = database.claim()
    assert not json.loads(snapshot(queued).body)["running"]
    assert json.loads(snapshot(running).body)["running"]
    database.action(running.id, running.revision, "cancel")
    assert not json.loads(snapshot(running).body)["running"]
