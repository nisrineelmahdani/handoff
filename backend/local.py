"""Start the loopback API, native QA worker and Next.js in one terminal."""

import argparse
import os
import re
import signal
import subprocess
import sys
import time

from backend.developer import ROOT

GITHUB_KEYS = {
    "HANDOFF_ACTIONS_READ_TOKEN", "HANDOFF_PUBLIC_EVIDENCE", "HANDOFF_GITHUB_ORIGIN", "GITHUB_REPOSITORY", "GITHUB_INSTALLATION_ID", "GITHUB_APP_ID",
    "GITHUB_APP_CLIENT_ID", "GITHUB_APP_CLIENT_SECRET", "GITHUB_APP_PRIVATE_KEY", "GITHUB_SESSION_SECRET"
}


def settings(file):
    """Accept literal dotenv values only. Never evaluate commands or variable expansion."""
    if not file.exists():
        return {}
    result = {}
    lines = iter(file.read_text().splitlines())
    for line in lines:
        key, _, value = line.partition("=")
        if key.strip() not in GITHUB_KEYS:
            continue
        value = value.strip()
        if key.strip() == "GITHUB_APP_PRIVATE_KEY":
            header = re.fullmatch(r"""(["']?)(-----BEGIN (?:RSA )?PRIVATE KEY-----)""", value)
            if header:
                footer = header[2].replace("BEGIN", "END") + header[1]
                parts = [value]
                for part in lines:
                    parts.append(part.strip())
                    if parts[-1] == footer:
                        break
                    if not re.fullmatch(r"[A-Za-z0-9+/]+={0,2}", parts[-1]):
                        raise ValueError("Invalid multiline GitHub App private key")
                else:
                    raise ValueError("Incomplete multiline GitHub App private key")
                value = "\n".join(parts)
        if len(value) >= 2 and value[0] in ("'", '"') and value[0] == value[-1]:
            value = value[1:-1]
        result[key.strip()] = value
    return result


def commands(production):
    shared = {name: os.environ[name] for name in
              ("PATH", "LANG", "TMPDIR", "HANDOFF_PIPELINE_DB") if name in os.environ}
    api = shared | settings(ROOT / ".env.local")
    api.update({name: os.environ[name] for name in GITHUB_KEYS if name in os.environ})
    api.setdefault("HANDOFF_GITHUB_ORIGIN", "http://localhost:3000")
    web = {name: value for name, value in os.environ.items() if name not in GITHUB_KEYS}
    web["NEXT_TELEMETRY_DISABLED"] = "1"
    yield [sys.executable, "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1",
           "--port", "8100", "--no-access-log"], api
    qa = {key: os.environ[key] for key in ("HANDOFF_QA", "HANDOFF_NODE_IMAGE", "HANDOFF_PYTHON_IMAGE")
          if key in os.environ}
    yield [sys.executable, "-m", "backend.pipeline.worker"], shared | qa
    yield [str(ROOT / "node_modules/.bin/next"), "start" if production else "dev",
           "-H", "127.0.0.1", "-p", "3000"], web


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--production", action="store_true", help="Use the existing npm run build output")
    options = parser.parse_args()
    if not options.production:
        subprocess.run(["node", "scripts/stage-python.mjs"], cwd=ROOT, check=True)
    tasks = []

    def shutdown(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, shutdown)
    try:
        for command, env in commands(options.production):
            tasks.append(subprocess.Popen(command, cwd=ROOT, env=env, start_new_session=True))
        print("Handoff at http://localhost:3000 · Ctrl+C stops all three services", flush=True)
        while all(task.poll() is None for task in tasks):
            time.sleep(0.5)
        return 1
    except KeyboardInterrupt:
        return 0
    finally:
        for task in reversed(tasks):
            try:
                os.killpg(task.pid, signal.SIGTERM)
                task.wait(timeout=6)
            except ProcessLookupError:
                pass
            except subprocess.TimeoutExpired:
                os.killpg(task.pid, signal.SIGKILL)
                task.wait()


if __name__ == "__main__":
    raise SystemExit(main())
