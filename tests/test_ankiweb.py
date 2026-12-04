"""AnkiWeb backend tests against a real local sync server (the one bundled with the `anki` package).

A second collection plays "Anki desktop / AnkiDroid": it owns the deck and uploads it first,
then checks that notes pushed by the app arrive through the server.
"""

import json
import os
import socket
import subprocess
import sys
import threading
import time

import pytest
from anki.collection import Collection
from anki.sync_pb2 import SyncCollectionResponse as R

from awt import ankiweb
from awt import config as cfgmod
from awt.anki import AnkiError
from awt.describe import build_meaning_html

MODEL = "Vocabulary Basic"
DECK = "Vocabulary"


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def sync_server(tmp_path_factory):
    port = _free_port()
    env = dict(os.environ, SYNC_USER1="me:pw", SYNC_USER2="empty:pw",
               SYNC_BASE=str(tmp_path_factory.mktemp("syncbase")), SYNC_PORT=str(port), SYNC_HOST="127.0.0.1")
    proc = subprocess.Popen([sys.executable, "-m", "anki.syncserver"], env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    deadline = time.time() + 30
    while time.time() < deadline:
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.5).close()
            break
        except OSError:
            time.sleep(0.2)
    else:
        proc.kill()
        pytest.fail("sync server did not start")
    yield f"http://127.0.0.1:{port}/"
    proc.terminate()
    proc.wait(timeout=10)


class Desktop:
    """The user's other Anki client."""

    def __init__(self, path, server):
        self.col = Collection(str(path))
        self.server = server
        self.auth = None

    def setup_deck(self):
        mm = self.col.models
        m = mm.new(MODEL)
        for f in ("Word", "Meaning"):
            mm.add_field(m, mm.new_field(f))
        t = mm.new_template("Card 1")
        t["qfmt"], t["afmt"] = "{{Word}}", "{{Meaning}}"
        mm.add_template(m, t)
        mm.add(m)
        self.col.decks.id(f"{DECK}::Phrasal_verbs*")
        self.add("<div>rock &amp; roll</div>", "music")

    def add(self, word_html, meaning, deck=DECK):
        n = self.col.new_note(self.col.models.by_name(MODEL))
        n["Word"], n["Meaning"] = word_html, meaning
        self.col.add_note(n, self.col.decks.id(deck))

    def sync(self, upload=False):
        self.auth = self.auth or self.col.sync_login("me", "pw", self.server)
        out = self.col.sync_collection(self.auth, False)
        if upload or out.required != R.NO_CHANGES:
            self.col.close_for_full_sync()
            self.col.full_upload_or_download(auth=self.auth, server_usn=out.server_media_usn, upload=True)
            self.col.reopen(after_full_sync=True)

    def words(self):
        return sorted(self.col.get_note(n)["Word"] for n in self.col.find_notes(f'"deck:{DECK}"'))


@pytest.fixture
def desktop(sync_server, tmp_path):
    (tmp_path / "desktop").mkdir()
    d = Desktop(tmp_path / "desktop" / "collection.anki2", sync_server)
    d.setup_deck()
    d.sync(upload=True)  # server now holds the desktop's collection
    yield d
    d.col.close()


@pytest.fixture
def app_client(tmp_config, desktop, sync_server):
    """The app logged in and synced, as after Settings → Log in & sync."""
    ankiweb.login("me", "pw", sync_server)
    client = ankiweb.AnkiWebClient(cfgmod.load_config())
    client.sync()
    return client


# --- sync decision ------------------------------------------------------------------------

@pytest.mark.parametrize("required", [R.NO_CHANGES, R.NORMAL_SYNC])
def test_sync_plan_normal(required):
    assert ankiweb.sync_plan(required, pending=3) == "done"


def test_sync_plan_downloads_when_safe():
    assert ankiweb.sync_plan(R.FULL_DOWNLOAD, pending=0) == "download"
    assert ankiweb.sync_plan(R.FULL_SYNC, pending=0) == "download"


def test_sync_plan_never_uploads():
    with pytest.raises(AnkiError, match="never uploads"):
        ankiweb.sync_plan(R.FULL_UPLOAD, pending=0)
    with pytest.raises(AnkiError, match="local changes not uploaded"):
        ankiweb.sync_plan(R.FULL_SYNC, pending=2)


# --- against the sync server --------------------------------------------------------------

def test_login_stores_key_not_password(app_client, tmp_config, sync_server):
    raw = tmp_config.read_text(encoding="utf-8")
    saved = json.loads(raw)["ankiweb"]
    assert saved["username"] == "me" and saved["hkey"] and saved["server"] == sync_server
    assert saved["last_sync"]
    assert '"pw"' not in raw


def test_login_with_wrong_password_fails(tmp_config, sync_server):
    with pytest.raises(AnkiError, match="login failed"):
        ankiweb.login("me", "wrong", sync_server)
    assert cfgmod.load_config()["ankiweb"]["hkey"] == ""


