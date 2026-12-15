"""GitHub REST calls with requests mocked; no network."""
from unittest.mock import patch

import pytest
import requests

from reviewer import github_api as gh

REPO, PR, TOKEN, SHA = "me/repo", "7", "gh-token", "a" * 40
BOT = {"type": "Bot"}
HUMAN = {"type": "User"}


def comment(id_, body, user=BOT):
    return {"id": id_, "body": body, "user": user}


# ---------- reading ----------
def test_get_pr(mk):
    with patch("reviewer.github_api.requests.get",
               return_value=mk.response(200, {"head": {"sha": SHA}})) as get:
        assert gh.get_pr(REPO, PR, TOKEN)["head"]["sha"] == SHA
    assert get.call_args.args[0] == f"{gh.API}/repos/{REPO}/pulls/{PR}"
    assert get.call_args.kwargs["headers"]["Authorization"] == f"Bearer {TOKEN}"


def test_get_pr_raises_on_http_error(mk):
    with patch("reviewer.github_api.requests.get", return_value=mk.response(404)):
        with pytest.raises(requests.HTTPError):
            gh.get_pr(REPO, PR, TOKEN)


def test_list_pr_files_paginates_until_short_page(mk):
    page1 = [{"filename": f"f{i}.py"} for i in range(gh.PER_PAGE)]
    page2 = [{"filename": "last.py"}]
    with patch("reviewer.github_api.requests.get",
               side_effect=[mk.response(200, page1), mk.response(200, page2)]) as get:
        files = gh.list_pr_files(REPO, PR, TOKEN)
    assert len(files) == gh.PER_PAGE + 1
    assert get.call_count == 2
    assert get.call_args_list[1].kwargs["params"]["page"] == 2


def test_list_pr_files_stops_at_max_pages(mk):
    full = [{"filename": "x"}] * gh.PER_PAGE
    with patch("reviewer.github_api.requests.get", return_value=mk.response(200, full)) as get:
        gh.list_pr_files(REPO, PR, TOKEN)
    assert get.call_count == gh.MAX_PAGES


def test_get_file_content_asks_for_raw_at_ref(mk):
    with patch("reviewer.github_api.requests.get",
               return_value=mk.response(200, text="print(1)\n")) as get:
        assert gh.get_file_content(REPO, "app/my file.py", SHA, TOKEN) == "print(1)\n"
    assert get.call_args.args[0] == f"{gh.API}/repos/{REPO}/contents/app/my%20file.py"
    assert get.call_args.kwargs["headers"]["Accept"] == "application/vnd.github.raw"
    assert get.call_args.kwargs["params"] == {"ref": SHA}


def test_get_file_content_returns_none_on_error(mk):
    with patch("reviewer.github_api.requests.get", return_value=mk.response(404)):
        assert gh.get_file_content(REPO, "x.py", SHA, TOKEN) is None
    with patch("reviewer.github_api.requests.get", side_effect=requests.ConnectionError()):
        assert gh.get_file_content(REPO, "x.py", SHA, TOKEN) is None


def test_find_summary_comment_only_matches_bot_with_marker(mk):
    comments = [
        comment(1, "hello"),
        comment(2, gh.SUMMARY_MARKER + " fake", user=HUMAN),   # a person copying the marker
        comment(3, gh.SUMMARY_MARKER + " real"),
    ]
    with patch("reviewer.github_api.requests.get", return_value=mk.response(200, comments)):
        assert gh.find_summary_comment(REPO, PR, TOKEN)["id"] == 3


def test_find_summary_comment_none(mk):
    with patch("reviewer.github_api.requests.get", return_value=mk.response(200, [comment(1, "hi")])):
        assert gh.find_summary_comment(REPO, PR, TOKEN) is None


