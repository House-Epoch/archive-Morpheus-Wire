"""Morpheus Wire CLI — Unified Local Command Line Interface & Agent Spine.

Enables local developers and autonomous agents (via MCP or subcommands)
to create, author, render, and inspect media projects directly on the file system.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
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
    # Subprocess tracebacks arrive colored; the creator reads plain text.
    text = re.sub(r"\x1b\[[0-9;]*m", "", str(error)).strip()
    cause = text.splitlines()[-1] if text else type(error).__name__
    if '{"error"' in cause:
        try:
            detail = json.loads(cause[cause.index('{"error"'):])["error"]
            cause = str(detail["message"])
        except (ValueError, KeyError, TypeError):
            pass
    return cause[-1000:]


RUN_BUSY_MESSAGE = ("Another run is already working on this project. Nothing was started or spent; "
                    "try again when it finishes.")
RUN_BUSY_EXIT = 3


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
    if args.authorize_media:
        # A broad command-line boolean cannot bind person consent to a payload.
        print("Paid media requires a frozen local provider job and its in-app approval card; --authorize-media cannot authorize spending.",
              file=sys.stderr)
        return 3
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
    # Moments to render again even though media exists ("all" for every one).
    requested = {m.strip() for m in (args.redo or "").split(",") if m.strip()}
    redo_all = "all" in requested
    redo = requested - {"all"}
    from contextlib import ExitStack

    from core.file_lock import advisory_path_lock

    # One run per project. Taking the lock is checked on its own: a timeout inside a stage is a failure,
    # but a held lock only means another run is already working here, and nothing of ours needs undoing.
    held = ExitStack()
    try:
        held.enter_context(advisory_path_lock(project_dir / "local_pipeline", timeout_seconds=0))
    except TimeoutError:
        if args.json:
            print(json.dumps({"ok": False, "busy": True, "stage": stage, "error": RUN_BUSY_MESSAGE}))
        else:
            print(f"Execution Error: {RUN_BUSY_MESSAGE}", file=sys.stderr)
        return RUN_BUSY_EXIT
    try:
        with held:
            if stage == "story":
                res = runner.run_stage_story(on_progress)
            elif stage == "world":
                res = runner.run_stage_world(on_progress)
            elif stage == "scenes":
                res = runner.run_stage_scenes(on_progress)
            elif stage == "shots":
                res = runner.run_stage_shots(on_progress)
            elif stage == "moodboard":
                res = asyncio.run(runner.run_moodboard(on_progress, redo=requested))
            elif stage == "references":
                res = asyncio.run(runner.run_render_references(on_progress, redo=requested))
            elif stage == "cover":
                res = asyncio.run(runner.run_cover(on_progress))
            elif stage == "frames":
                res = asyncio.run(runner.run_render_frames(on_progress, force=redo_all, redo=redo))
            elif stage == "video":
                res = asyncio.run(runner.run_render_video(on_progress, force=redo_all, redo=redo))
            elif stage == "stitch":
                res = runner.run_stitch_video(progress_callback=on_progress)
            elif stage == "voiceover":
                res = runner.run_voiceover(on_progress)
            elif stage == "clip_edit":
                res = runner.run_clip_edit(on_progress)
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


def cmd_chat(args: argparse.Namespace) -> int:
    """Director chat: history, attachments and one turn through a local CLI."""
    from pipeline.llm import director_chat as chat
    from pipeline.llm import project_chat

    try:
        if args.chat_action == "models":
            result: object = chat.catalog()
        elif args.chat_action == "use-model":
            result = chat.use_model(args.provider, args.model or "", args.effort or "")
        elif args.chat_action == "history":
            result = {"messages": chat.history(Path(args.project_dir))}
        elif args.chat_action == "open":
            result = project_chat.open_project(Path(args.project_dir), args.provider, args.model, args.effort, float(args.timeout))
        elif args.chat_action == "task":
            result = {"task": project_chat.task(Path(args.project_dir), 'add', text=args.text)}
        elif args.chat_action == "attach":
            result = {"attachments": chat.attach(Path(args.project_dir), args.files)}
        elif args.chat_action == "cover":
            result = chat.set_cover(Path(args.project_dir), args.path)
        elif args.chat_action == "cover-request":
            try:
                sys.stdin.reconfigure(encoding="utf-8")
            except Exception:
                pass
            payload = json.loads(sys.stdin.read() or "{}")
            result = chat.request_cover(Path(args.project_dir), str(payload.get("prompt") or ""),
                                        use_ingredients=payload.get("use_ingredients") is not False)
        elif args.chat_action == "record":
            result = {"message": chat.record(Path(args.project_dir), args.role, args.content, stage=args.stage or None)}
        else:
            try:
                sys.stdin.reconfigure(encoding="utf-8")
            except Exception:
                pass
            payload = json.loads(sys.stdin.read() or "{}")
            result = project_chat.send(
                Path(args.project_dir), provider_id=args.provider, model=args.model or "",
                effort=args.effort or "", text=str(payload.get("text") or ""),
                attachments=payload.get("attachments") or [], targets=payload.get("targets") or [],
                timeout=float(args.timeout), continue_turn=bool(payload.get("continue")))
    except chat.DirectorChatError as exc:
        # A refused request is an answer, not a crash: the desktop app shows it.
        print(json.dumps({"ok": False, "error": str(exc)}))
        return 0
    print(json.dumps(result if isinstance(result, dict) and "ok" in result else {"ok": True, **result}, ensure_ascii=False))
    return 0


def cmd_workspace(args: argparse.Namespace) -> int:
    """Print what the studio shows for one local project."""
    from core.project_identity import inspect_project_directory
    inspection = inspect_project_directory(args.project_dir)
    if inspection["outcome"] != "ok":
        print("Project identity could not be verified: " + inspection["error"], file=sys.stderr)
        return 1
    from pipeline.studio_view import workspace_snapshot

    snapshot = workspace_snapshot(inspection["identity"]["projectId"], Path(inspection["path"]))
    snapshot["project"]["name"] = inspection["display"]["name"]
    print(json.dumps(snapshot, default=str))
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

def cmd_boards(args: argparse.Namespace) -> int:
    """Print the Director Board plan: free, renders nothing."""
    from dataclasses import asdict
    from pipeline.directing.director_boards import board_prompt, clip_prompt, clip_seconds, plan_boards
    from pipeline.directing.story_context import load_story_context

    root = Path(args.project_dir).resolve()
    context = load_story_context(root)
    boards = plan_boards(root, context)
    if args.json:
        print(json.dumps([{**asdict(b), "clip_seconds": clip_seconds(b), "board_prompt": board_prompt(root, context, b),
                           "clip_prompt": clip_prompt(root, context, b)} for b in boards], ensure_ascii=False))
        return 0
    for b in boards:
        print(f"{b.id}  {clip_seconds(b)}s  {b.place}  moments {', '.join(b.moments)}  references {len(b.references)}")
        for shot in b.shots:
            print(f"    {shot.id} {shot.start:5.1f}-{shot.end:5.1f}s  {shot.size}, {shot.angle}: {shot.action[:90]}")
    return 0


def cmd_swap(args: argparse.Namespace) -> int:
    """Use the creator's image as a reference plate; list the plates to redo from it."""
    from pipeline.directing.story_context import load_story_context
    from pipeline.media.reference_plates import swap_plate

    root = Path(args.project_dir).resolve()
    try:
        result = swap_plate(root, load_story_context(root), args.plate_id, Path(args.image).resolve())
    except (ValueError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"ok": True, **result}))
    return 0


