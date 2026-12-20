"""Review a pinned tree and publish a single, idempotent draft after approval."""

import base64
import hashlib
import hmac
import re
import time
from urllib.parse import urlencode

from backend.incidents.ai import valid_path
from backend.incidents.engine import redact
from backend.issues import issue_link
from .auth import Problem, canonical
from .patch import validate

OID = re.compile("[0-9a-f]{40}")


def field(data, key, limit):
    value = data.get(key)
    if not isinstance(value, str) or len(value) > limit:
        raise Problem(f"Invalid {key}.")
    return value


def target(data):
    branch, path = field(data, "base", 200), field(data, "path", 240)
    if (not re.fullmatch(r"[\w./-]+", branch, re.ASCII) or branch.startswith(("-", "handoff/"))
            or ".." in branch or any(not part or part.startswith(".") or part.endswith((".", ".lock"))
                                    for part in branch.split("/")) or not valid_path(path)):
        raise Problem("Enter a base branch and a repository-relative file path.")
    return branch, path


def ref(api, branch):
    return api("/git/ref/heads/" + branch)["object"]["sha"]


def current(api, branch, sha):
    if ref(api, branch) != sha:
        raise Problem("The base branch moved. Fetch the file again.", 409)


def read_file(api, sha, path):
    commit = api("/git/commits/" + sha)
    tree = commit["tree"]["sha"]
    parts = path.split("/")
    for i, part in enumerate(parts):
        entries = api("/git/trees/" + tree)
        entry = next((e for e in entries["tree"] if e["path"] == part), None)
        if entries.get("truncated") or not entry:
            raise Problem("Choose an existing regular file.", 404)
        if i < len(parts) - 1:
            if entry["type"] != "tree":
                raise Problem("Invalid directory.")
            tree = entry["sha"]
    if entry["type"] != "blob" or entry["mode"] not in {"100644", "100755"}:
        raise Problem("Choose a regular file.")
    blob = api("/git/blobs/" + entry["sha"])
    try:
        if blob["size"] > 24000 or blob["encoding"] != "base64":
            raise ValueError
        raw = base64.b64decode(blob["content"].replace("\n", ""), validate=True)
        if len(raw) != blob["size"]:
            raise ValueError
        text = raw.decode()
    except ValueError:
        raise Problem("Choose a UTF-8 text file up to 24 KB.") from None
    rest = text.replace("\r\n", "")
    if not text.strip() or "\0" in text or "\r" in rest or ("\r\n" in text and "\n" in rest):
        raise Problem("Choose a nonempty file with consistent line endings.")
    return commit, entry["mode"], text


def proof(access, details, expires):
    payload = ["review", access.user["id"], access.repository["id"], details, expires]
    signature = hmac.digest(access.config.secret, canonical(payload), "sha256").hex()
    return f"{expires}.{signature}"


def prepare(api, access, data):
    base, path = target(data)
    sha = field(data, "sha", 40)
    repository = access.repository["full_name"]
    if not OID.fullmatch(sha) or field(data, "repository", 240) != repository:
        raise Problem("Fetch the installed repository file again.", 409)
    if data["action"] == "review":
        current(api, base, sha)
    report, test = field(data, "report", 40000).strip(), field(data, "test", 8000).strip()
    if not report or not test or redact(report) != report or redact(test) != test:
        raise Problem("Include a masked report and regression test.")
    try:
        issue = issue_link(field(data, "issue", 300))
    except ValueError as error:
        raise Problem(str(error)) from None
    commit, mode, original = read_file(api, sha, path)
    content, diff = validate(path, original, field(data, "patch", 160000))
    description = (f"## Redacted issue report\n\n{report}\n\n## Proposed regression test\n\n{test}"
                   "\n\nTest status: proposed, not run.")
    if issue:
        description += "\n\nRelated issue: " + issue
    details = dict(repository=repository, base=base, sha=sha, path=path, title=("Suggested fix for " + path)[:120],
                   description=description + "\n", diff=diff)
    return details, content, commit["tree"]["sha"], mode


def publish(api, access, data):
    details, content, tree, mode = prepare(api, access, data)
    supplied = field(data, "proof", 2000)
    expires = supplied.partition(".")[0]
    if (not re.fullmatch("[0-9]{1,12}", expires) or int(expires) <= time.time()
            or not hmac.compare_digest(supplied.encode(), proof(access, details, int(expires)).encode())):
        raise Problem("Review the exact pull request again before opening it.", 409)
    base, sha, path = details["base"], details["sha"], details["path"]
    operation = hashlib.sha256(canonical([access.repository["id"], base, sha, path, details["diff"]])).hexdigest()
    branch = "handoff/fix-" + operation[:32]
    marker = "\n\nHandoff patch " + operation
    owner = details["repository"].split("/")[0]
    query = urlencode(dict(state="all", head=f"{owner}:{branch}", base=base))

    def existing():
        pulls = api("/pulls?" + query)
        if pulls:
            if pulls[0]["body"] != details["description"]:
                raise Problem("A PR already exists with a different description.", 409)
            return pulls[0]["html_url"]

    previous = existing()
    if previous:
        return {"url": previous}
    current(api, base, sha)
    try:
        ref(api, branch)
    except Problem as error:
        if error.status != 404:
            raise
        blob = api("/git/blobs", dict(content=base64.b64encode(content.encode()).decode(), encoding="base64"))
        entry = dict(path=path, mode=mode, type="blob", sha=blob["sha"])
        updated = api("/git/trees", dict(base_tree=tree, tree=[entry]))
        commit = api("/git/commits", dict(message=details["title"] + marker, parents=[sha], tree=updated["sha"]))
        current(api, base, sha)
        try:
            api("/git/refs", dict(ref="refs/heads/" + branch, sha=commit["sha"]))
        except Problem as conflict:
            if conflict.status not in (409, 422):
                raise
    head = ref(api, branch)
    commit, head_mode, text = read_file(api, head, path)
    changes = api(f"/compare/{sha}...{head}").get("files", [])
    if ([p["sha"] for p in commit["parents"]] != [sha] or not commit["message"].endswith(marker)
            or head_mode != mode or text != content or len(changes) != 1
            or changes[0]["filename"] != path or changes[0]["status"] != "modified"
            or ref(api, branch) != head):
        raise Problem("The existing draft branch differs from this reviewed patch.", 409)
    current(api, base, sha)
    try:
        pull = api("/pulls", dict(title=details["title"], head=branch, base=base,
                                  body=details["description"], draft=True))
        return {"url": pull["html_url"]}
    except Problem:
        recovered = existing()
        if not recovered:
            raise
        return {"url": recovered}


def handle(access, data):
    action = data.get("action")
    repo = access.repository
    if action == "status":
        return dict(login=access.user["login"], repository=repo["full_name"], base=repo["default_branch"])
    if action not in ("fetch", "review", "open"):
        raise Problem("Invalid GitHub action.")
    api = access.client(dict(contents="write", pull_requests="write") if action == "open" else dict(contents="read"))
    if action == "fetch":
        base, path = target(data)
        sha = ref(api, base)
        text = read_file(api, sha, path)[2]
        return dict(repository=repo["full_name"], base=base, sha=sha, path=path, excerpt=text)
    if action == "review":
        details = prepare(api, access, data)[0]
        return dict(details, proof=proof(access, details, int(time.time()) + 1800))
    return publish(api, access, data)
