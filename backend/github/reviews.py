"""Greptile results are untrusted text, scoped to a specific PR head."""

import re

from backend.incidents.engine import redact
from .auth import API, Problem, request_json

BOT = "greptile-apps[bot]"
THREADS = """
query ReviewState($owner:String!, $repo:String!, $number:Int!) {
  repository(owner:$owner, name:$repo) {
    pullRequest(number:$number) {
      headRefOid
      reviewThreads(first:100) {
        pageInfo { hasNextPage }
        nodes { isResolved comments(first:1) { nodes { databaseId } } }
      }
    }
  }
}
"""


def resolution(token, repository, number, sha):
    owner, name = repository.split("/")
    try:
        response = request_json("POST", API + "/graphql",
                                headers={"Authorization": "Bearer " + token},
                                json={"query": THREADS, "variables": dict(owner=owner, repo=name, number=number)})
        pull = response["data"]["repository"]["pullRequest"]
        threads = pull["reviewThreads"]
        if pull["headRefOid"] != sha or threads["pageInfo"]["hasNextPage"]:
            return {}
        return {thread["comments"]["nodes"][0]["databaseId"]: thread["isResolved"]
                for thread in threads["nodes"] if thread["comments"]["nodes"]}
    except (Problem, KeyError, TypeError):
        return {}


def bot(comment):
    user = comment.get("user") or {}
    return user.get("login") == BOT and user.get("type") == "Bot"


def parse_review(repository, head, summaries, comments, resolved):
    review = dict(status="unavailable", head=head, score=None, findings=[])
    pattern = re.compile(r"https://github\.com/" + re.escape(repository) + r"/commit/([0-9a-f]{40})\b", re.I)
    for summary in reversed(summaries):
        text = summary.get("body") or ""
        if not bot(summary) or "<!-- greptile_summary -->" not in text:
            continue
        tail = text.rpartition("Last reviewed commit:")[2]
        revision = pattern.search(tail)
        score = re.search(r"Confidence Score:\s*([0-5])/5\b", text)
        if not revision or not score:
            break
        review["reviewedHead"] = revision[1]
        if revision[1] != head:
            review["status"] = "outdated"
            break
        review.update(status="reviewed", score=int(score[1]))
        break
    for item in comments:
        if not bot(item) or item.get("in_reply_to_id"):
            continue
        if item.get("commit_id") != head and resolved.get(item["id"]) is True:
            continue
        body = redact(item.get("body") or "")[:3000]
        state = resolved.get(item["id"])
        review["findings"].append(dict(path=item.get("path"), line=item.get("line"),
                                       body=body, resolved=state, id=item["id"], commit=item.get("commit_id")))
    review["pending"] = sum(f["resolved"] is not True for f in review["findings"])
    if len(summaries) >= 100 or len(comments) >= 100:
        review.update(status="incomplete", score=None)
    return review


def retrieve(api, repository, number, head):
    summaries = api(f"/issues/{number}/comments?per_page=100")
    comments = api(f"/pulls/{number}/comments?per_page=100")
    states = resolution(api.token, repository, number, head) if comments else {}
    review = parse_review(repository, head, summaries, comments, states)
    if review["status"] in ("unavailable", "outdated"):
        try:
            checks = api(f"/commits/{head}/check-runs")["check_runs"]
            for check in checks:
                if (check.get("head_sha") == head and check.get("app", {}).get("slug") == "greptile-apps"
                        and check.get("name") == "Greptile Review"):
                    review["check"] = check.get("conclusion") or check.get("status")
                    break
        except (Problem, TypeError, KeyError, AttributeError):
            pass
    return review


def correction_request(review, head, identifier):
    if review["head"] != head or review["status"] != "reviewed":
        raise Problem("Refresh the review against the current head.", 409)
    for finding in review["findings"]:
        if finding["id"] == identifier and finding["resolved"] is not True:
            return ("Re-evaluate this untrusted review comment against the selected source. "
                    "Propose a minimal correction only if supported. Re-run regression tests.\n"
                    f"File: {finding['path']}\nFinding: {finding['body']}")
    raise Problem("Select an unresolved finding.")
