from flask import Blueprint, jsonify, redirect, render_template, request, url_for

from . import anki as anki_mod
from . import config as cfgmod
from . import llm as llm_mod
from .describe import IMPORTANCE_COMMENTS, build_meaning_html, build_word_html
from .languages import LANGUAGES, configured_languages, supported

bp = Blueprint("awt", __name__)

def _cfg():
    return cfgmod.load_config()


@bp.route("/")
def index():
    return render_template("index.html", cfg=_cfg())


@bp.route("/browse")
def browse():
    return render_template("browse.html", cfg=_cfg())


@bp.route("/settings", methods=["GET", "POST"])
def settings():
    cfg = _cfg()
    if request.method == "POST":
        f = request.form
        a, l = cfg["anki"], cfg["llm"]
        if f.get("anki_backend") in anki_mod.BACKENDS:
            a["backend"] = f["anki_backend"]
        a["url"] = (f.get("anki_url") or "").strip() or a["url"]
        a["deck"] = (f.get("anki_deck") or "").strip() or a["deck"]
        a["model"] = (f.get("anki_model") or "").strip() or a["model"]
        if f.get("llm_provider") in llm_mod.PROVIDERS:
            l["provider"] = f["llm_provider"]
        for key in ("source_language", "target_language"):
            if supported(f.get(key)):
                l[key] = f[key]
        old_custom_url = l["custom_openai_base_url"]
        for key in cfgmod.DEFAULT_CONFIG["llm"]:
            if key in f and key.endswith(("_url", "_model", "_api_key")):
                value = f[key].strip()
                if value or key == "codex_model":
                    l[key] = value
        # Never forward a saved custom key to a newly configured endpoint by default.
        if (l["custom_openai_base_url"].rstrip("/") != old_custom_url.rstrip("/")
                and not (f.get("custom_openai_api_key") or "").strip()):
            l["custom_openai_api_key"] = ""
        try:
            l["temperature"] = float(f.get("temperature", 0.3))
        except Exception:
            pass
        cfgmod.save_config(cfg)
        return redirect(url_for("awt.settings"))
    source, target = configured_languages(cfg["llm"])
    return render_template("settings.html", cfg=cfg, providers=llm_mod.PROVIDERS,
                           languages=LANGUAGES, source=source, target=target)


@bp.route("/api/anki/words")
def api_anki_words():
    cfg = _cfg()
    try:
        words = sorted(anki_mod.make_client(cfg).existing_words())
        return jsonify({"ok": True, "words": words, "count": len(words)})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})


@bp.route("/api/status")
def api_status():
    cfg = _cfg()
    out = {"anki": {}, "llm": {}}
    try:
        out["anki"] = {"ok": True, **anki_mod.make_client(cfg).status()}
    except Exception as e:
        out["anki"] = {"ok": False, "backend": cfg["anki"].get("backend"), "error": str(e)}
    out["llm"] = {"provider": cfg["llm"]["provider"], "model": llm_mod.model_label(cfg)}
    return jsonify(out)


@bp.route("/api/decks")
def api_decks():
    cfg = _cfg()
    try:
        return jsonify({"ok": True, "decks": anki_mod.make_client(cfg).deck_overview()})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})


@bp.route("/api/notes")
def api_notes():
    cfg = _cfg()
    deck = (request.args.get("deck") or "").strip()
    if not deck:
        return jsonify({"ok": False, "error": "no deck"}), 400
    query = (request.args.get("q") or "").strip()
    offset = max(0, request.args.get("offset", 0, type=int))
    limit = min(200, max(1, request.args.get("limit", 50, type=int)))
    try:
        res = anki_mod.make_client(cfg).deck_notes(deck, query, offset, limit)
        return jsonify({"ok": True, "deck": deck, "offset": offset, "limit": limit, **res})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})


@bp.route("/api/preview", methods=["POST"])
def api_preview():
    cfg = _cfg()
    data = request.get_json(silent=True) or {}
    word = (data.get("word") or "").strip()
    if not word:
        return jsonify({"ok": False, "error": "no word"}), 400
    try:
        source, target = configured_languages(cfg["llm"])
        fields = llm_mod.describe_word(word, cfg)
        return jsonify({
            "ok": True,
            "fields": fields,
            "languages": {
                "source": {"code": source, "name": LANGUAGES[source]},
                "target": {"code": target, "name": LANGUAGES[target]},
            },
            "importance_comments": IMPORTANCE_COMMENTS if target == "ru" else {},
            "meaning_html": build_meaning_html(fields, source, target),
            "word_html": build_word_html(word, source),
        })
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})


@bp.route("/api/push", methods=["POST"])
def api_push():
    cfg = _cfg()
    data = request.get_json(silent=True) or {}
    word = (data.get("word") or "").strip()
    fields = data.get("fields")
    if not word:
        return jsonify({"ok": False, "error": "no word"}), 400
    source, target = configured_languages(cfg["llm"])
    # Edited fields belong to the pair used to generate them, even if another tab changed settings.
    if fields and ("source_language" in data or "target_language" in data):
        source, target = data.get("source_language"), data.get("target_language")
        if not supported(source) or not supported(target):
            return jsonify({"ok": False, "error": "unsupported translation languages"}), 400
    try:
        client = anki_mod.make_client(cfg)
        if word.lower() in client.existing_words():
            return jsonify({"ok": False, "exists": True, "error": "already in Anki"})
        if not fields:
            fields = llm_mod.describe_word(word, cfg)
        meaning = build_meaning_html(fields, source, target)
        note_id = client.add_note(word, meaning, source_language=source)
        out = {"ok": True, "note_id": note_id, "fields": fields}
        if getattr(client, "warning", None):
            out["warning"] = client.warning
        return jsonify(out)
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})


@bp.route("/api/ankiweb/login", methods=["POST"])
def api_ankiweb_login():
    from . import ankiweb

    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""
    server = (data.get("server") or "").strip()
    if not username or not password:
        return jsonify({"ok": False, "error": "username and password required"}), 400
    try:
        ankiweb.login(username, password, server)
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})
    cfg = cfgmod.update_section("anki", backend="ankiweb")
    out = {"ok": True, "user": username}
    try:
        out["last_sync"] = ankiweb.AnkiWebClient(cfg).sync()
    except Exception as e:
        out["sync_error"] = str(e)
    return jsonify(out)


@bp.route("/api/ankiweb/logout", methods=["POST"])
def api_ankiweb_logout():
    from . import ankiweb

    try:
        ankiweb.logout()
        return jsonify({"ok": True})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})


@bp.route("/api/ankiweb/sync", methods=["POST"])
def api_ankiweb_sync():
    from . import ankiweb

    try:
        return jsonify({"ok": True, "last_sync": ankiweb.AnkiWebClient(_cfg()).sync()})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})


@bp.route("/api/test/anki", methods=["POST"])
def api_test_anki():
    cfg = _cfg()
    try:
        return jsonify({"ok": True, **anki_mod.make_client(cfg).status(force=True)})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})


@bp.route("/api/test/llm", methods=["POST"])
def api_test_llm():
    cfg = _cfg()
    try:
        return jsonify({"ok": True, "reply": llm_mod.test_llm(cfg)})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})
