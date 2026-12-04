import json

import pytest

from awt import llm
from awt.config import DEFAULT_CONFIG
from awt.languages import configured_languages


@pytest.mark.parametrize("provider", llm.PROVIDERS)
def test_describe_word_prompts_in_the_selected_languages(monkeypatch, provider):
    fields = {
        "definition": "意思を伝えるためのことば。",
        "importance": 8,
        "translation": "lengua; idioma",
        "formed_from": "出典は不明。",
        "sentence": "日本語は美しい言語です。",
    }

    def chat(cfg, messages, json_mode):
        assert cfg["llm"]["provider"] == provider
        assert json_mode is True
        prompt = messages[0]["content"]
        assert 'definition written in Japanese' in prompt
        assert 'breakdown written in Japanese' in prompt
        assert 'sentence written in Japanese' in prompt
        assert 'equivalents written in Spanish' in prompt
        assert 'Russian' not in prompt
        assert '言語' in messages[1]["content"]
        return json.dumps(fields, ensure_ascii=False)

    monkeypatch.setattr(llm, "_chat", chat)
    cfg = {"llm": {"provider": provider, "source_language": "ja", "target_language": "es"}}
    assert llm.describe_word("言語", cfg) == fields


class Response:
    def __init__(self, value, status=200):
        self.value = value
        self.status_code = status

    def json(self):
        return self.value


CARD = {"definition": "意味", "importance": 8, "translation": "idioma", "formed_from": "語根", "sentence": "日本語を話す。"}


@pytest.mark.parametrize("provider, endpoint, key_header", [
    ("claude", "https://api.anthropic.com/v1/messages", "x-api-key"),
    ("openai", "https://api.openai.com/v1/chat/completions", "Authorization"),
    ("gemini", "https://generativelanguage.googleapis.com/v1beta/models/demo-model:generateContent", "x-goog-api-key"),
    ("custom-openai", "http://127.0.0.1:1234/v1/chat/completions", None),
])
def test_new_api_providers_generate_cards_and_test_connections(monkeypatch, provider, endpoint, key_header):
    prefix = provider.replace("-", "_")
    cfg = {"llm": {**DEFAULT_CONFIG["llm"], "provider": provider,
                   prefix + "_api_key": "fake-key" if key_header else "", prefix + "_model": "demo-model",
                   "source_language": "ja", "target_language": "es", "custom_openai_base_url": "http://127.0.0.1:1234/v1/"}}
    card_reply = json.dumps(CARD, ensure_ascii=False)
    calls = []

    def post(url, *, headers, json, timeout, allow_redirects):
        assert url == endpoint and timeout > 0 and not allow_redirects
        if key_header:
            assert headers[key_header] == ("Bearer fake-key" if key_header == "Authorization" else "fake-key")
        else:
            assert not headers
        calls.append(json)
        content = card_reply if len(calls) == 1 else "ok"
        if provider == "claude":
            assert headers["anthropic-version"] == "2023-06-01"
            return Response({"content": [{"type": "thinking"}, {"type": "text", "text": content}]})
        if provider == "gemini":
            return Response({"candidates": [{"content": {"parts": [{"thought": True, "text": "ignore"}, {"text": content}]}}]})
        return Response({"choices": [{"message": {"content": content}}]})

    monkeypatch.setattr(llm.requests, "post", post)
    assert llm.describe_word("言語", cfg) == CARD
    assert llm.test_llm(cfg) == "ok"
    card, probe = calls
    assert "言語" in json.dumps(card, ensure_ascii=False)
    assert "Spanish" in json.dumps(card, ensure_ascii=False)
    assert "single word: ok" in json.dumps(probe)
    if provider == "claude":
        assert "written in Japanese" in card["system"] and "system" not in probe
        assert all(m["role"] != "system" for m in card["messages"])
    elif provider == "gemini":
        assert "written in Japanese" in card["systemInstruction"]["parts"][0]["text"]
        assert card["generationConfig"]["responseMimeType"] == "application/json"
        assert "responseMimeType" not in probe["generationConfig"]
    elif provider == "openai":
        assert card["response_format"] == {"type": "json_object"}
        assert "response_format" not in probe and "temperature" not in card
    else:
        assert "response_format" not in card and "response_format" not in probe


def test_api_errors_do_not_expose_keys(monkeypatch):
    cfg = {"llm": {**DEFAULT_CONFIG["llm"], "provider": "claude", "claude_model": "demo", "claude_api_key": "example-test-key"}}
    monkeypatch.setattr(llm.requests, "post", lambda *a, **kw: Response({"error": {"message": "Rejected example-test-key"}}, 401))
    with pytest.raises(llm.LLMError, match=r"HTTP 401: Rejected \[redacted\]"):
        llm.test_llm(cfg)


def test_new_api_requires_credentials_before_request(monkeypatch):
    monkeypatch.setattr(llm.requests, "post", lambda *a, **kw: pytest.fail("must not make a request"))
    cfg = {"llm": {**DEFAULT_CONFIG["llm"], "provider": "gemini"}}
    with pytest.raises(llm.LLMError, match="model ID"):
        llm.test_llm(cfg)
    cfg["llm"]["gemini_model"] = "demo"
    with pytest.raises(llm.LLMError, match="API key"):
        llm.test_llm(cfg)


def test_configured_languages_default_for_missing_or_invalid_codes():
    assert configured_languages({}) == ("en", "ru")
    assert configured_languages({"source_language": "ja", "target_language": []}) == ("ja", "ru")
