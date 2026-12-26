"""GitHub App authentication for a single-process, loopback FastAPI service."""

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass, field
from urllib.parse import urlencode, urlsplit

import httpx
from fastapi.responses import PlainTextResponse, RedirectResponse

SESSION = "handoff_github"
STATE = "handoff_github_oauth"
API = "https://api.github.com"
LOGIN = "https://github.com/login/oauth/"


class Problem(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def encode(data):
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def canonical(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode()


@dataclass(frozen=True)
class Config:
    origin: str
    repository: str
    installation: str
    app_id: str
    client_id: str
    client_secret: str = field(repr=False)
    private_key: str = field(repr=False)
    secret: bytes = field(repr=False)

    @classmethod
    def load(cls):
        env = os.environ
        try:
            cfg = cls(env["HANDOFF_GITHUB_ORIGIN"], env["GITHUB_REPOSITORY"],
                      env["GITHUB_INSTALLATION_ID"], env["GITHUB_APP_ID"],
                      env["GITHUB_APP_CLIENT_ID"], env["GITHUB_APP_CLIENT_SECRET"],
                      env["GITHUB_APP_PRIVATE_KEY"].replace("\\n", "\n"),
                      bytes.fromhex(env["GITHUB_SESSION_SECRET"]))
            origin = urlsplit(cfg.origin)
            if (all(vars(cfg).values()) and len(cfg.secret) == 32
                    and re.fullmatch(r"[0-9]+", cfg.installation)
                    and re.fullmatch(r"[\w.-]+/[\w.-]+", cfg.repository, re.ASCII)
                    and not set(cfg.repository.split("/")) & {".", ".."}
                    and origin.hostname and not origin.username and not origin.password
                    and cfg.origin == f"{origin.scheme}://{origin.netloc}"
                    and (origin.scheme == "https" or (origin.scheme == "http" and
                         origin.hostname in {"localhost", "127.0.0.1", "::1"}))):
                return cfg
        except (KeyError, ValueError):
            pass
        raise Problem("GitHub draft PRs are not configured for this deployment.", 503)


class Sessions:
    """Only random opaque handles cross the browser boundary. State is consumed once."""

    def __init__(self):
        self.values = {}
        self.lock = threading.Lock()

    def put(self, purpose, value, seconds):
        key = secrets.token_urlsafe(32)
        now = time.monotonic()
        with self.lock:
            self.values = {k: v for k, v in self.values.items() if v[0] > now}
            if len(self.values) >= 2048:
                raise Problem("Too many active GitHub sessions.", 429)
            self.values[key] = (now + seconds, purpose, value)
        return key

    def get(self, key, purpose):
        with self.lock:
            item = self.values.get(key)
            if not item or item[1] != purpose or item[0] <= time.monotonic():
                raise Problem("Sign in with GitHub again.", 401)
            if purpose == STATE:
                del self.values[key]
            return item[2]


if os.getenv("VERCEL") == "1":
    from .hosted import CookieSessions
    sessions = CookieSessions()
else:
    sessions = Sessions()


def app_jwt(config):
    now = int(time.time())
    payload = {"iat": now - 60, "exp": now + 540, "iss": config.app_id}
    message = encode(canonical({"alg": "RS256", "typ": "JWT"})) + "." + encode(canonical(payload))
    if os.getenv("VERCEL") == "1":
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding
        key = serialization.load_pem_private_key(config.private_key.encode(), password=None)
        return message + "." + encode(key.sign(message.encode(), padding.PKCS1v15(), hashes.SHA256()))
    # Only the public signing input touches disk. Pass the PEM through a private pipe.
    with tempfile.NamedTemporaryFile() as data:
        data.write(message.encode())
        data.flush()
        signed = subprocess.run(["openssl", "dgst", "-sha256", "-sign", "/dev/stdin", data.name],
                                input=config.private_key.encode(), capture_output=True,
                                timeout=5, check=True, env={"PATH": os.environ["PATH"]})
    return message + "." + encode(signed.stdout)


def request_json(method, url, **kwargs):
    try:
        with httpx.Client(timeout=15, follow_redirects=False, trust_env=False) as client:
            response = client.request(method, url, **kwargs)
            if not response.is_success:
                status = response.status_code
                raise Problem(f"GitHub returned HTTP {status}.", status if status >= 400 else 502)
            return response.json() if response.content else {}
    except (httpx.HTTPError, ValueError):
        raise Problem("GitHub is unavailable. Try again.", 502) from None


def github(token, path, body=None):
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
               "X-GitHub-Api-Version": "2022-11-28"}
    return request_json("GET" if body is None else "POST", API + path, headers=headers, json=body)


def oauth(config, cookies, query):
    callback = config.origin + "/api/github/auth"
    options = dict(httponly=True, secure=config.origin.startswith("https:"), samesite="lax", path="/")
    if "start" in query:
        state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(32)
        params = dict(client_id=config.client_id, redirect_uri=callback, state=state,
                      code_challenge=encode(hashlib.sha256(verifier.encode()).digest()),
                      code_challenge_method="S256")
        result = RedirectResponse(LOGIN + "authorize?" + urlencode(params))
        result.set_cookie(STATE, sessions.put(STATE, (state, verifier), 600), max_age=600, **options)
        return result
    state, verifier = sessions.get(cookies.get(STATE), STATE)
    if not query.get("code") or not hmac.compare_digest(state.encode(), query.get("state", "").encode()):
        raise Problem("GitHub sign-in expired or was canceled.")
    payload = dict(client_id=config.client_id, client_secret=config.client_secret,
                   code=query["code"], redirect_uri=callback, code_verifier=verifier)
    data = request_json("POST", LOGIN + "access_token", headers={"Accept": "application/json"}, data=payload)
    token = data.get("access_token")
    if not isinstance(token, str) or not token:
        raise Problem("GitHub sign-in failed.", 401)
    user = github(token, "/user")
    age = min(14400, int(data.get("expires_in", 14400)))
    result = PlainTextResponse("GitHub sign-in complete. Return to Handoff and choose Check GitHub access.")
    result.set_cookie(SESSION, sessions.put(SESSION, (token, user["id"]), age), max_age=age, **options)
    result.delete_cookie(STATE)
    return result


@dataclass
class RepositoryClient:
    root: str
    token: str = field(repr=False)

    def __call__(self, path, body=None):
        return github(self.token, self.root + path, body)


@dataclass
class Access:
    config: Config
    user: dict
    repository: dict

    @property
    def root(self):
        return "/repos/" + self.config.repository

    def client(self, permissions):
        token = github(app_jwt(self.config), f"/app/installations/{self.config.installation}/access_tokens",
                       dict(repository_ids=[self.repository["id"]], permissions=permissions))["token"]
        return RepositoryClient(self.root, token)


def authorize(config, cookie):
    token, identifier = sessions.get(cookie, SESSION)
    user = github(token, "/user")
    if user["id"] != identifier:
        raise Problem("Sign in with GitHub again.", 401)
    repository = github(token, "/repos/" + config.repository)
    if repository["full_name"].lower() != config.repository.lower():
        raise Problem("The configured repository has changed.", 403)
    path = f"/user/installations/{config.installation}/repositories?per_page=100"
    installed = github(token, path)["repositories"]
    if not any(r["id"] == repository["id"] and r.get("permissions", {}).get("push") for r in installed):
        raise Problem("GitHub write access is required.", 403)
    return Access(config, user, repository)
