"""Same-origin GitHub adapter. Only explicitly approved requests can publish."""

import json
from urllib.parse import urlsplit

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from starlette.concurrency import run_in_threadpool

from .auth import Config, Problem, SESSION, authorize, oauth
from .pulls import handle

router = APIRouter(prefix="/api/github")
HEADERS = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}


@router.get("/auth")
def login(request: Request):
    try:
        config = Config.load()
        host = request.headers.get("x-forwarded-host", request.headers.get("host"))
        if host != urlsplit(config.origin).netloc:
            raise Problem("Open Handoff at its configured origin.", 403)
        response = oauth(config, request.cookies, request.query_params)
        response.headers.update(HEADERS)
        return response
    except Problem as exc:
        return PlainTextResponse(str(exc), exc.status, headers=HEADERS)
    except Exception:
        return PlainTextResponse("GitHub sign-in unavailable.", 503, headers=HEADERS)


def execute(config, cookie, data):
    if not cookie and "caseId" in data and data.get("action") in ("attach", "inspect"):
        from .observer import public_reader
        access = public_reader(config, data)
    else:
        access = authorize(config, cookie)
    if "caseId" in data:
        from backend.pipeline.linked import linked
        return linked(access, data)
    if data.get("action") in ("inspect", "dispatch", "correction", "approve-final"):
        from .actions import inspect
        from backend.pipeline.approval import review_panel
        snapshot = inspect(access, data)
        if data.get("panel") is True and data["action"] != "correction":
            return review_panel(snapshot)
        return snapshot
    return handle(access, data)


@router.post("")
async def dispatch(request: Request):
    try:
        config = Config.load()
        if request.headers.get("origin") != config.origin:
            raise Problem("Open Handoff at its configured origin.", 403)
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > 240000:
                raise Problem("The review is too large.", 413)
            raw.extend(chunk)
        try:
            data = json.loads(raw)
        except (ValueError, RecursionError):
            raise Problem("Invalid GitHub request.") from None
        if not isinstance(data, dict):
            raise Problem("Invalid GitHub request.")
        payload = await run_in_threadpool(execute, config, request.cookies.get(SESSION), data)
        return JSONResponse(payload, headers=HEADERS)
    except Problem as exc:
        return JSONResponse({"error": str(exc)}, exc.status, headers=HEADERS)
    except Exception:
        return JSONResponse({"error": "GitHub is unavailable. Try again."}, 502, headers=HEADERS)
