"""Opt-in loopback observer for an installed public repository. No user impersonation."""
import os
from urllib.parse import urlsplit

from .auth import API, Access, Problem, RepositoryClient, github, request_json


class Reader(RepositoryClient):
    def __call__(self, path, body=None):
        if body is not None or not path.startswith("/") or ".." in path.split("/"):
            raise Problem("Read-only evidence session.", 403)
        return github(self.token, self.root + path)


class Observer(Access):
    read_only = True

    def client(self, permissions):
        if not permissions or set(permissions) - {"contents", "pull_requests", "actions"} or set(permissions.values()) != {"read"}:
            raise Problem("This session can only read evidence.", 403)
        if "actions" in permissions:
            token = os.environ.get("HANDOFF_ACTIONS_READ_TOKEN")
            if token:
                return Reader(self.root, token)
        return Reader(self.root, super().client(permissions).token)


def public_reader(config, data):
    if (os.getenv("HANDOFF_PUBLIC_EVIDENCE") != "1" or
            urlsplit(config.origin).hostname not in ("localhost", "127.0.0.1") or
            "caseId" not in data or data.get("action") not in ("attach", "inspect")):
        raise Problem("Sign in to inspect this repository.", 401)
    # Only query the operator-configured repository. Internal repositories are not public.
    path = "/repos/" + config.repository
    token = os.getenv("HANDOFF_ACTIONS_READ_TOKEN")
    repo = github(token, path) if token else request_json("GET", API + path)
    if (repo.get("private") is not False or repo.get("visibility") != "public"
            or repo["full_name"].lower() != config.repository.lower()):
        raise Problem("Public repository required.", 403)
    return Observer(config, {}, repo)
