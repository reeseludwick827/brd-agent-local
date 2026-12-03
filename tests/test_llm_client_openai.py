"""Unit tests for OpenAI provider wiring in LLMClient.

All tests mock the OpenAI SDK — no network calls, no API key required.
"""

import sys
import os
import types
from pathlib import Path
from unittest.mock import MagicMock, patch, call

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from utils.config_loader import VALID_VALUES, get_api_key
from utils.llm_client import LLMClient


def make_stub_config(provider="openai", model="gpt-4o"):
    cfg = types.SimpleNamespace()
    cfg.llm_provider = provider
    cfg.llm_model = model
    cfg.llm_proxy_url = "http://127.0.0.1:3100/v1"
    return cfg


def make_mock_completion(text="hello", total_tokens=42):
    choice = MagicMock()
    choice.message.content = text
    usage = MagicMock()
    usage.total_tokens = total_tokens
    response = MagicMock()
    response.choices = [choice]
    response.usage = usage
    return response


def test_valid_values_includes_openai():
    assert "openai" in VALID_VALUES["llm_provider"]


def test_get_api_key_openai_reads_env(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-abc123")
    assert get_api_key("openai") == "sk-test-abc123"


def test_get_api_key_openai_missing_raises(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(EnvironmentError) as exc:
        get_api_key("openai")
    assert "OPENAI_API_KEY" in str(exc.value)


def test_init_openai_provider_builds_openai_client(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-xyz")
    with patch("openai.OpenAI") as mock_openai_cls:
        client = LLMClient(make_stub_config(provider="openai"))
        mock_openai_cls.assert_called_once()
        args, kwargs = mock_openai_cls.call_args
        assert kwargs.get("api_key") == "sk-test-xyz"
        # No custom base_url (uses SDK default) and no Copilot default_headers.
        assert "base_url" not in kwargs
        assert "default_headers" not in kwargs
        assert client.provider == "openai"
        assert client.model == "gpt-4o"


def test_call_routes_to_openai(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-xyz")
    with patch("openai.OpenAI") as mock_openai_cls:
        instance = MagicMock()
        instance.chat.completions.create.return_value = make_mock_completion(
            text="howdy", total_tokens=17
        )
        mock_openai_cls.return_value = instance

        client = LLMClient(make_stub_config(provider="openai"))
        result = client.call(system_prompt="sys", user_prompt="usr", max_tokens=100)

        assert result == "howdy"
        assert client.total_tokens_used == 17
        instance.chat.completions.create.assert_called_once()
        _, kwargs = instance.chat.completions.create.call_args
        assert kwargs["model"] == "gpt-4o"
        assert kwargs["messages"] == [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "usr"},
        ]


def test_call_structured_parses_json(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-xyz")
    with patch("openai.OpenAI") as mock_openai_cls:
        instance = MagicMock()
        instance.chat.completions.create.return_value = make_mock_completion(
            text='{"ok": true, "n": 3}'
        )
        mock_openai_cls.return_value = instance

        client = LLMClient(make_stub_config(provider="openai"))
        result = client.call_structured(system_prompt="sys", user_prompt="usr")
        assert result == {"ok": True, "n": 3}


def test_call_structured_strips_markdown_fences(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-xyz")
    with patch("openai.OpenAI") as mock_openai_cls:
        instance = MagicMock()
        instance.chat.completions.create.return_value = make_mock_completion(
            text='```json\n{"wrapped": true}\n```'
        )
        mock_openai_cls.return_value = instance

        client = LLMClient(make_stub_config(provider="openai"))
        result = client.call_structured(system_prompt="sys", user_prompt="usr")
        assert result == {"wrapped": True}


def test_call_retries_then_succeeds(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-xyz")
    with patch("openai.OpenAI") as mock_openai_cls, patch("time.sleep") as mock_sleep:
        instance = MagicMock()
        instance.chat.completions.create.side_effect = [
            RuntimeError("transient"),
            make_mock_completion(text="recovered", total_tokens=5),
        ]
        mock_openai_cls.return_value = instance

        client = LLMClient(make_stub_config(provider="openai"))
        result = client.call(system_prompt="sys", user_prompt="usr")

        assert result == "recovered"
        assert instance.chat.completions.create.call_count == 2
        assert mock_sleep.called


def test_call_exhausts_retries_raises_runtime_error(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-xyz")
    with patch("openai.OpenAI") as mock_openai_cls, patch("time.sleep"):
        instance = MagicMock()
        instance.chat.completions.create.side_effect = RuntimeError("boom")
        mock_openai_cls.return_value = instance

        client = LLMClient(make_stub_config(provider="openai"))
        with pytest.raises(RuntimeError) as exc:
            client.call(system_prompt="sys", user_prompt="usr")
        assert "LLM call failed" in str(exc.value)
        assert instance.chat.completions.create.call_count == LLMClient.MAX_RETRIES
