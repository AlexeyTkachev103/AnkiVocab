import json

import pytest

from awt import llm
from awt.languages import configured_languages


@pytest.mark.parametrize("provider", ["ollama", "openrouter", "ollama-cloud"])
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


def test_configured_languages_default_for_missing_or_invalid_codes():
    assert configured_languages({}) == ("en", "ru")
    assert configured_languages({"source_language": "ja", "target_language": []}) == ("ja", "ru")
