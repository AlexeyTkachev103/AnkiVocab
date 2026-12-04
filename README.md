# AnkiVocab

Turn vocabulary into multilingual Anki flashcards, one word at a time. Review the AI-generated definition, usefulness score (1–10), translation, word origin, and example sentence before saving. You can edit or regenerate the result, copy its HTML, and browse and search your existing notes.

## Quick start

Install [uv](https://docs.astral.sh/uv/getting-started/installation/). From the repository root, run:

```bash
uv sync --locked
uv run --locked python app.py
```

Open <http://127.0.0.1:8000>. The project pins Python 3.13 for local development; uv can install it if needed.

### 1. Prepare an Anki deck and note type

In Anki, create a deck (for example, **Vocabulary**). Under **Tools → Manage Note Types**, create a copy of **Basic** named **Vocabulary Basic**. Rename the `Front` and `Back` fields to `Word` and `Meaning`, respectively. Keep `Word` as the first field for Anki's duplicate check, and check that the card templates use the renamed fields.

If you already have a compatible note type, use it instead. Set the exact **Deck** and **Note model** names in AnkiVocab under **Settings → Anki**. The app writes the source word to `Word` and the five formatted sections to `Meaning`; it does not create decks or note types.

### 2. Choose how to send cards to Anki

| Backend | Setup | Where the note goes |
| --- | --- | --- |
| **AnkiConnect** (default) | Install the [AnkiConnect add-on](https://ankiweb.net/shared/info/2055492159) and keep Anki Desktop running on the same machine. The default URL is `http://127.0.0.1:8765`. | Directly to your desktop collection. Use Anki Desktop's normal sync to get the note onto other devices. |
| **AnkiWeb** | First sync your prepared deck and note type from a regular Anki client. In AnkiVocab, choose **AnkiWeb → Log in & sync**. Leave **Sync server** blank for AnkiWeb, or enter your own server URL. | To a local copy of your collection via Anki's sync protocol. The app syncs before and after each push; other clients receive the note on their next sync. Anki Desktop does not need to be running. |

AnkiWeb mode does not sync media or upload an entire collection. If the sync after adding a note fails, the app reports that the note was saved locally but not uploaded. Use **Sync now** to retry. Logging out removes the local collection copy and any unsynced changes.

### 3. Configure an AI provider

| Provider | Default model | Default URL |
| --- | --- | --- |
| **Ollama (local)** | `qwen3:4b` | `http://127.0.0.1:11434` |
| **OpenRouter** | `anthropic/claude-3.5-sonnet` | `https://openrouter.ai/api/v1` |
| **Ollama Cloud** | `gpt-oss:120b` | `https://ollama.com/v1` |
| **Codex CLI** | CLI default | ChatGPT login through the local Codex CLI |
| **Claude (Anthropic API)** | Set a model ID | `https://api.anthropic.com/v1` |
| **OpenAI (ChatGPT models API)** | Set a model ID | `https://api.openai.com/v1` |
| **Gemini (Google API)** | Set a model ID | `https://generativelanguage.googleapis.com/v1beta` |
| **Custom OpenAI-compatible** | Set a model ID | Set a base URL, such as `http://127.0.0.1:1234/v1` |

Configure the provider under **Settings → AI & translation**:

- **Ollama (local):** Start Ollama and download the default model with `ollama pull qwen3:4b`.
- **Cloud APIs:** Enter a provider API key and a model ID your key can access. For OpenAI, choose a Chat Completions model that supports JSON mode. A ChatGPT subscription does not include OpenAI API access.
- **Custom OpenAI-compatible:** Enter a model ID and the API root, without `/chat/completions`. A key is optional. Use HTTPS for remote endpoints. The endpoint must return a text reply, and the model must follow the prompt to produce JSON for cards.
- **Codex CLI:** On Linux, install the standalone Codex executable and bubblewrap (`bwrap`). Sign in to Codex with ChatGPT in your terminal using file-based credential storage (`auth.json` in `CODEX_HOME`, normally `~/.codex`). If `codex` on `PATH` is a launcher, set `ANKIVOCAB_CODEX_BIN` to the absolute path of the native executable. AnkiVocab runs Codex in a private filesystem with no access to the project or Anki data, skips user configuration and tools, and mounts the login file read-only. Sign in again in your terminal if credentials need refreshing. Codex will not run without the sandbox and still sends prompts to OpenAI.

Codex, Claude, OpenAI, and custom endpoints use the model’s default temperature.

In the same section, choose **Translate from** and **Translate to**. English → Russian is the default. Either dropdown offers 28 languages, including Mandarin Chinese, Hindi, Spanish, Arabic, French, and Japanese. The definition, word origin, and example are generated in the source language; the translation is generated in the target language. Translation quality depends on your model and language pair.

Save settings, then use the **test** buttons on the **Words** page to check both connections.

### 4. Preview and push a word

Go to **Words**, enter a word in your source language, and click **Preview**. Review the generated content, especially the word origin, which can be wrong. Click **Push to Anki** when ready. The app checks for duplicate words in your deck, regardless of translation language, and shows the note ID on success. Use **Browse** to find the note.

## Privacy and local data

- **AI requests:** The selected provider receives the entered word and a generation prompt, not your Anki collection. Use a local Ollama URL if you want to keep those requests on your machine.
- **Anki sync:** AnkiWeb mode keeps a local copy of your collection in `data/collection.anki2` and syncs collection data to AnkiWeb or the server you configure. The AnkiWeb password is used to sign in and is not stored.
- **Local secrets:** `data/config.json` can contain AI API keys and an AnkiWeb sync key in plain text. The default data directory also holds the session signing key. Keep it private; do not commit it, upload it, or use real account data in screenshots. Set `DATA_DIR` to store runtime data elsewhere.
- **Network access:** The app listens only on `127.0.0.1` by default and is meant for private, single-user use. Do not expose it directly to the internet. See [`.env.example`](.env.example) for startup settings and the optional app login.

## Tests

```bash
uv run --locked python -m pytest -q
```

Tests mock the AI providers and AnkiConnect. AnkiWeb integration tests run against a temporary local sync server and do not need an AnkiWeb account.

## License

AnkiVocab is licensed under the [MIT License](LICENSE).
