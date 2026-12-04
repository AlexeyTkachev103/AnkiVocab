import copy
import json
import os
from pathlib import Path

from .languages import DEFAULT_SOURCE, DEFAULT_TARGET

DATA_DIR = Path(os.environ.get("DATA_DIR", str(Path(__file__).resolve().parent.parent / "data")))
CONFIG_PATH = DATA_DIR / "config.json"

DEFAULT_CONFIG = {
    "anki": {
        "backend": "ankiconnect",  # ankiconnect | ankiweb
        "url": "http://127.0.0.1:8765",
        "deck": "Vocabulary",
        "model": "Vocabulary Basic",
    },
    "ankiweb": {
        "username": "",
        "hkey": "",  # sync key from login; the password itself is never stored
        "server": "",  # blank = AnkiWeb; set for a self-hosted sync server
        "endpoint": "",  # endpoint in use, as handed out by the server
        "last_sync": "",
    },
    "llm": {
        "provider": "ollama",
        "source_language": DEFAULT_SOURCE,
        "target_language": DEFAULT_TARGET,
        "ollama_url": "http://127.0.0.1:11434",
        "ollama_model": "qwen3:4b",
        "openrouter_base_url": "https://openrouter.ai/api/v1",
        "openrouter_api_key": "",
        "openrouter_model": "anthropic/claude-3.5-sonnet",
        "ollama_cloud_base_url": "https://ollama.com/v1",
        "ollama_cloud_api_key": "",
        "ollama_cloud_model": "gpt-oss:120b",
        "codex_model": "",
        "claude_api_key": "",
        "claude_model": "",
        "openai_api_key": "",
        "openai_model": "",
        "gemini_api_key": "",
        "gemini_model": "",
        "custom_openai_base_url": "",
        "custom_openai_api_key": "",
        "custom_openai_model": "",
        "temperature": 0.3,
    },
}


def _merge(default, override):
    out = copy.deepcopy(default)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config():
    try:
        if CONFIG_PATH.exists():
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                return _merge(DEFAULT_CONFIG, json.load(f))
    except Exception:
        pass
    return copy.deepcopy(DEFAULT_CONFIG)


def update_section(section, **values):
    """Merge values into one config section on disk and return the new config."""
    cfg = load_config()
    cfg[section].update(values)
    save_config(cfg)
    return cfg


def save_config(cfg):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)