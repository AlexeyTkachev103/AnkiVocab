"""Optional login for the whole app.

Enabled when LEXICARD_USER and LEXICARD_PASSWORD_HASH are set (hash from
`python -m awt.auth`). Without them the app is open, which is only meant for
running on 127.0.0.1.
"""

import os
import secrets
import threading
import time

from flask import (Blueprint, current_app, jsonify, redirect, render_template, request, session,
                   url_for)
from werkzeug.security import check_password_hash, generate_password_hash

from . import config as cfgmod

bp = Blueprint("auth", __name__)

MAX_FAILURES = 5
FAILURE_WINDOW = 15 * 60  # seconds

_failures = {}  # ip -> [timestamps of failed logins]
_failures_lock = threading.Lock()


def credentials():
    user = os.environ.get("LEXICARD_USER", "")
    pw_hash = os.environ.get("LEXICARD_PASSWORD_HASH", "")
    return (user, pw_hash) if user and pw_hash else None


def secret_key():
    """LEXICARD_SECRET_KEY, else a random key kept in DATA_DIR so sessions survive restarts."""
    key = os.environ.get("LEXICARD_SECRET_KEY")
    if key:
        return key
    path = cfgmod.DATA_DIR / "secret_key"
    if not path.exists():
        cfgmod.DATA_DIR.mkdir(parents=True, exist_ok=True)
        path.write_text(secrets.token_hex(32), encoding="utf-8")
        path.chmod(0o600)
    return path.read_text(encoding="utf-8").strip()


def _recent_failures(ip, now):
    with _failures_lock:
        recent = [t for t in _failures.get(ip, []) if now - t < FAILURE_WINDOW]
        _failures[ip] = recent
        return len(recent)


def _record_failure(ip, now):
    with _failures_lock:
        _failures.setdefault(ip, []).append(now)


def _safe_next(target):
    # only same-site paths, never "//evil.com" or absolute URLs
    return target if target and target.startswith("/") and not target.startswith("//") else url_for("awt.index")


def require_login():
    if not current_app.config.get("AUTH") or session.get("user"):
        return None
    if request.endpoint in ("auth.login", "static"):
        return None
    if request.path.startswith("/api/"):
        return jsonify({"ok": False, "error": "not logged in"}), 401
    return redirect(url_for("auth.login", next=request.full_path.rstrip("?")))


@bp.route("/login", methods=["GET", "POST"])
def login():
    creds = current_app.config.get("AUTH")
    if not creds:
        return redirect(url_for("awt.index"))
    error = None
    if request.method == "POST":
        ip, now = request.remote_addr or "?", time.time()
        if _recent_failures(ip, now) >= MAX_FAILURES:
            error = "Too many failed attempts. Try again in 15 minutes."
            return render_template("login.html", error=error), 429
        user, pw_hash = creds
        username = request.form.get("username", "")
        password = request.form.get("password", "")
        if secrets.compare_digest(username, user) and check_password_hash(pw_hash, password):
            session.clear()
            session["user"] = username
            session.permanent = True
            return redirect(_safe_next(request.args.get("next")))
        _record_failure(ip, now)
        error = "Wrong login or password."
    return render_template("login.html", error=error), (401 if error else 200)


@bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("auth.login"))


if __name__ == "__main__":
    import getpass

    pw = getpass.getpass("Password: ")
    if pw != getpass.getpass("Repeat: "):
        raise SystemExit("passwords differ")
    print(generate_password_hash(pw))
