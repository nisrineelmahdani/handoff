"""Compare two implementations using the exact same Node test bytes."""

import json
import shutil
import subprocess
import tempfile
from hashlib import sha256
from pathlib import Path

REPORTER = Path(__file__).resolve().parents[2] / "scripts/report.mjs"
BASELINE = "113122cbb7bb01119b49ec44d2493a737fcf90f7ee090614654ea0d3aa6dacef"
REVIEWED = "bc2bd8be81c52ffa7e2f2a1b495574086a33fca22b33a00badfc68829dbcd05b"
CONTRACT = "12873ad9f979b802b8257c20dcf96d12fe692512adba0ab07b05a4e38e899077"
NAMES = ["duplicate delivery", "distinct events", "first delivery"]


def verify(original: bytes, candidate: bytes, test: bytes) -> dict:
    """Only approved source bytes may cross the production execution boundary."""
    if sha256(original).hexdigest() != BASELINE or sha256(candidate).hexdigest() not in {BASELINE, REVIEWED}:
        return {"status": "inconclusive", "reason": "Unsupported demo source"}
    return compare(original, candidate, test)


def compare(original: bytes, candidate: bytes, test: bytes, timeout=5) -> dict:
    digest = sha256(test).hexdigest()
    if digest != CONTRACT:
        return {"status": "inconclusive"}
    before = _run(original, test, timeout)
    after = _run(candidate, test, timeout)
    status = "inconclusive"
    if before and after:
        if before["pass"]:
            status = "not_reproduced"
        elif before["reproduced"]:
            status = "verified" if after["pass"] else "failed"
    result = {"status": status, "testSha256": digest}
    if before:
        result["before"] = before
    if after:
        result["after"] = after
    return result


def _run(source, test, timeout):
    node = shutil.which("node")
    if not node:
        return None
    try:
        with tempfile.TemporaryDirectory(prefix="webhook-") as directory:
            cwd = Path(directory).resolve()
            (cwd / "webhook.mjs").write_bytes(source)
            suite = cwd / "webhook.test.mjs"
            suite.write_bytes(test)
            if suite.read_bytes() != test:
                return None
            result = subprocess.run(
                [node, "--permission", f"--allow-fs-read={cwd}", f"--allow-fs-read={REPORTER}",
                 "--test", "--test-isolation=none", f"--test-reporter={REPORTER}", suite.name],
                cwd=cwd, env={}, stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout,
            )
            if result.stderr or len(result.stdout) > 65536 or result.returncode not in (0, 1):
                return None
            return _interpret([json.loads(line) for line in result.stdout.splitlines()], result.returncode)
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError):
        return None


def _interpret(events, exit_code):
    if len(events) != 4 or not all(isinstance(e, dict) for e in events):
        return None
    cases = [e for e in events if "name" in e]
    counts = [e["records"] for e in events if set(e) == {"records"}]
    if [case["name"] for case in cases] != NAMES or len(counts) != 1:
        return None
    records = counts[0]
    if type(records) is not int or records < 0:
        return None
    for case in cases:
        if case["skipped"] is not False or type(case["pass"]) is not bool:
            return None
        if not case["pass"] and case["assertion"] is not True:
            return None
    if (exit_code == 0) != all(case["pass"] for case in cases):
        return None
    duplicate, distinct, first = cases
    controls = distinct["pass"] and first["pass"]
    reproduced = (
        controls and not duplicate["pass"] and duplicate.get("label") == "duplicate-record-count"
        and duplicate.get("operator") == "strictEqual" and duplicate.get("actual") == records == 2
        and duplicate.get("expected") == 1
    )
    return {"records": records, "controls": controls, "reproduced": reproduced,
            "pass": exit_code == 0 and records == 1}
