"""Smoke-test the local ASGI application without a network listener."""

import asyncio
import json

import pytest

from backend.main import app


@pytest.mark.parametrize("path, payload, status, expected", [
    ("/health", None, 200, {"status": "ok"}),
    ("/internal/github/issue", {"url": "https://github.com/o/r/issues/2#note"}, 200,
     {"url": "https://github.com/o/r/issues/2"}),
    ("/internal/github/issue", {"url": "https://other.example/o/r/issues/2"}, 400,
     {"detail": "Enter a GitHub issue URL."}),
])
def test_http(path, payload, status, expected):
    events = []

    async def receive():
        return {"type": "http.request", "body": json.dumps(payload).encode()}

    async def send(event):
        events.append(event)

    asyncio.run(app({
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
        "method": "POST" if payload else "GET", "path": path, "query_string": b"",
        "headers": [(b"content-type", b"application/json")],
    }, receive, send))
    assert events[0]["status"] == status
    assert json.loads(events[1]["body"]) == expected
