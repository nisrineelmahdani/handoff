"""Native regression worker. No endpoint accepts repository code for execution."""

import json
import shutil
import subprocess
import sys
import tempfile
from hashlib import sha256
from pathlib import Path

from backend.developer import TARGETS
from . import container, engine

# Only explicitly reviewed handlers and suites may enter a native runtime.
PINNED = {
    "webhook": (engine.BASELINE, "131be7629a8d5b43d8e60ff8ea144a09b62d61e21573b92260e8886e73854221",
                engine.CONTRACT),
    "profile": ("9fe2e1bb66452d60787d8cfbe3f934329b035d0fb891b397e4447777c96d96c7",
                "969ad25e301ad643d71fc68350d1823a9b73d4923afe07527ae2f212f5139d1c",
                "665cd233241757d0c63ae42fd43ca164079b94507e73b7638b5de792d2f7b9f8"),
    "checkout": ("7c6ee919dc642aa00d99173595d4e817f8e386103d05e933d75ebdedadba5534",
                 "a6546207a77d502e7cb30eeaf7661bf10b3349ad3fb57ff9fbe5f83c965ce453",
                 "ef63aa9ce4fccb86cc251ba45f296f6e2d2195db3969ec085a052d54db46a25f"),
}

PYTHON_RUNNER = """
import sys, unittest, json
sys.path.insert(0, ".")
import test_profile
class Result(unittest.TestResult):
    def addSuccess(self, test):
        super().addSuccess(test)
        print(json.dumps(dict(name=test._testMethodName, outcome="pass")))
    def addError(self, test, err):
        super().addError(test, err)
        print(json.dumps(dict(name=test._testMethodName, outcome=err[0].__name__, message=str(err[1]))))
    def addFailure(self, test, err):
        super().addFailure(test, err)
        print(json.dumps(dict(name=test._testMethodName, outcome="assertion")))
result = Result()
unittest.defaultTestLoader.loadTestsFromModule(test_profile).run(result)
sys.exit(int(not result.wasSuccessful()))
"""


def digest(data):
    return sha256(data).hexdigest()


def eligible(scenario, original, candidate, test):
    if scenario not in PINNED:
        return False
    base, fixed, contract = PINNED[scenario]
    allowed = {base, fixed}
    if scenario == "webhook":
        allowed.add(engine.REVIEWED)
    return digest(original) == base and digest(candidate) in allowed and digest(test) == contract


def interpret(scenario, events, code):
    if len(events) != 3 or not all(isinstance(item, dict) for item in events):
        return None
    cases = {item["name"]: item for item in events}
    if scenario == "profile":
        if set(cases) != {"test_missing", "test_valid", "test_empty_name"}:
            return None
        main = cases.pop("test_missing")
        controls = all(c["outcome"] == "pass" for c in cases.values())
        passed = main["outcome"] == "pass"
        reproduced = (main["outcome"] == "AttributeError" and
                      main.get("message") == "'NoneType' object has no attribute 'displayName'")
        observed = main["outcome"]
    else:
        if set(cases) != {"timeout retry", "distinct checkout keys", "first checkout"}:
            return None
        if any(c["skipped"] or (not c["pass"] and not c["assertion"]) for c in events):
            return None
        main = cases.pop("timeout retry")
        controls = all(c["pass"] for c in cases.values())
        passed = main["pass"]
        reproduced = (not passed and main.get("label") == "retry-status" and
                      main.get("actual") == 409 and main.get("expected") == 200)
        observed = "pass" if passed else main.get("actual")
    if not controls or not (passed or reproduced) or passed != (code == 0):
        return None
    return {"controls": controls, "reproduced": reproduced, "pass": passed, "observed": observed}


def _isolated(scenario, source, test, timeout, image):
    target = TARGETS[scenario]
    with tempfile.TemporaryDirectory(prefix="handoff-isolated-") as directory:
        root = Path(directory).resolve()
        (root / target.filename).write_bytes(source)
        (root / target.suite).write_bytes(test)
        if scenario == "profile":
            command = ["python3", "-I", "-S", "-B", "-c", PYTHON_RUNNER]
        else:
            reporter = engine.REPORTER.read_bytes()
            if digest(reporter) != "13b502ea01ae4a641f0e9bb2e238e07e9eca61f831c47dc6f6b81edb81a30314":
                return None
            (root / "report.mjs").write_bytes(reporter)
            command = ["node", "--permission", "--allow-fs-read=/suite", "--test",
                       "--test-isolation=none", "--test-reporter=/suite/report.mjs", target.suite]
        # Anonymous container uid can traverse the bind root, but cannot modify it.
        for file in root.iterdir():
            file.chmod(0o444)
        root.chmod(0o711)
        child = container.run(root, image, command, timeout)
        if child.returncode not in (0, 1) or child.stderr or len(child.stdout) > 65536:
            return None
        events = [json.loads(line) for line in child.stdout.splitlines()]
        if scenario == "webhook":
            return engine._interpret(events, child.returncode)
        return interpret(scenario, events, child.returncode)


def _run(scenario, source, test, timeout):
    if scenario == "webhook":
        return engine._run(source, test, timeout)
    target = TARGETS[scenario]
    with tempfile.TemporaryDirectory(prefix="handoff-qa-") as directory:
        root = Path(directory).resolve()
        (root / target.filename).write_bytes(source)
        (root / target.suite).write_bytes(test)
        if (root / target.suite).read_bytes() != test:
            return None
        if scenario == "profile":
            command = [sys.executable, "-I", "-S", "-B", "-c", PYTHON_RUNNER]
        else:
            node = shutil.which("node")
            if not node:
                return None
            command = [node, "--permission", f"--allow-fs-read={root}",
                       f"--allow-fs-read={engine.REPORTER}", "--test", "--test-isolation=none",
                       f"--test-reporter={engine.REPORTER}", target.suite]
        child = subprocess.run(command, cwd=root, stdin=subprocess.DEVNULL, capture_output=True,
                               env={}, timeout=timeout)
        if child.returncode not in (0, 1) or child.stderr or len(child.stdout) > 65536:
            return None
        return interpret(scenario, [json.loads(line) for line in child.stdout.splitlines()], child.returncode)


def verify_pair(scenario, original, candidate, test, timeout=5):
    result = dict(status="inconclusive", testSha256=digest(test),
                  originalSha256=digest(original), candidateSha256=digest(candidate))
    if not eligible(scenario, original, candidate, test):
        return dict(result, reason="Unsupported source or regression contract")
    try:
        image = container.select(scenario)
        result["executor"] = "docker" if image else "native"
        if image:
            result["image"] = image
            before = _isolated(scenario, original, test, timeout, image)
            after = _isolated(scenario, candidate, test, timeout, image)
        else:
            before = _run(scenario, original, test, timeout)
            after = _run(scenario, candidate, test, timeout)
    except subprocess.TimeoutExpired:
        return dict(result, reason="Native test exceeded the time limit")
    except (OSError, ValueError, TypeError, KeyError):
        return dict(result, reason="Check the local runtime and approved QA image configuration")
    result.update(before=before, after=after)
    if not before or not after or not before["controls"] or not after["controls"]:
        return dict(result, reason="Missing or invalid control evidence")
    if before["pass"]:
        result["status"] = "not_reproduced"
    elif before["reproduced"]:
        result["status"] = "verified" if after["pass"] else "failed"
    return result
