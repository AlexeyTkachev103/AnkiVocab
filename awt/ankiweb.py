"""AnkiWeb backend: a local collection kept in step with AnkiWeb over Anki's sync protocol.

No Anki desktop or AnkiConnect needed. The collection lives at data/collection.anki2;
every write is followed by a sync, and reads sync first when the copy is stale.
"""

import shutil
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from anki.collection import Collection
from anki.notes import NoteFieldsCheckResult
from anki.sync_pb2 import SyncAuth, SyncCollectionResponse

from . import config as cfgmod
from .anki import AnkiError, deck_search, plain_word, search_term
from .describe import build_word_html
from .languages import DEFAULT_SOURCE

AUTO_SYNC_AFTER = timedelta(minutes=5)

# rows a normal sync has not uploaded yet
PENDING_SQL = (
    "select (select count() from notes where usn = -1)"
    " + (select count() from cards where usn = -1)"
    " + (select count() from graves where usn = -1)"
)

# The collection must only be opened by one thread at a time.
_lock = threading.Lock()


def collection_path():
    return cfgmod.DATA_DIR / "collection.anki2"


@contextmanager
def _open():
    """Open the local collection; the caller must hold _lock."""
    cfgmod.DATA_DIR.mkdir(parents=True, exist_ok=True)
    col = Collection(str(collection_path()))
    try:
        yield col
    finally:
        col.close()


def _remove_collection():
    for p in cfgmod.DATA_DIR.glob("collection.*"):
        if p.is_dir():
            shutil.rmtree(p)
        else:
            p.unlink()


def _auth(web):
    if not web.get("hkey"):
        raise AnkiError("not logged in to AnkiWeb (Settings → Anki → AnkiWeb)")
    endpoint = web.get("endpoint") or web.get("server")
    return SyncAuth(hkey=web["hkey"], endpoint=endpoint) if endpoint else SyncAuth(hkey=web["hkey"])


def _stale(web):
    try:
        last = datetime.fromisoformat(web.get("last_sync") or "")
    except ValueError:
        return True
    return datetime.now(timezone.utc) - last > AUTO_SYNC_AFTER


def sync_plan(required, pending):
    """What to do after sync_collection(): "done" or "download". Never uploads."""
    R = SyncCollectionResponse
    if required in (R.NO_CHANGES, R.NORMAL_SYNC):
        return "done"
    if required == R.FULL_DOWNLOAD or (required == R.FULL_SYNC and not pending):
        return "download"
    if required == R.FULL_UPLOAD:
        raise AnkiError(
            "the server has no collection yet — sync once from Anki desktop or AnkiDroid first "
            "(this app never uploads a whole collection)"
        )
    raise AnkiError(
        "the server needs a full sync, but this app has local changes not uploaded yet "
        "(e.g. a note added while offline); log out and back in to take the server's copy "
        "(this drops those changes)"
    )


def _sync(col, web):
    auth = _auth(web)
    try:
        out = col.sync_collection(auth, sync_media=False)
    except Exception as e:
        raise AnkiError(f"sync failed: {e}")
    endpoint = out.new_endpoint or web.get("endpoint", "")
    if out.new_endpoint:
        auth = SyncAuth(hkey=auth.hkey, endpoint=out.new_endpoint)
    if sync_plan(out.required, col.db.scalar(PENDING_SQL)) == "download":
        col.close_for_full_sync()
        try:
            col.full_upload_or_download(auth=auth, server_usn=out.server_media_usn, upload=False)
        except Exception as e:
            raise AnkiError(f"full download failed: {e}")
        finally:
            # the backend keeps the collection open either way; reattach so close() releases it
            col.reopen(after_full_sync=True)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    web.update(endpoint=endpoint, last_sync=now)
    cfgmod.update_section("ankiweb", endpoint=endpoint, last_sync=now)


