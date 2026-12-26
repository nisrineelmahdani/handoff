"""Run from the repository root with production requirements installed."""
import os
import secrets
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
origin = "https://handoff.example"
os.environ.update(VERCEL="1", HANDOFF_GITHUB_ORIGIN=origin, GITHUB_APP_ID="1",
                  GITHUB_INSTALLATION_ID="1", GITHUB_APP_CLIENT_ID="test",
                  GITHUB_REPOSITORY="test/example", GITHUB_APP_CLIENT_SECRET="unused",
                  GITHUB_APP_PRIVATE_KEY="unused", GITHUB_SESSION_SECRET=secrets.token_hex(32))
from fastapi.testclient import TestClient
from api.service import app
from backend.github.auth import Problem, SESSION, STATE
from backend.github.hosted import CookieSessions
from backend.pipeline.model import Pipeline, Stage, WORK
from backend.pipeline.worker import advance

with TestClient(app, base_url=origin, follow_redirects=False) as client:
    route = "/api/service?endpoint=api/github/auth"
    response = client.get(route + "&start=1")
    assert response.status_code == 307
    url = urlsplit(response.headers["location"])
    assert url.hostname == "github.com"
    params = parse_qs(url.query)
    assert params["redirect_uri"] == [origin + "/api/github/auth"]
    cookie = response.cookies[STATE]
    assert CookieSessions().get(cookie, STATE)[0] == params["state"][0]
    for value, purpose in [(cookie, SESSION), ("bad", STATE)]:
        try:
            CookieSessions().get(value, purpose)
        except Problem as exc:
            assert exc.status == 401
        else:
            raise AssertionError("Unexpected session accepted")
    assert client.get(route + "&state=wrong&code=invalid").status_code == 400
    assert client.get("/pipeline/contracts").status_code == 200
    assert client.post("/pipeline/start/webhook").status_code == 403
    assert client.post("/api/github", headers={"origin": origin}, json={"action":"status"}).status_code == 401
    for scenario in ("webhook", "profile", "checkout"):
        run = Pipeline(scenario=scenario)
        while run.stage in WORK:
            advance(run)
        assert run.stage == Stage.VERIFIED and run.current()
print("Hosted routing, cookie isolation, OAuth state, origin checks and three native contracts passed.")
