import base64
import json
import subprocess
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from backend.github import auth, pulls
from backend.github.auth import Access, Config, Problem
from backend.github.patch import validate
from backend.incidents.ai import excerpt_patch
from backend.main import app

BASE = "a" * 40
HEAD = "b" * 40
CFG = Config("http://localhost:3000", "owner/repo", "23", "1", "id", "secret", "pem", b"x"*32)
ACCOUNT = dict(id=12, login="alice")
REPO = dict(id=44, full_name="owner/repo", default_branch="main")


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(Config, "load", staticmethod(lambda: CFG))
    with TestClient(app, base_url=CFG.origin, headers={"Origin": CFG.origin}) as browser:
        yield browser


def test_auth_exchange_and_permissions(client, monkeypatch):
    response = client.get("/api/github/auth?start=1", follow_redirects=False)
    query = parse_qs(urlsplit(response.headers["location"]).query)
    assert query["code_challenge_method"] == ["S256"]
    assert "HttpOnly" in response.headers["set-cookie"]
    allowed = [True]

    def transport(method, url, **options):
        if url.endswith("access_token"):
            verifier = options["data"]["code_verifier"]
            assert auth.encode(auth.hashlib.sha256(verifier.encode()).digest()) == query["code_challenge"][0]
            return dict(access_token="private-marker")
        if url.endswith("/user"):
            return ACCOUNT
        if url.endswith("/owner/repo"):
            return REPO
        assert "/installations/23/" in url
        return dict(repositories=[dict(id=44, permissions=dict(push=allowed[0]))])

    monkeypatch.setattr(auth, "request_json", transport)
    path = "/api/github/auth?code=abc&state=" + query["state"][0]
    response = client.get(path)
    assert response.status_code == 200
    assert "private-marker" not in str(response.headers)
    assert client.get(path).status_code == 401
    assert client.post("/api/github", json={"action": "status"}).json()["login"] == "alice"
    allowed[0] = False
    assert client.post("/api/github", json={"action": "status"}).status_code == 403


def test_origin_limits_and_expiry(client):
    assert client.post("/api/github", headers={"origin": "https://other.example"}, json={}).status_code == 403
    assert client.post("/api/github", content="s"*240001).status_code == 413
    assert client.post("/api/github", content="!").status_code == 400
    assert client.post("/api/github", json={}).status_code == 401
    client.get("/api/github/auth?start", follow_redirects=False)
    assert client.get("/api/github/auth?code=x&state=wrong").status_code == 400
    key = auth.sessions.put(auth.SESSION, "expired", -1)
    with pytest.raises(Problem):
        auth.sessions.get(key, auth.SESSION)


def test_signing_with_disposable_rsa_key(tmp_path):
    pem = subprocess.check_output(["openssl", "genrsa", "2048"], stderr=subprocess.DEVNULL)
    config = auth.Config(**(vars(CFG) | {"private_key": pem.decode()}))
    token = auth.app_jwt(config)
    header, payload, signature = token.split(".")
    assert json.loads(base64.urlsafe_b64decode(payload + "==="))["iss"] == "1"
    public = tmp_path / "public.pem"
    public.write_bytes(subprocess.check_output(["openssl", "rsa", "-pubout"], input=pem, stderr=subprocess.DEVNULL))
    sig = tmp_path / "signature"
    sig.write_bytes(base64.urlsafe_b64decode(signature + "==="))
    subprocess.run(["openssl", "dgst", "-sha256", "-verify", str(public), "-signature", str(sig)],
                   input=f"{header}.{payload}".encode(), check=True)


@pytest.mark.parametrize("path", ["../config", ".//x", "/etc/file", "a/../b", "a\nfile", "a/ /b"])
def test_invalid_path(path):
    with pytest.raises(Problem):
        pulls.target(dict(base="main", path=path))


@pytest.mark.parametrize("ending", ["\n", "\r\n", ""])
def test_patch_roundtrip(ending):
    source = "token=private-marker\nold" + ("\n" if ending else "")
    masked = "token=[REDACTED_TOKEN]\nold" + ("\n" if ending else "")
    patch = excerpt_patch("a file", masked, masked.replace("old", "new"))
    actual, diff = validate("a file", source.replace("\n", ending or "\n"), patch)
    assert actual == source.replace("old", "new").replace("\n", ending or "\n")
    assert "private-marker" not in diff and "token" not in diff
    for bad in [patch.replace("a file", "other"), patch.replace("-old", "-wrong"),
                patch.replace("+new", "+[REDACTED_IP]"), patch + "+extra\n", patch.replace("2 +1", "5 +1")]:
        with pytest.raises(Problem):
            validate("a file", source, bad)


