from pathlib import Path

import pytest

from cli.studio_chat_entry import chat_command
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


MCP_CLAUDE = {"url": "http://127.0.0.1:9/mcp", "config_path": "C:/tmp/studio-mcp-x.json"}
MCP_CODEX = {"url": "http://127.0.0.1:9/mcp", "header_envs": {"Authorization": "STUDIO_MCP_H0"}}
SECRET = "s3cr3t-token"


def test_claude_mcp_is_studio_only_and_keeps_tools_off():
    cmd = chat_command(dc.PROVIDERS["claude"], "BIN", "", "", "P", Path("T"), MCP_CLAUDE)[0]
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


@pytest.mark.parametrize("pid", ["agy", "grok", "kimi"])
def test_text_only_providers_ignore_mcp(pid):
    with_mcp = chat_command(dc.PROVIDERS[pid], "BIN", "", "", "P", Path("T"), MCP_CODEX)[0]
    assert with_mcp == chat_command(dc.PROVIDERS[pid], "BIN", "", "", "P", Path("T"))[0]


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
