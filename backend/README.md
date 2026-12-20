# Python backend

Run commands from the repository root. See [verification](../docs/verify-fix.md) for the test environment and GitHub Actions entry point.

## Internal service

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
.venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8100 --no-access-log
```

Use GET /health for readiness. POST /internal/github/issue accepts a JSON object with a single url string and returns a normalized GitHub issue URL or HTTP 400 for invalid links. It makes no outbound requests. Keep this development service on loopback. It has no public authentication layer.

The Next.js route remains authoritative for GitHub sessions, redaction, review proofs and PR creation. No frontend requests or incident data are redirected. The issue validator is the first Python port for comparison before switching callers. New backend logic belongs in Python. Move individual services behind the existing Next.js interface only after parity tests and an authenticated internal transport are available.

The Actions verifier runs separately. Never expose the test runner via a public route. Only the reviewed demo hashes may enter the execution engine from GitHub.
