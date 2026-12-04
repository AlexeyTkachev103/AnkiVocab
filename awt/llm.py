import requests

from .describe import parse_llm_json, system_prompt, user_prompt
from .languages import configured_languages


class LLMError(Exception):
    pass


def _chat_openai_compat(base_url, api_key, model, messages, temperature, json_mode):
    url = base_url.rstrip("/") + "/chat/completions"
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    body = {"model": model, "messages": messages, "temperature": temperature, "stream": False}
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    r = requests.post(url, headers=headers, json=body, timeout=180)
    if r.status_code >= 400:
        raise LLMError(f"HTTP {r.status_code}: {r.text[:400]}")
    data = r.json()
    try:
        return data["choices"][0]["message"]["content"]
    except Exception:
        raise LLMError(f"unexpected response: {str(data)[:400]}")


def _chat_ollama(base_url, model, messages, temperature, json_mode):
    url = base_url.rstrip("/") + "/api/chat"
    body = {
        "model": model,
        "messages": messages,
        "stream": False,
        "think": False,  # disable qwen3 reasoning traces for fast, direct answers
        "options": {"temperature": temperature, "num_ctx": 4096, "num_predict": 256},
    }
    if json_mode:
        body["format"] = "json"
    r = requests.post(url, json=body, timeout=300)
    if r.status_code >= 400:
        raise LLMError(f"HTTP {r.status_code}: {r.text[:400]}")
    data = r.json()
    try:
        return data["message"]["content"]
    except Exception:
        raise LLMError(f"unexpected ollama response: {str(data)[:400]}")


def _provider_params(cfg):
    p = cfg["llm"]["provider"]
    if p == "ollama":
        return ("ollama", cfg["llm"].get("ollama_url", "http://127.0.0.1:11434"),
                None, cfg["llm"].get("ollama_model", "qwen3:8b"))
    if p == "openrouter":
        return ("openai", cfg["llm"].get("openrouter_base_url", "https://openrouter.ai/api/v1"),
                cfg["llm"].get("openrouter_api_key", ""), cfg["llm"].get("openrouter_model", ""))
    if p == "ollama-cloud":
        return ("openai", cfg["llm"].get("ollama_cloud_base_url", "https://ollama.com/v1"),
                cfg["llm"].get("ollama_cloud_api_key", ""), cfg["llm"].get("ollama_cloud_model", ""))
    raise LLMError(f"unknown provider: {p}")


def _chat(cfg, messages, json_mode):
    kind, base, key, model = _provider_params(cfg)
    temperature = float(cfg["llm"].get("temperature", 0.3))
    if kind == "ollama":
        return _chat_ollama(base, model, messages, temperature, json_mode)
    return _chat_openai_compat(base, key, model, messages, temperature, json_mode)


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
    return (content or "").strip()[:200]