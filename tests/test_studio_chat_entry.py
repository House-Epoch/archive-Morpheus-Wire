from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def _kimi_opt_in(monkeypatch):
    monkeypatch.setenv("STUDIO_KIMI_CHAT", "1")

from cli.studio_chat_entry import chat_command, MCP_TOOL_TIMEOUT_SEC, MCP_TOOL_TIMEOUT_MS
from pipeline.llm import director_chat as dc

FORBIDDEN = {"acceptEdits", "bypassPermissions", "workspace-write", "danger-full-access", "--yolo", "-y",
             "--dangerously-skip-permissions", "--dangerously-bypass-approvals-and-sandbox",
             "--allowedTools", "--mcp-config", "--add-dir", "Bash", "Write", "Edit"}


def argv(pid):
    return chat_command(dc.PROVIDERS[pid], "BIN", "", "medium", "PROMPT", Path("T"))[0]


def test_claude_has_no_tools_or_edit_permissions():
    cmd = argv("claude")
    assert cmd[cmd.index("--tools") + 1] == ""
    assert not FORBIDDEN & set(cmd)
    assert cmd[cmd.index("--permission-mode") + 1] == "dontAsk"


def test_codex_is_read_only_and_never_asks():
    cmd = argv("codex")
    assert cmd[cmd.index("--sandbox") + 1] == "read-only"
    assert 'approval_policy="never"' in cmd
    assert not FORBIDDEN & set(cmd)


@pytest.mark.parametrize("pid", list(dc.PROVIDERS))
def test_no_provider_gets_edit_or_bypass_flags(pid):
    cmd = argv(pid)
    assert not (FORBIDDEN - {"Bash", "Write", "Edit"}) & set(cmd)


MCP_CLAUDE = {"url": "http://127.0.0.1:9/mcp", "config_path": "C:/tmp/studio-mcp-x.json", "tool_timeout_sec": 330}
MCP_CODEX = {"url": "http://127.0.0.1:9/mcp", "header_envs": {"Authorization": "STUDIO_MCP_H0"}, "tool_timeout_sec": 330}
SECRET = "s3cr3t-token"


def test_claude_mcp_is_studio_only_and_keeps_tools_off(monkeypatch):
    monkeypatch.delenv("MCP_TOOL_TIMEOUT", raising=False)
    cmd = chat_command(dc.PROVIDERS["claude"], "BIN", "", "", "P", Path("T"), MCP_CLAUDE)[0]
    import os
    assert os.environ.get("MCP_TOOL_TIMEOUT") == str(MCP_TOOL_TIMEOUT_MS)
    assert int(os.environ["MCP_TOOL_TIMEOUT"]) >= 330_000
    assert cmd[cmd.index("--tools") + 1] == ""
    assert cmd[cmd.index("--mcp-config") + 1] == MCP_CLAUDE["config_path"]
    assert "--strict-mcp-config" in cmd
    assert cmd[cmd.index("--allowedTools") + 1] == "mcp__studio__*"
    assert not {"acceptEdits", "bypassPermissions", "Bash", "Write", "Edit"} & set(cmd)


def test_codex_mcp_keeps_read_only_and_secret_stays_in_env():
    cmd = chat_command(dc.PROVIDERS["codex"], "BIN", "", "", "P", Path("T"), MCP_CODEX)[0]
    assert cmd[cmd.index("--sandbox") + 1] == "read-only"
    joined = " ".join(cmd)
    assert 'mcp_servers.studio.url="http://127.0.0.1:9/mcp"' in joined
    assert f"mcp_servers.studio.tool_timeout_sec={MCP_TOOL_TIMEOUT_SEC}" in joined
    assert 'env_http_headers={ "Authorization" = "STUDIO_MCP_H0" }' in joined
    assert SECRET not in joined
    # approval_policy="never" rejects MCP calls unless the server is pre-approved; only the studio server is.
    assert 'mcp_servers.studio.default_tools_approval_mode="approve"' in cmd
    assert sum("default_tools_approval_mode" in a for a in cmd) == 1


def test_codex_turn_ignores_user_config_and_connectors():
    cmd = argv("codex")
    assert "--ignore-user-config" in cmd
    assert cmd[cmd.index("--disable") + 1] == "apps"
    assert not any("default_tools_approval_mode" in a for a in cmd)  # no MCP routing -> nothing pre-approved


def test_agy_stays_text_only_with_mcp():
    # agy's MCP config is global-only (~/.gemini/config/mcp_config.json); no per-invocation route exists.
    with_mcp = chat_command(dc.PROVIDERS["agy"], "BIN", "", "", "P", Path("T"), MCP_CODEX)[0]
    assert with_mcp == chat_command(dc.PROVIDERS["agy"], "BIN", "", "", "P", Path("T"))[0]


