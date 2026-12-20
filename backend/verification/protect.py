"""CI gate for preserved target tests. A missing or unreviewed suite fails closed."""

import json
from pathlib import Path

from backend.developer import ROOT, TARGETS
from .native import verify_pair


def regression(scenario, root=ROOT):
    target = TARGETS[scenario]
    try:
        source = (Path(root) / target.path).read_bytes()
        suite = (Path(root) / target.test_path).read_bytes()
        return verify_pair(scenario, target.original, source, suite)
    except OSError:
        return {"status": "inconclusive", "reason": "A required regression file is missing"}


def main():
    results = {name: regression(name) for name in TARGETS}
    print(json.dumps(results, indent=2))
    return int(any(result["status"] != "verified" for result in results.values()))


if __name__ == "__main__":
    raise SystemExit(main())