def test_list_bot_fingerprints_ignores_humans(mk):
    comments = [
        comment(1, "x\n" + gh.fp_marker("aaaaaaaaaaaa")),
        comment(2, gh.fp_marker("bbbbbbbbbbbb"), user=HUMAN),
        comment(3, "no marker"),
        {"id": 4, "body": None, "user": None},
    ]
    with patch("reviewer.github_api.requests.get", return_value=mk.response(200, comments)):
        assert gh.list_bot_fingerprints(REPO, PR, TOKEN) == {"aaaaaaaaaaaa"}


# ---------- writing ----------
def test_upsert_creates_when_no_existing(mk):
    with patch("reviewer.github_api.find_summary_comment", return_value=None), \
         patch("reviewer.github_api.requests.post", return_value=mk.response(201)) as post, \
         patch("reviewer.github_api.requests.patch") as patch_:
        assert gh.upsert_summary(REPO, PR, TOKEN, "body") == "created"
    assert post.call_args.args[0] == f"{gh.API}/repos/{REPO}/issues/{PR}/comments"
    assert post.call_args.kwargs["json"] == {"body": "body"}
    patch_.assert_not_called()


def test_upsert_edits_existing_instead_of_posting_new(mk):
    with patch("reviewer.github_api.find_summary_comment", return_value={"id": 99}), \
         patch("reviewer.github_api.requests.patch", return_value=mk.response(200)) as patch_, \
         patch("reviewer.github_api.requests.post") as post:
        assert gh.upsert_summary(REPO, PR, TOKEN, "new body") == "updated"
    assert patch_.call_args.args[0] == f"{gh.API}/repos/{REPO}/issues/comments/99"
    assert patch_.call_args.kwargs["json"] == {"body": "new body"}
    post.assert_not_called()


def test_upsert_raises_on_http_error(mk):
    with patch("reviewer.github_api.find_summary_comment", return_value=None), \
         patch("reviewer.github_api.requests.post", return_value=mk.response(403)):
        with pytest.raises(requests.HTTPError):
            gh.upsert_summary(REPO, PR, TOKEN, "b")


def make_comment(path="a.py", line=3):
    return {"path": path, "line": line, "side": "RIGHT", "body": "b", "fp": "f" * 12, "issues": []}


def test_post_inline_nothing_to_post_makes_no_call():
    with patch("reviewer.github_api.requests.post") as post:
        assert gh.post_inline_comments(REPO, PR, TOKEN, SHA, []) == []
    post.assert_not_called()


def test_post_inline_sends_one_review_with_clean_payload(mk):
    with patch("reviewer.github_api.requests.post", return_value=mk.response(200)) as post:
        assert gh.post_inline_comments(REPO, PR, TOKEN, SHA, [make_comment(), make_comment("b.py", 9)]) == []
    assert post.call_count == 1
    assert post.call_args.args[0] == f"{gh.API}/repos/{REPO}/pulls/{PR}/reviews"
    sent = post.call_args.kwargs["json"]
    assert sent["commit_id"] == SHA and sent["event"] == "COMMENT" and sent["body"]
    assert sent["comments"][0] == {"path": "a.py", "line": 3, "side": "RIGHT", "body": "b"}


def test_post_inline_falls_back_to_single_comments_on_422(mk):
    good, bad = make_comment("a.py", 3), make_comment("b.py", 99)
    responses = [mk.response(422), mk.response(201), mk.response(422)]
    with patch("reviewer.github_api.requests.post", side_effect=responses) as post:
        failed = gh.post_inline_comments(REPO, PR, TOKEN, SHA, [good, bad])
    assert failed == [bad]
    single = post.call_args_list[1]
    assert single.args[0] == f"{gh.API}/repos/{REPO}/pulls/{PR}/comments"
    assert single.kwargs["json"]["commit_id"] == SHA
    assert "fp" not in single.kwargs["json"]


def test_post_inline_other_errors_raise(mk):
    with patch("reviewer.github_api.requests.post", return_value=mk.response(403)):
        with pytest.raises(requests.HTTPError):
            gh.post_inline_comments(REPO, PR, TOKEN, SHA, [make_comment()])