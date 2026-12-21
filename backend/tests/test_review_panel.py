import pytest

from backend.pipeline.approval import review_panel


@pytest.mark.parametrize("status,scenario,expected", [
    ("requested", "profile", []), ("queued", "checkout", []),
    ("unsupported", None, []), ("failed", "webhook", ["dispatch"]),
    ("outdated", "profile", ["dispatch"]), ("verified", "profile", ["approve-final", "dispatch"]),
])
def test_review_actions(status, scenario, expected):
    snapshot = dict(number=4, head="new", base="old", scenario=scenario,
                    packet=dict(blockers=[]), approvalProof="proof", verification=dict(status=status))
    rows = review_panel(snapshot)
    assert rows[1]["text"] == "Verification · " + status
    requests = [row["request"] for row in rows if "request" in row]
    assert [request["action"] for request in requests] == expected
    for request in requests:
        assert request["number"] == 4 and request["approve"] is True
        if request["action"] == "dispatch":
            assert (request["head"], request["base"]) == ("new", "old")


def test_unknown_finding_prevents_approval():
    finding = dict(path="foo", resolved=None, body="check", id=88)
    snapshot = dict(number=4, head="new", base="old", scenario="checkout",
                    verification=dict(status="verified"), packet=dict(blockers=["Unconfirmed"]),
                    review=dict(status="reviewed", pending=1, score=5, findings=[finding]))
    rows = review_panel(snapshot)
    actions = [row["request"] for row in rows if "request" in row]
    assert actions[0] == dict(action="correction", number=4, head="new", finding=88)
    assert all(request["action"] != "approve-final" for request in actions)
