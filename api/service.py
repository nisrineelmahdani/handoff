"""Production ASGI entry point. Expose only the GitHub and reviewed pipeline routers."""
import os
import re
import secrets
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import PlainTextResponse
import nodejs_wheel

from backend.github.routes import router as github
from backend.pipeline.views import router as pipeline
from backend.pipeline.hosted import workspace

os.environ["PATH"] = str(Path(nodejs_wheel.__file__).parent / "bin") + ":" + os.environ["PATH"]
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(github)
app.include_router(pipeline)


@app.middleware("http")
async def route(request: Request, call_next):
    origin = os.getenv("HANDOFF_GITHUB_ORIGIN", "")
    host = request.headers.get("x-forwarded-host", request.headers.get("host"))
    if not origin.startswith("https://") or host != urlsplit(origin).netloc:
        return PlainTextResponse("Use the configured production URL.", 403)
    if request.method == "POST" and request.headers.get("origin") != origin:
        return PlainTextResponse("Use the original Handoff tab.", 403)
    if request.url.path in ("/api/service", "/api/service.py"):
        endpoints = request.query_params.getlist("endpoint")
        if len(endpoints) != 1:
            return PlainTextResponse("Invalid route.", 404)
        request.scope["path"] = "/" + endpoints[0].rstrip("/")
    request.state.hosted = True
    key = request.cookies.get("__Host-handoff_workspace", "")
    fresh = not re.fullmatch("[A-Za-z0-9_-]{43}", key)
    if fresh:
        key = secrets.token_urlsafe(32)
    token = workspace.set(key)
    try:
        response = await call_next(request)
        if fresh and request.scope["path"].startswith("/pipeline"):
            response.set_cookie("__Host-handoff_workspace", key, secure=True, httponly=True,
                                samesite="lax", max_age=604800)
        response.headers["Cache-Control"] = "private, no-store"
        return response
    finally:
        workspace.reset(token)
