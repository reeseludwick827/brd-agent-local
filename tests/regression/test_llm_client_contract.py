"""Regression: freeze the LLMClient public API shape.

RAG work will introduce embedding calls; that's a new API, not a change to .call/.call_structured.
If the RAG work accidentally touches LLMClient routing or response handling, catch it here.
"""

import types
import pytest
from unittest.mock import MagicMock, patch

from utils.llm_client import LLMClient


pytestmark = pytest.mark.regression


def _cfg(provider="openai", model="gpt-4o"):
    cfg = types.SimpleNamespace()
    cfg.llm_provider = provider
    cfg.llm_model = model
    cfg.llm_proxy_url = "http://127.0.0.1:3100/v1"
    return cfg


def _mock_completion(text="ok", total_tokens=10):
    choice = MagicMock()
    choice.message.content = text
    usage = MagicMock()
    usage.total_tokens = total_tokens
    response = MagicMock()
    response.choices = [choice]
    response.usage = usage
    return response


def test_call_signature_returns_string(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    with patch("openai.OpenAI") as mock_cls:
        instance = MagicMock()
        instance.chat.completions.create.return_value = _mock_completion("hello world")
        mock_cls.return_value = instance

        client = LLMClient(_cfg())
        result = client.call("sys", "usr", max_tokens=100, temperature=0.3)

    assert isinstance(result, str)
    assert result == "hello world"


def test_call_structured_returns_dict(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    with patch("openai.OpenAI") as mock_cls:
        instance = MagicMock()
        instance.chat.completions.create.return_value = _mock_completion('{"a": 1}')
        mock_cls.return_value = instance

        client = LLMClient(_cfg())
        result = client.call_structured("sys", "usr")

    assert isinstance(result, dict)
    assert result == {"a": 1}


def test_call_structured_rejects_bad_json(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    with patch("openai.OpenAI") as mock_cls:
        instance = MagicMock()
        instance.chat.completions.create.return_value = _mock_completion("not json")
        mock_cls.return_value = instance

        client = LLMClient(_cfg())
        with pytest.raises(ValueError):
            client.call_structured("sys", "usr")


def test_token_accumulator_preserved(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    with patch("openai.OpenAI") as mock_cls:
        instance = MagicMock()
        instance.chat.completions.create.return_value = _mock_completion(total_tokens=25)
        mock_cls.return_value = instance

        client = LLMClient(_cfg())
        client.call("sys", "usr")
        client.call("sys", "usr")
    assert client.total_tokens_used == 50
