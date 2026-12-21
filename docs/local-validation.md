# Historical local validation report

This earlier installation run predates the academic freeze. See the [204-test validation record](operational-validation.md) for the final implementation.

The implementation was validated on branch `handoff/python-local` at `0dfa2ff`, starting from `22cd362`. The [academic guide](academic-guide.md) contains the installation steps, exact Docker image digests, pipeline diagram, algorithms and demonstration scripts.

## Publication assessment

The local academic demonstration is ready for review. The code was installed from a Git archive into a fresh temporary directory without a copied virtual environment, node_modules, local database, secrets or build output. This validates installation on the tested machine. It does not establish cross-platform support, a production deployment or live external approvals.

| Environment | Validated version |
| --- | --- |
| CPython | 3.14.8 |
| Node and npm | 26.13.1 and 11.20.0 |
| Next.js and Pyodide | 16.4.6 and 314.0.8 |
| Docker Engine | 29.9.1 |

The installation used a new venv, the committed pip constraints, npm ci with the committed lockfile, and normal package caches. The test environment uses httpx2 for Starlette TestClient while the GitHub HTTP client continues to use httpx. The ESM declaration resolved the Node module warning. The two optional dependency install scripts remain disabled. npm reports that ESLint 9.39.5 is deprecated. A separate strict installation of ESLint 10 failed on plugin peer dependencies. The release keeps the working lint toolchain.

## Results

| Check | Observed result |
| --- | --- |
| Baseline Pytest | 187 passed |
| Full Pytest after migration | 198 passed with no Pytest warnings |
| Pipeline, contract and recovery subset with Docker required | 21 passed, included in the 198 |
| Next.js production build and TypeScript check | Passed |
| ESLint | Passed |
| CPython dependency check | Fresh install and pip check passed. |
| Pyodide masking and offset parity | Passed without the previous module warning |
| Chrome with local requests only | Masking, comparison, unavailable model, general source inspection, unsupported repair, exact profile patch, 390-pixel layout check, cloud review cancellation and mocked GitHub PR preview passed |
| Chrome with Docker-backed worker | All three embedded scenarios reached local protection with the draft intact |
| Docker acceptance probes | Both runtime images passed |
| Native and Docker regression replay | Each accepted the protected tree and rejected all three individual regressions |

The new workspace tests exercise tab isolation, mask undo, stale model results, refusal to overwrite edits, exact approved payloads, outdated save blocking, retries, pending-save edits, superseded list reads and revision-bound GitHub operations. The tests also covered expired worker leases, application restart using the same SQLite database, rejection at both approval gates, cancellation, retry, superseded revisions, malformed model replacements, changed incidents, incorrect suites, inconsistent evidence, unresolved findings and unsupported PR repositories or branches. The browser test disabled the on-device model for fallback testing. Successful model parsing used controlled responses. GitHub, Greptile and cloud model behavior were tested with mocks or fixtures. No live PR, remote workflow, reviewer score or Firebase write was used to claim success.

### Native evidence

| Runtime and case | Original | Candidate | Controls | Deliberate reintroduction |
| --- | --- | --- | --- | --- |
| Python unittest · profile | AttributeError | Missing input accepted as the expected validation error | Passed both runs | Failed |
| Node test · webhook | 2 records | 1 record | Passed both runs | Failed |
| Node test · checkout | 409 retry | Expected 200 and matching order | Passed both runs | Failed |

The regression gate returned 0 on the fixed tree and 1 for each deliberately broken tree. The replay harness returned 0 after confirming the expected outcomes.

### Isolation evidence

The Python and Node images ran fixed probes through the production Docker transport. The probes checked UID and GID 65534, zero effective capabilities, no privilege escalation, a read-only root and fixture mount, an unsuccessful write to the fixture mount, writable temporary storage, absence of the Docker socket and absence of a synthetic parent credential. Cgroup v2 reported half a CPU, 268435456 bytes of memory, zero swap and 64 processes. The IPv4 route table had no routes and every non-loopback interface was down. Docker Desktop exposed inactive virtual interfaces. Checking their operational state avoided mistaking them for active network connections.

A 30-second sleep hit the two-second probe deadline in each runtime. Temporary probe directories disappeared. The final Docker container listing showed no remaining Handoff containers. The native suites ran with the standard five-second per-process deadline. The checks read cgroup enforcement settings without stress-testing resource exhaustion. They cover the tested machine and images. Arbitrary code remains disabled.

## Reproduce validation

To recreate the clean source tree from the validated code commit, use a new directory and then follow the installation guide. This exports committed files only.

```sh
release=$(mktemp -d)
git archive 0dfa2ff | tar -x -C "$release"
cd "$release"
```

Start in a shell without QA environment overrides after the installation steps. Use the guide's Docker exports for the second block.

```sh
.venv/bin/python -m pytest -q
.venv/bin/python -m backend.verification.replay
npm run build
npm run lint
node scripts/test-local-python.mjs
```

```sh
.venv/bin/python -m backend.verification.isolation_check
.venv/bin/python -m backend.verification.replay
.venv/bin/python -m pytest -q backend/tests/test_pipeline.py backend/tests/test_recovery.py backend/tests/test_contracts.py
.venv/bin/python -m backend.local --production
```

With Chrome installed and the application running, execute `node scripts/browser-smoke.mjs` in a second terminal. Use the default loopback ports 3000 and 8100. The application starts no remote jobs.

## Language audit

The local measurement counts committed source blobs by byte size, including tests and the new HTML template. It is independent of GitHub's remote Linguist cache.

| Source | Bytes | Share |
| --- | ---: | ---: |
| Python | 275,366 | 78.46% |
| TypeScript and TSX | 33,556 | 9.56% |
| CSS | 22,507 | 6.41% |
| JavaScript modules | 14,971 | 4.27% |
| HTML and Jinja2 | 4,557 | 1.30% |
| Total | 350,957 | 100% |

Python increased from 61.34% to 78.46% on the same five-category basis. TypeScript and TSX decreased from 94,885 to 33,556 bytes. The primary adapter in app/page.tsx decreased from 56,813 to 11,682 bytes. No language overrides were introduced.

```sh
git ls-tree -rl HEAD | awk '
/\.(py|tsx?|mjs|css|html)$/ {
  n=split($5,a,"."); ext=a[n]
  if(ext=="tsx") ext="ts"
  sizes[ext]+=$4
  total+=$4
}
END {for(ext in sizes) printf "%s %d %.2f%%\n",ext,sizes[ext],100*sizes[ext]/total}'
```

The largest remaining TypeScript file connects the tab-local Python worker to React, keyboard input, selection and browser operations. Separate adapters handle Firebase, model inference and Markdown presentation. The basic JavaScript masking preview remains available if WebAssembly cannot initialize. The Python worker is required for the full desk.

## Remaining boundaries

- The browser walkthrough uses a mocked GitHub status, fetch and PR review. It cancels before publication. External network calls are blocked during the walkthrough.
- Firebase saves and model replies are tested with controlled data. Live accounts, successful hardware-backed model inference, live Greptile scores and GitHub-hosted workflow runs remain unverified.
- The responsive check covers the primary repair view at 390 pixels and desktop interaction in Chrome. Other browsers and pixel-level parity remain unverified.
- The Docker probe verifies reviewed runtimes on this host. Neither the application nor the test suite enables arbitrary untrusted execution.
