import json
from pathlib import Path
from subprocess import CompletedProcess

import pytest

from awt import codex_cli, llm


@pytest.fixture
def isolated_cli(tmp_path, monkeypatch):
    binary = tmp_path / "codex"
    binary.write_bytes(b"\x7fELF synthetic executable")
    (tmp_path / "auth.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(codex_cli.sys, "platform", "linux")
    monkeypatch.setenv("ANKIVOCAB_CODEX_BIN", str(binary))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    monkeypatch.setattr(codex_cli.shutil, "which", lambda cmd: "/usr/bin/bwrap" if cmd == "bwrap" else None)
    return tmp_path


def event(kind, text):
    return json.dumps({"type": "item.completed", "item": {"type": kind, "text": text}})


def test_codex_probe_and_card_use_chatgpt_login_and_isolation(isolated_cli, monkeypatch):
    calls = []

    def run(command, *, timeout, text=""):
        calls.append((command, timeout, text))
        if command[-2:] == ["login", "status"]:
            return CompletedProcess(command, 0, "Logged in using ChatGPT", "")
        answer = "ok" if "single word: ok" in text else json.dumps({
            "definition": "d", "importance": 5, "translation": "t", "formed_from": "f", "sentence": "s",
        })
        return CompletedProcess(command, 0, event("reasoning", "ignore") + "\n" + event("agent_message", answer), "")

    monkeypatch.setattr(codex_cli, "_run", run)
    cfg = {"llm": {"provider": "codex", "codex_model": "demo-model"}}
    assert llm.describe_word("word", cfg)["translation"] == "t"
    assert llm.test_llm(cfg) == "ok"
    for args, timeout, _ in calls:
        assert args[0] == "/usr/bin/bwrap"
        assert "--clearenv" in args and "--unshare-pid" in args and "--disable-userns" in args
        assert timeout > 0
        assert 'forced_login_method="chatgpt"' in args
        assert str(Path.cwd()) not in args and str(isolated_cli) not in args
        i = args.index("--ro-bind", args.index("/codex-cli"))
        assert args[i + 1:i + 3] == [str(isolated_cli / "auth.json"), "/private-home/auth.json"]
    for args, _, prompt in calls[1::2]:
        assert "--ignore-user-config" in args and "--ephemeral" in args and "read-only" in args
        assert 'approval_policy="never"' in args and 'web_search="disabled"' in args and 'mcp_servers={}' in args
        assert args[args.index("shell_tool") - 1] == "--disable"
        assert args[-2:] == ["--model=demo-model", "-"]
        assert prompt


def test_codex_does_not_run_without_bubblewrap(isolated_cli, monkeypatch):
    monkeypatch.setattr(codex_cli.shutil, "which", lambda cmd: None)
    monkeypatch.setattr(codex_cli, "_run", lambda *a, **kw: pytest.fail("should not invoke unsandboxed Codex"))
    with pytest.raises(codex_cli.CodexError, match="bubblewrap"):
        codex_cli.chat([], "")


def test_codex_rejects_non_chatgpt_login(isolated_cli, monkeypatch):
    def run(command, **kwargs):
        assert command[-2:] == ["login", "status"]
        return CompletedProcess(command, 0, "Logged in using an API key", "")

    monkeypatch.setattr(codex_cli, "_run", run)
    with pytest.raises(codex_cli.CodexError, match="verify a ChatGPT login"):
        codex_cli.chat([], "")


def test_codex_discards_tool_results(isolated_cli, monkeypatch):
    def run(command, **kwargs):
        output = "Logged in using ChatGPT" if command[-2:] == ["login", "status"] else event("command_execution", "unexpected")
        return CompletedProcess(command, 0, output, "")

    monkeypatch.setattr(codex_cli, "_run", run)
    with pytest.raises(codex_cli.CodexError, match="attempted to use a tool"):
        codex_cli.chat([], "")
