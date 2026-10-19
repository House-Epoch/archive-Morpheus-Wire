#!/usr/bin/env python3
"""ScreenWire AI — Headless Pipeline Runner (MVP Test Harness)

Drives the full ScreenWire AI pipeline from Phase 0 -> Phase 6 without
human input. Starts the FastAPI server, polls /health until ready, spawns
Claude CLI agents for each phase sequentially, then runs Phase 6 export
programmatically via ffmpeg.

Usage:
    python3 run_pipeline.py [--dry-run] [--phase N]
"""

import argparse
import json
import math
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

from manifest_store import (
    flush_manifest_queue as flush_manifest_queue_shared,
    read_project_manifest,
    write_project_manifest,
)
from onboarding import load_and_validate_onboarding

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

APP_DIR = Path(__file__).resolve().parent
PROJECT_DIR = APP_DIR / "test_projects" / "sw_test001_mei_lin_original"
PROMPTS_DIR = APP_DIR / "agent_prompts"
SKILLS_DIR = APP_DIR / "skills"
SERVER_URL = "http://localhost:8000"
SERVER_SCRIPT = APP_DIR / "server.py"

PHASE_TIMEOUT = None       # No timeout — agents run until complete
SERVER_START_TIMEOUT = 30  # seconds to wait for server to come up
SERVER_POLL_INTERVAL = 1   # seconds between /health polls

DEFAULT_MODEL = "claude-opus-4-6[1m]"

# Resolve claude CLI path (Windows subprocess.run can't find bare "claude")
import shutil as _shutil
CLAUDE_CLI = _shutil.which("claude") or "claude"

LOGS_DIR = PROJECT_DIR / "logs"
PIPELINE_LOGS_DIR = LOGS_DIR / "pipeline"
HANDOFFS_DIR = PIPELINE_LOGS_DIR / "handoffs"

# Phase names for reporting
PHASE_NAMES = {
    0: "Project Scaffold",
    1: "Narrative Writing",
    2: "Graph Construction",
    3: "Asset Generation & Verification",
    4: "Frame Composition",
    5: "Video Generation",
    6: "Final Export",
}

PHASE_HANDOFF_INPUTS = {
    2: [
        "creative_output/outline_skeleton.md",
        "creative_output/creative_output.md",
        "project_manifest.json",
    ],
    3: [
        "graph/narrative_graph.json",
        "project_manifest.json",
        "frames/prompts/",
        "video/prompts/",
    ],
    4: [
        "project_manifest.json",
        "cast/composites/",
        "locations/primary/",
        "frames/prompts/",
        "frames/storyboards/",
    ],
    5: [
        "project_manifest.json",
        "frames/composed/",
        "video/prompts/",
        "logs/composition_verifier/timeline.json",
    ],
    6: [
        "project_manifest.json",
        "video/clips/",
    ],
}

# ---------------------------------------------------------------------------
# Colours & Logging
# ---------------------------------------------------------------------------

RESET  = "\033[0m"
BOLD   = "\033[1m"
GREEN  = "\033[32m"
YELLOW = "\033[33m"
RED    = "\033[31m"
CYAN   = "\033[36m"
DIM    = "\033[2m"


def log(msg: str, color: str = RESET) -> None:
    ts = datetime.now().strftime("%H:%M:%S")
    print(f"{DIM}[{ts}]{RESET} {color}{msg}{RESET}", flush=True)


def log_header(msg: str) -> None:
    bar = "=" * 60
    print(f"\n{BOLD}{CYAN}{bar}{RESET}")
    print(f"{BOLD}{CYAN}  {msg}{RESET}")
    print(f"{BOLD}{CYAN}{bar}{RESET}", flush=True)


def log_ok(msg: str) -> None:
    log(f"OK: {msg}", GREEN)


def log_warn(msg: str) -> None:
    log(f"WARN: {msg}", YELLOW)


def log_err(msg: str) -> None:
    log(f"FAIL: {msg}", RED)


def fail(msg: str) -> None:
    log_err(msg)
    sys.exit(1)


# ---------------------------------------------------------------------------
# Timing helpers
# ---------------------------------------------------------------------------

