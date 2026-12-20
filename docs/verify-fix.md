# Verify Fix for duplicate webhooks

The infrastructure PR runs **Test Verify Fix** with the two original public handler blobs and the strengthened test from this branch. This validates the verifier. A live PR verdict additionally requires that exact test in the PR head.

## Local validation

Run from the repository root with Python 3.14.8 and Node 26.13.1.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements-test.txt
.venv/bin/python -m pytest -q backend/tests
```

For the real handler comparison, follow the download commands in `.github/workflows/test-verifier.yml` with `DEMO_SOURCES` exported to a temporary directory. Run Pytest again. Without those files the real-source test is explicitly skipped. CI supplies them and checks both file digests before execution.

The dispatch workflow uses `python -m backend.verification.github`. It requires only the Python standard library and Node. The Python engine handles GitHub reads, temporary directories, process timeouts, evidence classification and the version 1 JSON artifact. Node executes the unchanged test contract and reports structured events. The digest in `backend/verification/engine.py` must match the reviewed bytes from `scripts/webhook-contract.mjs`. The contract test detects drift.

The validated JavaScript implementation remains available at commit `c9111a6` in PR #4. Compare future changes against that commit in a separate worktree using the same DEMO_SOURCES and `node --test scripts/compare.test.mjs`.

## Dispatch after the infrastructure merges

1. Review the fix and include the exact bytes of `webhookTest.content` from `scripts/webhook-contract.mjs` at `demo/duplicate-webhook/webhook.test.mjs` in the proposed PR. The original PR #2 test lacks the controls and will be inconclusive.
2. Open Actions → Verify Fix → Run workflow on the default branch. Enter the open same-repository PR number, reviewed base SHA on `demo/duplicate-webhook` and current head SHA. Use full 40-character IDs. GitHub App dispatch requires Actions read and write access.
3. Inspect the job summary and download the attempt-specific JSON artifact within 14 days. Require the trusted workflow, successful run, matching repository, PR, run, attempt, workflow commit, test digest and still-current base and head before relying on a verified result. A stale, missing or failed run cannot establish verification.

The runner writes the same test bytes into two isolated temporary directories and reads the Node test reporter events. Verification requires the named duplicate assertion to fail with two records instead of one, both independent controls to pass, and the proposed handler to pass all tests with one record. A passing baseline is not reproduced. A regression on the proposed handler fails. Setup, runtime and unsupported-input errors are inconclusive. Changed revisions are outdated.

Only the reviewed demo handler hashes are eligible. Review new source before extending the allowlist. Node permissions, timeouts and an empty child environment are additional precautions. This test covers sequential in-memory deliveries only. It does not establish concurrent or persistent idempotency. The comparison is separate from the future required regression suite.
