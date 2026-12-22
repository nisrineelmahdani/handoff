"""Model replies below are test inputs. The reviewed contract and worker are real."""
import json
import pytest
from fastapi.testclient import TestClient

from backend.developer import TARGETS
from backend.incidents.repairs import repair
from backend.incidents.workspace import Workspace
from backend.main import app
from backend.pipeline import worker
from backend.pipeline.store import Store


def reply(desk, result):
    desk.handle("complete", dict(token=desk.pending["id"], value=result))


def model(replacement):
    return json.dumps(dict(hypothesis="Missing guard", change="Reuse record", verify="Check IDs",
                           test="Deliver twice", replacement=replacement))


def intake(mode="On-device"):
    desk = Workspace(device=True, online=True, cloud_ready=True)
    desk.handle("mode", mode)
    desk.handle("sample", "Duplicate webhook")
    desk.handle("preview")
    return desk


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("HANDOFF_PIPELINE_DB", str(tmp_path / "model.db"))
    origin = "http://localhost:3000"
    with TestClient(app, base_url=origin, headers={"origin":origin,"accept":"application/json"}) as api:
        yield api


def context(client, case="webhook"):
    return client.get("/pipeline/workspace/context/" + case).json()


@pytest.mark.parametrize("case", list(TARGETS))
def test_only_exact_model_patch_reaches_reviewed_worker(client, case):
    desk = Workspace(device=True)
    desk.begin_case(case)
    data = context(client, case)
    reply(desk, data)
    assert desk.effects[0]["operation"] == "device"
    assert "contracts" not in json.loads(desk.effects[0]["payload"])
    reply(desk, model(repair(case, data["source"]["excerpt"])))
    effect = desk.effects[0]
    assert effect["path"] == "start/" + case + "?contract=" + data["contracts"][0]
    run = client.post("/pipeline/" + effect["path"]).json()
    desk.handle("pipeline", dict(token=effect["token"], result=run))
    assert desk.insight["accepted"] and not run["verification"]
    store = Store()
    for _ in range(3):
        assert worker.tick(store)
    verified = store.read(run["id"])
    assert verified.current() and verified.contract == desk.insight["contract"]
    assert not verified.approval


def test_untrusted_change_is_never_executed(client):
    desk = intake()
    reply(desk, context(client))
    reply(desk, model("throw Error('unknown')"))
    assert desk.incoming["patch"] and not desk.incoming["accepted"]
    assert desk.effects[0]["path"] == "start/webhook" and desk.effects[0]["form"] == {}
    assert client.get("/pipeline/workspace/context/unknown").status_code == 404


def test_hybrid_requires_consent_and_rejects_late_responses(client):
    desk = intake("Hybrid")
    reply(desk, context(client))
    desk.handle("consent-model")
    assert not desk.effects
    reply(desk, None)
    assert desk.intake["review"] and not desk.effects
    preview = desk.intake["payload"]
    desk.handle("consent-model")
    effect, = desk.effects
    assert effect["operation"] == "cloud" and effect["payload"] == preview
    desk.handle("cancel-model")
    desk.handle("complete", dict(token=effect["token"], value=model("bad")))
    assert not desk.effects and not desk.run and not desk.intake


def test_cloud_unavailable_never_sends(client):
    desk = intake("Cloud")
    desk.cloud_ready = False
    reply(desk, context(client))
    desk.handle("consent-model")
    assert not desk.effects
    desk.handle("local-only")
    assert desk.effects[0]["path"] == "start/webhook"


def test_general_incident_masked_cloud_proposal():
    desk = Workspace(online=True, cloud_ready=True)
    desk.handle("mode", "Cloud")
    desk.handle("logs", "POST /api/parse 500\nAuthorization: Bearer private-marker")
    desk.handle("preview")
    desk.handle("accept-masks")
    desk.handle("path", "src/parser.py")
    desk.handle("excerpt", "def parse(x): return int(x)")
    desk.handle("analyze-masked")
    assert desk.intake["review"] and "private-marker" not in desk.intake["payload"]
    desk.handle("consent-model")
    reply(desk, model("def parse(x): return int(x or 0)"))
    assert desk.repair["patch"] and "Cloud" in desk.repair["origin"]
    assert desk.can_fix and not desk.contract and not desk.run


def test_hybrid_unmatched_patch_kept_for_inspection_only(client):
    desk = intake("Hybrid")
    reply(desk, context(client))
    reply(desk, model("not a reviewed change"))
    assert desk.intake["review"] and not desk.effects
    desk.handle("local-only")
    assert desk.incoming["origin"].startswith("Gemini Nano")
    assert not desk.incoming["accepted"]
    assert desk.effects[0]["path"] == "start/webhook"


def test_invalid_response_cannot_claim_verification(client):
    desk = intake()
    reply(desk, context(client))
    reply(desk, '{"status":"verified","score":5}')
    assert "rejected" in desk.incoming["notice"]
    assert desk.effects[0]["path"] == "start/webhook" and not desk.run


@pytest.mark.parametrize("phase,detail", [
    ("missing", "Prompt API is missing"),
    ("availability", "check model availability"),
    ("unavailable", "reports the model unavailable"),
    ("initialization", "initialization failed"),
    ("download", "download did not finish"),
    ("inference", "Inference failed"),
    ("empty", "empty response"),
])
def test_nano_failure_stage_survives_adapter_boundary(client, phase, detail):
    desk = intake()
    reply(desk, context(client))
    desk.handle("complete", dict(token=desk.pending["id"], failure=phase))
    assert detail in desk.incoming["notice"]
    assert desk.effects[0]["path"] == "start/webhook"
    assert "contract" not in desk.incoming


@pytest.mark.parametrize("response,detail", [
    ("not JSON", "JSON could not be parsed"),
    ('{"hypothesis":"incomplete"}', "Python rejected"),
])
def test_nano_response_failure_does_not_claim_model_unavailable(client, response, detail):
    desk = intake()
    reply(desk, context(client))
    schema = desk.effects[0]["schema"]
    assert set(schema["required"]) == {"hypothesis", "verify", "change", "test", "replacement"}
    reply(desk, response)
    assert detail in desk.incoming["notice"]
    assert "unavailable" not in desk.incoming["notice"]
    assert desk.effects[0]["form"] == {}
