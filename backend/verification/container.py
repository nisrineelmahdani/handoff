"""Local Docker transport for reviewed fixtures only. Never pull or build images."""

import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from uuid import uuid4


def select(scenario):
    mode = os.getenv("HANDOFF_QA", "auto")
    if mode == "native":
        return None
    if mode not in {"auto", "docker"}:
        raise ValueError("Invalid execution mode")
    runtime = "PYTHON" if scenario == "profile" else "NODE"
    image = os.getenv("HANDOFF_" + runtime + "_IMAGE")
    if not image and mode == "auto":
        return None
    if not image or not re.fullmatch("sha256:[a-f0-9]{64}", image):
        raise ValueError("A trusted local image ID is required")
    return image


def run(root, image, command, timeout):
    docker = shutil.which("docker")
    if not docker:
        raise OSError("Docker CLI unavailable")
    name = "handoff-" + uuid4().hex
    # Ignore inherited contexts, registries, credential helpers and remote daemons.
    socket = Path("/var/run/docker.sock")
    if not socket.is_socket():
        socket = Path.home() / ".docker/run/docker.sock"
    if not socket.is_socket():
        raise OSError("Local Docker unavailable")
    with tempfile.TemporaryDirectory(prefix="handoff-config-") as config:
        client = [docker, "--config", config, "--host", "unix://" + str(socket)]
        args = [
            "run", "--rm", "--name", name, "--pull=never", "--network=none",
            "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
            "--user=65534:65534", "--pids-limit=64", "--cpus=0.5",
            "--memory=256m", "--memory-swap=256m", "--ulimit=nofile=128:128",
            "--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=16m", "--workdir=/suite",
            "--mount", f"type=bind,src={root},dst=/suite,readonly,bind-recursive=disabled",
            "--entrypoint", command[0], image, *command[1:],
        ]
        options = dict(stdin=subprocess.DEVNULL, capture_output=True, env={})
        try:
            return subprocess.run(client + args, timeout=timeout, **options)
        except subprocess.TimeoutExpired:
            # Killing the CLI does not kill its container.
            subprocess.run(client + ["rm", "-f", name], timeout=3, **options)
            raise
