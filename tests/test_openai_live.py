"""Live smoke tests against the real OpenAI API.

Skipped automatically when OPENAI_API_KEY is not set.
Run explicitly with:  pytest tests/test_openai_live.py -v -m live
"""

import os
import sys
import types
from pathlib import Path

import pytest
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

load_dotenv()

from utils.llm_client import LLMClient

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        not os.getenv("OPENAI_API_KEY"),
        reason="live test requires OPENAI_API_KEY in environment",
    ),
]


def make_live_config(model="gpt-4o"):
    cfg = types.SimpleNamespace()
    cfg.llm_provider = "openai"
    cfg.llm_model = model
    cfg.llm_proxy_url = ""
    return cfg


def test_live_test_connection_returns_true():
    client = LLMClient(make_live_config())
    assert client.test_connection() is True
    assert client.total_tokens_used > 0


def test_live_call_structured_returns_dict():
    client = LLMClient(make_live_config())
    result = client.call_structured(
        system_prompt="You answer with a single JSON object.",
        user_prompt='Return exactly this JSON and nothing else: {"status": "ok"}',
        max_tokens=50,
    )
    assert isinstance(result, dict)
    assert result.get("status") == "ok"
