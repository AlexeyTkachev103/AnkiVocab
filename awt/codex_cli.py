"""Text-only Codex using local ChatGPT login and a private Linux filesystem."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path


class CodexError(Exception):
    pass


def _sandbox_prefix(bwrap, binary, auth):
    command = [
        bwrap, "--die-with-parent", "--new-session", "--clearenv",
        "--unshare-user", "--disable-userns", "--unshare-pid", "--unshare-ipc", "--unshare-uts",
        "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp",
        "--dir", "/private-home", "--tmpfs", "/work", "--remount-ro", "/work", "--chdir", "/work",
        "--setenv", "HOME", "/private-home", "--setenv", "CODEX_HOME", "/private-home",
        "--setenv", "PATH", "/nonexistent", "--setenv", "LANG", "C.UTF-8",
        "--ro-bind", str(binary), "/codex-cli",
        "--ro-bind", str(auth), "/private-home/auth.json",
    ]
    # The CLI talks to OpenAI over the network. Mount DNS and TLS files only,
    # not the host filesystem, user home, working directory, or app secrets.
    for path in ("/etc/resolv.conf", "/etc/hosts", "/etc/ssl/certs/ca-certificates.crt"):
        command.extend(("--ro-bind-try", path, path))
    return command + ["--", "/codex-cli"]


def _run(command, *, timeout, text=""):
    try:
        return subprocess.run(command, input=text, capture_output=True, encoding="utf-8",
                              errors="replace", timeout=timeout, check=False)
    except subprocess.TimeoutExpired as e:
        raise CodexError("Codex timed out. Try again.") from e
    except OSError as e:
        raise CodexError("Could not start the isolated Codex CLI.") from e


def chat(messages, model):
    bwrap = shutil.which("bwrap")
    binary = os.environ.get("ANKIVOCAB_CODEX_BIN") or shutil.which("codex")
    if sys.platform != "linux" or not bwrap:
        raise CodexError("Codex CLI requires Linux with a working bubblewrap (bwrap) sandbox.")
    if not binary:
        raise CodexError("Install the standalone Linux Codex CLI and put it on PATH.")
    try:
        binary = Path(binary).expanduser().resolve(strict=True)
        with binary.open("rb") as f:
            if f.read(4) != b"\x7fELF":
                raise CodexError("Set ANKIVOCAB_CODEX_BIN to the standalone Linux Codex binary, not a launcher script.")
    except OSError as e:
        raise CodexError("The standalone Codex binary could not be opened.") from e

    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").expanduser()
    auth = home / "auth.json"
    if not auth.is_file():
        raise CodexError("Sign in with ChatGPT in the Codex CLI first. File-based Codex login is required.")

    prefix = _sandbox_prefix(bwrap, binary, auth.resolve())
    auth_opts = ['-c', 'cli_auth_credentials_store="file"', '-c', 'forced_login_method="chatgpt"']
    login = _run(prefix + auth_opts + ["login", "status"], timeout=10)
    if login.returncode or "logged in using chatgpt" not in (login.stdout + login.stderr).lower():
        raise CodexError("Could not verify a ChatGPT login inside the Codex sandbox. Check bubblewrap and your Codex login.")

    command = prefix + ["exec", "--sandbox", "read-only", "--skip-git-repo-check", "--ephemeral",
                        "--ignore-user-config", "--ignore-rules", "--json"] + auth_opts
    command += ['-c', 'approval_policy="never"', '-c', 'web_search="disabled"', '-c', 'mcp_servers={}']
    for feature in ("shell_tool", "unified_exec", "shell_snapshot", "apps", "hooks", "plugins",
                    "multi_agent", "multi_agent_v2", "code_mode_host", "browser_use", "computer_use",
                    "in_app_local_automation", "view_image", "skill_search", "workspace_dependencies"):
        command.extend(("--disable", feature))
    command += ["--enable", "skip_host_skill_discovery"]
    if model:
        command.append("--model=" + model)
    prompt = "\n\n".join(message["content"] for message in messages)
    result = _run(command + ["-"], timeout=120, text=prompt)
    if result.returncode:
        raise CodexError("The isolated Codex CLI failed. Check your CLI version, ChatGPT login, and model access.")

    answer = ""
    for line in result.stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        if event.get("type") == "turn.failed":
            raise CodexError("The isolated Codex request did not complete successfully.")
        if event.get("type") != "item.completed":
            continue
        item = event.get("item")
        if not isinstance(item, dict):
            continue
        if item.get("type") == "agent_message":
            answer = item.get("text", "")
        elif item.get("type") not in ("reasoning", "todo_list", "error"):
            raise CodexError("Codex attempted to use a tool; the result was discarded.")
    if not isinstance(answer, str) or not answer.strip():
        raise CodexError("The isolated Codex CLI returned no reply.")
    return answer
