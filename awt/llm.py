from urllib.parse import quote, urlsplit

import requests

from . import codex_cli
from .describe import parse_llm_json, system_prompt, user_prompt
from .languages import configured_languages


PROVIDERS = {
    "ollama": "Ollama (local)",
    "openrouter": "OpenRouter (API)",
    "ollama-cloud": "Ollama Cloud (API)",
    "codex": "Codex CLI (ChatGPT login)",
    "claude": "Claude (Anthropic API)",
    "openai": "OpenAI (ChatGPT models API)",
    "gemini": "Gemini (Google API)",
    "custom-openai": "Custom (OpenAI-compatible)",
}


class LLMError(Exception):
    pass


def model_label(cfg):
    llm = cfg["llm"]
    provider = llm["provider"]
    return llm.get(provider.replace("-", "_") + "_model") or ("CLI default" if provider == "codex" else "")


def _base_url(value):
    try:
        url = urlsplit(value)
        if (url.scheme in ("http", "https") and url.hostname and url.username is None
                and url.password is None and not url.query and not url.fragment):
            return value.rstrip("/")
    except ValueError:
        pass
    raise LLMError("Enter an HTTP(S) base URL without credentials, a query, or a fragment in Settings.")


def _post_json(url, body, *, headers=None, timeout=180, key=""):
    try:
        response = requests.post(url, headers=headers, json=body, timeout=timeout, allow_redirects=False)
    except requests.RequestException as e:
        raise LLMError("Could not reach the AI endpoint. Check the URL and connection.") from e
    try:
        data = response.json()
    except ValueError:
        data = None
    if not 200 <= response.status_code < 300:
        error = data.get("error") if isinstance(data, dict) else None
        if isinstance(error, dict):
            error = error.get("message")
        if isinstance(error, str) and error:
            if key:
                error = error.replace(key, "[redacted]")
            raise LLMError(f"HTTP {response.status_code}: {error[:400]}")
        raise LLMError(f"AI endpoint returned HTTP {response.status_code}.")
    if not isinstance(data, dict):
        raise LLMError("The AI endpoint did not return a JSON object.")
    return data


def _chat_openai_compat(base_url, key, model, messages, temperature, json_mode):
    headers = {"Authorization": f"Bearer {key}"} if key else None
    body = {"model": model, "messages": messages, "stream": False}
    if temperature is not None:
        body["temperature"] = temperature
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    data = _post_json(_base_url(base_url) + "/chat/completions", body, headers=headers, key=key)
    try:
        message = data["choices"][0]["message"]
        if message.get("refusal"):
            raise LLMError("The model refused to generate a reply.")
        return _text(message["content"])
    except (KeyError, IndexError, TypeError, AttributeError) as e:
        raise LLMError("The endpoint did not return an OpenAI-compatible chat reply.") from e


def _chat_ollama(base_url, model, messages, temperature, json_mode):
    body = {
        "model": model, "messages": messages, "stream": False, "think": False,
        "options": {"temperature": temperature, "num_ctx": 4096, "num_predict": 256},
    }
    if json_mode:
        body["format"] = "json"
    data = _post_json(_base_url(base_url) + "/api/chat", body, timeout=300)
    try:
        return _text(data["message"]["content"])
    except (KeyError, TypeError) as e:
        raise LLMError("Ollama did not return a chat reply.") from e


def _text(content):
    if not isinstance(content, str) or not content.strip():
        raise LLMError("The AI endpoint returned no text reply.")
    return content


def _system_and_turns(messages):
    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
    return system, [m for m in messages if m["role"] != "system"]


def _chat_claude(key, model, messages):
    system, turns = _system_and_turns(messages)
    body = {"model": model, "messages": turns, "max_tokens": 1024}
    if system:
        body["system"] = system
    data = _post_json("https://api.anthropic.com/v1/messages", body, key=key,
                      headers={"x-api-key": key, "anthropic-version": "2023-06-01"})
    if data.get("stop_reason") == "max_tokens":
        raise LLMError("Claude ran out of output tokens before finishing the reply.")
    return _text("".join(block["text"] for block in (data.get("content") or [])
                         if isinstance(block, dict) and block.get("type") == "text" and isinstance(block.get("text"), str)))


def _chat_gemini(key, model, messages, temperature, json_mode):
    system, turns = _system_and_turns(messages)
    body = {
        "contents": [{"role": "model" if m["role"] == "assistant" else "user",
                      "parts": [{"text": m["content"]}]} for m in turns],
        "generationConfig": {"temperature": temperature},
    }
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}
    if json_mode:
        body["generationConfig"]["responseMimeType"] = "application/json"
    model = quote(model.removeprefix("models/"), safe="")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    data = _post_json(url, body, headers={"x-goog-api-key": key}, key=key)
    try:
        parts = data["candidates"][0]["content"]["parts"]
    except (KeyError, IndexError, TypeError) as e:
        raise LLMError("Gemini did not return a reply. Check the model and its safety settings.") from e
    return _text("".join(part["text"] for part in parts if isinstance(part, dict)
                         and not part.get("thought") and isinstance(part.get("text"), str)))


def _chat(cfg, messages, json_mode):
    llm = cfg["llm"]
    provider = llm["provider"]
    if provider not in PROVIDERS:
        raise LLMError(f"Unknown provider: {provider}")
    prefix = provider.replace("-", "_")
    model = (llm.get(prefix + "_model") or "").strip()
    if provider == "codex":
        return codex_cli.chat(messages, model)
    if not model:
        raise LLMError(f"Enter a model ID for {PROVIDERS[provider]} in Settings.")
    key = (llm.get(prefix + "_api_key") or "").strip()
    if provider in ("claude", "openai", "gemini") and not key:
        raise LLMError(f"Enter an API key for {PROVIDERS[provider]} in Settings.")
    temperature = float(llm.get("temperature", 0.3))
    if provider == "ollama":
        return _chat_ollama(llm["ollama_url"], model, messages, temperature, json_mode)
    if provider == "claude":
        return _chat_claude(key, model, messages)
    if provider == "gemini":
        return _chat_gemini(key, model, messages, temperature, json_mode)
    if provider == "openai":
        # Some OpenAI reasoning models reject an explicit temperature.
        return _chat_openai_compat("https://api.openai.com/v1", key, model, messages, None, json_mode)
    if provider == "custom-openai":
        # The card prompt already requests JSON; not every compatible server accepts response_format.
        return _chat_openai_compat(llm.get("custom_openai_base_url", ""), key, model, messages, None, False)
    return _chat_openai_compat(llm[prefix + "_base_url"], key, model, messages, temperature, json_mode)


def describe_word(word, cfg):
    source, target = configured_languages(cfg["llm"])
    messages = [
        {"role": "system", "content": system_prompt(source, target)},
        {"role": "user", "content": user_prompt(word)},
    ]
    content = _chat(cfg, messages, json_mode=True)
    return parse_llm_json(content)


def test_llm(cfg):
    messages = [{"role": "user", "content": "Reply with the single word: ok"}]
    content = _chat(cfg, messages, json_mode=False)
    return content.strip()[:200]
