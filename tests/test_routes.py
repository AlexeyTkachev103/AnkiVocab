import json

from awt import config as cfgmod


def test_index_renders_without_obsidian(client):
    r = client.get("/")
    assert r.status_code == 200
    body = r.get_data(as_text=True)
    assert "Obsidian" not in body
    assert "words-body" not in body
    assert "pushall-btn" not in body
    assert 'id="manual-word"' in body


def test_header_marks_current_page_and_serves_new_favicon(client):
    for path in ("/", "/browse", "/settings"):
        body = client.get(path).get_data(as_text=True)
        assert f'href="{path}" aria-current="page"' in body
        assert body.count('aria-current="page"') == 1
        assert 'Anki Word Translator' not in body and 'Anki&nbsp;Word' not in body
        assert 'rel="icon" href="/static/AnkiVocab-favicon.ico"' in body
    icon = client.get("/static/AnkiVocab-favicon.ico")
    assert icon.status_code == 200 and icon.data.startswith(b"\x00\x00\x01\x00")


def test_index_has_copy_description_button(client):
    r = client.get("/")
    assert r.status_code == 200
    body = r.get_data(as_text=True)
    assert 'id="copy-description"' in body
    assert 'onclick="copyDescription()"' in body
    assert "Copy description" in body


def test_connections_have_separate_live_feedback(client):
    body = client.get("/").get_data(as_text=True)
    for kind, label in (("anki", "Anki"), ("llm", "AI")):
        assert f'id="test-{kind}"' in body
        assert f'<span class="test-button-progress">Testing {label}…</span>' in body
        assert f'id="test-{kind}-feedback" class="msg test-feedback" role="status"' in body


def test_static_js_defines_copy_description(client):
    r = client.get("/static/app.js")
    assert r.status_code == 200
    body = r.get_data(as_text=True)
    assert "async function copyDescription()" in body
    assert "navigator.clipboard.writeText(text)" in body
    assert "$('prev-raw').textContent = meaning.innerHTML" in body


def test_settings_page_has_no_file_path_field(client):
    r = client.get("/settings")
    assert r.status_code == 200
    body = r.get_data(as_text=True)
    assert 'name="file_path"' not in body
    assert "Obsidian" not in body
    assert 'name="anki_deck"' in body
    assert 'data-backend="ankiweb" hidden' in body
    assert 'data-provider="openrouter" hidden' in body
    assert 'data-backend="ankiconnect" hidden' not in body
    assert 'data-provider="ollama" hidden' not in body


def test_settings_post_saves_without_obsidian(client, tmp_config):
    r = client.post(
        "/settings",
        data={
            "anki_url": "http://127.0.0.1:9999",
            "anki_deck": "New deck",
            "anki_model": "New model",
            "llm_provider": "openrouter",
            "openrouter_model": "some/model",
            "temperature": "0.7",
        },
    )
    assert r.status_code == 302
    saved = json.loads(tmp_config.read_text(encoding="utf-8"))
    assert "obsidian" not in saved
    assert saved["anki"]["deck"] == "New deck"
    assert saved["llm"]["provider"] == "openrouter"
    assert saved["llm"]["temperature"] == 0.7


def test_settings_saves_and_reselects_translation_languages(client):
    body = client.get("/settings").get_data(as_text=True)
    assert 'name="source_language"' in body and 'name="target_language"' in body
    assert '<option value="en" selected>English</option>' in body
    assert '<option value="ru" selected>Russian</option>' in body
    assert body.count('<option value="zh">Mandarin Chinese</option>') == 2

    response = client.post("/settings", data={"source_language": "ja", "target_language": "es"}, follow_redirects=True)
    body = response.get_data(as_text=True)
    assert '<option value="ja" selected>Japanese</option>' in body
    assert '<option value="es" selected>Spanish</option>' in body

    client.post("/settings", data={"source_language": "invalid", "target_language": "invalid"})
    llm = cfgmod.load_config()["llm"]
    assert (llm["source_language"], llm["target_language"]) == ("ja", "es")


def test_settings_post_ignores_stray_file_path(client, tmp_config):
    client.post("/settings", data={"anki_deck": "D", "file_path": "/some/vault.md"})
    saved = json.loads(tmp_config.read_text(encoding="utf-8"))
    assert "obsidian" not in saved
    assert "/some/vault.md" not in json.dumps(saved)


def test_settings_post_keeps_bad_temperature(client, tmp_config):
    client.post("/settings", data={"temperature": "abc"})
    saved = json.loads(tmp_config.read_text(encoding="utf-8"))
    assert saved["llm"]["temperature"] == cfgmod.DEFAULT_CONFIG["llm"]["temperature"]


def test_status_has_only_anki_and_llm(client):
    d = client.get("/api/status").get_json()
    assert set(d) == {"anki", "llm"}
    assert d["anki"] == {"ok": True, "backend": "ankiconnect", "version": 6, "deck_exists": True, "forced": False}
    assert d["llm"] == {"provider": "ollama", "model": "qwen3:4b"}


