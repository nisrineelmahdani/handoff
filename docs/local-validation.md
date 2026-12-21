# Local validation report

The implementation was validated on branch `handoff/python-local` at `1f41976`, starting from `85c5d38`. The [academic guide](academic-guide.md) contains the installation steps, exact Docker image digests, pipeline diagram, algorithms and demonstration scripts.

## Results

| Check | Observed result |
| --- | --- |
| Baseline Pytest | 162 passed |
| Full Pytest after migration | 187 passed, one Starlette TestClient deprecation warning |
| Pipeline, contract and recovery subset with Docker required | 21 passed, included in the 187 |
| Next.js production build and TypeScript check | Passed |
| ESLint | Passed |
| CPython dependency check | Passed in the installed environment. The pinned constraints also passed an offline dry run. |
| Pyodide masking and offset parity | Passed, with a Node module-format warning |
| Chrome with local requests only | Masking, comparison, missing model, general source inspection, unsupported deterministic repair and exact profile patch passed |
| Chrome with Docker-backed worker | All three embedded scenarios reached local protection with the draft intact |
| Docker acceptance probes | Both runtime images passed |
| Native and Docker regression replay | Each accepted the protected tree and rejected all three individual regressions |

The tests covered expired worker leases, application restart using the same SQLite database, rejection at both approval gates, cancellation, retry, superseded revisions, malformed model replacements, changed incidents, incorrect suites, inconsistent evidence, unresolved findings and unsupported PR repositories or branches. The browser test disabled the on-device model for fallback testing. Successful model parsing used controlled responses. GitHub, Greptile and cloud model behavior were tested with mocks or fixtures. No live PR, remote workflow, reviewer score or Firebase write was used to claim success.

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
| Python | 214,436 | 61.34% |
| TypeScript and TSX | 94,885 | 27.14% |
| CSS | 22,507 | 6.44% |
| JavaScript modules | 13,223 | 3.78% |
| HTML and Jinja2 | 4,557 | 1.30% |
| Total | 349,608 | 100% |

The original four-category calculation gives 62.15% Python, up from 59.05%. The complete five-category figure above includes the new template. Neither measurement reaches the 70–80% goal.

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

Of the original 98,812 TypeScript bytes, the net reduction was 3,927 bytes. The issue desk still holds 56,813 bytes, GitHub controls 10,935 and saved drafts 9,058. The other 18,079 bytes cover editor and report rendering, browser file handling, evidence links, fallback redaction, worker transport, types and framework configuration. Python now owns proposal construction, disclosure masking and undo, report projections, draft normalization, GitHub approval controls and persistent QA decisions. React still coordinates transient state, navigation, asynchronous SDK work, user confirmation and rendering. Replacing those interactions while preserving offline privacy and editor behavior remains unfinished.
