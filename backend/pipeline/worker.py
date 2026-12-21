"""Local-only scenario runner. Run separately from FastAPI, with no GitHub credentials."""

import argparse
import asyncio
import logging
from hashlib import sha256
from pathlib import Path
import tempfile

from backend.developer import ROOT, TARGETS, propose
from backend.github.reviews import BOT, parse_review
from backend.incidents.ai import contract_id
from backend.incidents.analyst import diagnose, render
from backend.verification.native import verify_pair
from backend.verification.protect import regression
from .model import Stage
from .store import Conflict, Store


def mock_review(head):
    # Synthetic provider response, only used in the explicitly labeled local lab.
    repo = "local/fixture"
    summary = dict(user={"login": BOT, "type": "Bot"},
                   body=f"<!-- greptile_summary --> Confidence Score: 4/5\n"
                        f"Last reviewed commit: [fixture](https://github.com/{repo}/commit/{head})")
    return dict(parse_review(repo, head, [summary], [], {}), provider="Mock Greptile")


def demonstrate(run):
    target = TARGETS[run.scenario]
    with tempfile.TemporaryDirectory(prefix="handoff-ci-") as directory:
        source = Path(directory) / target.path
        source.parent.mkdir(parents=True)
        source.write_bytes(run.proposal["content"].encode())
        (Path(directory) / target.test_path).write_bytes(run.proposal["test"].encode())
        protected = regression(run.scenario, directory)
        source.write_bytes(target.original)
        reintroduced = regression(run.scenario, directory)
    return dict(protected=protected, reintroduced=reintroduced)


def advance(run):
    target = TARGETS[run.scenario]
    if run.stage == Stage.RECEIVED:
        raw = (ROOT / target.path).with_name("incident.log").read_bytes()
        run.incident_digest = sha256(raw).hexdigest()
        logs = raw.decode()
        run.analysis = diagnose(logs)
        run.report = render(run.analysis)
        if run.analysis["scenario"] != run.scenario:
            run.checkpoint(Stage.MISSING, "The evidence does not establish the selected incident.")
            return
        run.checkpoint(Stage.ANALYZED, "Classified the incident and separated observations from hypotheses.")
    elif run.stage == Stage.ANALYZED:
        run.proposal = propose(run.analysis, target.path, target.original.decode())
        if run.contract and contract_id(run.proposal["patch"]) != run.contract:
            run.invalidate()
            return
        run.checkpoint(Stage.PREPARED, "Validated a scoped edit and selected a native test contract.")
    elif run.stage == Stage.PREPARED:
        run.verification = verify_pair(run.scenario, target.original, run.proposal["content"].encode(),
                                       run.proposal["test"].encode())
        if run.verification["status"] != "verified":
            run.checkpoint(Stage.FAILED, "Regression evidence did not establish a fix.")
            return
        run.review_digest = run.fingerprint()
        if not run.current():
            run.invalidate()
            return
        run.checkpoint(Stage.VERIFIED, "The same test failed before and passed after with passing controls.")
    elif run.stage in (Stage.APPROVED, Stage.PROTECT):
        if not run.current() or run.approval != run.review_digest:
            run.invalidate()
            return
        if run.stage == Stage.APPROVED:
            run.review = mock_review(run.verification["candidateSha256"][:40])
            run.checkpoint(Stage.REVIEW, "Parsed a mock review against the mock revision derived from the candidate digest.")
        elif run.review_ready() and run.decision == run.review_signature():
            run.protection = demonstrate(run)
            if not run.current():
                run.invalidate()
            elif (run.protection["protected"]["status"] == "verified"
                    and run.protection["reintroduced"]["status"] == "failed"):
                run.checkpoint(Stage.COMPLETE, "Local CI accepted the fix and rejected the original bug.")
            else:
                run.checkpoint(Stage.FAILED, "Regression protection could not be demonstrated.")
        else:
            run.invalidate()


def tick(store):
    run = store.claim()
    if not run:
        return False
    try:
        advance(run)
    except Exception as exc:
        run.checkpoint(Stage.FAILED, f"Processing stopped ({type(exc).__name__}). Check local dependencies and retry.")
    try:
        store.save(run)
    except Conflict:
        # The UI cancelled the run or another worker reclaimed the expired lease.
        pass
    return True


async def serve(once):
    store = Store()
    while True:
        if not await asyncio.to_thread(tick, store):
            if once:
                return
            await asyncio.sleep(0.5)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true", help="Process ready work until the queue is idle")
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    asyncio.run(serve(parser.parse_args().once))
