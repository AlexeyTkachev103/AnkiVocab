import os

from awt import create_app

app = create_app()

if __name__ == "__main__":
    # localhost only by default: the config holds API keys and the AnkiWeb sync key
    app.run(host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "8000")), debug=False, threaded=True)
