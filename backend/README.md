# Running Handoff locally

Run from the repository root on macOS or Linux with Python 3.14, Node 26, npm and OpenSSL. The validated environment uses CPython 3.14.8 and Node 26.13.1. The browser test uses installed Chrome.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements-test.txt
npm ci
.venv/bin/python -m backend.local
```

If dependencies are already installed, only run the last command. Open [the issue desk](http://localhost:3000) or [the local resolution lab](http://localhost:3000/pipeline). Ctrl+C stops the frontend, API and worker. For the production build use `npm run build` followed by `.venv/bin/python -m backend.local --production`. The browser runtime assets are staged from the installed package and the pure Python incident modules on startup or build. Restart after editing Python.

The lab and local evidence processing need no cloud credentials. Firebase AI, Firestore and GitHub require separate configuration. Keep credentials in an ignored local environment file or shell environment. Do not paste production logs into examples, tests or review comments.

## Where data goes

1. The Next.js issue desk handles input, manual masking, editing and Firebase browser SDK calls. The disposable Web Worker runs Python with self-hosted Pyodide. It loads approximately 9 MiB of WebAssembly plus the standard library. Incident strings are passed as JSON data, never interpolated into Python. The page keeps a local fallback for preview and comparison when WebAssembly cannot load.
2. Python normalizes log entries, masks recognized credentials and identifiers, maps UTF-16 selection offsets, extracts requests, errors and stack frames, and ranks provisional severity. The model can suggest a hypothesis and missing information. Confirmed observations are rendered directly from reviewed lines. A citation verifies that a line exists. It cannot establish a model's interpretation. Always review the masks, evidence and draft.
3. Model inference defaults to the device. There is no automatic cloud fallback. Cloud polishing or advice requires a separate review of the exact outgoing text. Saving a draft is a separate explicit Firestore write. The Python privacy check blocks these operations when it cannot run or detects remaining recognized secrets. Pattern masking cannot guarantee removal of arbitrary sensitive information.
4. FastAPI listens on loopback port 8100. Next.js rewrites the GitHub and lab paths to it. No HTTP endpoint accepts raw incident logs for analysis. The GitHub adapter receives branch selections, approved report text, test proposals and patches. It rechecks repository permissions, original file content, revision and review proof. OAuth state and opaque sessions are process-local. Use one API process. Restarting requires a new sign-in.
5. The QA worker is a separate Python process. It reads local lab jobs from SQLite under `.handoff/local.db`. The lab accepts a scenario selection and decisions only. No browser-provided code runs in FastAPI. The lab stores synthetic evidence and decisions locally. Changing the source, test or proposal invalidates approval. Cancellation invalidates pending results. A native child already running may finish before its result is discarded.
6. A Python-rendered console at `/pipeline` uses ordinary forms, short refreshes for active work and versioned decisions. It uses the existing colors and typography without requiring an additional browser framework. It evaluates a Python-led frontend for operational review. The existing issue editor remains in React for file handling, selections, Firebase and browser AI. Jinja2 and HTMX are not required.

## Demonstrate all three incidents

Run each card in the resolution lab. Open the cited report, inspect the diff and native test, and compare before and after. Choose **Approve mock draft** to run the review fixture. The mock score is synthetic and clearly labeled. It cannot approve a GitHub PR. Choose **Approve local regression check** to run the preserved test against fixed and deliberately regressed copies. These decisions do not create or merge any PR. Refreshing an older page cannot approve a newer revision.

| Incident | Bug reproduced | Verified contract |
| --- | --- | --- |
| Duplicate webhook | Two records for one event | Stable record identity and one record, distinct events preserved |
| Missing Python profile | AttributeError on None | Validation error 400, valid names preserved |
| Checkout retry | 409 after a simulated persisted timeout | 200 with the original order, separate keys still work |

Only exact reviewed source and suite digests can run. The worker uses temporary directories, empty child environments, timeouts, Node permissions, and isolated Python with site imports disabled. These restrictions are insufficient for arbitrary untrusted code. Unknown source, unsupported tests and missing controls remain inconclusive. No container runtime is required for the reviewed fixtures.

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