def cmd_prime(args: argparse.Namespace) -> int:
    """Synchronize and assemble the 5 core project documents (agent.md, project_manifest.md, etc.)."""
    from pipeline.context_primer import prepare_project_context
    project_dir = Path(args.project_dir).resolve()
    package = prepare_project_context(project_dir)
    if getattr(args, "json", False):
        print(json.dumps({
            "ok": True,
            "project_dir": str(package.project_dir),
            "agent_md": str(package.agent_md_path),
            "manifest_md": str(package.manifest_md_path),
            "transcript": str(package.transcript_path),
            "catalog_pdf": str(package.catalog_pdf_path) if package.catalog_pdf_path else None,
            "storyboard_pdf": str(package.storyboard_pdf_path) if package.storyboard_pdf_path else None,
            "priming_prompt_chars": len(package.priming_prompt),
        }, indent=2))
    else:
        print(f"[+] Primed active context for: {package.project_dir}")
        print(f"    - Agent instructions:  {package.agent_md_path.name}")
        print(f"    - Project manifest:    {package.manifest_md_path.name}")
        print(f"    - Chat transcript:     {package.transcript_path.name}")
        print(f"    - Reference catalog:   {package.catalog_pdf_path.name if package.catalog_pdf_path else 'None'}")
        print(f"    - Storyboard:          {package.storyboard_pdf_path.name if package.storyboard_pdf_path else 'None'}")
    return 0


