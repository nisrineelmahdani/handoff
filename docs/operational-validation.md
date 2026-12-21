# Operational validation at 78519ab

[PR #8](https://github.com/nisrineelmahdani/handoff/pull/8) merged with the same Git tree as db248a9. The 204-test suite and reviewed regression replay passed on the PR. [Post-merge protection](https://github.com/nisrineelmahdani/handoff/actions/runs/50906588304) passed on main. Protection runs on pushes and pull requests. Branch protection settings were unchanged.

## Academic acceptance

Use the [local launcher and three-case walkthrough](../README.md#run-locally) for assessment. The frozen application passed [204 tests in CI](https://github.com/nisrineelmahdani/handoff/actions/runs/50903857515) and 204 tests locally. The local replay accepted the fixed tree and rejected each individual regression. The [pipeline diagram](academic-guide.md#pipeline) and [Python algorithms](academic-guide.md#python-concepts-to-explain) describe the implementation.

The lab uses synthetic inputs, real native tests and simulated external review. Only approved source and suite digests are executable. Keep arbitrary execution disabled. Review masks manually. Cloud sharing, saving and remote actions require separate decisions. The historical live checks below are optional evidence and require no repetition for assessment.

## Remote evidence

[PR #9](https://github.com/nisrineelmahdani/handoff/pull/9) targets demo/duplicate-webhook. Keep the target open for repeat validation. [Verify Fix run 50906778510](https://github.com/nisrineelmahdani/handoff/actions/runs/50906778510) compared 923c8fb with eb9b3fd using the unchanged approved three-test suite. Handoff retrieved artifact 17483852389 and validated the run, revisions, contract and evidence. The duplicate produced two records before and one after, with passing controls in both phases. This used native Node on GitHub Actions. Local Docker isolation is separately tested.

Evidence expires and is bound to the workflow revision. Recheck the PR revisions, obtain explicit approval and dispatch again if the base, head or main changes. Legacy PR #2 still lacks the reviewed suite.

## Outstanding integration work

- The authorized GitHub account dispatched the run. The handoff-issue-desk App requests Actions write permission, but the installation lacks it. An installation administrator must review and accept the updated repository permission. Retest through Handoff using a fresh session and explicit approval. Never place a personal token in the application.
- A fresh anonymous Firebase user created, read, updated and listed one synthetic Firestore draft. An unauthenticated read returned 403. The draft and anonymous user remain because client rules prohibit draft deletion. No private logs were submitted. Browser session restoration and cloud inference with registered App Check remain unverified.
- Chrome reported LanguageModel unavailable in a fresh headed profile. Repeat the synthetic prompt on a supported device with the model installed. Keep manual and deterministic fallback available.
- Vercel built the frontend. Protected preview access and hosted API and worker operation remain unverified. Current loopback routes require the local companion.

## Future deployment proposal outside the academic scope

Keep the academic installation local until hosted security review. Retain Pyodide masking in the browser. Never forward raw logs. Serve Next.js and FastAPI behind a single HTTPS origin with authenticated, same-origin API routes. Keep the lab loopback-only until a separate access policy is reviewed. Store GitHub credentials only in the API service.

For a hosted worker, migrate local job storage to a durable queue with scoped job identifiers, leases, expiry and idempotent retries. Run the worker on an independent private host, separate from the API and its secrets. Accept only approved fixture hashes. Use ephemeral non-root containers, pinned images, no network, read-only roots, bounded CPU, memory, processes and time, and disposable workspaces. Expose no Docker socket to job containers. Return only structured evidence. Require a fresh human decision before remote writes or dispatch. Keep arbitrary execution disabled.
