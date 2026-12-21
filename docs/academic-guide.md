# Handoff · Python module guide

Handoff takes a reviewed incident from evidence collection to an editable issue, a proposed repair and a repeatable regression check. The three bundled cases demonstrate how to distinguish a plausible explanation from a verified change.

## Reproduce the local environment

The tested platform used macOS, CPython 3.14.8, Node 26.13.1, npm 11.20.0, Chrome, OpenSSL and Docker Desktop with Engine 29.9.1. Run from the repository root in a fresh checkout. Dependency installation requires registry access or populated local caches. The current project already has its dependencies installed.

```sh
python3.14 -m venv .venv
.venv/bin/python -m pip install -c backend/constraints-local.txt -r backend/requirements-test.txt
.venv/bin/python -m pip check
npm ci
export NEXT_TELEMETRY_DISABLED=1
npm run build
```

For native execution of reviewed fixtures, run `.venv/bin/python -m backend.local --production`. For the isolated demonstration, start Docker Desktop first and run the following in the launching shell. The pinned digests refer to the official Python 3.14 slim and Node 26 slim images used in the validation run. Pull only when missing.

```sh
PY_IMAGE=python@sha256:f184ac0582d6fbb935f7398493e0e2dc0a378afb0ee0ce9fe9cf42529e419f76
JS_IMAGE=node@sha256:a74d637856659a6f5bb7e8e815a0c9c0be1901711ae0d0279c1e8a53e8d0c27e
docker image inspect "$PY_IMAGE" >/dev/null 2>&1 || docker pull "$PY_IMAGE"
docker image inspect "$JS_IMAGE" >/dev/null 2>&1 || docker pull "$JS_IMAGE"
export HANDOFF_QA=docker
export HANDOFF_PYTHON_IMAGE="$(docker image inspect --format '{{.Id}}' "$PY_IMAGE")"
export HANDOFF_NODE_IMAGE="$(docker image inspect --format '{{.Id}}' "$JS_IMAGE")"
.venv/bin/python -m backend.verification.isolation_check
.venv/bin/python -m backend.verification.replay
.venv/bin/python -m backend.local --production
```

