# Handoff operational pipeline audit

22 December 2026 · Local review of v1.0.0-academic at `a972b7fe713c22ed0aeaf4ecf03b479b002b5109` · Application tree equivalent to `78519ab` · No implementation or external operations

## Decision

Handoff can assist an operator with an unfamiliar incident through a reviewable proposal. It can prove specific repairs against three reviewed contracts. There is no demonstrated path from an unfamiliar production incident to a newly authored, independently verified repair, reviewed PR and permanent protection. Expanding model access alone would leave the test oracle, execution policy, revision tracking and enforcement gaps intact.

The immediate priority is to connect evidence across the existing paths while retaining explicit decisions and default denial. Keep the current reference pipeline as a control for future work. Do not use a passing lab card as evidence for a user's incident or a model-generated patch.

## Evidence standard

- **Current audit** — Read the application, workflows and tests on the local development branch. Compared with the merged application, only README and three documentation files differ. Ran `.venv/bin/python -B -m pytest -p no:cacheprovider -q` with 204 passes in 5.10 s. This is the local suite with its normal fixtures and provider doubles. Test names below are relative to `backend/tests/`.
- **Current probe** — A synthetic, previously unlisted inventory HTTP 500 and Python KeyError at line 2 in shop/inventory.py produced “Runtime exception”, high provisional severity, no known scenario, a unique path match and the function reserve on lines 1–2. Both local_repair and developer.propose declined. device_plan prepared a request. A hand-written response replacing indexing with dict.get parsed into a patch. No model was called. The inventory scenario was ineligible for native execution. Returning None could hide a missing SKU. The logs alone cannot establish the correct business rule.
- **Historical live evidence** — [Migration PR #8](https://github.com/nisrineelmahdani/handoff/pull/8), [webhook target #9](https://github.com/nisrineelmahdani/handoff/pull/9), [Verify Fix](https://github.com/nisrineelmahdani/handoff/actions/runs/50906778510), [post-merge protection](https://github.com/nisrineelmahdani/handoff/actions/runs/50906588304) and [operational notes](operational-validation.md). These are separate demonstrations. Prior Docker, Chrome, Firebase, GitHub and Greptile observations are historical. This audit did not rerun those services or assume old artifacts remain available.
- **Implemented** means a code path exists. **Tested with doubles** establishes handling of supplied responses. **Live** requires a recorded external result. **Proposed** items below are future work only.

## What actually connects

| Path | Input and execution | Durable outcome | Boundary |
| --- | --- | --- | --- |
| Issue desk | Human supplies logs, baseline, notes and optional source. Python in a tab-local worker produces evidence, reports and proposed edits. | Unsaved state ends with the page. Explicit Firestore saves persist drafts. | A saved Markdown document is insufficient to resume the full workflow. |
| Resolution lab | Scenario selector and optional known patch digest enter FastAPI. A separate worker reads bundled logs, original files and test contracts. | SQLite records fixture stages, decisions and replay results. | A matching digest links a patch to a fixture. It does not link runtime conditions, the user's logs, a deployed build or an actual PR. |
| GitHub controls | An operator selects an installed repository revision, reviews a candidate, opens a draft, inspects a PR or authorizes dispatch. | Remote branches, PRs, comments and expiring Actions artifacts. Final approval is returned locally. | No durable end-to-end relationship with a lab run. No automatic merge. |
| Continuous checks | Push or PR triggers CI for this repository. | Check conclusion against the existing catalog. | No general onboarding of a new incident's test or enforcement across installed repositories. |

## Stage audit

### 1. Production incident intake

**Source** — `app/page.tsx`, `public/incident-worker.mjs`, Python modules in `backend/incidents/` including `workspace.py`, `engine.py`, `privacy.py`, `library.py` and `editor.py`.

**Input → output** — Pasted or imported logs, optional comparison run and reproduction notes become normalized lines, an editable mask preview, reviewed text and a source revision. Analysis is local. Input replacement invalidates dependent work. Draft persistence uses a separate explicit Firestore action. The lab reads synthetic incident.log files from disk.

**Mechanism and evidence** — Deterministic transformations, manual selection masking and browser file handling. No intake model. Depends on browser WebAssembly, Pyodide and the worker bridge. Firebase is optional. Previous synthetic Firestore create, update, list and read succeeded and unauthenticated read was denied. `test_incidents.py`, `test_analyst.py` (nested credentials and PEM), `test_workspace.py` (changed logs, pending saves), `test_browser_workflows.py` (privacy and stale responses) and `scripts/browser-smoke.mjs` cover different layers.

**Limits** — No continuous production feed, deployment identity, deduplication across incidents, alert correlation or reliable evidence of which revision was deployed. Pattern masking can miss secrets or remove useful identifiers. Unsaved raw evidence is deliberately ephemeral. Preserve local processing and review of exact outbound material. Do not build a remote raw-log intake route.

### 2. AI incident analyst

**Source** — `backend/incidents/{analyst,inspection,grounding,ai,reports,prompts,workspace}.py` and `app/model-adapter.ts`.

**Input → output** — Reviewed lines, optional baseline, notes and frames become provisional category and severity, observations with line references, hypothesis, gaps and editable Markdown. Structured and textual parsing, regex rules, HTTP codes and ordered evidence match three known scenarios and broader categories such as database contention or rate limiting. Missing evidence can yield unclassified results. General classifications do not select an executable scenario.

**AI and evidence** — A known evidence report can bypass inference. Optional device drafting uses the browser SDK. Grounding reconstructs observations from evidence and constrains model suggestions. A deterministic fallback preserves an approved comparison. Cloud polishing is a separate payload approval. The adapter checks inference source. Previous Chrome availability was negative and live cloud inference was not established. Tests in `test_inspection.py`, `test_ai.py`, `test_reports.py` and `test_workspace.py` cover malformed input, model-shaped responses, grounding, comparison consent, cancellation and fallback. The new inventory probe confirms actual general classification.

**Limits** — A cited line verifies presence, not causation. No demonstrated causal graph, cross-service timeline, trace linkage, release comparison or calibrated confidence. Treat logs as untrusted data that may contain instructions. Keep ambiguous facts separate from inferred explanations and require a human-confirmed expected outcome.

### 3. AI developer and repository integration

**Source** — `backend/incidents/{repository,inspection,desk,ai,repairs,workspace}.py`, `backend/developer.py`, `backend/github/{auth,routes,pulls,patch}.py`, `app/model-adapter.ts`.

**Input → output** — An authenticated GitHub App can retrieve a branch SHA, filtered recursive path index and selected file. Paths are matched against stack frames locally. Python AST and approximate JS/TS scanning rank possible functions. Indexing rejects truncated or over-5,000 eligible paths and filters large, hidden and vendor entries. Selected source, report and evidence feed a proposal with verification guidance, change summary, test text and optional replacement. A pasted file can support advice. A GitHub candidate requires matching fetched repository context.

**Mechanisms** — Three deterministic transformations exist. The worker additionally requires matching original bytes, path, scenario and evidence. The browser accepts structured on-device or separately consented cloud responses for unfamiliar files. Python replacement syntax is checked. It can produce a single-file patch. The server checks the reviewed file content and revision, masked report, path and proof before an approved draft write. Eligible known targets can include a missing approved suite. For other patches the proposed test is text in the PR description. A draft can precede executable QA.

**Evidence** — Historical live App authentication and file retrieval succeeded. A real target PR was prepared using operator credentials. This does not establish browser-to-App publication of an AI-authored patch. `test_inspection.py::test_structured_proposal_is_advisory` supplies JSON. `test_github.py` exercises patch round trips, review tampering, moved branches, draft retry and test-file conflicts using test clients. `test_desk.py` and `test_browser_workflows.py` cover browser decisions.

**Limits** — No general dependency graph, multi-file repair planning, build/type validation, independent behavioral specification or live proof of useful novel model edits. Branch selection does not establish deployed SHA. Model output can be logically wrong even when syntactically valid. Source and report content can be sensitive. Keep content retrieval least-privileged and require separate review for external disclosure and repository writes.

### 4. AI QA engineer and Verify Fix

**Source** — `backend/verification/{generate,native,engine,container,github}.py`, `backend/developer.py`, `backend/github/actions.py`, `.github/workflows/verify-fix.yml`, `demo/`, `backend/fixtures/`.

**Input → output** — Scenario evidence selects a trigger. Generation reconstructs a test case inside a reviewed suite, preserving controls. A repeated event maps to synthetic equal IDs, a timeout then conflict to an order retry, and a missing profile to a defined HTTP 400 response. The expected behaviors are authored contract knowledge. The generated file must reproduce the approved bytes. Python uses unittest for the profile regression and JavaScript uses node:test. Pytest tests the orchestration.

**Execution** — Original, candidate and suite must pass a digest allowlist. The same suite runs before and after. Verification requires the expected reproduction and passing controls followed by a pass. Other outcomes include failed, not_reproduced and inconclusive. Native execution is possible for pinned cases in auto mode. Docker mode uses local SHA-256 images, no network, read-only mounts, dropped capabilities, non-root UID, CPU, memory and PID limits, timeout and cleanup. Docker does not broaden eligibility. No AI chooses or independently evaluates a new oracle.

**Remote path** — Dispatch is gated by exact revisions and supported demo base branches. The trusted default-branch workflow fetches specific files, checks the PR identity and writes evidence. The client checks the workflow revision, run attempt, artifact shape, hashes, controls and result. A requested run is not a pass. PR #9 showed two records before and one after, controls passing both times. It used native Node on Actions and an authorized GitHub account. App installation Actions access remained unavailable in the last record. Legacy PR #2 was correctly inconclusive.

**Evidence and gaps** — `test_native.py`, `test_container.py`, `test_contracts.py`, `test_verification.py` and `test_reviews.py` cover rejection before execution, invalid controls, timeouts, stale revisions and artifact binding. Historical isolation probes used real Docker. A novel valid fix or new test cannot be executed by this path. It does not run a full repository with dependencies or infer expected behavior from arbitrary logs. Native permissions are insufficient for untrusted code. A failed setup must stay distinct from a reproduced defect. Keep all unknown bytes non-executable.

### 5. AI code reviewer

**Source** — `backend/github/reviews.py`, `backend/github/actions.py`, `backend/incidents/repository.py`, `backend/pipeline/{worker,approval}.py`.

**Input → output** — PR metadata, bot summaries, inline comments and GraphQL resolution states become head-scoped confidence, pending findings and optional correction guidance. Earlier unresolved or unconfirmed threads still count. Missing, stale and incomplete review states cannot establish readiness.

**AI and evidence** — Greptile is the external AI reviewer. Handoff deterministically retrieves and parses its responses. PR #8 received real review and subsequent corrections, reaching 5/5. This was a human-operated development cycle. The lab constructs a mock 4/5 summary and a synthetic revision. `test_reviews.py` covers spoofing, stale summaries and unresolved older comments. `test_review_panel.py` checks available actions. `test_pipeline.py` uses simulation.

**Limits** — No demonstrated automatic review trigger from an operational case, durable per-finding work queue or confirmation that the same new repair passed QA and Greptile. Formatting and pagination can limit parsing. A bot score is not proof of correctness. Treat finding text as untrusted, including when passed into a prompt. Keep resolution independent of the developer's assertion that a fix was made.

### 6. Human approval

**Source** — `backend/pipeline/{model,store,worker,approval,views}.py`, `backend/github/{pulls,actions}.py`, `backend/incidents/repository.py`.

**Input → output** — The lab accepts versioned approve, reject, cancel and retry events. SQLite retains stage state and lease information. Worker results can be discarded on conflict. Retrying clears evidence and approvals. Approval of the simulated draft and of local replay are separate decisions. The GitHub path separately gates draft publication, dispatch and final local acknowledgement. None is an AI decision.

**Evidence integrity** — The final packet checks a reviewed scenario, verified evidence, a current review, thread state, nonempty PR body, scoped changes and file hashes. A ten-minute HMAC binds the user, repository and snapshot. A fresh read and explicit approval are required. The decision returns merged=false. A score threshold is not enforced by material(). A nonempty PR body does not prove incident provenance. No durable GitHub approval, merge or external branch enforcement follows from this local acknowledgement.

**Tests and gaps** — `test_pipeline.py`, `test_recovery.py`, `test_reviews.py::test_final_approval_invalidates_on_changed_evidence` and `test_review_panel.py` exercise stale decisions, rejected attempts, lease recovery and missing evidence. No demonstration of a complete live sign-off on a new AI fix. In-memory sessions and tab state differ from durable lab decisions. A local approval is not a remote authorization primitive. Preserve all explicit gates and invalidate decisions whenever their evidence changes.

### 7. Continuous protection

**Source** — `.github/workflows/{regression,test-verifier}.yml`, `backend/verification/{protect,replay,native}.py`, `backend/pipeline/worker.py`.

**Input → output** — Push and pull request events run the fixed TARGETS catalog where the workflow is present. Missing or unapproved content prevents success. The replay uses temporary copies to restore one bug at a time. A passing fixed copy and a failing regressed copy demonstrate the check. The lab simulates repository history and runs real tests. The CI gate is deterministic.

**Evidence** — Historical remote CI succeeded on main and on the release, and controlled replay rejected each reintroduced defect. See `test_native.py::test_reproduce_repair_reintroduce`, `test_recovery.py` and [release CI](https://github.com/nisrineelmahdani/handoff/actions/runs/50912222412). No production recurrence was detected or prevented as part of this audit.

**Limits** — Tests on a demo branch do not install a permanent check in a different application. The present gate can reject a benign refactor because a source digest changed. It does not enroll arbitrary new regressions, monitor deployment health or guarantee GitHub blocks merging. Required checks are an independent administrative control. Verify effective enforcement separately before claiming prevention.

## Feedback loops and failure handling

| Transition | Existing behavior | Missing feedback and safe next state |
| --- | --- | --- |
| Analyst → Developer | Report and selected excerpt inform a request. | Bind approved expected behavior, deployment SHA and source evidence. Ask for context on ambiguity. |
| Developer → QA | Known contract digest selects a reconstructed reference run. Other candidates can carry text guidance. | Record candidate and suite identity independently. Show unsupported explicitly. Do not borrow a lab result. |
| QA → Developer | Failure stops the worker. Retry can replay the same inputs. | Distinguish invalid test, failed control, setup failure, non-reproduction and persisting bug. Route only actionable, redacted observations to a new proposal. Require human selection and a bounded attempt count. |
| Reviewer → Developer | correction_request selects an unresolved finding. Repository.finish opens a fix payload for review when the desk is eligible. | Ensure selected source and finding actually correspond to the reviewed PR head. No automatic patch, commit, thread closure or retry. If context is unavailable, request a fresh fetch. |
| Developer → QA → Reviewer | Changed evidence can invalidate approval. Operators can refresh a review and re-dispatch. | Link each attempt to its parent, new head and finding IDs. Rerun controls, collect a fresh review and surface unresolved old threads. Never carry a prior pass to a changed revision. |
| Reviewer → Human → Protection | Local decision and separate CI checks exist. | Persist an auditable decision, observe a separately authorized merge and confirm a regression job at the merged revision. Never mark protection active just because a run was requested. |

**Important ordering constraint** — A real PR often needs to exist before Greptile reviews it. Treat a human-approved draft as an explicit intermediate write. QA of a local proposal, publication consent, PR-head verification, final human approval and manual merge are distinct. A final approval must not retroactively authorize earlier disclosure, execution or writes.

## Prioritized operational roadmap for approval

### P0 · Establish trustworthy evidence across the current paths

1. **Case and attempt identity in Python.** Connect a reviewed, minimized incident summary to repository ID, selected and deployed revisions, source path, candidate/test digests, origin, executor, PR, run/attempt, review and decision. Keep raw logs in the tab. Separate simulated, local, live, unavailable and stale states per stage. Persist only consented non-sensitive metadata. **Exit** — restart, cancel, retry, concurrent completion and revision change cannot resurrect a stale pass. A lab score cannot satisfy a live gate.
2. **One connected vertical slice using existing contracts.** Link a known proposal to its exact lab evidence and a separately approved draft. Inspect that same PR, check capabilities before dispatch, retrieve the current artifact and review, and present one final decision. Use recorded provider doubles locally and reserve live calls for separate authorization. **Exit** — one supported case is traceable through all gates. Missing Actions permission, unavailable review or a changed head stops at the correct step. Preserve the existing 204 tests.

### P1 · Move beyond the three incidents without widening execution privileges

3. **Unseen incident and repository context.** Capture expected versus observed behavior and human-confirmed release mapping. Retrieve a bounded set of related source and test files by immutable revision, with local ranking and explicit selection. Keep production source out of remote model prompts unless specifically reviewed. **Exit** — unseen Python and JavaScript incidents plus conflicting or missing frames produce cited hypotheses or abstention. No accidental disclosure.
4. **Independent developer and QA proposals.** Generate a typed repair proposal and a separate behavioral test plan from approved evidence. Require synthetic inputs, a failure signature, an expected outcome and negative and positive controls. Validate diffs, syntax and test structure as data only. Identify model, deterministic and human origins. **Exit** — held-out cases include a plausible wrong patch, a test that passes on both versions, a tautological test and a missing business rule. Mark unassessed cases honestly. No novel source executes.
5. **Reviewed contract admission.** Define who may approve a new trusted fixture, suite and runner, independently of the proposal. Maintain default denial and current isolation. The proposal must never self-authorize by supplying its own digest. **Exit** — a separately reviewed fourth contract can reproduce a failure, pass after repair and reject a reintroduction. Any unapproved byte change, missing control, timeout or unknown environment blocks verification. General untrusted execution is outside this roadmap.

### P2 · Close correction and protection loops

6. **Bounded correction cycles.** Carry a selected finding or sanitized QA failure into a linked attempt. Require human review before disclosing context, writing or dispatching. Keep the original test expectation fixed unless separately reapproved. **Exit** — exercise wrong repair → failure → corrected proposal → fresh QA → unresolved review → corrected head → fresh review → human acceptance or rejection. Stop on duplicate proposals, exhausted retries or provider outage. Confirm edit invalidation after every step.
7. **Prove continuous protection.** Associate the reviewed test with the intended destination repository, exact path and merged commit. Distinguish a test present, a check executed, a required check enforced and post-deployment monitoring. **Exit** — a controlled authorized reintroduction fails for the intended reason, an unrelated valid change succeeds under a reviewed contract, and missing CI is reported as unprotected. No branch policy changes without separate approval.

## Decision requested for later work

Start with P0 on a separate development branch. Its deliverable should be a verifiable history of one incident, including every human decision and failure path. Defer expansion of execution privileges, hosted infrastructure, external permissions and autonomous writes. For operational readiness, measure held-out incident handling, useful proposal quality, test discrimination, stale-evidence rejection and review closure separately. A single composite confidence score would obscure the failure boundaries.
