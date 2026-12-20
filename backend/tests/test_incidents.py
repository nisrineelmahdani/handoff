import json
import subprocess
import sys

import pytest

from backend.incidents.engine import compare, evidence, preview, redact


@pytest.mark.parametrize(("raw", "expected"), [
    ("Host: dev.internal.example:443", "Host: [INTERNAL_HOST]:443"),
    ("Authorization: Bearer abc", "Authorization: Bearer [REDACTED_TOKEN]"),
    ('{"access_token":"a b","x-api-key":"s"}',
     '{"access_token":"[REDACTED_TOKEN]","x-api-key":"[REDACTED_KEY]"}'),
    ("user=a+b@example.org", "user=[REDACTED_EMAIL]"),
    ("192.0.2.5 2001:db8::1", "[REDACTED_IP] [REDACTED_IP]"),
    ("::ffff:192.0.2.1", "[REDACTED_IP]"),
    ("999.1.1.1 12:45:01", "999.1.1.1 12:45:01"),
    ("token=[MANUALLY_REDACTED]", "token=[MANUALLY_REDACTED]"),
    ("a\rb\r\nc", "a\nb\nc"),
])
def test_redaction(raw, expected):
    assert redact(raw) == expected
    assert redact(expected) == expected


def test_dom_ranges():
    result = preview("🔍\rPOST /a 500", "ok🔍", " abc@example.org ")
    encoded = result["text"].encode("utf-16-le")

    def selection(start, end=None):
        return encoded[start * 2:end * 2 if end else None].decode("utf-16-le")

    assert selection(result["logsStart"], result["logsEnd"]) == "🔍\nPOST /a 500"
    assert selection(**result["baselineRange"]) == "ok🔍"
    assert selection(result["notesStart"]) == "[REDACTED_EMAIL]"


def test_evidence():
    index = evidence("🔍\nPOST /x → 504\n\nGET /x HTTP/1.1 409\nstatusCode=409")
    assert [row["number"] for row in index["/x"]] == [2, 4]
    assert index["504"] == index["Line 2"] == [dict(number=2, start=3, text="POST /x → 504")]
    assert [row["number"] for row in index["409"]] == [4, 5]
    assert "Line 3" not in index


def test_first_difference():
    assert compare("a", "a") is None
    diff = compare("a\nb\nc\nd", "a\nb\nc\nx\ny\nz\nf")
    assert diff["firstLine"] == 4
    assert [row["number"] for row in diff["rows"]] == [2, 3, 4, 5, 6]
    assert diff["rows"][2]["changed"]
    assert "baseline" not in diff["rows"][3]
    assert "failing" not in compare("a\nb", "a")["rows"][1]


@pytest.mark.parametrize("invalid", [False, True])
def test_local_entrypoint(invalid):
    incident = {"logs": "GET /path 500 token=private-marker", "baseline": "GET /path 200"}
    if invalid:
        incident["unexpected"] = "private-marker"
    result = subprocess.run([sys.executable, "-m", "backend.incidents"],
                            input=json.dumps(incident), capture_output=True, text=True)
    assert "private-marker" not in result.stdout + result.stderr
    if invalid:
        assert result.returncode != 0
    else:
        assert result.returncode == 0
        parsed = json.loads(result.stdout)
        assert parsed["comparison"]["firstLine"] == 1
        assert parsed["evidence"]["500"][0]["number"] == 1


def test_worker_reindexes_manual_masks():
    from backend.incidents.browser import invoke
    data = json.loads(invoke(json.dumps(dict(action="analyze", logs="[MANUALLY_REDACTED]\nGET /x 409",
                                             baseline="ok\nGET /x 200"))))
    assert data["evidence"]["409"][0]["start"] == len("[MANUALLY_REDACTED]\n")
    assert data["comparison"]["firstLine"] == 1
    with pytest.raises(KeyError):
        invoke('{"action":"exec"}')