Check that both images pass before presenting the isolated demonstration. Open [Handoff](http://localhost:3000). The launcher starts the editor, FastAPI on loopback port 8100 and the separate QA worker. Ctrl+C stops the application. Restart with the same working directory and database path to reopen runs. For an independent demonstration set `HANDOFF_PIPELINE_DB` to a fresh local file under `.handoff/` before launching.

## Pipeline

```mermaid
flowchart TD
    Logs[Local logs and optional baseline] --> Mask[Pyodide normalization and redaction]
    Mask --> User{Review masks}
    User -->|Edit| Mask
    User -->|Accept| Evidence[Classify, cite, compare and locate frames]
    Evidence --> Report[Evidence report or on-device draft]
    Report --> Editor[Review and edit locally]
    Editor -->|Explicit save| Firebase[Firestore draft]
    Editor -->|Approved payload only| Cloud[Optional Firebase AI]
    Cloud --> Editor
    Editor --> Context[Paste source or select GitHub revision]
    Context --> Match[Match frames locally and identify functions]
    Match --> Proposal[Deterministic edit or structured AI proposal]
    Proposal --> Gate{Reviewed patch digest matches?}
    Gate -->|No| Manual[Unverified proposal for manual review]
    Gate -->|Yes| Queue[SQLite revision and work lease]
    Cards[Independent reference cases] --> Queue
    Queue --> Native[Same native suite before and after]
    Native -->|Controls fail or evidence missing| Stop[Failed or inconclusive]
    Native -->|Reproduced then passed| Approval{Human draft decision}
    Approval -->|Reject or cancel| Halt[Stop attempt]
    Approval -->|Approve simulation| Mock[Mock repository and Greptile review]
    Mock --> Final{Review current and accepted?}
    Final -->|Yes| Replay[Local protected and deliberately regressed copies]
    Final -->|No| Halt
    Stop -->|Explicit retry| Queue
    Halt -->|Explicit retry| Queue
    Proposal -->|Separate approved GitHub path| PR[Python patch validation and draft PR]
    PR -->|Approve exact revisions| Actions[GitHub Actions verification]
    Actions --> Checks[Check artifact, review threads and revision]
    Checks -->|Evidence current and accepted| Decision[Local acknowledgement only]
```

The reference path operates on synthetic fixtures. The separate GitHub path requires credentials and explicit user action. Neither path merges a pull request.

## Python concepts to explain

| Concept | Application |
| --- | --- |
| Iterators, dictionaries and regular expressions | Parse text and JSON Lines, keep physical line numbers and group repeated events by identity. |
| String processing and encoding | Preserve line structure during masking. Translate Python character positions to browser UTF-16 offsets, including emoji. |
| Trees and ranking | Walk Python AST function nodes. Rank candidates by frame path, source range and symbol. JS and TS matching is approximate. |
| Sequence comparison | Locate the first changed log line. Use bounded line comparison for Markdown and reconstruct edits from the reviewed source. |
| Structured model output | Require verification guidance, a change and a regression test. Check replacement syntax for Python and preserve redaction tokens. Model output is advisory. |
| State machines and persistence | Pydantic validates run records. SQLite transactions claim work for 60 seconds. Compare-and-swap revisions reject old workers and superseded forms. |
| Evidence integrity | Bind case, source, proposal, test, results and review to digests. Recheck files and human decisions before advancing. |
| Process isolation | Execute only reviewed digests. Capture native test events, enforce timeouts and require passing control cases. |

## Three demonstrations

For each row, paste the contents of the indicated log into **Add logs**. Choose **Preview redaction**, **Done masking**, **Generate draft locally**, **More actions**, **Suggest a fix**, then **Paste a code excerpt**. Enter the exact repository path from the table and paste the full corresponding file from `backend/fixtures/`, including its final newline. Choose **Check for a local repair** and **Verify this exact patch locally**.

| Case | Log and target under `demo/` | Original fixture | Required observation |
| --- | --- | --- | --- |
| Missing profile | `null-profile/incident.log` and `demo/null-profile/profile.py` | `profile.py` | The original throws AttributeError. Missing input returns 400 after repair. Valid profiles and empty names retain their expected behavior. |
| Duplicate webhook | `duplicate-webhook/incident.log` and `demo/duplicate-webhook/webhook.mjs` | `webhook.mjs` | Two deliveries of one event originally create two records. The repair returns one stable record and preserves distinct events. |
| Checkout retry | `checkout-504-409/incident.log` and `demo/checkout-504-409/checkout.mjs` | `checkout.mjs` | A simulated persisted checkout originally returns 409 on retry. The repaired retry returns 200 with the original order. |

Run the selected case in the embedded panel. Inspect the exact patch, test, executor and before/after controls. Choose **Approve mock draft**, then **Approve local regression check**. Expand **CI evidence**. The protected copy must be verified and the deliberately regressed copy must fail. For a shorter walkthrough open **Resolution lab** directly and run each reference card.

For recovery, stop at an approval gate, restart the launcher and open **Recent local runs**. Reject the approval and confirm that only an explicit retry starts a new attempt. A retry clears previous evidence and decisions. Raw editor inputs are memory-only and do not survive a reload.

## Interface decision

FastAPI and Jinja2 render the persistent workflow with autoescaping and versioned POST forms. A refresh runs only while the worker has work. HTMX would require another script and a change to the panel's script-free content policy. Its partial updates did not justify that change for this panel. The primary desk uses a separate approach to keep raw input local. A Python workspace in a dedicated Pyodide worker handles each event, determines the next state and returns a data-only view. React reconciles this view with the DOM. Its adapters handle immediate keystroke echo, focus, file reads, selections, Markdown rendering and browser SDK calls.

For example, accepting a redaction preview enables the draft stage. Editing the original logs invalidates that approval and leaves the existing draft marked for review. A late AI response carrying an old request identifier is ignored. An explicit save checks the record locally and preserves the distinction between the saved text and edits made while the write was pending.

The [validation report](local-validation.md) gives reproducible measurements and integration limits.
