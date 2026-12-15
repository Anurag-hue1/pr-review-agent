"""Groq call (mocked). GitHub calls are tested in test_github_api.py."""
from unittest.mock import patch

import pytest
import requests

from reviewer import review

KEY = "groq-key"
GOOD = '{"summary": "ok", "issues": []}'


def test_ask_llm_success_first_try(mk):
    with patch("reviewer.review.requests.post", return_value=mk.llm(GOOD)) as post:
        assert review.ask_llm("diff", KEY) == {"summary": "ok", "issues": []}
    assert post.call_count == 1
    sent = post.call_args.kwargs["json"]
    assert sent["reasoning_effort"] == "low"
    assert sent["model"] == review.MODEL
    assert sent["messages"][0]["role"] == "system"
    assert sent["messages"][0]["content"] == review.PROMPT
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


def test_ask_llm_custom_prompt_and_limit(mk):
    with patch("reviewer.review.requests.post", return_value=mk.llm(GOOD)) as post:
        review.ask_llm("y" * 100, KEY, prompt="P", max_chars=10)
    msgs = post.call_args.kwargs["json"]["messages"]
    assert msgs[0]["content"] == "P"
    assert msgs[1]["content"] == "y" * 10


def test_ask_llm_parses_fenced_model_output(mk):
    with patch("reviewer.review.requests.post",
               return_value=mk.llm("```json\n" + GOOD + "\n```")):
        assert review.ask_llm("diff", KEY)["issues"] == []


def test_ask_llm_bad_model_output_raises(mk):
    with patch("reviewer.review.requests.post", return_value=mk.llm("no json")):
        with pytest.raises(ValueError):
            review.ask_llm("diff", KEY)


def test_main_missing_env_var_raises(monkeypatch):
    for k in ("GITHUB_TOKEN", "GROQ_API_KEY", "REPO", "PR_NUMBER"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(KeyError):
        review.main()


def test_main_passes_env_to_review_pr(monkeypatch):
    for k, v in {"GITHUB_TOKEN": "t", "GROQ_API_KEY": "k", "REPO": "me/r", "PR_NUMBER": "7",
                 "DRY_RUN": "1"}.items():
        monkeypatch.setenv(k, v)
    with patch("reviewer.review.review_pr") as rp:
        review.main()
    rp.assert_called_once_with("me/r", "7", "t", "k", dry_run=True)