class Repository:
    def __init__(self):
        self.head = None
        self.pull = None
        self.base = BASE
        self.writes = []
        self.extra = False

    def __call__(self, path, body=None):
        if body is not None:
            self.writes.append(path)
            if path == "/git/blobs":
                self.text = base64.b64decode(body["content"]).decode()
            elif path == "/git/commits":
                self.message = body["message"]
            elif path == "/git/refs":
                self.head = HEAD
            elif path == "/pulls":
                assert body["draft"] is True
                self.pull = dict(body=body["body"], html_url="https://github.com/owner/repo/pull/2")
                return self.pull
            else:
                assert path == "/git/trees"
            return dict(sha=HEAD)
        if path.startswith("/git/ref/heads/"):
            sha = self.base if path.endswith("/main") else self.head
            if not sha:
                raise Problem("missing", 404)
            return dict(object=dict(sha=sha))
        if path.startswith("/git/commits/"):
            return dict(tree=dict(sha=path.split("/")[-1]), parents=[dict(sha=BASE)],
                        message=getattr(self, "message", "initial"))
        if path.startswith("/git/trees/"):
            return dict(tree=[dict(path="a.py", type="blob", mode="100644", sha=path.split("/")[-1])])
        if path.startswith("/git/blobs/"):
            text = "old\n" if path.endswith(BASE) else self.text
            return dict(encoding="base64", size=len(text), content=base64.b64encode(text.encode()).decode())
        if path.startswith("/compare/"):
            return dict(files=[dict(filename="a.py", status="modified")] * (2 if self.extra else 1))
        assert path.startswith("/pulls?")
        return [self.pull] if self.pull else []


@pytest.fixture
def reviewed(monkeypatch):
    repo = Repository()
    access = Access(CFG, ACCOUNT, REPO)
    monkeypatch.setattr(access, "client", lambda permissions: repo)
    source = pulls.handle(access, dict(action="fetch", path="a.py", base="main"))
    data = dict(source, action="review", report="Report", test="assert result", issue="",
                patch=excerpt_patch("a.py", source["excerpt"], "new\n"))
    review = pulls.handle(access, data)
    assert not repo.writes
    return repo, access, dict(data, action="open", proof=review["proof"])


def test_review_open_retry(reviewed):
    repo, access, data = reviewed
    result = pulls.handle(access, data)
    assert result["url"].endswith("/pull/2")
    assert repo.text == "new\n"
    assert pulls.handle(access, data) == result
    assert repo.writes.count("/pulls") == 1


@pytest.mark.parametrize("change", [dict(report="altered"), dict(proof="broken"), dict(test="different"),
                                    dict(repository="other/repo"), dict(issue="https://evil.example")])
def test_tampered_review(reviewed, change):
    repo, access, data = reviewed
    with pytest.raises(Problem):
        pulls.handle(access, data | change)
    assert not repo.writes


def test_moved_branch_and_unexpected_files(reviewed):
    repo, access, data = reviewed
    repo.base = HEAD
    with pytest.raises(Problem):
        pulls.handle(access, data)
    assert not repo.writes
    repo.base = BASE
    repo.extra = True
    with pytest.raises(Problem):
        pulls.handle(access, data)
    assert "/pulls" not in repo.writes


@pytest.mark.parametrize("scenario", ["profile", "checkout", "webhook"])
def test_draft_contains_reviewed_native_file_only_when_missing(scenario, monkeypatch):
    from backend.developer import TARGETS, ROOT
    target = TARGETS[scenario]
    access = Access(CFG, ACCOUNT, REPO)
    source = target.original.decode()
    data = dict(action="review", repository=REPO["full_name"], base="demo/" + target.directory, path=target.path,
                sha=BASE, report="Reviewed", test="Replay", issue="",
                patch=excerpt_patch(target.path, source, (ROOT / target.path).read_text()))
    suite = None

    def read(api, sha, path):
        if path == target.path:
            return dict(tree=dict(sha=BASE)), "100644", source
        assert path == target.test_path
        if suite is None:
            raise Problem("Choose an existing regular file.", 404)
        return {}, "100644", suite

    monkeypatch.setattr(pulls, "read_file", read)
    api = lambda path: {"object":{"sha":BASE}}
    details = pulls.prepare(api, access, data)[0]
    assert details["testFile"]["content"] == target.test.decode()
    assert "+++ b/" + target.test_path in details["diff"]
    suite = target.test.decode()
    assert "testFile" not in pulls.prepare(api, access, data)[0]
    suite = "unrelated"
    with pytest.raises(Problem):
        pulls.prepare(api, access, data)
