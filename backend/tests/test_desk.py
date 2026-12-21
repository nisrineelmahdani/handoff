import json

import pytest

from backend.incidents.desk import prepare, edit_review, proposal
from backend.incidents.engine import utf16_length

SOURCE = dict(path="calc.py", excerpt="def ratio(x):\n    return 1/x\n")
GITHUB = dict(SOURCE, repository="example/demo", sha="a"*40, base="main")
REPLY = dict(verify="Check zero", change="Guard denominator", test="Call with zero",
             replacement="def ratio(x):\n    return None if x == 0 else 1/x\n")


def test_review_mask_round_trip_and_boundary():
    packet = prepare("fix", "🍎 token=secret", 2, "paste", "test.py", "foo foo")
    assert "secret" not in packet["payload"]
    offset = utf16_length(packet["payload"]) - 7
    with pytest.raises(ValueError):
        edit_review(packet, offset-1, offset+3)
    masked = edit_review(packet, offset, offset+3, True)
    assert masked["payload"].count("[MANUALLY_REDACTED]") == 2
    assert edit_review(masked, undo=True) == packet


def test_logs_only_and_polish_do_not_include_source():
    for kind, context in [("polish", "github"), ("fix", "logs")]:
        packet = prepare(kind, "report", 1, context, github=GITHUB)
        assert packet["payload"] == "report" and "github" not in packet
    with pytest.raises(ValueError):
        prepare("fix", "report", 1, "github")


@pytest.mark.parametrize("provider", ["device", "cloud"])
def test_candidate_and_review_share_exact_patch(provider):
    result = proposal(provider, "token=secret", SOURCE, GITHUB, text=json.dumps(REPLY))
    assert result["candidate"]["patch"] == result["patch"]
    assert "secret" not in result["candidate"]["report"]
    with pytest.raises(ValueError):
        proposal(provider, "report", SOURCE, dict(GITHUB, path="other.py"), text=json.dumps(REPLY))
    broken = json.dumps(dict(REPLY, replacement="def broken("))
    assert "candidate" not in proposal(provider, "report", SOURCE, GITHUB, text=broken)
