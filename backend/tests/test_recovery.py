"""Use fresh Store objects at each boundary, as after an operator restart."""

from pathlib import Path

import pytest

from backend.pipeline import worker
from backend.pipeline.model import Stage
from backend.pipeline.store import Store, Conflict
from backend.pipeline.views import display


@pytest.fixture
def db(tmp_path):
    return tmp_path / "desk.db"


def finish_work(db, identifier):
    for _ in range(8):
        if not worker.tick(Store(db)):
            return Store(db).read(identifier)
    pytest.fail("Worker did not stop at an approval or failure")


def verified(db):
    created = Store(db).create("profile")
    item = finish_work(db, created.id)
    assert item.stage == Stage.VERIFIED
    return item


def test_expired_lease_recovery_and_stale_writer(db, monkeypatch):
    created = Store(db).create("profile")
    old = Store(db).claim()
    assert not Store(db).claim()
    monkeypatch.setattr("backend.pipeline.store.time.time", lambda: 10**10)
    recovered = finish_work(db, created.id)
    assert recovered.stage == Stage.VERIFIED and recovered.current()
    worker.advance(old)
    with pytest.raises(Conflict):
        Store(db).save(old)
    assert Store(db).recent()[0][0] == created.id


@pytest.mark.parametrize("after_review", [False, True])
def test_rejection_is_durable_and_retry_replaces_evidence(db, after_review):
    item = verified(db)
    if after_review:
        Store(db).action(item.id, item.revision, "approve-draft")
        item = finish_work(db, item.id)
    rejected = Store(db).action(item.id, item.revision, "reject")
    assert Store(db).read(item.id).stage == Stage.REJECTED
    assert not worker.tick(Store(db))
    with pytest.raises(Conflict):
        Store(db).action(item.id, item.revision, "approve-draft")
    fresh = Store(db).action(item.id, rejected.revision, "retry")
    assert fresh.attempt == 2 and fresh.stage == Stage.RECEIVED
    assert not any((fresh.verification, fresh.approval, fresh.review, fresh.decision, fresh.protection))


def test_review_change_after_approval_blocks_protection(db):
    item = verified(db)
    Store(db).action(item.id, item.revision, "approve-draft")
    review = finish_work(db, item.id)
    approved = Store(db).action(item.id, review.revision, "approve-protection")
    approved.review["findings"] = [{"resolved": None}]
    Store(db).save(approved)
    result = finish_work(db, item.id)
    assert result.stage == Stage.OUTDATED and result.protection is None


def test_changed_incident_disables_stale_approval_and_allows_retry(db, monkeypatch):
    item = verified(db)
    read = Path.read_bytes
    monkeypatch.setattr(Path, "read_bytes", lambda self: b"new incident" if self.name == "incident.log" else read(self))
    html = display(item).body.decode()
    assert "outdated" in html and "Approve mock draft" not in html
    assert Store(db).action(item.id, item.revision, "retry").stage == Stage.RECEIVED


def test_incorrect_suite_cannot_be_approved(db):
    item = Store(db).create("checkout")
    assert worker.tick(Store(db)) and worker.tick(Store(db))
    item = Store(db).read(item.id)
    item.proposal["test"] += "changed"
    Store(db).save(item)
    stopped = finish_work(db, item.id)
    assert stopped.stage == Stage.FAILED
    assert stopped.verification["status"] == "inconclusive"
    assert "Approve mock draft" not in display(stopped).body.decode()


def test_template_escapes_report_and_handles_failed_run(db):
    item = Store(db).create("webhook")
    item.report = "<script>alert(1)</script>"
    item.verification = {"status": "inconclusive"}
    item.checkpoint(Stage.FAILED, "Missing result")
    html = display(item).body.decode()
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert "inconclusive" in html and "Retry from incident" in html


@pytest.mark.parametrize("change", ["wrong-patch", "no-controls", "no-reproduction"])
def test_inconsistent_verified_result_cannot_reach_approval(db, monkeypatch, change):
    run = Store(db).create("profile")
    assert worker.tick(Store(db)) and worker.tick(Store(db))
    if change == "wrong-patch":
        prepared = Store(db).read(run.id)
        prepared.proposal["patch"] += "unexpected"
        Store(db).save(prepared)
    else:
        verify = worker.verify_pair
        def incorrect(*args):
            result = verify(*args)
            result["before"]["controls" if change == "no-controls" else "reproduced"] = False
            return result
        monkeypatch.setattr(worker, "verify_pair", incorrect)
    stopped = finish_work(db, run.id)
    assert stopped.stage == Stage.OUTDATED and not stopped.approval
    with pytest.raises(ValueError):
        stopped.act("approve-draft")
