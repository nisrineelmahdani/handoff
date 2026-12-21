import pytest

from backend.incidents.reports import evidence_report

WEBHOOK = """Webhook delivery received event_id=e delivery_id=a
Webhook record created event_id=e delivery_id=a record_id=one
Webhook delivery received event_id=e delivery_id=b
Webhook record created event_id=e delivery_id=b record_id=two"""
PROFILE = """POST /api/profile → 500
Profile handler input: profile=None
AttributeError: 'NoneType' object has no attribute 'displayName'"""


def test_profile_cites_original_lines():
    report = evidence_report("\n" + PROFILE)
    assert report.startswith("# Profile handler raises AttributeError on None input")
    assert "Line 2 — POST /api/profile → 500" in report
    assert report.endswith("Why did the handler receive None?")


def test_javascript_profile():
    report = evidence_report("POST /api/profile → 500\nProfile handler input: profile=null\n"
                             "TypeError: Cannot read properties of null (reading 'displayName')")
    assert report.endswith("Why was the profile null?")


def test_webhook_cites_escaped_lines():
    report = evidence_report(WEBHOOK + " [link](url)")
    assert report.count("- Line ") == 4
    assert r"record\_id=two \[link\]\(url\)" in report


@pytest.mark.parametrize("logs", [
    "", PROFILE + "\nGET /other", PROFILE.replace("NoneType", "object"),
    WEBHOOK.replace("two", "one"), WEBHOOK.replace("delivery_id=b", "delivery_id=a"),
    WEBHOOK.replace("record_id=two", ""), WEBHOOK.replace("event_id=e", "event_id=x", 1),
    WEBHOOK + "\nWebhook delivery received event_id=e delivery_id=c",
])
def test_insufficient_evidence(logs):
    assert evidence_report(logs) is None
