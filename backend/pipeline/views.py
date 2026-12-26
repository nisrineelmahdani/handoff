"""Server-rendered local operator console. No raw-log input or code execution route."""

import asyncio
from pathlib import Path
from jinja2 import Environment, FileSystemLoader, StrictUndefined
import json
from urllib.parse import parse_qs, urlsplit

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse

from backend.developer import ROOT, TARGETS
from backend.incidents.ai import contract_id, excerpt_patch
from backend.incidents.repairs import repair
from backend.verification.native import eligible
from .model import Stage, RETRYABLE, RISKS, WORK
from .store import Conflict, active_store

router = APIRouter(prefix="/pipeline")
LABELS = {"webhook": "Duplicate webhook delivery", "profile": "Missing Python profile",
          "checkout": "Checkout timeout and retry"}
HEADERS = {"Cache-Control": "no-store", "Referrer-Policy": "same-origin",
           "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'self'"}


def local(request):
    if getattr(request.state, "hosted", False):
        return
    host = request.headers.get("x-forwarded-host", request.headers.get("host", ""))
    if host.split(":")[0] not in ("localhost", "127.0.0.1"):
        raise HTTPException(403, "The pipeline lab is available on loopback only.")
    if request.method == "POST":
        origin = request.headers.get("origin", "")
        if origin != "http://" + host or urlsplit(origin).hostname not in {"localhost", "127.0.0.1"}:
            raise HTTPException(403, "Use the original local tab.")


templates = Environment(loader=FileSystemLoader(Path(__file__).parent), autoescape=True,
                        undefined=StrictUndefined)
templates.filters["pretty"] = lambda value: json.dumps(value, indent=2, ensure_ascii=False)


def page(title, run=None, refresh=False, **context):
    template = templates.get_template("desk.html")
    return HTMLResponse(template.render(title=title, run=run, refresh=refresh, labels=LABELS,
                                        risks=RISKS, **context), headers=HEADERS)


def present(run):
    controls = []
    stale = run.stage == Stage.OUTDATED
    if run.stage in (Stage.VERIFIED, Stage.REVIEW, Stage.COMPLETE, Stage.LINKED):
        stale = not run.current()
        if stale:
            run = run.model_copy(update={"stage": Stage.OUTDATED})
    if run.stage == Stage.VERIFIED:
        controls.append(("approve-draft", "Approve mock draft"))
    if run.stage == Stage.REVIEW and run.review_ready():
        controls.append(("approve-protection", "Approve local regression check"))
    if run.stage in (Stage.VERIFIED, Stage.REVIEW):
        controls.append(("reject", "Reject approval"))
    if run.stage in RETRYABLE:
        controls.append(("retry", "Retry from incident"))
    if run.stage not in (Stage.COMPLETE, Stage.CANCELLED, Stage.REJECTED):
        controls.append(("cancel", "Stop tracking locally" if run.stage == Stage.LINKED else "Cancel"))
    return run, controls, stale


def display(run):
    run, controls, stale = present(run)
    return page(LABELS[run.scenario], run, run.stage in WORK, controls=controls, stale=stale)


def contracts():
    catalog = {}
    for case, target in TARGETS.items():
        source = target.original.decode()
        candidate = repair(case, source)
        if eligible(case, source.encode(), candidate.encode(), target.test):
            patch = excerpt_patch(target.path, source, candidate)
            catalog[contract_id(patch)] = case
    return catalog


@router.get("/contracts")
def catalog(request: Request):
    local(request)
    return JSONResponse(contracts(), headers=HEADERS)


@router.get("")
def home(request: Request):
    local(request)
    selected = request.query_params.get("case")
    contract = request.query_params.get("contract")
    if contract and (not selected or contracts().get(contract) != selected):
        raise HTTPException(409, "This patch has no matching reviewed contract.")
    suffix = "?contract=" + contract if contract else ""
    if selected and selected not in LABELS:
        raise HTTPException(404, "Unsupported incident")
    return page("Incident resolution", selected=selected, suffix=suffix,
                recent=[] if selected else active_store().recent())


@router.post("/start/{scenario}")
def start(scenario: str, request: Request):
    local(request)
    if scenario not in TARGETS:
        raise HTTPException(404)
    contract = request.query_params.get("contract") or None
    if contract and contracts().get(contract) != scenario:
        raise HTTPException(409, "The selected contract has changed.")
    run = active_store().create(scenario, contract)
    if request.headers.get("accept") == "application/json":
        return snapshot(run)
    return RedirectResponse("/pipeline/" + run.id, status_code=303, headers=HEADERS)


@router.get("/workspace/context/{scenario}")
def fixture_context(scenario: str, request: Request):
    """Only reviewed fixtures. Never resolve a path from a user or model."""
    local(request)
    target = TARGETS.get(scenario)
    if not target:
        raise HTTPException(404)
    from backend.incidents.engine import redact
    logs = (ROOT / target.path).with_name("incident.log").read_text()
    return JSONResponse(dict(incident=redact(logs), scenario=scenario,
                             source=dict(path=target.path, excerpt=target.original.decode()),
                             contracts=[key for key, case in contracts().items() if case == scenario]),
                        headers=HEADERS)


@router.get("/workspace/recent")
def recent(request: Request):
    local(request)
    return JSONResponse(active_store().recent(), headers=HEADERS)


def snapshot(run):
    run, controls, stale = present(run)
    data = run.model_dump(mode="json", exclude={"approval", "decision", "review_digest"})
    data.update(state=run.stage.name, active=run.stage in WORK, controls=controls,
                running=run.stage in WORK and active_store().leased(run),
                stale=stale, title=LABELS[run.scenario], risk=RISKS[run.scenario])
    return JSONResponse(data, headers=HEADERS)


@router.get("/{identifier}")
def detail(identifier: str, request: Request):
    local(request)
    try:
        run = active_store().read(identifier)
        return snapshot(run) if request.headers.get("accept") == "application/json" else display(run)
    except KeyError:
        raise HTTPException(404) from None


@router.post("/{identifier}")
async def decide(identifier: str, request: Request):
    local(request)
    data = bytearray()
    async for chunk in request.stream():
        if len(chunk) + len(data) > 500:
            raise HTTPException(413)
        data.extend(chunk)
    try:
        values = parse_qs(data.decode(), max_num_fields=2)
        result = await asyncio.to_thread(active_store().action, identifier, int(values["revision"][0]), values["action"][0])
    except (Conflict, KeyError, ValueError):
        raise HTTPException(409, "Reload the run before taking this action.") from None
    if request.headers.get("accept") == "application/json":
        return snapshot(result)
    return RedirectResponse("/pipeline/" + identifier, status_code=303, headers=HEADERS)
