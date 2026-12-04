import pytest
from werkzeug.security import generate_password_hash

from awt import auth, create_app

PASSWORD = "correct horse battery"


@pytest.fixture
def auth_client(tmp_config, fake_anki, fake_llm, no_auth_env, monkeypatch):
    monkeypatch.setenv("LEXICARD_USER", "mr")
    monkeypatch.setenv("LEXICARD_PASSWORD_HASH", generate_password_hash(PASSWORD))
    monkeypatch.setattr(auth, "_failures", {})
    app = create_app()
    app.config.update(TESTING=True)
    return app.test_client()


def login(c, username="mr", password=PASSWORD, next_=None):
    url = "/login" + (f"?next={next_}" if next_ else "")
    return c.post(url, data={"username": username, "password": password})


def test_pages_redirect_to_login(auth_client):
    r = auth_client.get("/browse")
    assert r.status_code == 302
    assert r.headers["Location"].startswith("/login?next=/browse")


def test_api_returns_401_json(auth_client):
    r = auth_client.get("/api/status")
    assert r.status_code == 401
    assert r.get_json() == {"ok": False, "error": "not logged in"}


def test_login_page_and_static_are_public(auth_client):
    body = auth_client.get("/login").get_data(as_text=True)
    assert 'name="password"' in body
    assert 'href="/settings"' not in body  # nav hidden until logged in
    assert auth_client.get("/static/style.css").status_code == 200


def test_wrong_password_is_rejected(auth_client):
    r = login(auth_client, password="nope")
    assert r.status_code == 401
    assert "Wrong login or password." in r.get_data(as_text=True)
    assert auth_client.get("/api/status").status_code == 401
    assert login(auth_client, username="MR").status_code == 401  # login is exact


def test_login_then_access_then_logout(auth_client):
    r = login(auth_client, next_="/browse")
    assert r.status_code == 302 and r.headers["Location"] == "/browse"
    assert auth_client.get("/api/status").status_code == 200
    page = auth_client.get("/").get_data(as_text=True)
    assert "Log out" in page and 'href="/settings"' in page
    auth_client.post("/logout")
    assert auth_client.get("/api/status").status_code == 401


def test_next_cannot_redirect_off_site(auth_client):
    r = login(auth_client, next_="//evil.example/x")
    assert r.headers["Location"] == "/"


def test_lockout_after_repeated_failures(auth_client):
    for _ in range(auth.MAX_FAILURES):
        login(auth_client, password="nope")
    r = login(auth_client)  # even the right password is refused while locked out
    assert r.status_code == 429
    assert auth_client.get("/api/status").status_code == 401


def test_lockout_is_per_client_ip(auth_client):
    for _ in range(auth.MAX_FAILURES):
        auth_client.post("/login", data={"username": "mr", "password": "x"},
                         headers={"X-Forwarded-For": "203.0.113.9"})
    assert login(auth_client).status_code == 302


def test_no_credentials_means_open_app(client):
    assert client.get("/api/status").status_code == 200
    assert client.get("/login").status_code == 302  # nothing to log in to
    assert "Log out" not in client.get("/").get_data(as_text=True)


def test_secret_key_persists_in_data_dir(tmp_config, no_auth_env):
    first = auth.secret_key()
    assert first == auth.secret_key()
    assert (tmp_config.parent / "secret_key").stat().st_mode & 0o777 == 0o600
