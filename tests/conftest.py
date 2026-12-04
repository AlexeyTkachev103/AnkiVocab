import json

import pytest

from awt import create_app
from awt import config as cfgmod
from awt import routes as routes_mod

FAKE_FIELDS = {
    "definition": "A fake definition.",
    "importance": 7,
    "translation": "подделка",
    "formed_from": "From fake + -ery.",
    "sentence": "This is a fake sentence.",
}


class FakeAnkiClient:
    """Stand-in for awt.anki.AnkiClient — records calls, touches no network."""

    instances = []

    def __init__(self, url, deck, model, timeout=30):
        self.url = url
        self.deck = deck
        self.model = model
        self.added = []
        self.source_language = None
        FakeAnkiClient.instances.append(self)

    def ping(self):
        return 6

    def deck_names(self):
        return ["Vocabulary", "Default"]

    def existing_words(self):
        return {"already"}

    def status(self, force=False):
        return {"backend": "ankiconnect", "version": 6, "deck_exists": True, "forced": force}

    def deck_overview(self):
        return [{"name": "Vocabulary", "note_count": 2}, {"name": "Vocabulary::Sub", "note_count": 1}]

    def deck_notes(self, deck, query="", offset=0, limit=50):
        self.notes_call = (deck, query, offset, limit)
        return {"total": 1, "notes": [{"id": 1, "model": "M", "fields": [["Word", "<div>a</div>"]]}]}

    def add_note(self, word, meaning_html, *, source_language="en"):
        self.source_language = source_language
        self.added.append((word, meaning_html))
        return 12345


@pytest.fixture
def tmp_config(tmp_path, monkeypatch):
    """Point config storage at a temp dir so the real data/config.json is untouched."""
    monkeypatch.setattr(cfgmod, "DATA_DIR", tmp_path)
    monkeypatch.setattr(cfgmod, "CONFIG_PATH", tmp_path / "config.json")
    return tmp_path / "config.json"


@pytest.fixture
def fake_anki(monkeypatch):
    FakeAnkiClient.instances = []
    monkeypatch.setattr(routes_mod.anki_mod, "AnkiClient", FakeAnkiClient)
    return FakeAnkiClient


class FakeAnkiWebClient(FakeAnkiClient):
    """Stand-in for awt.ankiweb.AnkiWebClient."""

    def __init__(self, cfg):
        super().__init__(None, cfg["anki"]["deck"], cfg["anki"]["model"])
        self.cfg = cfg

    def status(self, force=False):
        return {"backend": "ankiweb", "user": "me@example.com", "last_sync": "", "deck_exists": True}

    def sync(self):
        return "2026-01-01T00:00:00+00:00"


@pytest.fixture
def fake_ankiweb(monkeypatch):
    from awt import ankiweb

    FakeAnkiClient.instances = []
    monkeypatch.setattr(ankiweb, "AnkiWebClient", FakeAnkiWebClient)
    return FakeAnkiWebClient


@pytest.fixture
def fake_llm(monkeypatch):
    monkeypatch.setattr(routes_mod.llm_mod, "describe_word", lambda word, cfg: dict(FAKE_FIELDS))
    monkeypatch.setattr(routes_mod.llm_mod, "test_llm", lambda cfg: "pong")
    return FAKE_FIELDS


@pytest.fixture
def no_auth_env(monkeypatch):
    for var in ("LEXICARD_USER", "LEXICARD_PASSWORD_HASH", "LEXICARD_SECRET_KEY", "LEXICARD_COOKIE_SECURE"):
        monkeypatch.delenv(var, raising=False)


@pytest.fixture
def client(tmp_config, fake_anki, fake_llm, no_auth_env):
    app = create_app()
    app.config.update(TESTING=True)
    return app.test_client()


@pytest.fixture
def saved_config(tmp_config):
    def _write(obj):
        tmp_config.write_text(json.dumps(obj), encoding="utf-8")

    return _write
