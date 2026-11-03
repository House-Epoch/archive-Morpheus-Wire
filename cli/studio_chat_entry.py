"""One project-less chat turn through a provider CLI, for the Studio operator.

stdin : {"provider": "claude", "model": "", "effort": "", "prompt": "...", "timeout": 600}
stdout: {"ok": true, "text": "..."}  or  {"ok": false, "error": "..."} (exit 2)

Reuses pipeline.llm.director_chat (PROVIDERS / run_cli); runs in an empty temp folder.

Chat is tool-less for shell/edit/filesystem: chat_command() never grants them. The Studio MCP server
(request["mcp"]) is the only tool surface; secrets reach the CLI by temp config file (claude), env vars (codex) or a
project config written into this turn's throwaway working folder (grok, kimi), never argv. agy: text-only (its MCP
config is global-only, see logs/port-lead/evidence/d3-provider-mcp.txt).
  claude : --tools "" (all built-in tools off), no MCP, permission-mode dontAsk. Guaranteed.
  codex  : --sandbox read-only, approval_policy never, ephemeral. No writes; it may still read files
           (and run read-only commands) it can reach. No flag disables its shell entirely.
  agy    : --mode plan (closest equivalent). Not guaranteed tool-free.
  grok   : --permission-mode plan plus deny rules for Bash/Write/Edit. Not guaranteed tool-free.
  kimi   : no --yolo/--auto (`kimi -p` refuses --plan: "Cannot combine --prompt with --plan"). Not guaranteed tool-free.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


ARGV_PROMPT_PROVIDERS = ("agy", "grok", "kimi")
SHIMS = (".cmd", ".bat", ".ps1")
MCP_TOOL_TIMEOUT_SEC = 330
MCP_TOOL_TIMEOUT_MS = MCP_TOOL_TIMEOUT_SEC * 1000


def _tool_timeout_sec(mcp: dict | None) -> int:
    raw = (mcp or {}).get("tool_timeout_sec")
    try:
        val = int(raw)
    except (TypeError, ValueError):
        val = MCP_TOOL_TIMEOUT_SEC
    return max(MCP_TOOL_TIMEOUT_SEC, val)


def _header_values(mcp: dict) -> dict[str, str]:
    """Header name -> value, read from the environment variables the operator set for this turn."""
    out = {}
    for name, var in (mcp.get("header_envs") or {}).items():
        value = os.environ.get(str(var))
        if value is None:
            raise ValueError(f"MCP header {name} has no value in the environment variable {var}.")
        out[str(name)] = value
    return out


def _write_private(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    try:
        path.chmod(0o600)
    except OSError:
        pass


def chat_command(provider, binary: str, model: str, effort: str, prompt: str, root: Path,
                 mcp: dict | None = None) -> tuple[list[str], str | None]:
    """Argv and stdin for one tool-less chat turn."""
    if provider.id in ARGV_PROMPT_PROVIDERS and str(binary).lower().endswith(SHIMS):
        # run_cli uses shell=True for .cmd/.bat shims, which would parse the prompt as cmd.exe input.
        raise ValueError(f"{provider.label} is installed as a {Path(binary).suffix} shim; "
                         "its prompt cannot be passed safely. Install the native executable.")
    if provider.id == "claude":
        cmd = [binary, "-p", "--output-format", "text", "--tools", "", "--strict-mcp-config",
               "--permission-mode", "dontAsk", "--no-session-persistence", "--disable-slash-commands"]
        if model:
            cmd += ["--model", model]
        if effort:
            cmd += ["--effort", effort]
        if mcp and mcp.get("config_path"):
            os.environ["MCP_TOOL_TIMEOUT"] = str(_tool_timeout_sec(mcp) * 1000)
            cmd += ["--mcp-config", str(mcp["config_path"]), "--allowedTools", "mcp__studio__*"]
        return cmd, prompt
    if provider.id == "codex":
        # --ignore-user-config and --disable apps keep the user's own MCP servers, hooks and connectors out of the turn:
        # the only tools the model sees are the Studio MCP tools below.
        cmd = [binary, "exec", "--ignore-user-config", "--disable", "apps", "--skip-git-repo-check", "--ephemeral",
               "--sandbox", "read-only", "-c", 'approval_policy="never"', "-C", str(root)]
        if model:
            cmd += ["-m", model]
        if effort:
            cmd += ["-c", f'model_reasoning_effort="{effort}"']
        if mcp and mcp.get("url"):
            cmd += ["-c", f"mcp_servers.studio.url={json.dumps(str(mcp['url']))}",
                    "-c", f"mcp_servers.studio.tool_timeout_sec={_tool_timeout_sec(mcp)}",
                    # Under approval_policy="never" codex rejects MCP tool calls that need approval ("requires approval").
                    # Pre-approve only this per-turn, secret-guarded loopback server; shell/edit stay off (read-only sandbox).
                    "-c", 'mcp_servers.studio.default_tools_approval_mode="approve"']
            envs = mcp.get("header_envs") or {}
            if envs:  # header name -> environment variable that holds the value
                table = ", ".join(f"{json.dumps(k)} = {json.dumps(v)}" for k, v in envs.items())
                cmd += ["-c", f"mcp_servers.studio.env_http_headers={{ {table} }}"]
        return cmd + ["-"], prompt
    if provider.id == "agy":
        cli_model = f"{model}-{effort}" if model and effort else (model or "flash")
        return [binary, "--model", cli_model, "--mode", "plan", "-p", prompt, "--output-format", "text"], None
    if provider.id == "grok":
        cmd = [binary, "-p", prompt, "--no-alt-screen", "--output-format", "plain", "--cwd", str(root),
               "--permission-mode", "plan"]
        for rule in ("Bash", "Write", "Edit"):
            cmd += ["--deny", rule]
        if mcp and mcp.get("url"):
            # Project-scoped server in this turn's throwaway folder (--cwd): the user's own config is never edited.
            # The operator sets GROK_FOLDER_TRUST=0 for the turn, otherwise grok skips repo-local servers.
            headers = ", ".join(f"{json.dumps(k)} = {json.dumps(v)}" for k, v in _header_values(mcp).items())
            _write_private(root / ".grok" / "config.toml",
                           '[mcp_servers.studio]\ntype = "http"\n'
                           f'url = {json.dumps(str(mcp["url"]))}\n'
                           f'tool_timeout_sec = {_tool_timeout_sec(mcp)}\n'
                           f'headers = {{ {headers} }}\n')
            cmd += ["--allow", "mcp__studio__*"]
        if model:
            cmd += ["-m", model]
        if effort:
            cmd += ["--reasoning-effort", effort]
        return cmd, None
    if provider.id == "kimi":
        # `kimi -p` refuses --plan, and its print-mode policy for shell/edit tools is not verified yet, so Studio chat
        # stays off for kimi unless the person opts in (STUDIO_KIMI_CHAT=1) after checking it on their own install.
        if os.environ.get("STUDIO_KIMI_CHAT") != "1":
            raise ValueError("kimi Studio chat is off until its tool policy is verified (set STUDIO_KIMI_CHAT=1 to opt in)")
        cmd = [binary, "-p", prompt, "--output-format", "text"]
        if mcp and mcp.get("url"):
            # Project .mcp.json in this turn's throwaway working folder; the operator sets KIMI_CODE_TRUST_WORKSPACE=1
            # for the turn, otherwise kimi skips project-level servers.
            _write_private(root / ".mcp.json", json.dumps(
                {"mcpServers": {"studio": {"type": "http", "url": str(mcp["url"]), "timeout": _tool_timeout_sec(mcp) * 1000, "headers": _header_values(mcp)}}}))
        if model:
            cmd += ["-m", model]
        return cmd, None
    raise ValueError(f"Unknown provider: {provider.id}")


def main() -> int:
    try:
        from pipeline.llm import director_chat as dc

        req = json.loads(sys.stdin.read() or "{}")
        prompt = str(req.get("prompt") or "")
        if not prompt.strip():
            raise dc.DirectorChatError("The prompt is empty.")
        provider = dc.PROVIDERS.get(str(req.get("provider") or "claude"))
        if provider is None:
            raise dc.DirectorChatError(f"Unknown provider: {req.get('provider')}")
        binary = provider.adapter().locate_binary()
        if not binary:
            raise dc.DirectorChatError(f"{provider.label} is not installed on this computer.")
        model_ids = {mid for mid, _ in provider.models}
        model = str(req.get("model") or "")
        model = model if model in model_ids else provider.models[0][0]
        effort = dc.resolve_effort(provider, str(req.get("effort") or ""))
        timeout = max(30.0, min(1800.0, float(req.get("timeout") or 600)))
        with tempfile.TemporaryDirectory(prefix="studio-chat-") as tmp:
            root = Path(tmp)
            cmd, stdin_text = chat_command(provider, binary, model, effort, prompt, root, req.get("mcp"))
            text = dc.run_cli(cmd, stdin_text, root, timeout)
        print(json.dumps({"ok": True, "text": text, "provider": provider.id, "model": model}))
        return 0
    except Exception as exc:  # fail loudly with a structured error
        print(json.dumps({"ok": False, "error": str(exc)[:600]}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
