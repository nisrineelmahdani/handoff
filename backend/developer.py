"""Identify source locations and produce bounded edits for supported incident contracts."""

import ast
import re
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from .incidents.ai import excerpt_patch
from .incidents.engine import redact
from .incidents.repairs import repair
from .verification.generate import generate

ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Target:
    directory: str
    filename: str
    suite: str
    function: str

    @property
    def path(self):
        return f"demo/{self.directory}/{self.filename}"

    @property
    def test_path(self):
        return f"demo/{self.directory}/{self.suite}"

    @property
    def original(self):
        return (ROOT / "backend/fixtures" / self.filename).read_bytes()

    @property
    def test(self):
        return (ROOT / self.test_path).read_bytes()


TARGETS = {
    "profile": Target("null-profile", "profile.py", "test_profile.py", "handle_profile"),
    "checkout": Target("checkout-504-409", "checkout.mjs", "checkout.test.mjs", "checkout"),
    "webhook": Target("duplicate-webhook", "webhook.mjs", "webhook.test.mjs", "handleWebhook"),
}


def functions(path, source):
    if path.endswith(".py"):
        try:
            module = ast.parse(source)
        except (SyntaxError, ValueError):
            return []
        return [(node.name, node.lineno, node.end_lineno) for node in ast.walk(module)
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]
    if path.endswith((".js", ".mjs", ".ts", ".tsx", ".jsx")):
        starts = []
        for line, text in enumerate(source.splitlines(), 1):
            match = re.match(r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?(?:function\s+|const\s+)([\w$]+)\s*(?:\(|=\s*(?:async\s+)?\()", text)
            if match:
                starts.append((match[1], line))
        return [(name, line, starts[i+1][1]-1 if i+1 < len(starts) else len(source.splitlines()))
                for i, (name, line) in enumerate(starts)]
    return []


def context(path, source, analysis):
    """Rank frames and known entry points. Only masked excerpts enter the AI context."""
    target = TARGETS.get(analysis.get("scenario"))
    frames = [f for f in analysis["frames"] if f["file"].endswith(path)]
    lines = redact(source).splitlines()
    candidates = []
    for name, start, end in functions(path, source):
        score = 2 if target and target.function == name else 0
        score += sum(3 for frame in frames if start <= frame["line"] <= end)
        if score:
            candidates.append(dict(name=name, start=start, end=end, score=score,
                                   excerpt="\n".join(lines[start-1:min(end, start+79)])))
    return sorted(candidates, key=lambda c: -c["score"])[:5]


def propose(analysis, path, source):
    from .github.patch import validate

    scenario = analysis["scenario"]
    target = TARGETS.get(scenario)
    if not target or not analysis["confirmed"] or path != target.path or source.encode() != target.original:
        raise ValueError("Need matching source and incident evidence before generating a repair")
    locations = context(path, source, analysis)
    if not locations:
        raise ValueError("Affected function not found")
    replacement = repair(scenario, source)
    patch = excerpt_patch(path, source, replacement)
    content, diff = validate(path, source, patch)
    if content != replacement:
        raise ValueError("Patch did not round-trip")
    regression = generate(analysis, target.test.decode())
    if regression.source.encode() != target.test:
        raise ValueError("Generated test needs contract review before execution")
    return dict(path=path, locations=locations, trigger=regression.trigger, expected=regression.expected,
                evidenceLines=regression.lines, patch=patch, diff=diff, content=content,
                sourceSha256=sha256(source.encode()).hexdigest(), testPath=target.test_path,
                test=regression.source, testSha256=sha256(regression.source.encode()).hexdigest())
