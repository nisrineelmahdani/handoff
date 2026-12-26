"""Append-only immutable checkpoints scoped to an opaque browser cookie."""
from contextvars import ContextVar
from hashlib import sha256
import re

from vercel.blob.sync import BlobError, get_blob, put_blob, query_blobs
from .model import Pipeline, WORK
from .store import Conflict, Store

workspace = ContextVar("workspace")


class HostedStore(Store):
    def __init__(self):
        self.prefix = "runs/" + sha256(workspace.get().encode()).hexdigest() + "/"

    def create(self, scenario, contract=None):
        run = Pipeline(scenario=scenario, contract=contract)
        run.checkpoint(run.stage, "Loaded a reviewed incident fixture.")
        return self.save(run)

    def save(self, run):
        from .worker import advance
        while run.stage in WORK:
            advance(run)
        updated = run.model_copy(update={"revision": run.revision + 1})
        # Competing decisions on one revision must never overwrite each other.
        path = f"{self.prefix}{updated.id}/{updated.revision:012d}.json"
        try:
            put_blob(path, updated.model_dump_json().encode(), access="private", allow_overwrite=False)
        except BlobError:
            if next(query_blobs(prefix=path), None):
                raise Conflict("Run changed. Reload its current state.") from None
            raise
        return updated

    def read(self, identifier):
        if not isinstance(identifier, str) or not re.fullmatch("[0-9a-f]{32}", identifier):
            raise KeyError(identifier)
        latest = max(query_blobs(prefix=self.prefix + identifier + "/"),
                     key=lambda item: item.pathname, default=None)
        if not latest:
            raise KeyError(identifier)
        return Pipeline.model_validate_json(get_blob(latest.pathname, access="private").body)

    def recent(self):
        items = sorted(query_blobs(prefix=self.prefix), key=lambda b: b.uploaded_at, reverse=True)
        latest = {}
        for item in items:
            identifier = item.pathname.split("/")[-2]
            if identifier not in latest:
                run = Pipeline.model_validate_json(get_blob(item.pathname, access="private").body)
                latest[identifier] = (run.id, run.stage, run.scenario)
            if len(latest) == 10:
                break
        return list(latest.values())
