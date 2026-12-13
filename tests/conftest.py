from unittest.mock import MagicMock

import pytest
import requests


def make_response(status=200, json_data=None, text=""):
    """Build a fake requests.Response that behaves like the real one."""
    resp = MagicMock()
    resp.status_code = status
    resp.text = text
    resp.json.return_value = json_data
    if status >= 400:
        resp.raise_for_status.side_effect = requests.HTTPError(f"{status} error")
    else:
        resp.raise_for_status.return_value = None
    return resp


def llm_response(content):
    """Fake Groq chat-completion response carrying `content` as the model reply."""
    return make_response(200, {"choices": [{"message": {"content": content}}]})


@pytest.fixture
def mk():
    """Expose the helpers to tests as a fixture."""
    class Helpers:
        response = staticmethod(make_response)
        llm = staticmethod(llm_response)
    return Helpers