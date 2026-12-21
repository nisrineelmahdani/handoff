import subprocess

import pytest

from backend.developer import ROOT, TARGETS, context, propose
from backend.incidents.analyst import diagnose
from backend.verification import native, protect


@pytest.mark.parametrize("scenario", TARGETS)
def test_reproduce_repair_reintroduce(scenario, tmp_path):
    target = TARGETS[scenario]
    analysis = diagnose((ROOT / target.path).with_name("incident.log").read_text())
    assert analysis["scenario"] == scenario
    change = propose(analysis, target.path, target.original.decode())
    assert change["locations"][0]["name"] == target.function
    assert change["content"] == (ROOT / target.path).read_text()
    assert change["test"] == target.test.decode()
    assert protect.regression(scenario, tmp_path)["status"] == "inconclusive"
    original = tmp_path / target.path
    original.parent.mkdir(parents=True)
    original.write_text(change["content"])
    (tmp_path / target.test_path).write_text(change["test"])
    fixed = protect.regression(scenario, tmp_path)
    assert fixed["status"] == "verified"
    assert fixed["before"]["reproduced"] and fixed["after"]["pass"]
    assert fixed["before"]["controls"] and fixed["after"]["controls"]
    original.write_bytes(target.original)
    broken = protect.regression(scenario, tmp_path)
    assert broken["status"] == "failed"
    assert broken["testSha256"] == fixed["testSha256"]
    assert broken["after"]["reproduced"]


@pytest.mark.parametrize("scenario", TARGETS)
def test_native_untrusted_files_never_executed(scenario, monkeypatch):
    target = TARGETS[scenario]
    monkeypatch.setattr(native, "_run", lambda *args: pytest.fail("Ran untrusted input"))
    for index in range(3):
        params = [target.original, target.original, target.test]
        params[index] += b"x"
        assert native.verify_pair(scenario, *params)["status"] == "inconclusive"


def test_native_timeout(monkeypatch):
    def timeout(*args):
        raise subprocess.TimeoutExpired("runner", 1)

    monkeypatch.setattr(native, "_run", timeout)
    target = TARGETS["profile"]
    assert native.verify_pair("profile", target.original, target.original, target.test)["status"] == "inconclusive"


def test_frames_rank_python_context_without_secrets():
    source = 'def other():\n    pass\ndef affected():\n    token="hidden"\n'
    result = context("app.py", source, diagnose('File "/srv/app.py", line 4, in affected'))
    assert result[0]["name"] == "affected" and "hidden" not in str(result)


def test_control_failure_is_not_proof():
    events = [dict(name=name, outcome="pass") for name in ("test_missing", "test_empty_name", "test_valid")]
    events[2]["outcome"] = "assertion"
    assert native.interpret("profile", events, 1) is None


@pytest.mark.parametrize("scenario", TARGETS)
def test_synthesis_replaces_regression_and_keeps_controls(scenario):
    from backend.verification.generate import generate
    target = TARGETS[scenario]
    analysis = diagnose((ROOT / target.path).with_name("incident.log").read_text())
    parts = target.test.decode().splitlines(keepends=True)
    marker = next(i for i, line in enumerate(parts) if line.startswith(("test(", "    def test_missing")))
    parts[marker + 1] = "placeholder\n"
    case = generate(analysis, "".join(parts))
    assert case.source.encode() == target.test
    assert len(case.lines) == 2
    with pytest.raises(ValueError):
        generate(analysis | {"confirmed": []}, target.test.decode())
