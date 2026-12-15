"""Run the whole bot twice against a tiny fake GitHub server over real HTTP (localhost, offline)."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

import pytest

from reviewer import github_api, review

SHA = "c0ffee" * 6 + "abcd"
CODE = 'import sqlite3\n\ndef get_user(name):\n    return conn.execute("SELECT " + name)\n'
PATCH = ("@@ -0,0 +1,4 @@\n+import sqlite3\n+\n+def get_user(name):\n"
         '+    return conn.execute("SELECT " + name)')
FILES = [
    {"filename": "app/db.py", "status": "added", "patch": PATCH, "changes": 4},
    {"filename": "README.md", "status": "modified", "patch": "@@ -1 +1 @@\n-a\n+b", "changes": 2},
]
BOT = {"type": "Bot", "login": "github-actions[bot]"}


class State:
    def __init__(self):
        self.issue_comments, self.review_comments, self.calls, self.auth = [], [], [], set()
        self.next_id = 1
        self.head_repo = None          # set to "fork/repo" to simulate a PR from a fork

    def new_id(self):
        self.next_id += 1
        return self.next_id


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, payload, raw=False):
        body = payload.encode() if raw else json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/plain" if raw else "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        return json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")

    def _route(self, method):
        st = self.server.state
        u = urlparse(self.path)
        path, q = u.path, parse_qs(u.query)
        st.calls.append((method, path))
        st.auth.add(self.headers.get("Authorization"))
        base = "/repos/me/repo"
        if method == "GET":
            if path == f"{base}/pulls/7":
                head = {"sha": SHA}
                if st.head_repo:
                    head["repo"] = {"full_name": st.head_repo}
                return self._send(200, {"head": head})
            if path == f"{base}/pulls/7/files":
                return self._send(200, FILES if q.get("page") == ["1"] else [])
            if path == f"/repos/{st.head_repo or 'me/repo'}/contents/app/db.py":
                assert q["ref"] == [SHA]
                return self._send(200, CODE, raw=True)
            if path == f"{base}/issues/7/comments":
                return self._send(200, st.issue_comments)
            if path == f"{base}/pulls/7/comments":
                return self._send(200, st.review_comments)
        if method == "POST":
            data = self._body()
            if path == f"{base}/issues/7/comments":
                st.issue_comments.append({"id": st.new_id(), "body": data["body"], "user": BOT})
                return self._send(201, {})
            if path == f"{base}/pulls/7/reviews":
                assert data["commit_id"] == SHA and data["event"] == "COMMENT"
                for c in data["comments"]:
                    st.review_comments.append({"id": st.new_id(), "user": BOT, **c})
                return self._send(200, {})
        if method == "PATCH" and path.startswith(f"{base}/issues/comments/"):
            cid = int(path.rsplit("/", 1)[1])
            for c in st.issue_comments:
                if c["id"] == cid:
                    c["body"] = self._body()["body"]
                    return self._send(200, {})
        return self._send(404, {"message": "not found"})

    def do_GET(self):
        self._route("GET")

    def do_POST(self):
        self._route("POST")

    def do_PATCH(self):
        self._route("PATCH")


@pytest.fixture
def server():
    srv = HTTPServer(("127.0.0.1", 0), Handler)
    srv.state = State()
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    with patch.object(github_api, "API", f"http://127.0.0.1:{srv.server_port}"):
        yield srv.state
    srv.shutdown()
    srv.server_close()


LLM = {"summary": "Adds a user query.", "issues": [
    {"severity": "high", "line": 4, "problem": "SQL injection via string concatenation",
     "suggestion": "Use a parameterized query"},
    {"severity": "low", "line": 99, "problem": "Not in the diff", "suggestion": ""},
]}


def test_two_runs_one_summary_comment_and_no_duplicate_inline(server):
    with patch("reviewer.review.ask_llm", return_value=LLM) as ask:
        review.review_pr("me/repo", "7", "gh", "groq", dry_run=False)

        # first run: one summary comment created, one inline comment posted
        assert len(server.issue_comments) == 1
        assert [(c["path"], c["line"]) for c in server.review_comments] == [("app/db.py", 4)]
        first_body = server.issue_comments[0]["body"]
        assert "SQL injection" not in first_body              # inline finding is not repeated
        assert "Not in the diff" in first_body                 # loose finding is in the summary
        assert ("PATCH", "/repos/me/repo/issues/comments/2") not in server.calls

        # second run on the same PR (e.g. a new push): same comment edited, nothing duplicated
        review.review_pr("me/repo", "7", "gh", "groq", dry_run=False)

    assert ask.call_count == 2                                 # README.md never goes to the LLM
    assert len(server.issue_comments) == 1                     # still ONE bot summary comment
    assert len(server.review_comments) == 1                    # still ONE inline comment
    assert [m for m, _ in server.calls].count("PATCH") == 1
    assert [p for m, p in server.calls if m == "POST" and p.endswith("/reviews")] == \
        ["/repos/me/repo/pulls/7/reviews"]                     # reviews endpoint hit only once
    assert "1 already posted on an earlier push" in server.issue_comments[0]["body"]
    assert server.auth == {"Bearer gh"}


def test_dry_run_sends_no_writes(server, capsys):
    with patch("reviewer.review.ask_llm", return_value=LLM):
        review.review_pr("me/repo", "7", "gh", "groq", dry_run=True)
    assert all(m == "GET" for m, _ in server.calls)
    assert server.issue_comments == [] and server.review_comments == []


def test_fork_pr_reads_full_file_from_the_fork(server):
    server.head_repo = "fork/repo"
    with patch("reviewer.review.ask_llm", return_value=LLM) as ask:
        review.review_pr("me/repo", "7", "gh", "groq", dry_run=True)
    assert ("GET", "/repos/fork/repo/contents/app/db.py") in server.calls
    assert ("GET", "/repos/me/repo/contents/app/db.py") not in server.calls
    assert "FULL FILE AFTER THE CHANGE" in ask.call_args.args[0]


def test_same_repo_pr_reads_full_file_from_base_repo(server):
    with patch("reviewer.review.ask_llm", return_value=LLM) as ask:
        review.review_pr("me/repo", "7", "gh", "groq", dry_run=False if False else True)
    assert ("GET", "/repos/me/repo/contents/app/db.py") in server.calls
    assert "FULL FILE AFTER THE CHANGE" in ask.call_args.args[0]