def test_not_logged_in_is_a_clear_error(tmp_config):
    with pytest.raises(AnkiError, match="not logged in"):
        ankiweb.AnkiWebClient(cfgmod.load_config()).deck_names()


def test_first_sync_downloads_decks_and_words(app_client):
    assert app_client.status()["deck_exists"] is True
    overview = app_client.deck_overview()
    assert overview == [
        {"name": DECK, "note_count": 1},
        {"name": f"{DECK}::Phrasal_verbs*", "note_count": 0},
    ]
    assert app_client.existing_words() == {"rock & roll"}  # entities decoded


def test_deck_notes_search_and_paging(app_client, desktop):
    desktop.add("<div>dodge</div>", "avoid")
    desktop.add("<div>dog</div>", "animal", deck=f"{DECK}::Phrasal_verbs*")
    desktop.sync()
    app_client.sync()
    page = app_client.deck_notes(DECK, offset=0, limit=2)
    assert page["total"] == 3  # parent deck includes its subdeck
    assert len(page["notes"]) == 2
    assert page["notes"][0]["fields"][0] == ["Word", "<div>dog</div>"]  # newest first
    assert page["notes"][0]["model"] == MODEL
    assert app_client.deck_notes(DECK, query="dodge")["total"] == 1
    assert app_client.deck_notes(f"{DECK}::Phrasal_verbs*")["total"] == 1  # * and _ matched literally


def test_add_note_reaches_other_clients(app_client, desktop):
    meaning = build_meaning_html({"definition": "نظام للتواصل", "translation": "言語"}, "ar", "ja")
    nid = app_client.add_note("لغة", meaning, source_language="ar")
    assert nid and app_client.warning is None
    desktop.sync()
    note = desktop.col.get_note(nid)
    assert note["Word"] == '<div lang="ar" dir="auto">لغة</div>'
    assert note["Meaning"] == meaning


def test_add_note_rejects_duplicates(app_client):
    with pytest.raises(AnkiError, match="already in Anki"):
        app_client.add_note("Rock & Roll", "x")


def test_add_note_needs_deck_and_model(app_client, tmp_config):
    cfgmod.update_section("anki", deck="Nope")
    with pytest.raises(AnkiError, match='deck "Nope" not found'):
        ankiweb.AnkiWebClient(cfgmod.load_config()).add_note("w", "m")


def test_remote_full_upload_is_downloaded_when_nothing_pending(app_client, desktop):
    desktop.add("<div>after reset</div>", "x")
    desktop.sync(upload=True)  # e.g. "upload to AnkiWeb" chosen on desktop
    app_client.sync()
    assert "after reset" in app_client.existing_words()


def test_remote_full_upload_with_local_pending_changes_is_refused(app_client, desktop):
    with ankiweb._lock, ankiweb._open() as col:  # a note saved locally but never uploaded
        n = col.new_note(col.models.by_name(MODEL))
        n["Word"], n["Meaning"] = "<div>pending</div>", "x"
        col.add_note(n, col.decks.id_for_name(DECK))
    desktop.sync(upload=True)
    with pytest.raises(AnkiError, match="local changes not uploaded"):
        app_client.sync()
    # server copy untouched: the desktop still agrees with it
    assert desktop.col.sync_collection(desktop.auth, False).required == R.NO_CHANGES
    assert desktop.words() == ["<div>rock &amp; roll</div>"]
    assert "pending" in app_client.existing_words()  # local copy untouched too


def test_empty_account_syncs_but_reports_missing_deck(tmp_config, sync_server):
    ankiweb.login("empty", "pw", sync_server)
    client = ankiweb.AnkiWebClient(cfgmod.load_config())
    assert client.status(force=True)["deck_exists"] is False
    with pytest.raises(AnkiError, match="not found"):
        client.add_note("w", "m")


def test_reads_reuse_a_fresh_sync(app_client, monkeypatch):
    calls = []
    real = ankiweb._sync
    monkeypatch.setattr(ankiweb, "_sync", lambda col, web: (calls.append(1), real(col, web)))
    app_client.deck_names()
    app_client.existing_words()
    assert calls == []  # synced moments ago
    app_client.web["last_sync"] = "2000-01-01T00:00:00+00:00"
    app_client.deck_names()
    assert calls == [1]


def test_concurrent_requests_are_serialized(app_client):
    errors = []

    def work():
        try:
            for _ in range(5):
                ankiweb.AnkiWebClient(cfgmod.load_config()).deck_overview()
        except Exception as e:  # "Anki already open" if the lock were missing
            errors.append(e)

    threads = [threading.Thread(target=work) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []


def test_logout_forgets_key_and_collection(app_client, tmp_config, sync_server):
    assert ankiweb.collection_path().exists()
    ankiweb.logout()
    saved = cfgmod.load_config()["ankiweb"]
    assert saved["hkey"] == "" and saved["username"] == ""
    assert saved["server"] == sync_server  # server choice survives logout
    assert not list(cfgmod.DATA_DIR.glob("collection.*"))
