# Local operational workspace

This development branch builds on the academic release. Use the tagged release for the original academic interface.

## Start a demonstration

Use the [installation and Docker instructions](academic-guide.md#reproduce-the-local-environment). For the verified container demonstration, start Docker Desktop and export the reviewed image IDs from that guide before launching Handoff. To require isolation, set HANDOFF_QA=docker. Without configured images the default runner can execute only the pinned fixtures natively. Evidence names the executor used.

For an existing installation, run these commands from the operational checkout.

```sh
npm run build
.venv/bin/python -m backend.local --production
```

Open http://localhost:3000 in Chrome. Ctrl+C stops the local processes.

1. Select **Load demo incident** and **Analyze incident**. Leave the four synthetic webhook lines unchanged. The desk starts a local fixture by identifier. Editing the inputs instead opens browser-local analysis and mask review.
2. Inspect the explanation, deterministic patch and test. Compare two records before with one after. Check both controls and the executor under test evidence.
3. Choose **Approve mock draft**. Inspect the simulated Greptile score and choose **Approve local regression check**. These actions do not publish anything. The independent worker reruns the gate with the reviewed patch and then the original defect.
4. Confirm the resolution summary distinguishes successful local replay from repository enforcement. Try **Incidents** to resume a recent run. **More options → Resolution lab** also offers the missing-profile and checkout cases.

## Persistent state and trust boundaries

- The Pyodide worker handles untrusted logs and presentation. Unsaved logs and editor state remain in memory. Only a run ID is held in session storage. The local SQLite store retains fixture evidence, attempt history, current decisions and linked PR metadata. Use a private single-user machine. This is not a multi-tenant store.
- A queued job is pending until an active worker lease exists at its revision. A late response cannot restore an abandoned view. Reload to recheck current evidence. A retry archives the earlier outcome and invalidates its approvals.
- The local simulation and GitHub handoff are alternatives at the verified checkpoint. **Review with GitHub** requires the configured App and a matching demo base. Preparing a preview reads installed repository data. Only **Approve and create draft PR** requests publication. Dispatch and final acceptance require additional explicit actions. Never use this option for a local-only demonstration.
- Refresh the linked PR explicitly to retrieve current review and Actions evidence. The server validates repository, scenario, revisions, candidate and review state. Saved decisions describe historical evidence. The interface does not merge, configure required checks or certify future enforcement. Missing credentials, changed sources, unavailable reviews and unsupported cases cannot establish a verified remote result.
- Unfamiliar repairs remain advisory unless the exact reviewed contract matches. Raw logs never enter the pipeline API. A reference run demonstrates only its bundled fixture.

## Local checks

Run the following with the application running for the browser checks. Use an isolated HANDOFF_PIPELINE_DB path for test runs. The browser tests use synthetic inputs and mock external calls. They do not need GitHub credentials.

```sh
.venv/bin/python -m pytest -q
npm run lint
node scripts/test-local-python.mjs
node scripts/workspace-smoke.mjs
node scripts/browser-smoke.mjs
```

Chrome captures desktop and mobile PNGs under the ignored .handoff/ux directory. The operational tests exercise actual local state transitions, including refresh, failure and retry. Their GitHub responses are test doubles. No live remote validation is implied.
