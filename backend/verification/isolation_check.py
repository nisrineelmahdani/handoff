"""Operator-only acceptance test. Execute fixed probes through the production transport."""

import json
import os
from pathlib import Path
import subprocess
import tempfile

from . import container
from .protect import regression
from backend.developer import TARGETS

# Both images run the same fixed POSIX checks. No user input enters this script.
PROBE = """
set -eux
test "$(id -u)" = 65534
test "$(id -g)" = 65534
test "$(wc -l < /proc/net/route)" -eq 1
for state in /sys/class/net/*/operstate; do
    if [ "$state" != /sys/class/net/lo/operstate ]; then
        test "$(cat "$state")" = down
    fi
done
test "$(cat /sys/fs/cgroup/memory.max)" = 268435456
test "$(cat /sys/fs/cgroup/memory.swap.max)" = 0
test "$(cat /sys/fs/cgroup/pids.max)" = 64
read quota period < /sys/fs/cgroup/cpu.max
test "$((quota * 2))" = "$period"
grep -q '^NoNewPrivs:[[:space:]]*1$' /proc/self/status
grep -q '^CapEff:[[:space:]]*0*$' /proc/self/status
grep -Eq ' / [^ ]+ ro,' /proc/mounts
grep -Eq ' /suite [^ ]+ ro,' /proc/mounts
test ! -e /var/run/docker.sock
test -z "${HANDOFF_SECRET_CANARY:-}"
test "$(ls -A /suite)" = fixture
test "$(cat /suite/fixture)" = original
if touch /suite/write 2>/dev/null; then exit 1; fi
touch /tmp/writable
echo checked
"""


def check(image):
    with tempfile.TemporaryDirectory(prefix="handoff-check-") as directory:
        root = Path(directory).resolve()
        root.chmod(0o711)
        fixture = root / "fixture"
        fixture.write_text("original")
        fixture.chmod(0o444)
        result = container.run(root, image, ["sh", "-ec", PROBE], 10)
        if result.returncode or result.stdout.strip() != b"checked":
            raise RuntimeError(f"Isolation probe failed for {image}: {result.stderr[-350:]!r}")
        try:
            container.run(root, image, ["sh", "-ec", "exec sleep 30"], 2)
        except subprocess.TimeoutExpired:
            pass
        else:
            raise RuntimeError("Deadline was not enforced")
    if root.exists():
        raise RuntimeError("Probe directory survived cleanup")
    return {"isolation": "passed", "timeout": "enforced", "workspace": "removed"}


def main():
    if os.getenv("HANDOFF_QA") != "docker":
        raise SystemExit("Set HANDOFF_QA=docker and both approved image IDs")
    os.environ["HANDOFF_SECRET_CANARY"] = "synthetic-check-only"
    checks = {container.select(case): None for case in TARGETS}
    for image in checks:
        checks[image] = check(image)
    suites = {case: regression(case) for case in TARGETS}
    print(json.dumps(dict(images=checks, suites=suites), indent=2))
    return int(any(item.get("executor") != "docker" or item["status"] != "verified"
                   for item in suites.values()))


if __name__ == "__main__":
    raise SystemExit(main())
