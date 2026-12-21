import pytest
from fastapi.testclient import TestClient

from backend.developer import ROOT, TARGETS
from backend.incidents.ai import local_repair, contract_id
from backend.main import app
from backend.pipeline import worker
from backend.pipeline.store import Store
from backend.pipeline.model import Stage


@pytest.mark.parametrize("case", TARGETS)
def test_browser_patch_and_worker_are_bound(case, monkeypatch, tmp_path):
    monkeypatch.setenv("HANDOFF_PIPELINE_DB", str(tmp_path / "qa.db"))
    target = TARGETS[case]
    logs = (ROOT / target.path).with_name("incident.log").read_text()
    proposal = local_repair(logs, target.path, target.original.decode())
    contract = proposal["contract"]
    origin = "http://localhost:3000"
    with TestClient(app, base_url=origin, headers={"origin": origin}) as client:
        catalog = client.get("/pipeline/contracts").json()
        assert catalog[contract] == case
        assert contract_id(proposal["patch"] + " ") not in catalog
        url = "/pipeline/start/" + case + "?contract="
        assert client.post(url + "a"*64).status_code == 409
        run = client.post(url + contract)
        assert contract in run.text
        store = Store()
        assert worker.tick(store) and worker.tick(store)
        item = store.read(run.url.path.split("/")[-1])
        assert item.stage == Stage.PREPARED
        assert item.proposal["patch"] == proposal["patch"]


def test_expired_patch_stops_before_execution(tmp_path, monkeypatch):
    monkeypatch.setenv("HANDOFF_PIPELINE_DB", str(tmp_path / "qa.db"))
    store = Store()
    run = store.create("profile", "a"*64)
    assert worker.tick(store) and worker.tick(store)
    assert store.read(run.id).stage == Stage.OUTDATED
    assert not worker.tick(store)