def test_grok_mcp_is_a_project_config_in_the_turn_folder_not_argv(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDIO_MCP_H0", SECRET)
    cmd = chat_command(dc.PROVIDERS["grok"], "BIN", "", "", "P", tmp_path, MCP_CODEX)[0]
    cfg = (tmp_path / ".grok" / "config.toml").read_text(encoding="utf-8")
    assert '[mcp_servers.studio]' in cfg and 'type = "http"' in cfg and 'url = "http://127.0.0.1:9/mcp"' in cfg
    assert f'tool_timeout_sec = {MCP_TOOL_TIMEOUT_SEC}' in cfg
    assert f'headers = {{ "Authorization" = "{SECRET}" }}' in cfg
    assert SECRET not in " ".join(cmd)
    assert cmd[cmd.index("--permission-mode") + 1] == "plan"
    assert [cmd[i + 1] for i, a in enumerate(cmd) if a == "--deny"] == ["Bash", "Write", "Edit"]
    assert cmd[cmd.index("--allow") + 1] == "mcp__studio__*"
    assert not {"--always-approve", "--yolo"} & set(cmd)


def test_kimi_mcp_is_a_project_mcp_json_in_the_turn_folder_not_argv(tmp_path, monkeypatch):
    import json
    monkeypatch.setenv("STUDIO_MCP_H0", SECRET)
    cmd = chat_command(dc.PROVIDERS["kimi"], "BIN", "", "", "P", tmp_path, MCP_CODEX)[0]
    cfg = json.loads((tmp_path / ".mcp.json").read_text(encoding="utf-8"))
    assert cfg == {"mcpServers": {"studio": {"type": "http", "url": MCP_CODEX["url"], "timeout": MCP_TOOL_TIMEOUT_MS, "headers": {"Authorization": SECRET}}}}
    assert SECRET not in " ".join(cmd)
    assert not {"--yolo", "-y", "--auto", "--plan"} & set(cmd)  # `kimi -p` refuses --plan


@pytest.mark.parametrize("pid", ["grok", "kimi"])
def test_grok_kimi_without_mcp_write_no_config(pid, tmp_path):
    chat_command(dc.PROVIDERS[pid], "BIN", "", "", "P", tmp_path)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("pid", ["grok", "kimi"])
def test_missing_header_env_fails_loudly(pid, tmp_path, monkeypatch):
    monkeypatch.delenv("STUDIO_MCP_H0", raising=False)
    with pytest.raises(ValueError, match="STUDIO_MCP_H0"):
        chat_command(dc.PROVIDERS[pid], "BIN", "", "", "P", tmp_path, MCP_CODEX)


META = 'a & b | c ^ d " e %PATH% < f > g\n& echo INJECTED > {canary}'


def test_prompt_with_cmd_metacharacters_arrives_byte_exact_without_running_anything(tmp_path):
    import sys
    canary = tmp_path / "canary.txt"
    prompt = META.format(canary=str(canary).replace("\\", "/"))
    script = "import sys; sys.stdout.buffer.write(sys.argv[1].encode('utf-8'))"
    out = dc.run_cli([sys.executable, "-c", script, prompt], None, tmp_path, 30)
    assert out == prompt.strip()
    assert not canary.exists()
    cmd = chat_command(dc.PROVIDERS["grok"], "BIN.EXE", "", "", prompt, Path("T"))[0]
    assert cmd[cmd.index("-p") + 1] == prompt  # one argv element, never a shell string


@pytest.mark.parametrize("pid", ["agy", "grok", "kimi"])
@pytest.mark.parametrize("shim", ["x.cmd", "x.BAT", "x.ps1"])
def test_shims_are_refused_for_argv_prompts(pid, shim):
    with pytest.raises(ValueError, match="shim"):
        chat_command(dc.PROVIDERS[pid], shim, "", "", META, Path("T"))


def test_claude_and_codex_prompts_use_stdin_even_through_shims():
    for pid in ("claude", "codex"):
        cmd, stdin = chat_command(dc.PROVIDERS[pid], "x.cmd", "", "", META, Path("T"))
        assert stdin == META and META not in cmd


def test_kimi_chat_is_off_without_opt_in(tmp_path, monkeypatch):
    monkeypatch.delenv("STUDIO_KIMI_CHAT", raising=False)
    with pytest.raises(ValueError, match="kimi Studio chat is off"):
        chat_command(dc.PROVIDERS["kimi"], "BIN", "", "", "P", tmp_path, None)
