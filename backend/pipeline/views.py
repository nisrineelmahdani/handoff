"""Server-rendered local operator console. No raw-log input or code execution route."""

import asyncio
from html import escape
import json
from urllib.parse import parse_qs, urlsplit

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse

from backend.developer import TARGETS
from backend.incidents.ai import contract_id, excerpt_patch
from backend.incidents.repairs import repair
from backend.verification.native import eligible
from .model import Stage, RETRYABLE, RISKS, WORK
from .store import Conflict, Store

router = APIRouter(prefix="/pipeline")
LABELS = {"webhook": "Duplicate webhook delivery", "profile": "Missing Python profile",
          "checkout": "Checkout timeout and retry"}
HEADERS = {"Cache-Control": "no-store", "Referrer-Policy": "same-origin",
           "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'self'"}


def local(request):
    host = request.headers.get("x-forwarded-host", request.headers.get("host", ""))
    if host.split(":")[0] not in ("localhost", "127.0.0.1"):
        raise HTTPException(403, "The pipeline lab is available on loopback only.")
    if request.method == "POST":
        origin = request.headers.get("origin", "")
        if origin != "http://" + host or urlsplit(origin).hostname not in {"localhost", "127.0.0.1"}:
            raise HTTPException(403, "Use the original local tab.")


