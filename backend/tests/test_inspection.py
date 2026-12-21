import json
from types import SimpleNamespace

import pytest

from backend.github.auth import Problem
from backend.github.pulls import handle
from backend.incidents.ai import suggestion, local_repair
from backend.incidents.analyst import diagnose
from backend.incidents.inspection import inspect_source, match_paths, functions

TRACE = 'File "/app/services/stats.py", line 3, in divide\nZeroDivisionError: division by zero'
SOURCE = 'class Stats:\n    def divide(self, count):\n        return 10 / count\n'


@pytest.mark.parametrize("logs,label", [
    ("POST /health 503", "Server error"), ("GET /login 403", "Access denied"),
    ('{"statusCode":429}', "Rate limiting"), ("MemoryError", "Resource exhaustion"),
    ("deadlock detected", "Database contention"), ("{broken", "Unclassified"),
    ("File \"x\", line " + "9" * 5000, "Unclassified"), (TRACE, "Runtime exception"),
])
def test_general_classification(logs, label):
    result = diagnose(logs)
    assert result["category"] == label and not result["scenario"]


def test_dynamic_locations():
    paths = ["services/stats.py", "other/stats.py", "tstats.py"]
    assert match_paths(TRACE, paths) == paths[:1]
    assert "divide · lines 2–3" in inspect_source(TRACE, paths[0], SOURCE)
    assert "No matching" in inspect_source(TRACE, paths[1], SOURCE)
    assert not functions("api.py", "def bad(")
    with pytest.raises(ValueError):
        local_repair(TRACE, paths[0], SOURCE)


def test_js_approximation():
    source = "/*\nfunction fake() {}\n*/\nexport const parse = async item => {\n return item.id;\n}"
    assert functions("src/lib.ts", source) == [("parse", 4, 6)]
    assert "parse · lines 4–6" in inspect_source("at parse (/app/src/lib.ts:5:9)", "src/lib.ts", source)


def test_structured_proposal_is_advisory():
    fields = dict(verify="Check count", change="Handle zero", test="Use a zero count")
    source = dict(path="services/stats.py", excerpt=SOURCE)
    def propose(value):
        return suggestion(json.dumps(dict(fields, replacement=value)), source)
    assert "patch" not in propose("def bad(")
    assert "patch" not in propose(SOURCE)
    proposal = propose(SOURCE.replace("10 / count", "10 / count if count else None"))
    assert proposal["origin"].startswith("AI") and "+        return" in proposal["patch"]


def test_path_index_uses_read_only_access_and_pins_revision():
    def client(scope):
        assert scope == {"contents": "read"}
        def get(path):
            if path == "/git/ref/heads/main":
                return {"object": {"sha": "a"*40}}
            if path == "/git/commits/" + "a"*40:
                return {"tree": {"sha": "b"*40}}
            assert path == "/git/trees/" + "b"*40 + "?recursive=1"
            return {"tree": [dict(path=name, mode=mode, type="blob") for name, mode in
                             [("lib.py", "100644"), ("link.py", "120000"), (".secret.py", "100644")]]}
        return get
    access = SimpleNamespace(client=client, repository={})
    assert handle(access, dict(action="paths", base="main"))["paths"] == ["lib.py"]
    with pytest.raises(Problem, match="stale"):
        handle(access, dict(action="fetch", base="main", path="lib.py", revision="c"*40))


def test_offline_model_request_is_grounded_and_bounded():
    from backend.incidents.ai import device_plan, device_result
    request = device_plan(TRACE + "\nprivate-marker", "services/stats.py", SOURCE, "token=secret-value")
    data = json.loads(request["payload"])
    assert "private-marker" not in str(data) and "secret-value" not in str(data)
    assert data["possibleFunctions"] == [dict(name="divide", start=2, end=3)]
    result = device_result(json.dumps(dict(verify="Inspect input", change="Guard count",
                                          test="Zero must return None",
                                          replacement=SOURCE.replace("10 / count", "10 / count if count else None"))),
                           request["source"])
    assert result["origin"] == "On-device AI proposal" and result["patch"]
    with pytest.raises(ValueError):
        device_plan("healthy", "lib.py", SOURCE, "ok")
    with pytest.raises(ValueError):
        device_plan(TRACE, "../lib.py", SOURCE, "hello")
