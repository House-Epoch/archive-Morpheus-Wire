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
