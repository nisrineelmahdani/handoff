import re

import pytest
from fastapi.testclient import TestClient

from backend.developer import TARGETS
from backend.main import app
from backend.pipeline import worker
from backend.pipeline.model import Stage
from backend.pipeline.store import Store, Conflict


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("HANDOFF_PIPELINE_DB", str(tmp_path / "pipeline.db"))
    return Store()


def drain(store):
    for _ in range(8):
        if not worker.tick(store):
            return
    pytest.fail("Worker did not reach a checkpoint")


@pytest.mark.parametrize("scenario", TARGETS)
def test_simulated_approval_flow(store, scenario):
    origin = "http://localhost:3000"
    with TestClient(app, base_url=origin, headers={"origin": origin}) as client:
        start = client.post("/pipeline/start/" + scenario)
        assert start.status_code == 200
        path = start.url.path
        identifier = path.split("/")[-1]
        drain(store)
        run = store.read(identifier)
        assert run.stage == Stage.VERIFIED
        assert run.current()
        assert run.proposal["locations"] and run.analysis["confirmed"]
        assert run.review is None and run.protection is None
        bad = {"revision": run.revision, "action": "approve-protection"}
        assert client.post(path, data=bad).status_code == 409
        for action in ("approve-draft", "approve-protection"):
            body = client.get(path).text
            revision = re.search('name="revision" value="(\\d+)"', body)[1]
            form = dict(revision=revision, action=action)
            assert client.post(path, data=form, headers={"Origin": "https://not.local"}).status_code == 403
            assert client.post(path, data=form).status_code == 200
            assert client.post(path, data=form).status_code == 409
            drain(store)
            if action == "approve-draft":
                run = store.read(identifier)
                assert run.stage == Stage.REVIEW
                assert run.review["provider"] == "Mock Greptile"
                assert not run.protection
        done = store.read(identifier)
        assert done.stage == Stage.COMPLETE
        assert done.protection["reintroduced"]["status"] == "failed"
        assert done.protection["protected"]["status"] == "verified"


def test_cancel_disallows_stale_worker_and_can_restart(store):
    created = store.create("profile")
    job = store.claim()
    cancelled = store.action(created.id, job.revision, "cancel")
    worker.advance(job)
    with pytest.raises(Conflict):
        store.save(job)
    assert not worker.tick(store)
    new = store.action(created.id, cancelled.revision, "retry")
    assert new.attempt == 2 and new.stage == Stage.RECEIVED


def test_changed_patch_invalidates_approval(store):
    created = store.create("webhook")
    drain(store)
    run = store.read(created.id)
    run.proposal["content"] += " "
    run.act("approve-draft")
    assert run.stage == Stage.OUTDATED and not run.approval


def test_unknown_outcome_stops_before_approval(store, monkeypatch):
    monkeypatch.setattr(worker, "verify_pair", lambda *args: {"status": "inconclusive"})
    run = store.create("checkout")
    drain(store)
    failed = store.read(run.id)
    assert failed.stage == Stage.FAILED
    with pytest.raises(ValueError):
        failed.act("approve-draft")


def test_unresolved_findings_block_final_checkpoint(store):
    created = store.create("profile")
    drain(store)
    run = store.read(created.id)
    store.action(run.id, run.revision, "approve-draft")
    drain(store)
    pending = store.read(run.id)
    pending.review["pending"] = 1
    with pytest.raises(ValueError):
        pending.act("approve-protection")
