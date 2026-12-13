"""GitHub and Groq HTTP calls are mocked; no network is used."""
from unittest.mock import patch

import pytest
import requests

from reviewer import review

REPO, PR, TOKEN, KEY = "me/repo", "7", "gh-token", "groq-key"
GOOD = '{"summary": "ok", "issues": []}'


# ---------- get_diff ----------
def test_get_diff_returns_text_and_sends_diff_header(mk):
    with patch("reviewer.review.requests.get",
               return_value=mk.response(200, text="DIFF")) as get:
        assert review.get_diff(REPO, PR, TOKEN) == "DIFF"
    args, kwargs = get.call_args
    assert args[0] == f"{review.GITHUB_API}/repos/{REPO}/pulls/{PR}"
    assert kwargs["headers"]["Authorization"] == f"Bearer {TOKEN}"
    assert kwargs["headers"]["Accept"] == "application/vnd.github.v3.diff"


def test_get_diff_raises_on_http_error(mk):
    with patch("reviewer.review.requests.get", return_value=mk.response(404)):
        with pytest.raises(requests.HTTPError):
            review.get_diff(REPO, PR, TOKEN)


# ---------- post_comment ----------
def test_post_comment_sends_body_to_issue_comments_endpoint(mk):
    with patch("reviewer.review.requests.post", return_value=mk.response(201)) as post:
        review.post_comment(REPO, PR, TOKEN, "hello")
    args, kwargs = post.call_args
    assert args[0] == f"{review.GITHUB_API}/repos/{REPO}/issues/{PR}/comments"
    assert kwargs["json"] == {"body": "hello"}
    assert kwargs["headers"]["Authorization"] == f"Bearer {TOKEN}"


def test_post_comment_raises_on_http_error(mk):
    with patch("reviewer.review.requests.post", return_value=mk.response(403)):
        with pytest.raises(requests.HTTPError):
            review.post_comment(REPO, PR, TOKEN, "hello")


# ---------- ask_llm ----------
def test_ask_llm_success_first_try(mk):
    with patch("reviewer.review.requests.post", return_value=mk.llm(GOOD)) as post:
        assert review.ask_llm("diff", KEY) == {"summary": "ok", "issues": []}
    assert post.call_count == 1
    sent = post.call_args.kwargs["json"]
    assert sent["reasoning_effort"] == "low"
    assert sent["model"] == review.MODEL
    assert sent["messages"][0]["role"] == "system"
    assert post.call_args.kwargs["headers"]["Authorization"] == f"Bearer {KEY}"


def test_ask_llm_retries_without_reasoning_effort(mk):
    responses = [mk.response(400, text="bad param"), mk.llm(GOOD)]
    with patch("reviewer.review.requests.post", side_effect=responses) as post:
        assert review.ask_llm("diff", KEY)["summary"] == "ok"
    assert post.call_count == 2
    assert "reasoning_effort" in post.call_args_list[0].kwargs["json"]
    assert "reasoning_effort" not in post.call_args_list[1].kwargs["json"]


def test_ask_llm_raises_when_both_attempts_fail(mk):
    responses = [mk.response(500, text="x"), mk.response(500, text="x")]
    with patch("reviewer.review.requests.post", side_effect=responses):
        with pytest.raises(requests.HTTPError):
            review.ask_llm("diff", KEY)


def test_ask_llm_truncates_long_diff(mk):
    long_diff = "x" * (review.MAX_DIFF_CHARS + 5000)
    with patch("reviewer.review.requests.post", return_value=mk.llm(GOOD)) as post:
        review.ask_llm(long_diff, KEY)
    user_msg = post.call_args.kwargs["json"]["messages"][1]["content"]
    assert len(user_msg) == review.MAX_DIFF_CHARS


def test_ask_llm_parses_fenced_model_output(mk):
    with patch("reviewer.review.requests.post",
               return_value=mk.llm("```json\n" + GOOD + "\n```")):
        assert review.ask_llm("diff", KEY)["issues"] == []


def test_ask_llm_bad_model_output_raises(mk):
    with patch("reviewer.review.requests.post", return_value=mk.llm("no json")):
        with pytest.raises(ValueError):
            review.ask_llm("diff", KEY)


# ---------- main ----------
def test_main_end_to_end_with_mocks(monkeypatch):
    for k, v in {"GITHUB_TOKEN": TOKEN, "GROQ_API_KEY": KEY,
                 "REPO": REPO, "PR_NUMBER": PR}.items():
        monkeypatch.setenv(k, v)
    result = {"summary": "s", "issues": []}
    with patch("reviewer.review.get_diff", return_value="DIFF") as gd, \
         patch("reviewer.review.ask_llm", return_value=result) as ask, \
         patch("reviewer.review.post_comment") as pc:
        review.main()
    gd.assert_called_once_with(REPO, PR, TOKEN)
    ask.assert_called_once_with("DIFF", KEY)
    pc.assert_called_once_with(REPO, PR, TOKEN, review.format_comment(result))


def test_main_missing_env_var_raises(monkeypatch):
    for k in ("GITHUB_TOKEN", "GROQ_API_KEY", "REPO", "PR_NUMBER"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(KeyError):
        review.main()