def cmd_session(args: argparse.Namespace) -> int:
    """Launch a local CLI session inside the project directory with active context priming."""
    from pipeline.context_primer import launch_cli_session
    project_dir = Path(args.project_dir).resolve()
    return launch_cli_session(
        project_dir=project_dir,
        engine=args.engine,
        model=getattr(args, "model", "") or "",
        interactive=True,
    )



def cmd_mcp(_args: argparse.Namespace) -> int:
    """Start the Morpheus stdio MCP server."""
    from mcp.morpheus_mcp_server import main as mcp_main

    return mcp_main()


def cmd_graph_node(args: argparse.Namespace) -> int:
    """Create or update a Story Atom node (and optional edges) in the project graph."""
    from pipeline.storyatom.graph_edit import GraphEditError, upsert_node

    project_dir = Path(args.project_dir).resolve()
    fields: dict[str, object] = {}
    if getattr(args, "fields", ""):
        try:
            parsed = json.loads(args.fields)
            if isinstance(parsed, dict):
                fields.update(parsed)
        except ValueError as exc:
            print(f"Error: --fields must be valid JSON object: {exc}", file=sys.stderr)
            return 1
    if getattr(args, "name", ""):
        fields["name"] = args.name
    edges: list[dict[str, str]] = []
    for raw_edge in getattr(args, "edge", None) or []:
        to_cid, _, rel_type = str(raw_edge).partition(":")
        if to_cid.strip():
            edges.append({"from_cid": args.cid, "to_cid": to_cid.strip(), "type": rel_type.strip() or "related_to"})
    try:
        edit = upsert_node(
            project_dir,
            args.cid,
            getattr(args, "type", "") or None,
            fields,
            body=getattr(args, "body", "") or "",
            edges=edges or None,
            reason=getattr(args, "reason", "CLI graph-node") or "CLI graph-node",
        )
    except GraphEditError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    payload = {"ok": True, **edit.to_dict()}
    print(json.dumps(payload, indent=2 if not args.json else None))
    return 0


def cmd_inspect_clip(args: argparse.Namespace) -> int:
    """Extract timestamped review stills from a video clip to locate a surgical edit touchpoint."""
    from pipeline.media.video_review import VideoReviewError, inspect_video_for_edit

    project_dir = Path(args.project_dir).resolve()
    try:
        res = inspect_video_for_edit(project_dir, args.video_path, args.request or "", float(args.interval))
    except VideoReviewError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"ok": True, **res}, indent=2 if not args.json else None))
    return 0


def cmd_edit_clip(args: argparse.Namespace) -> int:
    """Plan or execute a surgical video clip edit (trim -> Seedance 2.5 -> splice)."""
    from pipeline.media.clip_edit import edit_node_clip, save_pending_clip_edit

    project_dir = Path(args.project_dir).resolve()
    dry_run = bool(args.dry_run) or not bool(args.authorize_media)
    if args.authorize_media and os.environ.get("MORPHEUS_DIRECTOR_AGENT") == "1":
        print("Paid media starts only from the creator's approval in the studio; ask with request_approval.",
              file=sys.stderr)
        return 3
    if args.authorize_media:
        os.environ["MORPHEUSWIRE_LOCAL_MEDIA_AUTHORIZED"] = "1"
    spec = {
        "video_path": args.video_path,
        "output_path": args.output or "",
        "edit_instruction": args.instruction,
        "start_sec": float(args.start),
        "end_sec": float(args.end),
        "reference_images": list(args.ref or []),
        "model": args.model or "seedance_2_5",
    }
    if (project_dir / "project.json").is_file():
        save_pending_clip_edit(project_dir, spec)
    try:
        res = edit_node_clip(
            args.video_path,
            args.instruction,
            edit_start_sec=float(args.start),
            edit_end_sec=float(args.end),
            output_path=args.output or None,
            reference_images=list(args.ref or []),
            project_dir=project_dir if (project_dir / "project.json").is_file() else None,
            model=args.model or "seedance_2_5",
            dry_run=dry_run,
        )
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"ok": True, **res}, indent=2 if not args.json else None))
    return 0


