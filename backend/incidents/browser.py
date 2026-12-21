"""Explicit JSON interface for the disposable, network-independent worker."""

import json

from .analyst import diagnose, render
from .ai import device_plan, device_result, local_repair, clean, cloud_plan, finish, plan, suggestion
from .desk import prepare, edit_review, proposal
from .editor import document, save_document, draft_index, append_fix, mask, sections, review
from .engine import compare, evidence, preview, redact
from .inspection import inspect_source, match_paths
from .reports import evidence_report


def analyze(logs, baseline=None):
    diagnosis = diagnose(logs, baseline)
    return {"scenario": diagnosis["scenario"], "analysis": render(diagnosis), "evidence": evidence(logs),
            "comparison": compare(baseline, logs) if baseline is not None else None}


def invoke(message: str) -> str:
    request = json.loads(message)
    action = request.pop("action")
    handlers = {"prepare": prepare, "edit-review": edit_review, "proposal": proposal,
                "document": document, "save": save_document, "drafts": draft_index, "append": append_fix,
                "device-plan": device_plan, "device-result": device_result,
                "mask": mask, "sections": sections, "review": review,
                "inspect": inspect_source, "paths": match_paths, "redact": redact, "repair": local_repair, "plan": plan, "finish": finish, "clean": clean, "cloud": cloud_plan,
                "suggestion": suggestion, "preview": preview, "analyze": analyze, "report": evidence_report}
    return json.dumps(handlers[action](**request))
