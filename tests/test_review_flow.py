"""Per-file review logic and the full review_pr flow. GitHub and Groq are mocked."""
from unittest.mock import MagicMock, patch

import pytest

from reviewer import github_api as gh
from reviewer import review

SHA = "abcdef1234567890" * 2
PATCH_PY = ("@@ -0,0 +1,4 @@\n+import sqlite3\n+\n+def get_user(name):\n"
            "+    return conn.execute(\"SELECT \" + name)")
CODE_PY = "import sqlite3\n\ndef get_user(name):\n    return conn.execute(\"SELECT \" + name)\n"


def pr_file(name="app/db.py", status="added", patch_=PATCH_PY, changes=4):
    return {"filename": name, "status": status, "patch": patch_, "changes": changes}


def issue(line=4, severity="high", problem="SQL injection", suggestion="Use placeholders"):
    return {"severity": severity, "line": line, "problem": problem, "suggestion": suggestion}


# ---------- choosing files ----------
@pytest.mark.parametrize("f,reason", [
    ({"filename": "a.py", "status": "removed", "patch": "x"}, "deleted"),
    ({"filename": "img.bin", "status": "added"}, "no text diff"),
    ({"filename": "web/package-lock.json", "status": "modified", "patch": "x"}, "lockfile"),
    ({"filename": "README.md", "status": "modified", "patch": "x"}, "doc"),
    ({"filename": "x.min.js", "status": "modified", "patch": "x"}, "binary"),
])
def test_skip_reason(f, reason):
    assert reason in review.skip_reason(f)


def test_skip_reason_keeps_code():
    assert review.skip_reason(pr_file()) is None
    assert review.skip_reason(pr_file("config/settings.yaml", "modified")) is None


def test_select_files_orders_by_size_and_applies_limit(monkeypatch):
    monkeypatch.setattr(review, "MAX_FILES", 2)
    files = [pr_file("small.py", changes=1), pr_file("big.py", changes=50),
             pr_file("mid.py", changes=10), pr_file("README.md", changes=3)]
    keep, skipped = review.select_files(files)
    assert [f["filename"] for f in keep] == ["big.py", "mid.py"]
    reasons = dict(skipped)
    assert "limit" in reasons["small.py"]
    assert "doc" in reasons["README.md"]


# ---------- prompt ----------
def test_build_file_message_has_annotated_diff_and_numbered_file():
    msg = review.build_file_message("app/db.py", "added", PATCH_PY, CODE_PY)
    assert "File: app/db.py" in msg and "Status: added" in msg
    assert "    4 +     return conn.execute" in msg          # annotated diff
    assert "   3 | def get_user(name):" in msg               # numbered full file
    assert "FULL FILE AFTER THE CHANGE" in msg


def test_build_file_message_without_content():
    msg = review.build_file_message("a.py", "modified", PATCH_PY, None)
    assert "not available" in msg and "AFTER THE CHANGE" not in msg


