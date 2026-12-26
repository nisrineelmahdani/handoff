"""SQLite compare-and-swap checkpoints shared by the UI and local QA process."""

from contextlib import closing
import json
import logging
import os
from pathlib import Path
import sqlite3
import time

from backend.developer import ROOT
from .model import Pipeline, WORK

logger = logging.getLogger("handoff.pipeline")


class Conflict(Exception):
    pass


class Store:
    def __init__(self, path=None):
        self.path = Path(path or os.getenv("HANDOFF_PIPELINE_DB", ROOT / ".handoff" / "local.db"))
        self.path.parent.mkdir(exist_ok=True, parents=True, mode=0o700)
        with closing(self.connect()) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS runs (
                        id TEXT PRIMARY KEY, revision INTEGER, stage TEXT, data TEXT, lease REAL DEFAULT 0)""")

    def connect(self):
        return sqlite3.connect(self.path, isolation_level=None, timeout=5)

    def create(self, scenario, contract=None):
        run = Pipeline(scenario=scenario, contract=contract)
        run.checkpoint(run.stage, "Loaded a local demonstration fixture.")
        with closing(self.connect()) as db:
            db.execute("INSERT INTO runs(id,revision,stage,data) VALUES(?,?,?,?)",
                       (run.id, 0, run.stage, run.model_dump_json()))
        return run

    def recent(self):
        """Reopen the last ten local runs without retrieving full reports."""
        with closing(self.connect()) as db:
            return db.execute("""SELECT id, stage, json_extract(data, '$.scenario')
                                 FROM runs ORDER BY rowid DESC LIMIT 10""").fetchall()

    def read(self, identifier):
        with closing(self.connect()) as db:
            row = db.execute("SELECT data FROM runs WHERE id=?", (identifier,)).fetchone()
        if not row:
            raise KeyError(identifier)
        return Pipeline.model_validate_json(row[0])

    def leased(self, run):
        """Only the worker that owns this exact revision can report active execution."""
        with closing(self.connect()) as db:
            return db.execute("SELECT 1 FROM runs WHERE id=? AND revision=? AND lease>?",
                              (run.id, run.revision, time.time())).fetchone() is not None

    def claim(self):
        with closing(self.connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            placeholders = ",".join("?" for _ in WORK)
            row = db.execute(f"SELECT data FROM runs WHERE stage IN ({placeholders}) AND lease < ? "
                             "ORDER BY rowid LIMIT 1", (*WORK, time.time())).fetchone()
            if not row:
                db.commit()
                return None
            run = Pipeline.model_validate_json(row[0])
            run.revision += 1
            db.execute("UPDATE runs SET revision=?,data=?,lease=? WHERE id=?",
                       (run.revision, run.model_dump_json(), time.time() + 60, run.id))
            db.commit()
            return run

    def save(self, run):
        updated = run.model_copy(update={"revision": run.revision + 1})
        with closing(self.connect()) as db:
            cursor = db.execute("UPDATE runs SET data=?,stage=?,revision=?,lease=0 WHERE id=? AND revision=?",
                                (updated.model_dump_json(), run.stage, updated.revision, run.id, run.revision))
            if not cursor.rowcount:
                raise Conflict("Run changed. Reload its current state.")
        logger.info(json.dumps(dict(run=run.id, stage=run.stage, revision=updated.revision, attempt=run.attempt)))
        return updated

    def action(self, identifier, revision, operation):
        run = self.read(identifier)
        if run.revision != revision:
            raise Conflict("Stale approval. Refresh the evidence.")
        run.act(operation)
        return self.save(run)


def active_store():
    if os.environ.get("VERCEL") == "1":
        from .hosted import HostedStore
        return HostedStore()
    return Store()
