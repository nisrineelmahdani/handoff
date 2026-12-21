"""Validate Docker invocation and failure paths without a daemon or downloaded images."""

import json
from pathlib import Path
import subprocess

import pytest

from backend.developer import ROOT, TARGETS
from backend.verification import container, native

IMAGE = "sha256:" + "1"*64


@pytest.fixture
def docker(monkeypatch):
    monkeypatch.setenv("HANDOFF_QA", "docker")
    monkeypatch.setenv("HANDOFF_PYTHON_IMAGE", IMAGE)
    monkeypatch.setenv("HANDOFF_NODE_IMAGE", IMAGE)
    monkeypatch.setenv("GITHUB_TOKEN", "must-never-pass")
    monkeypatch.setenv("DOCKER_HOST", "tcp://remote")
    monkeypatch.setattr(container.shutil, "which", lambda _: "/bin/docker")
    monkeypatch.setattr(Path, "is_socket", lambda _: True)
    monkeypatch.setattr(native, "_run", lambda *_: pytest.fail("unsafe fallback"))
    return monkeypatch


def verify(case="profile"):
    target = TARGETS[case]
    return native.verify_pair(case, target.original, (ROOT / target.path).read_bytes(), target.test)


def test_isolation_flags_and_structured_results(docker):
    roots = []
    def execute(args, **kwargs):
        assert kwargs["env"] == {} and kwargs["timeout"] == 5
        assert "must-never-pass" not in str(args) and "tcp://" not in str(args)
        assert {"--network=none", "--read-only", "--user=65534:65534", "--pull=never",
                "--security-opt=no-new-privileges", "--cap-drop=ALL", "--pids-limit=64",
                "--memory=256m", "--cpus=0.5", IMAGE} <= set(args)
        mount = args[args.index("--mount")+1]
        assert ",dst=/suite,readonly," in mount
        root = Path(mount.split("src=")[1].split(",")[0])
        assert sorted(p.name for p in root.iterdir()) == ["profile.py", "test_profile.py"]
        roots.append(root)
        failed = len(roots) == 1
        events = [dict(name=name, outcome="pass") for name in ("test_valid", "test_empty_name", "test_missing")]
        if failed:
            events[-1].update(outcome="AttributeError", message="'NoneType' object has no attribute 'displayName'")
        return subprocess.CompletedProcess(args, int(failed), "\n".join(map(json.dumps, events)).encode(), b"")
    docker.setattr(subprocess, "run", execute)
    result = verify()
    assert result["status"] == "verified" and result["executor"] == "docker"
    assert len(set(roots)) == 2 and not any(path.exists() for path in roots)


@pytest.mark.parametrize("case", TARGETS)
def test_timeout_removes_named_container(docker, case):
    calls = []
    def execute(args, **kwargs):
        calls.append(args)
        if "run" in args:
            raise subprocess.TimeoutExpired(args, kwargs["timeout"])
    docker.setattr(subprocess, "run", execute)
    result = verify(case)
    assert result["status"] == "inconclusive" and "time limit" in result["reason"]
    assert calls[1][-3:] == ["rm", "-f", calls[0][calls[0].index("--name")+1]]


def test_fail_closed(docker):
    docker.setattr(Path, "is_socket", lambda _: False)
    assert verify()["status"] == "inconclusive"
    docker.setenv("HANDOFF_PYTHON_IMAGE", "python:latest")
    assert verify()["status"] == "inconclusive"
    docker.delenv("HANDOFF_PYTHON_IMAGE")
    assert verify()["status"] == "inconclusive"


def test_unapproved_source_is_rejected_before_docker(docker):
    docker.setattr(container, "run", lambda *_: pytest.fail("unexpected execution"))
    target = TARGETS["profile"]
    result = native.verify_pair("profile", target.original, b"untrusted", target.test)
    assert result["status"] == "inconclusive"
