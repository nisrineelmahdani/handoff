import json

import pytest

from backend.incidents.ai import clean, cloud_plan, finish, plan, suggestion
from backend.incidents.browser import invoke


def test_comparison_requires_explicit_consent():
    assert "example" not in plan("failed", baseline="example")["source"]
    source = plan("failed", baseline="example", include=True)["source"]
    assert "Baseline line 1: example" in source
    assert "identical" in plan("ok", baseline="ok", include=True)["source"]


def test_grounding():
    response = "# Issue\n## Observed behavior\nResponse: invented\n[Redacted]\n## Open questions\n- What user actions triggered the logged requests?"
    report = finish(response, "POST /v1/checkout 504\nPOST /v1/checkout 409\nCSV import failed at row 7: missing", "Click [submit]")
    assert "504" in report and "409" in report and "row 7" in report
    assert r"Click \[submit\]" in report
    assert all(item not in report for item in ("invented", "[Redacted]", "What user actions"))
    assert finish("no heading", "log") is None
    assert clean("Response body: abc", "Response body: abc") == "Response body: abc"


@pytest.mark.parametrize("kind", ["polish", "fix"])
def test_cloud_payload_matches_approval(kind):
    assert cloud_plan(kind, "developer@example.org", 1, 1) is None
    assert cloud_plan(kind, "approved", 1, 2) is None
    request = dict(action="cloud", kind=kind, approved="[REDACTED_EMAIL]", version=3, current=3)
    assert json.loads(invoke(json.dumps(request)))["payload"] == request["approved"]


def test_fix_response():
    fields = dict(verify="trace", change="guard", test="retry", replacement="new")
    source = dict(path="src/test file.py", excerpt="old")
    parsed = suggestion(json.dumps(fields), source)
    assert "No newline" in parsed["patch"]
    assert "patch" not in suggestion(json.dumps(fields))
    source["excerpt"] = "[REDACTED_TOKEN]"
    assert "patch" not in suggestion(json.dumps(fields), source)
    with pytest.raises(ValueError):
        suggestion('{"verify":"x"}')


@pytest.mark.parametrize("scenario", ["webhook", "profile", "checkout"])
def test_browser_local_developer(scenario):
    from backend.developer import ROOT, TARGETS
    from backend.github.patch import validate
    target = TARGETS[scenario]
    logs = (ROOT / target.path).with_name("incident.log").read_text()
    payload = dict(action="repair", path=target.path, source=target.original.decode(), logs=logs)
    suggestion = json.loads(invoke(json.dumps(payload)))
    result, _ = validate(target.path, payload["source"], suggestion["patch"])
    assert result == (ROOT / target.path).read_text()
    with pytest.raises(ValueError):
        invoke(json.dumps(payload | dict(logs="unknown")))
    with pytest.raises(ValueError):
        invoke(json.dumps(payload | dict(source=result)))


def test_grounded_fallback_excludes_unapproved_baseline():
    data = plan("GET /x 500", baseline="GET /private 200")
    assert "Line 1" in data["fallback"]
    assert "/private" not in json.dumps(data)
    assert "## Open questions" in data["fallback"]


def test_generated_observations_are_reconstructed_from_reviewed_data():
    raw = """# Database corruption confirmed
## Observed behavior
- Line 7 — the database was deleted
## Hypothesis
- Line 1 may indicate a connectivity failure.
## Open questions
- Did Line 20 return 503?
- Was a retry attempted?"""
    report = finish(raw, "GET /orders 500")
    assert "Line 1" in report and "GET /orders 500" in report
    assert "connectivity failure" in report and "Was a retry attempted?" in report
    assert "database" not in report.lower() and "503" not in report


def test_fallback_respects_comparison_consent():
    for include in (False, True):
        report = plan("GET /x 500", baseline="GET /x 200", include=include)["fallback"]
        assert ("Baseline line 1: GET /x 200" in report) is include
