from unittest.mock import MagicMock, patch

import pytest

from app.agents.llm import GeminiLLM, OllamaLLM, get_llm
from app.core.config import get_settings
from app.core.errors import ModelError
from app.schemas.agents import Answer, RouteDecision


def _reply(content):
    return MagicMock(content=content)


def test_gemini_llm_uses_chat_google_generative_ai():
    captured = {}

    def fake_cls(**kwargs):
        captured.update(kwargs)
        instance = MagicMock()
        instance.invoke.return_value = _reply(
            '```json\n{"intent": "tool_answer", '
            '"tools": [{"tool": "filesystem.list_files", "arguments": {}}]}\n```'
        )
        return instance

    llm = GeminiLLM(api_key="test-gemini-key", model="gemini-2.5-flash")
    with patch("app.agents.llm.ChatGoogleGenerativeAI", side_effect=fake_cls):
        decision = llm.complete("system", "folder structure", RouteDecision)

    assert decision.intent == "tool_answer"
    assert decision.tools[0].tool == "filesystem.list_files"
    assert captured["model"] == "gemini-2.5-flash"
    assert captured["google_api_key"] == "test-gemini-key"
    assert captured["response_mime_type"] == "application/json"


def test_gemini_llm_retries_invalid_json_and_handles_block_list():
    instance = MagicMock()
    instance.invoke.side_effect = [
        _reply("not valid json"),
        _reply([{"type": "text", "text": '{"answer": "Hello!", "citations": []}'}]),
    ]

    llm = GeminiLLM(api_key="test-key", model="gemini-2.5-flash")
    with patch("app.agents.llm.ChatGoogleGenerativeAI", return_value=instance):
        reply = llm.complete("sys", "hi", Answer)

    assert reply.answer == "Hello!"
    assert instance.invoke.call_count == 2


def test_gemini_llm_errors_do_not_leak_api_key():
    instance = MagicMock()
    instance.invoke.side_effect = RuntimeError("403 API_KEY_INVALID AIzaSuperSecretKey")

    llm = GeminiLLM(api_key="AIzaSuperSecretKey", model="gemini-2.5-flash")
    with patch("app.agents.llm.ChatGoogleGenerativeAI", return_value=instance):
        with pytest.raises(ModelError) as exc:
            llm.complete("sys", "hi", Answer)
    assert "AIzaSuperSecretKey" not in exc.value.message
    assert "rejected" in exc.value.message.lower()


def test_provider_selection(monkeypatch):
    settings = get_settings()
    get_llm.cache_clear()
    try:
        monkeypatch.setattr(settings, "llm_provider", "auto")
        monkeypatch.setattr(settings, "gemini_api_key", None)
        assert settings.using_gemini is False
        assert settings.active_chat_model == settings.ollama_chat_model
        assert isinstance(get_llm(), OllamaLLM)

        get_llm.cache_clear()
        monkeypatch.setattr(settings, "gemini_api_key", "test-key")
        assert settings.using_gemini is True
        assert settings.active_chat_model == settings.gemini_chat_model
        assert isinstance(get_llm(), GeminiLLM)

        get_llm.cache_clear()
        monkeypatch.setattr(settings, "llm_provider", "ollama")
        assert settings.using_gemini is False
        assert isinstance(get_llm(), OllamaLLM)
    finally:
        get_llm.cache_clear()
