"""Process a local incident JSON document on stdin without logging its contents."""

import json
import sys

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .analyst import diagnose
from .engine import compare, evidence, preview, redact


class Incident(BaseModel):
    model_config = ConfigDict(extra="forbid", str_max_length=1_048_576, hide_input_in_errors=True)
    logs: str = Field(min_length=1)
    baseline: str = ""
    notes: str = ""


def main():
    try:
        payload = sys.stdin.buffer.read(4_194_305)
        if len(payload) > 4_194_304:
            raise SystemExit("Incident document exceeds 4 MiB.")
        incident = Incident.model_validate_json(payload)
    except ValidationError:
        raise SystemExit("Invalid incident document.") from None
    logs, baseline = redact(incident.logs), redact(incident.baseline)
    json.dump(dict(analysis=diagnose(logs, baseline or None), preview=preview(**incident.model_dump()), evidence=evidence(logs),
                   comparison=compare(baseline, logs) if baseline.strip() else None), sys.stdout)


if __name__ == "__main__":
    main()
