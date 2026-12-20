# Verify Fix for reviewed Python and JavaScript targets

The infrastructure PR runs **Test Verify Fix** with the two original public handler blobs and the strengthened test from this branch. This validates the verifier. A live PR verdict additionally requires that exact test in the PR head.

## Local validation

Run from the repository root with Python 3.14.8 and Node 26.13.1.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements-test.txt
.venv/bin/python -m pytest -q backend/tests
```

The offline test reconstructs the original webhook fix from the checked-in version and verifies its exact digest. CI also checks the two pinned GitHub blobs. Run the following commands to check all three contracts and demonstrate regression rejection without changing the working tree.

```sh
.venv/bin/python -m backend.verification.protect
.venv/bin/python -m backend.verification.replay
```

The dispatch workflow uses `python -m backend.verification.github`. It requires only the Python standard library and Node. The Python engine handles GitHub reads, temporary directories, process timeouts, evidence classification and the version 1 JSON artifact. Node executes the unchanged test contract and reports structured events. The digest in `backend/verification/engine.py` must match the reviewed bytes from `scripts/webhook-contract.mjs`. The contract test detects drift.

The validated JavaScript implementation remains available at commit `c9111a6` in PR #4. Compare future changes against that commit in a separate worktree using the same DEMO_SOURCES and `node --test scripts/compare.test.mjs`.

## Live dispatch prerequisites

The installed target repository must contain the trusted workflow and Python verification package on its default branch. Enable the GitHub App Actions read permission for inspection and write permission for explicitly approved dispatches. The PR must be open in that repository. No branch protection is changed by this code. Making regression checks required is a separate owner decision.

| Scenario input | Base branch | Source and native test |
| --- | --- | --- |
| webhook | demo/duplicate-webhook | webhook.mjs and webhook.test.mjs |
| profile | demo/null-profile | profile.py and test_profile.py |
| checkout | demo/checkout-504-409 | checkout.mjs and checkout.test.mjs |

Use the directory with the same name as the base branch. The source must match the approved baseline. Test byte digests and reviewed handler digests are in backend/verification/native.py. The live artifact check requires a workflow commit still at the default branch tip. If that branch moves, rerun verification. The client examines up to 100 runs and treats saturated review pages as incomplete.

## Webhook example

1. Review the fix and include the exact bytes of `webhookTest.content` from `scripts/webhook-contract.mjs` at `demo/duplicate-webhook/webhook.test.mjs` in the proposed PR. The original PR #2 test lacks the controls and will be inconclusive.
2. Open Actions → Verify Fix → Run workflow on the default branch. Enter the open same-repository PR number, reviewed base SHA on `demo/duplicate-webhook` and current head SHA. Use full 40-character IDs. GitHub App dispatch requires Actions read and write access.
3. Inspect the job summary and download the attempt-specific JSON artifact within 14 days. Require the trusted workflow, successful run, matching repository, PR, run, attempt, workflow commit, test digest and still-current base and head before relying on a verified result. A stale, missing or failed run cannot establish verification.

The runner writes the same test bytes into two isolated temporary directories and reads the Node test reporter events. Verification requires the named duplicate assertion to fail with two records instead of one, both independent controls to pass, and the proposed handler to pass all tests with one record. A passing baseline is not reproduced. A regression on the proposed handler fails. Setup, runtime and unsupported-input errors are inconclusive. Changed revisions are outdated.

Only the reviewed demo handler hashes are eligible. Review new source before extending the allowlist. Node permissions, timeouts and an empty child environment are additional precautions. This test covers sequential in-memory deliveries only. It does not establish concurrent or persistent idempotency. The separate regression workflow checks the preserved suites on pushes and pull requests. An unreviewed handler change fails closed until its contract is reviewed.
