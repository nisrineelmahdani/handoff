"""Turn observed request sequences into a native test with synthetic inputs.

The independent controls come from the reviewed target suite. Untrusted text
never becomes executable source. Only reviewed contracts may enter native QA.
"""

from dataclasses import dataclass
import re


@dataclass(frozen=True)
class Regression:
    incident: str
    lines: tuple[int, ...]
    trigger: str
    expected: str
    source: str


def webhook(rows, template):
    deliveries = {}
    for row in rows:
        found = re.match(r"Webhook delivery received event_id=([\w.-]+) delivery_id=([\w.-]+)", row["message"])
        if found:
            deliveries.setdefault(found[1], {})[found[2]] = row["line"]
    retry = next((list(ids.values()) for ids in deliveries.values() if len(ids) >= 2), None)
    if not retry:
        raise ValueError("Two distinct deliveries of one event are required")
    # Minimize the failure to one original delivery and one retry. Event and
    # delivery identifiers are anonymized, preserving equality relationships.
    bindings = ("first", "retry")
    calls = [f'  const {key} = handleWebhook(records, {{ id: "a" }});'
             for key, _ in zip(bindings, retry[:2], strict=True)]
    body = ["  const records = [];", *calls, '  t.diagnostic("records=" + records.length);',
            '  assert.equal(records.length, 1, "duplicate-record-count");',
            '  assert.equal(retry.id, first.id);', '  assert.equal(records[0].eventId, "a");']
    return Regression("webhook", tuple(retry[:2]), "Repeated event ID", "One record with a stable ID",
                      node_case(template, "duplicate delivery", body))


def node_case(template, title, body):
    marker = f'test("{title}", '
    if template.count(marker) != 1:
        raise ValueError("Missing native test entry point")
    start = template.index("\n", template.index(marker))
    end = template.index("\n});", start)
    return template[:start] + "\n" + "\n".join(body) + template[end:]


def checkout(rows, template):
    first = {}
    for row in rows:
        path = row["path"]
        if row["method"] != "POST" or path not in ("/api/checkout", "/v1/checkout"):
            continue
        if row["status"] == 504:
            first[path] = row
        if (row["status"] == 409 and path in first and
                re.search(r"order[ _]already[ _]exists", row["message"], re.I)):
            timeout = first[path]
            body = ["  const orders = new Map();",
                    f'  assert.equal(checkout(orders, "a", true).status, {timeout["status"]});',
                    '  const original = orders.get("a");', '  assert.ok(original);',
                    '  const retry = checkout(orders, "a");',
                    '  assert.equal(retry.status, 200, "retry-status");',
                    '  assert.equal(retry.order, original);', '  assert.equal(orders.size, 1);']
            return Regression("checkout", (timeout["line"], row["line"]),
                              "Simulate persistence before timeout, then retry",
                              "Return the original order without duplicating it",
                              node_case(template, "timeout retry", body))
    raise ValueError("A timeout and subsequent conflict on one checkout endpoint are required")


def profile(rows, template):
    missing = next((row for row in rows if "profile=None" in row["message"]), None)
    failure = next((row for row in rows if "AttributeError:" in row["message"]
                    and "displayName" in row["message"]), None)
    if not missing or not failure or missing["line"] >= failure["line"]:
        raise ValueError("Missing profile input and exception evidence")
    start = template.index("    def test_missing(self):")
    end = template.index("    def test_valid(self):", start)
    contract = {"status": 400, "body": {"error": "PROFILE_REQUIRED"}}
    body = ('    def test_missing(self):\n'
            '        self.assertEqual(handle_profile(None),\n'
            f'                         {contract!r})\n\n').replace("'", '"')
    return Regression("profile", (missing["line"], failure["line"]), "Pass None to handle_profile",
                      "Return validation error PROFILE_REQUIRED", template[:start] + body + template[end:])


def generate(analysis, template):
    builder = {"checkout": checkout, "profile": profile, "webhook": webhook}.get(analysis["scenario"])
    if not builder:
        raise ValueError("Unsupported evidence")
    return builder(analysis["confirmed"], template)
