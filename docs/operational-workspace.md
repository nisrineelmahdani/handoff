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
2. Inspect the hypothesis, patch origin and native test. Compare two records before with one after. Check both controls and the executor under test evidence.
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
node scripts/model-smoke.mjs
node scripts/workspace-smoke.mjs
node scripts/browser-smoke.mjs
```

Chrome captures desktop and mobile PNGs under the ignored .handoff/ux directory. The operational tests exercise actual local state transitions, including refresh, failure and retry. Their GitHub responses are test doubles. No live remote validation is implied.

## Observe an existing public webhook PR

For a dedicated loopback demonstration, configure the installed GitHub App
as described in the README. Set HANDOFF_GITHUB_ORIGIN=http://127.0.0.1:3000
and HANDOFF_PUBLIC_EVIDENCE=1 on the local server before startup. This opt-in
mode lets local visitors inspect a PR on the configured public repository.
Leave it disabled on shared hosts. If the installation lacks Actions read,
supply HANDOFF_ACTIONS_READ_TOKEN to the server only. Prefer a fine-grained
token limited to the target repository with read access to Actions, metadata
and contents. Never put credentials in browser settings or QA inputs.

Run the QA worker and app, then use the GitHub path, load the duplicate
webhook demo, analyze it and link the existing matching PR. To reproduce the
browser check against the original demonstration repository, run

```sh
HANDOFF_OBSERVE_PR=9 node scripts/live-evidence.mjs
```

The check needs Chrome, the trusted Docker images and a compatible PR.
It saves screenshots under .handoff/ux/live and reloads the same incident.
Existing evidence is historical. Refresh to check the PR head and review
again. A default-branch regression run records that revision's result and
does not establish branch protection or inclusion of the proposed repair.
The observer cannot publish, dispatch or approve. Those actions use the
signed-in workflow and require explicit authorization. No merge is automatic.

## Try the three inference modes

Choose **AI mode** beside the repository selector. The demo uses the bundled failing source. For a new incident, paste synthetic logs, review the local masking, and choose **Done masking**. In the draft view, use **Add source code** for a repository-relative path and excerpt, or use a previously selected GitHub file. Select **Analyze** with the chosen mode. The separate local draft action remains available.

- **On-device** uses Chrome's native Prompt API with English text inputs and outputs. Python supplies the response schema for structured requests and validates the result. A failed local request never switches to Firebase automatically.
- **Cloud** shows the outgoing incident payload before sending it to Gemini. Check for secrets, proprietary code and identifiers that masking missed. Cancel to edit. Only **Approve and send** authorizes that payload. Production needs Firebase App Check configured at build time. Never commit configuration secrets.
- **Hybrid** tries local inference first. If a response is missing, invalid or lacks a suitable edit for the supplied source, review the cloud request or choose **Continue locally**. Keeping a local suggestion does not make it executable.

The model returns a hypothesis, next check, proposed change, test idea and optionally a complete replacement excerpt. Python builds the diff and checks redaction placeholders and Python syntax where applicable. For reviewed fixtures, only the digest of an exact matching edit can select the corresponding local contract. The worker independently reconstructs and validates the patch and runs the pinned test. If the model differs, its suggestion stays unverified and the UI identifies the deterministic repair used in QA. A model's proposed test is never run automatically.

Unseen incidents can receive model proposals and source-specific patches. They need a reviewed contract for local execution. Check the proposed diff separately from the before/after evidence. Model text stays in browser memory unless you explicitly add it to a report and share it. Reloading a fixture restores recorded deterministic evidence and contract data, without replaying model calls.

The model smoke test intentionally disables the device API and blocks outbound requests. To verify live inference separately, use a supported Chrome profile and an authorized Firebase project. Confirm that the model label and hypothesis appear. A fallback message or successful Docker run alone cannot demonstrate inference.

### Check local inference in a regular Chrome profile

After rebuilding and restarting the production server, use a fresh workspace in the Chrome profile with Gemini Nano installed. Select **On-device**, then **Load demo incident** and **Analyze incident**. Look for **AI hypothesis** and **Gemini Nano · On-device**. If **Inspect AI patch** appears, compare its proposed edit with the deterministic patch that actually entered QA. An unverified suggestion is a successful inference with no matching reviewed contract. Under **AI second opinion**, **Analyze on device** makes another independent local request.

Chrome availability only establishes model readiness. The UI distinguishes an absent API, an availability check error, model unavailability, download or initialization problems, inference errors, empty replies, JSON parsing errors and Python validation failures. Local responses stay in browser memory. Reloading a run restores verified evidence without repeating inference.
