import pytest

from backend.incidents.analyst import diagnose, render
from backend.incidents.engine import redact


def test_stack_and_json():
    analysis = diagnose('{"service":"billing","level":"ERROR","message":"request failed","status":503}\n'
                        '  File "api.py", line 32, in handle\nValueError: invalid\n    at fn (a.js:9:12)')
    assert analysis["severity"] == "High"
    assert analysis["components"] == ["billing"]
    assert [r["function"] for r in analysis["frames"]] == ["handle", "fn"]
    assert "Line 3" in render(analysis)


def test_checkout_order():
    a, b = "POST /api/checkout 504", "POST /api/checkout 409 ORDER_ALREADY_EXISTS"
    assert diagnose(a + "\n" + b)["scenario"] == "checkout"
    assert diagnose(b + "\n" + a)["scenario"] is None
    assert diagnose(a + "\n" + b.replace("/api", "/v1"))["scenario"] is None
    assert diagnose("all ok")["hypothesis"] is None


@pytest.mark.parametrize("line", ["Cookie: token=secret123", "Authorization: Basic secret123",
                                  "postgres://admin:secret123@db", '{"password":"secret123"}',
                                  "client_secret=secret123", "ghp_secret123abcdefghijklmnop"])
def test_more_credentials(line):
    masked = redact(line)
    assert "secret123" not in masked
    assert redact(masked) == masked


def test_nested_credentials_and_pem_preserve_lines():
    logs = ('{"headers":{"Authorization":"Basic original","Set-Cookie":["private"]},"status":503}\n'
            '-----BEGIN RSA PRIVATE KEY-----\nprivate\n-----END RSA PRIVATE KEY-----\nPOST /retry 500')
    result = redact(logs)
    assert "original" not in result and "private" not in result
    assert redact(result) == result
    assert diagnose(logs)["confirmed"][-1]["line"] == 5
