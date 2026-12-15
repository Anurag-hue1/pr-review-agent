"""GitHub REST calls used by the reviewer."""
import re
from urllib.parse import quote

import requests

API = "https://api.github.com"
SUMMARY_MARKER = "<!-- pr-review-agent:summary -->"
FP_RE = re.compile(r"<!-- pr-review-agent:fp=([0-9a-f]{12}) -->")
REVIEW_BODY = "Automated review: inline findings below, details in the summary comment."
PER_PAGE = 100
MAX_PAGES = 5


def fp_marker(fp):
    return f"<!-- pr-review-agent:fp={fp} -->"


def _headers(token, accept="application/vnd.github+json"):
    return {"Authorization": f"Bearer {token}", "Accept": accept,
            "X-GitHub-Api-Version": "2022-11-28"}


def _get_all(url, token):
    items = []
    for page in range(1, MAX_PAGES + 1):
        r = requests.get(url, headers=_headers(token),
                         params={"per_page": PER_PAGE, "page": page}, timeout=30)
        r.raise_for_status()
        batch = r.json()
        items += batch
        if len(batch) < PER_PAGE:
            break
    return items


def _is_bot(comment):
    return (comment.get("user") or {}).get("type") == "Bot"


# ---------- reading ----------
def get_pr(repo, pr, token):
    r = requests.get(f"{API}/repos/{repo}/pulls/{pr}", headers=_headers(token), timeout=30)
    r.raise_for_status()
    return r.json()


def list_pr_files(repo, pr, token):
    return _get_all(f"{API}/repos/{repo}/pulls/{pr}/files", token)


def get_file_content(repo, path, ref, token):
    """Full text of a file at a commit, or None if it cannot be fetched."""
    try:
        r = requests.get(f"{API}/repos/{repo}/contents/{quote(path)}",
                         headers=_headers(token, "application/vnd.github.raw"),
                         params={"ref": ref}, timeout=30)
        r.raise_for_status()
        r.encoding = "utf-8"
        return r.text
    except requests.RequestException:
        return None


def find_summary_comment(repo, pr, token):
    for c in _get_all(f"{API}/repos/{repo}/issues/{pr}/comments", token):
        if SUMMARY_MARKER in (c.get("body") or "") and _is_bot(c):
            return c
    return None


def list_bot_fingerprints(repo, pr, token):
    """Fingerprints of inline comments the bot already posted on this PR."""
    seen = set()
    for c in _get_all(f"{API}/repos/{repo}/pulls/{pr}/comments", token):
        if _is_bot(c):
            seen.update(FP_RE.findall(c.get("body") or ""))
    return seen


# ---------- writing ----------
def upsert_summary(repo, pr, token, body):
    """Edit the bot's existing summary comment, or create it the first time."""
    existing = find_summary_comment(repo, pr, token)
    if existing:
        r = requests.patch(f"{API}/repos/{repo}/issues/comments/{existing['id']}",
                           headers=_headers(token), json={"body": body}, timeout=30)
        action = "updated"
    else:
        r = requests.post(f"{API}/repos/{repo}/issues/{pr}/comments",
                          headers=_headers(token), json={"body": body}, timeout=30)
        action = "created"
    r.raise_for_status()
    return action


def _payload(c):
    return {k: c[k] for k in ("path", "line", "side", "body")}


def post_inline_comments(repo, pr, token, sha, comments):
    """Post inline comments as one review. Returns the comments GitHub refused.

    The batch call is all-or-nothing (one bad line gives 422), so on 422 we retry one by one.
    """
    if not comments:
        return []
    r = requests.post(f"{API}/repos/{repo}/pulls/{pr}/reviews", headers=_headers(token),
                      json={"commit_id": sha, "event": "COMMENT", "body": REVIEW_BODY,
                            "comments": [_payload(c) for c in comments]}, timeout=30)
    if r.status_code < 300:
        return []
    if r.status_code != 422:
        r.raise_for_status()
    failed = []
    for c in comments:
        r = requests.post(f"{API}/repos/{repo}/pulls/{pr}/comments", headers=_headers(token),
                          json={**_payload(c), "commit_id": sha}, timeout=30)
        if r.status_code >= 300:
            failed.append(c)
    return failed