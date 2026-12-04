import json

from awt import config as cfgmod


def test_default_config_has_no_obsidian():
    assert "obsidian" not in cfgmod.DEFAULT_CONFIG
    assert set(cfgmod.DEFAULT_CONFIG) == {"anki", "ankiweb", "llm"}
    assert cfgmod.DEFAULT_CONFIG["anki"]["backend"] == "ankiconnect"


def test_load_config_without_file_returns_defaults(tmp_config):
    cfg = cfgmod.load_config()
    assert "obsidian" not in cfg
    assert cfg["anki"]["deck"] == "Vocabulary"
    assert cfg["anki"]["model"] == "Vocabulary Basic"


def test_save_then_load_roundtrip(tmp_config):
    cfg = cfgmod.load_config()
    cfg["anki"]["deck"] = "Другая колода"
    cfgmod.save_config(cfg)
    assert tmp_config.exists()
    assert cfgmod.load_config()["anki"]["deck"] == "Другая колода"


def test_load_config_is_not_shared_mutable_state(tmp_config):
    cfgmod.load_config()["anki"]["deck"] = "mutated"
    assert cfgmod.DEFAULT_CONFIG["anki"]["deck"] == "Vocabulary"


def test_stale_obsidian_block_in_saved_file_still_loads(tmp_config, saved_config):
    saved_config({"anki": {"deck": "D"}, "obsidian": {"file_path": "/old/path.md"}})
    cfg = cfgmod.load_config()
    assert cfg["anki"]["deck"] == "D"
    assert cfg["anki"]["url"] == "http://127.0.0.1:8765"  # merged from defaults
    assert cfg["llm"]["provider"] == "ollama"


def test_corrupt_config_file_falls_back_to_defaults(tmp_config):
    tmp_config.write_text("{not json", encoding="utf-8")
    assert cfgmod.load_config() == cfgmod.DEFAULT_CONFIG


def test_save_config_creates_data_dir(tmp_path, monkeypatch):
    nested = tmp_path / "nested" / "data"
    monkeypatch.setattr(cfgmod, "DATA_DIR", nested)
    monkeypatch.setattr(cfgmod, "CONFIG_PATH", nested / "config.json")
    cfgmod.save_config({"anki": {}, "llm": {}})
    assert json.loads((nested / "config.json").read_text(encoding="utf-8")) == {
        "anki": {},
        "llm": {},
    }