def cmd_review_dialogue(args: argparse.Namespace) -> int:
    """Transcribe a rendered clip with local Whisper and verify expected dialogue lines word-for-word."""
    from pipeline.media.video_review import VideoReviewError, review_dialogue

    project_dir = Path(args.project_dir).resolve()
    try:
        res = review_dialogue(project_dir, args.video_path, list(args.line or []))
    except VideoReviewError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"ok": True, **res}, indent=2 if not args.json else None))
    return 0


def cmd_sync_audio(args: argparse.Namespace) -> int:
    """Register master audio on Track A1 and compute bar-aligned slices + 16-band onset fingerprint."""
    from pipeline.media.audio_sync import auto_slice_timeline_audio, register_master_audio

    project_dir = Path(args.project_dir).resolve()
    try:
        reg = register_master_audio(project_dir, args.audio_path, bpm=float(args.bpm))
        slices = auto_slice_timeline_audio(reg["abs_path"], bpm=float(args.bpm), target_composite_sec=float(args.chunk_sec))
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"ok": True, "track": reg, "slices_count": len(slices), "slices": slices}, indent=2 if not args.json else None))
    return 0


def cmd_adapters(args: argparse.Namespace) -> int:
    """Inspect local CLI subscriptions and the official Higgsfield CLI."""
    action = getattr(args, "adapter_action", None)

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

    if action == "higgsfield-routes":
        from pipeline.media.higgsfield_routes import HIGGSFIELD_MEDIA_ROUTES
        print(json.dumps(HIGGSFIELD_MEDIA_ROUTES) if args.json else json.dumps(HIGGSFIELD_MEDIA_ROUTES, indent=2))
        return 0

    if action == "test-llm":
        from pipeline.llm.local_cli_adapters import get_local_cli_manager
        res = get_local_cli_manager().test_adapter(args.engine)
        if args.json:
            print(json.dumps(res, indent=2))
        else:
            print(f"{res.get('display_name', args.engine)}: {'PASS' if res.get('ok') else 'FAIL'} - {res.get('message')}")
        return 0 if res.get("ok") else 1

    if action == "ensure-llm":
        from pipeline.llm.local_cli_adapters import get_local_cli_manager
        res = get_local_cli_manager().ensure_adapter(args.engine, auto_update=bool(args.update))
        if args.json:
            print(json.dumps(res, indent=2))
        else:
            print(f"{args.engine}: {'READY' if res.get('ok') else 'FAIL'} ({res.get('action')}) - {res.get('binary') or res.get('error')}")
        return 0 if res.get("ok") else 1

    if action == "cli-auth":
        from core import cli_credentials
        result = cli_credentials.status()
        print(json.dumps(result) if args.json else "\n".join(
            f"{name}: {({True: 'signed in', False: 'not signed in'}).get(info.get('signed_in'), 'unknown')} ({info.get('detail')})"
            for name, info in result["clis"].items()))
        return 0

    if action in ("save-credential", "forget-credential"):
        from core import cli_credentials
        if action == "save-credential":
            # The secret arrives on stdin only, never on the command line.
            cli_credentials.save(args.key, sys.stdin.read())
        else:
            cli_credentials.forget(args.key)
        print(json.dumps({"ok": True, "key": args.key, "store": str(cli_credentials.store_path())}))
        return 0

    print("Choose an adapters action: test-llm, ensure-llm, cli-auth, save-credential, forget-credential, higgsfield-status, "
          "higgsfield-account, higgsfield-routes.", file=sys.stderr)
    return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="morpheus",
        description="Morpheus Wire — Local Creative Pipeline CLI & Agent Interface",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # MCP server subcommand
    p_mcp = subparsers.add_parser("mcp", help="Run the Morpheus stdio MCP server")
    p_mcp.set_defaults(func=cmd_mcp)

    # Adapters Subcommands
    p_ad = subparsers.add_parser("adapters", help="Inspect local CLIs and the Higgsfield CLI")
    ad_subs = p_ad.add_subparsers(dest="adapter_action", required=False)

    p_ad_test = ad_subs.add_parser("test-llm", help="Test a local LLM CLI connection")
    p_ad_test.add_argument("engine", choices=["grok", "codex", "agy", "claude", "kimi"], help="Engine to test")
    p_ad_test.add_argument("--json", action="store_true", help="Output JSON")
    p_ad_test.set_defaults(func=cmd_adapters)

    p_ad_ensure = ad_subs.add_parser("ensure-llm", help="Auto-install or update a local CLI binary")
    p_ad_ensure.add_argument("engine", choices=["grok", "codex", "agy", "claude", "kimi", "higgsfield"], help="CLI to install/update")
    p_ad_ensure.add_argument("--update", action="store_true", help="Run vendor update recipe even if binary is present")
    p_ad_ensure.add_argument("--json", action="store_true", help="Output JSON")
    p_ad_ensure.set_defaults(func=cmd_adapters)

    p_ad_auth = ad_subs.add_parser("cli-auth", help="Sign-in state of each agent CLI (no secrets)")
    p_ad_auth.add_argument("--json", action="store_true", help="Output JSON")
    p_ad_auth.set_defaults(func=cmd_adapters)
    from core.cli_credentials import KEYS as _CREDENTIAL_KEYS
    for name, text in (("save-credential", "Save a long-lived CLI credential read from stdin"),
                       ("forget-credential", "Remove a saved CLI credential")):
        p_cred = ad_subs.add_parser(name, help=text)
        p_cred.add_argument("--key", required=True, choices=sorted(_CREDENTIAL_KEYS))
        p_cred.set_defaults(func=cmd_adapters)

    p_ad_higgs = ad_subs.add_parser("higgsfield-status", help="Inspect official Higgsfield CLI without exposing account data")
    p_ad_higgs.add_argument("--live", action="store_true", help="Read-only account connection check; no generation")
    p_ad_higgs.add_argument("--json", action="store_true", help="Output safe status JSON")
    p_ad_higgs.set_defaults(func=cmd_adapters)
    p_ad_account = ad_subs.add_parser("higgsfield-account", help="Read official Higgsfield credit balance")
    p_ad_account.add_argument("--json", action="store_true", help="Output JSON")
    p_ad_account.set_defaults(func=cmd_adapters)
    p_ad_routes = ad_subs.add_parser("higgsfield-routes", help="Read Higgsfield-only media route mapping")
    p_ad_routes.add_argument("--json", action="store_true", help="Output JSON")
    p_ad_routes.set_defaults(func=cmd_adapters)
    p_ad.set_defaults(func=cmd_adapters)

    # Prime (assemble/update 5 core context documents)
    p_prime = subparsers.add_parser("prime", help="Assemble and prime active context documents (agent.md, project_manifest.md, etc.)")
    p_prime.add_argument("project_dir", help="Path to project directory")
    p_prime.add_argument("--json", action="store_true", help="Output JSON response")
    p_prime.set_defaults(func=cmd_prime)

    # Session (launch persistent local CLI inside project directory)
    p_boards = subparsers.add_parser("boards", help="Show the Director Board plan (free; renders nothing)")
    p_boards.add_argument("project_dir")
    p_boards.add_argument("--json", action="store_true", help="Output JSON with board and clip prompts")
    p_boards.set_defaults(func=cmd_boards)

    p_swap = subparsers.add_parser("swap", help="Use an image as a reference plate and list what to redo")
    p_swap.add_argument("project_dir")
    p_swap.add_argument("plate_id", help="Person, place, prop or variant id (e.g. cast_courier, state_courier_wet)")
    p_swap.add_argument("image", help="Path to the image to use")
    p_swap.set_defaults(func=cmd_swap)

    p_graph_node = subparsers.add_parser("graph-node", help="Create or update a Story Atom node and its fields/edges live")
    p_graph_node.add_argument("project_dir")
    p_graph_node.add_argument("cid", help="Node CID (e.g. cast_elena, loc_bridge, prop_lantern)")
    p_graph_node.add_argument("--type", default="", help="Node type (cast, location, prop, world, state, age, mode, subloc, chr, dlg, rel)")
    p_graph_node.add_argument("--name", default="", help="Entity display name")
    p_graph_node.add_argument("--fields", default="", help="JSON object of authored fields")
    p_graph_node.add_argument("--body", default="", help="Extended prose description")
    p_graph_node.add_argument("--edge", action="append", default=[], help="Edge in 'to_cid:relation' format (repeatable)")
    p_graph_node.add_argument("--reason", default="CLI graph-node", help="Edit rationale")
    p_graph_node.add_argument("--json", action="store_true", help="Output compact JSON")
    p_graph_node.set_defaults(func=cmd_graph_node)

    p_inspect_clip = subparsers.add_parser("inspect-clip", help="Sample timestamped stills from a clip to locate an edit window")
    p_inspect_clip.add_argument("project_dir")
    p_inspect_clip.add_argument("video_path", help="Video clip path")
    p_inspect_clip.add_argument("--request", default="", help="Edit request description")
    p_inspect_clip.add_argument("--interval", type=float, default=1.0, help="Seconds between sampled stills (default 1.0)")
    p_inspect_clip.add_argument("--json", action="store_true", help="Output compact JSON")
    p_inspect_clip.set_defaults(func=cmd_inspect_clip)

    p_edit_clip = subparsers.add_parser("edit-clip", help="Surgical touchpoint video edit (trim -> Seedance 2.5 -> splice)")
    p_edit_clip.add_argument("project_dir")
    p_edit_clip.add_argument("video_path", help="Source video clip path")
    p_edit_clip.add_argument("--start", type=float, required=True, help="Edit window start in seconds")
    p_edit_clip.add_argument("--end", type=float, required=True, help="Edit window end in seconds")
    p_edit_clip.add_argument("--instruction", required=True, help="Frame-relative visual edit instruction")
    p_edit_clip.add_argument("--ref", action="append", default=[], help="Replacement reference plate CID or image path (repeatable)")
    p_edit_clip.add_argument("--output", default="", help="Output video path (defaults to <stem>.edited.mp4)")
    p_edit_clip.add_argument("--model", default="seedance_2_5", help="Video model ID (default seedance_2_5)")
    p_edit_clip.add_argument("--dry-run", action="store_true", help="Plan and stage pending clip edit without paid rendering")
    p_edit_clip.add_argument("--authorize-media", action="store_true", help="Authorize paid Seedance 2.5 execution")
    p_edit_clip.add_argument("--json", action="store_true", help="Output compact JSON")
    p_edit_clip.set_defaults(func=cmd_edit_clip)

    p_rev_dlg = subparsers.add_parser("review-dialogue", help="Verify spoken lines in a clip using local Whisper")
    p_rev_dlg.add_argument("project_dir")
    p_rev_dlg.add_argument("video_path", help="Video clip path")
    p_rev_dlg.add_argument("--line", action="append", required=True, help="Expected spoken line (repeatable)")
    p_rev_dlg.add_argument("--json", action="store_true", help="Output compact JSON")
    p_rev_dlg.set_defaults(func=cmd_review_dialogue)

    p_sync_aud = subparsers.add_parser("sync-audio", help="Register master track A1 and compute bar-aligned slices + 16-band onset profile")
    p_sync_aud.add_argument("project_dir")
    p_sync_aud.add_argument("audio_path", help="Audio file path")
    p_sync_aud.add_argument("--bpm", type=float, default=120.0, help="Track tempo in BPM (default 120)")
    p_sync_aud.add_argument("--chunk-sec", type=float, default=30.0, help="Target slice duration in seconds (default 30)")
    p_sync_aud.add_argument("--json", action="store_true", help="Output compact JSON")
    p_sync_aud.set_defaults(func=cmd_sync_audio)

    p_session = subparsers.add_parser("session", help="Launch a local CLI session primed with project active context")
    p_session.add_argument("project_dir", help="Path to project directory")
    p_session.add_argument("--engine", default="agy", choices=["agy", "claude", "codex", "grok", "kimi"], help="Local LLM CLI to drive")
    p_session.add_argument("--model", default="", help="Specific model ID override for the CLI")
    p_session.set_defaults(func=cmd_session)

    # Init
    p_init = subparsers.add_parser("init", help="Scaffold a new local project")
    p_init.add_argument("target_dir", nargs="?", default=None, help="Path to project directory (optional; defaults to projects/<slug>)")
    p_init.add_argument("--name", help="Human-readable project title")
    p_init.add_argument("--scope", default="film", choices=["film", "short_story", "comic", "trailer", "music_video"])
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

    # Run
    p_run = subparsers.add_parser("run", help="Execute an authoring or rendering stage")
    p_run.add_argument("project_dir", help="Path to project directory")
    p_run.add_argument(
        "--stage",
        required=True,
        choices=["story", "world", "scenes", "shots", "moodboard", "references", "cover", "frames", "video", "voiceover", "clip_edit", "stitch", "all"],
        help="Stage to execute",
    )
    p_run.add_argument("--json", action="store_true", help="Stream progress events as JSON lines")
    p_run.add_argument("--redo", default="", help="References, boards or video: comma-separated ids to render again, or 'all'")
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

    # Director chat (one running conversation per local project)
    p_chat = subparsers.add_parser("chat", help="Director chat for a local project")
    chat_subs = p_chat.add_subparsers(dest="chat_action", required=True)
    chat_subs.add_parser("models", help="List installed chat CLIs and their models")
    p_chat_use = chat_subs.add_parser("use-model", help="Use this CLI and model for everything: chat, Story Atom, directors")
    p_chat_use.add_argument("--provider", required=True)
    p_chat_use.add_argument("--model", default="")
    p_chat_use.add_argument("--effort", default="")
    p_chat_hist = chat_subs.add_parser("history", help="Print the project's chat transcript")
    p_chat_hist.add_argument("project_dir")
    p_chat_open = chat_subs.add_parser("open", help="Resume pending project conversation tasks")
    p_chat_open.add_argument("project_dir")
    p_chat_open.add_argument("--provider", default="")
    p_chat_open.add_argument("--model", default="")
    p_chat_open.add_argument("--effort", default="")
    p_chat_open.add_argument("--timeout", default="600")
    p_chat_task = chat_subs.add_parser("task", help="Queue durable work for the next project open")
    p_chat_task.add_argument("project_dir")
    p_chat_task.add_argument("--text", required=True)
    p_chat_att = chat_subs.add_parser("attach", help="Copy files into the project's DropBox")
    p_chat_att.add_argument("project_dir")
    p_chat_att.add_argument("files", nargs="+")
    p_chat_cover = chat_subs.add_parser("cover", help="Use a project image as the shelf cover")
    p_chat_cover.add_argument("project_dir")
    p_chat_cover.add_argument("path", help="Image path relative to the project")
    p_chat_cover_req = chat_subs.add_parser("cover-request",
                                            help="Save what the next cover stage renders; reads {prompt, use_ingredients} JSON on stdin")
    p_chat_cover_req.add_argument("project_dir")
    p_chat_rec = chat_subs.add_parser("record", help="Append a studio activity line")
    p_chat_rec.add_argument("project_dir")
    p_chat_rec.add_argument("--role", default="activity", choices=["activity", "error"])
    p_chat_rec.add_argument("--content", required=True)
    p_chat_rec.add_argument("--stage", default="", help="The pipeline stage this line reports on")
    p_chat_send = chat_subs.add_parser("send", help="Run one turn; reads {text, attachments, targets} JSON on stdin")
    p_chat_send.add_argument("project_dir")
    p_chat_send.add_argument("--provider", required=True, choices=["claude", "codex", "agy", "grok", "kimi"])
    p_chat_send.add_argument("--model", default="")
    p_chat_send.add_argument("--effort", default="")
    p_chat_send.add_argument("--timeout", default="600")
    p_chat.set_defaults(func=cmd_chat)

    # Settings (Local file settings in ~/.morpheuswire/settings.json)
    p_set = subparsers.add_parser("settings", help="Manage file-based settings in ~/.morpheuswire/settings.json")
    p_set.add_argument("action", nargs="?", default="get", choices=["get", "set", "path"])
    p_set.add_argument("key", nargs="?", help="Dot-notation key (e.g. servers.vitePort, llm.providerId)")
    p_set.add_argument("value", nargs="?", help="Value to set")
    p_set.add_argument("--json", action="store_true", help="Output JSON response")
    p_set.set_defaults(func=cmd_settings)

    return parser


def main(argv: list[str] | None = None) -> int:
    # Every agent CLI the engine launches signs in as the user, from their saved credentials.
    from core import cli_credentials
    cli_credentials.apply()
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