def login(username, password, server=""):
    """Exchange credentials for a sync key. Only the key is stored, never the password."""
    with _lock:
        if username != cfgmod.load_config()["ankiweb"].get("username"):
            _remove_collection()  # don't mix another account's collection into this one
        with _open() as col:
            try:
                auth = col.sync_login(username=username, password=password, endpoint=server or None)
            except Exception as e:
                raise AnkiError(f"login failed: {e}")
        cfgmod.update_section(
            "ankiweb", username=username, hkey=auth.hkey, server=server,
            endpoint=auth.endpoint or server, last_sync="",
        )


def logout():
    with _lock:
        cfgmod.update_section("ankiweb", username="", hkey="", endpoint="", last_sync="")
        _remove_collection()


def _words(col, deck):
    words = set()
    for nid in col.find_notes(deck_search(deck)):
        note = col.get_note(nid)
        if "Word" in note:
            w = plain_word(note["Word"])
            if w:
                words.add(w)
    return words


class AnkiWebClient:
    def __init__(self, cfg):
        self.deck = cfg["anki"]["deck"]
        self.model = cfg["anki"]["model"]
        self.web = dict(cfg["ankiweb"])
        self.warning = None

    @contextmanager
    def _collection(self, sync=None):
        """sync=True always syncs first, None only when the local copy is stale."""
        _auth(self.web)
        with _lock, _open() as col:
            if sync or (sync is None and _stale(self.web)):
                _sync(col, self.web)
            yield col

    def sync(self):
        with self._collection(sync=True):
            pass
        return self.web["last_sync"]

    def status(self, force=False):
        with self._collection(sync=True if force else None) as col:
            deck_exists = col.decks.id_for_name(self.deck) is not None
        return {
            "backend": "ankiweb",
            "user": self.web.get("username", ""),
            "last_sync": self.web.get("last_sync", ""),
            "deck_exists": deck_exists,
        }

    def deck_names(self):
        with self._collection() as col:
            return [d.name for d in col.decks.all_names_and_ids(skip_empty_default=True, include_filtered=False)]

    def existing_words(self):
        with self._collection() as col:
            return _words(col, self.deck)

    def deck_overview(self):
        with self._collection() as col:
            decks = col.decks.all_names_and_ids(skip_empty_default=True, include_filtered=False)
            return sorted(
                ({"name": d.name, "note_count": len(col.find_notes(deck_search(d.name)))} for d in decks),
                key=lambda d: d["name"],
            )

    def deck_notes(self, deck, query="", offset=0, limit=50):
        search = deck_search(deck) + (" " + search_term(query) if query else "")
        with self._collection() as col:
            ids = sorted(col.find_notes(search), reverse=True)
            notes = []
            for nid in ids[offset:offset + limit]:
                note = col.get_note(nid)
                notes.append({
                    "id": nid,
                    "model": note.note_type()["name"],
                    "fields": [[k, v] for k, v in note.items()],
                })
        return {"total": len(ids), "notes": notes}

    def add_note(self, word, meaning_html, *, source_language=DEFAULT_SOURCE):
        with self._collection(sync=True) as col:
            model = col.models.by_name(self.model)
            if not model:
                raise AnkiError(f'note type "{self.model}" not found in the collection')
            deck_id = col.decks.id_for_name(self.deck)
            if deck_id is None:
                raise AnkiError(f'deck "{self.deck}" not found in the collection')
            if word.strip().lower() in _words(col, self.deck):
                raise AnkiError("already in Anki")
            note = col.new_note(model)
            try:
                note["Word"] = build_word_html(word, source_language)
                note["Meaning"] = meaning_html
            except KeyError:
                raise AnkiError(f'note type "{self.model}" needs fields Word and Meaning')
            if note.fields_check() == NoteFieldsCheckResult.DUPLICATE:
                raise AnkiError("already in Anki")
            col.add_note(note, deck_id)
            try:
                _sync(col, self.web)
            except AnkiError as e:
                self.warning = f"saved locally, not uploaded yet ({e}); it goes up with the next sync"
            return note.id
