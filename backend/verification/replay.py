"""Demonstrate the real regression gate in throwaway source trees, offline."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from backend.developer import ROOT, TARGETS


def replay():
    cases = {}
    env = {key: os.environ[key] for key in
           ("PATH", "HANDOFF_QA", "HANDOFF_PYTHON_IMAGE", "HANDOFF_NODE_IMAGE") if key in os.environ}
    with tempfile.TemporaryDirectory(prefix="handoff-replay-") as tmp:
        work = Path(tmp)
        for folder in ("backend", "demo", "scripts"):
            shutil.copytree(ROOT / folder, work / folder, ignore=shutil.ignore_patterns("__pycache__", ".env*"))
        for scenario in [None, *TARGETS]:
            if scenario:
                target = TARGETS[scenario]
                (work / target.path).write_bytes(target.original)
            process = subprocess.run([sys.executable, "-m", "backend.verification.protect"],
                                     cwd=work, env=env, capture_output=True,
                                     text=True, timeout=60)
            result = json.loads(process.stdout)
            expected = {name: "failed" if name == scenario else "verified" for name in TARGETS}
            if process.returncode != int(scenario is not None) or expected != {
                key: value["status"] for key, value in result.items()
            }:
                raise RuntimeError("Unexpected regression gate outcome")
            cases[scenario or "fixed"] = {"exit": process.returncode, "results": result}
            if scenario:
                (work / target.path).write_bytes((ROOT / target.path).read_bytes())
    return cases


if __name__ == "__main__":
    print(json.dumps(replay(), indent=2))
