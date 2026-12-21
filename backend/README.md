# Running Handoff locally

Run from the repository root on macOS or Linux with Python 3.14, Node 26, npm and OpenSSL. The validated environment uses CPython 3.14.8 and Node 26.13.1. The browser test uses installed Chrome.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -c backend/constraints-local.txt -r backend/requirements-test.txt
npm ci
.venv/bin/python -m backend.local
```

If dependencies are already installed, only run the last command. Open [the issue desk](http://localhost:3000). The **Resolution lab** button expands the Python console within the desk. Ctrl+C stops the frontend, API and worker. For the production build use `npm run build` followed by `.venv/bin/python -m backend.local --production`. The browser runtime assets are staged from the installed package and the pure Python incident modules on startup or build. Restart after editing Python.

The lab and local evidence processing need no cloud credentials. Firebase AI, Firestore and GitHub require separate configuration. Keep credentials in an ignored local environment file or shell environment. Do not paste production logs into examples, tests or review comments.

## Where data goes

1. Each tab starts one dedicated Web Worker running Python with self-hosted Pyodide. It retains the workspace for the life of that page. The Next.js adapter forwards browser events, renders the returned view and calls browser SDKs. It loads approximately 9 MiB of WebAssembly plus the standard library. Incident strings are passed as JSON data, never interpolated into Python. A browser fallback still previews recognized masks if WebAssembly fails. Manual mask processing, comparison, report checklists, AI planning and proposal verification require the Python runtime.
2. Python normalizes log entries, masks recognized credentials and identifiers, maps UTF-16 selection offsets, extracts requests, errors and stack frames, and ranks provisional severity. The model can suggest a hypothesis and missing information. Confirmed observations are rendered directly from reviewed lines. A citation verifies that a line exists. It cannot establish a model's interpretation. Always review the masks, evidence and draft.
3. Model inference defaults to the device. There is no automatic cloud fallback. Cloud polishing or advice requires a separate review of the exact outgoing text. Saving a draft is a separate explicit Firestore write. The Python privacy check blocks these operations when it cannot run or detects remaining recognized secrets. Pattern masking cannot guarantee removal of arbitrary sensitive information.
4. FastAPI listens on loopback port 8100. Next.js rewrites the GitHub and lab paths to it. No HTTP endpoint accepts raw incident logs for analysis. The GitHub adapter receives branch selections, approved report text, test proposals and patches. It rechecks repository permissions, original file content, revision and review proof. OAuth state and opaque sessions are process-local. Use one API process. Restarting requires a new sign-in.
5. The QA worker is a separate Python process. It reads local lab jobs from SQLite under `.handoff/local.db`. The lab accepts a scenario selection, an optional reviewed patch digest and versioned decisions. No browser-provided code runs in FastAPI. The lab stores synthetic evidence and decisions locally. Changing the source, test or proposal invalidates approval. Cancellation invalidates pending results. A native child already running may finish before its result is discarded.
6. A Python-rendered console at `/pipeline` uses ordinary forms, short refreshes for active work and versioned decisions. It uses the existing colors and typography without requiring an additional browser framework. It evaluates a Python-led frontend for operational review. The existing issue editor remains in React for file handling, selections, Firebase and browser AI. FastAPI renders the panel with an autoescaped Jinja2 template. Ordinary form submissions and a refresh during active work keep it usable without client scripts.

## Work from an incident

1. Review the mask preview. Check the incident classification and provisional severity against cited lines. Unrecognized incidents can still produce a local evidence report.
2. Open **More actions** and **Suggest a fix**. Provide a source file with its repository path. For GitHub, **Match stack frames locally against GitHub paths** retrieves a read-only path index. Python in the browser compares it with local stack frames. Select a match and explicitly fetch its contents. A moved branch requires a new match. Truncated trees and indexes above 5,000 eligible files require manual selection.
3. Use **Identify affected functions** with a full file from the affected release. Python uses the AST for Python files and a lexical approximation for JavaScript and TypeScript. Partial excerpts, transpiled code, source maps and complex syntax can give incomplete matches.
4. **Check for a local repair** uses deterministic transformations. **Propose with on-device AI** asks the local model for structured guidance and a possible replacement. The device path fails closed if on-device inference cannot be confirmed. Cloud guidance uses separate payload review and consent. A generated patch always needs human review.
5. The browser downloads a catalog of known patch digests. **Verify this exact patch locally** appears for a byte match. Only the known digest and case are passed to the lab. The Python worker reconstructs the patch, checks its digest and verifies the pinned suite. Reference runs launched independently from the header say nothing about arbitrary submitted code. A successful fixture test does not establish that the deployed revision or production data match.

## Demonstrate all three incidents

Run each card in the resolution lab. Open the cited report, inspect the diff and native test, and compare before and after. Choose **Approve mock draft** to run the review fixture. The mock score is synthetic and clearly labeled. It cannot approve a GitHub PR. Choose **Approve local regression check** to run the preserved test against fixed and deliberately regressed copies. These decisions do not create or merge any PR. Refreshing an older page cannot approve a newer revision.

| Incident | Bug reproduced | Verified contract |
| --- | --- | --- |
| Duplicate webhook | Two records for one event | Stable record identity and one record, distinct events preserved |
| Missing Python profile | AttributeError on None | Validation error 400, valid names preserved |
| Checkout retry | 409 after a simulated persisted timeout | 200 with the original order, separate keys still work |

Only exact reviewed source and suite digests can run. The worker uses temporary directories, empty child environments, timeouts, Node permissions, and isolated Python with site imports disabled. These restrictions are insufficient for arbitrary untrusted code. Unknown source, unsupported tests and missing controls remain inconclusive. No container runtime is required for the reviewed fixtures.

## Docker execution

The default auto mode uses an approved local image ID when configured for that runtime. With no configured image it runs only the pinned fixtures natively. To require containers for every case, set these variables in the launching shell. Replace both placeholders with full immutable local image IDs from reviewed, credential-free Linux images containing Node 26 and Python 3.14 respectively.

```sh
export HANDOFF_QA=docker
export HANDOFF_NODE_IMAGE=sha256:REPLACE_WITH_64_HEX_DIGITS
export HANDOFF_PYTHON_IMAGE=sha256:REPLACE_WITH_64_HEX_DIGITS
.venv/bin/python -m backend.verification.protect
.venv/bin/python -m backend.verification.replay
```

Check for the docker executor, expected image IDs, passing controls, verified repairs and rejected regressions before relying on this mode. The CLI connects only through a local Unix socket and uses an empty temporary configuration. No image pulls, host credentials or repository mounts are requested. The read-only fixture mount contains the handler, suite and, for Node, reviewed reporter. Runs have a five-second default timeout, no network, a non-root user, dropped capabilities, read-only root, 16 MiB temporary filesystem, half a CPU, 256 MiB of memory and a 64-process limit. Timeouts trigger forced container cleanup. Missing images, daemon errors and invalid results fail verification. Run `.venv/bin/python -m backend.verification.isolation_check` on the reviewed Debian-based images to exercise the real container restrictions, timeouts and all three native suites. See the [validation report](../docs/local-validation.md) for the tested image digests. Arbitrary code remains disabled in every mode.

## Frontend boundary

The browser worker imports the allowlist in `public/incident-modules.mjs`. The same list controls staging. Python receives serialized events and returns a view of text, controls and explicit operations. Browser responses are matched to pending requests. Changing a draft invalidates an outstanding model response and any proposal approval.

| Component | Responsibility |
| --- | --- |
| `incidents/workspace.py` | Incident revisions, redaction history, accepted evidence, report lifecycle, AI requests and stale response checks |
| `incidents/interface.py` | Desk layout, available actions, status messages and confirmation views |
| `incidents/library.py` | Draft selection, local filtering, blocked saves and handling edits during a save |
| `incidents/repository.py` | GitHub file selection, branch checks, candidate review, cancellation and evidence actions |
| `app/page.tsx` | Event transport, immediate input echo, focus, selection, clipboard, dialogs and rendering |
| `app/firebase-adapter.ts`, `app/model-adapter.ts` | Firebase authentication, document transport, model SDKs and inference-source checks |
| `pipeline/` | Autoescaped Jinja2 views, SQLite leases, versioned approvals and QA transitions |

The adapter keeps a basic redaction preview for a failed WebAssembly startup. Full report generation and verification require the Python runtime. Raw incident input is never passed to a FastAPI rendering route.

## Local commands

```sh
.venv/bin/python -m pytest -q
.venv/bin/python -m backend.verification.protect
.venv/bin/python -m backend.verification.replay
npm run build
npm run lint
node scripts/test-local-python.mjs
# In another terminal while the local stack is running
node scripts/browser-smoke.mjs
```

The replay command runs the same CI entry point in temporary copies. It checks exit 0 on the protected tree and exit 1 when each individual defect returns. The replay command itself succeeds when all four exit codes and statuses match. The browser smoke test blocks requests off the local origin and simulates clicks on the mock approvals only.

For a local JSON document containing a logs string and optional baseline and notes strings, run `.venv/bin/python -m backend.incidents < incident.json`. Treat the output as sensitive. It includes the redacted preview, first difference, evidence index and structured analysis.

## GitHub and review

See [Verify Fix](../docs/verify-fix.md) for deployment prerequisites and the supported targets. In the issue desk, choose **Suggest a fix**, **GitHub file**, then sign in and fetch one file. Use **Check for a local repair** for the supported cases. For other files the model may propose an edit for your review. Check the exact diff, including any new native test, before approving a draft PR. The adapter refuses to replace a conflicting test.

Use **Verify Fix and Greptile review** to inspect a PR in the installed repository. Review matching revisions before dispatch. Refresh to load the Actions artifact and review. A missing review is unavailable. An unconfirmed thread blocks final approval. Suggested corrections require a fresh review and new verification after changes. Final approval is a local acknowledgment of the current evidence only. Merge is always a separate manual GitHub action.
