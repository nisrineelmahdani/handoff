"""Explicit JSON interface for the disposable, network-independent worker."""

import json

from .engine import compare, evidence, preview
from .reports import evidence_report


def analyze(logs, baseline=None):
    return {"evidence": evidence(logs),
            "comparison": compare(baseline, logs) if baseline is not None else None}


def invoke(message: str) -> str:
    request = json.loads(message)
    action = request.pop("action")
    handlers = {"preview": preview, "analyze": analyze, "report": evidence_report}
    return json.dumps(handlers[action](**request))
