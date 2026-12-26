# Handoff

[Open the GenHacks demo](https://handoff-steel-pi.vercel.app) · [Full workspace guide](docs/operational-workspace.md)

Choose **GitHub** as the repository provider and sign in. Use **Load demo incident** and **Analyze incident** to run the reviewed webhook regression. Inspect the patch, before/after evidence and controls before preparing a draft. Publishing requires a separate approval. For browser-only reporting, paste your own logs, review masks and generate a draft locally.

## What runs where

Next.js serves the redesigned workspace. Pyodide handles log analysis and drafting in the browser. The Vercel Python function in `api/service.py` routes same-origin GitHub and pipeline requests to FastAPI. Only pinned fixtures and tests enter the native regression runners. Hosted runs advance within a request and store immutable revisions in private Vercel Blob, scoped by a seven-day browser cookie. Clearing the cookie loses access to that history. Blob retention is separate. Local installations keep SQLite and the separate worker.

Set `HANDOFF_GITHUB_ORIGIN` to `https://handoff-steel-pi.vercel.app` and register `https://handoff-steel-pi.vercel.app/api/github/auth` as a GitHub App callback. Configure the server-only GitHub variables in `.env.example` and a private production Blob store. The signed-in user needs push permission to the installed repository. GitHub Actions and external reviews depend on repository configuration. The explicitly labeled local simulation does not create GitHub evidence.

## Run the full workspace

Use Node 26 and Python 3.14 on macOS or Linux.

```sh
npm ci
python3.14 -m venv .venv
.venv/bin/python -m pip install -c backend/constraints-local.txt -r backend/requirements-test.txt
npm run build
.venv/bin/python -m backend.local --production
```

Open http://localhost:3000. See the [setup guide](docs/academic-guide.md#reproduce-the-local-environment) for Docker isolation and optional integrations. Keep credentials in local environment files outside version control.

## Archived academic release

The following instructions apply to the original tagged interface.

**Academic edition · v1.0.0-academic**

The official demonstration runs locally on macOS or Linux. The application is frozen at [78519ab](https://github.com/nisrineelmahdani/handoff/commit/78519abac9667b64875cecc32d4bf8197baec116). This edition adds documentation only.

[Installation](#run-locally) · [Three-case walkthrough](#demonstrate-the-three-cases) · [Pipeline and Python concepts](docs/academic-guide.md#pipeline) · [Validation and production limits](docs/operational-validation.md)

Handoff turns developer logs into editable issue reports and helps a reviewer check a proposed repair. Python runs in the browser for incident analysis and on the local machine for repository integration and regression verification.

**Start without credentials.** Follow [Run locally](#run-locally), open the desk and choose **Resolution lab**. The three bundled cases use real Python and JavaScript regression tests with explicitly simulated GitHub and Greptile decisions. To exercise the full workflow with source files, follow the [three demonstrations](docs/academic-guide.md#three-demonstrations).

## Architecture

```mermaid
flowchart LR
    User[Browser events] --> Bridge[React and browser adapters]
    Bridge --> Desk[Python workspace in a tab-local Pyodide worker]
    Desk --> View[View and requested operations]
    View --> Bridge
    Bridge -->|On-device inference| Model[Chrome model]
    Bridge -->|Explicit approved requests| Firebase[Firebase AI or Firestore]
    Bridge -->|Repository operations and reviewed contract IDs| API[Loopback FastAPI]
    API --> UI[Jinja2 review panel]
    API --> DB[(SQLite)]
    DB --> QA[Python QA worker]
    QA --> Tests[Reviewed Python and Node suites]
    API -->|Optional authorized actions| Repo[GitHub and Greptile evidence]
```

The worker owns incident state, masking, report generation, proposal review, saved-draft decisions and GitHub request preparation. React renders its view and connects browser APIs. FastAPI independently checks permissions, file revisions and approval proofs. See the [complete pipeline](docs/academic-guide.md#pipeline) and [privacy boundaries](backend/README.md#where-data-goes).

Raw logs remain in the tab. Review masks carefully before sharing. Cloud polishing sends the exact approved text. Saving writes the report title, Markdown and server-generated update time to Firestore. A reload clears unsaved editor state. SQLite retains local fixture runs and their decisions.

## Try Handoff

1. Under **Add logs**, open **Try an example** and choose **Checkout**. Handoff fills in the synthetic logs and three reproduction steps. Click **Preview redaction** to see the automatic hostname and bearer-token masks.
2. In the preview, select `demo_customer_8427` and click **Mask all matches**. Check that the original ID is gone from the preview, then click **Done masking**.
3. Once Chrome’s on-device model is downloaded, keep Handoff open, turn off Wi-Fi, and click **Generate draft locally**. For a first download, keep Wi-Fi on while Chrome prepares the model. Check the draft for `504`, `409 ORDER_ALREADY_EXISTS`, all three steps, and the redaction placeholders. If the model is unavailable, Python builds an evidence report. **Write manually** opens a blank Markdown template.
4. Reconnect, choose **More actions → Polish in cloud**, and read **What will be sent**. Try **Cancel** first, then reopen the review and choose **Send to cloud** when you’re ready.
5. Inspect the cloud diff and click **Accept polished draft**. Click **Save draft**, reload the page, and reopen the report under **Saved drafts** in the same browser profile.

![Checkout diff showing the review buttons and redacted log evidence](docs/checkout-cloud-diff.png)

The screenshot uses synthetic checkout data and a simulated cloud response.

## Run locally

Extract the source archive and open a terminal in the directory containing `package.json`. Use Python 3.14, Node 26, npm and OpenSSL. The tested versions were CPython 3.14.8 and Node 26.13.1. Installation requires package registry access or populated caches. Leave ports 3000 and 8100 free. Follow the [Python application guide](backend/README.md) for setup, architecture, data handling and tests. The local resolution lab uses synthetic input, native Python and Node tests, and explicitly mocked external reviews. Firebase and GitHub credentials are optional for this lab.

```sh
python3.14 -m venv .venv
.venv/bin/python -m pip install -c backend/constraints-local.txt -r backend/requirements-test.txt
npm ci
export NEXT_TELEMETRY_DISABLED=1
npm run build
.venv/bin/python -m backend.local --production
```

Open [the issue desk](http://localhost:3000). Choose **Resolution lab** to run reference regressions alongside the open draft. When a reviewed full-file patch matches, **Verify this exact patch locally** opens its matching case. For Firebase or GitHub configure the applicable entries from .env.example in .env.local. Keep existing environment files private.

For an isolated run, use the [pinned Docker setup](docs/academic-guide.md#reproduce-the-local-environment). Without configured images the default local runner accepts only digest-pinned native fixtures. Arbitrary source execution stays disabled in both modes.

The launcher starts Next.js, FastAPI and the independent QA worker. Press Ctrl+C to stop them. Repeat only the final command to restart. Local runs persist in `.handoff/local.db`. Unsaved editor text disappears on reload.

## Demonstrate the three cases

Open **Resolution lab** at the top of the desk. Use the synthetic reference cards, with no account or AI model required.

| Choose Run for | Before repair | After repair |
| --- | --- | --- |
| Duplicate webhook delivery | Two records for one event | One record, distinct events preserved |
| Missing Python profile | AttributeError on missing input | HTTP 400, valid profiles preserved |
| Checkout timeout and retry | Retry returns 409 | Retry returns 200 with the original order |

1. Run one card. Inspect its report, patch, native test and before/after controls.
2. Choose **Approve mock draft**. The Greptile score is simulated. No remote PR is created.
3. Choose **Approve local regression check**. Wait for **Regression protection demonstrated**.
4. Expand **CI evidence**. The fixed copy passes and the deliberately broken copy fails. Repeat for the other cards.

For the full editor workflow, follow the [log and source file guide](docs/academic-guide.md#three-demonstrations).

## Verify the installation

Stop the launcher first. Expect 204 passing Python tests. Replay succeeds when the fixed tree exits 0 and each deliberately regressed copy exits 1.

```sh
.venv/bin/python -m pytest -q
.venv/bin/python -m backend.verification.replay
npm run lint
npm run build
node scripts/test-local-python.mjs
.venv/bin/python -m backend.local --production
```

With Chrome installed, run `node scripts/browser-smoke.mjs` in another terminal. This test blocks external requests and intercepts GitHub review calls locally. See the [academic validation record](docs/operational-validation.md) and [earlier installation report](docs/local-validation.md).

## Firebase setup

1. Create a Firebase project and register a web app. Copy its `apiKey`, `authDomain`, `projectId`, and `appId` into the matching fields in `.env.local`. These values are part of the browser bundle. Use the web app's Firebase API key with Firebase API restrictions. Keep direct Gemini API keys, service-account credentials, and App Check debug tokens private. [Firebase API key guidance](https://firebase.google.com/docs/projects/api-keys)
2. In the Firebase console, set up **Firebase AI Logic** with the **Gemini Developer API** provider and keep App Check enforcement enabled for AI Logic. [Firebase AI Logic setup](https://firebase.google.com/docs/ai-logic/hybrid/web/get-started)
3. Enable **Anonymous** under **Authentication → Sign-in method**. Handoff restores the browser's Firebase session before creating an anonymous account. [Firebase Anonymous Auth](https://firebase.google.com/docs/auth/web/anonymous-auth)
4. Create the default **Cloud Firestore** database. Open its **Rules** tab, paste [firestore.rules](firestore.rules), and click **Publish**. The rules allow the authenticated owner to read, list, create, and update reports under `users/{uid}/drafts/{draftId}`. All other client access is denied. [Publishing Firestore rules](https://firebase.google.com/docs/firestore/security/get-started)
5. On localhost, open Chrome DevTools, expand **Development diagnostics**, and click **Test cloud AI** to generate the browser's App Check debug token during initial setup. Register it for your web app under **App Check → Apps → Manage debug tokens**, then retry. Once registered, cloud polishing works directly from the confirmation panel. [App Check debug provider](https://firebase.google.com/docs/app-check/web/debug-provider)

For hosted cloud polishing, register the web app with the **reCAPTCHA Enterprise** provider in Firebase App Check and add the hosting domain to the score-based key. Set the public site key as `NEXT_PUBLIC_FIREBASE_APPCHECK_SITE_KEY` in the Vercel Production environment, then deploy a new build. [Firebase App Check setup](https://firebase.google.com/docs/app-check/web/recaptcha-enterprise-provider)

## Try other inputs

- Select **CSV import** from **Try an example** and mask `demo.import@example.test`. The report should preserve row 17 and `INVALID_DATE (Expected YYYY-MM-DD)`.
- Choose or drop a UTF-8 `.log` or `.txt` file up to 1 MB to populate the log editor in your browser.
- To compare runs, expand **Add baseline logs**, paste a working run, and preview redaction. Check **Include comparison in local draft** to give the on-device model context around the first changed line.

## Checks

```sh
npm run lint
npx next typegen
npx tsc --noEmit
npm run build
```

If your sandbox blocks Turbopack from binding a local worker port, run `npm run build -- --webpack`.

## License

[MIT](LICENSE)

## Draft pull requests on GitHub

Configure a GitHub App with **Contents** and **Pull requests** read/write permissions and install it on the selected repository. Set the App callback URL to `<HANDOFF_GITHUB_ORIGIN>/api/github/auth`. Fill in the optional GitHub variables from `.env.example` on the server. Use the exact Handoff origin without a trailing slash. The private key may contain literal PEM newlines or escaped `\n` sequences.

Under **More actions → Suggest a fix**, choose **GitHub file** and sign in in the new tab, return to the editor, and check access. Choose a base branch and file path, then fetch the file. FastAPI supports one configured repository and a single UTF-8 source file up to 24 KB. Approve the redacted cloud payload, review the exact draft PR, and confirm **Open draft PR**. Reviewed targets can include the native test in the exact diff. Other regression suggestions are descriptions only. If the base moves, fetch it again and regenerate the patch.
