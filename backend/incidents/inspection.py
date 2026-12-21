"""Browser-local analysis. Repository paths come to the incident, never vice versa."""

import ast
import re

from .analyst import diagnose
from .engine import redact


def match_paths(logs, paths):
    frames = diagnose(logs)["frames"]
    scores = {}
    for path in paths:
        for frame in frames:
            filename = frame["file"].replace(chr(92), "/")
            if filename == path or filename.endswith("/" + path):
                scores[path] = max(scores.get(path, 0), 1000 + len(path))
            elif path.endswith("/" + filename):
                scores.setdefault(path, 1)
    return sorted(scores, key=lambda path: (-scores[path], path))[:10]


def functions(path, source):
    if len(source) > 100000:
        return []
    if path.endswith(".py"):
        try:
            module = ast.parse(source)
        except (SyntaxError, ValueError, RecursionError):
            return []
        return [(node.name, node.lineno, node.end_lineno) for node in ast.walk(module)
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]
    if not path.endswith((".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx")):
        return []
    # Conservative lexical approximation for JS. Preserve physical line numbers.
    cleaned = re.sub(r"""//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`""",
                     lambda m: " " + "\n" * m[0].count("\n"), source, flags=re.S)
    declaration = re.compile(
        r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?"
        r"(?:function\s+([\w$]+)\s*\(|(?:const|let|var)\s+([\w$]+)\s*=\s*"
        r"(?:async\s+)?(?:\([^)]*\)|[\w$]+)\s*=>)")
    found, stack = [], []
    depth = 0
    for number, line in enumerate(cleaned.splitlines(), 1):
        match = declaration.match(line)
        if match:
            name = match[1] or match[2]
            if "{" in line[match.end():]:
                stack.append((name, number, depth))
            else:
                found.append((name, number, number))
        depth += line.count("{") - line.count("}")
        while stack and depth <= stack[-1][2]:
            name, start, _ = stack.pop()
            found.append((name, start, number))
    return found


def locate(path, source, analysis, preferred=None):
    frames = [f for f in analysis["frames"] if path and
              (f["file"] == path or f["file"].endswith("/" + path) or path.endswith("/" + f["file"]))]
    lines = redact(source).splitlines()
    candidates = []
    for name, start, end in functions(path, source):
        score = 2 if preferred == name else 0
        for frame in frames:
            if start <= frame["line"] <= end:
                score += 3
                if (frame["function"] or "").split(".")[-1] == name:
                    score += 2
        if score:
            candidates.append(dict(name=name, start=start, end=end, score=score,
                                   excerpt="\n".join(lines[start-1:min(end, start+79)])))
    return sorted(candidates, key=lambda c: (-c["score"], c["end"] - c["start"]))[:5]


def inspect_source(logs, path, source):
    analysis = diagnose(logs)
    locations = locate(path, source, analysis)
    summary = [analysis["category"]]
    for item in locations:
        summary.append(f"Possible affected function {item['name']} · lines {item['start']}–{item['end']}")
    if not locations:
        summary.append("No matching function. Check the file path, full source and release.")
    return "\n".join(summary)
