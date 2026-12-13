import json

import pytest

from reviewer.review import parse_json


def test_plain_json():
    assert parse_json('{"summary": "ok", "issues": []}') == {"summary": "ok", "issues": []}


def test_fenced_json_block():
    text = '```json\n{"summary": "ok", "issues": []}\n```'
    assert parse_json(text)["summary"] == "ok"


def test_fence_without_language_tag():
    assert parse_json('```\n{"a": 1}\n```') == {"a": 1}


def test_text_before_and_after_json():
    assert parse_json('Sure! Here you go: {"a": 1} Hope that helps.') == {"a": 1}


def test_nested_objects_survive():
    text = '{"issues": [{"severity": "high", "file": "a.py"}]}'
    assert parse_json(text)["issues"][0]["file"] == "a.py"


def test_surrounding_whitespace():
    assert parse_json('\n\n  {"a": 1}  \n') == {"a": 1}


def test_no_braces_raises_value_error():
    with pytest.raises(ValueError, match="No JSON"):
        parse_json("I found no problems.")


def test_empty_string_raises():
    with pytest.raises(ValueError):
        parse_json("")


def test_truncated_json_raises():
    with pytest.raises(ValueError):
        parse_json('{"summary": "cut off", "issues": [')


def test_invalid_json_raises_decode_error():
    with pytest.raises(json.JSONDecodeError):
        parse_json('{"summary": }')