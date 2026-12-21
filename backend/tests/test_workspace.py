import json

import pytest

from backend.incidents.interface import session
from backend.incidents.workspace import Workspace


@pytest.fixture
def desk():
    app = Workspace()
    app.handle("ready", dict(online=True, device=False, development=False))
    app.handle("logs", "GET /health 500\nAuthorization: Bearer private-marker")
    app.handle("preview")
    app.handle("accept-masks")
    return app


def test_replacing_logs_retains_report_but_requires_new_approval(desk):
    desk.handle("generate")
    report = desk.draft
    assert report and "private-marker" not in report
    desk.handle("navigate", "logs")
    desk.handle("logs", "GET /new 503")
    desk.handle("navigate", "draft")
    assert desk.stage == "logs"
    desk.handle("preview")
    desk.handle("accept-masks")
    assert desk.draft == report and desk.outdated
    desk.handle("polish")
    assert not desk.review
    desk.handle("reviewed")
    desk.handle("polish")
    assert desk.review["payload"] == report


def test_device_reply_after_navigation_is_ignored(desk):
    desk.device = True
    desk.handle("generate")
    token = desk.pending["id"]
    desk.handle("navigate", "mask")
    desk.handle("complete", dict(token=token, value="# Late response"))
    assert desk.draft is None and not desk.task


def test_local_generation_refusal_preserves_edits(desk):
    desk.handle("manual")
    desk.handle("edit", "my draft")
    desk.handle("generate")
    request, = desk.effects
    assert request["operation"] == "confirm"
    desk.handle("complete", dict(token=request["token"], value=False))
    assert desk.draft == "my draft" and not desk.effects


def test_approved_cloud_payload_only_and_candidate_is_versioned(desk):
    desk.handle("generate")
    desk.handle("polish")
    approved = desk.review["payload"]
    assert not desk.effects and "private-marker" not in approved
    desk.handle("send")
    request, = desk.effects
    assert request["operation"] == "cloud" and request["payload"] == approved
    desk.handle("complete", dict(token=request["token"], value="new report"))
    assert desk.candidate and desk.draft == approved
    desk.handle("edit", "edited")
    desk.handle("accept")
    assert desk.draft == "edited" and not desk.candidate


def test_only_current_worker_can_complete_a_request(desk):
    desk.handle("generate")
    desk.handle("polish")
    desk.handle("send")
    token = desk.pending["id"]
    desk.handle("edit", "new draft")
    desk.handle("polish")
    desk.handle("send")
    desk.handle("complete", dict(token=token, value="old"))
    assert not desk.candidate and desk.task == "polish"
    desk.handle("complete", dict(token=desk.pending["id"], value=None))
    assert desk.error and desk.draft == "new draft"


def test_sessions_are_isolated_and_raw_inputs_leave_active_view():
    first, second = session(), session()
    first(json.dumps(dict(action="logs", value="Authorization: Bearer private-marker")))
    masked = first(json.dumps(dict(action="preview")))
    assert "private-marker" not in masked and "REDACTED_TOKEN" in masked
    assert "REDACTED_TOKEN" not in second(json.dumps(dict(action="preview")))


def test_manual_mask_undo_updates_evidence(desk):
    desk.handle("navigate", "mask")
    original = desk.source.logs
    desk.handle("mask", dict(start=4, end=11))
    assert "/health" not in desk.source.evidence and not desk.source.accepted
    desk.handle("undo")
    assert desk.source.logs == original and "/health" in desk.source.evidence


def test_primary_save_tracks_incident_even_with_pending_write(desk):
    desk.handle("generate")
    desk.library.save(desk, True)
    previous = desk.library.primary_id
    token = desk.library.pending[previous][0]
    desk.handle("navigate", "logs")
    desk.handle("logs", "GET /new 503")
    desk.handle("preview")
    desk.handle("accept-masks")
    desk.handle("reviewed")
    desk.handle("edit", "# Second incident")
    desk.library.save(desk, True)
    current = desk.library.primary_id
    assert current != previous and current in desk.library.pending
    desk.library.handle(desk, "saved", dict(identifier=previous, token=token, ok=True))
    assert desk.saved is None and desk.library.primary_id == current