def test_anki_words_returns_sorted_list(client):
    d = client.get("/api/anki/words").get_json()
    assert d == {"ok": True, "words": ["already"], "count": 1}


def test_preview_returns_fields_and_html(client, fake_llm):
    d = client.post("/api/preview", json={"word": "dodge"}).get_json()
    assert d["ok"] is True
    assert d["fields"] == fake_llm
    assert d["word_html"] == '<div lang="en" dir="auto">dodge</div>'
    assert "Definition (English):" in d["meaning_html"]
    assert "Translation (Russian):" in d["meaning_html"]
    assert d["languages"]["source"]["code"] == "en"
    assert d["languages"]["target"]["code"] == "ru"
    assert d["importance_comments"]["7"]


def test_preview_and_push_keep_the_same_language_pair(client, saved_config, fake_anki):
    saved_config({"llm": {"source_language": "ar", "target_language": "ja"}})
    preview = client.post("/api/preview", json={"word": "لغة"}).get_json()
    assert preview["languages"] == {
        "source": {"code": "ar", "name": "Arabic"},
        "target": {"code": "ja", "name": "Japanese"},
    }
    assert preview["word_html"] == '<div lang="ar" dir="auto">لغة</div>'
    assert "Translation (Japanese):" in preview["meaning_html"]
    assert not preview["importance_comments"]

    saved_config({"llm": {"source_language": "fr", "target_language": "es"}})
    fields = {**preview["fields"], "translation": "言語"}
    response = client.post("/api/push", json={
        "word": "لغة", "fields": fields, "source_language": "ar", "target_language": "ja",
    }).get_json()
    assert response["ok"]
    anki = fake_anki.instances[-1]
    assert anki.source_language == "ar"
    word, meaning = anki.added[0]
    assert word == "لغة"
    assert 'Definition (Arabic):' in meaning
    assert 'Translation (Japanese):<br><span data-field="translation" lang="ja" dir="auto">言語</span>' in meaning


def test_push_rejects_invalid_preview_language_pair(client, fake_llm):
    r = client.post("/api/push", json={"word": "word", "fields": fake_llm, "source_language": "en", "target_language": []})
    assert r.status_code == 400
    assert "unsupported translation languages" in r.get_json()["error"]


def test_preview_rejects_empty_word(client):
    r = client.post("/api/preview", json={"word": "   "})
    assert r.status_code == 400
    assert r.get_json()["error"] == "no word"


def test_push_new_word_adds_note(client, fake_anki, fake_llm):
    d = client.post("/api/push", json={"word": "dodge"}).get_json()
    assert d["ok"] is True
    assert d["note_id"] == 12345
    assert d["fields"] == fake_llm
    assert "deleted" not in d
    word, meaning = fake_anki.instances[-1].added[0]
    assert word == "dodge"
    assert "A fake definition." in meaning


def test_push_uses_supplied_fields_verbatim(client, fake_anki):
    fields = {
        "definition": "edited",
        "importance": 3,
        "translation": "правка",
        "formed_from": "f",
        "sentence": "s",
    }
    d = client.post("/api/push", json={"word": "dodge", "fields": fields}).get_json()
    assert d["ok"] is True
    _, meaning = fake_anki.instances[-1].added[0]
    assert "edited" in meaning
    assert 'data-field="importance">3</span>' in meaning


def test_push_skips_duplicate(client, fake_anki):
    d = client.post("/api/push", json={"word": "Already"}).get_json()
    assert d == {"ok": False, "exists": True, "error": "already in Anki"}
    assert fake_anki.instances[-1].added == []


def test_push_rejects_empty_word(client):
    r = client.post("/api/push", json={"word": ""})
    assert r.status_code == 400


def test_test_endpoints(client):
    assert client.post("/api/test/anki").get_json() == {
        "ok": True,
        "backend": "ankiconnect",
        "version": 6,
        "deck_exists": True,
        "forced": True,
    }
    assert client.post("/api/test/llm").get_json() == {"ok": True, "reply": "pong"}


def test_browse_page_renders(client):
    r = client.get("/browse")
    assert r.status_code == 200
    body = r.get_data(as_text=True)
    assert 'id="deck-list"' in body
    assert "browse.js" in body
    assert "Sync now" not in body  # AnkiConnect backend has nothing to sync


def test_decks_endpoint(client):
    d = client.get("/api/decks").get_json()
    assert d["ok"] is True
    assert [x["name"] for x in d["decks"]] == ["Vocabulary", "Vocabulary::Sub"]


def test_notes_endpoint_passes_paging_and_clamps(client, fake_anki):
    d = client.get("/api/notes?deck=Vocabulary&q=dog&offset=-5&limit=9999").get_json()
    assert d["ok"] is True and d["total"] == 1
    assert fake_anki.instances[-1].notes_call == ("Vocabulary", "dog", 0, 200)


def test_notes_endpoint_requires_deck(client):
    assert client.get("/api/notes").status_code == 400