def test_build_file_message_with_oversized_file():
    big = "x = 1\n" * (review.MAX_FILE_CHARS // 4)
    msg = review.build_file_message("a.py", "modified", PATCH_PY, big)
    assert "too large" in msg and "x = 1" not in msg


# ---------- cleaning model output ----------
def test_clean_issues_normalizes():
    raw = [{"severity": "HIGH", "line": "12", "problem": " p ", "suggestion": None},
           {"severity": "weird", "line": "n/a", "problem": "q"},
           {"severity": "low", "problem": ""},            # no problem text: dropped
           "not a dict", None]
    assert review.clean_issues(raw) == [
        {"severity": "high", "line": 12, "problem": "p", "suggestion": ""},
        {"severity": "low", "line": None, "problem": "q", "suggestion": ""},
    ]


def test_clean_issues_not_a_list():
    assert review.clean_issues(None) == []
    assert review.clean_issues({"a": 1}) == []


# ---------- review_file ----------
def test_review_file_success():
    res = {"summary": " Adds a query. ", "issues": [issue()]}
    with patch("reviewer.review.ask_llm", return_value=res) as ask:
        out = review.review_file(pr_file(), CODE_PY, "key")
    assert out["error"] is None and out["summary"] == "Adds a query."
    assert out["issues"][0]["line"] == 4
    assert ask.call_args.kwargs["prompt"] == review.FILE_PROMPT
    assert ask.call_args.kwargs["max_chars"] == review.MAX_PROMPT_CHARS


def test_review_file_retries_then_succeeds():
    with patch("reviewer.review.ask_llm",
               side_effect=[RuntimeError("429"), {"summary": "ok", "issues": []}]) as ask, \
         patch("reviewer.review.time.sleep") as sleep:
        out = review.review_file(pr_file(), CODE_PY, "key")
    assert out["error"] is None and ask.call_count == 2
    sleep.assert_called_once_with(5)


def test_review_file_gives_up_without_raising():
    with patch("reviewer.review.ask_llm", side_effect=ValueError("bad json")) as ask, \
         patch("reviewer.review.time.sleep"):
        out = review.review_file(pr_file(), CODE_PY, "key")
    assert ask.call_count == review.MAX_RETRIES + 1
    assert out["issues"] == [] and "bad json" in out["error"]


# ---------- placing issues ----------
def test_place_issues_splits_inline_and_loose():
    inline, loose = review.place_issues("app/db.py", PATCH_PY,
                                        [issue(4), issue(4, "low", "second"), issue(99), issue(None)])
    assert list(inline) == [4] and len(inline[4]) == 2
    assert [i["line"] for i in loose] == [99, None]
    assert all(i["path"] == "app/db.py" for i in loose)


def test_build_comments_groups_by_line_and_adds_fingerprint():
    inline, _ = review.place_issues("app/db.py", PATCH_PY, [issue(4), issue(4, "low", "second")])
    [c] = review.build_comments("app/db.py", PATCH_PY, inline)
    assert (c["path"], c["line"], c["side"]) == ("app/db.py", 4, "RIGHT")
    assert "**[HIGH]** SQL injection" in c["body"] and "**[LOW]** second" in c["body"]
    assert gh.fp_marker(c["fp"]) in c["body"]
    assert gh.FP_RE.findall(c["body"]) == [c["fp"]]


def test_safe_defuses_mentions():
    assert "@\u200bevil" in review._safe("ping @evil now")
    assert review._safe("a@ b") == "a@ b"
    assert "@everyone" not in review.format_inline(issue(problem="hi @everyone"))


# ---------- summary ----------
def result(path="app/db.py", issues=(), error=None, summary="Adds a query."):
    return {"path": path, "summary": summary, "issues": list(issues), "error": error}


def test_summary_no_results():
    body = review.format_summary([], [("README.md", "doc")], [], 0, 0, SHA)
    assert body.startswith(gh.SUMMARY_MARKER)
    assert "No reviewable code files" in body and "`README.md` (doc)" in body


def test_summary_no_issues():
    body = review.format_summary([result()], [], [], 0, 0, SHA)
    assert "**no issues found**" in body and "### Files" in body


def test_summary_counts_and_inline_numbers():
    issues = [issue(severity="high"), issue(severity="low"), issue(severity="high")]
    body = review.format_summary([result(issues=issues)], [], [], 2, 1, SHA)
    assert "**3 issue(s)** (2 high, 1 low)" in body
    assert "Inline comments: 2 new, 1 already posted on an earlier push." in body
    assert f"Commit `{SHA[:7]}`" in body and review.MODEL in body


def test_summary_lists_errors_and_loose_findings():
    loose = [{**issue(line=99), "path": "app/db.py"}, {**issue(line=None), "path": "x.py"}]
    body = review.format_summary([result(), result("b.py", error="timeout")], [], loose, 0, 0, SHA)
    assert "`b.py`: ⚠️ could not be reviewed (timeout)" in body
    assert "### Findings not attached to a changed line" in body
    assert "`app/db.py:99`" in body and "`x.py`:" in body


def test_summary_is_capped():
    body = review.format_summary([result(summary="x" * 100000)], [], [], 0, 0, SHA)
    assert len(body) <= 60000


# ---------- full flow ----------
@pytest.fixture
def fake_gh():
    """Patch every GitHub call used by review_pr; tests tweak the returned mocks."""
    files = [pr_file(), pr_file("README.md", "modified", "@@ -1 +1 @@\n-a\n+b", 2)]
    mocks = {
        "get_pr": MagicMock(return_value={"head": {"sha": SHA}}),
        "list_pr_files": MagicMock(return_value=files),
        "get_file_content": MagicMock(return_value=CODE_PY),
        "list_bot_fingerprints": MagicMock(return_value=set()),
        "post_inline_comments": MagicMock(return_value=[]),
        "upsert_summary": MagicMock(return_value="updated"),
    }
    with patch.multiple("reviewer.github_api", **mocks):
        yield mocks


def run(**kw):
    return review.review_pr("me/repo", "7", "gh", "groq", **kw)


def test_flow_posts_inline_and_edits_summary(fake_gh):
    llm = {"summary": "Adds a query.", "issues": [issue(4), issue(99, "medium", "Outside the diff")]}
    with patch("reviewer.review.ask_llm", return_value=llm) as ask:
        body = run()
    assert ask.call_count == 1                                  # README was skipped
    # file context was fetched at the PR head commit
    fake_gh["get_file_content"].assert_called_once_with("me/repo", "app/db.py", SHA, "gh")
    # one inline comment on the diff line
    args = fake_gh["post_inline_comments"].call_args.args
    assert args[3] == SHA and [(c["path"], c["line"]) for c in args[4]] == [("app/db.py", 4)]
    # summary was upserted once; unanchored finding and skipped file are in it
    fake_gh["upsert_summary"].assert_called_once_with("me/repo", "7", "gh", body)
    assert "Outside the diff" in body and "`README.md`" in body


def test_flow_does_not_repost_known_findings(fake_gh):
    llm = {"summary": "s", "issues": [issue(4)]}
    with patch("reviewer.review.ask_llm", return_value=llm):
        run()
    first = fake_gh["post_inline_comments"].call_args.args[4]
    fake_gh["list_bot_fingerprints"].return_value = {first[0]["fp"]}     # already on the PR
    with patch("reviewer.review.ask_llm", return_value=llm):
        body = run()
    assert fake_gh["post_inline_comments"].call_args.args[4] == []
    assert "Inline comments: 0 new, 1 already posted" in body


def test_flow_moves_refused_comment_into_summary(fake_gh):
    llm = {"summary": "s", "issues": [issue(4)]}
    with patch("reviewer.review.ask_llm", return_value=llm):
        fake_gh["post_inline_comments"].side_effect = lambda r, p, t, sha, cs: cs
        body = run()
    assert "### Findings not attached to a changed line" in body
    assert "`app/db.py:4`" in body and "Inline comments: 0 new" in body


def test_flow_reviews_from_diff_when_content_unavailable(fake_gh):
    fake_gh["get_file_content"].return_value = None
    with patch("reviewer.review.ask_llm", return_value={"summary": "s", "issues": []}) as ask:
        run()
    assert "not available" in ask.call_args.args[0]


def test_flow_one_failed_file_does_not_stop_the_rest(fake_gh):
    fake_gh["list_pr_files"].return_value = [pr_file("a.py"), pr_file("b.py", changes=1)]

    def fake_llm(message, key, **kwargs):
        if "File: b.py" in message:
            raise RuntimeError("boom")
        return {"summary": "fine", "issues": []}

    with patch("reviewer.review.ask_llm", side_effect=fake_llm), \
         patch("reviewer.review.time.sleep"):
        body = run()
    assert "`b.py`: ⚠️ could not be reviewed" in body and "`a.py`: fine" in body


def test_flow_raises_and_posts_nothing_if_every_file_fails(fake_gh):
    with patch("reviewer.review.ask_llm", side_effect=RuntimeError("down")), \
         patch("reviewer.review.time.sleep"):
        with pytest.raises(RuntimeError, match="every file failed"):
            run()
    fake_gh["post_inline_comments"].assert_not_called()
    fake_gh["upsert_summary"].assert_not_called()


def test_flow_docs_only_pr_makes_no_llm_calls(fake_gh):
    fake_gh["list_pr_files"].return_value = [pr_file("README.md", "modified", "@@ -1 +1 @@\n-a\n+b")]
    with patch("reviewer.review.ask_llm") as ask:
        body = run()
    ask.assert_not_called()
    assert "No reviewable code files" in body
    fake_gh["upsert_summary"].assert_called_once()


def test_flow_dry_run_writes_nothing(fake_gh, capsys):
    with patch("reviewer.review.ask_llm", return_value={"summary": "s", "issues": [issue(4)]}):
        run(dry_run=True)
    fake_gh["post_inline_comments"].assert_not_called()
    fake_gh["upsert_summary"].assert_not_called()
    out = capsys.readouterr().out
    assert "inline app/db.py:4" in out and "Automated PR review" in out