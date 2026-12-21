"""Simulate browser adapter responses without a Firebase or GitHub connection."""

import json

import pytest

from backend.incidents.interface import session


@pytest.fixture
def browser():
    dispatch = session()
    def send(action, value=None):
        return json.loads(dispatch(json.dumps(dict(action=action, value=value))))
    send("ready", dict(online=True, device=False, development=False))
    send("logs", 'File "/app/src/math.py", line 2, in ratio\nZeroDivisionError: division by zero')
    send("preview")
    send("accept-masks")
    send("generate")
    return send


def effect(frame, operation):
    expected, = [item for item in frame["effects"] if item["operation"] == operation]
    return expected


def test_draft_load_filter_edit_and_save(browser):
    read = effect(browser("library-toggle"), "load")
    rows = [dict(id="a", title="First", markdown="# A"), dict(id="b", title="Second", markdown="# B")]
    browser("library-loaded", dict(token=read["token"], items=rows))
    filtered = browser("library-filter", "seCONd")
    assert "First" not in json.dumps(filtered["tree"])
    assert browser("library-open", "a")["selected"] is None
    assert browser("library-open", "b")["selected"]["markdown"] == "# B"
    browser("library-edit", "# Updated")
    write = effect(browser("library-save", "selected"), "save")
    assert write["identifier"] == "b"
    assert write["record"] == dict(title="Updated", markdown="# Updated")
    assert not browser("library-save", "selected")["effects"]
    browser("library-edit", "# Newer")
    saved = browser("library-saved", dict(token=write["token"], identifier="b", ok=True))
    assert "Newer edits are unsaved" in json.dumps(saved["tree"])


def test_draft_privacy_and_outdated_guard(browser):
    browser("edit", "Authorization: Bearer private-marker")
    assert not browser("library-save", "primary")["effects"]
    browser("edit", "Clean report")
    browser("navigate", "logs")
    browser("logs", "GET /other 500")
    browser("preview")
    browser("accept-masks")
    assert not browser("library-save", "primary")["effects"]
    browser("reviewed")
    first = effect(browser("library-save", "primary"), "save")
    browser("library-saved", dict(identifier=first["identifier"], token=first["token"], ok=False))
    retry = effect(browser("library-save", "primary"), "save")
    assert retry["identifier"] == first["identifier"]


def test_superseded_library_response_is_discarded(browser):
    first = effect(browser("library-toggle"), "load")
    last = effect(browser("library-retry"), "load")
    browser("library-loaded", dict(token=last["token"], items=[]))
    stale = browser("library-loaded", dict(token=first["token"], items=None))
    assert "No saved drafts yet." in json.dumps(stale["tree"])


def test_repository_actions_are_explicit_and_scoped(browser):
    browser("show-fix")
    browser("context", "github")
    def answer(request, data):
        return browser("complete", dict(token=request["token"], value=dict(data=data)))
    answer(effect(browser("repo-status"), "github"), dict(repository="org/app", login="test", base="main"))
    request = effect(browser("repo-paths"), "github")
    assert request["body"] == dict(action="paths", base="main")
    sha = "a"*40
    answer(request, dict(sha=sha, paths=["other.py", "src/math.py"]))
    browser("repo-path", "src/math.py")
    fetch = effect(browser("repo-fetch"), "github")
    assert fetch["body"]["revision"] == sha and "logs" not in fetch["body"]
    answer(fetch, dict(repository="org/app", base="main", path="src/math.py", sha=sha,
                       excerpt="def ratio(x):\n    return 1/x\n"))
    assert "Possible affected function ratio" in json.dumps(browser("inspect")["tree"])
    browser("repo-number", "42")
    inspect = effect(browser("repo-inspect"), "github")
    choice = dict(action="dispatch", number=42, head=sha, base="b"*40, approve=True)
    panel = answer(inspect, [dict(label="Confirm", request=choice)])
    assert not panel["effects"]
    approved = effect(browser("repo-decision", 0), "github")
    assert approved["body"] == dict(choice, panel=True)
    answer(approved, [dict(text="requested")])
    assert not browser("repo-decision", 0)["effects"]