def page(title, content, refresh=False):
    reload = '<meta http-equiv="refresh" content="3">' if refresh else ""
    return HTMLResponse(f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">{reload}
<title>{escape(title)} · Handoff</title>
<style>
body{{background:#fbf9f4;color:#20243a;font:16px/1.55 system-ui;margin:auto;max-width:69rem;padding:1.5rem}}
header,.actions{{display:flex;align-items:center;justify-content:space-between;gap:.8rem;flex-wrap:wrap}}
header{{border-bottom:1px solid #e1ddd5;padding-bottom:1rem}}
a,summary{{color:#5046d4;font-weight:600}} summary{{cursor:pointer}}
section,details{{background:white;border:1px solid #e1ddd5;border-radius:14px;margin:1rem 0;padding:1.15rem}}
h1,h2,p{{margin:.4rem 0}}h1{{letter-spacing:-.035em}}h2{{font-size:1.07rem}}
button{{border:none;padding:.8rem 1rem;background:#5046d4;color:white;border-radius:9px;cursor:pointer;font:inherit}}
button.secondary{{background:#eeecff;color:#3930a8}}
pre,code{{white-space:pre-wrap;overflow-wrap:anywhere;font:14px/1.6 ui-monospace,monospace}}
pre{{background:#faf9f6;padding:1rem;max-height:30rem;overflow:auto}}small{{color:#5b5c70}}
.grid{{display:grid;gap:1rem;grid-template-columns:repeat(auto-fit,minmax(min(100%,18rem),1fr))}}
</style></head><body><header><strong>Handoff · Resolution lab</strong>
<a href="/pipeline">All scenarios</a></header><main>
<h1>{escape(title)}</h1><small>Local demonstration · real native test runs · simulated GitHub and Greptile · no merge</small>
{content}</main></body></html>""", headers=HEADERS)


def button(run, action, label, secondary=False):
    style = "secondary" if secondary else "primary"
    return f"""<form action="/pipeline/{run.id}" method="post">
<input type="hidden" name="revision" value="{run.revision}">
<button class="{style}" name="action" value="{action}">{label}</button></form>"""


def block(title, text):
    return f"<details><summary>{title}</summary><pre>{escape(text)}</pre></details>"


def results(value):
    return escape(json.dumps(value, indent=2, ensure_ascii=False))


def display(run):
    timeline = "".join(f"<li>{escape(event.reason)}</li>" for event in run.history)
    panels = [f"<section><h2>{run.stage.value}</h2><ol>{timeline}</ol></section>"]
    if run.stage in WORK:
        panels.append("<p role='status'>Waiting for the local QA worker. This page refreshes every three seconds.</p>")
    if run.contract:
        panels.append(f"<section>Requested patch SHA-256 <code>{escape(run.contract)}</code>"
                      "<p>Evidence applies to the reviewed fixture and its controls only.</p></section>")
    if run.report:
        panels.append(block("Incident report, evidence and hypothesis", run.report))
    if run.proposal:
        proposal = run.proposal
        panels.append(block("Exact changes · " + escape(proposal["path"]), proposal["diff"]))
        lines = ", ".join(map(str, proposal["evidenceLines"]))
        panels.append(f"<section><h2>Generated test · lines {lines}</h2>"
                      f"<p>{escape(proposal['trigger'])}</p><p>Expected · {escape(proposal['expected'])}</p></section>")
        panels.append(block("Regression · " + escape(proposal["testPath"]), proposal["test"]))
        panels.append(f"<section>Regression SHA-256 <code>{proposal['testSha256']}</code></section>")
    if run.verification:
        qa = run.verification
        panels.append(f"""<section><h2>Native verification · {escape(qa['status'])}</h2>
<p>Executor · {escape(qa.get("executor", "unavailable"))} {escape(qa.get("reason", ""))}</p>
<div class="grid"><div>Before<pre>{results(qa.get('before'))}</pre></div>
<div>After<pre>{results(qa.get('after'))}</pre></div></div>
Candidate SHA-256 <code>{escape(qa['candidateSha256'])}</code></section>""")
    if run.review:
        panels.append(f"""<section><h2>Mock Greptile · fixture score {run.review['score']}/5</h2>
<p>Unresolved mock findings · {run.review['pending']}</p>
<p>Live review unavailable in the local demonstration.</p></section>""")
    if run.protection:
        panels.append(block("CI evidence · protected and deliberately regressed copies",
                            json.dumps(run.protection, indent=2)))
    panels.append(f"<section><h2>Remaining risk</h2><p>{RISKS[run.scenario]}</p></section>")
    controls = ['<a href="/pipeline">All scenarios</a>']
    if run.stage == Stage.VERIFIED:
        controls.append(button(run, "approve-draft", "Approve mock draft"))
    if run.stage == Stage.REVIEW:
        controls.append(button(run, "approve-protection", "Approve local regression check"))
    if run.stage in RETRYABLE:
        controls.append(button(run, "retry", "Retry from incident"))
    if run.stage not in (Stage.COMPLETE, Stage.CANCELLED):
        controls.append(button(run, "cancel", "Cancel", True))
    panels.append('<div class="actions">' + "".join(controls) + "</div>")
    return page(LABELS[run.scenario], "".join(panels), run.stage in WORK)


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
    cards = "".join(f"""<section><h2>{label}</h2><p>{RISKS[name]}</p>
<form action="/pipeline/start/{name}{suffix}" method="post"><button>Run {label.lower()}</button></form></section>"""
                    for name, label in LABELS.items() if selected not in LABELS or name == selected)
    return page("Incident resolution", '<div class="grid">' + cards + '</div>')


@router.post("/start/{scenario}")
def start(scenario: str, request: Request):
    local(request)
    if scenario not in TARGETS:
        raise HTTPException(404)
    contract = request.query_params.get("contract") or None
    if contract and contracts().get(contract) != scenario:
        raise HTTPException(409, "The selected contract has changed.")
    run = Store().create(scenario, contract)
    return RedirectResponse("/pipeline/" + run.id, status_code=303, headers=HEADERS)


@router.get("/{identifier}")
def detail(identifier: str, request: Request):
    local(request)
    try:
        return display(Store().read(identifier))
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
        await asyncio.to_thread(Store().action, identifier, int(values["revision"][0]), values["action"][0])
    except (Conflict, KeyError, ValueError):
        raise HTTPException(409, "Reload the run before taking this action.") from None
    return RedirectResponse("/pipeline/" + identifier, status_code=303, headers=HEADERS)
