import html
import re

import requests

from .describe import build_word_html
from .languages import DEFAULT_SOURCE

BACKENDS = ("ankiconnect", "ankiweb")


class AnkiError(Exception):
    pass


def plain_word(value):
    """Turn a stored `Word` field (`<div>rock &amp; roll</div>`) into `rock & roll`."""
    return html.unescape(re.sub(r"<[^>]+>", "", value or "")).strip().lower()


def search_term(text):
    """Quote one Anki search term so `* _ " \\` in it match literally."""
    return '"' + re.sub(r'([\\"*_])', r"\\\1", text) + '"'


def deck_search(deck):
    return search_term(f"deck:{deck}")


def make_client(cfg):
    a = cfg["anki"]
    if a.get("backend") == "ankiweb":
        from .ankiweb import AnkiWebClient

        return AnkiWebClient(cfg)
    return AnkiClient(a["url"], a["deck"], a["model"])


class AnkiClient:
    def __init__(self, url, deck, model, timeout=30):
        self.url = (url or "").rstrip("/")
        self.deck = deck
        self.model = model
        self.timeout = timeout

    def invoke(self, action, **params):
        payload = {"action": action, "version": 6, "params": params}
        try:
            r = requests.post(self.url, json=payload, timeout=self.timeout)
            r.raise_for_status()
            data = r.json()
        except Exception as e:
            raise AnkiError(f"AnkiConnect request failed: {e}")
        if data.get("error"):
            raise AnkiError(str(data["error"]))
        return data.get("result")

    def ping(self):
        return self.invoke("version")

    def deck_names(self):
        return self.invoke("deckNames") or []

    def deck_exists(self):
        return self.deck in self.deck_names()

    def status(self, force=False):
        return {"backend": "ankiconnect", "version": self.ping(), "deck_exists": self.deck_exists()}

    def model_field_names(self):
        return self.invoke("modelFieldNames", modelName=self.model)

    def existing_words(self):
        """Return a set of lowercase words already present in the deck."""
        ids = self.invoke("findNotes", query=deck_search(self.deck)) or []
        if not ids:
            return set()
        infos = self.invoke("notesInfo", notes=ids) or []
        words = set()
        for n in infos:
            w = plain_word(((n.get("fields") or {}).get("Word") or {}).get("value", ""))
            if w:
                words.add(w)
        return words

    def deck_overview(self):
        out = []
        for name in sorted(self.deck_names()):
            ids = self.invoke("findNotes", query=deck_search(name)) or []
            out.append({"name": name, "note_count": len(ids)})
        return out

    def deck_notes(self, deck, query="", offset=0, limit=50):
        search = deck_search(deck) + (" " + search_term(query) if query else "")
        ids = sorted(self.invoke("findNotes", query=search) or [], reverse=True)
        page = ids[offset:offset + limit]
        infos = self.invoke("notesInfo", notes=page) if page else []
        notes = []
        for n in infos or []:
            fields = sorted((n.get("fields") or {}).items(), key=lambda kv: kv[1].get("order", 0))
            notes.append({
                "id": n.get("noteId"),
                "model": n.get("modelName", ""),
                "fields": [[name, f.get("value", "")] for name, f in fields],
            })
        return {"total": len(ids), "notes": notes}

    def add_note(self, word, meaning_html, *, source_language=DEFAULT_SOURCE):
        res = self.invoke(
            "addNotes",
            notes=[
                {
                    "deckName": self.deck,
                    "modelName": self.model,
                    "fields": {"Word": build_word_html(word, source_language), "Meaning": meaning_html},
                    "tags": [],
                }
            ],
        )
        if not res or res[0] is None:
            raise AnkiError("addNotes returned null (duplicate or invalid note)")
        return res[0]
