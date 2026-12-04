import os
from datetime import timedelta

from flask import Flask, session
from werkzeug.middleware.proxy_fix import ProxyFix

from . import auth
from .routes import bp


def create_app():
    app = Flask(__name__)
    app.secret_key = auth.secret_key()
    app.config.update(
        AUTH=auth.credentials(),
        PERMANENT_SESSION_LIFETIME=timedelta(days=30),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("LEXICARD_COOKIE_SECURE") == "1",
    )
    # behind a reverse proxy (Caddy): take the client IP from X-Forwarded-For
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
    app.before_request(auth.require_login)
    app.register_blueprint(auth.bp)
    app.register_blueprint(bp)

    @app.context_processor
    def _auth_context():
        return {"auth_enabled": bool(app.config["AUTH"]), "current_user": session.get("user")}

    return app