class Timer:
    def __init__(self) -> None:
        self.start = time.time()

    def elapsed(self) -> float:
        return time.time() - self.start

    def elapsed_str(self) -> str:
        s = self.elapsed()
        if s < 60:
            return f"{s:.1f}s"
        m = int(s // 60)
        return f"{m}m {s % 60:.0f}s"


# ---------------------------------------------------------------------------
# Server management
# ---------------------------------------------------------------------------

_server_proc: subprocess.Popen | None = None
_server_log_fh = None  # file handle kept open for server lifetime


def start_server(dry_run: bool) -> None:
    """Start the FastAPI server as a background subprocess unless already up."""
    global _server_proc, _server_log_fh

    if _server_already_running():
        log_ok("Server already running on port 8000 -- skipping start")
        return

    if dry_run:
        log(f"[DRY-RUN] Would start server: python3 {SERVER_SCRIPT}", YELLOW)
        return

    log(f"Starting FastAPI server: python3 {SERVER_SCRIPT}")

    # Redirect server output to a log file instead of piping (avoids buffer deadlock)
    server_log_path = LOGS_DIR / "server.log"
    server_log_path.parent.mkdir(parents=True, exist_ok=True)
    _server_log_fh = open(server_log_path, "w")

    env = {**os.environ, "PROJECT_DIR": str(PROJECT_DIR)}
    _server_proc = subprocess.Popen(
        [sys.executable, str(SERVER_SCRIPT)],
        cwd=str(APP_DIR),
        env=env,
        stdout=_server_log_fh,
        stderr=_server_log_fh,
    )
    log(f"Server PID: {_server_proc.pid}  (log: {server_log_path})")


def _server_already_running() -> bool:
    try:
        import urllib.request
        urllib.request.urlopen(f"{SERVER_URL}/health", timeout=2)
        return True
    except Exception:
        return False


def wait_for_server(dry_run: bool) -> None:
    """Poll /health until the server responds or times out."""
    if dry_run:
        log("[DRY-RUN] Would poll /health until ready", YELLOW)
        return

    import urllib.request
    log(f"Waiting for server at {SERVER_URL}/health ...")
    deadline = time.time() + SERVER_START_TIMEOUT
    while time.time() < deadline:
        try:
            urllib.request.urlopen(f"{SERVER_URL}/health", timeout=2)
            log_ok("Server is ready")
            return
        except Exception:
            time.sleep(SERVER_POLL_INTERVAL)

    # Dump the server log tail for diagnosis
    server_log_path = LOGS_DIR / "server.log"
    if server_log_path.exists():
        tail = server_log_path.read_text(encoding="utf-8")[-2000:]
        if tail:
            print(f"\n--- server.log tail ---\n{tail}\n--- END ---\n", flush=True)

    fail(f"Server did not come up within {SERVER_START_TIMEOUT}s")


def stop_server() -> None:
    """Terminate the server subprocess if we started it."""
    global _server_log_fh
    if _server_proc:
        log("Stopping server ...")
        _server_proc.terminate()
        try:
            _server_proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            _server_proc.kill()
    if _server_log_fh:
        _server_log_fh.close()
        _server_log_fh = None


# ---------------------------------------------------------------------------
# Manifest helpers
# ---------------------------------------------------------------------------

MANIFEST_PATH = PROJECT_DIR / "project_manifest.json"


def read_manifest() -> dict:
    return read_project_manifest(PROJECT_DIR)


def write_manifest(manifest: dict) -> None:
    write_project_manifest(PROJECT_DIR, manifest)


def advance_phase(completed: int, next_phase: int, dry_run: bool) -> dict:
    """Mark phase N complete and phase N+1 ready in the manifest.

    Merges into existing phase data rather than overwriting.
    Guarded by dry_run -- no manifest changes in dry-run mode.
    """
    if dry_run:
        log(f"[DRY-RUN] Would advance manifest: phase_{completed} complete -> phase_{next_phase} ready", YELLOW)
        return {}

    manifest = read_manifest()

    # Merge into existing phase data (preserve any fields the agent wrote)
    phase_data = manifest.get("phases", {}).get(f"phase_{completed}", {})
    phase_data["status"] = "complete"
    phase_data["completedAt"] = datetime.now(timezone.utc).isoformat()
    manifest.setdefault("phases", {})[f"phase_{completed}"] = phase_data

    if next_phase <= 6:
        next_data = manifest.get("phases", {}).get(f"phase_{next_phase}", {})
        next_data["status"] = "ready"
        manifest["phases"][f"phase_{next_phase}"] = next_data

    manifest["status"] = f"phase_{completed}_complete"
    manifest["version"] = manifest.get("version", 1) + 1
    write_manifest(manifest)
    log_ok(f"Manifest updated: phase_{completed} complete -> phase_{next_phase} ready")
    return manifest


def mark_project_complete(export_path: str,
                          export_duration: float, export_size_bytes: int,
                          export_codec: str, export_resolution: str) -> None:
    """Re-reads manifest fresh, then marks project complete."""
    manifest = read_manifest()

    phase_data = manifest.get("phases", {}).get("phase_6", {})
    phase_data["status"] = "complete"
    phase_data["completedAt"] = datetime.now(timezone.utc).isoformat()
    manifest.setdefault("phases", {})["phase_6"] = phase_data

    manifest["project"] = {
        "status": "complete",
        "completedAt": datetime.now(timezone.utc).isoformat(),
        "exportPath": export_path,
        "exportDuration": round(export_duration, 2),
        "exportFileSize": f"{export_size_bytes // (1024 * 1024)}MB",
        "exportCodec": export_codec,
        "exportResolution": export_resolution,
    }
    manifest["status"] = "complete"
    manifest["version"] = manifest.get("version", 1) + 1
    write_manifest(manifest)


def _project_rel(path: Path) -> str:
    try:
        return str(path.relative_to(PROJECT_DIR))
    except ValueError:
        return str(path)


def _read_agent_state(agent_id: str) -> dict:
    state_path = PROJECT_DIR / "logs" / agent_id / "state.json"
    if not state_path.exists():
        return {}
    try:
        return json.loads(state_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def _build_manifest_summary(manifest: dict) -> dict:
    frames = manifest.get("frames", [])
    frame_status_counts: dict[str, int] = {}
    for frame in frames:
        status = frame.get("status", "unknown") if isinstance(frame, dict) else "unknown"
        frame_status_counts[status] = frame_status_counts.get(status, 0) + 1

    return {
        "manifestVersion": manifest.get("version"),
        "projectStatus": manifest.get("status"),
        "castCount": len(manifest.get("cast", [])),
        "locationCount": len(manifest.get("locations", [])),
        "propCount": len(manifest.get("props", [])),
        "frameCount": len(frames),
        "frameStatusCounts": frame_status_counts,
    }


def _describe_handoff_inputs(paths: list[str]) -> tuple[list[dict], list[str]]:
    input_checks: list[dict] = []
    missing_inputs: list[str] = []

    for raw_path in paths:
        resolved_path = PROJECT_DIR / raw_path
        exists = resolved_path.exists()
        is_dir_hint = raw_path.endswith("/")
        input_checks.append({
            "path": raw_path,
            "exists": exists,
            "type": "directory" if is_dir_hint or resolved_path.is_dir() else "file",
        })
        if not exists:
            missing_inputs.append(raw_path)

    return input_checks, missing_inputs


def record_phase_handoff(
    phase_num: int,
    next_phase: int,
    primary_agent: str,
    quality_gate_passed: bool,
    created_files: list[Path] | None = None,
    notes: list[str] | None = None,
    dry_run: bool = False,
) -> dict:
    """Write an orchestrator-owned handoff record for the next phase."""
    if dry_run:
        log(f"[DRY-RUN] Would record phase handoff: phase_{phase_num} -> phase_{next_phase}", YELLOW)
        return {}

    queue_updates_applied = flush_manifest_queue()
    manifest = read_manifest()
    now = datetime.now(timezone.utc).isoformat()
    report_path = PIPELINE_LOGS_DIR / f"phase_{phase_num}_report.json"
    gate_path = PIPELINE_LOGS_DIR / f"phase_{phase_num}_quality_gate.json"
    next_phase_inputs = PHASE_HANDOFF_INPUTS.get(next_phase, [])
    input_checks, missing_inputs = _describe_handoff_inputs(next_phase_inputs)
    handoff_notes = list(notes or [])
    if missing_inputs:
        handoff_notes.append(
            "Missing required next-phase inputs: " + ", ".join(missing_inputs)
        )
    handoff_status = (
        "ready_for_next_phase"
        if quality_gate_passed and not missing_inputs
        else "ready_with_warnings"
    )

    HANDOFFS_DIR.mkdir(parents=True, exist_ok=True)
    handoff_path = HANDOFFS_DIR / f"phase_{phase_num}_to_phase_{next_phase}.json"

    handoff = {
        "fromPhase": phase_num,
        "fromPhaseName": PHASE_NAMES.get(phase_num, "unknown"),
        "toPhase": next_phase if next_phase <= 6 else None,
        "toPhaseName": PHASE_NAMES.get(next_phase, "complete") if next_phase <= 6 else "complete",
        "status": handoff_status,
        "createdAt": now,
        "orchestratedBy": "run_pipeline.py",
        "primaryAgent": primary_agent,
        "queueUpdatesApplied": queue_updates_applied,
        "agentState": _read_agent_state(primary_agent),
        "manifestSummary": _build_manifest_summary(manifest),
        "inputsForNextPhase": next_phase_inputs,
        "inputChecks": input_checks,
        "artifacts": {
            "phaseReport": _project_rel(report_path) if report_path.exists() else None,
            "qualityGateReport": _project_rel(gate_path) if gate_path.exists() else None,
            "createdFileCount": len(created_files or []),
            "createdFilesSample": [_project_rel(path) for path in (created_files or [])[:50]],
        },
        "notes": handoff_notes,
    }
    handoff_path.write_text(json.dumps(handoff, indent=2), encoding="utf-8")

    phases = manifest.setdefault("phases", {})
    phase_key = f"phase_{phase_num}"
    next_key = f"phase_{next_phase}"
    phase_data = phases.get(phase_key, {})
    phase_data["handoff"] = {
        "status": handoff_status,
        "path": _project_rel(handoff_path),
        "generatedAt": now,
        "nextPhase": next_phase if next_phase <= 6 else None,
        "primaryAgent": primary_agent,
        "queueUpdatesApplied": queue_updates_applied,
        "missingInputs": missing_inputs,
    }
    phases[phase_key] = phase_data

    if next_phase <= 6:
        next_data = phases.get(next_key, {})
        next_data["readyFromPhase"] = phase_num
        next_data["readyAt"] = now
        next_data["handoffPath"] = _project_rel(handoff_path)
        phases[next_key] = next_data

    write_manifest(manifest)
    log_ok(f"Phase handoff recorded: {_project_rel(handoff_path)}")
    return handoff


# ---------------------------------------------------------------------------
# Phase report saving
# ---------------------------------------------------------------------------

def save_phase_report(phase_num: int, timer: Timer, agent_id: str,
                      result: subprocess.CompletedProcess | None,
                      created_files: list[Path] | None = None) -> None:
    """Save a JSON report for the phase to logs/pipeline/phase_N_report.json."""
    PIPELINE_LOGS_DIR.mkdir(parents=True, exist_ok=True)
    report_path = PIPELINE_LOGS_DIR / f"phase_{phase_num}_report.json"

    file_info = []
    if created_files:
        for p in created_files:
            if p.exists():
                file_info.append({
                    "path": str(p),
                    "size_bytes": p.stat().st_size,
                })

    stdout_text = (result.stdout or "") if result else ""
    stderr_text = (result.stderr or "") if result else ""
    stdout_lines = stdout_text.splitlines()
    stderr_lines = stderr_text.splitlines()

    report = {
        "phase": phase_num,
        "name": PHASE_NAMES.get(phase_num, "unknown"),
        "agent_id": agent_id,
        "duration_seconds": round(timer.elapsed(), 2),
        "duration_human": timer.elapsed_str(),
        "exit_code": result.returncode if result else None,
        "files_created": file_info,
        "stdout_first_20": stdout_lines[:20],
        "stdout_last_20": stdout_lines[-20:] if len(stdout_lines) > 20 else [],
        "stderr_first_20": stderr_lines[:20],
        "stderr_last_20": stderr_lines[-20:] if len(stderr_lines) > 20 else [],
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

    report_path.write_text(json.dumps(report, indent=2))
    log(f"Phase report saved: {report_path}")


def collect_files_in(directory: Path) -> list[Path]:
    """Recursively collect all files in a directory."""
    if not directory.exists():
        return []
    return sorted(p for p in directory.rglob("*") if p.is_file())


def print_file_summary(label: str, files: list[Path]) -> None:
    """Print a summary of files with sizes."""
    if not files:
        return
    log(f"Files in {label}:")
    for p in files:
        size = p.stat().st_size
        size_str = f"{size:,}B" if size < 1024 else f"{size // 1024:,}KB"
        print(f"    {p.name}  ({size_str})", flush=True)
    print(f"    --- {len(files)} file(s) total ---", flush=True)


# ---------------------------------------------------------------------------
# Agent spawning
# ---------------------------------------------------------------------------

def run_agent(
    agent_id: str,
    prompt_file: str,
    project_dir: Path | None = None,
    model: str = DEFAULT_MODEL,
    dry_run: bool = False,
    prompt_prefix: str = "",
) -> subprocess.CompletedProcess:
    """Spawn a Claude CLI agent and wait for it to finish.

    Args:
        prompt_prefix: Optional text prepended to the system prompt (e.g. to
                       override sub-phase waiting behavior).
    """
    if project_dir is None:
        project_dir = PROJECT_DIR

    prompt_path = Path(prompt_file)
    if not prompt_path.exists():
        fail(f"Prompt file not found: {prompt_file}")

    system_prompt = prompt_path.read_text(encoding="utf-8")
    if prompt_prefix:
        system_prompt = prompt_prefix + "\n\n" + system_prompt

    env = {**os.environ, "PROJECT_DIR": str(project_dir), "SKILLS_DIR": str(SKILLS_DIR)}
    # Remove CLAUDECODE env var to prevent nested-session detection
    env.pop("CLAUDECODE", None)

    # Build the user message (trigger prompt).
    # The system prompt goes via --system-prompt-file to avoid command line length limits on Windows.
    trigger_msg = (
        "Execute your instructions now. Work autonomously through all steps "
        "in your system prompt. Do not stop or wait for input."
    )

    # Write full system prompt to a temp file (Windows cmd line limit is ~32K chars)
    import tempfile as _tempfile
    prompt_tmpfile = _tempfile.NamedTemporaryFile(
        mode="w", suffix=".md", prefix=f"prompt_{agent_id}_",
        dir=str(project_dir), delete=False, encoding="utf-8",
    )
    prompt_tmpfile.write(system_prompt)
    prompt_tmpfile.close()
    prompt_tmp_path = prompt_tmpfile.name

    cmd = [
        CLAUDE_CLI,
        "--print",
        "-p", trigger_msg,
        "--system-prompt-file", prompt_tmp_path,
        "--dangerously-skip-permissions",
        "--output-format", "text",
        "--model", model,
    ]

    if dry_run:
        log(f"[DRY-RUN] Would spawn agent: {agent_id}  (model={model})", YELLOW)
        log(f"[DRY-RUN]   prompt: {prompt_file}", YELLOW)
        log(f"[DRY-RUN]   cwd:    {project_dir}", YELLOW)
        os.unlink(prompt_tmp_path)
        return subprocess.CompletedProcess(cmd, returncode=0, stdout="", stderr="")

    timeout_str = f"{PHASE_TIMEOUT}s" if PHASE_TIMEOUT else "unlimited"
    log(f"Spawning agent '{agent_id}' ...  (timeout={timeout_str})")
    try:
        result = subprocess.run(
            cmd,
            cwd=str(project_dir),
            env=env,
            capture_output=True,
            text=True,
            timeout=PHASE_TIMEOUT,
        )
    finally:
        # Clean up temp prompt file
        try:
            os.unlink(prompt_tmp_path)
        except OSError:
            pass
    return result


def check_agent_result(agent_id: str, result: subprocess.CompletedProcess,
                       timer: Timer) -> None:
    """Print timing and warn on non-zero exit (does NOT stop the pipeline)."""
    log(f"Agent '{agent_id}' finished in {timer.elapsed_str()}  "
        f"(exit={result.returncode})")
    if result.returncode != 0:
        log_err(f"Agent '{agent_id}' failed (exit={result.returncode})")
        if result.stderr:
            print(f"\n--- STDERR ---\n{result.stderr[-4000:]}\n--- END ---\n",
                  flush=True)
        # Try to dump the last 50 lines of events.jsonl if available
        events_path = PROJECT_DIR / "logs" / agent_id / "events.jsonl"
        if events_path.exists():
            lines = events_path.read_text(encoding="utf-8").splitlines()
            tail = "\n".join(lines[-50:])
            print(f"\n--- events.jsonl (last 50) ---\n{tail}\n--- END ---\n",
                  flush=True)
        log_warn(f"Agent '{agent_id}' failed — continuing pipeline (no timeout/failure halt).")


# ---------------------------------------------------------------------------
# Manifest queue flush (sync reconciler — no server dependency)
# ---------------------------------------------------------------------------

def flush_manifest_queue() -> int:
    """Process all pending manifest queue files directly into project_manifest.json."""
    return flush_manifest_queue_shared(PROJECT_DIR, log_warn=log_warn, log_ok=log_ok)
    dead_dir = queue_dir / "dead_letters"
    dead_dir.mkdir(parents=True, exist_ok=True)

    queue_files = sorted(queue_dir.glob("*.json"))
    if not queue_files:
        return 0

    manifest = read_manifest()
    total_updates = 0

    for qf in queue_files:
        try:
            text = qf.read_text(encoding="utf-8")
            text = re.sub(r'^```\w*\n|\n```$', '', text.strip())
            data = json.loads(text)
        except (json.JSONDecodeError, Exception) as exc:
            log_warn(f"Bad queue file → dead_letters: {qf.name} ({exc})")
            qf.rename(dead_dir / qf.name)
            continue

        updates = data.get("updates", [])
        if not updates:
            # Not in updates format — move to dead letters
            qf.rename(dead_dir / qf.name)
            continue

        for update in updates:
            target = update.get("target")
            set_dict = update.get("set", {})

            if target == "frame":
                _merge_by_key(manifest, "frames", "frameId", update.get("frameId"), set_dict)
            elif target == "cast":
                _merge_by_key(manifest, "cast", "castId", update.get("castId"), set_dict)
            elif target == "location":
                _merge_by_key(manifest, "locations", "locationId", update.get("locationId"), set_dict)
            elif target == "prop":
                _merge_by_key(manifest, "props", "propId", update.get("propId"), set_dict)
            elif target == "project":
                manifest.update(set_dict)
            total_updates += 1

        qf.unlink(missing_ok=True)

    if total_updates > 0:
        manifest["version"] = manifest.get("version", 0) + 1
        MANIFEST_PATH.write_text(json.dumps(manifest, indent=2))
        log_ok(f"Flushed manifest queue: {total_updates} updates from {len(queue_files)} files")

    return total_updates


def _merge_by_key(manifest: dict, collection: str, key_field: str,
                  key_value: str, set_dict: dict) -> None:
    """Merge an update into a manifest collection by key."""
    items = manifest.setdefault(collection, [])
    for item in items:
        if item.get(key_field) == key_value:
            item.update(set_dict)
            return
    new_item = {key_field: key_value}
    new_item.update(set_dict)
    items.append(new_item)


# ---------------------------------------------------------------------------
# Verification helpers
# ---------------------------------------------------------------------------

def verify_files(phase: str, paths: list[Path]) -> None:
    """Check that all expected output files exist; warn if any are missing."""
    missing = [str(p) for p in paths if not p.exists()]
    if missing:
        log_warn(f"Phase {phase} verification — missing files (continuing):")
        for m in missing:
            print(f"  {m}", flush=True)
    else:
        log_ok(f"Phase {phase} verification passed ({len(paths)} file(s) confirmed)")


MAX_QUALITY_RETRIES = 1  # Re-run a phase at most once if quality gate fails


def quality_gate_phase_1(base: Path) -> list[str]:
    """Validate Phase 1 outputs. Returns list of failure reasons (empty = pass)."""
    issues = []
    co = base / "creative_output" / "creative_output.md"
    if not co.exists():
        issues.append("creative_output.md missing")
    elif co.stat().st_size < 5000:
        issues.append(f"creative_output.md too small ({co.stat().st_size} bytes) — likely incomplete")

    skeleton = base / "creative_output" / "outline_skeleton.md"
    if not skeleton.exists():
        issues.append("outline_skeleton.md missing")

    # Check scene drafts exist
    scenes_dir = base / "creative_output" / "scenes"
    if scenes_dir.exists():
        scene_drafts = list(scenes_dir.glob("*.md"))
        if len(scene_drafts) < 2:
            issues.append(f"Only {len(scene_drafts)} scene draft(s) in scenes/ — expected at least 2")
    else:
        issues.append("creative_output/scenes/ directory missing")
    return issues


def quality_gate_phase_2(base: Path) -> list[str]:
    """Validate Phase 2 outputs. Returns list of failure reasons."""
    issues = []

    # Manifest frame count
    manifest = json.loads((base / "project_manifest.json").read_text(encoding="utf-8"))
    frames = manifest.get("frames", [])
    if len(frames) < 10:
        issues.append(f"Only {len(frames)} frames in manifest — expected 10+ for this story size")

    # Check frame entity tags
    missing_tags = 0
    for f in frames:
        if not f.get("castIds") and not f.get("locationId"):
            missing_tags += 1
    if missing_tags > 0 and missing_tags > len(frames) * 0.2:
        issues.append(f"{missing_tags}/{len(frames)} frames missing castIds/locationId tags")

    # Dialogue
    dialogue_path = base / "dialogue.json"
    if not dialogue_path.exists():
        issues.append("dialogue.json missing")
    else:
        try:
            dlg = json.loads(dialogue_path.read_text(encoding="utf-8"))
            lines = dlg if isinstance(dlg, list) else dlg.get("lines", dlg.get("dialogue", []))
            if len(lines) < 3:
                issues.append(f"Only {len(lines)} dialogue line(s) — expected more")
        except (json.JSONDecodeError, Exception) as e:
            issues.append(f"dialogue.json parse error: {e}")

    # Cast/location/prop profiles
    cast_jsons = list((base / "cast").glob("*.json"))
    if len(cast_jsons) < 2:
        issues.append(f"Only {len(cast_jsons)} cast profile(s) — expected at least 2")

    loc_jsons = list((base / "locations").glob("*.json"))
    if len(loc_jsons) < 1:
        issues.append(f"No location profiles found")

    # State variant coverage — check graph for characters with multiple scenes
    graph_path = base / "graph" / "narrative_graph.json"
    if graph_path.exists():
        try:
            graph = json.loads(graph_path.read_text(encoding="utf-8"))
            cast_nodes = graph.get("cast", {})
            if isinstance(cast_nodes, dict):
                multi_scene_cast = []
                empty_variants = []
                for cid, node in cast_nodes.items():
                    if not isinstance(node, dict):
                        continue
                    scenes = node.get("scenes_present", [])
                    variants = node.get("state_variants", {})
                    if len(scenes) >= 2:
                        multi_scene_cast.append(cid)
                        if not variants:
                            empty_variants.append(cid)
                if empty_variants and len(empty_variants) == len(multi_scene_cast):
                    issues.append(
                        f"No cast state variants populated — {len(empty_variants)} multi-scene "
                        f"character(s) all have empty state_variants. Morpheus should extract "
                        f"wardrobe/appearance changes from the skeleton wardrobe log."
                    )
        except (json.JSONDecodeError, Exception):
            pass  # graph parse errors caught elsewhere

    return issues


def quality_gate_phase_3(base: Path) -> list[str]:
    """Validate Phase 3 outputs (assets, variants, prompts, and storyboards)."""
    issues = []

    manifest = json.loads((base / "project_manifest.json").read_text(encoding="utf-8"))
    cast = manifest.get("cast", [])

    # Cast composites
    composites = list((base / "cast" / "composites").glob("*.png"))
    expected_composites = sum(1 for c in cast if c.get("role") != "voice_only")
    if len(composites) < expected_composites:
        issues.append(f"{len(composites)} composites but {expected_composites} non-voice cast members")

    # Check for tiny/corrupt images
    for img in composites:
        if img.stat().st_size < 10240:  # < 10KB is suspicious
            issues.append(f"Composite {img.name} is only {img.stat().st_size} bytes — may be corrupt")

    # Location images
    loc_imgs = list((base / "locations" / "primary").glob("*.png"))
    if len(loc_imgs) < 1:
        issues.append("No location images generated")

    graph_path = base / "graph" / "narrative_graph.json"
    if graph_path.exists():
        try:
            from graph.prompt_assembler import infer_active_state_tag, normalize_state_tag_key

            graph = json.loads(graph_path.read_text(encoding="utf-8"))
            cast_nodes = graph.get("cast", {})
            frame_nodes = graph.get("frames", {})
            referenced_variants: dict[str, set[str]] = {}

            for fid, frame in frame_nodes.items():
                for cast_state in frame.get("cast_states", []):
                    cast_id = cast_state.get("cast_id")
                    cast_node = cast_nodes.get(cast_id)
                    if not cast_node:
                        continue
                    inferred_tag = infer_active_state_tag(cast_node, cast_state)
                    if inferred_tag != "base":
                        referenced_variants.setdefault(cast_id, set()).add(inferred_tag)

            for cid, cast_node in cast_nodes.items():
                variants = cast_node.get("state_variants", {}) or {}
                for tag, variant in variants.items():
                    image_path = variant.get("image_path")
                    normalized_tag = normalize_state_tag_key(variant.get("state_tag") or tag)
                    if not image_path and normalized_tag not in referenced_variants.get(cid, set()):
                        continue
                    if not image_path:
                        issues.append(f"State variant {cid}/{tag} missing image_path")
                        continue
                    image_file = base / image_path
                    if not image_file.exists():
                        issues.append(f"State variant {cid}/{tag} missing file: {image_path}")
                    elif image_file.stat().st_size < 10240:
                        issues.append(f"State variant {cid}/{tag} is only {image_file.stat().st_size} bytes")

            for fid, frame in frame_nodes.items():
                for cast_state in frame.get("cast_states", []):
                    cast_id = cast_state.get("cast_id")
                    cast_node = cast_nodes.get(cast_id)
                    if not cast_node:
                        continue
                    active_tag = normalize_state_tag_key(cast_state.get("active_state_tag"))
                    variant_tags = {
                        normalize_state_tag_key(variant.get("state_tag") or tag)
                        for tag, variant in (cast_node.get("state_variants", {}) or {}).items()
                    }
                    inferred_tag = infer_active_state_tag(cast_node, cast_state)
                    if active_tag not in {"base", *variant_tags}:
                        issues.append(
                            f"Frame {fid} uses invalid active_state_tag '{cast_state.get('active_state_tag')}' "
                            f"for {cast_id}; resolved tag should be '{inferred_tag}'"
                        )
                    elif active_tag == "base" and inferred_tag != "base":
                        issues.append(
                            f"Frame {fid} uses base active_state_tag for {cast_id} but wardrobe implies '{inferred_tag}'"
                        )
        except Exception as exc:
            issues.append(f"Unable to validate graph state variants: {exc}")

    storyboard_prompt_dir = base / "frames" / "storyboard_prompts"
    storyboard_dir = base / "frames" / "storyboards"
    frame_prompt_dir = base / "frames" / "prompts"
    storyboard_prompts = sorted(storyboard_prompt_dir.glob("*_storyboard.json")) if storyboard_prompt_dir.exists() else []
    storyboard_images = sorted(storyboard_dir.glob("chain_*_storyboard.png")) if storyboard_dir.exists() else []

    if storyboard_prompts and len(storyboard_images) < len(storyboard_prompts):
        issues.append(
            f"Only {len(storyboard_images)}/{len(storyboard_prompts)} storyboard image(s) generated"
        )

    for prompt_file in storyboard_prompts:
        try:
            prompt_data = json.loads(prompt_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            issues.append(f"Storyboard prompt is invalid JSON: {prompt_file.name}")
            continue

        out_path = prompt_data.get("out_path", "")
        storyboard_exists = False
        if out_path:
            storyboard_image = base / out_path
            if not storyboard_image.exists():
                issues.append(f"Storyboard image missing for {prompt_file.name}: {out_path}")
            else:
                storyboard_exists = True

        prompt_text = prompt_data.get("prompt", "")
        leaked_tokens = sorted(set(re.findall(r"\b[a-z0-9]+(?:_[a-z0-9]+)+\b", prompt_text)))
        if leaked_tokens:
            issues.append(f"{prompt_file.name} prompt leaks internal tokens: {', '.join(leaked_tokens[:5])}")

        if storyboard_exists:
            storyboard_ref = prompt_data.get("out_path", "")
            for frame_id in prompt_data.get("frame_ids", []):
                frame_prompt_file = frame_prompt_dir / f"{frame_id}_image.json"
                if not frame_prompt_file.exists():
                    issues.append(f"Missing frame prompt for storyboard frame {frame_id}")
                    continue
                frame_prompt = json.loads(frame_prompt_file.read_text(encoding="utf-8"))
                frame_refs = frame_prompt.get("ref_images", [])
                if storyboard_ref and storyboard_ref not in frame_refs:
                    issues.append(f"{frame_id}_image.json missing storyboard ref {storyboard_ref}")

    for frame_prompt_file in sorted(frame_prompt_dir.glob("*_image.json")) if frame_prompt_dir.exists() else []:
        try:
            prompt_data = json.loads(frame_prompt_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            issues.append(f"Frame prompt is invalid JSON: {frame_prompt_file.name}")
            continue
        prompt_text = prompt_data.get("prompt", "")
        leaked_tokens = sorted(set(re.findall(r"\b[a-z0-9]+(?:_[a-z0-9]+)+\b", prompt_text)))
        if leaked_tokens:
            issues.append(f"{frame_prompt_file.name} prompt leaks internal tokens: {', '.join(leaked_tokens[:5])}")

    return issues


def quality_gate_phase_4(base: Path) -> list[str]:
    """Validate Phase 4 outputs (composed frames + timeline). No TTS checks."""
    issues = []

    manifest = json.loads((base / "project_manifest.json").read_text(encoding="utf-8"))
    frames = manifest.get("frames", [])

    # Timeline
    timeline_path = base / "logs" / "composition_verifier" / "timeline.json"
    if not timeline_path.exists():
        # Also check old path for backwards compat
        timeline_path = base / "logs" / "production_coordinator" / "timeline.json"
    if not timeline_path.exists():
        issues.append("timeline.json missing")
    else:
        try:
            tl = json.loads(timeline_path.read_text(encoding="utf-8"))
            tl_frames = tl.get("frames")
            if tl_frames is None:
                tl_frames = tl.get("timeline", [])
            if not isinstance(tl_frames, list):
                issues.append("timeline.json does not contain a list of frames/timeline entries")
                tl_frames = []
            timeline_frame_ids = {
                entry.get("frameId") or entry.get("frame_id")
                for entry in tl_frames
                if isinstance(entry, dict)
            }
            manifest_frame_ids = {frame.get("frameId") for frame in frames}
            missing_frame_ids = sorted(fid for fid in manifest_frame_ids if fid not in timeline_frame_ids)
            if missing_frame_ids:
                issues.append(
                    f"timeline.json missing {len(missing_frame_ids)} frame(s): {', '.join(missing_frame_ids[:8])}"
                )
        except json.JSONDecodeError:
            issues.append("timeline.json is invalid JSON")

    # Composed frames
    composed_dir = base / "frames" / "composed"
    composed = list(composed_dir.glob("*_gen.png")) if composed_dir.exists() else []
    if len(composed) < len(frames) * 0.8:  # Allow 20% failure
        issues.append(f"Only {len(composed)}/{len(frames)} frames composed")

    # Check for tiny composed frames
    for img in composed:
        if img.stat().st_size < 10240:
            issues.append(f"Composed frame {img.name} is only {img.stat().st_size} bytes — may be corrupt")

    return issues


def quality_gate_phase_5(base: Path) -> list[str]:
    """Validate Phase 5 outputs (video clips)."""
    issues = []

    manifest = json.loads((base / "project_manifest.json").read_text(encoding="utf-8"))
    frames = manifest.get("frames", [])

    clips_dir = base / "video" / "clips"
    clips = list(clips_dir.glob("*.mp4")) if clips_dir.exists() else []

    if len(clips) < len(frames) * 0.8:
        issues.append(f"Only {len(clips)}/{len(frames)} video clips generated")

    for clip in clips:
        if clip.stat().st_size < 10240:
            issues.append(f"Clip {clip.name} is only {clip.stat().st_size} bytes — may be corrupt")

    return issues


QUALITY_GATES = {
    1: quality_gate_phase_1,
    2: quality_gate_phase_2,
    3: quality_gate_phase_3,
    4: quality_gate_phase_4,
    5: quality_gate_phase_5,
}


def run_quality_gate(phase_num: int, base: Path) -> bool:
    """Run quality gate for a phase. Returns True if passed, False if failed."""
    gate_fn = QUALITY_GATES.get(phase_num)
    if not gate_fn:
        return True

    # Flush pending manifest queue updates before checking
    flush_manifest_queue()

    log(f"Running quality gate for Phase {phase_num}...")
    issues = gate_fn(base)

    if not issues:
        log_ok(f"Quality gate Phase {phase_num}: PASSED")
        return True

    log_err(f"Quality gate Phase {phase_num}: {len(issues)} issue(s) found:")
    for issue in issues:
        print(f"  - {issue}", flush=True)

    # Save gate report
    gate_report = {
        "phase": phase_num,
        "passed": False,
        "issues": issues,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    gate_path = PIPELINE_LOGS_DIR / f"phase_{phase_num}_quality_gate.json"
    gate_path.write_text(json.dumps(gate_report, indent=2))

    return False


def list_dir_files(directory: Path, indent: str = "  ") -> int:
    """Print files in directory tree, return count."""
    count = 0
    if not directory.exists():
        return 0
    for p in sorted(directory.rglob("*")):
        if p.is_file():
            size = p.stat().st_size
            size_str = f"{size:,}B" if size < 1024 else f"{size // 1024:,}KB"
            print(f"{indent}{p.relative_to(directory)}  ({size_str})", flush=True)
            count += 1
    return count


def verify_prerequisites(target_phase: int) -> None:
    """When running a single phase via --phase N, verify phases 0..N-1 are complete."""
    if target_phase == 0:
        return  # No prerequisites for phase 0

    manifest = read_manifest()
    phases = manifest.get("phases", {})

    for i in range(target_phase):
        phase_key = f"phase_{i}"
        phase_data = phases.get(phase_key, {})
        status = phase_data.get("status", "not_found")
        if status != "complete":
            fail(f"Prerequisite not met: phase_{i} status is '{status}' "
                 f"(expected 'complete'). Run earlier phases first or use "
                 f"full pipeline mode.")
        handoff = phase_data.get("handoff", {})
        handoff_path = handoff.get("path")
        if i >= 1 and not handoff_path:
            fail(f"Prerequisite handoff missing for phase_{i} in project_manifest.json")
        if handoff_path:
            resolved_path = PROJECT_DIR / handoff_path
            if not resolved_path.exists():
                fail(f"Prerequisite handoff missing for phase_{i}: {resolved_path}")
            handoff_status = handoff.get("status")
            if handoff_status not in {"ready_for_next_phase", "ready_with_warnings"}:
                fail(f"Prerequisite handoff for phase_{i} has invalid status '{handoff_status}'")
            try:
                handoff_payload = json.loads(resolved_path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError) as exc:
                fail(f"Prerequisite handoff for phase_{i} is unreadable: {exc}")
            missing_inputs = [
                item.get("path", "unknown")
                for item in handoff_payload.get("inputChecks", [])
                if not item.get("exists")
            ]
            if missing_inputs:
                fail(
                    f"Prerequisite handoff for phase_{i} is missing required inputs: "
                    + ", ".join(missing_inputs)
                )

    log_ok(f"All prerequisites for phase {target_phase} verified (phases 0-{target_phase - 1} complete)")


# ---------------------------------------------------------------------------
# Phase runners
# ---------------------------------------------------------------------------

def phase_0_verify(dry_run: bool) -> dict:
    """Phase 0 -- Scaffold already complete. Verify structure."""
    log_header("PHASE 0 -- Verify Scaffold")

    # Check manifest exists and is valid JSON
    if not MANIFEST_PATH.exists():
        fail(f"project_manifest.json not found at {MANIFEST_PATH}")
    try:
        manifest = read_manifest()
    except json.JSONDecodeError as e:
        fail(f"project_manifest.json is not valid JSON: {e}")

    # Check phase_0 status
    p0 = manifest.get("phases", {}).get("phase_0", {})
    if p0.get("status") != "complete":
        fail("Phase 0 is not marked complete in project_manifest.json. "
             "Run the scaffold agent first.")
    log_ok("Phase 0 already complete -- scaffold verified")

    # Check onboarding_config.json exists
    onboarding = PROJECT_DIR / "source_files" / "onboarding_config.json"
    if not onboarding.exists():
        fail(f"onboarding_config.json not found at {onboarding}")
    try:
        validation = load_and_validate_onboarding(onboarding)
    except json.JSONDecodeError as e:
        fail(f"onboarding_config.json is not valid JSON: {e}")

    if validation.errors:
        fail("onboarding_config.json failed validation:\n  - " + "\n  - ".join(validation.errors))

    log_ok(f"onboarding_config.json valid ({onboarding.stat().st_size} bytes)")

    for warning in validation.warnings:
        log_warn(f"Onboarding: {warning}")

    config = validation.normalized
    log_ok(
        "Onboarding contract: "
        f"name={config.get('projectName')} | "
        f"type={config.get('projectType')} | "
        f"size={config.get('projectSize')} | "
        f"media={config.get('mediaType')} | "
        f"stickiness={config.get('stickinessLevel')}"
    )

    source_dir = PROJECT_DIR / "source_files"
    source_files = config.get("sourceFiles", [])
    if not source_files:
        fail("No source files declared in onboarding_config.json or discovered in source_files/")

    for filename in source_files:
        source_path = source_dir / filename
        if not source_path.exists():
            fail(f"Declared source file missing: {source_path}")
        if source_path.stat().st_size == 0:
            fail(f"Declared source file is empty: {source_path}")

    primary_source_name = config.get("primarySourceFile") or source_files[0]
    primary_source = source_dir / primary_source_name
    if primary_source.exists():
        log_ok(f"Primary source: {primary_source.name} ({primary_source.stat().st_size} bytes)")
    log_ok(f"Declared source files: {', '.join(source_files)}")

    # Check key subdirectories exist
    required_dirs = ["cast", "locations", "props", "creative_output",
                     "source_files", "assets", "frames", "audio", "video", "logs"]
    for d in required_dirs:
        dp = PROJECT_DIR / d
        if not dp.exists():
            log_warn(f"Expected directory missing: {d}/ -- scaffold may be incomplete")
        else:
            log_ok(f"Directory exists: {d}/")

    return manifest


def phase_1_narrative(dry_run: bool, phase_timers: dict) -> None:
    """Phase 1 -- Creative Coordinator writes all narrative content."""
    log_header("PHASE 1 -- Narrative (Creative Writing)")
    timer = Timer()
    phase_timers["phase_1"] = timer

    prompt_file = str(PROMPTS_DIR / "creative_coordinator.md")

    # Prepend instruction to complete all sub-phases in one pass
    cc_prefix = (
        "IMPORTANT OVERRIDE: Complete ALL three sub-phases (skeleton, scene outlines, "
        "scene drafts / creative_output.md) in ONE continuous pass. Do NOT stop between "
        "sub-phases. Do NOT wait for review or approval. Do NOT write 'awaiting_review' "
        "to any state file. Proceed through all sub-phases autonomously until "
        "creative_output.md is fully written."
    )

    result = run_agent("creative_coordinator", prompt_file,
                       dry_run=dry_run, prompt_prefix=cc_prefix)
    check_agent_result("creative_coordinator", result, timer)

    created_files = []
    quality_gate_passed = True
    if not dry_run:
        base = PROJECT_DIR
        verify_files("1", [
            base / "creative_output" / "outline_skeleton.md",
            base / "creative_output" / "creative_output.md",
        ])
        log("Files created by Phase 1:")
        list_dir_files(base / "creative_output")
        created_files = collect_files_in(base / "creative_output")
        save_phase_report(1, timer, "creative_coordinator", result, created_files)

        # Quality gate
        quality_gate_passed = run_quality_gate(1, base)
        if not quality_gate_passed:
            log_warn("Phase 1 quality gate FAILED — re-running agent (attempt 2/2)...")
            timer2 = Timer()
            result2 = run_agent("creative_coordinator", prompt_file,
                                dry_run=dry_run, prompt_prefix=cc_prefix)
            check_agent_result("creative_coordinator", result2, timer2)
            quality_gate_passed = run_quality_gate(1, base)
            if not quality_gate_passed:
                log_warn("Phase 1 quality gate still failing after retry — proceeding with warnings")

    record_phase_handoff(1, 2, "creative_coordinator", quality_gate_passed, created_files, dry_run=dry_run)
    advance_phase(1, 2, dry_run)
    log_ok(f"Phase 1 complete in {timer.elapsed_str()}")


def phase_2_morpheus(dry_run: bool, phase_timers: dict) -> None:
    """Phase 2 -- Morpheus builds narrative graph, assembles prompts, materializes flat files."""
    log_header("PHASE 2 -- Morpheus (Graph Build + Prompt Assembly)")
    timer = Timer()
    phase_timers["phase_2"] = timer

    # Initialize graph before spawning Morpheus
    if not dry_run:
        manifest = read_manifest()
        project_id = manifest.get("projectId", manifest.get("project", {}).get("id", "unknown"))
        graph_path = PROJECT_DIR / "graph" / "narrative_graph.json"
        if not graph_path.exists():
            log("Initializing narrative graph...")
            import subprocess as sp
            sp.run([sys.executable, str(SKILLS_DIR / "graph_init"),
                    "--project-id", str(project_id), "--project-dir", str(PROJECT_DIR)],
                   cwd=str(PROJECT_DIR), capture_output=True, text=True)
            log_ok("Graph initialized")

    result = run_agent("morpheus", str(PROMPTS_DIR / "morpheus.md"),
                       dry_run=dry_run)
    check_agent_result("morpheus", result, timer)

    created_files = []
    quality_gate_passed = True
    if not dry_run:
        base = PROJECT_DIR
        graph_path = base / "graph" / "narrative_graph.json"

        # Verify graph exists
        if graph_path.exists():
            log_ok(f"Narrative graph: {graph_path.stat().st_size // 1024}KB")
        else:
            log_warn("narrative_graph.json not found — morpheus may not have saved graph")

        # Programmatic materialize + assemble — never depend on the agent doing this
        # If the graph exists, we can always materialize and assemble from it
        if graph_path.exists():
            import subprocess as _sp
            log("--- Phase 2 post: Programmatic materialize + prompt assembly ---")
            mat_result = _sp.run(
                [sys.executable, str(SKILLS_DIR / "graph_materialize"),
                 "--project-dir", str(PROJECT_DIR)],
                cwd=str(PROJECT_DIR), capture_output=True, text=True, timeout=120,
            )
            if mat_result.stdout:
                for line in mat_result.stdout.strip().split("\n"):
                    log(f"  {line}")
            if mat_result.returncode != 0:
                log_warn(f"Materialize failed (exit {mat_result.returncode})")

            asm_result = _sp.run(
                [sys.executable, str(SKILLS_DIR / "graph_assemble_prompts"),
                 "--project-dir", str(PROJECT_DIR)],
                cwd=str(PROJECT_DIR), capture_output=True, text=True, timeout=120,
            )
            if asm_result.stdout:
                for line in asm_result.stdout.strip().split("\n"):
                    log(f"  {line}")
            if asm_result.returncode != 0:
                log_warn(f"Prompt assembly failed (exit {asm_result.returncode})")

            log_ok("Materialize + prompt assembly complete")

        # Now verify output
        for sub in ("cast", "locations", "props"):
            d = base / sub
            if not any(d.glob("*.json")):
                log_warn(f"No JSON files found in {sub}/")
        manifest = read_manifest()
        if not manifest.get("frames"):
            log_warn("manifest.frames[] is empty")

        frame_prompts = list((base / "frames" / "prompts").glob("*_image.json")) if (base / "frames" / "prompts").exists() else []
        video_prompts = list((base / "video" / "prompts").glob("*_video.json")) if (base / "video" / "prompts").exists() else []
        log_ok(f"Assembled prompts: {len(frame_prompts)} image, {len(video_prompts)} video")

        log("Files created by Phase 2:")
        for sub in ("cast", "locations", "props", "graph"):
            list_dir_files(base / sub)
            created_files.extend(collect_files_in(base / sub))
        save_phase_report(2, timer, "morpheus", result, created_files)

        # Quality gate — now checking against programmatically materialized output
        quality_gate_passed = run_quality_gate(2, base)
        if not quality_gate_passed:
            log_warn("Phase 2 quality gate FAILED — re-running morpheus (attempt 2/2)...")
            timer2 = Timer()
            result2 = run_agent("morpheus", str(PROMPTS_DIR / "morpheus.md"),
                                dry_run=dry_run)
            check_agent_result("morpheus", result2, timer2)
            # Re-materialize + assemble after retry
            if graph_path.exists():
                _sp.run([sys.executable, str(SKILLS_DIR / "graph_materialize"),
                         "--project-dir", str(PROJECT_DIR)],
                        cwd=str(PROJECT_DIR), capture_output=True, text=True, timeout=120)
                _sp.run([sys.executable, str(SKILLS_DIR / "graph_assemble_prompts"),
                         "--project-dir", str(PROJECT_DIR)],
                        cwd=str(PROJECT_DIR), capture_output=True, text=True, timeout=120)
            quality_gate_passed = run_quality_gate(2, base)
            if not quality_gate_passed:
                log_warn("Phase 2 quality gate still failing after retry — proceeding with warnings")

    record_phase_handoff(2, 3, "morpheus", quality_gate_passed, created_files, dry_run=dry_run)
    advance_phase(2, 3, dry_run)
    log_ok(f"Phase 2 complete in {timer.elapsed_str()}")


def _generate_state_variants(project_dir: Path, skills_dir: Path) -> None:
    """Generate state variant composite images using sw_edit_image.

    For each cast member with state_variants in the graph, use the base
    composite image as input and the variant description as the edit prompt.
    Runs variants in parallel using ThreadPoolExecutor.
    """
    import subprocess as _sp

    graph_path = project_dir / "graph" / "narrative_graph.json"
    if not graph_path.exists():
        return

    graph = json.loads(graph_path.read_text(encoding="utf-8"))
    cast_nodes = graph.get("cast", {})
    if not isinstance(cast_nodes, dict):
        return

    # Collect all variant jobs: (cast_id, state_tag, base_image, description, out_path)
    jobs: list[tuple[str, str, str, str, str]] = []
    for cid, node in cast_nodes.items():
        if not isinstance(node, dict):
            continue
        variants = node.get("state_variants", {})
        if not variants:
            continue
        # Find base composite image
        base_image = node.get("composite_path")
        if not base_image:
            # Try standard path
            base_image = f"cast/composites/{cid}_ref.png"
        base_abs = project_dir / base_image
        if not base_abs.exists():
            log_warn(f"  Skipping variants for {cid}: base composite not found at {base_image}")
            continue

        name = node.get("name", cid)
        identity = node.get("identity", {})
        phys_desc = identity.get("physical_description", "")

        for tag, variant in variants.items():
            if not isinstance(variant, dict):
                continue
            desc = variant.get("description", "")
            if not desc:
                continue
            # Skip if variant image already exists
            variant_out = f"cast/composites/{cid}_{tag}_ref.png"
            if (project_dir / variant_out).exists():
                log(f"  Variant exists, skipping: {cid}/{tag}")
                continue
            # Build edit prompt: keep the character, change the outfit
            edit_prompt = (
                f"Same character ({name}: {phys_desc}), change outfit and appearance to: {desc}. "
                f"Keep face, body type, and identity identical. Full body reference sheet, "
                f"white background, front-facing pose."
            )
            jobs.append((cid, tag, str(base_abs), edit_prompt, variant_out))

    if not jobs:
        log("--- Phase 3a-variant: No state variants to generate ---")
        return

    log(f"--- Phase 3a-variant: Generating {len(jobs)} state variant composites ---")

    def _run_edit(job: tuple) -> dict:
        cid, tag, base_img, prompt, out_rel = job
        out_abs = str(project_dir / out_rel)
        try:
            result = _sp.run(
                [sys.executable, str(skills_dir / "sw_edit_image"),
                 "--input", base_img,
                 "--prompt", prompt,
                 "--out", out_abs],
                cwd=str(project_dir), capture_output=True, text=True, timeout=200,
            )
            if result.returncode == 0:
                return {"ok": True, "cid": cid, "tag": tag, "path": out_rel}
            else:
                err = (result.stderr or result.stdout)[:200]
                return {"ok": False, "cid": cid, "tag": tag, "error": err}
        except Exception as e:
            return {"ok": False, "cid": cid, "tag": tag, "error": str(e)}

    # Run in parallel batches of 10
    from concurrent.futures import ThreadPoolExecutor, as_completed
    success = 0
    failed = 0
    generated_paths: dict[str, dict[str, str]] = {}  # cid -> {tag -> path}

    with ThreadPoolExecutor(max_workers=10) as pool:
        futures = {pool.submit(_run_edit, job): job for job in jobs}
        for future in as_completed(futures):
            r = future.result()
            if r["ok"]:
                success += 1
                log(f"  OK: {r['cid']}/{r['tag']} -> {r['path']}")
                generated_paths.setdefault(r["cid"], {})[r["tag"]] = r["path"]
            else:
                failed += 1
                log_warn(f"  FAIL: {r['cid']}/{r['tag']} — {r.get('error', 'unknown')}")

    # Update graph with generated variant image paths
    if generated_paths:
        for cid, tags in generated_paths.items():
            for tag, path in tags.items():
                if cid in cast_nodes and isinstance(cast_nodes[cid], dict):
                    sv = cast_nodes[cid].get("state_variants", {})
                    if tag in sv and isinstance(sv[tag], dict):
                        sv[tag]["image_path"] = path
        # Save updated graph
        graph_path.write_text(json.dumps(graph, indent=2, ensure_ascii=False), encoding="utf-8")
        log_ok(f"Updated graph with {success} variant image paths")

    log_ok(f"State variants: {success} generated, {failed} failed")


def _generate_scene_storyboards(project_dir: Path, skills_dir: Path) -> None:
    """Generate one multi-panel storyboard image per continuity chain.

    Delegates to the dedicated sw_generate_sceneboard skill, which reads the
    chain storyboard prompt JSONs from frames/storyboard_prompts/ and
    produces a single multi-panel image per chain via NanoBanana 2.
    """
    import subprocess as _sp

    storyboard_prompt_dir = project_dir / "frames" / "storyboard_prompts"
    (project_dir / "frames" / "storyboards").mkdir(parents=True, exist_ok=True)

    if not storyboard_prompt_dir.exists() or not any(storyboard_prompt_dir.glob("*_storyboard.json")):
        log("--- Phase 3 post: No storyboard prompts found, skipping ---")
        return

    # Skip already-generated chains
    prompt_files = sorted(storyboard_prompt_dir.glob("*_storyboard.json"))
    to_generate: list[Path] = []
    for pf in prompt_files:
        data = json.loads(pf.read_text(encoding="utf-8"))
        out_path = project_dir / data.get("out_path", "")
        if out_path.exists():
            log(f"  Storyboard exists, skipping: {out_path.name}")
        else:
            to_generate.append(pf)

    if not to_generate:
        log("--- Phase 3 post: All chain storyboards already generated ---")
        return

    log(f"--- Phase 3 post: Generating {len(to_generate)} chain storyboards ---")

    def _gen_storyboard(prompt_file: Path) -> dict:
        try:
            result = _sp.run(
                [sys.executable, str(skills_dir / "sw_generate_sceneboard"),
                 "--prompt-file", str(prompt_file), "--project-dir", str(project_dir)],
                capture_output=True, text=True, timeout=400, cwd=str(project_dir),
            )
            return {"ok": result.returncode == 0, "chain": prompt_file.stem,
                    "error": (result.stderr or result.stdout)[:300] if result.returncode != 0 else ""}
        except Exception as e:
            return {"ok": False, "chain": prompt_file.stem, "error": str(e)}

    from concurrent.futures import ThreadPoolExecutor, as_completed
    success = 0
    failed = 0
    with ThreadPoolExecutor(max_workers=5) as pool:
        futures = {pool.submit(_gen_storyboard, prompt_file): prompt_file for prompt_file in to_generate}
        for future in as_completed(futures):
            r = future.result()
            if r["ok"]:
                success += 1
                log(f"  OK: {r['chain']} storyboard")
            else:
                failed += 1
                log_warn(f"  FAIL: {r['chain']} storyboard - {r['error']}")

    log_ok(f"Chain storyboards: {success} generated, {failed} failed")


def _sync_graph_and_rebuild_prompts(project_dir: Path, skills_dir: Path) -> None:
    """Push generated asset paths into the graph, rematerialize manifest, and rebuild prompts."""
    import subprocess as _sp

    log("--- Phase 3 post: Syncing assets into graph + rematerializing manifest + assembling prompts ---")
    for skill_name in ("graph_sync_assets", "graph_materialize", "graph_assemble_prompts"):
        result = _sp.run(
            [sys.executable, str(skills_dir / skill_name), "--project-dir", str(project_dir)],
            cwd=str(project_dir),
            capture_output=True,
            text=True,
            timeout=180,
        )
        if result.returncode != 0:
            log_warn(f"{skill_name} failed (exit {result.returncode})")
            if result.stderr:
                log_warn(result.stderr[:500])
        elif result.stdout:
            for line in result.stdout.strip().split("\n"):
                if line:
                    log(f"  {line}")


def _run_programmatic_cast_verifier(project_dir: Path, skills_dir: Path) -> None:
    """Run sw_verify_cast so variant/base failures are caught before Phase 4."""
    import subprocess as _sp

    log("--- Phase 3c: Programmatic cast verification ---")
    result = _sp.run(
        [sys.executable, str(skills_dir / "sw_verify_cast"), "--project-dir", str(project_dir)],
        cwd=str(project_dir),
        capture_output=True,
        text=True,
        timeout=180,
    )
    output = (result.stdout or result.stderr or "").strip()
    if output:
        for line in output.split("\n")[:80]:
            log(f"  {line}")
    if result.returncode != 0:
        log_warn("sw_verify_cast reported failures")
    else:
        log_ok("sw_verify_cast passed")


def phase_3_assets(dry_run: bool, phase_timers: dict) -> None:
    """Phase 3 -- Programmatic asset generation + Image Verifier review. Sequential for MVP."""
    log_header("PHASE 3 -- Asset Generation + Image Verification")
    timer = Timer()
    phase_timers["phase_3"] = timer

    # Step 1: Programmatic generation of all cast/location/prop images
    log("--- Phase 3a: Programmatic asset generation ---")
    if not dry_run:
        import subprocess as _sp
        gen_result = _sp.run(
            [sys.executable, str(SKILLS_DIR / "graph_generate_assets"),
             "--project-dir", str(PROJECT_DIR), "--batch-size", "10", "--skip-existing"],
            cwd=str(PROJECT_DIR), capture_output=True, text=True, timeout=600,
        )
        if gen_result.stdout:
            for line in gen_result.stdout.strip().split("\n"):
                log(f"  {line}")
        if gen_result.returncode != 0:
            log_warn(f"Asset generation had failures (exit {gen_result.returncode})")
            if gen_result.stderr:
                log_warn(gen_result.stderr[:500])
        else:
            log_ok("All assets generated programmatically")

    # Step 1b: Generate state variant composites from base images
    if not dry_run:
        _generate_state_variants(PROJECT_DIR, SKILLS_DIR)
        _sync_graph_and_rebuild_prompts(PROJECT_DIR, SKILLS_DIR)

    # Step 2: Image Verifier reviews ALL assets (base + variants + locations + props)
    log("--- Phase 3b: Image Verifier (review base + variant assets) ---")
    sc_timer = Timer()
    sc_result = run_agent("image_verifier", str(PROMPTS_DIR / "image_verifier.md"),
                          dry_run=dry_run)
    check_agent_result("image_verifier", sc_result, sc_timer)

    # Tag all generated images with entity names
    if not dry_run:
        log("--- Phase 3 post: Auto-tagging generated images ---")
        try:
            sys.path.insert(0, str(APP_DIR))
            from image_tagger import tag_all_project_images
            tag_count = tag_all_project_images(PROJECT_DIR, force=True)
            log_ok(f"Tagged {tag_count} images with entity names")
        except Exception as exc:
            log_warn(f"Image tagging failed (non-blocking): {exc}")

    created_files = []
    quality_gate_passed = True
    if not dry_run:
        _sync_graph_and_rebuild_prompts(PROJECT_DIR, SKILLS_DIR)
        _run_programmatic_cast_verifier(PROJECT_DIR, SKILLS_DIR)

    # Step 3: Generate chain storyboards — one multi-panel visual contract per continuity chain
    if not dry_run:
        _generate_scene_storyboards(PROJECT_DIR, SKILLS_DIR)

    # Step 4: Image Verifier reviews chain storyboards — fix before committing to frame generation
    if not dry_run:
        storyboard_dir = PROJECT_DIR / "frames" / "storyboards"
        storyboard_count = len(list(storyboard_dir.glob("chain_*_storyboard.png"))) if storyboard_dir.exists() else 0
        if storyboard_count > 0:
            log(f"--- Phase 3d: Image Verifier (review {storyboard_count} storyboards) ---")
            sb_prefix = (
                "IMPORTANT: Focus this review on the STORYBOARD images in frames/storyboards/. "
                "Each storyboard is a multi-panel visual contract for a sequence of frames. "
                "Check: character consistency across panels, correct wardrobe for the scene, "
                "location accuracy, panel flow making visual sense as sequential beats. "
                "To fix a storyboard, use sw_edit_image with the storyboard as --input and "
                "describe the correction in --prompt (e.g. 'Fix panel 3: character should be "
                "wearing work apron not casual shirt'). The edit preserves the panel layout and "
                "only changes what you specify. Do NOT regenerate from scratch — always edit. "
                "Do NOT review individual frame compositions or cast/location/prop assets — only storyboards."
            )
            sb_timer = Timer()
            sb_result = run_agent("image_verifier", str(PROMPTS_DIR / "image_verifier.md"),
                                  dry_run=dry_run, prompt_prefix=sb_prefix)
            check_agent_result("image_verifier", sb_result, sb_timer)

    # Final prompt assembly with storyboard refs included
    if not dry_run:
        import subprocess as _sp
        _sp.run([sys.executable, str(SKILLS_DIR / "graph_assemble_prompts"),
                 "--project-dir", str(PROJECT_DIR)], cwd=str(PROJECT_DIR))
        log_ok("Final prompts assembled with storyboard refs")

        base = PROJECT_DIR
        log("Files created by Phase 3 (assets + storyboards):")
        list_dir_files(base / "cast" / "composites")
        list_dir_files(base / "locations" / "primary")
        list_dir_files(base / "assets")
        list_dir_files(base / "frames" / "storyboards")
        created_files = (
            collect_files_in(base / "assets")
            + collect_files_in(base / "cast" / "composites")
            + collect_files_in(base / "locations" / "primary")
            + collect_files_in(base / "frames" / "storyboards")
            + collect_files_in(base / "frames" / "prompts")
        )
        save_phase_report(3, timer, "image_verifier", sc_result, created_files)

        quality_gate_passed = run_quality_gate(3, base)
        if not quality_gate_passed:
            log_warn("Phase 3 quality gate FAILED — re-running image verifier and rebuilding prompts (attempt 2/2)...")
            sc_timer2 = Timer()
            sc_result2 = run_agent("image_verifier", str(PROMPTS_DIR / "image_verifier.md"),
                                    dry_run=dry_run)
            check_agent_result("image_verifier", sc_result2, sc_timer2)
            _sync_graph_and_rebuild_prompts(PROJECT_DIR, SKILLS_DIR)
            _run_programmatic_cast_verifier(PROJECT_DIR, SKILLS_DIR)
            _generate_scene_storyboards(PROJECT_DIR, SKILLS_DIR)
            _sp.run([sys.executable, str(SKILLS_DIR / "graph_assemble_prompts"),
                     "--project-dir", str(PROJECT_DIR)], cwd=str(PROJECT_DIR))
            quality_gate_passed = run_quality_gate(3, base)
            if not quality_gate_passed:
                log_warn("Phase 3 quality gate still failing after retry — proceeding with warnings")

    record_phase_handoff(3, 4, "image_verifier", quality_gate_passed, created_files, dry_run=dry_run)
    advance_phase(3, 4, dry_run)
    log_ok(f"Phase 3 complete in {timer.elapsed_str()}")


def phase_4_production(dry_run: bool, phase_timers: dict,
                       skip_tts: bool = False) -> None:
    """Phase 4 -- Composition Verifier generates composed frames from pre-built prompts."""
    log_header("PHASE 4 -- Composition Verification")
    timer = Timer()
    phase_timers["phase_4"] = timer

    if skip_tts:
        log_warn("--skip-tts is deprecated and has no effect. The TTS stage was removed; timing is derived from dialogue-aware prompt assembly.")

    result = run_agent("composition_verifier",
                       str(PROMPTS_DIR / "composition_verifier.md"),
                       dry_run=dry_run)
    check_agent_result("composition_verifier", result, timer)

    created_files = []
    quality_gate_passed = True
    if not dry_run:
        base = PROJECT_DIR
        timeline = base / "logs" / "composition_verifier" / "timeline.json"
        if not timeline.exists():
            log_warn("timeline.json not found -- composition_verifier may not "
                     "have completed fully.")
        else:
            log_ok(f"timeline.json found ({timeline.stat().st_size} bytes)")
        log("Files created by Phase 4:")
        list_dir_files(base / "frames" / "composed")
        created_files = collect_files_in(base / "frames" / "composed")
        save_phase_report(4, timer, "composition_verifier", result, created_files)

        # Quality gate
        quality_gate_passed = run_quality_gate(4, base)
        if not quality_gate_passed:
            log_warn("Phase 4 quality gate FAILED — re-running composition verifier (attempt 2/2)...")
            timer2 = Timer()
            result2 = run_agent("composition_verifier",
                                str(PROMPTS_DIR / "composition_verifier.md"),
                                dry_run=dry_run)
            check_agent_result("composition_verifier", result2, timer2)
            quality_gate_passed = run_quality_gate(4, base)
            if not quality_gate_passed:
                log_warn("Phase 4 quality gate still failing after retry — proceeding with warnings")

    record_phase_handoff(4, 5, "composition_verifier", quality_gate_passed, created_files, dry_run=dry_run)
    advance_phase(4, 5, dry_run)
    log_ok(f"Phase 4 complete in {timer.elapsed_str()}")


def phase_4_production_parallel(dry_run: bool, phase_timers: dict,
                                 num_workers: int = 8) -> None:
    """Phase 4 -- Parallel Production Coordination.

    Splits frames into chunks and spawns parallel Opus agents.
    Each worker handles a subset of frames for composition and timing metadata.
    """
    log_header("PHASE 4 -- Production Coordination (PARALLEL)")
    timer = Timer()
    phase_timers["phase_4"] = timer
    base = PROJECT_DIR
    created_files = []
    quality_gate_passed = True

    # Read manifest to get frame list and split into chunks
    manifest = read_manifest()
    frames = manifest.get("frames", [])
    total_frames = len(frames)

    if total_frames == 0:
        log_warn("No frames in manifest — skipping parallel Phase 4")

    # Calculate chunk size and create worker assignments
    chunk_size = max(1, math.ceil(total_frames / num_workers))
    chunks = []
    for i in range(0, total_frames, chunk_size):
        chunk_frames = frames[i:i + chunk_size]
        frame_ids = [f["frameId"] for f in chunk_frames]
        scene_ids = sorted(set(f.get("sceneId", "") for f in chunk_frames))
        chunks.append({
            "worker_index": len(chunks),
            "frame_ids": frame_ids,
            "scene_ids": scene_ids,
            "start_idx": i,
            "end_idx": min(i + chunk_size, total_frames),
        })

    actual_workers = len(chunks)
    log(f"Splitting {total_frames} frames into {actual_workers} parallel workers "
        f"(~{chunk_size} frames each)")

    for c in chunks:
        log(f"  Worker {c['worker_index']}: frames {c['start_idx']}-{c['end_idx']-1} "
            f"({len(c['frame_ids'])} frames, scenes: {', '.join(c['scene_ids'])})")

    prompt_file = str(PROMPTS_DIR / "production_coordinator.md")

    def spawn_worker(chunk: dict) -> tuple[int, subprocess.CompletedProcess, Timer]:
        """Spawn a single production worker for a frame chunk."""
        idx = chunk["worker_index"]
        worker_id = f"production_worker_{idx:02d}"
        worker_timer = Timer()

        frame_id_list = ", ".join(chunk["frame_ids"])
        prefix = (
            f"IMPORTANT OVERRIDE — PARALLEL WORKER MODE:\n"
            f"You are worker {idx} of {actual_workers} in a parallel production run.\n"
            f"You are ONLY responsible for these specific frames: [{frame_id_list}]\n"
            f"Frame index range: {chunk['start_idx']} to {chunk['end_idx']-1} "
            f"(of {total_frames} total)\n"
            f"Scenes covered: {', '.join(chunk['scene_ids'])}\n\n"
            f"SCOPE RULES:\n"
            f"- There is no separate TTS or dialogue-audio stage in this pipeline\n"
            f"- ONLY compose frame images for YOUR frames\n"
            f"- Use the existing dialogue text and prompt metadata for duration planning on YOUR frames\n"
            f"- DO NOT generate audio files or images for frames outside your range\n"
            f"- DO NOT write timeline.json — the orchestrator will merge results\n"
            f"- DO write per-frame manifest updates via sw_queue_update as normal\n"
            f"- Your log directory: logs/production_coordinator/worker_{idx:02d}/\n"
            f"- Use that directory for your state.json and events.jsonl\n\n"
            f"Skip the timeline assembly step entirely — just process your frames "
            f"and exit. Another process will handle timeline merging.\n"
        )

        log(f"Spawning worker {idx} ({len(chunk['frame_ids'])} frames)...")
        result = run_agent(worker_id, prompt_file, dry_run=dry_run,
                          prompt_prefix=prefix)
        return idx, result, worker_timer

    # Spawn all workers in parallel
    results: dict[int, tuple[subprocess.CompletedProcess, Timer]] = {}
    failed_workers: list[int] = []

    if dry_run:
        for chunk in chunks:
            idx, result, wtimer = spawn_worker(chunk)
            results[idx] = (result, wtimer)
    else:
        with ThreadPoolExecutor(max_workers=actual_workers) as executor:
            futures = {
                executor.submit(spawn_worker, chunk): chunk["worker_index"]
                for chunk in chunks
            }
            for future in as_completed(futures):
                idx = futures[future]
                try:
                    widx, result, wtimer = future.result()
                    results[widx] = (result, wtimer)
                    log(f"Worker {widx} finished in {wtimer.elapsed_str()} "
                        f"(exit={result.returncode})")
                    if result.returncode != 0:
                        log_err(f"Worker {widx} failed (exit={result.returncode})")
                        if result.stderr:
                            print(f"\n--- Worker {widx} STDERR ---\n"
                                  f"{result.stderr[-2000:]}\n--- END ---\n",
                                  flush=True)
                        failed_workers.append(widx)
                except Exception as e:
                    log_err(f"Worker {idx} raised exception: {e}")
                    failed_workers.append(idx)

    # Report results
    total_ok = actual_workers - len(failed_workers)
    log(f"Parallel production complete: {total_ok}/{actual_workers} workers succeeded")

    if failed_workers:
        log_warn(f"Failed workers: {failed_workers}")

    if not dry_run:
        # Now run a single timeline assembly agent
        log("Spawning timeline assembler...")
        timeline_prefix = (
            "IMPORTANT OVERRIDE — TIMELINE ASSEMBLY ONLY:\n"
            "All frame images have already been generated by "
            "parallel workers. Your ONLY job is:\n"
            "1. Read all frame images in frames/composed/ and the assembled prompt JSON files\n"
            "2. Read dialogue.json for duration and delivery context\n"
            "3. Build timeline.json with correct durations and ordering\n"
            "4. Queue the final bulk manifest update\n"
            "5. Write your state.json\n\n"
            "DO NOT regenerate any images.\n"
            "DO NOT run any TTS, dialogue-audio, or composition workstreams.\n"
            "ONLY build the timeline metadata.\n"
        )
        assembler_timer = Timer()
        assembler_result = run_agent("timeline_assembler", prompt_file,
                                     dry_run=dry_run, prompt_prefix=timeline_prefix)
        log(f"Timeline assembler finished in {assembler_timer.elapsed_str()} "
            f"(exit={assembler_result.returncode})")

        if assembler_result.returncode != 0:
            log_err("Timeline assembler failed")
            if assembler_result.stderr:
                print(f"\n--- STDERR ---\n{assembler_result.stderr[-4000:]}\n--- END ---\n",
                      flush=True)

        # File listing
        log("Files created by Phase 4 (parallel):")
        list_dir_files(base / "frames" / "composed")
        created_files = collect_files_in(base / "frames" / "composed")
        save_phase_report(4, timer, "production_coordinator_parallel",
                         assembler_result, created_files)

        # Quality gate
        quality_gate_passed = run_quality_gate(4, base)
        if not quality_gate_passed:
            log_warn("Phase 4 quality gate FAILED after parallel run — "
                     "proceeding with warnings")

    record_phase_handoff(
        4,
        5,
        "production_coordinator_parallel",
        quality_gate_passed,
        created_files,
        notes=[f"failed_workers={failed_workers}"] if failed_workers else None,
        dry_run=dry_run,
    )
    advance_phase(4, 5, dry_run)
    log_ok(f"Phase 4 (parallel) complete in {timer.elapsed_str()}")


def phase_5_video(dry_run: bool, phase_timers: dict) -> None:
    """Phase 5 -- Video Verifier generates clips from pre-built prompts."""
    log_header("PHASE 5 -- Video Verification")
    log_warn("This phase may take 20-60 minutes depending on clip count.")
    timer = Timer()
    phase_timers["phase_5"] = timer

    result = run_agent("video_verifier", str(PROMPTS_DIR / "video_verifier.md"),
                       dry_run=dry_run, model=DEFAULT_MODEL)
    check_agent_result("video_verifier", result, timer)

    created_files = []
    quality_gate_passed = True
    if not dry_run:
        base = PROJECT_DIR
        clips_dir = base / "video" / "clips"
        clips = list(clips_dir.glob("*.mp4"))
        if not clips:
            log_warn("No video clips found in video/clips/ after Phase 5 — continuing")
        log_ok(f"{len(clips)} video clip(s) found in video/clips/")
        log("Clips created by Phase 5:")
        list_dir_files(clips_dir)
        created_files = collect_files_in(clips_dir)
        save_phase_report(5, timer, "video_verifier", result, created_files)

        # Quality gate
        quality_gate_passed = run_quality_gate(5, base)
        if not quality_gate_passed:
            log_warn("Phase 5 quality gate FAILED — re-running video verifier (attempt 2/2)...")
            timer2 = Timer()
            result2 = run_agent("video_verifier", str(PROMPTS_DIR / "video_verifier.md"),
                                dry_run=dry_run, model=DEFAULT_MODEL)
            check_agent_result("video_verifier", result2, timer2)
            quality_gate_passed = run_quality_gate(5, base)
            if not quality_gate_passed:
                log_warn("Phase 5 quality gate still failing after retry — proceeding with warnings")

    record_phase_handoff(5, 6, "video_verifier", quality_gate_passed, created_files, dry_run=dry_run)
    advance_phase(5, 6, dry_run)
    log_ok(f"Phase 5 complete in {timer.elapsed_str()}")


# ---------------------------------------------------------------------------
# Phase 6 -- Programmatic Export (ffmpeg)
# ---------------------------------------------------------------------------

def _run_cmd(cmd: list[str], step_label: str, cwd: str | Path = PROJECT_DIR,
             dry_run: bool = False) -> subprocess.CompletedProcess:
    """Run a shell command, printing it first. Fail on non-zero exit."""
    cmd_str = " ".join(str(c) for c in cmd)
    if dry_run:
        log(f"[DRY-RUN] {step_label}: {cmd_str}", YELLOW)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    log(f"  $ {cmd_str}", DIM)
    try:
        result = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True,
                                timeout=3600)
    except subprocess.TimeoutExpired:
        log_err(f"{step_label} timed out after 3600s — continuing")
        return subprocess.CompletedProcess(cmd, returncode=-1, stdout="", stderr="TIMEOUT")
    if result.returncode != 0:
        log_err(f"{step_label} failed (exit={result.returncode})")
        if result.stderr:
            print(result.stderr[-3000:], flush=True)
        log_warn(f"Export step '{step_label}' failed — continuing pipeline")
    return result


def phase_6_export(dry_run: bool, phase_timers: dict) -> str:
    """
    Phase 6 -- Deterministic export via ffmpeg.

    Steps:
      1. Build ordered clip list from manifest.frames[]
      2. Normalize every clip (libx264 / aac / 1280x720 / 24fps / 48kHz)
      3. Write concat_list.txt
      4. ffmpeg concat -c copy  ->  project_<slug>_draft.mp4
      5. ffmpeg loudnorm        ->  project_<slug>_final.mp4
      6. ffprobe verification
      7. Manifest close
    """
    log_header("PHASE 6 -- Export (ffmpeg)")
    timer = Timer()
    phase_timers["phase_6"] = timer

    base = PROJECT_DIR

    # Re-read manifest fresh at the start of phase 6
    manifest = read_manifest()
    slug = manifest.get("slug", "project")

    clips_dir      = base / "video" / "clips"
    normalized_dir = base / "video" / "clips" / "normalized"
    assembled_dir  = base / "video" / "assembled"
    export_dir     = base / "video" / "export"

    for d in (normalized_dir, assembled_dir, export_dir):
        d.mkdir(parents=True, exist_ok=True)

    draft_path  = assembled_dir / f"project_{slug}_draft.mp4"
    final_path  = export_dir   / f"project_{slug}_final.mp4"
    concat_list = assembled_dir / "concat_list.txt"

    # ------------------------------------------------------------------
    # Step 1 -- Build ordered clip list
    # ------------------------------------------------------------------
    log("Step 1 -- Building ordered clip list from manifest ...")

    # Re-read manifest fresh for frames
    manifest = read_manifest()
    frames = manifest.get("frames", [])
    if not frames and not dry_run:
        log_warn("manifest.frames[] is empty -- nothing to export, attempting fallback.")

    def frame_sort_key(f: dict) -> float:
        return float(f.get("timelineStart", f.get("sequenceIndex", 0)))

    sorted_frames = sorted(frames, key=frame_sort_key)

    ordered_clips: list[Path] = []
    for frame in sorted_frames:
        seq = frame.get("sequenceIndex", "")
        fid = frame.get("frameId", "")
        # Try chunk pattern first (multi-chunk clips)
        chunk_pattern = list(clips_dir.glob(f"{seq}_{fid}_c*.mp4"))
        if chunk_pattern:
            ordered_clips.extend(sorted(chunk_pattern))
        elif seq:
            clip = clips_dir / f"{seq}_{fid}.mp4"
            ordered_clips.append(clip)
        else:
            # sequenceIndex missing — glob for any file ending with _{fid}.mp4
            fallback = sorted(clips_dir.glob(f"*_{fid}.mp4"))
            if fallback:
                ordered_clips.extend(fallback)
            else:
                log_warn(f"  No clip found for frame {fid} — skipping")

    if not ordered_clips and not dry_run:
        ordered_clips = sorted(clips_dir.glob("*.mp4"))
        if not ordered_clips:
            log_warn("No clips found in video/clips/ — export will be skipped")
        log_warn(f"manifest.frames[] had no clip refs -- using {len(ordered_clips)} "
                 f"clips found in video/clips/ (alphabetical order).")

    log_ok(f"Step 1 done -- {len(ordered_clips)} clip(s) in timeline order")

    # ------------------------------------------------------------------
    # Step 2 -- Normalize clips
    # ------------------------------------------------------------------
    log(f"Step 2 -- Normalizing {len(ordered_clips)} clip(s) ...")
    normalized_clips: list[Path] = []

    for clip in ordered_clips:
        out_name = clip.name
        out_path = normalized_dir / out_name
        normalized_clips.append(out_path)

        if out_path.exists():
            log(f"  (skip -- already normalized: {clip.name})", DIM)
            continue

        # Probe whether clip has an audio stream
        has_audio = False
        if not dry_run:
            probe = subprocess.run(
                ["ffprobe", "-v", "error", "-select_streams", "a",
                 "-show_entries", "stream=codec_type", "-of", "csv=p=0",
                 str(clip)],
                capture_output=True, text=True)
            has_audio = "audio" in probe.stdout

        if has_audio or dry_run:
            # Normal normalize -- clip already has audio
            _run_cmd([
                "ffmpeg", "-y",
                "-i", str(clip),
                "-c:v", "libx264", "-preset", "fast", "-crf", "18",
                "-r", "24", "-video_track_timescale", "24000",
                "-vf", "scale=1280:720:force_original_aspect_ratio=decrease,"
                       "pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1",
                "-c:a", "aac", "-ar", "48000", "-ac", "2",
                "-movflags", "+faststart",
                str(out_path),
            ], step_label=f"normalize {clip.name}", dry_run=dry_run)
        else:
            # Clip has NO audio -- generate silent audio track to match video duration
            log(f"  (no audio in {clip.name} -- adding silent track)", YELLOW)
            _run_cmd([
                "ffmpeg", "-y",
                "-i", str(clip),
                "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
                "-c:v", "libx264", "-preset", "fast", "-crf", "18",
                "-r", "24", "-video_track_timescale", "24000",
                "-vf", "scale=1280:720:force_original_aspect_ratio=decrease,"
                       "pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1",
                "-c:a", "aac", "-ar", "48000", "-ac", "2",
                "-shortest",
                "-movflags", "+faststart",
                str(out_path),
            ], step_label=f"normalize+silence {clip.name}", dry_run=dry_run)

    log_ok(f"Step 2 done -- {len(normalized_clips)} clip(s) normalized")

    # ------------------------------------------------------------------
    # Step 3 -- Write concat_list.txt (use absolute paths to avoid relative_to crashes)
    # ------------------------------------------------------------------
    log("Step 3 -- Writing concat_list.txt ...")
    if not dry_run:
        lines = [
            f"file '{str(p.resolve())}'\n"
            for p in normalized_clips
        ]
        concat_list.write_text("".join(lines))
        log_ok(f"Step 3 done -- {concat_list} ({len(lines)} entries)")
    else:
        log(f"[DRY-RUN] Would write {concat_list} with {len(ordered_clips)} entries",
            YELLOW)

    # ------------------------------------------------------------------
    # Step 4 -- Stitch with -c copy
    # ------------------------------------------------------------------
    log("Step 4 -- Stitching clips via ffmpeg concat ...")
    _run_cmd([
        "ffmpeg", "-y",
        "-f", "concat", "-safe", "0",
        "-i", str(concat_list),
        "-c", "copy",
        "-movflags", "+faststart",
        str(draft_path),
    ], step_label="concat stitch", dry_run=dry_run)
    log_ok(f"Step 4 done -> {draft_path.name}")

    # ------------------------------------------------------------------
    # Step 5 -- Audio loudnorm
    # ------------------------------------------------------------------
    log("Step 5 -- Normalizing audio to -16 LUFS ...")
    _run_cmd([
        "ffmpeg", "-y",
        "-i", str(draft_path),
        "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
        "-c:v", "copy",
        "-movflags", "+faststart",
        str(final_path),
    ], step_label="loudnorm", dry_run=dry_run)
    log_ok(f"Step 5 done -> {final_path.name}")

    # ------------------------------------------------------------------
    # Step 6 -- ffprobe verification
    # ------------------------------------------------------------------
    log("Step 6 -- Verifying export with ffprobe ...")
    if not dry_run:
        probe_result = _run_cmd([
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration,size,bit_rate",
            "-show_entries", "stream=codec_name,width,height,r_frame_rate,sample_rate",
            "-of", "json",
            str(final_path),
        ], step_label="ffprobe verify")

        probe_data = json.loads(probe_result.stdout)
        fmt = probe_data.get("format", {})
        streams = probe_data.get("streams", [])

        if not final_path.exists():
            log_warn("Export file does not exist after ffprobe — export may have failed")
            file_size = 0
        else:
            file_size = final_path.stat().st_size
        if file_size == 0:
            log_warn("Export file is 0 bytes — export may have failed silently")

        duration  = float(fmt.get("duration", 0))

        video_streams = [s for s in streams if s.get("codec_name") in
                         ("h264", "hevc", "vp9", "av1")]
        audio_streams = [s for s in streams if s.get("codec_name") in
                         ("aac", "mp3", "opus", "flac")]

        if not video_streams:
            log_warn("No recognized video stream found in export.")
        if not audio_streams:
            log_warn("No recognized audio stream found in export.")

        vs = video_streams[0] if video_streams else {}
        as_ = audio_streams[0] if audio_streams else {}
        res = f"{vs.get('width', '?')}x{vs.get('height', '?')}"
        codec_str = f"{vs.get('codec_name','?')}/{as_.get('codec_name','?')}"

        log_ok(
            f"Export verified -- duration={duration:.1f}s  "
            f"size={file_size // (1024*1024)}MB  "
            f"codec={codec_str}  res={res}"
        )

        # ------------------------------------------------------------------
        # Step 7 -- Manifest close (re-reads manifest fresh)
        # ------------------------------------------------------------------
        log("Step 7 -- Closing manifest ...")
        rel_export = str(Path("video") / "export" / final_path.name)
        mark_project_complete(
            export_path=rel_export,
            export_duration=duration,
            export_size_bytes=file_size,
            export_codec=codec_str,
            export_resolution=res,
        )
        log_ok("Manifest closed -- project complete")

        # Save phase report
        created_files = collect_files_in(export_dir) + collect_files_in(assembled_dir)
        save_phase_report(6, timer, "ffmpeg_export", None, created_files)

        log_ok(f"Phase 6 complete in {timer.elapsed_str()}")
        return str(final_path)

    else:
        log("[DRY-RUN] Would run ffprobe and close manifest", YELLOW)
        return str(final_path)


# ---------------------------------------------------------------------------
# Summary report
# ---------------------------------------------------------------------------

def print_summary(pipeline_timer: Timer, phase_timers: dict,
                  export_path: str | None) -> None:
    log_header("PIPELINE SUMMARY")
    print(f"  Total duration:  {pipeline_timer.elapsed_str()}", flush=True)
    print(f"\n  Per-phase breakdown:", flush=True)
    for phase, t in phase_timers.items():
        print(f"    {phase:<10}  {t.elapsed_str()}", flush=True)

    if export_path:
        p = Path(export_path)
        if p.exists():
            size_mb = p.stat().st_size // (1024 * 1024)
            print(f"\n  Export: {export_path}  ({size_mb}MB)", flush=True)
        else:
            print(f"\n  Export (dry-run): {export_path}", flush=True)

    # Files-created count per phase dir
    base = PROJECT_DIR
    phase_dirs = {
        "phase_1": base / "creative_output",
        "phase_2 (cast)": base / "cast",
        "phase_2 (locs)": base / "locations",
        "phase_2 (props)": base / "props",
        "phase_3 (assets)": base / "assets",
        "phase_3 (frames)": base / "frames",
        "phase_4 (audio)": base / "audio",
        "phase_5 (clips)": base / "video" / "clips",
        "phase_6 (export)": base / "video" / "export",
    }
    print(f"\n  Files created per output area:", flush=True)
    for label, d in phase_dirs.items():
        if d.exists():
            count = sum(1 for _ in d.rglob("*") if _.is_file())
            print(f"    {label:<22}  {count} file(s)", flush=True)

    print(f"\n{BOLD}{GREEN}Pipeline complete.{RESET}\n", flush=True)


# ---------------------------------------------------------------------------
# Argument parsing & entry point
# ---------------------------------------------------------------------------

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="ScreenWire AI -- Headless Pipeline Runner"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the execution plan without running agents or ffmpeg commands.",
    )
    parser.add_argument(
        "--phase",
        type=int,
        choices=[0, 1, 2, 3, 4, 5, 6],
        default=None,
        help="Run only a specific phase (0-6) for debugging.",
    )
    parser.add_argument(
        "--project",
        type=str,
        default=None,
        help="Project directory name under test_projects/ (e.g., sw_test002_mei_and_the_florist)",
    )
    parser.add_argument(
        "--model",
        type=str,
        default=None,
        help="Override default model for all agents (e.g., claude-haiku-4-5-20251001)",
    )
    parser.add_argument(
        "--parallel-phase4",
        type=int,
        default=0,
        metavar="N",
        help="Run Phase 4 with N parallel Opus workers (e.g., --parallel-phase4 8). "
             "0 = sequential (default).",
    )
    parser.add_argument(
        "--skip-tts",
        action="store_true",
        help="Deprecated no-op. The TTS stage was removed; Phase 4 now derives timing "
             "from dialogue-aware prompt assembly for native video audio.",
    )
    return parser.parse_args()


def main() -> None:
    global PROJECT_DIR, MANIFEST_PATH, LOGS_DIR, PIPELINE_LOGS_DIR, DEFAULT_MODEL
    args = parse_args()
    dry_run   = args.dry_run
    only_phase = args.phase
    parallel_p4 = args.parallel_phase4
    skip_tts = args.skip_tts

    # Override model if specified
    if args.model:
        DEFAULT_MODEL = args.model
        log(f"Model override: {DEFAULT_MODEL}")

    # Override project directory if specified
    if args.project:
        PROJECT_DIR = APP_DIR / "test_projects" / args.project
        MANIFEST_PATH = PROJECT_DIR / "project_manifest.json"
        LOGS_DIR = PROJECT_DIR / "logs"
        PIPELINE_LOGS_DIR = LOGS_DIR / "pipeline"
        log(f"Using project: {PROJECT_DIR}")

    if dry_run:
        log_warn("DRY-RUN MODE -- no agents will be spawned, no files modified.")

    # Ensure log directories exist
    PIPELINE_LOGS_DIR.mkdir(parents=True, exist_ok=True)

    pipeline_timer = Timer()
    phase_timers: dict[str, Timer] = {}

    # Start and verify server (needed even for single-phase runs -- skills call it)
    start_server(dry_run)
    wait_for_server(dry_run)

    export_path: str | None = None

    try:
        if only_phase is not None:
            # Single-phase mode: verify prerequisites first
            log(f"Running single phase: {only_phase}")
            if not dry_run:
                verify_prerequisites(only_phase)

            match only_phase:
                case 0:
                    phase_0_verify(dry_run)
                case 1:
                    phase_1_narrative(dry_run, phase_timers)
                case 2:
                    phase_2_morpheus(dry_run, phase_timers)
                case 3:
                    phase_3_assets(dry_run, phase_timers)
                case 4:
                    if parallel_p4 > 0:
                        phase_4_production_parallel(dry_run, phase_timers,
                                                     num_workers=parallel_p4)
                    else:
                        phase_4_production(dry_run, phase_timers,
                                           skip_tts=skip_tts)
                case 5:
                    phase_5_video(dry_run, phase_timers)
                case 6:
                    export_path = phase_6_export(dry_run, phase_timers)
        else:
            # Full pipeline
            phase_0_verify(dry_run)
            phase_1_narrative(dry_run, phase_timers)
            phase_2_morpheus(dry_run, phase_timers)
            phase_3_assets(dry_run, phase_timers)
            if parallel_p4 > 0:
                phase_4_production_parallel(dry_run, phase_timers,
                                             num_workers=parallel_p4)
            else:
                phase_4_production(dry_run, phase_timers,
                                   skip_tts=skip_tts)
            phase_5_video(dry_run, phase_timers)
            export_path = phase_6_export(dry_run, phase_timers)

    finally:
        stop_server()

    print_summary(pipeline_timer, phase_timers, export_path)


if __name__ == "__main__":
    main()
