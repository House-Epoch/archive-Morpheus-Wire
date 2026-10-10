"""Morpheus Wire CLI — Unified Local Command Line Interface & Agent Spine.

Enables local developers and autonomous agents (via MCP or subcommands)
to create, author, render, and inspect media projects directly on the file system.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

# Configure utf-8 encoding for standard output on Windows
if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

# Add repo root to sys.path
REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core.local_project import LocalProject


def cmd_init(args: argparse.Namespace) -> int:
    """Initialize a new local Morpheus project."""
    target_dir = None
    if args.target_dir and str(args.target_dir).strip().lower() not in ("none", "null", "undefined", "auto", ""):
        target_dir = Path(args.target_dir).resolve()

    script_text = ""
    prompt = args.prompt or ""
    if getattr(args, "prompt_stdin", False):
        prompt = sys.stdin.read(1024 * 1024 + 1)
        if len(prompt.encode("utf-8")) > 1024 * 1024:
            print("Story source exceeds the 1 MiB local input limit.", file=sys.stderr)
            return 2
    if args.script:
        script_path = Path(args.script).resolve()
        if not script_path.is_file():
            print(f"Error: Script file not found: {script_path}", file=sys.stderr)
            return 1
        script_text = script_path.read_text(encoding="utf-8")

    project = LocalProject.initialize(
        target_dir=target_dir,
        name=args.name or (target_dir.name if target_dir else "Untitled Project"),
        scope=args.scope,
        media_style=args.style,
        aspect_ratio=args.aspect_ratio,
        creative_freedom=args.freedom,
        source_text=script_text,
        raw_prompt=prompt,
    )

    if args.json:
        summary = project.get_summary()
        summary["ok"] = True
        print(json.dumps(summary, indent=2))
    else:
        print(f"[+] Project initialized at: {project.root}")
        print(f"    Name:  {project.get_manifest().name}")
        print(f"    Scope: {project.get_manifest().scope}")
        print(f"    Style: {project.get_manifest().media_style}")
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    """Display project status and graph statistics."""
    project_dir = Path(args.project_dir).resolve()
    project = LocalProject(project_dir)
    if not project.exists():
        print(f"Error: No Morpheus project found at {project_dir}", file=sys.stderr)
        return 1

    summary = project.get_summary()
    if args.json:
        print(json.dumps(summary, indent=2))
        return 0

    print("==================================================")
    print(f"  [Project] {summary['name']} ({summary['scope']})")
    print(f"  [Path]    {summary['root']}")
    print(f"  [Phase]   {summary['current_phase']}")
    print("--------------------------------------------------")
    print("  Story Graph:")
    print(f"    Total Nodes: {summary['story'].get('total_nodes', 0)}")
    print(f"    Characters:  {summary['story']['characters']}")
    print(f"    Locations:   {summary['story']['locations']}")
    print(f"    Props:       {summary['story'].get('props', 0)}")
    print(f"    Events (Chr):{summary['story'].get('events', 0)}")
    print(f"    Dialogues:   {summary['story'].get('dialogues', 0)}")
    print(f"    Scenes:      {summary['story']['scenes']}")
    print(f"    Beats:       {summary['story']['beats']}")
    print("  Media Assets:")
    print(f"    Frames:     {summary['media']['frames']}")
    print(f"    Videos:     {summary['media']['videos']}")
    print("  Phases:")
    for phase, info in summary["phases"].items():
        st = info.get("status", "pending")
        print(f"    * {phase:<10}: {st}")
    print("==================================================")
    return 0


def cmd_rebuild(args: argparse.Namespace) -> int:
    """Rebuild SQLite indexes (store.db and project.sqlite3) from canonical project files."""
    project_dir = Path(args.project_dir).resolve()
    project = LocalProject(project_dir)
    if not project.exists():
        print(f"Error: No Morpheus project found at {project_dir}", file=sys.stderr)
        return 1

    result = project.rebuild_all_indexes()
    if args.json:
        print(json.dumps({"ok": True, **result}, indent=2))
    else:
        print(f"[+] Rebuilt SQLite indexes from canonical project files for: {project.root}")
        print(f"    store.db:         {result['store_db']}")
        print(f"    project.sqlite3:  {result['project_sqlite3']}")
        summary = result["summary"]
        print(f"    Story Nodes:      {summary['story']['total_nodes']}")
        print(f"    Characters:       {summary['story']['characters']}")
        print(f"    Locations:        {summary['story']['locations']}")
        print(f"    Props:            {summary['story']['props']}")
    return 0


def _local_failure_message(error: object) -> str:
    text = str(error).strip()
    cause = text.splitlines()[-1] if text else type(error).__name__
    if '{"error"' in cause:
        try:
            detail = json.loads(cause[cause.index('{"error"'):])["error"]
            cause = str(detail["message"])
        except (ValueError, KeyError, TypeError):
            pass
    return cause[-1000:]


def cmd_run(args: argparse.Namespace) -> int:
    """Run an authoring or rendering stage against a project."""
    from pipeline.local_runner import LocalPipelineRunner, LocalRunnerError
    project_dir = Path(args.project_dir).resolve()
    override_values = (args.test_provider, args.test_model, args.test_effort)
    if any(override_values) and not all(override_values):
        print("All three ephemeral test model fields are required together.", file=sys.stderr)
        return 2
    model_override = ({"providerId": args.test_provider, "modelId": args.test_model,
                       "reasoningEffort": args.test_effort} if all(override_values) else None)
    try:
        runner = LocalPipelineRunner(project_dir, outline_model_override=model_override,
                                     media_authorized=bool(args.authorize_media))
    except LocalRunnerError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    def on_progress(msg: str, percent: int) -> None:
        if args.json:
            print(json.dumps({"event": "progress", "message": msg, "percent": percent}), flush=True)
        else:
            print(f"[{percent:>3}%] {msg}", flush=True)

    stage = args.stage.lower()
    try:
        from core.file_lock import advisory_path_lock
        with advisory_path_lock(project_dir / "local_pipeline", timeout_seconds=0):
            if stage == "world":
                res = runner.run_stage_world(on_progress)
            elif stage == "scenes":
                res = runner.run_stage_scenes(on_progress)
            elif stage == "shots":
                res = runner.run_stage_shots(on_progress)
            elif stage == "references":
                res = asyncio.run(runner.run_render_references(on_progress))
            elif stage == "frames":
                res = asyncio.run(runner.run_render_frames(on_progress))
            elif stage == "video":
                res = asyncio.run(runner.run_render_video(on_progress))
            elif stage == "stitch":
                res = runner.run_stitch_video(progress_callback=on_progress)
            elif stage == "all":
                res = asyncio.run(runner.run_full_pipeline(on_progress))
            else:
                print(f"Error: Unknown stage '{stage}'", file=sys.stderr)
                return 1
        if args.json:
            print(json.dumps({"ok": True, **res}))
        else:
            print(" Stage execution completed successfully.")
        return 0
    except Exception as exc:
        if args.json:
            print(json.dumps({"ok": False, "stage": stage, "error": _local_failure_message(exc)}))
        else:
            print(f"Execution Error: {exc}", file=sys.stderr)
        return 2


def cmd_local_run_state(args: argparse.Namespace) -> int:
    """Read durable phase state or finalize a stopped, matching local run."""
    from core.file_lock import advisory_path_lock
    project = LocalProject(Path(args.project_dir).resolve())
    if not project.exists():
        raise ValueError("Open an initialized local project first.")
    if args.run_id:
        with advisory_path_lock(project.root / "local_pipeline", timeout_seconds=5):
            manifest = project.get_manifest()
            for stage, phase in manifest.phases.items():
                if phase.get("status") == "running" and phase.get("details", {}).get("run_id") == args.run_id:
                    project.update_phase(stage, args.outcome,
                        error="Local process stopped before completion. Existing authored data was preserved.",
                        details=phase.get("details"))
                    if stage == "world":
                        from core.local_workspace_registry import finish_outline_run
                        database = Path(os.environ.get("MORPHEUS_LOCAL_WORKSPACE_DB") or
                            (Path.home() / ".morpheuswire" / "local_workspace.sqlite3"))
                        finish_outline_run(database, args.run_id, args.outcome, "Local process stopped before completion.")
            # The registry may have committed before the manifest write failed.
            # Finalize only this project's matching run after acquiring its lock.
            from core.local_workspace_registry import get_outline_run_state, finish_outline_run
            database = Path(os.environ.get("MORPHEUS_LOCAL_WORKSPACE_DB") or
                (Path.home() / ".morpheuswire" / "local_workspace.sqlite3"))
            outline = get_outline_run_state(database, project.root)
            if outline and outline.get("runId") == args.run_id and outline.get("state") == "running":
                finish_outline_run(database, args.run_id, args.outcome, "Local process stopped before completion.")
    manifest = project.get_manifest()
    phases = {name: {**value, "error": _local_failure_message(value["error"]) if value.get("error") else None}
              for name, value in manifest.phases.items()}
    print(json.dumps({"project_id": manifest.id, "phases": phases}))
    return 0


def cmd_question(args: argparse.Namespace) -> int:
    """Run interactive discovery questionnaire for a project."""
    from dataclasses import asdict
    from core.questionnaire import QuestionnaireManager
    project_dir = Path(args.project_dir).resolve()
    qm = QuestionnaireManager(project_dir)
    state = qm.load()

    if args.json:
        print(json.dumps(asdict(state), indent=2))
        return 0

    print("==================================================")
    print("   Morpheus Creative Discovery Questionnaire")
    print("==================================================")
    
    premise = input(f"1. What is the story/premise? [{state.premise or 'None'}]: ").strip()
    if premise:
        state.premise = premise

    scope = input(f"2. Media format (film, short_story, comic, trailer) [{state.media_scope}]: ").strip()
    if scope:
        state.media_scope = scope

    style = input(f"3. Visual style (e.g. live_clear, anime, neo_noir) [{state.visual_style}]: ").strip()
    if style:
        state.visual_style = style

    ratio = input(f"4. Aspect ratio (16:9, 9:16, 2.39:1, 4:3) [{state.aspect_ratio}]: ").strip()
    if ratio:
        state.aspect_ratio = ratio

    refs = input("5. Any visual reference image paths (comma-separated)? ").strip()
    if refs:
        ref_list = [r.strip() for r in refs.split(",") if r.strip()]
        state.user_references.extend(ref_list)

    qm.save(state)
    print("\n[+] Questionnaire saved to questionnaire.json")
    return 0


def cmd_answer(args: argparse.Namespace) -> int:
    """Programmatically submit questionnaire answers for autonomous agents."""
    from dataclasses import asdict
    from core.questionnaire import QuestionnaireManager
    project_dir = Path(args.project_dir).resolve()
    qm = QuestionnaireManager(project_dir)
    updated = qm.update_answers(
        premise=args.premise,
        media_scope=args.scope,
        visual_style=args.style,
        aspect_ratio=args.aspect_ratio,
        creative_freedom=args.freedom,
        approved=args.approve if args.approve is not None else None,
    )
    if args.json:
        print(json.dumps(asdict(updated), indent=2))
    else:
        print("[+] Questionnaire answers updated successfully.")
    return 0


def cmd_mcp(args: argparse.Namespace) -> int:
    """Start the Model Context Protocol stdio server."""
    from mcp.morpheus_mcp_server import MorpheusMCPServer
    server = MorpheusMCPServer()
    asyncio.run(server.handler.run_stdio())
    return 0


def cmd_workspace(args: argparse.Namespace) -> int:
    """Build and output WorkspaceSnapshot JSON for a local project directory."""
    from core.project_identity import inspect_project_directory
    inspection = inspect_project_directory(args.project_dir)
    if inspection["outcome"] != "ok":
        print("Project identity could not be verified: " + inspection["error"], file=sys.stderr)
        return 1
    project_dir = Path(inspection["path"])
    project_id = inspection["identity"]["projectId"]
    from contextlib import redirect_stdout
    # Existing projection helpers may log while importing or reading. Keep the
    # IPC stdout channel a single JSON document, with diagnostics on stderr.
    with redirect_stdout(sys.stderr):
        from web.workspace_snapshot import build_workspace_snapshot
        snapshot = build_workspace_snapshot(project_id, project_dir)
    if snapshot.get("_incomplete"):
        print("The saved workspace could not be assembled. Keep the project intact for recovery.", file=sys.stderr)
        return 1
    if not isinstance(snapshot.get("project"), dict) or snapshot["project"].get("id") != project_id:
        print("Workspace identity does not match the selected project.", file=sys.stderr)
        return 1
    snapshot["project"]["name"] = inspection["display"]["name"]
    print(json.dumps(snapshot, default=str))
    return 0


def cmd_config(args: argparse.Namespace) -> int:
    """Manage local credentials and configuration in ~/.morpheuswire/credentials.json."""
    from core.credentials import load_credentials, save_credentials, get_credentials_path

    if args.action == "list" or not args.action:
        creds = load_credentials()
        safe = {}
        for k, v in creds.items():
            if len(v) > 8:
                safe[k] = f"{v[:4]}...{v[-4:]}"
            else:
                safe[k] = "***"
        if args.json:
            print(json.dumps(safe, indent=2))
        else:
            print(f"Credentials file: {get_credentials_path()}")
            for k, v in safe.items():
                print(f"  {k}: {v}")
        return 0

    if args.action == "get":
        if not args.key:
            print("Error: Missing key name", file=sys.stderr)
            return 1
        creds = load_credentials()
        val = creds.get(args.key, "")
        if args.json:
            print(json.dumps({args.key: val}))
        else:
            print(val)
        return 0

    if args.action == "set":
        if not args.key or args.value is None:
            print("Error: Key and value required for config set", file=sys.stderr)
            return 1
        save_credentials({args.key: args.value})
        if args.json:
            print(json.dumps({"ok": True, "key": args.key}))
        else:
            print(f"Saved {args.key} to {get_credentials_path()}")
        return 0

    return 0


def cmd_settings(args: argparse.Namespace) -> int:
    """Manage local file settings in ~/.morpheuswire/settings.json."""
    from core.local_settings import load_settings, save_settings, get_settings_path, get_nested_setting, set_nested_setting

    action = getattr(args, "action", "get") or "get"
    if action == "path":
        p = str(get_settings_path())
        if getattr(args, "json", False):
            print(json.dumps({"path": p}))
        else:
            print(p)
        return 0

    if action == "get":
        key = getattr(args, "key", None)
        if key:
            val = get_nested_setting(key)
            if getattr(args, "json", False):
                print(json.dumps({key: val}))
            else:
                print(val if val is not None else "")
        else:
            s = load_settings()
            print(json.dumps(s, indent=2))
        return 0

    if action == "set":
        key = getattr(args, "key", None)
        val = getattr(args, "value", None)
        if not key or val is None:
            print("Error: key and value required for settings set", file=sys.stderr)
            return 1
        updated = set_nested_setting(key, val)
        saved_val = get_nested_setting(key, updated)
        if getattr(args, "json", False):
            print(json.dumps({"ok": True, "key": key, "value": saved_val, "settings": updated}))
        else:
            print(f"Updated {key} = {saved_val}")
        return 0

    return 0



def cmd_auth(args: argparse.Namespace) -> int:
    """Sync credentials and licenses from Morpheus Wire cloud services."""
    import urllib.request
    from core.credentials import save_credentials

    cloud_url = args.url or os.getenv("MORPHEUSWIRE_CLOUD_URL", "http://localhost:8000")
    token = args.token or os.getenv("MORPHEUSWIRE_CLOUD_TOKEN")

    req_url = f"{cloud_url.rstrip('/')}/api/keys/provision"
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    try:
        req = urllib.request.Request(req_url, headers=headers)
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            if isinstance(data, dict) and "keys" in data:
                save_credentials(data["keys"])
                if args.json:
                    print(json.dumps({"ok": True, "synced": list(data["keys"].keys())}))
                else:
                    print(f"Successfully synced {len(data['keys'])} credentials from cloud service.")
                return 0
            else:
                print(f"Unexpected response format: {data}", file=sys.stderr)
                return 1
    except Exception as exc:
        print(f"Cloud sync error: {exc}", file=sys.stderr)
        return 1


def cmd_adapters(args: argparse.Namespace) -> int:
    """Manage and inspect local CLI subscriptions and Higgsfield MCP settings."""
    from pipeline.llm.local_cli_adapters import get_local_cli_manager
    from pipeline.media.higgsfield_mcp_adapter import get_higgsfield_mcp_adapter

    mgr = get_local_cli_manager()
    mcp = get_higgsfield_mcp_adapter()

    action = getattr(args, "adapter_action", "status")

    if action == "higgsfield-status":
        from pipeline.media.higgsfield_cli_adapter import HiggsfieldCLIAdapter
        status = HiggsfieldCLIAdapter().status(live=args.live)
        print(json.dumps(status) if args.json else status["message"])
        return 0

    if action == "higgsfield-account":
        from pipeline.media.higgsfield_cli_adapter import HiggsfieldCLIAdapter
        result = HiggsfieldCLIAdapter().account_status()
        print(json.dumps(result) if args.json else f"Credits: {result['credits']}")
        return 0

    if action == "higgsfield-cost":
        from pipeline.media.higgsfield_cli_adapter import HiggsfieldCLIAdapter
        extra_args = []
        for flag, value in (("--variant", args.variant), ("--resolution", args.resolution), ("--bitrate_mode", args.bitrate_mode), ("--duration", args.duration), ("--image-references", args.image_references), ("--mode", args.mode)):
            if value is not None:
                extra_args.extend([flag, str(value)])
        result = HiggsfieldCLIAdapter().estimate_cost(model=args.model, prompt=args.prompt, extra_args=extra_args)
        print(json.dumps(result) if args.json else f"Estimated credits: {result['credits']}")
        return 0

    if action == "higgsfield-routes":
        from pipeline.media.higgsfield_routes import HIGGSFIELD_MEDIA_ROUTES
        print(json.dumps(HIGGSFIELD_MEDIA_ROUTES) if args.json else json.dumps(HIGGSFIELD_MEDIA_ROUTES, indent=2))
        return 0

    if action == "status":
        live = getattr(args, "live", False)
        statuses = mgr.get_all_statuses(live_test=live)
        if live:
            mcp_conn = mcp.test_connection()
            statuses["media_mcp_status"] = mcp_conn.to_dict()
        else:
            statuses["media_mcp_status"] = {
                "enabled": mcp.is_enabled(),
                "transport": mcp.get_transport(),
                "connected": False,
                "message": "Run with --live or 'adapters test-mcp' to probe connection",
            }

        if args.json:
            print(json.dumps(statuses, indent=2))
            return 0

        print("==================================================")
        print("  Morpheus Wire — Local Subscriptions & Adapters")
        print("==================================================")
        print(f"  Preferred LLM Engine: {statuses['preferred_engine'].upper()}")
        print("\n  [LLM Reasoning CLIs ($0 API Cost)]")
        for key, a in statuses["adapters"].items():
            status_mark = "✔" if a["authenticated"] else ("!" if a["installed"] else "✘")
            active_mark = " [ACTIVE]" if a["active"] else ""
            print(f"    [{status_mark}] {a['display_name']}{active_mark}")
            print(f"        Path:    {a['path'] or 'Not found'}")
            print(f"        Status:  {a['message']}")
            if a.get("latency_ms"):
                print(f"        Latency: {a['latency_ms']}ms")

        print("\n  [Media Generation — Higgsfield AI MCP]")
        m_cfg = statuses.get("media_mcp", {})
        enabled_str = "ENABLED" if m_cfg.get("enabled") else "DISABLED"
        print(f"    Status:    {enabled_str}")
        print(f"    Transport: {m_cfg.get('transport', 'stdio')}")
        if m_cfg.get("transport") == "stdio":
            print(f"    Command:   {m_cfg.get('command')}")
        else:
            print(f"    Endpoint:  {m_cfg.get('endpoint')}")
        ms = statuses.get("media_mcp_status", {})
        print(f"    Connected: {'Yes' if ms.get('connected') else 'No'}")
        if ms.get("message"):
            print(f"    Message:   {ms.get('message')}")
        if ms.get("tools"):
            print(f"    Tools:     {', '.join(ms.get('tools'))}")
        print("==================================================")
        return 0

    if action == "set-llm":
        try:
            mgr.set_preferred_engine(args.engine)
            if args.json:
                print(json.dumps({"ok": True, "preferred_engine": args.engine}))
            else:
                print(f"[+] Preferred LLM engine set to: {args.engine}")
            return 0
        except Exception as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1

    if action == "test-llm":
        engine = args.engine or mgr.get_preferred_engine()
        if engine == "auto":
            active = mgr.resolve_adapter()
            engine = active.name if active else "grok"
        res = mgr.test_adapter(engine)
        if args.json:
            print(json.dumps(res, indent=2))
        else:
            print(f"Testing {res.get('display_name', engine)}...")
            print(f"  Result:  {'PASS' if res.get('ok') else 'FAIL'}")
            print(f"  Message: {res.get('message')}")
            if res.get("latency_ms"):
                print(f"  Latency: {res.get('latency_ms')}ms")
        return 0 if res.get("ok") else 1

    if action == "config-mcp":
        enabled = None
        if args.enable:
            enabled = True
        elif args.disable:
            enabled = False
        new_cfg = mcp.update_config(
            enabled=enabled,
            transport=args.transport,
            command=args.command,
            endpoint=args.endpoint,
            image_tool=args.image_tool,
            video_tool=args.video_tool,
        )
        if args.json:
            print(json.dumps({"ok": True, "config": new_cfg}))
        else:
            print("[+] Updated Higgsfield MCP configuration:")
            for k, v in new_cfg.items():
                print(f"    {k}: {v}")
        return 0

    if action == "test-mcp":
        res = mcp.test_connection()
        if args.json:
            print(json.dumps(res.to_dict(), indent=2))
        else:
            print("Testing Higgsfield MCP Connection...")
            print(f"  Connected: {'PASS' if res.connected else 'FAIL'}")
            print(f"  Message:   {res.message}")
            if res.latency_ms:
                print(f"  Latency:   {res.latency_ms}ms")
            if res.tools:
                print(f"  Tools ({len(res.tools)}): {', '.join(res.tools)}")
        return 0 if res.connected else 1

    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="morpheus",
        description="Morpheus Wire — Local Creative Pipeline CLI & Agent Interface",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # Adapters Subcommands
    p_ad = subparsers.add_parser("adapters", help="Manage local subscriptions (Grok, Codex, Claude, Kimi, Higgsfield MCP)")
    ad_subs = p_ad.add_subparsers(dest="adapter_action", required=False)

    p_ad_status = ad_subs.add_parser("status", help="Show all local adapters status")
    p_ad_status.add_argument("--live", action="store_true", help="Perform live connectivity probes")
    p_ad_status.add_argument("--json", action="store_true", help="Output JSON")
    p_ad_status.set_defaults(func=cmd_adapters)

    p_ad_set = ad_subs.add_parser("set-llm", help="Set preferred local LLM engine")
    p_ad_set.add_argument("engine", choices=["auto", "grok", "codex", "agy", "claude", "kimi"], help="Preferred engine")
    p_ad_set.add_argument("--json", action="store_true", help="Output JSON")
    p_ad_set.set_defaults(func=cmd_adapters)

    p_ad_test = ad_subs.add_parser("test-llm", help="Test a local LLM CLI connection")
    p_ad_test.add_argument("engine", nargs="?", choices=["grok", "codex", "agy", "claude", "kimi"], help="Engine to test")
    p_ad_test.add_argument("--json", action="store_true", help="Output JSON")
    p_ad_test.set_defaults(func=cmd_adapters)

    p_ad_mcp = ad_subs.add_parser("config-mcp", help="Configure Higgsfield MCP subscription")
    p_ad_mcp.add_argument("--enable", action="store_true", help="Enable Higgsfield MCP")
    p_ad_mcp.add_argument("--disable", action="store_true", help="Disable Higgsfield MCP")
    p_ad_mcp.add_argument("--transport", choices=["stdio", "sse"], help="MCP transport protocol")
    p_ad_mcp.add_argument("--command", help="Stdio command line")
    p_ad_mcp.add_argument("--endpoint", help="SSE/HTTP URL endpoint")
    p_ad_mcp.add_argument("--image-tool", help="Custom image tool name")
    p_ad_mcp.add_argument("--video-tool", help="Custom video tool name")
    p_ad_mcp.add_argument("--json", action="store_true", help="Output JSON")
    p_ad_mcp.set_defaults(func=cmd_adapters)

    p_ad_test_mcp = ad_subs.add_parser("test-mcp", help="Test Higgsfield MCP connection")
    p_ad_test_mcp.add_argument("--json", action="store_true", help="Output JSON")
    p_ad_test_mcp.set_defaults(func=cmd_adapters)

    p_ad_higgs = ad_subs.add_parser("higgsfield-status", help="Inspect official Higgsfield CLI without exposing account data")
    p_ad_higgs.add_argument("--live", action="store_true", help="Read-only account connection check; no generation")
    p_ad_higgs.add_argument("--json", action="store_true", help="Output safe status JSON")
    p_ad_higgs.set_defaults(func=cmd_adapters)
    p_ad_account = ad_subs.add_parser("higgsfield-account", help="Read official Higgsfield credit balance")
    p_ad_account.add_argument("--json", action="store_true", help="Output JSON")
    p_ad_account.set_defaults(func=cmd_adapters)
    p_ad_cost = ad_subs.add_parser("higgsfield-cost", help="Read official Higgsfield generation estimate")
    p_ad_cost.add_argument("model")
    p_ad_cost.add_argument("--prompt", required=True)
    p_ad_cost.add_argument("--variant")
    p_ad_cost.add_argument("--resolution")
    p_ad_cost.add_argument("--bitrate_mode")
    p_ad_cost.add_argument("--duration", type=int)
    p_ad_cost.add_argument("--image-references")
    p_ad_cost.add_argument("--mode")
    p_ad_cost.add_argument("--json", action="store_true", help="Output JSON")
    p_ad_cost.set_defaults(func=cmd_adapters)
    p_ad_routes = ad_subs.add_parser("higgsfield-routes", help="Read Higgsfield-only media route mapping")
    p_ad_routes.add_argument("--json", action="store_true", help="Output JSON")
    p_ad_routes.set_defaults(func=cmd_adapters)
    p_ad.set_defaults(func=cmd_adapters)

    # Question & Answer
    p_q = subparsers.add_parser("question", help="Run interactive discovery questionnaire")
    p_q.add_argument("project_dir", help="Path to project directory")
    p_q.add_argument("--json", action="store_true", help="Output current questionnaire state as JSON")
    p_q.set_defaults(func=cmd_question)

    p_ans = subparsers.add_parser("answer", help="Programmatically submit questionnaire answers")
    p_ans.add_argument("project_dir", help="Path to project directory")
    p_ans.add_argument("--premise", help="Story premise / narrative intent")
    p_ans.add_argument("--scope", choices=["film", "short_story", "comic", "trailer"])
    p_ans.add_argument("--style", help="Visual style preset")
    p_ans.add_argument("--aspect-ratio", help="e.g. 16:9, 9:16, 2.39:1")
    p_ans.add_argument("--freedom", choices=["strict", "balanced", "creative"])
    p_ans.add_argument("--approve", action=argparse.BooleanOptionalAction, default=None)
    p_ans.add_argument("--json", action="store_true", help="Output result as JSON")
    p_ans.set_defaults(func=cmd_answer)

    # Init
    p_init = subparsers.add_parser("init", help="Scaffold a new local project")
    p_init.add_argument("target_dir", nargs="?", default=None, help="Path to project directory (optional; defaults to projects/<slug>)")
    p_init.add_argument("--name", help="Human-readable project title")
    p_init.add_argument("--scope", default="film", choices=["film", "short_story", "comic", "trailer"])
    p_init.add_argument("--style", default="live_clear", help="Media visual style preset")
    p_init.add_argument("--aspect-ratio", default="16:9")
    p_init.add_argument("--freedom", default="balanced", choices=["strict", "balanced", "creative"])
    p_init.add_argument("--script", help="Path to source screenplay/script file")
    p_prompt = p_init.add_mutually_exclusive_group()
    p_prompt.add_argument("--prompt", help="Initial story prompt/pitch")
    p_prompt.add_argument("--prompt-stdin", action="store_true", help="Read up to 1 MiB of story source from stdin")
    p_init.add_argument("--json", action="store_true", help="Output JSON response")
    p_init.set_defaults(func=cmd_init)

    # Status
    p_status = subparsers.add_parser("status", help="Query project status and story statistics")
    p_status.add_argument("project_dir", help="Path to project directory")
    p_status.add_argument("--json", action="store_true", help="Output JSON response")
    p_status.set_defaults(func=cmd_status)

    # Rebuild
    p_rebuild = subparsers.add_parser("rebuild", help="Rebuild SQLite indexes from canonical project files")
    p_rebuild.add_argument("project_dir", help="Path to project directory")
    p_rebuild.add_argument("--json", action="store_true", help="Output JSON response")
    p_rebuild.set_defaults(func=cmd_rebuild)

    # Workspace Snapshot
    p_ws = subparsers.add_parser("workspace", help="Generate full WorkspaceSnapshot JSON")
    p_ws.add_argument("project_dir", help="Path to project directory")
    p_ws.set_defaults(func=cmd_workspace)

    # Config
    p_cfg = subparsers.add_parser("config", help="Manage credentials in ~/.morpheuswire/credentials.json")
    p_cfg.add_argument("action", nargs="?", default="list", choices=["list", "get", "set"])
    p_cfg.add_argument("key", nargs="?", help="Setting/key name")
    p_cfg.add_argument("value", nargs="?", help="Value to set")
    p_cfg.add_argument("--json", action="store_true", help="Output JSON")
    p_cfg.set_defaults(func=cmd_config)

    # Auth
    p_auth = subparsers.add_parser("auth", help="Authenticate and sync keys from Morpheus Cloud")
    p_auth.add_argument("--url", help="Morpheus cloud service URL")
    p_auth.add_argument("--token", help="Bearer token for cloud authentication")
    p_auth.add_argument("--json", action="store_true", help="Output JSON")
    p_auth.set_defaults(func=cmd_auth)

    # Run
    p_run = subparsers.add_parser("run", help="Execute an authoring or rendering stage")
    p_run.add_argument("project_dir", help="Path to project directory")
    p_run.add_argument(
        "--stage",
        required=True,
        choices=["world", "scenes", "shots", "references", "frames", "video", "stitch", "all"],
        help="Stage to execute",
    )
    p_run.add_argument("--json", action="store_true", help="Stream progress events as JSON lines")
    p_run.add_argument("--test-provider", help="Ephemeral Story Atom provider override for a bounded validation run")
    p_run.add_argument("--test-model", help="Exact provider model ID for an ephemeral validation run")
    p_run.add_argument("--test-effort", help="Provider effort for an ephemeral validation run")
    p_run.add_argument("--authorize-media", action="store_true",
                       help="Explicitly authorize the configured paid media directors for this run")
    p_run.set_defaults(func=cmd_run)

    p_state = subparsers.add_parser("local-run-state", help="Read saved local stages or finalize an interrupted run")
    p_state.add_argument("project_dir")
    p_state.add_argument("--run-id", help="Only finalize a matching running phase after its process stops")
    p_state.add_argument("--outcome", choices=["cancelled", "failed"], default="failed")
    p_state.set_defaults(func=cmd_local_run_state)

    # MCP Server
    p_mcp = subparsers.add_parser("mcp", help="Run local Model Context Protocol stdio server")
    p_mcp.set_defaults(func=cmd_mcp)

    # Settings (Local file settings in ~/.morpheuswire/settings.json)
    p_set = subparsers.add_parser("settings", help="Manage file-based settings in ~/.morpheuswire/settings.json")
    p_set.add_argument("action", nargs="?", default="get", choices=["get", "set", "path"])
    p_set.add_argument("key", nargs="?", help="Dot-notation key (e.g. servers.vitePort, llm.providerId)")
    p_set.add_argument("value", nargs="?", help="Value to set")
    p_set.add_argument("--json", action="store_true", help="Output JSON response")
    p_set.set_defaults(func=cmd_settings)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    # The local runner has an explicit SQLite/filesystem configuration. Do not
    # load hosted credentials or cloud endpoints into its provider subprocesses.
    if args.func not in {cmd_init, cmd_rebuild, cmd_workspace, cmd_status, cmd_run, cmd_local_run_state}:
        from dotenv import load_dotenv
        load_dotenv(REPO_ROOT / ".env")
        load_dotenv(REPO_ROOT / ".env.local", override=True)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
