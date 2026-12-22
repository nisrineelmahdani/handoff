"""Local contracts for the service adapters. Never use live credentials in Pytest."""
import json
from types import SimpleNamespace
import pytest

from backend.github import actions, observer, pulls
from backend.github.auth import Problem
from backend.github.reviews import BOT, parse_review
from backend.incidents import ai
from backend.incidents.workspace import Workspace
from backend.local import commands
from backend.pipeline import worker
from backend.pipeline.linked import linked
from backend.pipeline.store import Store
from backend.pipeline.views import snapshot
from backend.developer import TARGETS


@pytest.fixture
def run(tmp_path, monkeypatch):
    monkeypatch.setenv("HANDOFF_PIPELINE_DB", str(tmp_path/"cases.db"))
    store = Store()
    item = store.create("webhook")
    for _ in range(3):
        assert worker.tick(store)
    item = store.read(item.id)
    assert item.current()
    return item


def test_observer_is_opt_in_public_and_read_only(monkeypatch):
    config = SimpleNamespace(origin="http://localhost:3000", repository="owner/demo")
    request = dict(caseId="a",action="attach")
    monkeypatch.delenv("HANDOFF_PUBLIC_EVIDENCE", raising=False)
    with pytest.raises(Problem):
        observer.public_reader(config, request)
    monkeypatch.setenv("HANDOFF_PUBLIC_EVIDENCE","1")
    monkeypatch.delenv("HANDOFF_ACTIONS_READ_TOKEN", raising=False)
    repo = dict(visibility="public", private=True,full_name=config.repository)
    monkeypatch.setattr(observer,"request_json",lambda method,url:repo)
    with pytest.raises(Problem):
        observer.public_reader(config,request)
    repo["private"] = False
    for action in ("dispatch","approve-final","review","open"):
        with pytest.raises(Problem):
            observer.public_reader(config, dict(request,action=action))
    access = observer.public_reader(config,request)
    with pytest.raises(Problem):
        access.client({"actions":"write"})
    monkeypatch.setenv("HANDOFF_ACTIONS_READ_TOKEN","fixture")
    with pytest.raises(Problem):
        access.client({"actions":"read"})("/pulls",{"draft":True})
    monkeypatch.setattr(observer, "github", lambda token, path: dict(repo, visibility="internal"))
    with pytest.raises(Problem):
        observer.public_reader(config, request)
    (_,server),(_,qa),(_,web) = commands(True)
    assert server["HANDOFF_ACTIONS_READ_TOKEN"] == "fixture"
    assert "HANDOFF_ACTIONS_READ_TOKEN" not in qa.keys() | web.keys()


def test_attach_existing_pr_validates_candidate_and_test(run,monkeypatch):
    target = TARGETS["webhook"]
    access = SimpleNamespace(repository={"full_name":"owner/demo","id":1},read_only=True,
                             client=lambda permissions: None)
    monkeypatch.setattr(pulls,"handle",lambda *args: dict(sha="a"*40,excerpt=target.original.decode()))
    review = dict(status="reviewed",head="b"*40,reviewedHead="b"*40,score=4,pending=0,findings=[])
    def inspect(access,request):
        assert request["action"] == "inspect"
        return dict(review=review,verification=run.verification,head=review["head"],base="a"*40,
                    number=9,scenario="webhook")
    monkeypatch.setattr(actions,"inspect",inspect)
    files = {target.path:"wrong",target.test_path:"wrong"}
    monkeypatch.setattr(pulls,"read_file",lambda client,head,path:(None,None,files[path]))
    data = dict(caseId=run.id,revision=run.revision,action="attach",number=9)
    for path,content in [(target.path,run.proposal["content"]),(target.test_path,run.proposal["test"])]:
        with pytest.raises(Problem):
            linked(access,data)
        assert Store().read(run.id).remote is None
        files[path] = content
    result = linked(access,data)
    assert result["remote"]["reviewedHead"] == "b"*40
    assert not any("request" in row for row in result["panel"])
    failed = dict(data,revision=result["revision"],action="inspect")
    def moved(*args):
        raise Problem("Changed revision",409)
    monkeypatch.setattr(actions,"inspect",moved)
    with pytest.raises(Problem):
        linked(access,failed)
    stale = Store().read(run.id)
    assert stale.remote["score"] is None and stale.remote["verification"]=="outdated"
    assert stale.remote["decision"] is None


def test_protection_requires_current_push():
    current = dict(id=4,repository={"id":12},head_sha="a"*40,head_branch="main",
                   event="push",path=".github/workflows/regression.yml",conclusion="success")
    runs = [dict(current,head_sha="c"*40),dict(current,event="pull_request"),dict(current,head_branch="other")]
    def read(path):
        if path.startswith("/git/ref"):
            return {"object":{"sha":"a"*40}}
        return {"workflow_runs":runs}
    assert actions.protection(read,"main",12)["status"]=="not_run"
    runs.append(current)
    assert actions.protection(read,"main",12)["run"]==4


def test_old_score_and_unresolved_thread_preserve_revision():
    user = dict(login=BOT,type="Bot")
    old = "d"*40
    summary = dict(user=user,body="<!-- greptile_summary --> Confidence Score: 5/5\n"
                   "Last reviewed commit: https://github.com/org/demo/commit/"+old)
    comment = dict(user=user,id=3,commit_id=old,body="Check the control")
    review = parse_review("org/demo","f"*40,[summary],[comment],{})
    assert review["status"]=="outdated" and review["score"] is None
    assert review["reviewedHead"]==review["findings"][0]["commit"]==old


@pytest.mark.parametrize("provider",["device","cloud"])
def test_advisory_requires_consent_and_never_replaces_evidence(run,provider):
    desk=Workspace(online=True,cloud_ready=True,run=json.loads(snapshot(run).body))
    evidence=json.dumps(desk.run)
    if provider=="cloud":
        desk.handle("advice","cloud")
        assert not desk.effects
        desk.handle("advice","preview")
        assert not desk.effects
        assert "evt_1" not in desk.disclosure
        assert desk.disclosure==ai.advisory_request(desk.run)
    desk.handle("advice",provider)
    request=desk.effects[0]
    assert request["operation"]==provider
    body=dict(hypothesis="Possible duplicate",verify="Check retries",change="Deduplicate",test="Repeat delivery")
    desk.handle("complete",dict(token=request["token"],value=json.dumps(body)))
    assert desk.advice==body
    desk.handle("advice","device")
    desk.handle("complete",dict(token=desk.effects[0]["token"],value=None))
    assert not desk.advice and "unavailable" in desk.advice_status
    assert not desk.effects and json.dumps(desk.run)==evidence


def test_missing_app_check_does_not_send_or_claim_a_result(run):
    desk = Workspace(online=True, run=json.loads(snapshot(run).body))
    desk.handle("advice", "preview")
    assert desk.disclosure
    desk.handle("advice", "cloud")
    assert not desk.task and not desk.effects and not desk.advice