def test_make_client_picks_ankiweb_backend(client, saved_config, fake_ankiweb):
    saved_config({"anki": {"backend": "ankiweb"}, "ankiweb": {"username": "me@example.com", "hkey": "k"}})
    d = client.get("/api/status").get_json()
    assert d["anki"]["backend"] == "ankiweb"
    assert d["anki"]["user"] == "me@example.com"
    assert "Sync now" in client.get("/browse").get_data(as_text=True)


def test_push_via_ankiweb_backend(client, saved_config, fake_ankiweb):
    saved_config({"anki": {"backend": "ankiweb"}, "ankiweb": {"hkey": "k"}})
    d = client.post("/api/push", json={"word": "dodge"}).get_json()
    assert d["ok"] is True
    assert isinstance(fake_ankiweb.instances[-1], fake_ankiweb)


def test_settings_backend_is_validated(client, tmp_config):
    client.post("/settings", data={"anki_backend": "ankiweb"})
    assert json.loads(tmp_config.read_text(encoding="utf-8"))["anki"]["backend"] == "ankiweb"
    client.post("/settings", data={"anki_backend": "bogus", "llm_provider": "bogus"})
    saved = json.loads(tmp_config.read_text(encoding="utf-8"))
    assert saved["anki"]["backend"] == "ankiweb"
    assert saved["llm"]["provider"] == "ollama"


def test_settings_never_renders_api_keys(client, saved_config):
    saved_config({"llm": {"openrouter_api_key": "sk-or-SECRET", "ollama_cloud_api_key": "oc-SECRET",
                          "claude_api_key": "claude-SECRET", "openai_api_key": "openai-SECRET",
                          "gemini_api_key": "gemini-SECRET", "custom_openai_api_key": "custom-SECRET"},
                  "ankiweb": {"hkey": "HKEY-SECRET", "username": "me@example.com"}})
    body = client.get("/settings").get_data(as_text=True)
    assert "SECRET" not in body
    assert "saved — leave blank to keep" in body.lower()
    assert "Logged in as <b>me@example.com</b>" in body


def test_settings_save_new_providers_and_model_names(client):
    for provider in ("codex", "claude", "openai", "gemini", "custom-openai"):
        prefix = provider.replace("-", "_")
        data = {"llm_provider": provider, prefix + "_model": "demo"}
        if provider not in ("codex", "custom-openai"):
            data[prefix + "_api_key"] = "fake-key"
        if provider == "custom-openai":
            data["custom_openai_base_url"] = "http://127.0.0.1:1234/v1"
        r = client.post("/settings", data=data, follow_redirects=True)
        body = r.get_data(as_text=True)
        assert f'<option value="{provider}" selected>' in body
        assert f'data-provider="{provider}" hidden' not in body
        assert client.get("/api/status").get_json()["llm"] == {"provider": provider, "model": "demo"}
        assert "fake-key" not in body
        assert cfgmod.load_config()["llm"].get(prefix + "_api_key") == data.get(prefix + "_api_key", "") or provider == "codex"

    client.post("/settings", data={"llm_provider": "codex", "codex_model": ""})
    assert client.get("/api/status").get_json()["llm"]["model"] == "CLI default"


def test_settings_does_not_send_old_custom_key_to_new_url(client, saved_config):
    saved_config({"llm": {"custom_openai_base_url": "https://example.com/v1", "custom_openai_api_key": "old-key"}})
    client.post("/settings", data={"custom_openai_base_url": "https://example.com/v1/"})
    assert cfgmod.load_config()["llm"]["custom_openai_api_key"] == "old-key"
    client.post("/settings", data={"custom_openai_base_url": "https://example.org/v1"})
    assert cfgmod.load_config()["llm"]["custom_openai_api_key"] == ""


def test_settings_blank_key_keeps_saved_key(client, saved_config, tmp_config):
    saved_config({"llm": {"openrouter_api_key": "sk-or-OLD"}})
    client.post("/settings", data={"openrouter_api_key": ""})
    assert json.loads(tmp_config.read_text(encoding="utf-8"))["llm"]["openrouter_api_key"] == "sk-or-OLD"
    client.post("/settings", data={"openrouter_api_key": "sk-or-NEW"})
    assert json.loads(tmp_config.read_text(encoding="utf-8"))["llm"]["openrouter_api_key"] == "sk-or-NEW"


def test_ankiweb_login_route_switches_backend(client, tmp_config, fake_ankiweb, monkeypatch):
    from awt import ankiweb

    calls = []
    monkeypatch.setattr(ankiweb, "login", lambda u, p, s: calls.append((u, p, s)))
    d = client.post("/api/ankiweb/login", json={"username": "me@example.com", "password": "pw"}).get_json()
    assert d == {"ok": True, "user": "me@example.com", "last_sync": "2026-01-01T00:00:00+00:00"}
    assert calls == [("me@example.com", "pw", "")]
    assert json.loads(tmp_config.read_text(encoding="utf-8"))["anki"]["backend"] == "ankiweb"


def test_ankiweb_login_route_requires_credentials(client):
    assert client.post("/api/ankiweb/login", json={"username": "x"}).status_code == 400
