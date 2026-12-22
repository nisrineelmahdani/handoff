"""Review a pinned tree and publish a single, idempotent draft after approval."""

import base64
import hashlib
import hmac
import re
import time
from urllib.parse import urlencode

from backend.developer import TARGETS
from backend.verification.native import eligible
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
        if entries.get("truncated"):
            raise Problem("GitHub returned an incomplete tree.", 409)
        if not entry:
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
    if "caseScope" in data:
        details["caseScope"] = data["caseScope"]
    for name, target_spec in TARGETS.items():
        if path != target_spec.path or not eligible(name, original.encode(), content.encode(), target_spec.test):
            continue
        # Never overwrite an existing test. Bind new files to the same review proof.
        try:
            _, _, suite = read_file(api, sha, target_spec.test_path)
        except Problem as error:
            if error.status != 404 or str(error) != "Choose an existing regular file.":
                raise
            suite = target_spec.test.decode()
            details["testFile"] = {"path": target_spec.test_path, "content": suite}
            lines = suite.splitlines()
            details["diff"] += ("--- /dev/null\n+++ b/" + target_spec.test_path +
                                f"\n@@ -0,0 +1,{len(lines)} @@\n" +
                                "".join("+" + line + "\n" for line in lines))
        if suite.encode() != target_spec.test:
            raise Problem("An existing test differs from the reviewed regression suite.", 409)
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
        entries = [entry]
        if "testFile" in details:
            suite = details["testFile"]
            entries.append(dict(path=suite["path"], mode="100644", type="blob", content=suite["content"]))
        updated = api("/git/trees", dict(base_tree=tree, tree=entries))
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
    expected = {path: "modified"}
    if "testFile" in details:
        suite = details["testFile"]
        _, test_mode, test_text = read_file(api, head, suite["path"])
        if test_mode != "100644" or test_text != suite["content"]:
            raise Problem("Regression suite changed.", 409)
        expected[suite["path"]] = "added"
    if ([p["sha"] for p in commit["parents"]] != [sha] or not commit["message"].endswith(marker)
            or head_mode != mode or text != content or len(changes) != len(expected)
            or {f["filename"]: f["status"] for f in changes} != expected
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
    if action not in ("paths", "fetch", "review", "open"):
        raise Problem("Invalid GitHub action.")
    api = access.client(dict(contents="write", pull_requests="write") if action == "open" else dict(contents="read"))
    if action == "paths":
        base, _ = target(dict(data, path="index"))
        sha = ref(api, base)
        tree = api("/git/commits/" + sha)["tree"]["sha"]
        listing = api("/git/trees/" + tree + "?recursive=1")
        paths = []
        for entry in listing["tree"]:
            path = entry["path"]
            if (entry["type"] == "blob" and entry["mode"] in {"100644", "100755"}
                    and entry.get("size", 0) <= 24000 and valid_path(path)
                    and path.endswith((".py", ".js", ".ts", ".jsx", ".tsx", ".mjs", ".cjs"))
                    and not any(part.startswith(".") or part in {"vendor", "node_modules"}
                                for part in path.split("/"))):
                paths.append(path)
        if listing.get("truncated") or len(paths) > 5000:
            raise Problem("Incomplete source index. Select a path manually.", 409)
        return dict(sha=sha, paths=paths)
    if action == "fetch":
        base, path = target(data)
        sha = ref(api, base)
        if data.get("revision") and data["revision"] != sha:
            raise Problem("Source index is stale. Match stack frames again.", 409)
        text = read_file(api, sha, path)[2]
        return dict(repository=repo["full_name"], base=base, sha=sha, path=path, excerpt=text)
    if action == "review":
        details = prepare(api, access, data)[0]
        return dict(details, proof=proof(access, details, int(time.time()) + 1800))
    return publish(api, access, data)
