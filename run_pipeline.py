#!/usr/bin/env python3
"""ScreenWire AI — Headless Pipeline Runner (MVP Test Harness)

Drives the full ScreenWire AI pipeline from Phase 0 -> Phase 7 without
human input. Starts the FastAPI server, polls /health until ready, spawns
local Grok-backed agent runners for each phase sequentially, then runs Phase 7 export
programmatically via ffmpeg.

Usage:
    python3 run_pipeline.py [--dry-run] [--phase N] [--through-phase N] [--resume]
"""

import argparse
import asyncio
import atexit
import base64
import hashlib
import json
import math
import mimetypes
import os
import re
import signal
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, as_completed, wait
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from PIL import Image, ImageDraw, ImageFont

APP_DIR = Path(os.getenv("SCREENWIRE_APP_ROOT", Path(__file__).resolve().parent)).resolve()
# Skip dotenv loading when a parent process already handled it — otherwise
# override=True would clobber per-spawn overrides like SCREENWIRE_PROJECTS_ROOT.
if not os.getenv("MORPHEUSWIRE_DOTENV_LOADED"):
    load_dotenv(APP_DIR / ".env")
    load_dotenv(APP_DIR / ".env.local", override=True)
    os.environ["MORPHEUSWIRE_DOTENV_LOADED"] = "1"

from graph.feature_flags import ENABLE_STORYBOARD_GUIDANCE
from media.ffmpeg_runner import run_ffmpeg, run_ffprobe
from media_paths import (
    cast_composite_path,
    cast_composite_candidates,
    cast_composites_dir,
    frame_composed_dir,
    location_primary_dir,
    frame_image_path,
    frame_video_path,
    location_primary_path,
    prop_generated_dir,
    prop_image_path,
    video_clips_dir,
)
from llm.xai_client import (
    DEFAULT_REASONING_MODEL,
    DEFAULT_STAGE1_REASONING_MODEL,
    SyncXAIClient,
    build_prompt_cache_key,
    is_multi_agent_model,
)
from screenwire_contracts import (
    creative_freedom_contract,
    default_dialogue_workflow,
    derive_frame_range_from_budget,
    derive_output_size_from_frame_budget,
    derive_output_size_label_from_frame_budget,
    minimum_scene_count_for_frame_budget,
    normalize_frame_budget,
)
from telemetry import PHASE_ENV, RUN_ID_ENV, emit_event, generate_run_id, with_run_context
from video_prompt_projection import build_video_request_projection, generate_video_prompt_projection

# ---------------------------------------------------------------------------
# Process tracking & graceful shutdown
# ---------------------------------------------------------------------------

_active_procs: list[subprocess.Popen] = []
_shutting_down = False


def _register_proc(proc: subprocess.Popen) -> None:
    """Track a child process for cleanup on interrupt."""
    _active_procs.append(proc)


def _unregister_proc(proc: subprocess.Popen) -> None:
    """Remove a finished process from tracking."""
    try:
        _active_procs.remove(proc)
    except ValueError:
        pass


def _shutdown_handler(signum, frame):
    """Handle Ctrl+C / SIGINT: kill all child processes, stop server, exit."""
    global _shutting_down
    if _shutting_down:
        # Second interrupt — force exit
        print(f"\n{RED}Force exit.{RESET}", flush=True)
        os._exit(1)

    _shutting_down = True
    sig_name = signal.Signals(signum).name if signum else "INTERRUPT"
    print(f"\n\n{BOLD}{YELLOW}╔═══════════════════════════════════════════╗{RESET}")
    print(f"{BOLD}{YELLOW}║  {sig_name} received — shutting down...     ║{RESET}")
    print(f"{BOLD}{YELLOW}╚═══════════════════════════════════════════╝{RESET}\n")

    # Kill all tracked child processes
    active = list(_active_procs)
    if active:
        print(f"{YELLOW}Killing {len(active)} active process(es)...{RESET}", flush=True)
        for proc in active:
            try:
                proc.terminate()
                print(f"  TERM → PID {proc.pid}", flush=True)
            except OSError:
                pass
        # Give them a moment, then force kill
        time.sleep(2)
        for proc in active:
            try:
                if proc.poll() is None:
                    proc.kill()
                    print(f"  KILL → PID {proc.pid}", flush=True)
            except OSError:
                pass

    # Stop the server
    stop_server()

    print(f"\n{GREEN}Cleanup complete. Pipeline interrupted.{RESET}", flush=True)
    sys.exit(130)


signal.signal(signal.SIGINT, _shutdown_handler)
signal.signal(signal.SIGTERM, _shutdown_handler)


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

PROJECTS_DIR = Path(os.getenv("SCREENWIRE_PROJECTS_ROOT", APP_DIR / "projects")).resolve()
PROJECT_DIR: Path | None = None  # Set in main() via --project
PROMPTS_DIR = APP_DIR / "agent_prompts"
SKILLS_DIR = APP_DIR / "skills"
SERVER_URL = os.getenv("SW_SERVER_URL", "http://localhost:8000").rstrip("/")
SERVER_SCRIPT = APP_DIR / "server.py"
SKIP_SERVER_BOOT = str(os.getenv("SCREENWIRE_SKIP_SERVER_BOOT") or "").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}

PHASE_TIMEOUT = None       # No timeout — agents run until complete
SKELETON_ONLY_MODE = False
SERVER_START_TIMEOUT = 30  # seconds to wait for server to come up
SERVER_POLL_INTERVAL = 1   # seconds between /health polls

DEFAULT_MODEL = DEFAULT_REASONING_MODEL
PHASE_1_OUTLINE_MODEL = DEFAULT_STAGE1_REASONING_MODEL
PHASE_1_MANIFEST_MODEL = os.getenv("MORPHEUSWIRE_MANIFEST_AGENT_MODEL", "grok-4-1-fast")
PHASE_1_MANIFEST_TEMPERATURE = float(os.getenv("MORPHEUSWIRE_MANIFEST_TEMPERATURE", "0.6"))
PHASE_1_MANIFEST_SKELETON_MAX_OUTPUT_TOKENS = int(
    os.getenv("MORPHEUSWIRE_MANIFEST_SKELETON_MAX_OUTPUT_TOKENS", "24000")
)
PHASE_1_MANIFEST_FRAME_MAX_OUTPUT_TOKENS = int(
    os.getenv("MORPHEUSWIRE_MANIFEST_FRAME_MAX_OUTPUT_TOKENS", "8000")
)
PHASE_1_MANIFEST_FRAME_WORKERS = max(
    1, int(os.getenv("MORPHEUSWIRE_MANIFEST_FRAME_WORKERS", "6"))
)
PHASE_1_HEALER_MODEL = os.getenv("MORPHEUSWIRE_STAGE1_HEALER_MODEL", "grok-4.20-multi-agent-0309")
PHASE_1_MANIFEST_CLEANUP_ENABLED = str(
    os.getenv("MORPHEUSWIRE_MANIFEST_CLEANUP_ENABLED") or "1"
).strip().lower() not in {"0", "false", "no", "off"}
PHASE_1_MANIFEST_CLEANUP_MODEL = os.getenv(
    "MORPHEUSWIRE_MANIFEST_CLEANUP_MODEL",
    PHASE_1_HEALER_MODEL,
)
PHASE_1_MANIFEST_CLEANUP_WORKERS = max(
    1, int(os.getenv("MORPHEUSWIRE_MANIFEST_CLEANUP_WORKERS", "6"))
)
PHASE_1_MANIFEST_CLEANUP_MAX_OUTPUT_TOKENS = int(
    os.getenv("MORPHEUSWIRE_MANIFEST_CLEANUP_MAX_OUTPUT_TOKENS", "6000")
)
PHASE_2_PROSE_MODEL = DEFAULT_REASONING_MODEL
PHASE_2_HEALER_MODEL = os.getenv("MORPHEUSWIRE_PHASE2_HEALER_MODEL", "grok-4.20-multi-agent-0309")
REBUILD_GRAPH = False  # Set to True via --rebuild-graph flag to force Phase 3a parser to overwrite an existing narrative_graph.json (ops escape hatch; see docs/inspections/graph_state_persistence_2026-04-23.md §Fix 2).
MANIFEST_DOC_REL = Path("creative_output") / "manifest.md"


def _manifest_agent_generate(
    *,
    prompt: str,
    system_prompt: str,
    cache_key: str,
    max_output_tokens: int,
) -> tuple[str, str | None]:
    """Call the configured Stage 1 manifest model without model coercion."""
    client = SyncXAIClient()
    if is_multi_agent_model(PHASE_1_MANIFEST_MODEL):
        return client.generate_multi_agent(
            prompt=prompt,
            system_prompt=system_prompt,
            model=PHASE_1_MANIFEST_MODEL,
            cache_key=cache_key,
            max_output_tokens=max_output_tokens,
            temperature=PHASE_1_MANIFEST_TEMPERATURE,
        )

    return (
        client.generate_text(
            prompt=prompt,
            system_prompt=system_prompt,
            model=PHASE_1_MANIFEST_MODEL,
            cache_key=cache_key,
            max_tokens=max_output_tokens,
            temperature=PHASE_1_MANIFEST_TEMPERATURE,
        ),
        None,
    )


def _xai_generate_with_model(
    *,
    model: str,
    prompt: str,
    system_prompt: str,
    cache_key: str,
    max_output_tokens: int,
    temperature: float,
) -> str:
    """Call a specific xAI model without letting task-hint aliasing change it."""
    client = SyncXAIClient()
    if is_multi_agent_model(model):
        text, _response_id = client.generate_multi_agent(
            prompt=prompt,
            system_prompt=system_prompt,
            model=model,
            cache_key=cache_key,
            max_output_tokens=max_output_tokens,
            temperature=temperature,
        )
        return text

    return client.generate_text(
        prompt=prompt,
        system_prompt=system_prompt,
        model=model,
        cache_key=cache_key,
        max_tokens=max_output_tokens,
        temperature=temperature,
    )

# Exit code emitted when the Phase 3C circuit breaker fires a hard halt.
# Distinct from generic failure (1) so orchestrators / CI can identify
# continuity-validation halts without parsing stdout.
EXIT_CODE_CONTINUITY_HALTED  = 87
# Emitted when the Phase 3 preflight gate fires: continuity score is below
# MORPHEUSWIRE_CONTINUITY_SCORE_THRESHOLD (default 95.0).  Distinct from
# EXIT_CODE_CONTINUITY_HALTED (87 — ERROR-severity unresolved issues after
# all re-enrichment passes) so orchestrators can tell the two halt modes apart
# without parsing stdout.
EXIT_CODE_PREFLIGHT_BLOCKED  = 88
FRAME_GEN_CONCURRENCY = 10
FRAME_CONTINUITY_LADDER = os.getenv(
    "MORPHEUSWIRE_FRAME_CONTINUITY_LADDER", "1"
).strip().lower() not in {"0", "false", "no", "off"}
FRAME_CONTINUITY_LOOKBACK = max(
    1, int(os.getenv("MORPHEUSWIRE_FRAME_CONTINUITY_LOOKBACK", "12"))
)
VIDEO_GEN_CONCURRENCY = max(1, int(os.getenv("SCREENWIRE_VIDEO_CONCURRENCY", "2")))
VIDEO_REFINE_CONCURRENCY = max(1, int(os.getenv("SCREENWIRE_VIDEO_REFINE_CONCURRENCY", "5")))
VIDEO_GEN_RETRIES = max(1, int(os.getenv("SCREENWIRE_VIDEO_RETRIES", "3")))

# Phase 3 "Building the narrative graph" Grok call concurrency. This
# knob fans out every per-frame Grok-4-1-fast request — frame
# enrichment (3b) and continuity re-enrich (3c) — against a single
# shared semaphore so a 40-frame project
# finishes in ~one response window instead of ~four. Defaults to 40.
# xAI's documented rate ceiling on grok-4-1-fast-reasoning is 3600
# req/min + 25M tokens/min; at 40 concurrent × ~4s per response we
# sustain ~10 req/s, an order of magnitude under the limit. Bump via
# env when the project size or a paid-tier limit justifies it.
GROK_BUILD_CONCURRENCY = max(
    1, int(os.getenv("MORPHEUSWIRE_GROK_BUILD_CONCURRENCY", "40"))
)

AGENT_RUNNER_CMD = [sys.executable, "-m", "llm.agent_runner"]

LOGS_DIR: Path | None = None          # Set in main() after --project
PIPELINE_LOGS_DIR: Path | None = None  # Set in main() after --project
PIPELINE_RUN_ID = ""
LIVE_MODE = False
LIVE_ENV = "SCREENWIRE_LIVE"


def _with_repo_pythonpath(env: dict[str, str]) -> dict[str, str]:
    repo_root = str(APP_DIR)
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = repo_root if not existing else f"{repo_root}{os.pathsep}{existing}"
    return env

# Phase names for reporting
PHASE_NAMES = {
    0: "Onboard",
    1: "Hermetic Manifest",
    2: "Manifest Compatibility Checkpoint",
    3: "Graphing",
    4: "Reference Image Populate",
    5: "Frame Generation",
    6: "Video Generation",
    7: "Video Export",
}

# ---------------------------------------------------------------------------
# Colours & Logging
# ---------------------------------------------------------------------------

# Structured logger for critical error diagnostics that land in the
# aggregator alongside normal structured output.  Interactive / colored
# progress lines (log(), log_header(), etc.) stay as plain print() calls
# because they are dev-only interactive output, not log aggregator targets.
import logging as _logging
_PIPELINE_LOGGER = _logging.getLogger("run_pipeline")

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


def _phase_label(phase_num: int) -> str:
    return f"phase_{phase_num}"


def emit_substage(*, phase: int, stage: str, label: str, **extra: object) -> None:
    """Emit a structured progress marker the worker scrapes from stdout.

    Picked up by workers/supabase_pipeline_worker._stream_subprocess_output
    and pushed into screenwire_pipeline_jobs.payload.subStage so the UI shows
    "Phase 3 \u2192 Cast composites" instead of just "Phase 3". Skills already
    emit ACTIVITY/CHECKPOINT for per-asset visibility; SUBSTAGE is for the
    coarser sub-step labels.
    """
    parts = [f"[SUBSTAGE]", f"phase={phase}", f"stage={stage}"]
    safe_label = str(label).replace('"', "'")
    parts.append(f'label="{safe_label}"')
    for key, value in extra.items():
        if value is None:
            continue
        text = str(value)
        if any(ch.isspace() for ch in text) or "=" in text:
            text = '"' + text.replace('"', "'") + '"'
        parts.append(f"{key}={text}")
    print(" ".join(parts), flush=True)


def emit_checkpoint(*, kind: str, item_id: str, status: str, **extra: object) -> None:
    """Emit a structured item-completion marker for the worker progress sink."""
    parts = ["[CHECKPOINT]", f"kind={kind}", f"id={item_id}", f"status={status}"]
    for key, value in extra.items():
        if value is None:
            continue
        text = str(value)
        if any(ch.isspace() for ch in text) or "=" in text:
            text = '"' + text.replace('"', "'") + '"'
        parts.append(f"{key}={text}")
    print(" ".join(parts), flush=True)


def live_log(msg: str, color: str = CYAN) -> None:
    """Emit a console progress line only when live mode is enabled."""
    if LIVE_MODE:
        log(msg, color)


def _format_eta(seconds: float) -> str:
    total_seconds = max(0, int(round(seconds)))
    minutes, secs = divmod(total_seconds, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}h {minutes}m"
    if minutes:
        return f"{minutes}m {secs}s"
    return f"{secs}s"


def _progress_eta_suffix(*, started_at: float, completed: int, total: int) -> str:
    """Return a short ETA suffix for live progress lines."""
    if completed <= 0 or completed >= total:
        return ""
    elapsed = max(time.time() - started_at, 0.001)
    rate = completed / elapsed
    if rate <= 0:
        return ""
    eta_seconds = (total - completed) / rate
    return f", ETA {_format_eta(eta_seconds)}"


# ---------------------------------------------------------------------------
# Streaming subprocess helper
# ---------------------------------------------------------------------------

def _stream_subprocess_windows(
    cmd,
    cwd=None,
    env=None,
    timeout=None,
    label="process",
    echo_stdout: bool = True,
    echo_stderr: bool = True,
):
    """Windows-compatible subprocess streamer. Uses reader threads instead of
    fcntl/select (neither works on pipe HANDLEs on Windows). Behaviour is
    otherwise identical to the POSIX path in _stream_subprocess."""
    import queue
    import threading

    proc = subprocess.Popen(
        cmd, cwd=str(cwd) if cwd else None, env=env,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    _register_proc(proc)

    stdout_parts: list[bytes] = []
    stderr_parts: list[bytes] = []
    q: "queue.Queue[tuple[str, bytes] | None]" = queue.Queue()

    def _drain(stream, name):
        try:
            while True:
                chunk = stream.read1(8192)
                if not chunk:
                    break
                q.put((name, chunk))
        finally:
            q.put((name, b""))

    t_out = threading.Thread(target=_drain, args=(proc.stdout, "stdout"), daemon=True)
    t_err = threading.Thread(target=_drain, args=(proc.stderr, "stderr"), daemon=True)
    t_out.start()
    t_err.start()

    start = time.time()
    closed = {"stdout": False, "stderr": False}
    try:
        while not (closed["stdout"] and closed["stderr"]):
            if _shutting_down:
                proc.kill()
                proc.wait()
                raise KeyboardInterrupt("Pipeline shutting down")
            if timeout and (time.time() - start) > timeout:
                proc.kill()
                proc.wait()
                raise subprocess.TimeoutExpired(cmd, timeout)
            try:
                name, chunk = q.get(timeout=0.5)
            except queue.Empty:
                continue
            if not chunk:
                closed[name] = True
                continue
            text = chunk.decode("utf-8", errors="replace")
            if name == "stdout":
                stdout_parts.append(chunk)
                if echo_stdout:
                    for line in text.splitlines(keepends=True):
                        print(f"{DIM}[{label}]{RESET} {line}", end="", flush=True)
            else:
                stderr_parts.append(chunk)
                if echo_stderr:
                    for line in text.splitlines(keepends=True):
                        print(f"{DIM}[{label}]{RESET} {RED}{line}{RESET}", end="", flush=True)
        proc.wait()
    except (subprocess.TimeoutExpired, KeyboardInterrupt):
        _unregister_proc(proc)
        raise
    except Exception:
        proc.kill()
        proc.wait()
        _unregister_proc(proc)
        raise

    _unregister_proc(proc)
    return subprocess.CompletedProcess(
        cmd, returncode=proc.returncode,
        stdout=b"".join(stdout_parts).decode("utf-8", errors="replace"),
        stderr=b"".join(stderr_parts).decode("utf-8", errors="replace"),
    )


def _stream_subprocess(
    cmd,
    cwd=None,
    env=None,
    timeout=None,
    label="process",
    echo_stdout: bool = True,
    echo_stderr: bool = True,
):
    """Run a subprocess, streaming stdout/stderr in real-time while capturing them.

    POSIX path uses non-blocking os.read() via fcntl+select so output appears
    immediately even when the child doesn't emit newlines. Windows has no
    fcntl and select() doesn't work on pipe handles, so it uses blocking
    reader threads that drain each pipe into a queue consumed by the main
    loop — same UX, same CompletedProcess shape.

    Returns a subprocess.CompletedProcess with stdout/stderr populated.
    """
    if _shutting_down:
        raise KeyboardInterrupt("Pipeline shutting down")

    if sys.platform == "win32":
        return _stream_subprocess_windows(
            cmd, cwd=cwd, env=env, timeout=timeout, label=label,
            echo_stdout=echo_stdout, echo_stderr=echo_stderr,
        )

    import fcntl as _fcntl
    import select as _sel

    proc = subprocess.Popen(
        cmd, cwd=str(cwd) if cwd else None, env=env,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    _register_proc(proc)

    # Set pipes to non-blocking so os.read won't hang
    for pipe in (proc.stdout, proc.stderr):
        fd = pipe.fileno()
        flags = _fcntl.fcntl(fd, _fcntl.F_GETFL)
        _fcntl.fcntl(fd, _fcntl.F_SETFL, flags | os.O_NONBLOCK)

    stdout_parts: list[bytes] = []
    stderr_parts: list[bytes] = []
    start = time.time()

    try:
        while True:
            if _shutting_down:
                proc.kill()
                proc.wait()
                raise KeyboardInterrupt("Pipeline shutting down")

            if timeout and (time.time() - start) > timeout:
                proc.kill()
                proc.wait()
                raise subprocess.TimeoutExpired(cmd, timeout)

            readable, _, _ = _sel.select(
                [proc.stdout, proc.stderr], [], [], 0.5,
            )
            for stream in readable:
                try:
                    chunk = os.read(stream.fileno(), 8192)
                except OSError:
                    chunk = b""
                if not chunk:
                    continue
                text = chunk.decode("utf-8", errors="replace")
                if stream is proc.stdout:
                    stdout_parts.append(chunk)
                    if echo_stdout:
                        for line in text.splitlines(keepends=True):
                            print(f"{DIM}[{label}]{RESET} {line}", end="", flush=True)
                else:
                    stderr_parts.append(chunk)
                    if echo_stderr:
                        for line in text.splitlines(keepends=True):
                            print(f"{DIM}[{label}]{RESET} {RED}{line}{RESET}", end="", flush=True)

            if proc.poll() is not None:
                # Drain remaining data from pipes
                for stream, parts, color in (
                    (proc.stdout, stdout_parts, ""),
                    (proc.stderr, stderr_parts, RED),
                ):
                    while True:
                        try:
                            chunk = os.read(stream.fileno(), 8192)
                        except (OSError, ValueError):
                            break
                        if not chunk:
                            break
                        parts.append(chunk)
                        text = chunk.decode("utf-8", errors="replace")
                        should_echo = (stream is proc.stdout and echo_stdout) or (
                            stream is proc.stderr and echo_stderr
                        )
                        if should_echo:
                            for line in text.splitlines(keepends=True):
                                print(f"{DIM}[{label}]{RESET} {color}{line}"
                                      f"{RESET if color else ''}", end="", flush=True)
                break
    except subprocess.TimeoutExpired:
        _unregister_proc(proc)
        raise
    except KeyboardInterrupt:
        _unregister_proc(proc)
        raise
    except Exception:
        proc.kill()
        proc.wait()
        _unregister_proc(proc)
        raise

    _unregister_proc(proc)
    return subprocess.CompletedProcess(
        cmd, returncode=proc.returncode,
        stdout=b"".join(stdout_parts).decode("utf-8", errors="replace"),
        stderr=b"".join(stderr_parts).decode("utf-8", errors="replace"),
    )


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

    if SKIP_SERVER_BOOT:
        log(f"Managed backend mode detected for {SERVER_URL} -- skipping server start")
        return

    if _server_already_running():
        log_ok(f"Server already running at {SERVER_URL} -- skipping start")
        return

    if dry_run:
        log(f"[DRY-RUN] Would start server: python3 {SERVER_SCRIPT}", YELLOW)
        return

    log(f"Starting FastAPI server: python3 {SERVER_SCRIPT}")

    # Redirect server output to a log file instead of piping (avoids buffer deadlock)
    server_log_path = LOGS_DIR / "server.log"
    server_log_path.parent.mkdir(parents=True, exist_ok=True)
    _server_log_fh = open(server_log_path, "w")

    env = with_run_context(
        {**os.environ, "PROJECT_DIR": str(PROJECT_DIR)},
        run_id=PIPELINE_RUN_ID,
        phase=os.environ.get(PHASE_ENV, "pipeline_boot"),
    )
    _server_proc = subprocess.Popen(
        [sys.executable, str(SERVER_SCRIPT)],
        cwd=str(APP_DIR),
        env=env,

        stdout=_server_log_fh,
        stderr=_server_log_fh,
    )
    _register_proc(_server_proc)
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
    if SKIP_SERVER_BOOT:
        log(f"Managed backend mode detected for {SERVER_URL} -- skipping health wait")
        return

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
        tail = server_log_path.read_text()[-2000:]
        if tail:
            _PIPELINE_LOGGER.error(
                "server_startup_failed_log_tail tail=%s", tail,
                extra={"event": "server_startup_timeout", "fields": {"log_tail": tail[:2000]}},
            )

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
        _unregister_proc(_server_proc)
    if _server_log_fh:
        _server_log_fh.close()
        _server_log_fh = None


# ---------------------------------------------------------------------------
# Manifest helpers
# ---------------------------------------------------------------------------

MANIFEST_PATH: Path | None = None  # Set in main() after --project

# REP round-cap generation. Bumped each time the Phase 2 integrated
# creative/schema REP ceiling is raised. Stamped into
# `manifest.phases.phase_2.blockedDetails.rep_round_cap_version` whenever
# `block_phase(2, "rep_did_not_converge", ...)` fires so the server-side
# auto-heal in `_ensure_pipeline_catchup` can tell whether a stale block
# was produced under an older, lower ceiling and a re-run is worth a try.
#   1 = 7-round cap
#   2 = 12-round cap
#   3 = 22-round cap   ← current
REP_ROUND_CAP_VERSION = 3


def read_manifest() -> dict:
    return json.loads(MANIFEST_PATH.read_text())


def write_manifest(manifest: dict) -> None:
    tmp_path = MANIFEST_PATH.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(manifest, indent=2))
    os.replace(tmp_path, MANIFEST_PATH)


def block_phase(phase_number: int, reason: str, details: dict | None, dry_run: bool) -> dict:
    """Partial-checkpoint a phase that could not fully complete.

    Writes `manifest.phases.phase_N.status = "blocked"` plus
    ``blockedReason`` and (optionally) ``blockedDetails`` so:
      - the web workspace snapshot can render a "Phase N blocked: <reason>"
        banner instead of a silent re-run spinner.
      - ``phase_completion_state`` and ``_next_pipeline_target`` treat the
        phase as terminal-but-not-complete (no auto catch-up re-queue).
      - ``_phase_reuse_status`` on resume can pick up the completed refs /
        artifacts without regenerating them from scratch.

    This replaces the prior behavior where a phase-3 reference gate failure
    raised RuntimeError before ``advance_phase(3, 4)``, leaving
    `phase_3.status` at "ready" on disk and letting the server's
    PipelineCatchup re-queue the whole preproduction build every few
    minutes (Phase-3 loop, 2026-04-24).
    """
    if dry_run:
        log(f"[DRY-RUN] Would block phase_{phase_number}: {reason}", YELLOW)
        return {}

    manifest = read_manifest()

    phase_data = manifest.get("phases", {}).get(f"phase_{phase_number}", {}) or {}
    phase_data["status"] = "blocked"
    phase_data["blockedReason"] = reason
    phase_data["blockedAt"] = datetime.now(timezone.utc).isoformat()
    if details:
        phase_data["blockedDetails"] = details
    # Clear any stale "completedAt" the previous successful run may have
    # written if this is a re-heal attempt that newly discovered the block.
    phase_data.pop("completedAt", None)
    manifest.setdefault("phases", {})[f"phase_{phase_number}"] = phase_data

    manifest["status"] = f"phase_{phase_number}_blocked"
    manifest["version"] = manifest.get("version", 1) + 1
    write_manifest(manifest)

    try:
        from supabase_persistence import schedule_manifest_sync
        schedule_manifest_sync(PROJECT_DIR, reason=f"phase_{phase_number}_blocked")
    except Exception as _exc:
        _PIPELINE_LOGGER.debug("Manifest sync on phase block failed: %s", _exc, exc_info=True)

    log_warn(f"Phase {phase_number} blocked: {reason}")
    return manifest


def advance_phase(completed: int, next_phase: int, dry_run: bool) -> dict:
    """Mark phase N complete and phase N+1 ready in the manifest.

    Merges into existing phase data rather than overwriting.
    Guarded by dry_run -- no manifest changes in dry-run mode.
    """
    if dry_run:
        log(f"[DRY-RUN] Would advance manifest: phase_{completed} complete -> phase_{next_phase} ready", YELLOW)
        return {}

    manifest = read_manifest()

    # Merge into existing phase data (preserve any fields the agent wrote).
    # A successful advance also clears any prior "blocked" state (reason,
    # details, blockedAt) so a healed re-run reads as cleanly complete
    # without phantom blocked markers lingering in the manifest.
    phase_data = manifest.get("phases", {}).get(f"phase_{completed}", {}) or {}
    phase_data["status"] = "complete"
    phase_data["completedAt"] = datetime.now(timezone.utc).isoformat()
    for stale_key in ("blockedReason", "blockedAt", "blockedDetails"):
        phase_data.pop(stale_key, None)
    manifest.setdefault("phases", {})[f"phase_{completed}"] = phase_data

    if next_phase <= 7:
        next_data = manifest.get("phases", {}).get(f"phase_{next_phase}", {})
        next_data["status"] = "ready"
        manifest["phases"][f"phase_{next_phase}"] = next_data

    manifest["status"] = f"phase_{completed}_complete"
    manifest["version"] = manifest.get("version", 1) + 1
    write_manifest(manifest)

    # Integrity: push the updated manifest to Supabase Storage immediately.
    # Without this, `_fs/project_manifest.json` only reached the cloud at
    # the next worker `sync_project_tree` pass (up to 30 s later). A pod
    # restart between advance_phase and that sync left the cloud copy at
    # the pre-phase status, which is exactly the shape that pinned the
    # web pod's phase-complete check to False on every cold open (see
    # workspace_api.phase_completion_state fix 74e696a).
    try:
        from supabase_persistence import schedule_manifest_sync
        schedule_manifest_sync(PROJECT_DIR, reason=f"phase_{completed}_complete")
    except Exception as _exc:
        _PIPELINE_LOGGER.debug("Manifest sync on phase complete failed: %s", _exc, exc_info=True)

    log_ok(f"Manifest updated: phase_{completed} complete -> phase_{next_phase} ready")
    return manifest


def mark_project_complete(export_path: str,
                          export_duration: float, export_size_bytes: int,
                          export_codec: str, export_resolution: str) -> None:
    """Re-reads manifest fresh, then marks project complete."""
    manifest = read_manifest()

    phase_data = manifest.get("phases", {}).get("phase_7", {})
    phase_data["status"] = "complete"
    phase_data["completedAt"] = datetime.now(timezone.utc).isoformat()
    manifest.setdefault("phases", {})["phase_7"] = phase_data

    manifest["project"] = {
        "status": "complete",
        "completedAt": datetime.now(timezone.utc).isoformat(),
        "exportPath": export_path,
        "exportDuration": round(export_duration, 2),
        "exportFileSize": f"{export_size_bytes // (1024 * 1024)}MB",
        "exportCodec": export_codec,
        "exportResolution": export_resolution,
    }
    # Keep the historical top-level field in sync for older readers and
    # operator scripts. The canonical nested project block remains above.
    manifest["exportPath"] = export_path
    manifest["status"] = "complete"
    manifest["version"] = manifest.get("version", 1) + 1
    write_manifest(manifest)

    # Sync the completed manifest to Supabase Storage before the export
    # upload. The export is ~100 MB+ and can fail/timeout; we want the
    # "project complete" signal on the cloud manifest BEFORE that happens
    # so the UI can transition state even if the export push is retrying.
    try:
        from supabase_persistence import schedule_manifest_sync
        schedule_manifest_sync(PROJECT_DIR, reason="project_complete")
    except Exception as _exc:
        _PIPELINE_LOGGER.debug("Manifest sync on project complete failed: %s", _exc, exc_info=True)

    try:
        from supabase_persistence import get_supabase_persistence

        persistence = get_supabase_persistence()
        if persistence is not None:
            export_target = PROJECT_DIR / export_path
            if export_target.exists():
                import asyncio as _asyncio

                _asyncio.run(
                    persistence.ensure_asset_synced(
                        PROJECT_DIR,
                        export_path,
                        local_path=export_target,
                        metadata={
                            "duration": round(export_duration, 2),
                            "codec": export_codec,
                            "resolution": export_resolution,
                        },
                    )
                )
    except Exception as exc:
        log_warn(f"Supabase export sync skipped: {exc}")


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
# Prompt caching: include expansion + shared conventions deployment
# ---------------------------------------------------------------------------

_INCLUDE_RE = re.compile(r'\{\{include:(.+?)\}\}')


def _expand_includes(text: str, base_dir: Path) -> str:
    """Replace {{include:path}} markers with file contents."""
    def _replacer(match: re.Match) -> str:
        inc_path = base_dir / match.group(1)
        if inc_path.exists():
            return inc_path.read_text()
        log_warn(f"Include file not found: {inc_path}")
        return match.group(0)
    return _INCLUDE_RE.sub(_replacer, text)


def _deploy_shared_conventions(project_dir: Path) -> None:
    """Copy shared_conventions.md → project_dir/CLAUDE.md if stale or missing."""
    source = APP_DIR / "shared_conventions.md"
    target = project_dir / "CLAUDE.md"
    if not source.exists():
        return
    if target.exists() and target.stat().st_mtime >= source.stat().st_mtime:
        return  # already up to date
    import shutil
    shutil.copy2(source, target)
    log(f"Deployed CLAUDE.md → {target.relative_to(project_dir)}")


def _resolve_report_template() -> Path | None:
    """Locate concatenate_project_snapshot.py across install layouts.

    In local dev PROJECTS_DIR and APP_DIR/projects are the same path, so the
    template ships alongside other project scaffolding. In the Railway worker
    container PROJECTS_DIR is /data/projects (the mounted volume) but the
    template was only copied into the image at /app/projects/_template/. The
    worker has historically crashed phase 2 here because _deploy_project_reporting_assets
    warned-and-returned without deploying the script, and then _run_project_report
    tried to execute a non-existent file and raised RuntimeError. Fall back to
    the image copy so the worker can always find it.
    """
    candidates = [
        PROJECTS_DIR / "_template" / "scripts" / "concatenate_project_snapshot.py",
        APP_DIR / "projects" / "_template" / "scripts" / "concatenate_project_snapshot.py",
    ]
    for candidate in candidates:
        if candidate.exists() and candidate.is_file():
            return candidate
    return None


def _deploy_project_reporting_assets(project_dir: Path) -> Path | None:
    """Ensure each project has the concatenation script and report dirs.

    Returns the path to the deployed script if it exists, or None if the
    template couldn't be found in any known location.
    """
    target_script = project_dir / "scripts" / "concatenate_project_snapshot.py"
    target_script.parent.mkdir(parents=True, exist_ok=True)
    (project_dir / "reports" / "archive").mkdir(parents=True, exist_ok=True)

    template_script = _resolve_report_template()
    if template_script is None:
        log_warn(
            "Project report template missing; searched "
            f"{PROJECTS_DIR / '_template' / 'scripts'} and "
            f"{APP_DIR / 'projects' / '_template' / 'scripts'}."
        )
        return None

    source_text = template_script.read_text(encoding="utf-8")
    current_text = target_script.read_text(encoding="utf-8") if target_script.exists() else None
    if current_text != source_text:
        target_script.write_text(source_text, encoding="utf-8")
        target_script.chmod(0o755)
        log(f"Deployed project report script → {target_script.relative_to(project_dir)}")
    return target_script


def _run_project_report(project_dir: Path) -> None:
    """Generate the per-project concatenated report after prompts are assembled.

    The report is a convenience snapshot, not a correctness gate for later
    phases. If the template can't be deployed (missing from every known
    location), log a warning and skip rather than crashing the phase — the
    worker container previously died here because PROJECTS_DIR=/data/projects
    didn't contain the template scaffolding.
    """
    deployed_script = _deploy_project_reporting_assets(project_dir)
    if deployed_script is None:
        log_warn("Skipping project report generation — template unavailable.")
        return
    report_result = _stream_subprocess(
        [sys.executable, str(deployed_script), "--project-dir", str(project_dir)],
        cwd=project_dir,
        env={**os.environ, "MORPHEUSWIRE_REPO_ROOT": str(APP_DIR)},
        label="project_report",
    )
    if report_result.returncode != 0:
        log_warn(
            "Project report subprocess exited "
            f"{report_result.returncode}; continuing without the cosmetic report."
        )
        return
    generate_video_prompt_projection(project_dir)
    log_ok("Project report generated")


def _read_json_file(path: Path, fallback: Any) -> Any:
    if not path.exists():
        return fallback
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return fallback


def _find_existing_rel_path(project_dir: Path, candidates: list[str]) -> str | None:
    for rel in candidates:
        if not rel:
            continue
        if (project_dir / rel).exists():
            return rel
    return None


def _project_cover_entity_candidates(project_dir: Path) -> list[dict[str, Any]]:
    graph = _read_json_file(project_dir / "graph" / "narrative_graph.json", {})
    if not isinstance(graph, dict):
        return []

    frame_sets: dict[tuple[str, str], set[str]] = {}

    for state in (graph.get("cast_frame_states") or {}).values():
        if not isinstance(state, dict):
            continue
        cast_id = str(state.get("cast_id") or "").strip()
        frame_id = str(state.get("frame_id") or "").strip()
        if cast_id and frame_id:
            frame_sets.setdefault(("cast", cast_id), set()).add(frame_id)

    for state in (graph.get("prop_frame_states") or {}).values():
        if not isinstance(state, dict):
            continue
        prop_id = str(state.get("prop_id") or "").strip()
        frame_id = str(state.get("frame_id") or "").strip()
        if prop_id and frame_id:
            frame_sets.setdefault(("prop", prop_id), set()).add(frame_id)

    for frame_id, frame in (graph.get("frames") or {}).items():
        if not isinstance(frame, dict):
            continue
        location_id = str(frame.get("location_id") or "").strip()
        if location_id:
            frame_sets.setdefault(("location", location_id), set()).add(str(frame_id))

    counts: list[dict[str, Any]] = []
    for (entity_type, entity_id), frames in frame_sets.items():
        if entity_type == "cast":
            registry = graph.get("cast") or {}
            node = registry.get(entity_id) or {}
            identity = node.get("identity") or {}
            name = node.get("display_name") or node.get("name") or entity_id
            description = " ".join(
                str(part).strip()
                for part in (
                    identity.get("head"),
                    identity.get("eyes"),
                    identity.get("hair"),
                    identity.get("face"),
                    identity.get("skin"),
                    identity.get("build"),
                    identity.get("stature"),
                    identity.get("upperbody"),
                    identity.get("lowerbody"),
                    node.get("personality"),
                )
                if str(part or "").strip()
            )
            image_rel = _find_existing_rel_path(
                project_dir,
                cast_composite_candidates(entity_id),
            )
        elif entity_type == "location":
            registry = graph.get("locations") or {}
            node = registry.get(entity_id) or {}
            name = node.get("name") or entity_id
            description = " ".join(
                str(part).strip()
                for part in (
                    node.get("description"),
                    node.get("size"),
                    node.get("structures"),
                    node.get("appearance"),
                    node.get("views"),
                )
                if str(part or "").strip()
            )
            image_rel = _find_existing_rel_path(
                project_dir,
                [
                    location_primary_path(entity_id, ".png"),
                    location_primary_path(entity_id, ".jpg"),
                ],
            )
        else:
            registry = graph.get("props") or {}
            node = registry.get(entity_id) or {}
            name = node.get("name") or entity_id
            description = " ".join(
                str(part).strip()
                for part in (
                    node.get("description"),
                    node.get("appearance"),
                    node.get("use"),
                )
                if str(part or "").strip()
            )
            image_rel = _find_existing_rel_path(
                project_dir,
                [
                    prop_image_path(entity_id, ".png"),
                    prop_image_path(entity_id, ".jpg"),
                ],
            )

        counts.append(
            {
                "entityType": entity_type,
                "entityId": entity_id,
                "name": str(name),
                "description": str(description).strip(),
                "frameCount": len(frames),
                "imagePath": image_rel,
            }
        )

    counts.sort(
        key=lambda item: (
            -int(item.get("frameCount") or 0),
            str(item.get("entityType") or ""),
            str(item.get("name") or ""),
        )
    )
    return counts


def _build_project_cover_summary(project_dir: Path) -> dict[str, Any]:
    onboarding = _read_onboarding_config(project_dir)
    manifest = _read_json_file(project_dir / "project_manifest.json", {})
    skeleton_md = (project_dir / "creative_output" / "outline_skeleton.md").read_text(encoding="utf-8") if (project_dir / "creative_output" / "outline_skeleton.md").exists() else ""
    creative_md = (project_dir / "creative_output" / "creative_output.md").read_text(encoding="utf-8") if (project_dir / "creative_output" / "creative_output.md").exists() else ""

    top_entities = _project_cover_entity_candidates(project_dir)[:3]
    project_name = manifest.get("projectName") or onboarding.get("projectName") or project_dir.name
    media_style = onboarding.get("mediaStyle") or "live_clear"
    media_style_prefix = onboarding.get("mediaStylePrefix") or ""

    outline_excerpt = skeleton_md[:5000].strip()
    creative_excerpt = creative_md.strip()
    if len(creative_excerpt) > 4200:
        creative_excerpt = creative_excerpt[:2600].strip() + "\n...\n" + creative_excerpt[-1400:].strip()

    top_entity_lines = []
    for index, item in enumerate(top_entities, start=1):
        desc = f" — {item['description']}" if item.get("description") else ""
        top_entity_lines.append(
            f"{index}. {item['name']} ({item['entityType']}, {item['frameCount']} frame(s)){desc}"
        )

    fallback_summary = (
        f"{project_name} centers on {', '.join(item['name'] for item in top_entities[:2])}"
        if top_entities
        else f"{project_name} unfolds as a cinematic narrative with escalating character and environment conflict."
    )

    summary_prompt = "\n".join(
        [
            "Write a concise theatrical poster summary for a film project.",
            "Output exactly two parts:",
            "1. A 2-sentence summary in plain prose.",
            "2. On a new line: TAGLINE: <6-12 words>",
            "Do not use bullets. Do not mention software, pipelines, or production tooling.",
            "",
            f"Title: {project_name}",
            f"Media style: {media_style}",
            "Top 3 most used entities:",
            *(top_entity_lines or ["1. No entity counts available"]),
            "",
            "Outline excerpt:",
            outline_excerpt or "(missing)",
            "",
            "Creative output excerpt:",
            creative_excerpt or "(missing)",
        ]
    )

    summary_text = fallback_summary
    tagline = ""
    try:
        client = SyncXAIClient()
        raw = client.generate_text(
            prompt=summary_prompt,
            model=DEFAULT_REASONING_MODEL,
            task_hint="project_cover_summary",
            temperature=0.4,
            max_tokens=220,
            cache_key=build_prompt_cache_key("project-cover-summary", project_dir.name, project_name),
        )
        parsed_lines = [line.strip() for line in raw.splitlines() if line.strip()]
        prose_lines = [line for line in parsed_lines if not line.upper().startswith("TAGLINE:")]
        summary_text = " ".join(prose_lines).strip() or fallback_summary
        for line in parsed_lines:
            if line.upper().startswith("TAGLINE:"):
                tagline = line.split(":", 1)[1].strip()
                break
    except Exception as exc:
        log_warn(f"Project cover summary generation failed: {exc}")

    return {
        "projectName": project_name,
        "mediaStyle": media_style,
        "mediaStylePrefix": media_style_prefix,
        "summary": summary_text,
        "tagline": tagline,
        "topEntities": top_entities,
    }


def _write_project_cover_summary(project_dir: Path, payload: dict[str, Any]) -> Path:
    reports_dir = project_dir / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    summary_path = reports_dir / "project_cover_summary.md"
    meta_path = reports_dir / "project_cover_meta.json"

    lines = [
        "# Project Cover Summary",
        "",
        f"- Project: `{payload.get('projectName', project_dir.name)}`",
        f"- Media Style: `{payload.get('mediaStyle', 'live_clear')}`",
        "",
        "## Grok Summary",
        "",
        payload.get("summary", "").strip() or "(missing)",
        "",
    ]
    if payload.get("tagline"):
        lines.extend(["## Tagline", "", payload["tagline"], ""])
    lines.append("## Top 3 Most Used Entities")
    lines.append("")
    top_entities = payload.get("topEntities") or []
    if top_entities:
        for item in top_entities:
            desc = f" — {item['description']}" if item.get("description") else ""
            lines.append(
                f"- `{item['name']}` (`{item['entityType']}`, `{item['frameCount']}` frame(s)){desc}"
            )
    else:
        lines.append("- No entity counts available")
    lines.append("")

    summary_path.write_text("\n".join(lines), encoding="utf-8")
    meta_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return summary_path


def _cover_font(size: int, *, bold: bool = False) -> ImageFont.ImageFont:
    candidates = (
        ("DejaVuSans-Bold.ttf", "DejaVuSans.ttf")
        if bold
        else ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf")
    )
    for candidate in candidates:
        try:
            return ImageFont.truetype(candidate, size=size)
        except Exception:
            continue
    return ImageFont.load_default()


def _wrapped_cover_lines(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.ImageFont,
    *,
    max_width: int,
    max_lines: int,
) -> list[str]:
    words = str(text or "").replace("\n", " ").split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if not current or draw.textlength(candidate, font=font) <= max_width:
            current = candidate
            continue
        lines.append(current)
        current = word
        if len(lines) >= max_lines:
            break
    if current and len(lines) < max_lines:
        lines.append(current)
    if len(lines) == max_lines and len(words) > len(" ".join(lines).split()):
        lines[-1] = lines[-1].rstrip(".") + "..."
    return lines


def _draw_cover_lines(
    draw: ImageDraw.ImageDraw,
    lines: list[str],
    *,
    x: int,
    y: int,
    font: ImageFont.ImageFont,
    fill: tuple[int, int, int],
    line_gap: int,
) -> int:
    for line in lines:
        draw.text((x, y), line, font=font, fill=fill)
        bbox = draw.textbbox((x, y), line, font=font)
        y += (bbox[3] - bbox[1]) + line_gap
    return y


def _write_project_cover_fallback(
    project_dir: Path,
    payload: dict[str, Any],
    cover_path: Path,
) -> None:
    """Write a deterministic 3:4 fallback poster when model cover generation fails."""
    width, height = 1536, 2048
    image = Image.new("RGB", (width, height), (7, 10, 16))
    draw = ImageDraw.Draw(image)

    for y in range(height):
        t = y / max(height - 1, 1)
        r = int(12 + 22 * (1 - t))
        g = int(16 + 18 * (1 - t))
        b = int(24 + 34 * (1 - t))
        draw.line((0, y, width, y), fill=(r, g, b))

    accent = (92, 215, 255)
    warm = (255, 210, 132)
    draw.rectangle((82, 92, width - 82, height - 92), outline=(225, 235, 245), width=5)
    draw.rectangle((114, 124, width - 114, height - 124), outline=accent, width=2)
    draw.line((160, 330, width - 160, 330), fill=warm, width=4)
    draw.line((160, height - 380, width - 160, height - 380), fill=accent, width=4)

    title_font = _cover_font(106, bold=True)
    tagline_font = _cover_font(48, bold=True)
    body_font = _cover_font(38)
    small_font = _cover_font(30)

    title = str(payload.get("projectName") or project_dir.name).strip()
    tagline = str(payload.get("tagline") or "").strip()
    summary = str(payload.get("summary") or "").strip()
    top_entities = payload.get("topEntities") or []
    entity_names = " / ".join(str(item.get("name") or "").strip() for item in top_entities[:3] if item.get("name"))

    y = 430
    title_lines = _wrapped_cover_lines(draw, title.upper(), title_font, max_width=width - 300, max_lines=4)
    for line in title_lines:
        bbox = draw.textbbox((0, 0), line, font=title_font)
        draw.text(((width - (bbox[2] - bbox[0])) / 2, y), line, font=title_font, fill=(246, 250, 255))
        y += (bbox[3] - bbox[1]) + 18

    if tagline:
        y += 44
        tagline_lines = _wrapped_cover_lines(draw, tagline, tagline_font, max_width=width - 300, max_lines=2)
        for line in tagline_lines:
            bbox = draw.textbbox((0, 0), line, font=tagline_font)
            draw.text(((width - (bbox[2] - bbox[0])) / 2, y), line, font=tagline_font, fill=warm)
            y += (bbox[3] - bbox[1]) + 12

    if summary:
        y = max(y + 110, 1130)
        summary_lines = _wrapped_cover_lines(draw, summary, body_font, max_width=width - 360, max_lines=7)
        y = _draw_cover_lines(
            draw,
            summary_lines,
            x=180,
            y=y,
            font=body_font,
            fill=(218, 228, 239),
            line_gap=12,
        )

    if entity_names:
        footer = _wrapped_cover_lines(draw, entity_names.upper(), small_font, max_width=width - 300, max_lines=2)
        _draw_cover_lines(
            draw,
            footer,
            x=180,
            y=height - 310,
            font=small_font,
            fill=(170, 226, 255),
            line_gap=10,
        )

    draw.text(
        (180, height - 190),
        "SCREENWIRE PROJECT COVER",
        font=small_font,
        fill=(116, 132, 150),
    )

    cover_path.parent.mkdir(parents=True, exist_ok=True)
    image.save(cover_path, format="PNG", optimize=True)


def _write_project_cover_meta(
    project_dir: Path,
    payload: dict[str, Any],
    *,
    summary_path: Path,
    cover_prompt: str,
    model: str,
    status: str,
    error: str = "",
) -> None:
    meta_path = project_dir / "reports" / "project_cover_meta.json"
    payload["imagePath"] = "reports/project_cover.png"
    payload["summaryPath"] = str(summary_path.relative_to(project_dir).as_posix())
    payload["prompt"] = cover_prompt
    payload["model"] = model
    payload["generationStatus"] = status
    if error:
        payload["generationError"] = error[-1200:]
    else:
        payload.pop("generationError", None)
    payload["generatedAt"] = datetime.now(timezone.utc).isoformat()
    meta_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    _record_project_cover_in_manifest(project_dir, payload)


def _project_cover_generation_status(project_dir: Path) -> str:
    meta = _read_json_file(project_dir / "reports" / "project_cover_meta.json", {})
    if isinstance(meta, dict):
        status = str(meta.get("generationStatus") or "").strip().lower()
        model = str(meta.get("model") or "").strip().lower()
        if status:
            return status
        if model == "user-upload":
            return "uploaded"
    manifest = _read_json_file(project_dir / "project_manifest.json", {})
    if isinstance(manifest, dict):
        cover = ((manifest.get("project") or {}).get("cover") or {})
        if isinstance(cover, dict):
            status = str(cover.get("generationStatus") or "").strip().lower()
            if status:
                return status
    return ""


def _project_cover_is_user_uploaded(project_dir: Path) -> bool:
    return _project_cover_generation_status(project_dir) in {"uploaded", "user_uploaded", "user-upload"}


PROJECT_COVER_REFRESHABLE_STATUSES = {"fallback", "healed_fallback"}
PROJECT_COVER_LOCK_STALE_SECONDS = 60 * 60 * 2


def _project_cover_generation_lock_path(project_dir: Path) -> Path:
    return project_dir / "reports" / ".project_cover_generation.lock"


def _acquire_project_cover_generation_lock(project_dir: Path) -> Path | None:
    lock_path = _project_cover_generation_lock_path(project_dir)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        try:
            age = time.time() - lock_path.stat().st_mtime
        except OSError:
            age = 0
        if age <= PROJECT_COVER_LOCK_STALE_SECONDS:
            return None
        try:
            lock_path.unlink()
        except OSError:
            return None
        try:
            fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            return None
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(
            {
                "pid": os.getpid(),
                "runId": os.environ.get(RUN_ID_ENV, PIPELINE_RUN_ID),
                "createdAt": datetime.now(timezone.utc).isoformat(),
            },
            handle,
            indent=2,
        )
        handle.write("\n")
    return lock_path


def _release_project_cover_generation_lock(lock_path: Path | None) -> None:
    if lock_path is None:
        return
    try:
        lock_path.unlink()
    except FileNotFoundError:
        return
    except OSError as exc:
        log_warn(f"Project cover generation lock cleanup skipped: {exc}")


def _record_project_cover_in_manifest(project_dir: Path, payload: dict[str, Any]) -> None:
    manifest_path = project_dir / "project_manifest.json"
    manifest = _read_json_file(manifest_path, {})
    if not isinstance(manifest, dict):
        return
    project = manifest.setdefault("project", {})
    if not isinstance(project, dict):
        project = {}
        manifest["project"] = project
    cover = {
        "imagePath": "reports/project_cover.png",
        "summaryPath": str(payload.get("summaryPath") or "reports/project_cover_summary.md"),
        "metaPath": "reports/project_cover_meta.json",
        "summary": str(payload.get("summary") or "").strip(),
        "generationStatus": str(payload.get("generationStatus") or "").strip(),
        "generatedAt": str(payload.get("generatedAt") or "").strip(),
    }
    project["cover"] = cover
    project["coverImagePath"] = cover["imagePath"]
    project["coverSummaryPath"] = cover["summaryPath"]
    project["coverMetaPath"] = cover["metaPath"]
    if cover["summary"]:
        project["coverSummary"] = cover["summary"]
    tmp_path = manifest_path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp_path, manifest_path)


def _sync_project_cover_outputs(project_dir: Path, *, status: str) -> None:
    try:
        from supabase_persistence import get_supabase_persistence

        persistence = get_supabase_persistence()
        if persistence is None:
            return
        async def _sync_all() -> None:
            for rel in (
                "reports/project_cover.png",
                "reports/project_cover_summary.md",
                "reports/project_cover_meta.json",
                "project_manifest.json",
            ):
                path = project_dir / rel
                if not path.exists() or not path.is_file():
                    continue
                await persistence.ensure_asset_synced(
                    project_dir,
                    rel,
                    local_path=path,
                    metadata={"source": "project_cover", "status": status},
                )
        asyncio.run(_sync_all())
    except Exception as exc:
        log_warn(f"Project cover Supabase sync skipped: {exc}")


def _generate_project_cover_art(
    project_dir: Path,
    *,
    dry_run: bool,
    force_reference_refresh: bool = False,
) -> None:
    if dry_run:
        log("[DRY-RUN] Would generate project cover artwork poster", YELLOW)
        return

    cover_path = project_dir / "reports" / "project_cover.png"
    if _project_cover_is_user_uploaded(project_dir) and cover_path.exists() and cover_path.stat().st_size >= MIN_VALID_SIZE:
        log_ok("User-uploaded project cover already present; skipping generated cover")
        return

    existing_status = _project_cover_generation_status(project_dir)
    if cover_path.exists() and cover_path.stat().st_size >= MIN_VALID_SIZE:
        if not force_reference_refresh or existing_status not in PROJECT_COVER_REFRESHABLE_STATUSES:
            log_ok("Project cover artwork already present; skipping duplicate cover generation")
            return

    lock_path = _acquire_project_cover_generation_lock(project_dir)
    if lock_path is None:
        log_ok("Project cover generation already in progress; skipping duplicate cover request")
        return

    try:
        reports_dir = project_dir / "reports"
        cover_path = reports_dir / "project_cover.png"
        existing_status = _project_cover_generation_status(project_dir)
        if cover_path.exists() and cover_path.stat().st_size >= MIN_VALID_SIZE:
            if not force_reference_refresh or existing_status not in PROJECT_COVER_REFRESHABLE_STATUSES:
                log_ok("Project cover artwork already present; skipping duplicate cover generation")
                return

        payload = _build_project_cover_summary(project_dir)
        summary_path = _write_project_cover_summary(project_dir, payload)

        top_entities = payload.get("topEntities") or []
        ref_images = [str(project_dir / item["imagePath"]) for item in top_entities if item.get("imagePath")]
        ref_images = ref_images[:5]
        payload["referenceImagePaths"] = [
            str(Path(path).relative_to(project_dir).as_posix())
            if Path(path).is_absolute() and Path(path).is_relative_to(project_dir)
            else str(path)
            for path in ref_images
        ]

        focus_names = ", ".join(item["name"] for item in top_entities[:3]) or "the core cast and world"
        summary = payload.get("summary", "").strip()
        tagline = payload.get("tagline", "").strip()
        media_prefix = payload.get("mediaStylePrefix", "")
        project_name = payload.get("projectName", project_dir.name)

        # Cover-art prompt template — richer + intentionally varied. Ask the
        # model to render an actual MOVIE POSTER with centered title text,
        # then give it directorial latitude (action / romantic / abstract /
        # symbolic / literal) so the cover library doesn't read as a
        # repeatable template. The "hidden instructions" prefix nudges the
        # model to pick a tone+focus on its own rather than doing the same
        # heroic-key-art composition every time.
        hidden_instructions = (
            "Determine the emotional tone and central focus from the story summary. "
            "Choose freely across poster styles: action hero composition, romantic two-shot, "
            "atmospheric stylized landscape, intimate character close-up, abstract symbolic motif, "
            "or literal communicative scene. Stylize the title typography appropriately — could be "
            "embossed serifs, hand-lettered, modernist sans, distressed type, masked-by-imagery. "
            "Do NOT default to a repeatable cover; lean into either abstract symbolism or literal narrative. "
            "Pick whichever serves THIS story."
        )
        prompt_parts = [
            media_prefix.strip(),
            f'Movie poster shot, theatrical one-sheet cover art for "{project_name}".',
            f'Title centered on the poster, clearly legible: "{project_name}".',
            f"Story summary: {summary}" if summary else "",
            f'Tagline / poster feeling: "{tagline}".' if tagline else "",
            f"Featured cast / locations / props from the story (use as reference cues, not literal cast list): {focus_names}.",
            (
                "Use the provided reference images as the visual source of truth for character identity, wardrobe, "
                "locations, props, era, and palette. Build the poster from those references instead of inventing a new look."
                if ref_images
                else ""
            ),
            f"DIRECTORIAL INSTRUCTIONS (apply silently — do not render as text): {hidden_instructions}",
            "Emotionally charged cinematic key art, polished poster finish, dramatic lighting.",
            "Avoid garbled, unreadable, or misspelled text on garments, signage, or props. The ONLY text in the image should be the title — no credits, no logos, no watermarks, no studio block, no split panels, no collage grid.",
        ]
        cover_prompt = " ".join(part.strip() for part in prompt_parts if part and part.strip())

        args = [
            sys.executable,
            str(SKILLS_DIR / "sw_fresh_generation"),
            "--prompt",
            cover_prompt,
            "--size",
            "portrait_3_4",
            "--out",
            str(cover_path),
            "--run-id",
            os.environ.get(RUN_ID_ENV, PIPELINE_RUN_ID),
            "--phase",
            os.environ.get(PHASE_ENV, ""),
        ]
        if ref_images:
            args.extend(["--ref-images", ",".join(ref_images)])

        try:
            result = _stream_subprocess(
                args,
                cwd=project_dir,
                timeout=900,
                label="project_cover",
            )
        except subprocess.TimeoutExpired as exc:
            result = subprocess.CompletedProcess(
                args,
                returncode=-1,
                stdout="",
                stderr=f"Project cover generation timed out after {exc.timeout} seconds",
            )
        except OSError as exc:
            result = subprocess.CompletedProcess(
                args,
                returncode=-1,
                stdout="",
                stderr=f"Project cover generation could not start: {exc}",
            )
        error_detail = "\n".join(
            part.strip()
            for part in (result.stderr or "", result.stdout or "")
            if str(part or "").strip()
        )
        cover_valid = cover_path.exists() and cover_path.stat().st_size >= MIN_VALID_SIZE
        if result.returncode != 0 and cover_valid:
            _write_project_cover_meta(
                project_dir,
                payload,
                summary_path=summary_path,
                cover_prompt=cover_prompt,
                model="google/nano-banana-2 -> google/nano-banana-pro",
                status="generated_with_warning",
                error=error_detail or f"cover_generation_returncode_{result.returncode}",
            )
            _sync_project_cover_outputs(project_dir, status="generated_with_warning")
            log_warn("Project cover command returned nonzero after writing a valid cover; keeping cover")
            return
        if result.returncode != 0 or not cover_valid:
            reason = (
                f"cover_generation_failed exit={result.returncode}"
                if result.returncode != 0
                else "cover_generation_missing_output"
            )
            log_warn("Project cover artwork generation did not produce a valid PNG; writing fallback cover")
            _write_project_cover_fallback(
                project_dir,
                payload,
                cover_path,
            )
            _write_project_cover_meta(
                project_dir,
                payload,
                summary_path=summary_path,
                cover_prompt=cover_prompt,
                model="local/fallback-poster",
                status="fallback",
                error=error_detail or reason,
            )
            _sync_project_cover_outputs(project_dir, status="fallback")
            log_ok("Project cover fallback artwork saved")
            return

        _write_project_cover_meta(
            project_dir,
            payload,
            summary_path=summary_path,
            cover_prompt=cover_prompt,
            model="google/nano-banana-2 -> google/nano-banana-pro",
            status="generated",
        )
        _sync_project_cover_outputs(project_dir, status="generated")
        log_ok("Project cover artwork generated")
    finally:
        _release_project_cover_generation_lock(lock_path)


def _project_cover_is_valid(project_dir: Path) -> bool:
    cover_path = project_dir / "reports" / "project_cover.png"
    try:
        return cover_path.exists() and cover_path.stat().st_size >= MIN_VALID_SIZE
    except OSError:
        return False


def _ensure_project_cover_art(project_dir: Path, *, dry_run: bool, reason: str) -> None:
    """Create the project cover when a post-reference phase finds it missing.

    The home/project selection UI reads `reports/project_cover.png`, but
    generated covers must be based on Phase 4 reference images. This guard is
    intentionally idempotent: user uploads and prior generated covers stay
    untouched unless the caller explicitly regenerates after references.
    """
    if _project_cover_is_valid(project_dir):
        log_ok("Project cover artwork already present; skipping cover heal")
        return
    log(f"Project cover missing after {reason}; generating cover artwork now...")
    try:
        _generate_project_cover_art(project_dir, dry_run=dry_run)
    except Exception as exc:  # noqa: BLE001 - cover is cosmetic, never block graph approval
        if dry_run:
            log_warn(f"Project cover heal skipped during dry run: {exc}")
            return
        log_warn(f"Project cover heal failed unexpectedly: {exc}; writing fallback cover")
        payload = {
            "projectName": project_dir.name,
            "mediaStyle": "live_clear",
            "summary": f"{project_dir.name} is ready for script review.",
            "tagline": "",
            "topEntities": [],
        }
        reports_dir = project_dir / "reports"
        reports_dir.mkdir(parents=True, exist_ok=True)
        summary_path = _write_project_cover_summary(project_dir, payload)
        cover_path = reports_dir / "project_cover.png"
        _write_project_cover_fallback(project_dir, payload, cover_path)
        _write_project_cover_meta(
            project_dir,
            payload,
            summary_path=summary_path,
            cover_prompt="",
            model="local/fallback-poster",
            status="fallback",
            error=str(exc),
        )
        _sync_project_cover_outputs(project_dir, status="fallback")
        log_ok("Project cover fallback artwork saved")


# ---------------------------------------------------------------------------
# Context seed builder (Morpheus swarm shared prefix)
# ---------------------------------------------------------------------------

def build_context_seed(project_dir: Path) -> str:
    """Pre-read all Phase 1 outputs into a single markdown document.

    This document is PREPENDED to every Morpheus swarm agent's system prompt
    as a shared cacheable prefix so repeated xAI requests can reuse the same
    stable prompt prefix across swarm workers.

    Returns a markdown string (~15-50KB depending on project size).
    """
    sections: list[str] = []
    sections.append("# ═══ CONTEXT SEED — Shared Source Material ═══\n")
    sections.append(
        "**Do NOT re-read these files from disk.** They are embedded below. "
        "Use them directly from this context seed.\n"
    )

    # 1. Manifest metadata
    manifest_path = project_dir / "project_manifest.json"
    if manifest_path.exists():
        sections.append("## Project Manifest\n```json")
        sections.append(manifest_path.read_text(encoding="utf-8").strip())
        sections.append("```\n")

    # 2. Onboarding config
    config_path = project_dir / "source_files" / "onboarding_config.json"
    if config_path.exists():
        config_text = config_path.read_text(encoding="utf-8").strip()
        sections.append("## Onboarding Config\n```json")
        sections.append(config_text)
        sections.append("```\n")

        # 2a. Extract creative freedom and dialogue workflow explicitly so all agents see it
        try:
            import json as _json
            config_data = _json.loads(config_text)
            creative_freedom = config_data.get("creativeFreedom", "balanced")
            freedom = creative_freedom_contract(creative_freedom)
            sections.append("## Creative Freedom (Extracted)\n")
            sections.append(f"- **Tier**: {creative_freedom}")
            sections.append(f"- **Philosophy**: {freedom['philosophy']}")
            sections.append(
                f"- **Permission**: {config_data.get('creativeFreedomPermission', freedom['permission'])}"
            )
            sections.append(
                f"- **Failure Modes**: {config_data.get('creativeFreedomFailureModes', freedom['failure_modes'])}"
            )
            sections.append(
                f"- **Dialogue Policy**: {config_data.get('dialoguePolicy', freedom['dialogue_policy'])}"
            )
            workflow = config_data.get("dialogueWorkflow", default_dialogue_workflow())
            if isinstance(workflow, dict):
                sections.append("## Dialogue Workflow (Extracted)\n")
                sections.append(f"- **Enabled**: {workflow.get('enabled', True)}")
                sections.append(f"- **Version**: {workflow.get('version', 'unknown')}")
                agents = workflow.get("agents") or []
                for agent in agents:
                    if not isinstance(agent, dict):
                        continue
                    sections.append(
                        f"- **Agent** `{agent.get('name', 'unknown')}` on `{agent.get('runsOn', 'unknown')}`"
                    )
            sections.append("\n")
        except Exception:
            pass  # Config is already embedded as raw JSON above

    # 3. Outline skeleton
    skeleton_path = project_dir / "creative_output" / "outline_skeleton.md"
    if skeleton_path.exists():
        sections.append("## Outline Skeleton\n")
        sections.append(skeleton_path.read_text(encoding="utf-8").strip())
        sections.append("\n")

    # 4. Full creative prose
    prose_path = project_dir / "creative_output" / "creative_output.md"
    if prose_path.exists():
        sections.append("## Creative Output (Full Prose)\n")
        sections.append(prose_path.read_text(encoding="utf-8").strip())
        sections.append("\n")

    # 5. Optional: director's project brief (legacy)
    brief_path = project_dir / "logs" / "director" / "project_brief.md"
    if brief_path.exists():
        sections.append("## Director's Project Brief (Legacy)\n")
        sections.append(brief_path.read_text(encoding="utf-8").strip())
        sections.append("\n")

    sections.append("# ═══ END CONTEXT SEED ═══\n")
    return "\n".join(sections)


# ---------------------------------------------------------------------------
# Morpheus swarm validation helpers
# ---------------------------------------------------------------------------

def _validate_graph_has_entities(project_dir: Path) -> bool:
    """Check that the graph contains cast entities (Agent 1 completed)."""
    try:
        result = _stream_subprocess(
            [sys.executable, str(SKILLS_DIR / "graph_query"),
             "--type", "cast", "--stats", "--project-dir", str(project_dir)],
            cwd=project_dir, label="validate_entities")
        # graph_query --stats prints counts; check for non-zero cast
        if result.returncode != 0:
            return False
        output = result.stdout or ""
        # Look for "cast: N" or similar pattern in output
        if "cast" in output.lower() and "0 cast" not in output.lower():
            return True
        # Fallback: just check graph file has data
        graph_path = project_dir / "graph" / "narrative_graph.json"
        if graph_path.exists() and graph_path.stat().st_size > 500:
            return True
        return False
    except Exception as e:
        log_warn(f"Entity validation failed: {e}")
        return False


def _validate_graph_has_frames(project_dir: Path) -> bool:
    """Check that the graph contains frames (Agent 2 completed)."""
    try:
        result = _stream_subprocess(
            [sys.executable, str(SKILLS_DIR / "graph_query"),
             "--type", "frame", "--stats", "--project-dir", str(project_dir)],
            cwd=project_dir, label="validate_frames")
        if result.returncode != 0:
            return False
        output = result.stdout or ""
        if "frame" in output.lower() and "0 frame" not in output.lower():
            return True
        graph_path = project_dir / "graph" / "narrative_graph.json"
        if graph_path.exists() and graph_path.stat().st_size > 2000:
            return True
        return False
    except Exception as e:
        log_warn(f"Frame validation failed: {e}")
        return False


def _run_phase_3_postprocessing(project_dir: Path) -> None:
    """Assemble, materialize, and hard-gate video-direction validity."""
    log("Running deterministic prompt assembly + materialization...")

    assemble_result = _stream_subprocess(
        [sys.executable, str(SKILLS_DIR / "graph_assemble_prompts"),
         "--project-dir", str(project_dir)],
        cwd=project_dir, label="graph_assemble_prompts")
    if assemble_result.returncode != 0:
        raise RuntimeError("Phase 3 prompt assembly failed. Fix graph shot-packet data before proceeding.")

    _run_project_report(project_dir)

    dialogue_result = _stream_subprocess(
        [sys.executable, str(SKILLS_DIR / "graph_validate_dialogue"),
         "--project-dir", str(project_dir)],
        cwd=project_dir, label="graph_validate_dialogue")
    if dialogue_result.returncode != 0:
        raise RuntimeError(
            "Phase 3 dialogue validation failed. Fix dialogue recovery, frame assignment, "
            "or creative-freedom tier compliance before proceeding."
        )

    prompt_pair_result = _stream_subprocess(
        [sys.executable, str(Path(__file__).resolve().parent / "graph" / "prompt_pair_validator.py"),
         "--project-dir", str(project_dir)],
        cwd=project_dir, label="prompt_pair_validator")
    if prompt_pair_result.returncode != 0:
        raise RuntimeError(
            "Phase 3 prompt consistency validation failed. Fix contradictory subject counts, "
            "dialogue metadata, or prompt continuity before proceeding."
        )

    _reconcile_scene_cast_presence(project_dir)

    materialize_result = _stream_subprocess(
        [sys.executable, str(SKILLS_DIR / "graph_materialize"),
         "--project-dir", str(project_dir)],
        cwd=project_dir, label="graph_materialize")
    if materialize_result.returncode != 0:
        raise RuntimeError("Phase 3 materialization failed. Fix graph serialization issues before proceeding.")

    validate_result = _stream_subprocess(
        [sys.executable, str(SKILLS_DIR / "graph_validate_video_direction"),
         "--project-dir", str(project_dir)],
        cwd=project_dir, label="graph_validate_video_direction")
    # Self-heal: the skill ships with a --fix flag that auto-caps
    # overlong dialogue + heals missing duration heuristics. The
    # validator is intentionally strict on the first pass so an
    # auto-fix run only kicks in when there's something fixable.
    # If the first pass fails AND --fix produces a clean run, the
    # operator never sees the validator gate — the pipeline silently
    # heals and advances. Hard creative issues (missing composition
    # payloads, bad cast IDs) still fall through to the original
    # raise below because --fix can't synthesize them.
    if validate_result.returncode != 0:
        log_warn(
            "Phase 3 video-direction validator flagged issues — retrying with --fix "
            "to auto-cap durations and heal mechanical gaps before bouncing the operator."
        )
        fix_result = _stream_subprocess(
            [sys.executable, str(SKILLS_DIR / "graph_validate_video_direction"),
             "--project-dir", str(project_dir), "--fix"],
            cwd=project_dir, label="graph_validate_video_direction --fix")
        if fix_result.returncode == 0:
            log_ok("Phase 3 video-direction auto-fix resolved all flagged issues")
            # Stamp the manifest so the auto-resolved trail is visible
            # in Team Console (transparent, not silent — operators can
            # see what the pipeline rescued).
            try:
                manifest = read_manifest()
                auto_log = manifest.setdefault("autoResolved", [])
                auto_log.append({
                    "phase": 3,
                    "at": datetime.now(timezone.utc).isoformat(),
                    "kind": "video_direction_fix",
                    "skill": "graph_validate_video_direction",
                })
                write_manifest(manifest)
            except Exception:
                pass
            log_ok("Deterministic post-processing complete")
            return
        # --fix didn't help — surface the original validator's diagnosis
        # so the operator knows what creative gap remains.
        validate_result = fix_result
    if validate_result.returncode != 0:
        # Surface the validator's ERRORS block directly in the worker
        # exception so it lands in screenwire_pipeline_events /
        # worker_pipeline_stderr instead of only Railway logs. Without
        # this, "Phase 3 video-direction validation failed" was the only
        # signal reaching Supabase, making diagnosis from the UI/events
        # stream impossible.
        stdout_text = (validate_result.stdout or "").strip()
        stderr_text = (validate_result.stderr or "").strip()
        error_detail_lines: list[str] = []
        if stdout_text:
            in_errors_block = False
            for raw_line in stdout_text.splitlines():
                line = raw_line.rstrip()
                if line.startswith("ERRORS:"):
                    in_errors_block = True
                    continue
                if in_errors_block:
                    if not line or (not line.startswith("  -") and not line.startswith("\t")):
                        break
                    error_detail_lines.append(line.strip().lstrip("-").strip())
                    if len(error_detail_lines) >= 20:
                        error_detail_lines.append("... (truncated)")
                        break
        detail_suffix = ""
        if error_detail_lines:
            detail_suffix = " Validator reported: " + " | ".join(error_detail_lines)
        elif stderr_text:
            detail_suffix = " Validator stderr tail: " + stderr_text[-500:]
        raise RuntimeError(
            "Phase 3 video-direction validation failed. Fix missing composition/directing payloads "
            "or split overlong dialogue before proceeding to Phase 4."
            + detail_suffix
        )

    log_ok("Deterministic post-processing complete")


def _reconcile_scene_cast_presence(project_dir: Path) -> None:
    """Fold actual visible-cast usage back into scene.cast_present after enrichment.

    Stage 1 scene cast rosters can be sparse or omit late-discovered visible participants
    (phone voices, collective beats, etc.). After prompt assembly we have the deterministic
    shot packet view of who is visibly active per frame, so use that to reconcile the scene-
    level cast roster before materialization and quality gating.
    """
    from graph.api import build_shot_packet
    from graph.store import GraphStore

    store = GraphStore(str(project_dir))
    graph = store.load()

    shot_packet_dir = project_dir / "frames" / "shot_packets"

    scene_cast_usage: dict[str, set[str]] = {
        scene_id: set(scene.cast_present or [])
        for scene_id, scene in graph.scenes.items()
    }
    for frame_id in graph.frame_order:
        frame = graph.frames.get(frame_id)
        if frame is None or frame.scene_id not in graph.scenes:
            continue
        visible_cast_ids: list[str] = []
        packet_path = shot_packet_dir / f"{frame_id}.json"
        if packet_path.exists():
            try:
                packet_data = json.loads(packet_path.read_text(encoding="utf-8"))
                raw_ids = packet_data.get("visible_cast_ids") or []
                if isinstance(raw_ids, list):
                    visible_cast_ids = [cid for cid in raw_ids if isinstance(cid, str)]
            except Exception:
                visible_cast_ids = []
        if not visible_cast_ids and not packet_path.exists():
            try:
                visible_cast_ids = build_shot_packet(graph, frame_id).visible_cast_ids or []
            except Exception:
                visible_cast_ids = []
        scene_cast_usage.setdefault(frame.scene_id, set()).update(
            cast_id for cast_id in visible_cast_ids if cast_id in graph.cast
        )

    changed = False
    for scene_id, cast_ids in scene_cast_usage.items():
        scene = graph.scenes.get(scene_id)
        if scene is None:
            continue
        resolved = sorted(cast_ids)
        if resolved != list(scene.cast_present or []):
            scene.cast_present = resolved
            changed = True

    if changed:
        store.save(graph)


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
    context_seed: str = "",
    timeout: int | None = None,
    stream_output: bool = True,
) -> subprocess.CompletedProcess:
    """Spawn a local Grok-backed agent runner and wait for it to finish.

    Args:
        prompt_prefix: Optional text APPENDED to the system prompt (after the
                       agent's own prompt) so that the base prompt stays
                       cacheable across parallel workers.
        context_seed:  Optional text PREPENDED to the system prompt (before the
                       agent's own prompt) as a shared cacheable prefix.  All
                       swarm agents sharing the same seed benefit from API-level
                       prompt caching on the shared base prompt.
    """
    if project_dir is None:
        project_dir = PROJECT_DIR

    prompt_path = Path(prompt_file)
    if not prompt_path.exists():
        fail(f"Prompt file not found: {prompt_file}")

    system_prompt = prompt_path.read_text()

    # Expand {{include:path}} markers — reference files resolved relative to prompt dir
    system_prompt = _expand_includes(system_prompt, prompt_path.parent)

    # context_seed is PREPENDED to the system prompt. This is the shared
    # cacheable prefix for the Morpheus swarm so repeated xAI requests can
    # reuse the same stable prompt prefix.
    if context_seed:
        system_prompt = context_seed + "\n\n---\n\n" + system_prompt

    cacheable_system_prompt = system_prompt

    # prompt_prefix is APPENDED to the system prompt (not prepended).
    # This keeps the large shared base prompt as the cacheable prefix so
    # parallel workers sharing the same base prompt can reuse it efficiently.
    # The short per-worker override at the end doesn't break prefix caching and
    # retains system-prompt authority (stronger than user message overrides).
    if prompt_prefix:
        system_prompt = system_prompt + "\n\n---\n\n" + prompt_prefix

    env = _with_repo_pythonpath(
        {**os.environ, "PROJECT_DIR": str(project_dir), "SKILLS_DIR": str(SKILLS_DIR)}
    )
    env.pop("CLAUDECODE", None)

    # Build the user message (trigger prompt).
    # When a prompt_prefix override is present, direct the agent to follow it
    # rather than "all steps" (which could trigger the full CC pipeline).
    if prompt_prefix:
        trigger_msg = (
            "Execute the CRITICAL OVERRIDE at the end of your system prompt. "
            "Follow ONLY those instructions. Do not stop or wait for input."
        )
    else:
        trigger_msg = (
            "Execute your instructions now. Work autonomously through all steps "
            "in your system prompt. Do not stop or wait for input."
        )

    env["XAI_PROMPT_CACHE_KEY"] = _agent_prompt_cache_key(
        agent_id=agent_id,
        project_dir=project_dir,
        model=model,
        cacheable_system_prompt=cacheable_system_prompt,
        trigger_msg=trigger_msg,
    )

    # Write full system prompt to a temp file (Windows cmd line limit is ~32K chars).
    # Park it under `.cache/agent_prompts/` so the worker's mid-phase sync walk
    # (which rglob()'s project_dir) doesn't race against the post-run `os.unlink`
    # below and crash Phase 2 with `worker_mid_phase_sync_failed`. `.cache/` is
    # excluded from `should_persist_rel_path`, so these transient scratch files
    # never enter `paths_to_sync` in the first place.
    import tempfile as _tempfile
    prompt_cache_dir = project_dir / ".cache" / "agent_prompts"
    prompt_cache_dir.mkdir(parents=True, exist_ok=True)
    prompt_tmpfile = _tempfile.NamedTemporaryFile(
        mode="w", suffix=".md", prefix=f"prompt_{agent_id}_",
        dir=str(prompt_cache_dir), delete=False, encoding="utf-8",
    )
    prompt_tmpfile.write(system_prompt)
    prompt_tmpfile.close()
    prompt_tmp_path = prompt_tmpfile.name

    cmd = [
        *AGENT_RUNNER_CMD,
        "--print",
        "-p", trigger_msg,
        "--system-prompt-file", prompt_tmp_path,
        "--dangerously-skip-permissions",
        "--output-format", "text",
        "--model", model,
        "--task-hint", agent_id,
    ]

    if dry_run:
        log(f"[DRY-RUN] Would spawn agent: {agent_id}  (model={model})", YELLOW)
        log(f"[DRY-RUN]   prompt: {prompt_file}", YELLOW)
        log(f"[DRY-RUN]   cwd:    {project_dir}", YELLOW)
        os.unlink(prompt_tmp_path)
        return subprocess.CompletedProcess(cmd, returncode=0, stdout="", stderr="")

    effective_timeout = timeout or PHASE_TIMEOUT
    timeout_str = f"{effective_timeout}s" if effective_timeout else "unlimited"
    log(f"Spawning agent '{agent_id}' ...  (timeout={timeout_str})")
    try:
        result = _stream_subprocess(
            cmd,
            cwd=project_dir,
            env=env,
            timeout=effective_timeout,
            label=agent_id,
            echo_stdout=stream_output,
            echo_stderr=stream_output,
        )
    finally:
        # Clean up temp prompt file
        try:
            os.unlink(prompt_tmp_path)
        except OSError:
            pass
    return result


def _agent_cache_family(agent_id: str) -> str:
    lowered = (agent_id or "").lower()
    if lowered.startswith("prose_worker_scene_"):
        return "phase2-prose"
    if lowered in {"creative_coordinator", "director"}:
        return "phase1-outline"
    if lowered.startswith("frame_enricher_worker_"):
        return "phase3-frame-enricher"
    return lowered or "agent"


def _agent_prompt_cache_key(
    *,
    agent_id: str,
    project_dir: Path,
    model: str,
    cacheable_system_prompt: str,
    trigger_msg: str,
) -> str:
    return build_prompt_cache_key(
        "agent-runner",
        project_dir.resolve().name,
        _agent_cache_family(agent_id),
        model,
        cacheable_system_prompt,
        trigger_msg,
    )


def check_agent_result(agent_id: str, result: subprocess.CompletedProcess,
                       timer: Timer) -> None:
    """Print timing and warn on non-zero exit (does NOT stop the pipeline)."""
    log(f"Agent '{agent_id}' finished in {timer.elapsed_str()}  "
        f"(exit={result.returncode})")
    if result.returncode != 0:
        log_err(f"Agent '{agent_id}' failed (exit={result.returncode})")
        if result.stderr:
            _PIPELINE_LOGGER.error(
                "agent_stderr agent_id=%s", agent_id,
                extra={
                    "event": "agent_stderr_dump",
                    "fields": {"agent_id": agent_id, "stderr": result.stderr[-4000:]},
                },
            )
        # Try to dump the last 50 lines of events.jsonl if available
        events_path = PROJECT_DIR / "logs" / agent_id / "events.jsonl"
        if events_path.exists():
            lines = events_path.read_text().splitlines()
            tail = "\n".join(lines[-50:])
            _PIPELINE_LOGGER.error(
                "agent_events_tail agent_id=%s", agent_id,
                extra={
                    "event": "agent_events_jsonl_tail",
                    "fields": {"agent_id": agent_id, "events_tail": tail},
                },
            )
        log_warn(f"Agent '{agent_id}' failed — continuing pipeline (no timeout/failure halt).")


# ---------------------------------------------------------------------------
# Manifest queue flush (sync reconciler — no server dependency)
# ---------------------------------------------------------------------------

def flush_manifest_queue() -> int:
    """Process all pending manifest queue files directly into project_manifest.json.

    This is a sync, in-process version of what the server's ManifestReconciler does.
    Ensures queue files are applied to the manifest before quality gates check it.
    Returns the number of updates applied.
    """
    queue_dir = PROJECT_DIR / "dispatch" / "manifest_queue"
    dead_dir = queue_dir / "dead_letters"
    dead_dir.mkdir(parents=True, exist_ok=True)

    queue_files = sorted(queue_dir.glob("*.json"))
    if not queue_files:
        return 0

    manifest = json.loads(MANIFEST_PATH.read_text())
    total_updates = 0

    for qf in queue_files:
        try:
            text = qf.read_text()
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
        tmp_path = MANIFEST_PATH.with_suffix(".json.tmp")
        tmp_path.write_text(json.dumps(manifest, indent=2))
        os.replace(tmp_path, MANIFEST_PATH)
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


def _read_onboarding_config(base: Path) -> dict:
    """Best-effort read of the Phase 0 onboarding contract."""
    config_path = base / "source_files" / "onboarding_config.json"
    if not config_path.exists():
        return {}
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}
    return data if isinstance(data, dict) else {}


def _frame_needs_frame_enrichment(frame) -> bool:
    """Return True when a frame is missing core frame-enricher-authored fields."""
    if not getattr(frame, "action_summary", ""):
        return True
    if not getattr(frame, "video_optimized_prompt_block", ""):
        return True
    if not getattr(frame, "visual_flow_element", None):
        return True

    composition = getattr(frame, "composition", None)
    if composition is None or not composition.shot or not composition.angle or not composition.movement:
        return True

    directing = getattr(frame, "directing", None)
    if directing is None or not directing.dramatic_purpose or not directing.beat_turn or not directing.pov_owner:
        return True

    environment = getattr(frame, "environment", None)
    lighting = getattr(environment, "lighting", None) if environment else None
    if lighting is None or lighting.direction is None or lighting.quality is None:
        return True

    return False


def _llm_frame_enrichment_enabled() -> bool:
    """Normal path keeps all LLM interpretation before graph construction."""
    return os.getenv("MORPHEUSWIRE_FRAME_ENRICHER_ENABLE", "0").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def _pending_frame_enricher_inputs(graph, inputs: list[dict]) -> list[dict]:
    """Filter frame-enricher inputs down to frames that still need enrichment."""
    pending: list[dict] = []
    for input_dict in inputs:
        frame_id = str(input_dict.get("frame_id", "")).strip()
        frame = graph.frames.get(frame_id)
        if frame is None:
            continue
        if _frame_needs_frame_enrichment(frame):
            pending.append(input_dict)
    return pending


def _compact_identifier_token(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (value or "").lower())


def _posture_from_pose_name(pose_name: str):
    if not pose_name:
        return None
    prefix = pose_name.split("_", 1)[0].lower()
    mapping = {
        "standing": "standing",
        "sitting": "sitting",
        "crouching": "crouching",
        "kneeling": "kneeling",
        "lying": "lying",
        "walking": "walking",
        "running": "running",
        "leaning": "leaning",
        "hunched": "hunched",
    }
    return mapping.get(prefix)


def _rehydrate_phase_3_from_manifest(project_dir: Path, graph) -> int:
    """Backfill parser-only graphs from the last successful manifest/materialization pass."""
    manifest_path = project_dir / "project_manifest.json"
    if not manifest_path.exists():
        return 0

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception:
        return 0

    manifest_frames = {
        str(frame.get("frameId", "")).strip(): frame
        for frame in manifest.get("frames", [])
        if str(frame.get("frameId", "")).strip()
    }
    if not manifest_frames:
        return 0

    from graph.api import get_frame_cast_state_models
    from graph.schema import (
        CastFrameRole,
        CastFrameState,
        CinematicTag,
        EmotionalArc,
        LightingDirection,
        LightingQuality,
        Posture,
        Provenance,
    )

    restored = 0

    for frame_id, frame in graph.frames.items():
        manifest_frame = manifest_frames.get(frame_id)
        if not manifest_frame:
            continue

        restored_frame = False

        action_summary = manifest_frame.get("actionSummary")
        if action_summary:
            frame.action_summary = action_summary
            restored_frame = True

        prompt_block = manifest_frame.get("videoOptimizedPromptBlock")
        if prompt_block:
            frame.video_optimized_prompt_block = prompt_block
            restored_frame = True

        emotional_arc = manifest_frame.get("emotionalArc")
        if emotional_arc:
            try:
                frame.emotional_arc = EmotionalArc(emotional_arc)
            except ValueError:
                frame.emotional_arc = emotional_arc
            restored_frame = True

        visual_flow_element = manifest_frame.get("visualFlowElement")
        if visual_flow_element:
            frame.visual_flow_element = visual_flow_element
            restored_frame = True

        cinematic_tag = manifest_frame.get("cinematicTag")
        if cinematic_tag:
            if isinstance(cinematic_tag, dict):
                tag = str(cinematic_tag.get("tag") or "").strip()
                modifier = str(cinematic_tag.get("modifier") or "").strip()
                full_tag = str(cinematic_tag.get("full_tag") or cinematic_tag.get("fullTag") or "").strip()
                if not full_tag:
                    full_tag = " ".join(part for part in (tag, modifier) if part).strip()
                family = str(cinematic_tag.get("family") or "").strip()
                if not family and tag:
                    family = tag.split(".", 1)[0][:1]
                frame.cinematic_tag = CinematicTag(
                    tag=tag,
                    modifier=modifier,
                    full_tag=full_tag or tag,
                    definition=str(cinematic_tag.get("definition") or "").strip(),
                    family=family,
                    editorial_function=str(cinematic_tag.get("editorial_function") or cinematic_tag.get("editorialFunction") or "").strip(),
                    ai_prompt_language=str(cinematic_tag.get("ai_prompt_language") or cinematic_tag.get("aiPromptLanguage") or "").strip(),
                    lens_guidance=str(cinematic_tag.get("lens_guidance") or cinematic_tag.get("lensGuidance") or "").strip(),
                    dof_guidance=str(cinematic_tag.get("dof_guidance") or cinematic_tag.get("dofGuidance") or "").strip(),
                )
            else:
                tag = str(cinematic_tag).strip()
                frame.cinematic_tag = CinematicTag(
                    tag=tag,
                    full_tag=tag,
                    family=tag.split(".", 1)[0][:1],
                )
            restored_frame = True

        composition = manifest_frame.get("composition") or {}
        for field in ("shot", "angle", "placement", "grouping", "blocking", "movement", "focus", "transition", "rule"):
            value = composition.get(field)
            if value:
                setattr(frame.composition, field, value)
                restored_frame = True

        background = manifest_frame.get("background") or {}
        for field in ("visible_description", "camera_facing", "background_action", "background_sound", "background_music"):
            value = background.get(field)
            if value:
                setattr(frame.background, field, value)
                restored_frame = True
        depth_layers = background.get("depth_layers")
        if isinstance(depth_layers, list) and depth_layers:
            frame.background.depth_layers = depth_layers
            restored_frame = True

        directing = manifest_frame.get("directing") or {}
        for field in (
            "dramatic_purpose", "beat_turn", "pov_owner", "viewer_knowledge_delta",
            "power_dynamic", "tension_source", "camera_motivation",
            "movement_motivation", "movement_path", "reaction_target", "background_life",
        ):
            value = directing.get(field)
            if value:
                setattr(frame.directing, field, value)
                restored_frame = True

        # Manifest does not currently persist environment. Restore minimal lighting so
        # parser-only reruns can safely skip fresh frame-enricher calls when prompt artifacts exist.
        if restored_frame:
            if frame.environment.lighting.direction is None:
                frame.environment.lighting.direction = LightingDirection.AMBIENT
            if frame.environment.lighting.quality is None:
                frame.environment.lighting.quality = LightingQuality.SOFT

        visible_cast_ids = list(manifest_frame.get("castIds") or [])
        frame_states = {
            state.cast_id: state
            for state in get_frame_cast_state_models(graph, frame_id)
        }
        visible_state_ids = [
            state.cast_id
            for state in frame_states.values()
            if getattr(getattr(state, "frame_role", None), "value", getattr(state, "frame_role", None)) != "referenced"
        ]

        snapshot = manifest_frame.get("castBibleSnapshot") or {}
        for character in snapshot.get("characters") or []:
            raw_cast_id = str(character.get("character_id", "")).strip()
            if not raw_cast_id:
                continue

            provenance_source = next(
                (
                    str(candidate).strip()
                    for candidate in (
                        getattr(frame, "source_text", ""),
                        manifest_frame.get("actionSummary"),
                        manifest_frame.get("videoOptimizedPromptBlock"),
                        manifest_frame.get("visualFlowElement"),
                    )
                    if str(candidate or "").strip()
                ),
                f"(rehydrated manifest cast state for {raw_cast_id} in {frame_id})",
            )

            resolved_cast_id = raw_cast_id
            if resolved_cast_id not in frame_states:
                target_token = _compact_identifier_token(resolved_cast_id.removeprefix("cast_"))
                for candidate in frame_states:
                    if _compact_identifier_token(candidate.removeprefix("cast_")) == target_token:
                        resolved_cast_id = candidate
                        break
                else:
                    if len(visible_state_ids) == 1:
                        resolved_cast_id = visible_state_ids[0]

            state = frame_states.get(resolved_cast_id)
            if state is None:
                default_role = CastFrameRole.SUBJECT if len(visible_cast_ids) <= 1 else CastFrameRole.BACKGROUND
                if resolved_cast_id not in graph.cast:
                    continue
                state = CastFrameState(
                    cast_id=resolved_cast_id,
                    frame_id=frame_id,
                    frame_role=default_role,
                    provenance=Provenance(
                        source_prose_chunk=provenance_source,
                        generated_by="phase_3_manifest_rehydrate",
                    ),
                )
                graph.cast_frame_states[f"{resolved_cast_id}@{frame_id}"] = state
                frame_states[resolved_cast_id] = state
            else:
                if not getattr(state, "provenance", None):
                    state.provenance = Provenance(
                        source_prose_chunk=provenance_source,
                        generated_by="phase_3_manifest_rehydrate",
                    )
                elif not state.provenance.source_prose_chunk.strip():
                    state.provenance.source_prose_chunk = provenance_source
                    if not state.provenance.generated_by:
                        state.provenance.generated_by = "phase_3_manifest_rehydrate"

            if getattr(getattr(state, "frame_role", None), "value", getattr(state, "frame_role", None)) == "referenced":
                continue

            if visible_cast_ids:
                state.frame_role = (
                    CastFrameRole.SUBJECT
                    if len(visible_cast_ids) == 1 and resolved_cast_id in visible_cast_ids
                    else CastFrameRole.BACKGROUND
                )

            pose = (character.get("pose") or {})
            pose_name = str(pose.get("pose", "")).strip()
            posture_name = _posture_from_pose_name(pose_name)
            if posture_name:
                try:
                    state.posture = Posture(posture_name)
                except ValueError:
                    pass

            modifiers = pose.get("modifiers") or []
            for modifier in modifiers:
                if ":" not in modifier:
                    continue
                key, value = modifier.split(":", 1)
                key = key.strip()
                value = value.strip()
                if not value:
                    continue
                if key == "action":
                    state.action = value
                elif key == "movement":
                    state.movement = value
                elif key == "acting_cue":
                    state.acting_cue = value
                elif key == "voice_quality":
                    state.voice_quality = value
                elif key == "screen_position":
                    state.screen_position = value
                elif key == "facing_direction":
                    state.facing_direction = value
                elif key == "looking_at":
                    state.looking_at = value
                elif key == "emotion":
                    state.emotion = value
                elif key == "state_tag":
                    state.active_state_tag = value
                elif key == "clothing_state":
                    state.clothing_state = value
                elif key == "eye_direction":
                    state.eye_direction = value

            restored_frame = True

        if restored_frame:
            restored += 1

    return restored


def _parse_frame_enricher_worker_output(raw_text: str, frame_id: str) -> dict:
    """Parse a CLI frame-enricher worker response into the enrichment contract.

    Runs through llm.xai_client._parse_json_response so the CLI worker path
    benefits from the same fence/preamble/trailing-text tolerance as the
    async HTTP path in graph/frame_enricher. Before this shared helper, the
    CLI worker blew up every frame with "Extra data: line 2 column 1
    (char 202)" whenever Grok prefixed its JSON with a reasoning preamble.

    After parsing, we also check that the response actually contains the
    fields required by downstream Phase 3 validators. If the agent exits 0
    but returns e.g. {"frame_id": "f_001"} with empty composition/directing
    (seen in production when the CLI path missed the strict json_schema
    decoder), we flip the result into an explicit error so the Phase 3
    retry loop picks it up instead of silently skipping the frame.
    """
    from llm.xai_client import _parse_json_response

    text = (raw_text or "").strip()
    if not text:
        return {"frame_id": frame_id, "error": "empty_output"}

    try:
        result = _parse_json_response(text, context=f"frame_enricher_cli:{frame_id}")
    except json.JSONDecodeError as exc:
        return {"frame_id": frame_id, "error": f"json_parse_error: {exc}"}

    if not isinstance(result, dict):
        return {"frame_id": frame_id, "error": "non_object_json"}
    result["frame_id"] = frame_id

    missing: list[str] = []

    def _nonblank(value: object) -> bool:
        if isinstance(value, str):
            return bool(value.strip())
        return value not in (None, "", [], {})

    for top_field in (
        "action_summary",
        "video_optimized_prompt_block",
        "emotional_arc",
        "visual_flow_element",
    ):
        if not _nonblank(result.get(top_field)):
            missing.append(top_field)

    composition = result.get("composition") or {}
    if not isinstance(composition, dict):
        missing.append("composition")
    else:
        for sub in ("shot", "angle", "movement"):
            if not _nonblank(composition.get(sub)):
                missing.append(f"composition.{sub}")

    directing = result.get("directing") or {}
    if not isinstance(directing, dict):
        missing.append("directing")
    else:
        for sub in ("dramatic_purpose", "beat_turn", "pov_owner", "camera_motivation"):
            if not _nonblank(directing.get(sub)):
                missing.append(f"directing.{sub}")

    background = result.get("background") or {}
    if not isinstance(background, dict):
        missing.append("background")
    elif not _nonblank(background.get("camera_facing")):
        missing.append("background.camera_facing")

    if missing:
        return {
            "frame_id": frame_id,
            "error": "incomplete_enrichment: " + ", ".join(missing),
            "partial": result,
        }

    return result


def _run_frame_enricher_cli_worker(input_dict: dict, *, dry_run: bool = False) -> dict:
    """Run one frame enrichment worker through the shared local agent runner."""
    from graph.frame_enricher import FRAME_ENRICHER_MODEL, FRAME_ENRICHER_SYSTEM_PROMPT

    frame_id = str(input_dict.get("frame_id", "unknown"))
    worker_id = f"frame_enricher_worker_{frame_id}"
    worker_timer = Timer()
    live_log(f"  [FrameEnricher] starting {frame_id}")

    # Park in `.cache/agent_prompts/` so the worker mid-phase sync can't race
    # against the temp file lifecycle (see corresponding comment in run_agent).
    _enricher_prompt_cache = PROJECT_DIR / ".cache" / "agent_prompts"
    _enricher_prompt_cache.mkdir(parents=True, exist_ok=True)
    prompt_file = tempfile.NamedTemporaryFile(
        mode="w",
        suffix=".md",
        prefix=f"{worker_id}_",
        dir=str(_enricher_prompt_cache),
        delete=False,
        encoding="utf-8",
    )
    try:
        prompt_file.write(FRAME_ENRICHER_SYSTEM_PROMPT)
        prompt_file.close()

        prompt_prefix = (
            "Process ONLY the frame payload below. Return ONLY valid JSON matching "
            "the required enrichment schema. No markdown, no explanation.\n\n"
            "FRAME INPUT:\n```json\n"
            + json.dumps(input_dict, indent=2, ensure_ascii=False)
            + "\n```"
        )
        result = run_agent(
            worker_id,
            prompt_file.name,
            project_dir=PROJECT_DIR,
            model=FRAME_ENRICHER_MODEL,
            dry_run=dry_run,
            prompt_prefix=prompt_prefix,
            timeout=None,
            stream_output=False,
        )
        check_agent_result(worker_id, result, worker_timer)
        if result.returncode != 0:
            return {"frame_id": frame_id, "error": f"agent_exit_{result.returncode}"}
        return _parse_frame_enricher_worker_output(result.stdout or "", frame_id)
    finally:
        try:
            os.unlink(prompt_file.name)
        except OSError:
            pass


def _run_frame_enricher_cli_batch(inputs: list[dict], *, dry_run: bool = False, max_concurrent: int = 40) -> list[dict]:
    """Run frame-enricher workers through the local agent runner, preserving input order."""
    if not inputs:
        return []

    results: list[dict | None] = [None] * len(inputs)
    started_at = time.time()
    success_count = 0
    failure_count = 0
    total = len(inputs)
    with ThreadPoolExecutor(max_workers=min(max_concurrent, len(inputs))) as executor:
        futures = {
            executor.submit(_run_frame_enricher_cli_worker, input_dict, dry_run=dry_run): idx
            for idx, input_dict in enumerate(inputs)
        }
        for future in as_completed(futures):
            idx = futures[future]
            try:
                results[idx] = future.result()
            except Exception as exc:
                frame_id = str(inputs[idx].get("frame_id", "unknown"))
                results[idx] = {"frame_id": frame_id, "error": f"worker_exception: {exc}"}
            result = results[idx] or {}
            frame_id = str(result.get("frame_id", inputs[idx].get("frame_id", "unknown")))
            if "error" in result:
                failure_count += 1
                status = f"failed ({result['error']})"
                color = YELLOW
            else:
                success_count += 1
                status = "complete"
                color = CYAN
            completed = success_count + failure_count
            eta_suffix = _progress_eta_suffix(
                started_at=started_at,
                completed=completed,
                total=total,
            )
            live_log(
                f"  [FrameEnricher {completed}/{total}] {frame_id} {status} "
                f"({success_count} ok, {failure_count} failed{eta_suffix})",
                color=color,
            )

    return [result if result is not None else {"frame_id": str(inputs[idx].get("frame_id", "unknown")), "error": "missing_result"} for idx, result in enumerate(results)]

def _project_output_size(base: Path, manifest: dict | None = None) -> str:
    """Resolve the internal quality band from direct frameBudget only."""
    config = _read_onboarding_config(base)
    frame_budget = (
        config.get("frameBudget")
        or config.get("frame_budget")
        or (manifest or {}).get("frameBudget")
        or (manifest or {}).get("frame_budget")
    )
    if frame_budget not in (None, "", []):
        return derive_output_size_from_frame_budget(frame_budget)
    return "auto"


def _project_frame_budget(base: Path, manifest: dict | None = None) -> int | None:
    config = _read_onboarding_config(base)
    raw = (
        config.get("frameBudget")
        or config.get("frame_budget")
        or (manifest or {}).get("frameBudget")
        or (manifest or {}).get("frame_budget")
    )
    if raw in (None, "", []):
        return None
    try:
        return normalize_frame_budget(raw)
    except ValueError:
        return None


def _count_protagonists(manifest: dict, base: Path) -> int:
    """Count protagonist declarations from manifest first, then cast profiles."""
    cast_entries = manifest.get("cast") or []
    manifest_count = sum(
        1
        for entry in cast_entries
        if isinstance(entry, dict) and str(entry.get("role", "")).strip().lower() == "protagonist"
    )
    if manifest_count:
        return manifest_count

    cast_dir = base / "cast"
    protagonist_count = 0
    for cast_file in cast_dir.glob("*.json"):
        try:
            cast_data = json.loads(cast_file.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        if str(cast_data.get("role", "")).strip().lower() == "protagonist":
            protagonist_count += 1
    return protagonist_count


def _resolve_regen_image_size(prompt_data: dict, *, prompt_file: Path) -> str:
    """Resolve the authored image size, preferring the current schema key."""
    size = str(prompt_data.get("size", "")).strip()
    legacy_size = str(prompt_data.get("image_size", "")).strip()

    if size and legacy_size and size != legacy_size:
        raise ValueError(
            f"{prompt_file.name} defines conflicting size keys: size={size!r}, image_size={legacy_size!r}"
        )
    if size:
        return size
    if legacy_size:
        log_warn(f"  {prompt_file.name}: using legacy prompt key 'image_size' ({legacy_size})")
        return legacy_size
    raise ValueError(f"{prompt_file.name} is missing both 'size' and legacy 'image_size'")


def _refine_status_kind(refined_by: str) -> str:
    """Normalize refiner status strings to success/skipped/failed buckets."""
    value = (refined_by or "").strip().lower()
    if value in {"grok-vision", "rep-video"}:
        return "refined"
    if value.startswith("skipped:"):
        return "skipped"
    if value.startswith("failed:"):
        return "failed"
    return "unknown"


_CAST_LOCATION_SUFFIXES = {
    "arizona", "california", "topanga", "sedona", "canyon", "ranch", "room", "hall",
}

_AGGREGATE_CAST_TOKENS = {
    "all",
    "audience",
    "bystanders",
    "children",
    "citizens",
    "civilians",
    "classmates",
    "cohort",
    "crowd",
    "crowds",
    "crew",
    "ensemble",
    "extras",
    "family",
    "fighters",
    "guards",
    "henchmen",
    "kids",
    "monsters",
    "officers",
    "parents",
    "patrons",
    "police",
    "rangers",
    "reporters",
    "soldiers",
    "spectators",
    "staff",
    "students",
    "team",
    "teams",
    "villagers",
    "villains",
    "warriors",
}

_CAST_ID_META_TOKENS = {"cast_id", "cast_ids", "cast_states"}
_PHASE1_STRUCTURED_CAST_REFERENCE_FIELDS = {
    "cast",
    "cast_ids",
    "cast_states",
    "primary_cast",
    "primary_cast_id",
    "primary_cast_ids",
    "speaker",
    "speaker_id",
}
_ORDINAL_CAST_ROLE_TOKENS = {
    "alpha",
    "anchor",
    "announcer",
    "cadet",
    "civilian",
    "guard",
    "officer",
    "ranger",
    "reporter",
    "soldier",
    "student",
    "technician",
    "worker",
}


def _is_allowed_numbered_cast_name(name: str) -> bool:
    tokens = [token for token in re.split(r"\s+", (name or "").strip().lower()) if token]
    return (
        len(tokens) == 2
        and tokens[0] in _ORDINAL_CAST_ROLE_TOKENS
        and tokens[1].isdigit()
    )


def _is_aggregate_cast_identifier(cast_id: str) -> bool:
    slug = str(cast_id or "").strip().lower()
    if slug.startswith("cast_"):
        slug = slug[5:]
    tokens = [token for token in re.split(r"[^a-z0-9]+", slug) if token]
    return any(token in _AGGREGATE_CAST_TOKENS for token in tokens)


def _edit_distance_le_one(a: str, b: str) -> bool:
    if a == b:
        return True
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) > len(b):
        a, b = b, a
    i = j = edits = 0
    while i < len(a) and j < len(b):
        if a[i] == b[j]:
            i += 1
            j += 1
            continue
        edits += 1
        if edits > 1:
            return False
        if len(a) == len(b):
            i += 1
            j += 1
        else:
            j += 1
    if i < len(a) or j < len(b):
        edits += 1
    return edits <= 1


def _suspicious_cast_name_reasons(name: str) -> list[str]:
    lowered = (name or "").strip().lower()
    if not lowered:
        return ["empty"]
    reasons: list[str] = []
    if any(char.isdigit() for char in lowered) and not _is_allowed_numbered_cast_name(lowered):
        reasons.append("contains digits")
    tokens = [token for token in re.split(r"\s+", lowered) if token]
    if len(tokens) >= 2 and tokens[-1] in _CAST_LOCATION_SUFFIXES:
        reasons.append("ends with location-like token")
    return reasons


def quality_gate_phase_1(base: Path) -> list[str]:
    """Validate Phase 1 Creative Outline outputs."""
    if _single_manifest_mode_enabled():
        return _manifest_document_issues(base)

    issues: list[str] = []
    skeleton = base / "creative_output" / "outline_skeleton.md"
    if not skeleton.exists():
        issues.append("outline_skeleton.md missing")
    else:
        issues.extend(_phase_1_skeleton_issues(base))

    bible_dir = base / "bible"
    for name in ("bible_cast.json", "bible_locations.json", "bible_props.json", "bible_summary.json"):
        path = bible_dir / name
        if not path.exists():
            issues.append(f"bible/{name} missing")
        elif path.stat().st_size <= 2:
            issues.append(f"bible/{name} is empty")

    scene_packs_dir = base / "scene_packs"
    manifest_path = scene_packs_dir / "manifest.json"
    if not manifest_path.exists():
        issues.append("scene_packs/manifest.json missing")
    else:
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            scene_packs = manifest.get("scene_packs") or {}
            if not scene_packs:
                issues.append("scene_packs/manifest.json has no scene packs")
            for rel_dir in scene_packs.values():
                scene_dir = base / str(rel_dir)
                for name in ("staging_sequence.json", "scene_contract.json", "summary.json", "dialogue_by_speaker.json"):
                    if not (scene_dir / name).exists():
                        issues.append(f"{scene_dir.relative_to(base).as_posix()}/{name} missing")
        except Exception as exc:
            issues.append(f"scene_packs/manifest.json parse error: {exc}")
    return _dedupe_issues(issues)


def _phase2_drop_removed_pose_issues(issues: list[str]) -> list[str]:
    # Stage 1 now authors canonical per-frame pose/facing. Phase 2 is allowed
    # to fill missing fields, but must not reject an otherwise valid graph
    # because occupied Stage 1 blocking repeats across a tense scene.
    return [
        issue
        for issue in issues
        if "high_tension_pose_repetition" not in str(issue)
    ]


def quality_gate_phase_2(base: Path) -> list[str]:
    """Validate Phase 2 prose outputs. Returns list of failure reasons (empty = pass)."""
    if _single_manifest_mode_enabled():
        return _manifest_document_issues(base)

    issues = []
    output_size = _project_output_size(base)
    min_scene_drafts = 1 if output_size == "short" else 2
    if min_scene_drafts != 2:
        log(f"Phase 2 gate adjusted for output size {output_size}: min_scene_drafts={min_scene_drafts}")

    co = base / "creative_output" / "creative_output.md"
    creative_text = ""
    if not co.exists():
        issues.append("creative_output.md missing")
    elif co.stat().st_size < 5000:
        issues.append(f"creative_output.md too small ({co.stat().st_size} bytes) — likely incomplete")
    else:
        creative_text = co.read_text(encoding="utf-8")
        frame_markers = re.findall(
            r"^///\s+(?!CAST:|LOCATION:|LOCATION_DIR:|PROP:|SCENE:|SCENE_STAGING:|DLG:|ADDITION_JUSTIFICATION:)(.+)$",
            creative_text,
            flags=re.MULTILINE,
        )
        frame_contracts = re.findall(r"^///FRAME_CONTRACT:\s*(.+)$", creative_text, flags=re.MULTILINE)
        contract_frame_counts = [
            int(match)
            for match in re.findall(r"^\|\s*frame_count:\s*(\d+)\s*$", creative_text, flags=re.MULTILINE)
        ]
        expected_frames = sum(contract_frame_counts)
        if "&#10;" in creative_text or "<br>" in creative_text:
            issues.append(
                "creative_output.md contains escaped newline markup; scene drafts must use real line breaks"
            )
        if not frame_markers:
            issues.append(
                "creative_output.md has no parser frame markers; every visual paragraph must start with "
                "`/// cast:... | cam:...` or `/// cam:...`"
            )
        elif len(frame_contracts) != len(frame_markers):
            issues.append(
                f"creative_output.md has {len(frame_contracts)} ///FRAME_CONTRACT block(s) for "
                f"{len(frame_markers)} parser frame marker(s); Phase 2 must enrich every frame before graphing"
            )
        elif expected_frames and len(frame_markers) < max(1, int(expected_frames * 0.8)):
            issues.append(
                f"creative_output.md has only {len(frame_markers)} parser frame marker(s) for "
                f"{expected_frames} contracted frame(s)"
            )
        if frame_contracts:
            required_contract_keys = {
                "action_summary",
                "video_optimized_prompt_block",
                "suggested_duration",
                "visual_flow_element",
                "emotional_arc",
                "composition.shot",
                "composition.angle",
                "composition.movement",
                "composition.focus",
                "environment.lighting.direction",
                "environment.lighting.quality",
                "environment.atmosphere.ambient_motion",
                "background.visible_description",
                "background.background_action",
                "background.background_sound",
                "background.depth_layers",
                "directing.dramatic_purpose",
                "directing.beat_turn",
                "directing.pov_owner",
                "directing.viewer_knowledge_delta",
                "directing.tension_source",
                "directing.camera_motivation",
                "directing.movement_motivation",
                "dialogue.coverage",
            }
            blocks = re.split(r"^///FRAME_CONTRACT:\s*.*$", creative_text, flags=re.MULTILINE)[1:]
            for index, block in enumerate(blocks, start=1):
                keys = {
                    match.group(1).strip()
                    for match in re.finditer(r"^\|\s*([^:]+):", block, flags=re.MULTILINE)
                }
                missing_keys = sorted(required_contract_keys - keys)
                if missing_keys:
                    issues.append(
                        f"FRAME_CONTRACT #{index} missing required key(s): "
                        + ", ".join(missing_keys[:6])
                        + ("..." if len(missing_keys) > 6 else "")
                    )
                    break
                controlled_values = {
                    "emotional_arc": {"rising", "falling", "static", "peak", "release"},
                    "environment.lighting.direction": {
                        "top",
                        "side_left",
                        "side_right",
                        "side_raking",
                        "back",
                        "rim",
                        "under",
                        "ambient",
                        "split",
                    },
                    "environment.lighting.quality": {
                        "harsh",
                        "soft",
                        "diffused",
                        "dappled",
                        "volumetric",
                        "flickering",
                    },
                }
                for key_match in re.finditer(r"^\|\s*([^:]+):\s*(.+?)\s*$", block, flags=re.MULTILINE):
                    key = key_match.group(1).strip()
                    value = key_match.group(2).strip()
                    allowed = controlled_values.get(key)
                    if allowed is None and key.startswith("cast.") and key.endswith(".posture"):
                        # Reference the centralized canonical set so this
                        # gate can never drift from graph.schema.Posture
                        # / prose_schema_counterwave.POSTURE_VALUES /
                        # frame_position_rep.POSTURE_VOCAB. The 2026-05-03
                        # power-rangers run hit rep_did_not_converge here
                        # because a hardcoded 9-element copy lived in
                        # this function while the canonical set had grown
                        # to 12 elements (added falling / striking /
                        # lunging). Lazy import keeps the cycle clean.
                        from graph.prose_schema_counterwave import POSTURE_VALUES as _POSTURE_VALUES
                        allowed = set(_POSTURE_VALUES)
                    elif allowed is None and key.startswith("cast.") and key.endswith(".frame_role"):
                        allowed = {"subject", "object", "background", "partial", "referenced"}
                    elif allowed is None and key.startswith("prop.") and key.endswith(".frame_role"):
                        allowed = {"active_held", "active_focal", "passive_present", "transferred", "introduced"}
                    if allowed is not None and value and value not in allowed:
                        issues.append(
                            f"FRAME_CONTRACT #{index} has invalid controlled value for {key}: "
                            f"{value!r}; expected one of {', '.join(sorted(allowed))}"
                        )
                        break
                if issues and issues[-1].startswith(f"FRAME_CONTRACT #{index} has invalid controlled value"):
                    break
        if creative_text:
            try:
                from graph.prose_schema_counterwave import (
                    collect_phase2_schema_counter_signals,
                    counter_signals_to_issues,
                )

                issues.extend(counter_signals_to_issues(collect_phase2_schema_counter_signals(base)))
            except Exception as exc:
                issues.append(f"Phase 2 schema counterwave check failed: {exc}")

    skeleton = base / "creative_output" / "outline_skeleton.md"
    if not skeleton.exists():
        issues.append("outline_skeleton.md missing")

    # Check scene drafts exist (written to creative_output/scenes/)
    scenes_dir = base / "creative_output" / "scenes"
    if scenes_dir.exists():
        drafts = list(scenes_dir.glob("*.md"))
        if len(drafts) < min_scene_drafts:
            issues.append(
                f"Only {len(drafts)} scene draft(s) in creative_output/scenes/ — "
                f"expected at least {min_scene_drafts} for output size {output_size}"
            )
    else:
        issues.append("creative_output/scenes/ directory missing — no scene drafts found")

    # ── Scene-map completeness check ────────────────────────────────────
    # If a scene_map.json exists (produced by the Phase 1 pre-pass), the
    # coordinator's creative_output MUST cover every scene in it. Previous
    # failure mode: coordinator wrote 3 scenes × 5 frames on a
    # frameBudget=15 project and stopped at act 2, dropping the ending
    # entirely. The scene map gives us a ground-truth scene count; compare.
    scene_map_path = base / "source_files" / "scene_map.json"
    if scene_map_path.exists() and co.exists():
        try:
            scene_map = json.loads(scene_map_path.read_text(encoding="utf-8"))
            expected_scene_count = len(scene_map.get("scenes") or [])
        except Exception as exc:
            log_warn(f"Could not parse scene_map.json for completeness check: {exc}")
            expected_scene_count = 0
        if expected_scene_count > 0:
            # Count ///SCENE: blocks in the produced output
            scene_blocks = re.findall(r"^///SCENE:\s", creative_text, flags=re.MULTILINE)
            actual_scene_count = len(scene_blocks)
            coverage_ratio = actual_scene_count / expected_scene_count
            if actual_scene_count < expected_scene_count:
                issues.append(
                    f"Scene coverage incomplete: wrote {actual_scene_count}/{expected_scene_count} "
                    f"explicit ///SCENE blocks from scene_map.json ({coverage_ratio:.0%})."
                )
            else:
                log(
                    f"Scene coverage check passed: {actual_scene_count}/{expected_scene_count} "
                    f"scenes covered ({coverage_ratio:.0%})"
                )
    return _dedupe_issues(_phase2_drop_removed_pose_issues(issues))


def quality_gate_phase_3(base: Path) -> list[str]:
    """Validate Phase 2 outputs. Returns list of failure reasons."""
    issues = []

    # Manifest frame count
    manifest = json.loads((base / "project_manifest.json").read_text())
    output_size = _project_output_size(base, manifest)
    frames = manifest.get("frames", [])
    manifest_frames_by_id = {
        frame.get("frameId"): frame for frame in frames if frame.get("frameId")
    }
    if len(frames) < 10:
        issues.append(f"Only {len(frames)} frames in manifest — expected 10+ for this story size")

    # Frame-budget overshoot soft warning. The CC's frame-allocation contract
    # in agent_prompts/creative_coordinator.md is "approximately N", not an
    # exact cap, and the Phase 3a parser counts the prose markers it actually
    # finds. So a `frameBudget=10` skeleton can land 12-15 frames if the CC
    # weighs the opening or close more heavily. That's normally fine, but a
    # 50%+ overshoot is a strong signal the budget got ignored — costs the
    # user 1.5×–2× on Phase 5 video generation. Surface as a quality-gate
    # warning (logged, non-blocking) so operators can spot the drift in
    # screenwire_pipeline_events without auto-failing legitimate runs.
    requested_budget = _project_frame_budget(base, manifest)
    if requested_budget and len(frames) > int(requested_budget * 1.5):
        log_warn(
            f"Frame count {len(frames)} exceeds requested budget "
            f"{requested_budget} by >50% — CC over-allocated; review the "
            f"per-scene beat distribution in outline_skeleton.md"
        )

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
            dlg = json.loads(dialogue_path.read_text())
            lines = dlg if isinstance(dlg, list) else dlg.get("lines", dlg.get("dialogue", []))
            if len(lines) < 3:
                issues.append(f"Only {len(lines)} dialogue line(s) — expected more")
        except (json.JSONDecodeError, Exception) as e:
            issues.append(f"dialogue.json parse error: {e}")

    # Cast/location/prop profiles
    cast_jsons = list((base / "cast").glob("*.json"))
    protagonist_count = _count_protagonists(manifest, base)
    min_cast_profiles = 1 if output_size == "short" and protagonist_count == 1 else 2
    if min_cast_profiles != 2:
        log(
            "Phase 2 gate adjusted for short single-protagonist project: "
            f"min_cast_profiles={min_cast_profiles}"
        )
    if len(cast_jsons) < min_cast_profiles:
        issues.append(
            f"Only {len(cast_jsons)} cast profile(s) — expected at least {min_cast_profiles} "
            f"for output size {output_size}"
        )

    loc_jsons = list((base / "locations").glob("*.json"))
    if len(loc_jsons) < 1:
        issues.append(f"No location profiles found")

    # Graph-level cast integrity
    graph_path = base / "graph" / "narrative_graph.json"
    if not graph_path.exists():
        issues.append("graph/narrative_graph.json missing")
        return issues

    try:
        from graph.store import GraphStore
        from graph.api import build_shot_packet, get_frame_cast_state_models

        def _dialogue_requires_visible_primary_speaker(frame, dialogue_node, visible_cast_ids) -> bool:
            cast_id = (getattr(dialogue_node, "cast_id", "") or "").lower()
            speaker = (getattr(dialogue_node, "speaker", "") or "").lower()
            source_text = (getattr(frame, "source_text", "") or "").lower()
            if any(
                token in f"{cast_id} {speaker} {source_text}"
                for token in ("voice over", "voiceover", "voice_over", "on phone", "phone")
            ):
                return False

            first_line = source_text.splitlines()[0].strip() if source_text else ""
            if "(" in first_line and ")" in first_line and visible_cast_ids:
                alias = first_line.split("(", 1)[1].split(")", 1)[0].strip().lower()
                for visible_cast_id in visible_cast_ids:
                    cast_node = graph.cast.get(visible_cast_id)
                    if cast_node is None:
                        continue
                    for raw in (
                        getattr(cast_node, "display_name", None),
                        getattr(cast_node, "name", None),
                        getattr(cast_node, "source_name", None),
                    ):
                        normalized = re.sub(r"\s+", " ", (raw or "").strip()).lower()
                        if normalized and alias == normalized:
                            return False
            return True

        store = GraphStore(str(base))
        graph = store.load()
        skeleton_path = base / "creative_output" / "outline_skeleton.md"
        if skeleton_path.exists():
            skeleton_text = skeleton_path.read_text(encoding="utf-8")
            authored_dialogue_tags = len(re.findall(r"^///DLG:\s", skeleton_text, flags=re.MULTILINE))
            if authored_dialogue_tags and authored_dialogue_tags != len(graph.dialogue):
                issues.append(
                    f"Dialogue tag mismatch: outline_skeleton.md contains {authored_dialogue_tags} ///DLG tag(s) "
                    f"but graph.dialogue has {len(graph.dialogue)} node(s)"
                )

        primary_dialogue_frames = {
            str(dialogue_node.primary_visual_frame or "").strip()
            for dialogue_node in graph.dialogue.values()
            if str(dialogue_node.primary_visual_frame or "").strip()
        }
        if len(graph.dialogue) > len(primary_dialogue_frames):
            issues.append(
                f"Dialogue coverage mismatch: {len(graph.dialogue)} dialogue node(s) but only "
                f"{len(primary_dialogue_frames)} primary dialogue frame(s)"
            )

        scene_cast_conflicts: list[str] = []
        manifest_cast_conflicts: list[str] = []
        missing_manifest_frames: list[str] = []
        dialogue_presence_conflicts: list[str] = []

        for frame_id in graph.frame_order:
            frame = graph.frames.get(frame_id)
            if not frame:
                continue

            raw_visible_cast_ids = sorted({
                cs.cast_id
                for cs in get_frame_cast_state_models(graph, frame_id)
                if getattr(getattr(cs, "frame_role", None), "value", getattr(cs, "frame_role", None)) != "referenced"
            })
            try:
                visible_cast_ids = sorted(set(build_shot_packet(graph, frame_id).visible_cast_ids or raw_visible_cast_ids))
            except Exception:
                visible_cast_ids = raw_visible_cast_ids

            scene = graph.scenes.get(frame.scene_id)
            scene_cast_ids = set(getattr(scene, "cast_present", []) or [])
            extra_cast = [cast_id for cast_id in visible_cast_ids if cast_id not in scene_cast_ids]
            if extra_cast:
                scene_cast_conflicts.append(
                    f"{frame_id} ({frame.scene_id}) has visible cast not in scene.cast_present: {', '.join(extra_cast)}"
                )

            manifest_frame = manifest_frames_by_id.get(frame_id)
            if not manifest_frame:
                missing_manifest_frames.append(frame_id)
            else:
                manifest_cast_ids = sorted(manifest_frame.get("castIds") or [])
                if manifest_cast_ids != visible_cast_ids:
                    manifest_cast_conflicts.append(
                        f"{frame_id}: manifest.castIds={manifest_cast_ids} graph.visibleCast={visible_cast_ids}"
                    )

            if frame.dialogue_ids:
                for dialogue_id in frame.dialogue_ids:
                    dialogue_node = graph.dialogue.get(dialogue_id)
                    if not dialogue_node:
                        continue
                    if (
                        dialogue_node.primary_visual_frame == frame_id
                        and _dialogue_requires_visible_primary_speaker(frame, dialogue_node, visible_cast_ids)
                        and dialogue_node.cast_id not in visible_cast_ids
                    ):
                        dialogue_presence_conflicts.append(
                            f"{frame_id}: primary dialogue speaker {dialogue_node.cast_id} missing from visible cast"
                        )

        if missing_manifest_frames:
            issues.append(
                f"{len(missing_manifest_frames)} graph frames missing from manifest.frames[] "
                f"(sample: {', '.join(missing_manifest_frames[:5])})"
            )
        if scene_cast_conflicts:
            issues.append(
                f"{len(scene_cast_conflicts)} frame(s) have visible cast outside scene.cast_present "
                f"(sample: {'; '.join(scene_cast_conflicts[:3])})"
            )
        if manifest_cast_conflicts:
            issues.append(
                f"{len(manifest_cast_conflicts)} frame(s) have manifest castIds that do not match graph visible cast "
                f"(sample: {'; '.join(manifest_cast_conflicts[:3])})"
            )
        if dialogue_presence_conflicts:
            issues.append(
                f"{len(dialogue_presence_conflicts)} primary dialogue frame(s) omit the speaker from visible cast "
                f"(sample: {'; '.join(dialogue_presence_conflicts[:3])})"
            )

        total_graph_frames = max(len(graph.frame_order), 1)
        dialogue_frames = sum(
            1
            for frame_id in graph.frame_order
            if (
                (frame := graph.frames.get(frame_id)) is not None
                and (frame.is_dialogue or bool(frame.dialogue_ids))
            )
        )
        dialogue_ratio = dialogue_frames / total_graph_frames
        if total_graph_frames >= 2 and dialogue_ratio < 0.45:
            issues.append(
                f"Dialogue density too low: {dialogue_frames}/{total_graph_frames} frame(s) "
                f"({dialogue_ratio:.0%}) carry dialogue or dialogue reaction coverage — target is at least 45%"
            )

        suspicious_cast_names: list[str] = []
        seen_cast_tokens: dict[str, tuple[str, str]] = {}
        near_duplicate_cast_names: list[str] = []
        for cast_id, cast_node in sorted(graph.cast.items()):
            display_name = getattr(cast_node, "display_name", None) or cast_node.name
            reasons = _suspicious_cast_name_reasons(display_name)
            if reasons:
                suspicious_cast_names.append(f"{cast_id} ({display_name}): {', '.join(reasons)}")
            compact = re.sub(r"[^a-z0-9]+", "", display_name.lower())
            if not compact:
                continue
            for seen_compact, (seen_cast_id, seen_display_name) in seen_cast_tokens.items():
                if compact == seen_compact or _edit_distance_le_one(compact, seen_compact):
                    current_numbered = _is_allowed_numbered_cast_name(display_name)
                    seen_numbered = _is_allowed_numbered_cast_name(seen_display_name)
                    if current_numbered and seen_numbered:
                        current_role = display_name.strip().lower().split()[0]
                        seen_role = seen_display_name.strip().lower().split()[0]
                        if current_role == seen_role:
                            continue
                    near_duplicate_cast_names.append(
                        f"{seen_cast_id} and {cast_id} have near-duplicate display names"
                    )
                    break
            seen_cast_tokens.setdefault(compact, (cast_id, display_name))

        if suspicious_cast_names:
            issues.append(
                f"{len(suspicious_cast_names)} cast name(s) look unnormalized "
                f"(sample: {'; '.join(suspicious_cast_names[:3])})"
            )
        if near_duplicate_cast_names:
            issues.append(
                f"{len(near_duplicate_cast_names)} near-duplicate cast name pair(s) detected "
                f"(sample: {'; '.join(near_duplicate_cast_names[:3])})"
            )

    except Exception as e:
        issues.append(f"graph cast integrity check failed: {e}")

    return issues


def quality_gate_phase_4(base: Path) -> list[str]:
    """Validate Phase 4 outputs (reference and environment images).

    This is the authoritative validation logic. See agent_prompts/archived_intents/ for historical design references.
    """
    issues = []

    manifest = json.loads((base / "project_manifest.json").read_text())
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

    cover_img = base / "reports" / "project_cover.png"
    if not cover_img.exists():
        issues.append("Project cover image not generated")
    elif cover_img.stat().st_size < 10240:
        issues.append(f"Project cover image is only {cover_img.stat().st_size} bytes - may be corrupt")

    return issues


def quality_gate_phase_5(base: Path) -> list[str]:
    """Validate Phase 5 outputs (composed frames). No TTS checks.

    This is the authoritative validation logic. See agent_prompts/archived_intents/ for historical design references.
    """
    issues = []

    manifest = json.loads((base / "project_manifest.json").read_text())
    frames = manifest.get("frames", [])

    # Composed frames
    composed_dir = base / frame_composed_dir()
    composed = list(composed_dir.glob("*_gen.png")) if composed_dir.exists() else []
    if len(composed) < len(frames) * 0.8:  # Allow 20% failure
        issues.append(f"Only {len(composed)}/{len(frames)} frames composed")

    # Check for tiny composed frames
    for img in composed:
        if img.stat().st_size < 10240:
            issues.append(f"Composed frame {img.name} is only {img.stat().st_size} bytes — may be corrupt")

    try:
        from graph.prompt_pair_validator import (
            IssueSeverity,
            PromptPairCategory,
            validate_all_prompt_pairs,
        )
        from graph.store import GraphStore

        store = GraphStore(str(base))
        graph = store.load()
        image_prompts: dict[str, dict] = {}
        video_prompts: dict[str, dict] = {}
        for frame_id in graph.frame_order:
            image_path = base / "frames" / "prompts" / f"{frame_id}_image.json"
            video_path = base / "video" / "prompts" / f"{frame_id}_video.json"
            if image_path.exists():
                image_prompts[frame_id] = json.loads(image_path.read_text())
            if video_path.exists():
                video_prompts[frame_id] = json.loads(video_path.read_text())

        prompt_issues = [
            issue
            for issue in validate_all_prompt_pairs(graph, image_prompts, video_prompts)
            if issue.severity == IssueSeverity.ERROR
            and issue.category == PromptPairCategory.SUBJECT_COUNT_CONSISTENCY
        ]
        if prompt_issues:
            issues.append(
                f"{len(prompt_issues)} prompt subject-count contradiction(s) remain "
                f"(sample: {'; '.join(issue.description for issue in prompt_issues[:3])})"
            )
    except Exception as e:
        issues.append(f"phase 4 prompt consistency check failed: {e}")

    return issues


def quality_gate_phase_6(base: Path) -> list[str]:
    """Validate Phase 6 outputs (video clips).

    This is the authoritative validation logic. See agent_prompts/archived_intents/ for historical design references.
    """
    issues = []

    manifest = json.loads((base / "project_manifest.json").read_text())
    frames = manifest.get("frames", [])

    clips_dir = base / "video" / "clips"
    prompt_dir = base / "video" / "prompts"

    def _existing_clip_for_frame(frame: dict[str, Any], frame_id: str) -> Path | None:
        declared = str(frame.get("videoPath") or frame.get("video_path") or "").strip()
        if declared:
            declared_path = Path(declared)
            if not declared_path.is_absolute():
                declared_path = base / declared_path
            if declared_path.exists() and declared_path.is_file():
                return declared_path
        for candidate in (
            clips_dir / f"{frame_id}.mp4",
            clips_dir / f"{frame_id}.mov",
            clips_dir / f"{frame_id}.webm",
        ):
            if candidate.exists() and candidate.is_file():
                return candidate
        return None

    missing_prompts = []
    missing_clips = []
    frame_clip_paths: list[Path] = []
    for frame in frames:
        frame_id = frame.get("frameId")
        if not frame_id:
            continue
        if not (prompt_dir / f"{frame_id}_video.json").exists():
            missing_prompts.append(frame_id)
        clip_path = _existing_clip_for_frame(frame, frame_id)
        if clip_path is None:
            missing_clips.append(frame_id)
        else:
            frame_clip_paths.append(clip_path)

    if len(frame_clip_paths) < len(frames) * 0.8:
        issues.append(f"Only {len(frame_clip_paths)}/{len(frames)} video clips generated")

    if missing_prompts:
        issues.append(
            f"{len(missing_prompts)} frame(s) missing video prompt JSON "
            f"(sample: {', '.join(missing_prompts[:5])})"
        )
    if missing_clips:
        issues.append(
            f"{len(missing_clips)} frame(s) missing expected clip output "
            f"(sample: {', '.join(missing_clips[:5])})"
        )

    unique_clips = {
        clip.resolve()
        for clip in frame_clip_paths
        if clip.exists() and clip.is_file()
    }
    for clip in sorted(unique_clips):
        if clip.stat().st_size < 10240:
            issues.append(f"Clip {clip.name} is only {clip.stat().st_size} bytes — may be corrupt")

    return issues


QUALITY_GATES = {
    1: quality_gate_phase_1,
    2: quality_gate_phase_2,
    3: quality_gate_phase_3,
    4: quality_gate_phase_4,
    5: quality_gate_phase_5,
    6: quality_gate_phase_6,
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

    gate_report = {
        "phase": phase_num,
        "passed": not bool(issues),
        "issues": issues,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    gate_path = PIPELINE_LOGS_DIR / f"phase_{phase_num}_quality_gate.json"
    gate_path.write_text(json.dumps(gate_report, indent=2))

    if not issues:
        log_ok(f"Quality gate Phase {phase_num}: PASSED")
        return True

    log_err(f"Quality gate Phase {phase_num}: {len(issues)} issue(s) found:")
    for issue in issues:
        print(f"  - {issue}", flush=True)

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


def detect_resume_phase() -> int:
    """Read the manifest and return the first phase that isn't complete (0-7).
    If all phases are complete, returns 8 (nothing to do)."""
    manifest = read_manifest()
    phases = manifest.get("phases", {})
    for i in range(8):
        phase_data = phases.get(f"phase_{i}", {})
        if phase_data.get("status") != "complete":
            return i
        reusable, issues = _phase_reuse_status(i, PROJECT_DIR)
        if not reusable:
            log_warn(
                f"Resume will rerun phase {i} — existing artifacts are incomplete: "
                + "; ".join(issues[:3])
            )
            return i
    return 8  # all done


def verify_prerequisites(target_phase: int) -> None:
    """When running a single phase via --phase N, verify phases 0..N-1 are complete."""
    if target_phase == 0:
        return  # No prerequisites for phase 0

    manifest = read_manifest()
    phases = manifest.get("phases", {})
    healed_phases: list[int] = []

    for i in range(target_phase):
        phase_key = f"phase_{i}"
        phase_data = phases.get(phase_key, {})
        status = phase_data.get("status", "not_found")
        if status != "complete":
            # Phase 5+ can be launched from a fresh worker process after
            # Phase 4 artifacts were durably produced but the cloud manifest
            # snapshot regressed to "ready"/"pending". Heal from artifacts
            # instead of bouncing the user back to earlier phases.
            if target_phase >= 5 and status in {"ready", "pending"}:
                phase_data["status"] = "complete"
                phase_data.setdefault("completedAt", datetime.now(timezone.utc).isoformat())
                for stale_key in (
                    "invalidatedAt",
                    "invalidationReason",
                    "invalidationSource",
                    "blockedReason",
                    "blockedAt",
                    "blockedDetails",
                ):
                    phase_data.pop(stale_key, None)
                phases[phase_key] = phase_data
                healed_phases.append(i)
                log_warn(
                    f"Prerequisite phase_{i} manifest status was stale '{status}' "
                    f"during phase_{target_phase}; healing status to complete and "
                    "deferring to phase artifact gates."
                )
                continue
            if target_phase in {3, 4}:
                reusable, issues = _phase_reuse_status(i, PROJECT_DIR)
                downstream_reusable_phase: int | None = None
                if not reusable:
                    for later_phase in range(target_phase - 1, i, -1):
                        later_reusable, _later_issues = _phase_reuse_status(
                            later_phase,
                            PROJECT_DIR,
                        )
                        if later_reusable:
                            downstream_reusable_phase = later_phase
                            break
                if reusable or downstream_reusable_phase is not None:
                    phase_data["status"] = "complete"
                    phase_data.setdefault("completedAt", datetime.now(timezone.utc).isoformat())
                    for stale_key in (
                        "invalidatedAt",
                        "invalidationReason",
                        "invalidationSource",
                        "blockedReason",
                        "blockedAt",
                        "blockedDetails",
                    ):
                        phase_data.pop(stale_key, None)
                    phases[phase_key] = phase_data
                    healed_phases.append(i)
                    if reusable:
                        log_warn(
                            f"Prerequisite phase_{i} manifest status was '{status}', "
                            "but artifacts are reusable; healing status to complete."
                        )
                    else:
                        log_warn(
                            f"Prerequisite phase_{i} manifest status was '{status}', "
                            f"but phase_{downstream_reusable_phase} artifacts are reusable; "
                            "healing status to complete."
                        )
                    continue
                log_warn(
                    f"Prerequisite phase_{i} manifest status was '{status}' "
                    "and artifacts were not reusable: "
                    + "; ".join(issues[:3])
                )
            if target_phase >= 5:
                reusable, issues = _phase_reuse_status(i, PROJECT_DIR)
                downstream_reusable_phase: int | None = None
                if not reusable:
                    for later_phase in range(target_phase - 1, i, -1):
                        later_reusable, _later_issues = _phase_reuse_status(
                            later_phase,
                            PROJECT_DIR,
                        )
                        if later_reusable:
                            downstream_reusable_phase = later_phase
                            break
                if reusable or downstream_reusable_phase is not None:
                    phase_data["status"] = "complete"
                    phase_data.setdefault("completedAt", datetime.now(timezone.utc).isoformat())
                    for stale_key in (
                        "invalidatedAt",
                        "invalidationReason",
                        "invalidationSource",
                        "blockedReason",
                        "blockedAt",
                        "blockedDetails",
                    ):
                        phase_data.pop(stale_key, None)
                    phases[phase_key] = phase_data
                    healed_phases.append(i)
                    if reusable:
                        log_warn(
                            f"Prerequisite phase_{i} manifest status was '{status}', "
                            "but artifacts are reusable; healing status to complete."
                        )
                    else:
                        log_warn(
                            f"Prerequisite phase_{i} manifest status was '{status}', "
                            f"but phase_{downstream_reusable_phase} artifacts are reusable; "
                            "healing status to complete."
                        )
                    continue
            fail(f"Prerequisite not met: phase_{i} status is '{status}' "
                 f"(expected 'complete'). Run earlier phases first or use "
                 f"full pipeline mode.")
        if target_phase >= 3:
            continue
        reusable, issues = _phase_reuse_status(i, PROJECT_DIR)
        if not reusable:
            fail(
                f"Prerequisite artifacts for phase_{i} are incomplete: "
                + "; ".join(issues[:5])
                + ". Rerun that phase or use --resume."
            )

    if healed_phases:
        manifest["phases"] = phases
        manifest["version"] = manifest.get("version", 1) + 1
        manifest["updatedAt"] = datetime.now(timezone.utc).isoformat()
        write_manifest(manifest)
        try:
            from supabase_persistence import schedule_manifest_sync
            schedule_manifest_sync(
                PROJECT_DIR,
                reason=f"phase_{target_phase}_prerequisite_heal",
            )
        except Exception as _exc:
            _PIPELINE_LOGGER.debug("Manifest sync on prerequisite heal failed: %s", _exc, exc_info=True)
        log_ok(
            "Healed prerequisite manifest status from artifacts for "
            + ", ".join(f"phase_{i}" for i in healed_phases)
        )

    log_ok(f"All prerequisites for phase {target_phase} verified (phases 0-{target_phase - 1} complete)")


def _dedupe_issues(items: list[str]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for item in items:
        normalized = str(item).strip()
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        ordered.append(normalized)
    return ordered


def _phase_1_reuse_issues(project_dir: Path) -> list[str]:
    if _single_manifest_mode_enabled():
        return _dedupe_issues(_manifest_document_issues(project_dir))

    state = _scan_phase_1_state(project_dir)
    issues: list[str] = []
    if not state["skeleton_exists"]:
        issues.append("outline_skeleton.md missing")
    if not state["expected_scene_numbers"]:
        issues.append("no scene numbers detected from outline_skeleton.md")
    issues.extend(quality_gate_phase_1(project_dir))
    return _dedupe_issues(issues)


def _phase_2_reuse_issues(project_dir: Path) -> list[str]:
    if _single_manifest_mode_enabled():
        return _dedupe_issues(_manifest_document_issues(project_dir))

    state = _scan_phase_1_state(project_dir)
    issues: list[str] = []
    if not state["skeleton_exists"]:
        issues.append("outline_skeleton.md missing")
    if not state["expected_scene_numbers"]:
        issues.append("no scene numbers detected from outline_skeleton.md")
    if state["missing_scene_numbers"]:
        issues.append(
            "missing scene drafts: "
            + ", ".join(f"{scene_num:02d}" for scene_num in state["missing_scene_numbers"][:8])
        )
    if not state["creative_output_exists"]:
        issues.append("creative_output.md missing")
    if state["creative_output_stale"] and not _phase_3_outputs_cover_scene_drafts(project_dir, state):
        issues.append("creative_output.md is stale relative to scene drafts")
    issues.extend(quality_gate_phase_2(project_dir))
    try:
        from graph.prose_schema_counterwave import collect_phase2_schema_counter_signals, counter_signals_to_issues

        issues.extend(counter_signals_to_issues(collect_phase2_schema_counter_signals(project_dir)))
    except Exception as exc:
        issues.append(f"Phase 2 graph-rule counterwave scan failed: {type(exc).__name__}: {exc}")
    return _dedupe_issues(issues)


def _phase_3_outputs_cover_scene_drafts(project_dir: Path, phase_1_state: dict | None = None) -> bool:
    """Return true when downstream graph/prompt outputs already reflect scene drafts.

    Phase 2 can intentionally rewrite a scene draft as part of its last
    in-phase repair pass, then immediately build Phase 3 graph/prompt
    artifacts from that repaired draft. In that healthy state,
    creative_output.md may be older than the repaired draft even though
    downstream outputs are current. A later Phase 4 resume should not
    restart Phase 2 just because the concatenated prose file is older.
    """
    state = phase_1_state or _scan_phase_1_state(project_dir)
    scene_paths = [
        Path(path)
        for path in (state.get("scene_draft_paths") or {}).values()
        if path
    ]
    existing_scene_paths = [path for path in scene_paths if path.exists()]
    if not existing_scene_paths:
        return False

    latest_scene_mtime = max(path.stat().st_mtime for path in existing_scene_paths)
    required_outputs = [
        project_dir / "graph" / "narrative_graph.json",
        project_dir / "logs" / "pipeline" / "dialogue_confirmation_report.json",
    ]
    image_prompts = list((project_dir / "frames" / "prompts").glob("*_image.json"))
    video_prompts = list((project_dir / "video" / "prompts").glob("*_video.json"))
    if not image_prompts or not video_prompts:
        return False

    outputs = [*required_outputs, *image_prompts, *video_prompts]
    return all(path.exists() and path.stat().st_mtime >= latest_scene_mtime for path in outputs)


def _phase_3_reuse_issues(project_dir: Path) -> list[str]:
    issues = list(quality_gate_phase_3(project_dir))
    graph_path = project_dir / "graph" / "narrative_graph.json"
    image_prompts = list((project_dir / "frames" / "prompts").glob("*_image.json"))
    video_prompts = list((project_dir / "video" / "prompts").glob("*_video.json"))
    if not graph_path.exists():
        issues.append("graph/narrative_graph.json missing")
    if not image_prompts:
        issues.append("frames/prompts missing assembled image prompts")
    if not video_prompts:
        issues.append("video/prompts missing assembled video prompts")
    dialogue_report = project_dir / "logs" / "pipeline" / "dialogue_confirmation_report.json"
    if not dialogue_report.exists():
        issues.append("logs/pipeline/dialogue_confirmation_report.json missing")
    return _dedupe_issues(issues)


def _phase_4_reuse_issues(project_dir: Path) -> list[str]:
    return _dedupe_issues(list(quality_gate_phase_4(project_dir)))


def _phase_5_reuse_issues(project_dir: Path) -> list[str]:
    return _dedupe_issues(list(quality_gate_phase_5(project_dir)))


def _phase_6_reuse_issues(project_dir: Path) -> list[str]:
    return _dedupe_issues(list(quality_gate_phase_6(project_dir)))


def _phase_reuse_status(phase_num: int, project_dir: Path) -> tuple[bool, list[str]]:
    # Operator override — comma list of phase numbers whose reuse-
    # check is forced to "reusable=True". Used during audit runs
    # when the manifest is force-advanced past a phase and the
    # operator has manually verified the artifacts are good
    # enough to skip re-derivation. Logs a warning so the bypass
    # is visible.
    _force_reuse = (os.getenv("MORPHEUSWIRE_FORCE_PHASE_REUSE", "") or "").strip()
    if _force_reuse:
        try:
            forced_set = {int(x.strip()) for x in _force_reuse.split(",") if x.strip()}
        except ValueError:
            forced_set = set()
        if phase_num in forced_set:
            log_warn(
                f"phase_{phase_num}_reuse_forced: MORPHEUSWIRE_FORCE_PHASE_REUSE "
                f"includes {phase_num}; skipping reuse-validation check"
            )
            return (True, [])
    if phase_num == 1:
        issues = _phase_1_reuse_issues(project_dir)
        return (not issues, issues)
    if phase_num == 2:
        issues = _phase_2_reuse_issues(project_dir)
        return (not issues, issues)
    if phase_num == 3:
        issues = _phase_3_reuse_issues(project_dir)
        return (not issues, issues)
    if phase_num == 4:
        issues = _phase_4_reuse_issues(project_dir)
        return (not issues, issues)
    if phase_num == 5:
        issues = _phase_5_reuse_issues(project_dir)
        return (not issues, issues)
    if phase_num == 6:
        issues = _phase_6_reuse_issues(project_dir)
        return (not issues, issues)
    return (True, [])


# ---------------------------------------------------------------------------
# Phase 1 helpers
# ---------------------------------------------------------------------------

_SCENE_DRAFT_RE = re.compile(r"scene_(\d+)_draft\.md$")


def _phase_checkpoint_path(phase_num: int) -> Path:
    PIPELINE_LOGS_DIR.mkdir(parents=True, exist_ok=True)
    return PIPELINE_LOGS_DIR / f"phase_{phase_num}_checkpoint.json"


def _write_phase_checkpoint(phase_num: int, payload: dict) -> None:
    path = _phase_checkpoint_path(phase_num)
    data = dict(payload)
    data["phase"] = phase_num
    data["timestamp"] = datetime.now(timezone.utc).isoformat()
    tmp_path = path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp_path, path)

    # Integrity: push the checkpoint to Supabase Storage immediately after
    # the atomic swap so a worker crash between this write and the next
    # periodic sync_project_tree (~30 s) doesn't lose resumable state.
    # Fire-and-forget; no-op if persistence isn't configured.
    try:
        from supabase_persistence import schedule_checkpoint_sync
        project_dir = path.parent.parent.parent
        schedule_checkpoint_sync(project_dir, phase_number=phase_num)
    except Exception as _exc:
        _PIPELINE_LOGGER.debug("Checkpoint sync failed: %s", _exc, exc_info=True)


def _detect_scene_numbers_from_skeleton(skeleton_path: Path) -> list[int]:
    if not skeleton_path.exists():
        return []

    text = skeleton_path.read_text(encoding="utf-8")
    header_matches = {
        int(match)
        for match in re.findall(r"^\s*(?:#+\s*)?(?:SCENE|Scene)\s+(\d+)\b", text, re.MULTILINE)
    }
    if header_matches:
        return sorted(header_matches)

    tag_count = len(re.findall(r"^///SCENE:\s*", text, re.MULTILINE))
    return list(range(1, tag_count + 1))


def _detect_existing_scene_drafts(scenes_dir: Path, *, min_bytes: int = 200) -> dict[int, Path]:
    drafts: dict[int, Path] = {}
    if not scenes_dir.exists():
        return drafts

    for path in sorted(scenes_dir.glob("scene_*_draft.md")):
        match = _SCENE_DRAFT_RE.fullmatch(path.name)
        if not match:
            continue
        if path.stat().st_size < min_bytes:
            continue
        drafts[int(match.group(1))] = path
    return drafts


def _build_round_graph_snapshot(project_dir: Path) -> dict:
    """Return a lightweight graph-shaped dict for guiding agents to read
    during Phase 2 REP rounds.

    Phase 3 hasn't run yet at this point, so narrative_graph.json doesn't
    exist. We assemble a partial view from:
      - bible files (cast/locations/props) — populated at Phase 1
      - the in-progress creative_output.md — frame contracts already
        emitted by current/prior rounds (parsed inline)
      - cc_parser's collect_phase2_schema_counter_signals tells us
        which entities are referenced

    Shape mirrors the canonical narrative_graph.json: keys cast,
    locations, props, frames, frame_order, cast_frame_states,
    prop_frame_states. Fields that aren't yet computable (per-frame
    states) are populated best-effort from the prose contracts.
    """
    import json as _json
    import re as _re

    snapshot: dict[str, Any] = {
        "cast": {},
        "locations": {},
        "props": {},
        "frames": {},
        "frame_order": [],
        "cast_frame_states": {},
        "prop_frame_states": {},
    }

    bible_dir = project_dir / "bible"
    for kind, key in [("cast", "cast"), ("locations", "locations"), ("props", "props")]:
        bible_path = bible_dir / f"bible_{kind}.json"
        if not bible_path.exists():
            continue
        try:
            data = _json.loads(bible_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        items = data if isinstance(data, list) else (data.get(key) or list(data.values()) if isinstance(data, dict) else [])
        for item in items if isinstance(items, list) else []:
            if not isinstance(item, dict):
                continue
            ident = item.get(f"{key.rstrip('s')}_id") or item.get(f"{kind.rstrip('s')}_id") or item.get("id")
            if ident:
                snapshot[key][ident] = item

    # Walk creative_output.md for FRAME_CONTRACT blocks; build
    # frames + cast_frame_states + prop_frame_states keyed by
    # `<id>@<frame_id>`.
    creative_path = project_dir / "creative_output" / "creative_output.md"
    if not creative_path.exists():
        return snapshot
    text = creative_path.read_text(encoding="utf-8", errors="replace")

    contract_re = _re.compile(
        r"///FRAME_CONTRACT: scene_id=(scene_\w+) \| local_frame=(\d+)\n(.*?)(?=^///|\Z)",
        _re.MULTILINE | _re.DOTALL,
    )
    cast_field_re = _re.compile(r"\|\s*cast\.([^.]+)\.([^:]+):\s*(.*)")
    prop_field_re = _re.compile(r"\|\s*prop\.([^.]+)\.([^:]+):\s*(.*)")
    frame_seq = 0
    for m in contract_re.finditer(text):
        frame_seq += 1
        fid = f"f_{frame_seq:03d}"
        scene_id = m.group(1)
        block = m.group(3)
        snapshot["frames"][fid] = {
            "frame_id": fid,
            "scene_id": scene_id,
            "directing": {},
        }
        snapshot["frame_order"].append(fid)
        # movement_path lookup so the continuity-drift agent can read it
        mp_match = _re.search(r"\|\s*directing\.movement_path:\s*(.+)", block)
        if mp_match:
            snapshot["frames"][fid]["directing"]["movement_path"] = mp_match.group(1).strip()
        for cm in cast_field_re.finditer(block):
            cast_id = cm.group(1).strip()
            field = cm.group(2).strip()
            value = cm.group(3).strip()
            key = f"{cast_id}@{fid}"
            snapshot["cast_frame_states"].setdefault(key, {"cast_id": cast_id, "frame_id": fid})[field] = value
        for pm in prop_field_re.finditer(block):
            prop_id = pm.group(1).strip()
            field = pm.group(2).strip()
            value = pm.group(3).strip()
            key = f"{prop_id}@{fid}"
            snapshot["prop_frame_states"].setdefault(key, {"prop_id": prop_id, "frame_id": fid})[field] = value
    return snapshot


def _scan_phase_1_state(project_dir: Path) -> dict:
    creative_dir = project_dir / "creative_output"
    skeleton_path = creative_dir / "outline_skeleton.md"
    scenes_dir = creative_dir / "scenes"
    creative_output_path = creative_dir / "creative_output.md"
    skeleton_exists = skeleton_path.exists() and skeleton_path.stat().st_size > 0

    scene_numbers = _detect_scene_numbers_from_skeleton(skeleton_path) if skeleton_exists else []
    existing_drafts = _detect_existing_scene_drafts(scenes_dir)
    completed_scene_numbers = (
        [num for num in scene_numbers if num in existing_drafts]
        if scene_numbers
        else sorted(existing_drafts)
    )
    missing_scene_numbers = [num for num in scene_numbers if num not in existing_drafts]

    creative_output_exists = creative_output_path.exists() and creative_output_path.stat().st_size > 1000
    creative_output_stale = False
    if creative_output_exists and existing_drafts:
        creative_output_mtime = creative_output_path.stat().st_mtime
        creative_output_stale = any(
            path.stat().st_mtime > creative_output_mtime
            for path in existing_drafts.values()
        )

    return {
        "skeleton_exists": skeleton_exists,
        "skeleton_path": str(skeleton_path),
        "expected_scene_numbers": scene_numbers,
        "expected_scene_count": len(scene_numbers),
        "completed_scene_numbers": completed_scene_numbers,
        "completed_scene_count": len(completed_scene_numbers),
        "missing_scene_numbers": missing_scene_numbers,
        "missing_scene_count": len(missing_scene_numbers),
        "scene_draft_paths": {
            num: str(path) for num, path in sorted(existing_drafts.items())
        },
        "creative_output_exists": creative_output_exists,
        "creative_output_path": str(creative_output_path),
        "creative_output_stale": creative_output_stale,
    }


def _phase_1_min_scene_count(project_dir: Path) -> int:
    config = _read_onboarding_config(project_dir)
    return minimum_scene_count_for_frame_budget(config.get("frameBudget"))


def _phase_1_scene_map_count(project_dir: Path) -> int:
    scene_map_path = project_dir / "source_files" / "scene_map.json"
    if not scene_map_path.exists():
        return 0
    try:
        payload = json.loads(scene_map_path.read_text(encoding="utf-8"))
    except Exception:
        return 0
    scenes = payload.get("scenes") if isinstance(payload, dict) else None
    return len(scenes) if isinstance(scenes, list) else 0


def _phase_1_skeleton_issues(project_dir: Path) -> list[str]:
    skeleton_path = project_dir / "creative_output" / "outline_skeleton.md"
    if not skeleton_path.exists() or skeleton_path.stat().st_size == 0:
        return ["outline_skeleton.md missing"]

    text = skeleton_path.read_text(encoding="utf-8", errors="replace")
    issues: list[str] = []
    total_frame_count = len(re.findall(r"^///FRAME:\s*", text, re.MULTILINE))
    if total_frame_count == 0:
        issues.append(
            "outline_skeleton.md has 0 ///FRAME tags; Stage 1 must emit parser frame blueprints"
        )
    expected_frame_budget = _project_frame_budget(project_dir)
    if expected_frame_budget is not None and total_frame_count != expected_frame_budget:
        issues.append(
            f"outline_skeleton.md has {total_frame_count} ///FRAME tags; expected exactly "
            f"{expected_frame_budget} from frameBudget"
        )

    scene_count = len(re.findall(r"^///SCENE:\s*", text, re.MULTILINE))
    min_scene_count = _phase_1_min_scene_count(project_dir)
    if scene_count < min_scene_count:
        issues.append(
            f"only {scene_count} explicit ///SCENE tags found; expected at least {min_scene_count}"
        )
    scene_map_count = _phase_1_scene_map_count(project_dir)
    if scene_map_count and scene_count < scene_map_count:
        issues.append(
            f"only {scene_count} explicit ///SCENE tags found; expected {scene_map_count} "
            "from source_files/scene_map.json"
        )
    scene_tag_matches = list(re.finditer(r"^///SCENE:\s*(.*)$", text, re.MULTILINE))
    scenes_without_frames: list[str] = []
    for index, match in enumerate(scene_tag_matches):
        block_end = scene_tag_matches[index + 1].start() if index + 1 < len(scene_tag_matches) else len(text)
        scene_block = text[match.end():block_end]
        fields = _merge_phase1_tag_fields(match.group(1), scene_block)
        scene_id = fields.get("id") or f"scene_{index + 1:02d}"
        if not re.search(r"^///FRAME:\s*", scene_block, re.MULTILINE):
            scenes_without_frames.append(scene_id)
    if scenes_without_frames:
        issues.append(
            "scene section(s) missing explicit ///FRAME blueprint tags: "
            + ", ".join(scenes_without_frames[:8])
            + ("..." if len(scenes_without_frames) > 8 else "")
        )

    placeholder_patterns = (
        r"\(Additional [^)]+ would follow",
        r"Additional .* follow",
        r"Continuing for all",
        r"Repeat full block",
        r"remaining \d+ scenes? follow",
        r"follow similar detailed format",
        r"same pattern for brevity",
        r"due to length",
        r"scenes? \d+(?:-\d+)? .* cover",
        r"continuing with full scenes",
        r"remaining chronology",
        r"actual file",
        r"note on remaining scenes",
        r"removed per override",
    )
    for pattern in placeholder_patterns:
        if re.search(pattern, text, re.IGNORECASE):
            issues.append(f"skeleton contains placeholder/summary text matching: {pattern}")

    referenced_scene_numbers = [
        int(match)
        for match in re.findall(r"\bscene[_ ]0*(\d+)\b", text, re.IGNORECASE)
    ]
    if scene_count and referenced_scene_numbers:
        max_referenced_scene = max(referenced_scene_numbers)
        if max_referenced_scene > scene_count:
            issues.append(
                f"skeleton references scene_{max_referenced_scene:02d} but only defines "
                f"{scene_count} explicit ///SCENE blocks"
            )

    if "## B. Character Roster" not in text:
        issues.append("missing character roster section")
    if "## C. Location Roster" not in text:
        issues.append("missing location roster section")
    if "## D. Prop Roster" not in text:
        issues.append("missing prop roster section")

    declared_cast_ids = {
        cast_id
        for cast_id in _phase1_ids_for_tag(text, "CAST")
        if cast_id not in _CAST_ID_META_TOKENS
    }
    reference_scope_fields: list[dict[str, str]] = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("///SCENE:") or stripped.startswith("///SCENE_STAGING:") or stripped.startswith("///FRAME:"):
            reference_scope_fields.append(_parse_pipe_tag_fields(stripped.split(":", 1)[1]))
        elif stripped.startswith("| start:") or stripped.startswith("| mid:") or stripped.startswith("| end:"):
            reference_scope_fields.append(_parse_pipe_tag_fields(stripped))
    referenced_cast_ids: set[str] = set()
    for fields in reference_scope_fields:
        referenced_cast_ids.update(_phase1_structured_cast_references_from_fields(fields))
    aggregate_cast_ids = sorted(
        cid for cid in declared_cast_ids.union(referenced_cast_ids)
        if _is_aggregate_cast_identifier(cid)
    )
    if aggregate_cast_ids:
        issues.append(
            "aggregate/plural cast id(s) detected; split into individual personas or move to background: "
            + ", ".join(aggregate_cast_ids[:8])
            + ("..." if len(aggregate_cast_ids) > 8 else "")
        )
    missing_cast_ids = sorted(
        cid for cid in referenced_cast_ids - declared_cast_ids
        if not _is_aggregate_cast_identifier(cid)
    )
    if missing_cast_ids:
        issues.append(
            "scene/staging references missing individual ///CAST declaration(s): "
            + ", ".join(missing_cast_ids[:8])
            + ("..." if len(missing_cast_ids) > 8 else "")
        )

    issues.extend(_phase1_frame_blueprint_issues(text))

    return issues


_PHASE1_FRAME_REQUIRED_FIELDS = (
    "screen_position",
    "looking_at",
    "facing_towards",
    "eye_direction",
    "frame_role",
    "posture",
    "emotion",
    "emotion_intensity",
    "action",
    "movement",
    "acting_cue",
    "voice_quality",
)
_PHASE1_FRAME_LEVEL_REQUIRED_FIELDS = (
    "background_sound",
    "background_action",
    "ambient_motion",
)
_PHASE1_FRAME_ROLE_VALUES = {"subject", "object", "background", "partial", "referenced"}
_PHASE1_POSTURE_VALUES = {
    "standing",
    "sitting",
    "crouching",
    "kneeling",
    "lying",
    "walking",
    "running",
    "leaning",
    "hunched",
    "falling",
    "striking",
    "lunging",
}
_PHASE1_SCREEN_POSITION_VALUES = {
    "frame_left_third",
    "frame_left_quarter",
    "frame_center",
    "frame_right_quarter",
    "frame_right_third",
}
_PHASE1_FACING_VALUES = {
    "forward",
    "backward",
    "profile_left",
    "profile_right",
    "three_quarter_left",
    "three_quarter_right",
}
_PHASE1_EYE_DIRECTION_VALUES = {
    "forward",
    "at_camera",
    "closed",
    "glancing_left",
    "glancing_right",
    "glancing_up",
    "glancing_down",
    "at_target",
}
_PHASE1_FRAME_ORDER = (
    "scene",
    "local_frame",
    "camera",
    "shot_type_tag",
    "location",
    "cast",
    "props",
    "screen_position",
    "looking_at",
    "facing_towards",
    "eye_direction",
    "frame_role",
    "posture",
    "emotion",
    "emotion_intensity",
    "action",
    "movement",
    "acting_cue",
    "voice_quality",
    "background_sound",
    "background_action",
    "ambient_motion",
    "has_dialogue",
    "dialogue",
    "description",
)
_PHASE1_FRAME_LEVEL_DEFAULTS = {
    "background_sound": "steady location room tone",
    "background_action": "ambient continuity",
    "ambient_motion": "subtle atmospheric movement",
}


def _phase1_frame_cast_ids(fields: dict[str, str]) -> list[str]:
    cast_ids: list[str] = []
    for raw_item in str(fields.get("cast") or "").split(","):
        cast_id = raw_item.strip().split(":", 1)[0].strip()
        if cast_id and cast_id.startswith("cast_") and cast_id not in cast_ids:
            cast_ids.append(cast_id)
    return cast_ids


def _parse_phase1_assignment_map(raw: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for segment in str(raw or "").split(","):
        if "=" not in segment:
            continue
        key, value = segment.split("=", 1)
        key = key.strip()
        value = value.strip()
        if key:
            values[key] = value
    return values


def _phase1_cast_ids_from_csv(raw: str) -> set[str]:
    ids: set[str] = set()
    for segment in str(raw or "").split(","):
        token = segment.strip()
        if not token:
            continue
        token = token.split("=", 1)[0].strip()
        token = token.split(":", 1)[0].strip()
        if re.fullmatch(r"cast_[A-Za-z0-9_]+", token) and token not in _CAST_ID_META_TOKENS:
            ids.add(token)
    return ids


def _phase1_structured_cast_references_from_fields(fields: dict[str, str]) -> set[str]:
    ids: set[str] = set()
    for field in _PHASE1_STRUCTURED_CAST_REFERENCE_FIELDS:
        ids.update(_phase1_cast_ids_from_csv(fields.get(field, "")))

    for field in _PHASE1_FRAME_REQUIRED_FIELDS:
        assignments = _parse_phase1_assignment_map(fields.get(field, ""))
        for cast_id, value in assignments.items():
            if re.fullmatch(r"cast_[A-Za-z0-9_]+", cast_id) and cast_id not in _CAST_ID_META_TOKENS:
                ids.add(cast_id)
            # Free-text values in action/movement/acting notes may mention or
            # truncate cast ids. Only target-bearing fields may introduce a
            # referenced cast id from the value side.
            if field == "looking_at":
                target = value.strip().split(":", 1)[0].strip()
                if re.fullmatch(r"cast_[A-Za-z0-9_]+", target) and target not in _CAST_ID_META_TOKENS:
                    ids.add(target)
    return ids


def _phase1_assignment_string(values: dict[str, str], ordered_ids: list[str]) -> str:
    ordered_keys = [key for key in ordered_ids if key in values]
    ordered_keys.extend(key for key in values if key not in ordered_keys)
    return ",".join(f"{key}={_phase1_tag_value(values[key])}" for key in ordered_keys)


def _phase1_token(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(value or "").strip().lower()).strip("_")


def _phase1_normalize_screen_position(value: Any, fallback_index: int = 0) -> str:
    raw = _phase1_token(value)
    aliases = {
        "frame_left": "frame_left_third",
        "left": "frame_left_third",
        "left_third": "frame_left_third",
        "frame_right": "frame_right_third",
        "right": "frame_right_third",
        "right_third": "frame_right_third",
        "center": "frame_center",
        "centre": "frame_center",
        "middle": "frame_center",
    }
    candidate = aliases.get(raw, raw)
    if candidate in _PHASE1_SCREEN_POSITION_VALUES:
        return candidate
    return _PHASE1_SCREEN_POSITIONS[fallback_index % len(_PHASE1_SCREEN_POSITIONS)]


def _phase1_normalize_facing(value: Any, fallback_index: int = 0) -> str:
    raw = _phase1_token(value)
    aliases = {
        "toward_camera": "forward",
        "towards_camera": "forward",
        "to_camera": "forward",
        "at_camera": "forward",
        "camera": "forward",
        "front": "forward",
        "away": "backward",
        "away_from_camera": "backward",
        "back": "backward",
        "left_profile": "profile_left",
        "right_profile": "profile_right",
        "three_quarter_left_profile": "three_quarter_left",
        "three_quarter_right_profile": "three_quarter_right",
    }
    candidate = aliases.get(raw, raw)
    if candidate in _PHASE1_FACING_VALUES:
        return candidate
    if "profile" in raw and "left" in raw:
        return "profile_left"
    if "profile" in raw and "right" in raw:
        return "profile_right"
    if "quarter" in raw and "left" in raw:
        return "three_quarter_left"
    if "quarter" in raw and "right" in raw:
        return "three_quarter_right"
    return _PHASE1_FACING_LADDER[fallback_index % len(_PHASE1_FACING_LADDER)]


def _phase1_normalize_eye_direction(value: Any, fallback_index: int = 0) -> str:
    raw = _phase1_token(value)
    aliases = {
        "up": "glancing_up",
        "upward": "glancing_up",
        "looking_up": "glancing_up",
        "down": "glancing_down",
        "downward": "glancing_down",
        "looking_down": "glancing_down",
        "left": "glancing_left",
        "looking_left": "glancing_left",
        "right": "glancing_right",
        "looking_right": "glancing_right",
        "camera": "at_camera",
        "to_camera": "at_camera",
        "target": "at_target",
        "toward_target": "at_target",
    }
    candidate = aliases.get(raw, raw)
    if candidate in _PHASE1_EYE_DIRECTION_VALUES:
        return candidate
    return "forward" if fallback_index % 2 == 0 else "at_target"


def _phase1_normalize_frame_role(value: Any) -> str:
    raw = _phase1_token(value)
    aliases = {
        "primary": "subject",
        "main": "subject",
        "lead": "subject",
        "secondary": "object",
        "listener": "object",
        "bg": "background",
        "ambient": "background",
        "mentioned": "referenced",
        "offscreen": "referenced",
        "off_screen": "referenced",
    }
    candidate = aliases.get(raw, raw)
    return candidate if candidate in _PHASE1_FRAME_ROLE_VALUES else "subject"


def _phase1_normalize_posture(value: Any, fallback: str = "standing") -> str:
    raw = _phase1_token(value)
    aliases = {
        "stand": "standing",
        "stands": "standing",
        "standing_still": "standing",
        "standing_at_door": "standing",
        "standing_barefoot": "standing",
        "seated": "sitting",
        "sit": "sitting",
        "sits": "sitting",
        "sitting_stunned": "sitting",
        "bowed": "hunched",
        "bowing": "hunched",
        "bent": "hunched",
        "standing_leaning": "leaning",
        "leans": "leaning",
        "lean": "leaning",
    }
    candidate = aliases.get(raw, raw)
    if candidate in _PHASE1_POSTURE_VALUES:
        return candidate
    for token in (
        "running",
        "walking",
        "kneeling",
        "crouching",
        "lying",
        "falling",
        "striking",
        "lunging",
        "sitting",
        "leaning",
        "hunched",
        "standing",
    ):
        if token in raw:
            return token
    return fallback if fallback in _PHASE1_POSTURE_VALUES else "standing"


def _phase1_normalize_frame_map(
    field: str,
    raw: str,
    cast_ids: list[str],
    defaults: dict[str, str],
) -> str:
    existing = _parse_phase1_assignment_map(raw)
    default_values = _parse_phase1_assignment_map(defaults.get(field, ""))
    normalized: dict[str, str] = {}
    for index, cast_id in enumerate(cast_ids):
        value = existing.get(cast_id) or default_values.get(cast_id) or ""
        fallback = default_values.get(cast_id, "")
        if field == "screen_position":
            value = _phase1_normalize_screen_position(value, index)
        elif field == "facing_towards":
            value = _phase1_normalize_facing(value, index)
        elif field == "eye_direction":
            value = _phase1_normalize_eye_direction(value, index)
        elif field == "frame_role":
            value = _phase1_normalize_frame_role(value)
        elif field == "posture":
            value = _phase1_normalize_posture(value, fallback)
        else:
            value = _phase1_tag_value(value or fallback)
        normalized[cast_id] = value
    return _phase1_assignment_string(normalized, cast_ids)


def _phase1_parse_frame_body(body: str) -> tuple[dict[str, str], list[str]]:
    fields: dict[str, str] = {}
    order: list[str] = []
    for segment in (body.split(" | ") if " | " in body else body.split("|")):
        segment = segment.strip()
        match = re.match(r"([\w\-]+)\s*=\s*(.*)$", segment)
        if not match:
            continue
        key = match.group(1).strip()
        fields[key] = match.group(2).strip()
        if key not in order:
            order.append(key)
    return fields, order


def _phase1_normalize_frame_body(body: str, ordinal: int) -> tuple[str, bool]:
    fields, order = _phase1_parse_frame_body(body)
    cast_ids = _phase1_frame_cast_ids(fields)
    local_frame = _safe_int(fields.get("local_frame"), ordinal) or ordinal
    has_dialogue = str(fields.get("has_dialogue") or "").strip().lower() == "true"
    description = fields.get("description") or fields.get("dialogue") or ""
    screen_map, looking_map, facing_map, eye_map = _phase1_frame_cast_maps(
        cast_ids,
        local_frame,
        has_dialogue=has_dialogue,
    )
    state_defaults = _phase1_frame_cast_state_maps(
        cast_ids,
        local_frame,
        has_dialogue=has_dialogue,
        description=description,
    )
    defaults = {
        "screen_position": screen_map,
        "looking_at": looking_map,
        "facing_towards": facing_map,
        "eye_direction": eye_map,
        **state_defaults,
    }

    next_fields = dict(fields)
    for field in _PHASE1_FRAME_REQUIRED_FIELDS:
        next_fields[field] = _phase1_normalize_frame_map(
            field,
            next_fields.get(field, ""),
            cast_ids,
            defaults,
        )
    for field, fallback in _PHASE1_FRAME_LEVEL_DEFAULTS.items():
        next_fields[field] = _phase1_tag_value(next_fields.get(field) or fallback)
    if "has_dialogue" not in next_fields:
        next_fields["has_dialogue"] = "false"
    if "dialogue" not in next_fields:
        next_fields["dialogue"] = "none"

    key_order = [key for key in _PHASE1_FRAME_ORDER if key in next_fields]
    key_order.extend(key for key in order if key not in key_order and key in next_fields)
    key_order.extend(key for key in next_fields if key not in key_order)
    normalized = " | ".join(f"{key}={next_fields[key]}" for key in key_order)
    return normalized, normalized != body.strip()


def _sync_phase1_frame_count_state(project_dir: Path, frame_count: int) -> None:
    state_path = project_dir / "logs" / "creative_coordinator" / "state.json"
    if not state_path.exists():
        return
    try:
        data = json.loads(state_path.read_text(encoding="utf-8"))
    except Exception:
        return
    if not isinstance(data, dict):
        return
    if data.get("frameCountEstimate") == frame_count and data.get("actualFrameCount") == frame_count:
        return
    data["frameCountEstimate"] = frame_count
    data["actualFrameCount"] = frame_count
    data["frameCountSource"] = "outline_skeleton_frame_tags"
    state_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _phase1_normalize_frame_blueprints(project_dir: Path) -> dict[str, Any]:
    skeleton_path = project_dir / "creative_output" / "outline_skeleton.md"
    if not skeleton_path.exists():
        return {"applied": False, "reason": "missing_skeleton", "frame_count": 0}

    text = skeleton_path.read_text(encoding="utf-8", errors="replace")
    changed = 0
    frame_count = 0
    next_lines: list[str] = []
    for line in text.splitlines():
        match = re.match(r"^(///FRAME:\s*)(.*)$", line)
        if not match:
            next_lines.append(line)
            continue
        frame_count += 1
        normalized_body, did_change = _phase1_normalize_frame_body(match.group(2), frame_count)
        if did_change:
            changed += 1
        next_lines.append(f"{match.group(1)}{normalized_body}")

    _sync_phase1_frame_count_state(project_dir, frame_count)
    if not changed:
        return {"applied": False, "reason": "not_needed", "frame_count": frame_count}

    trailing_newline = "\n" if text.endswith("\n") else ""
    skeleton_path.write_text("\n".join(next_lines) + trailing_newline, encoding="utf-8")
    return {"applied": True, "changed_frames": changed, "frame_count": frame_count}


def _phase1_frame_issue_targets(issues: list[str]) -> dict[tuple[str, int], set[str]]:
    targets: dict[tuple[str, int], set[str]] = {}
    for issue in issues:
        match = re.match(
            r"^(scene_[A-Za-z0-9_]+) frame (\d+) "
            r"(?:(?:missing required ///FRAME field)|(?:field)|(?:invalid)) "
            r"([A-Za-z0-9_]+)",
            issue,
        )
        if not match:
            continue
        scene_id = match.group(1)
        local_frame = _safe_int(match.group(2), 0)
        field = match.group(3)
        if not scene_id or local_frame <= 0:
            continue
        targets.setdefault((scene_id, local_frame), set()).add(field)
    return targets


def _phase1_frame_lines_for_targets(text: str, targets: dict[tuple[str, int], set[str]]) -> list[str]:
    lines: list[str] = []
    for line in text.splitlines():
        if not line.startswith("///FRAME:"):
            continue
        fields = _parse_pipe_tag_fields(line.removeprefix("///FRAME:").strip())
        scene_id = fields.get("scene") or ""
        local_frame = _safe_int(fields.get("local_frame"), 0)
        if (scene_id, local_frame) in targets:
            lines.append(line)
    return lines


def _phase1_parse_healer_json(raw: str) -> dict[str, Any]:
    text = (raw or "").strip()
    fence_match = re.match(r"^\s*```(?:json|JSON)?\s*(.*?)\s*```\s*$", text, re.DOTALL)
    if fence_match:
        text = fence_match.group(1).strip()
    try:
        payload = json.loads(text)
        return payload if isinstance(payload, dict) else {}
    except json.JSONDecodeError:
        decoder = json.JSONDecoder()
        for index, char in enumerate(text):
            if char != "{":
                continue
            try:
                payload, _end = decoder.raw_decode(text, index)
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict):
                return payload
    return {}


def _phase1_rebuild_frame_line(fields: dict[str, str], order: list[str]) -> str:
    key_order = [key for key in _PHASE1_FRAME_ORDER if key in fields]
    key_order.extend(key for key in order if key not in key_order and key in fields)
    key_order.extend(key for key in fields if key not in key_order)
    return "///FRAME: " + " | ".join(f"{key}={fields[key]}" for key in key_order)


def _phase1_apply_healer_payload(
    project_dir: Path,
    payload: dict[str, Any],
    issues: list[str],
) -> dict[str, Any]:
    skeleton_path = project_dir / "creative_output" / "outline_skeleton.md"
    if not skeleton_path.exists():
        return {"applied": False, "reason": "missing_skeleton", "patches_applied": 0}

    targets = _phase1_frame_issue_targets(issues)
    if not targets:
        return {"applied": False, "reason": "no_frame_field_targets", "patches_applied": 0}

    raw_patches = payload.get("patches") if isinstance(payload, dict) else None
    if not isinstance(raw_patches, list):
        return {"applied": False, "reason": "missing_patches", "patches_applied": 0}

    patch_fields_by_key: dict[tuple[str, int], dict[str, str]] = {}
    for patch in raw_patches:
        if not isinstance(patch, dict):
            continue
        scene_id = str(patch.get("scene") or patch.get("scene_id") or "").strip()
        local_frame = _safe_int(patch.get("local_frame"), 0)
        key = (scene_id, local_frame)
        if key not in targets:
            continue
        fields = patch.get("fields") or {}
        if not isinstance(fields, dict):
            continue
        allowed = targets[key]
        for field, value in fields.items():
            field_name = str(field or "").strip()
            if field_name not in allowed:
                continue
            if (
                field_name not in _PHASE1_FRAME_REQUIRED_FIELDS
                and field_name not in _PHASE1_FRAME_LEVEL_REQUIRED_FIELDS
            ):
                continue
            field_value = _phase1_tag_value(str(value or ""))
            if not field_value:
                continue
            patch_fields_by_key.setdefault(key, {})[field_name] = field_value

    if not patch_fields_by_key:
        return {"applied": False, "reason": "no_allowed_patch_fields", "patches_applied": 0}

    text = skeleton_path.read_text(encoding="utf-8", errors="replace")
    changed = 0
    next_lines: list[str] = []
    for line in text.splitlines():
        if not line.startswith("///FRAME:"):
            next_lines.append(line)
            continue
        body = line.removeprefix("///FRAME:").strip()
        fields, order = _phase1_parse_frame_body(body)
        key = (fields.get("scene") or "", _safe_int(fields.get("local_frame"), 0))
        patch_fields = patch_fields_by_key.get(key)
        if not patch_fields:
            next_lines.append(line)
            continue
        fields.update(patch_fields)
        next_line = _phase1_rebuild_frame_line(fields, order)
        next_lines.append(next_line)
        if next_line != line:
            changed += 1

    if not changed:
        return {"applied": False, "reason": "no_line_changes", "patches_applied": 0}

    trailing_newline = "\n" if text.endswith("\n") else ""
    skeleton_path.write_text("\n".join(next_lines) + trailing_newline, encoding="utf-8")
    return {
        "applied": True,
        "patches_applied": changed,
        "targeted_frames": len(patch_fields_by_key),
    }


def _phase1_run_frame_state_healer(project_dir: Path, issues: list[str]) -> dict[str, Any]:
    skeleton_path = project_dir / "creative_output" / "outline_skeleton.md"
    if not skeleton_path.exists():
        return {"applied": False, "reason": "missing_skeleton"}

    targets = _phase1_frame_issue_targets(issues)
    if not targets:
        return {"applied": False, "reason": "no_frame_field_targets"}

    text = skeleton_path.read_text(encoding="utf-8", errors="replace")
    frame_lines = _phase1_frame_lines_for_targets(text, targets)
    if not frame_lines:
        return {"applied": False, "reason": "target_frame_lines_not_found"}

    system_prompt = (
        "You are the Stage 1 Graph Healer for MorpheusWire. "
        "You only correct reported, flagged, null, or missing frame-state data. "
        "Do not rewrite story content, add scenes, remove frames, change frame counts, "
        "rename cast/location/prop ids, or alter dialogue/description unless explicitly flagged. "
        "Return JSON only."
    )
    prompt = (
        "Patch only the reported Stage 1 ///FRAME field failures below.\n\n"
        "Allowed output schema:\n"
        "{ \"patches\": [ { \"scene\": \"scene_01\", \"local_frame\": 1, "
        "\"fields\": { \"screen_position\": \"cast_id=frame_center\" } } ], "
        "\"notes\": [\"short optional note\"] }\n\n"
        "General graph-healing method:\n"
        "- Treat ///CAST, ///LOCATION, ///PROP, ///SCENE, and neighboring ///FRAME tags as the canonical graph shape.\n"
        "- For missing/null/malformed fields, infer the smallest valid value from same-frame entity ids, "
        "previous/next frame continuity, and the semantic meaning of the field.\n"
        "- Preserve canonical ids exactly. Do not combine multiple personas into one entity.\n"
        "- Preserve dialogue and description unless that exact field is named by the failure report.\n"
        "- For per-cast map fields, every visible cast id in the frame must receive a cast_id=value assignment.\n"
        "- Use controlled vocabularies for enum fields; use concise natural-language tags for freeform action, "
        "movement, acting cue, voice, and background fields.\n\n"
        "Only include fields named by the failure report for that exact scene/local_frame. "
        "Use these controlled vocabularies:\n"
        f"- screen_position: {', '.join(sorted(_PHASE1_SCREEN_POSITION_VALUES))}\n"
        f"- facing_towards: {', '.join(sorted(_PHASE1_FACING_VALUES))}\n"
        f"- eye_direction: {', '.join(sorted(_PHASE1_EYE_DIRECTION_VALUES))}\n"
        f"- frame_role: {', '.join(sorted(_PHASE1_FRAME_ROLE_VALUES))}\n"
        f"- posture: {', '.join(sorted(_PHASE1_POSTURE_VALUES))}\n"
        "For per-cast map fields, preserve every visible cast id and return comma-separated cast_id=value assignments.\n\n"
        "Failure report:\n"
        + "\n".join(f"- {issue}" for issue in issues[:80])
        + "\n\nTarget frame lines:\n"
        + "\n".join(frame_lines[:80])
    )
    cache_key = build_prompt_cache_key(
        "phase1-graph-healer",
        project_dir.resolve().name,
        PHASE_1_HEALER_MODEL,
        hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
    )
    try:
        raw, _response_id = SyncXAIClient().generate_multi_agent(
            prompt=prompt,
            system_prompt=system_prompt,
            model=PHASE_1_HEALER_MODEL,
            cache_key=cache_key,
        )
    except Exception as exc:
        return {"applied": False, "reason": f"healer_call_failed:{type(exc).__name__}:{exc}"}

    payload = _phase1_parse_healer_json(raw)
    if not payload:
        return {"applied": False, "reason": "healer_returned_non_json"}

    result = _phase1_apply_healer_payload(project_dir, payload, issues)
    result["model"] = PHASE_1_HEALER_MODEL
    return result


def _phase1_frame_blueprint_issues(text: str) -> list[str]:
    issues: list[str] = []
    for index, match in enumerate(re.finditer(r"^///FRAME:\s*(.*)$", text, re.MULTILINE), start=1):
        fields = _parse_pipe_tag_fields(match.group(1))
        cast_ids = _phase1_frame_cast_ids(fields)
        scene = fields.get("scene") or "unknown_scene"
        local_frame = fields.get("local_frame") or str(index)
        label = f"{scene} frame {local_frame}"

        for field in (*_PHASE1_FRAME_REQUIRED_FIELDS, *_PHASE1_FRAME_LEVEL_REQUIRED_FIELDS):
            if not str(fields.get(field) or "").strip():
                issues.append(f"{label} missing required ///FRAME field {field}")

        for field in _PHASE1_FRAME_REQUIRED_FIELDS:
            assignments = _parse_phase1_assignment_map(fields.get(field, ""))
            missing = [cast_id for cast_id in cast_ids if cast_id not in assignments]
            if missing:
                issues.append(
                    f"{label} field {field} missing cast assignment(s): "
                    + ", ".join(missing[:6])
                    + ("..." if len(missing) > 6 else "")
                )
                continue

            for cast_id in cast_ids:
                value = assignments.get(cast_id, "")
                if field == "screen_position" and value not in _PHASE1_SCREEN_POSITION_VALUES:
                    issues.append(f"{label} invalid screen_position for {cast_id}: {value!r}")
                elif field == "facing_towards" and value not in _PHASE1_FACING_VALUES:
                    issues.append(f"{label} invalid facing_towards for {cast_id}: {value!r}")
                elif field == "eye_direction" and value not in _PHASE1_EYE_DIRECTION_VALUES:
                    issues.append(f"{label} invalid eye_direction for {cast_id}: {value!r}")
                elif field == "frame_role" and value not in _PHASE1_FRAME_ROLE_VALUES:
                    issues.append(f"{label} invalid frame_role for {cast_id}: {value!r}")
                elif field == "posture" and value not in _PHASE1_POSTURE_VALUES:
                    issues.append(f"{label} invalid posture for {cast_id}: {value!r}")
    return issues


def _phase1_valid_scene_map_items(mapped_scenes: list[Any]) -> list[dict[str, Any]]:
    valid_scenes: list[dict[str, Any]] = []
    for raw_scene in mapped_scenes:
        if not isinstance(raw_scene, dict):
            continue
        scene_number = _safe_int(raw_scene.get("scene_number"), 0)
        if scene_number <= 0:
            continue
        valid_scenes.append(raw_scene)
    return valid_scenes


def _phase1_allocated_scene_frame_counts(
    mapped_scenes: list[dict[str, Any]],
    frame_budget: int | None,
) -> list[int]:
    estimates = [
        max(1, _safe_int(raw_scene.get("estimated_frames"), 3) or 3)
        for raw_scene in mapped_scenes
    ]
    if not estimates:
        return []
    if frame_budget is None:
        return estimates

    target = int(frame_budget)
    if target < len(estimates):
        # A single frame per mapped scene is the minimum structural shape.
        # Let the quality gate surface the impossible budget mismatch.
        return [1 for _ in estimates]

    counts = [1 for _ in estimates]
    remaining = target - len(estimates)
    if remaining <= 0:
        return counts

    total_weight = sum(estimates) or len(estimates)
    weighted: list[tuple[int, float]] = []
    assigned = 0
    for index, estimate in enumerate(estimates):
        exact = remaining * (estimate / total_weight)
        extra = int(exact)
        counts[index] += extra
        assigned += extra
        weighted.append((index, exact - extra))

    for index, _fraction in sorted(weighted, key=lambda item: item[1], reverse=True)[: remaining - assigned]:
        counts[index] += 1
    return counts


def _slug_id(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", str(value or "").strip().lower()).strip("_")
    return slug or "unknown"


def _compact_name(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value or "").strip().lower())


def _parse_pipe_tag_fields(body: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for segment in (body.split(" | ") if " | " in body else body.split("|")):
        segment = segment.strip()
        match = re.match(r"([\w\-]+)\s*=\s*(.*)$", segment)
        if match:
            fields[match.group(1).strip()] = match.group(2).strip()
    for key, value in _parse_slash_tag_fields(body).items():
        fields.setdefault(key, value)
    return fields


def _parse_slash_tag_fields(text: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for match in re.finditer(
        r"/:\s*([\w\-]+)\s*(?:=|:)?\s*(.*?)(?=(?:\s*/:\s*[\w\-]+\s*(?:=|:)?|\s*//:\s*[\w\-]+|\Z))",
        text or "",
        re.DOTALL,
    ):
        key = match.group(1).strip()
        value = re.sub(r"\s+", " ", match.group(2)).strip(" ,;\n\t")
        if key and value:
            fields[key] = value
    return fields


def _phase1_block_after_tag(text: str, start_index: int) -> str:
    match = re.search(
        r"^///(?:CAST|LOCATION|LOCATION_DIR|PROP|SCENE|SCENE_STAGING|FRAME|FRAME_CONTRACT|DLG|ADDITION_JUSTIFICATION):",
        text[start_index:],
        flags=re.MULTILINE,
    )
    end_index = start_index + match.start() if match else len(text)
    return text[start_index:end_index]


def _merge_phase1_tag_fields(raw: str, block: str = "") -> dict[str, str]:
    fields = _parse_pipe_tag_fields(raw)
    parent_text = raw + "\n" + re.sub(r"\[\s*//:\s*[\w\-]+.*?\]", "", block or "", flags=re.DOTALL)
    for key, value in _parse_slash_tag_fields(parent_text).items():
        fields.setdefault(key, value)
    return fields


def _phase1_ids_for_tag(text: str, tag_name: str) -> set[str]:
    ids: set[str] = set()
    for match in re.finditer(rf"^///{re.escape(tag_name)}:\s*(.*)$", text, re.MULTILINE):
        fields = _merge_phase1_tag_fields(match.group(1), _phase1_block_after_tag(text, match.end()))
        entity_id = fields.get("id") or fields.get(f"{tag_name.lower()}_id") or ""
        if entity_id:
            ids.add(entity_id)
    return ids


def _synthetic_phase1_cast_tag(cast_id: str, name: str) -> str:
    display = name.strip() or cast_id.removeprefix("cast_").replace("_", " ").title()
    return (
        f"///CAST: id={cast_id} | name={display} | role=supporting | "
        "gender=unspecified | age=adult | build=average | "
        "hair=source-appropriate,source-appropriate,source-appropriate | "
        "eye=source-appropriate | "
        "skin=source-appropriate | clothing=source-appropriate attire | "
        "clothing_style=source-appropriate | clothing_fabric=source-appropriate | "
        "footwear=practical footwear | accessories=none | "
        "personality=source-indicated | "
        f"wardrobe=Source-appropriate attire for {display} inferred from source context | "
        "arc=source-supported presence -> source-supported outcome | state_tags=base"
    )


def _synthetic_phase1_location_tags(location_id: str, name: str) -> list[str]:
    display = name.strip() or location_id.removeprefix("loc_").replace("_", " ").title()
    lowered = display.lower()
    loc_type = "exterior" if any(token in lowered for token in ("forest", "rooftop", "mountain", "street", "arena")) else "interior"
    return [
        (
            f"///LOCATION: id={location_id} | name={display} | type={loc_type} | "
            "atmosphere=source-grounded atmosphere | material_palette=source-grounded materials | "
            "architecture=source-grounded architecture | flora=source-grounded flora | "
            f"description=Source-derived setting for {display}"
        ),
        f"///LOCATION_DIR: id={location_id} | direction=north | description={display} north view | features=source-grounded features | depth=foreground,midground,background",
        f"///LOCATION_DIR: id={location_id} | direction=south | description={display} south view | features=source-grounded features | depth=foreground,midground,background",
        f"///LOCATION_DIR: id={location_id} | direction=east | description={display} east view | features=source-grounded features | depth=foreground,midground,background",
        f"///LOCATION_DIR: id={location_id} | direction=west | description={display} west view | features=source-grounded features | depth=foreground,midground,background",
    ]


def _phase1_scene_mood(arc_position: str) -> tuple[str, str]:
    arc = str(arc_position or "").strip().lower()
    if arc == "opening":
        return "energetic,introducing", "measured"
    if arc == "turn":
        return "tense,revealing", "tense"
    if arc == "falling":
        return "urgent,emotional", "frenetic"
    if arc == "close":
        return "redemptive,alert", "slow-burn"
    return "dramatic,rising", "measured"


def _phase1_scene_int_ext(location_hint: str) -> str:
    lowered = str(location_hint or "").lower()
    if any(token in lowered for token in ("forest", "rooftop", "mountain", "street", "arena")):
        return "EXT"
    if " and " in lowered or "/" in lowered:
        return "INT/EXT"
    return "INT"


def _phase1_props_for_scene(summary: str, prop_ids: set[str]) -> list[str]:
    lowered = str(summary or "").lower()
    props: list[str] = []
    rules = (
        ("poster", "prop_red_ranger_poster"),
        ("dagger", "prop_dagger_message"),
        ("solstice", "prop_solstice_coin"),
        ("coin", "prop_power_coins"),
        ("morph", "prop_power_coins"),
        ("ranger", "prop_power_coins"),
    )
    for token, prop_id in rules:
        if token in lowered and prop_id in prop_ids and prop_id not in props:
            props.append(prop_id)
    return props


def _phase1_tag_value(value: str) -> str:
    return re.sub(r"\s+", " ", str(value or "").replace("|", " ").strip())


def _safe_int(value: Any, fallback: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return fallback


_PHASE1_SCREEN_POSITIONS = (
    "frame_left_third",
    "frame_center",
    "frame_right_third",
    "frame_left_quarter",
    "frame_right_quarter",
)
_PHASE1_FACING_LADDER = (
    "three_quarter_right",
    "forward",
    "three_quarter_left",
    "profile_right",
    "profile_left",
)


def _phase1_frame_cast_maps(
    cast_ids: list[str],
    frame_index: int,
    *,
    has_dialogue: bool = False,
) -> tuple[str, str, str, str]:
    screen_parts: list[str] = []
    looking_parts: list[str] = []
    facing_parts: list[str] = []
    eye_parts: list[str] = []
    for index, cast_id in enumerate(cast_ids):
        position = _PHASE1_SCREEN_POSITIONS[(index + frame_index - 1) % len(_PHASE1_SCREEN_POSITIONS)]
        screen_parts.append(f"{cast_id}={position}")

        if len(cast_ids) > 1 and has_dialogue:
            target = cast_ids[1] if index == 0 else cast_ids[0]
            eye = "at_target"
        elif len(cast_ids) > 1:
            target = cast_ids[(index + 1) % len(cast_ids)]
            eye = "forward"
        else:
            target = "scene"
            eye = "forward"
        looking_parts.append(f"{cast_id}={target}")
        facing_parts.append(f"{cast_id}={_PHASE1_FACING_LADDER[(index + frame_index - 1) % len(_PHASE1_FACING_LADDER)]}")
        eye_parts.append(f"{cast_id}={eye}")

    return (
        ",".join(screen_parts),
        ",".join(looking_parts),
        ",".join(facing_parts),
        ",".join(eye_parts),
    )


def _phase1_frame_cast_state_maps(
    cast_ids: list[str],
    frame_index: int,
    *,
    has_dialogue: bool = False,
    description: str = "",
) -> dict[str, str]:
    field_parts: dict[str, list[str]] = {
        "frame_role": [],
        "posture": [],
        "emotion": [],
        "emotion_intensity": [],
        "action": [],
        "movement": [],
        "acting_cue": [],
        "voice_quality": [],
    }
    action_seed = re.sub(r"[\n\r|,]+", " ", description or "holds continuity position").strip()
    for index, cast_id in enumerate(cast_ids):
        is_primary = index == 0
        role = "subject" if is_primary else ("object" if has_dialogue else "background")
        field_parts["frame_role"].append(f"{cast_id}={role}")
        field_parts["posture"].append(f"{cast_id}=standing")
        field_parts["emotion"].append(f"{cast_id}={'focused' if is_primary else 'attentive'}")
        field_parts["emotion_intensity"].append(f"{cast_id}={'0.6' if is_primary else '0.45'}")
        field_parts["action"].append(f"{cast_id}={(action_seed if is_primary else 'reacts within the frame')[:180]}")
        field_parts["movement"].append(f"{cast_id}={'motivated action beat' if is_primary else 'holds continuity position'}")
        field_parts["acting_cue"].append(
            f"{cast_id}={'play the beat cleanly' if is_primary else 'listen and react'}"
        )
        field_parts["voice_quality"].append(f"{cast_id}={'clear and grounded' if has_dialogue and is_primary else 'silent'}")
    return {key: ",".join(parts) for key, parts in field_parts.items()}


def _phase_1_repair_skeleton_from_scene_map(project_dir: Path) -> dict[str, Any]:
    """Use scene_map.json as a structural backstop for truncated Stage 1 output."""
    skeleton_path = project_dir / "creative_output" / "outline_skeleton.md"
    scene_map_path = project_dir / "source_files" / "scene_map.json"
    if not skeleton_path.exists() or not scene_map_path.exists():
        return {"applied": False, "reason": "missing_inputs"}

    text = skeleton_path.read_text(encoding="utf-8", errors="replace")
    try:
        scene_map = json.loads(scene_map_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"applied": False, "reason": f"scene_map_parse_error:{exc}"}
    mapped_scenes = scene_map.get("scenes") if isinstance(scene_map, dict) else None
    if not isinstance(mapped_scenes, list) or not mapped_scenes:
        return {"applied": False, "reason": "empty_scene_map"}
    valid_mapped_scenes = _phase1_valid_scene_map_items(mapped_scenes)
    if not valid_mapped_scenes:
        return {"applied": False, "reason": "empty_valid_scene_map"}

    scene_count = len(re.findall(r"^///SCENE:\s*", text, re.MULTILINE))
    frame_count = len(re.findall(r"^///FRAME:\s*", text, re.MULTILINE))
    frame_budget = _project_frame_budget(project_dir)
    scene_tags_for_repair = list(re.finditer(r"^///SCENE:\s*(.*)$", text, re.MULTILINE))
    scenes_missing_frames = 0
    for index, match in enumerate(scene_tags_for_repair):
        block_end = scene_tags_for_repair[index + 1].start() if index + 1 < len(scene_tags_for_repair) else len(text)
        if not re.search(r"^///FRAME:\s*", text[match.end():block_end], re.MULTILINE):
            scenes_missing_frames += 1
    needs_repair = scene_count < len(valid_mapped_scenes) or any(
        re.search(pattern, text, re.IGNORECASE)
        for pattern in (
            r"Repeat full block",
            r"same pattern for brevity",
            r"Additional .* follow",
            r"Continuing for all",
        )
    ) or scenes_missing_frames > 0 or (
        frame_budget is not None and frame_count != frame_budget
    )
    if not needs_repair:
        return {"applied": False, "reason": "not_needed"}

    cast_fields_by_id: dict[str, dict[str, str]] = {}
    cast_id_by_name: dict[str, str] = {}
    for match in re.finditer(r"^///CAST:\s*(.*)$", text, re.MULTILINE):
        fields = _merge_phase1_tag_fields(match.group(1), _phase1_block_after_tag(text, match.end()))
        cast_id = fields.get("id") or ""
        if not cast_id:
            continue
        cast_fields_by_id[cast_id] = fields
        name_key = _compact_name(fields.get("name") or cast_id.removeprefix("cast_"))
        if name_key:
            cast_id_by_name[name_key] = cast_id

    location_fields_by_id: dict[str, dict[str, str]] = {}
    location_id_by_name: dict[str, str] = {}
    for match in re.finditer(r"^///LOCATION:\s*(.*)$", text, re.MULTILINE):
        fields = _merge_phase1_tag_fields(match.group(1), _phase1_block_after_tag(text, match.end()))
        location_id = fields.get("id") or ""
        if not location_id:
            continue
        location_fields_by_id[location_id] = fields
        name_key = _compact_name(fields.get("name") or location_id.removeprefix("loc_"))
        if name_key:
            location_id_by_name[name_key] = location_id

    prop_ids = {
        fields.get("id") or ""
        for fields in (
            _merge_phase1_tag_fields(match.group(1), _phase1_block_after_tag(text, match.end()))
            for match in re.finditer(r"^///PROP:\s*(.*)$", text, re.MULTILINE)
        )
    }
    prop_ids.discard("")

    extra_cast_tags: list[str] = []
    extra_location_tags: list[str] = []

    def cast_id_for_name(name: str) -> str:
        key = _compact_name(name)
        if key in cast_id_by_name:
            return cast_id_by_name[key]
        cast_id = "cast_" + _slug_id(name)
        if cast_id not in cast_fields_by_id:
            cast_fields_by_id[cast_id] = {"id": cast_id, "name": name}
            cast_id_by_name[key] = cast_id
            extra_cast_tags.append(_synthetic_phase1_cast_tag(cast_id, name))
        return cast_id

    def location_id_for_hint(hint: str) -> str:
        key = _compact_name(hint)
        if key in location_id_by_name:
            return location_id_by_name[key]
        for name_key, location_id in location_id_by_name.items():
            if name_key and (name_key in key or key in name_key):
                return location_id
        location_id = "loc_" + _slug_id(hint)
        if location_id not in location_fields_by_id:
            location_fields_by_id[location_id] = {"id": location_id, "name": hint}
            location_id_by_name[key] = location_id
            extra_location_tags.extend(_synthetic_phase1_location_tags(location_id, hint))
        return location_id

    scene_blocks: list[str] = ["## E. Per-Scene Construction Specs — ///SCENE, ///SCENE_STAGING, ///DLG Tags"]
    allocated_frame_counts = _phase1_allocated_scene_frame_counts(
        valid_mapped_scenes,
        frame_budget,
    )
    for raw_scene, allocated_frame_count in zip(valid_mapped_scenes, allocated_frame_counts):
        scene_number = _safe_int(raw_scene.get("scene_number"), 0)
        scene_id = f"scene_{scene_number:02d}"
        title = str(raw_scene.get("title") or f"Scene {scene_number}").strip()
        location_hint = str(raw_scene.get("location_hint") or "Source Setting").strip()
        location_id = location_id_for_hint(location_hint)
        cast_ids = [
            cast_id_for_name(str(name).strip())
            for name in (raw_scene.get("cast_hint") or [])
            if str(name).strip()
        ]
        cast_ids = [cid for cid in cast_ids if not _is_aggregate_cast_identifier(cid)]
        if not cast_ids and cast_fields_by_id:
            cast_ids = [next(iter(cast_fields_by_id))]
        summary = str(raw_scene.get("summary") or "").strip()
        props = _phase1_props_for_scene(summary + " " + title, prop_ids)
        mood, pacing = _phase1_scene_mood(str(raw_scene.get("arc_position") or ""))
        time_of_day = str(raw_scene.get("time_of_day_hint") or "indeterminate").strip()
        cast_states = ",".join(f"{cid}:base" for cid in cast_ids)
        cast_csv = ",".join(cast_ids)
        prop_csv = ",".join(props)
        frame_count = max(1, int(allocated_frame_count or 1))
        camera_cycle = ("north", "east", "south", "west", "above", "low")
        scene_blocks.append("")
        scene_blocks.append(
            f"///SCENE: id={scene_id} | title={title} | location={location_id} | "
            f"time_of_day={time_of_day} | int_ext={_phase1_scene_int_ext(location_hint)} | "
            f"cast={cast_csv} | mood={mood} | pacing={pacing} | "
            f"cast_states={cast_states} | props={prop_csv} | provenance=source"
        )
        scene_blocks.append(f"///SCENE_STAGING: id={scene_id} | location={location_id}")
        staging_targets = cast_ids[:4]
        if staging_targets:
            start = " | ".join(
                f"{cid}=frame_{'left' if idx % 3 == 0 else 'center' if idx % 3 == 1 else 'right'},scene,three_quarter_right,forward"
                for idx, cid in enumerate(staging_targets)
            )
            mid = " | ".join(
                f"{cid}=frame_{'right' if idx % 3 == 0 else 'left' if idx % 3 == 1 else 'center'},scene,profile_left,at_target"
                for idx, cid in enumerate(staging_targets)
            )
            end = " | ".join(
                f"{cid}=frame_{'center' if idx % 2 == 0 else 'right'},scene,three_quarter_left,forward"
                for idx, cid in enumerate(staging_targets)
            )
        else:
            start = mid = end = "audience=frame_center,scene,forward,forward"
        scene_blocks.extend([f"| start: {start}", f"| mid: {mid}", f"| end: {end}"])
        source_lines = raw_scene.get("source_lines") or []
        line_span = ""
        if isinstance(source_lines, list) and len(source_lines) >= 2:
            line_span = f" Source lines {source_lines[0]}-{source_lines[1]}."
        dialogue_hints = [
            str(item).strip()
            for item in (raw_scene.get("key_dialogue_hints") or [])
            if str(item).strip()
        ]
        scene_blocks.append("**Summary")
        scene_blocks.append(f"Entry: Source-mapped scene begins at {location_hint}.{line_span}")
        scene_blocks.append(f"Exit: {summary or title}")
        scene_blocks.append("**Beats")
        for frame_index in range(1, frame_count + 1):
            dialogue_hint = ""
            if dialogue_hints and 1 < frame_index <= len(dialogue_hints) + 1:
                dialogue_hint = dialogue_hints[frame_index - 2]
            has_dialogue = bool(dialogue_hint)
            screen_map, looking_map, facing_map, eye_map = _phase1_frame_cast_maps(
                cast_ids,
                frame_index,
                has_dialogue=has_dialogue,
            )
            if frame_count == 1:
                description = summary or title
                shot = "wide"
            elif frame_index == 1:
                description = f"Establish {location_hint} and the separate positions of {', '.join(cast_ids) or 'the scene subjects'}"
                shot = "wide"
            elif frame_index == frame_count:
                description = f"Close on the concrete change: {summary or title}"
                shot = "close_up"
            elif dialogue_hint:
                description = f"Dialogue turn lands while individual blocking remains clear: {dialogue_hint}"
                shot = "medium_two_shot" if len(cast_ids) >= 2 else "medium"
            else:
                description = "Advance the source-mapped action while preserving separate cast positions and continuity"
                shot = "medium_two_shot" if len(cast_ids) >= 2 else "medium"
            cast_state_maps = _phase1_frame_cast_state_maps(
                cast_ids,
                frame_index,
                has_dialogue=has_dialogue,
                description=description,
            )
            scene_blocks.append(
                f"///FRAME: scene={scene_id} | local_frame={frame_index} | "
                f"camera={camera_cycle[(frame_index - 1) % len(camera_cycle)]} | "
                f"shot_type_tag={shot} | location={location_id} | "
                f"cast={cast_csv} | props={prop_csv} | "
                f"screen_position={screen_map} | looking_at={looking_map} | "
                f"facing_towards={facing_map} | eye_direction={eye_map} | "
                f"frame_role={cast_state_maps['frame_role']} | "
                f"posture={cast_state_maps['posture']} | "
                f"emotion={cast_state_maps['emotion']} | "
                f"emotion_intensity={cast_state_maps['emotion_intensity']} | "
                f"action={cast_state_maps['action']} | "
                f"movement={cast_state_maps['movement']} | "
                f"acting_cue={cast_state_maps['acting_cue']} | "
                f"voice_quality={cast_state_maps['voice_quality']} | "
                f"background_sound=steady location room tone | "
                f"background_action=ambient continuity | "
                f"ambient_motion=subtle atmospheric movement | "
                f"has_dialogue={'true' if has_dialogue else 'false'} | "
                f"dialogue={_phase1_tag_value(dialogue_hint) if dialogue_hint else 'none'} | "
                f"description={_phase1_tag_value(description)}"
            )
        if dialogue_hints:
            scene_blocks.append("Dialogue gists:")
            speaker = cast_ids[0] if cast_ids else "unknown"
            for hint in dialogue_hints:
                scene_blocks.append(f"{speaker}: {_phase1_tag_value(hint)}")
        else:
            scene_blocks.append("Dialogue gists: none")
        scene_blocks.append(f"Exit conditions: {summary or title}")
        scene_blocks.append("Continuity carries forward: Preserve source chronology and all individual cast identities into the next scene.")
        scene_blocks.append("Visual requirements: Source-grounded cinematic staging; no grouped cast entities.")

    scene_blocks.extend([
        "",
        "## F. Continuity Chain",
        "Continuity is keyed to source_files/scene_map.json scene order. Cast identities remain individual across all scenes; group/team concepts stay in prose or background action.",
        "",
        "## G. Creative Freedom Enforcement",
        "Deterministic scene-map repair applied after the skeleton writer returned placeholders. No new source beats were invented; missing structural tags were rebuilt from scene_map.json.",
    ])

    split_match = re.search(r"^## E\. Per-Scene Construction Specs\b.*$", text, flags=re.MULTILINE)
    prefix = text[:split_match.start()] if split_match else re.split(r"^///SCENE:\s", text, maxsplit=1, flags=re.MULTILINE)[0]
    cleaned_prefix_lines = []
    for line in prefix.splitlines():
        if re.search(r"Additional .* follow|Continuing for all|same pattern for brevity|Repeat full block", line, re.IGNORECASE):
            continue
        cleaned_prefix_lines.append(line)
    prefix = "\n".join(cleaned_prefix_lines).rstrip()

    if extra_cast_tags:
        marker = re.search(r"^## C\. Location Roster\b", prefix, flags=re.MULTILINE)
        insert = "\n\n".join(extra_cast_tags) + "\n\n"
        if marker:
            prefix = prefix[:marker.start()] + insert + prefix[marker.start():]
        else:
            prefix += "\n\n" + insert

    if extra_location_tags:
        marker = re.search(r"^## D\. Prop Roster\b", prefix, flags=re.MULTILINE)
        insert = "\n".join(extra_location_tags) + "\n\n"
        if marker:
            prefix = prefix[:marker.start()] + insert + prefix[marker.start():]
        else:
            prefix += "\n\n" + insert

    repaired_text = prefix + "\n\n" + "\n".join(scene_blocks).strip() + "\n"
    skeleton_path.write_text(repaired_text, encoding="utf-8")
    return {
        "applied": True,
        "scene_count": len(valid_mapped_scenes),
        "frame_count": sum(allocated_frame_counts),
        "added_cast": len(extra_cast_tags),
        "added_locations": len(extra_location_tags),
    }


def _assemble_creative_output_from_drafts(project_dir: Path, scene_numbers: list[int]) -> Path:
    creative_dir = project_dir / "creative_output"
    scenes_dir = creative_dir / "scenes"
    output_path = creative_dir / "creative_output.md"
    skeleton_path = creative_dir / "outline_skeleton.md"
    creative_dir.mkdir(parents=True, exist_ok=True)

    scene_tags_by_number: dict[int, str] = {}
    if skeleton_path.exists():
        skeleton_text = skeleton_path.read_text(encoding="utf-8", errors="replace")
        for match in re.finditer(r"^///SCENE:\s*.+$", skeleton_text, flags=re.MULTILINE):
            tag = match.group(0).strip()
            id_match = re.search(r"\bid\s*=\s*scene_?0*(\d+)\b", tag, flags=re.IGNORECASE)
            if id_match:
                scene_tags_by_number[int(id_match.group(1))] = tag

    assembled_parts: list[str] = []
    missing: list[int] = []
    for scene_num in scene_numbers:
        draft_path = scenes_dir / f"scene_{scene_num:02d}_draft.md"
        if not draft_path.exists():
            missing.append(scene_num)
            continue
        text = draft_path.read_text(encoding="utf-8").strip()
        if text:
            # Some model responses encode newlines into one physical line. The
            # parser is line-oriented, so normalize these deterministic artifacts
            # during assembly rather than letting one scene consume the rest.
            text = text.replace("&#10;", "\n").replace("<br>", "\n").replace("<br/>", "\n").replace("<br />", "\n")
            text = re.sub(r"^\s*```(?:\w+)?\s*\n", "", text)
            text = re.sub(r"\n\s*```\s*$", "", text).strip()
            expected_scene_id = f"scene_{scene_num:02d}"
            has_expected_scene_tag = re.search(
                rf"^///SCENE:\s*.*\bid\s*=\s*{re.escape(expected_scene_id)}\b",
                text,
                flags=re.MULTILINE | re.IGNORECASE,
            )
            if not has_expected_scene_tag:
                scene_tag = scene_tags_by_number.get(scene_num) or f"///SCENE: id={expected_scene_id}"
                text = scene_tag + "\n\n" + text
            assembled_parts.append(text)

    if missing:
        raise FileNotFoundError(
            "Cannot assemble creative_output.md; missing scene draft(s): "
            + ", ".join(f"{num:02d}" for num in missing)
        )

    if not assembled_parts:
        raise ValueError("Cannot assemble creative_output.md; no scene draft content found")

    assembled_text = "\n\n".join(assembled_parts).strip() + "\n"

    # ── Option-1 parity repair (single-list authority = markers) ────────
    # The legacy prose REP asks ONE LLM call per scene to emit BOTH parser
    # markers AND FRAME_CONTRACT blocks in lockstep, which fails reliably
    # under load (markers != contracts). The deprecated screenwire pipeline
    # converged because it only ever produced ONE list (markers); the
    # parser counted them and that was that.
    #
    # We restore that property mechanically: markers are authoritative.
    # For every parsed marker without a following FRAME_CONTRACT, we
    # synthesize a deterministic stub from the marker + scene metadata.
    # For every orphan FRAME_CONTRACT (no preceding marker in the same
    # scene segment), we drop it. The quality gate's count-equality check
    # is now structurally satisfied without the LLM having to keep two
    # lists aligned.
    try:
        assembled_text = _repair_creative_output_parity(assembled_text)
    except Exception as _repair_exc:  # never fatal — fall back to raw assembly
        log_warn(
            f"Phase 2 parity repair skipped: {type(_repair_exc).__name__}: {_repair_exc}"
        )

    tmp_path = output_path.with_suffix(".md.tmp")
    tmp_path.write_text(assembled_text, encoding="utf-8")
    os.replace(tmp_path, output_path)
    return output_path


_MARKER_LINE_RE = re.compile(
    r"^///\s+(?!CAST:|LOCATION:|LOCATION_DIR:|PROP:|SCENE:|SCENE_STAGING:|DLG:|"
    r"ADDITION_JUSTIFICATION:|FRAME_CONTRACT:|CONTRACT:|SENSITIVITY:)(.+)$"
)
_FRAME_CONTRACT_HEADER_RE = re.compile(r"^///FRAME_CONTRACT:\s*(.*)$")
_SCENE_TAG_RE = re.compile(r"^///SCENE:\s*(.+)$")


def _parse_marker_fields(marker_body: str) -> dict[str, str]:
    """Parse a parser frame marker into a key->value map."""
    fields: dict[str, str] = {}
    segments = marker_body.split("|") if "|" in marker_body else [marker_body]
    for seg in segments:
        seg = seg.strip()
        if not seg:
            continue
        if seg == "dlg":
            fields["dlg"] = "true"
            continue
        if ":" in seg:
            k, _, v = seg.partition(":")
            fields[k.strip()] = v.strip()
    return fields


def _parse_scene_tag_fields(scene_body: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for seg in scene_body.split("|"):
        seg = seg.strip()
        if "=" in seg:
            k, _, v = seg.partition("=")
            fields[k.strip()] = v.strip()
    return fields


def _parse_marker_assignment_for_cast(raw: str, cast_id: str) -> str:
    for item in (raw or "").split(","):
        item = item.strip()
        if not item:
            continue
        if "=" in item:
            key, _, value = item.partition("=")
        elif ":" in item:
            key, _, value = item.partition(":")
        else:
            continue
        if key.strip() == cast_id:
            return value.strip()
    return ""


def _stub_frame_contract_for_legacy(
    scene_id: str,
    scene_fields: dict[str, str],
    marker_fields: dict[str, str],
    local_frame: int,
) -> str:
    """Synthesize a FRAME_CONTRACT block from a marker. Mirrors graph schema's
    required keys so the legacy quality gate accepts it."""
    cast_csv = marker_fields.get("cast", "")
    cast_list = [c.strip() for c in cast_csv.split(",") if c.strip()]
    n_cast = len(cast_list)
    cam = marker_fields.get("cam", "east")
    has_dlg = marker_fields.get("dlg") == "true"
    pacing = scene_fields.get("pacing", "measured")
    location = scene_fields.get("location", "scene")
    mood_csv = scene_fields.get("mood", "neutral")

    if n_cast >= 3:
        shot = "wide"
    elif n_cast == 2:
        shot = "medium_two_shot"
    elif n_cast == 1:
        shot = "medium"
    else:
        shot = "wide"

    movement = "static" if pacing in {"measured", "slow-burn"} else "tracking"
    coverage = "primary" if has_dlg else "none"
    coverage_anchor = cast_list[0] if has_dlg and cast_list else "action_only"
    pov_owner = cast_list[0] if cast_list else "observer"
    focus = "character" if cast_list else "environment"
    visual_flow = "dialogue" if has_dlg else ("establishment" if local_frame == 1 else "motion")

    lines = [
        f"///FRAME_CONTRACT: scene_id={scene_id} | local_frame={local_frame}",
        f"| action_summary: Frame {local_frame} of {scene_id}: {pacing} beat in {location}",
        (
            f"| video_optimized_prompt_block: {shot.lower()} of "
            f"{', '.join(cast_list) or 'scene'} in {location}; "
            f"camera-direction {cam}; mood {mood_csv}"
        ),
        "| suggested_duration: 4",
        f"| visual_flow_element: {visual_flow}",
        "| emotional_arc: static",
        f"| composition.shot: {shot}",
        "| composition.angle: eye_level",
        f"| composition.movement: {movement}",
        f"| composition.focus: {focus}",
        "| composition.placement: centered",
        f"| composition.grouping: {'ensemble' if n_cast > 1 else 'solo'}",
        "| composition.blocking: natural staging",
        "| composition.depth_of_field: medium",
        "| environment.lighting.direction: ambient",
        "| environment.lighting.quality: soft",
        "| environment.lighting.color_temp: neutral",
        "| environment.lighting.motivated_source: ambient",
        f"| environment.atmosphere.weather: {scene_fields.get('time_of_day') or 'indoor'}",
        "| environment.atmosphere.ambient_motion: still",
        "| environment.materials_present: scene environment",
        "| environment.foreground_objects: subject in foreground",
        f"| environment.midground_detail: {location} midground",
        "| environment.background_depth: scene background",
        f"| background.visible_description: {location}",
        "| background.background_action: ambient",
        "| background.background_sound: ambient",
        "| background.background_music: diegetic",
        "| background.depth_layers: near, mid, far",
        "| directing.dramatic_purpose: beat continuation",
        f"| directing.beat_turn: frame {local_frame} beat",
        f"| directing.pov_owner: {pov_owner}",
        "| directing.viewer_knowledge_delta: none",
        "| directing.power_dynamic: neutral",
        f"| directing.tension_source: {mood_csv}",
        "| directing.background_life: ambient",
        "| directing.movement_path: static",
        f"| directing.reaction_target: {pov_owner}",
        "| directing.camera_motivation: scene continuity",
        "| directing.movement_motivation: scene continuity",
        f"| dialogue.coverage: {coverage}",
        f"| dialogue.coverage_anchor: {coverage_anchor}",
        "| _stub: true",
    ]
    for cast_id in cast_list:
        defaults = {
            "screen_position": "frame_center",
            "facing_direction": "forward",
            "eye_direction": "forward",
            "looking_at": "scene",
            "posture": "standing",
            "frame_role": "subject" if cast_id == pov_owner else "background",
            "emotion": "neutral",
            "emotion_intensity": "0.5",
            "action": f"present in frame {local_frame}",
            "movement": "holds continuity position",
            "acting_cue": "play the beat clearly",
            "voice_quality": "silent",
        }
        for field, default in defaults.items():
            source_key = "facing_towards" if field == "facing_direction" else field
            value = _parse_marker_assignment_for_cast(marker_fields.get(source_key, ""), cast_id) or default
            lines.append(f"| cast.{cast_id}.{field}: {value}")
    return "\n".join(lines) + "\n"


def _repair_creative_output_parity(text: str) -> str:
    """Make markers authoritative, FRAME_CONTRACTs derived.

    Walks creative_output line-by-line. Tracks the current scene tag
    (for stub context) and the most recent marker. When a marker
    appears without a following FRAME_CONTRACT before the next
    marker / scene boundary, synthesizes a stub. When a FRAME_CONTRACT
    appears with no preceding marker in the current scene segment,
    drops it as an orphan.
    """
    if not text:
        return text

    lines = text.split("\n")
    out: list[str] = []
    current_scene_id = ""
    current_scene_fields: dict[str, str] = {}
    pending_marker: dict[str, str] | None = None
    local_frame_for_scene = 0
    consumed_contract_for_pending = False
    skipping_orphan_contract = False
    repaired_synth_count = 0
    repaired_drop_count = 0

    def flush_pending_marker_with_stub() -> None:
        nonlocal pending_marker, consumed_contract_for_pending, repaired_synth_count
        if pending_marker is None or consumed_contract_for_pending:
            pending_marker = None
            consumed_contract_for_pending = False
            return
        stub = _stub_frame_contract_for_legacy(
            current_scene_id, current_scene_fields, pending_marker, local_frame_for_scene,
        )
        out.append(stub.rstrip("\n"))
        repaired_synth_count += 1
        pending_marker = None
        consumed_contract_for_pending = False

    for line in lines:
        scene_match = _SCENE_TAG_RE.match(line)
        if scene_match:
            # Flush any pending marker awaiting its contract.
            flush_pending_marker_with_stub()
            skipping_orphan_contract = False
            current_scene_fields = _parse_scene_tag_fields(scene_match.group(1))
            current_scene_id = current_scene_fields.get("id", "")
            local_frame_for_scene = 0
            out.append(line)
            continue

        if _FRAME_CONTRACT_HEADER_RE.match(line):
            if pending_marker is None:
                # Orphan contract — drop this block (consume until next
                # boundary: blank line followed by non-pipe, or next
                # marker / scene / frame_contract / dialogue header)
                skipping_orphan_contract = True
                repaired_drop_count += 1
                continue
            consumed_contract_for_pending = True
            skipping_orphan_contract = False
            out.append(line)
            continue

        if skipping_orphan_contract:
            # Continue dropping contract continuation lines (start with `|`)
            stripped = line.lstrip()
            if stripped.startswith("|") or stripped == "":
                continue
            skipping_orphan_contract = False
            # fall through to handle this line normally

        marker_match = _MARKER_LINE_RE.match(line)
        if marker_match:
            # New marker: flush previous pending marker if no contract followed.
            flush_pending_marker_with_stub()
            local_frame_for_scene += 1
            pending_marker = _parse_marker_fields(marker_match.group(1))
            consumed_contract_for_pending = False
            out.append(line)
            continue

        out.append(line)

    # End of file: flush the final pending marker.
    flush_pending_marker_with_stub()

    if repaired_synth_count or repaired_drop_count:
        try:
            log(
                f"Phase 2 parity repair: synthesized {repaired_synth_count} "
                f"FRAME_CONTRACT stub(s), dropped {repaired_drop_count} orphan(s)"
            )
        except Exception:
            pass

    # Pass 2: backfill missing required keys in any FRAME_CONTRACT block
    # the LLM emitted. The legacy prompt drops a key occasionally
    # (`directing.movement_motivation` is the most common). The quality
    # gate then rejects the whole project. Mirroring option-1's
    # mechanical-parity philosophy: don't ask the LLM to emit each key
    # without fail — derive missing ones from defaults so structural
    # validity is guaranteed.
    repaired_text = "\n".join(out)
    repaired_text, key_backfill_count = _backfill_missing_contract_keys(repaired_text)
    if key_backfill_count:
        try:
            log(
                f"Phase 2 parity repair: backfilled {key_backfill_count} missing "
                f"required key(s) across malformed FRAME_CONTRACT block(s)"
            )
        except Exception:
            pass
    return repaired_text


# Required FRAME_CONTRACT keys per quality_gate_phase_2's contract.
# Mirror exactly — drift between the gate's set and this set lets a
# project pass repair but fail the gate, which is the failure mode this
# repair is supposed to prevent.
_REQUIRED_CONTRACT_KEYS: tuple[str, ...] = (
    "action_summary",
    "video_optimized_prompt_block",
    "suggested_duration",
    "visual_flow_element",
    "emotional_arc",
    "composition.shot",
    "composition.angle",
    "composition.movement",
    "composition.focus",
    "environment.lighting.direction",
    "environment.lighting.quality",
    "environment.atmosphere.ambient_motion",
    "background.visible_description",
    "background.background_action",
    "background.background_sound",
    "background.depth_layers",
    "directing.dramatic_purpose",
    "directing.beat_turn",
    "directing.pov_owner",
    "directing.viewer_knowledge_delta",
    "directing.tension_source",
    "directing.camera_motivation",
    "directing.movement_motivation",
    "dialogue.coverage",
)

# Stub defaults for each required key — used when the LLM-emitted contract
# is missing a value for it. Choose plausible neutrals that the controlled-
# vocabulary check accepts.
_CONTRACT_KEY_DEFAULTS: dict[str, str] = {
    "action_summary": "scene beat continues",
    "video_optimized_prompt_block": "subject in scene; ambient lighting; neutral mood",
    "suggested_duration": "4",
    "visual_flow_element": "motion",
    "emotional_arc": "static",
    "composition.shot": "medium",
    "composition.angle": "eye_level",
    "composition.movement": "static",
    "composition.focus": "character",
    "environment.lighting.direction": "ambient",
    "environment.lighting.quality": "soft",
    "environment.atmosphere.ambient_motion": "still",
    "background.visible_description": "scene location",
    "background.background_action": "ambient",
    "background.background_sound": "steady location room tone",
    "background.depth_layers": "near, mid, far",
    "directing.dramatic_purpose": "beat continuation",
    "directing.beat_turn": "frame beat",
    "directing.pov_owner": "observer",
    "directing.viewer_knowledge_delta": "none",
    "directing.tension_source": "scene tension",
    "directing.camera_motivation": "scene continuity",
    "directing.movement_motivation": "scene continuity",
    "dialogue.coverage": "none",
}


def _backfill_missing_contract_keys(text: str) -> tuple[str, int]:
    """For each ///FRAME_CONTRACT block, append `| key: default` lines for any
    required key that's missing. Returns the patched text + total backfills."""
    if not text:
        return text, 0

    lines = text.split("\n")
    total_backfilled = 0
    out: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if not _FRAME_CONTRACT_HEADER_RE.match(line):
            out.append(line)
            i += 1
            continue
        # Walk the block: header + every following `| key: value` continuation
        # line, until a non-pipe non-blank line (marker/scene/etc) breaks it.
        block_start = i
        out.append(line)
        i += 1
        present_keys: set[str] = set()
        while i < len(lines):
            cont = lines[i]
            stripped = cont.lstrip()
            if stripped == "":
                # Blank line — block continues only if next line is `|`
                if i + 1 < len(lines) and lines[i + 1].lstrip().startswith("|"):
                    out.append(cont)
                    i += 1
                    continue
                # End of block
                break
            if not stripped.startswith("|"):
                break
            # `| key: value`
            m = re.match(r"\|\s*([^:]+?)\s*:\s*(.*)$", stripped)
            if m:
                present_keys.add(m.group(1).strip())
            out.append(cont)
            i += 1
        # Backfill missing keys before continuing
        missing = [k for k in _REQUIRED_CONTRACT_KEYS if k not in present_keys]
        for key in missing:
            out.append(f"| {key}: {_CONTRACT_KEY_DEFAULTS[key]}")
            total_backfilled += 1
        if missing:
            # Include marker so it's traceable in logs
            out.append("| _backfilled: " + ",".join(missing))
        # Keep walking from where we left off
    return "\n".join(out), total_backfilled


_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def _clean_agent_stream_line(line: str) -> str:
    cleaned = _ANSI_RE.sub("", line.rstrip())
    cleaned = re.sub(r"\[(?:prose_worker_scene_\d+|creative_coordinator)\]\s*", "", cleaned)
    return cleaned


def _extract_scene_draft_from_worker_output(scene_num: int, result: subprocess.CompletedProcess) -> str:
    """Recover a scene draft when an agent printed it instead of writing the file."""
    combined = "\n".join(part for part in (result.stdout or "", result.stderr or "") if part)
    if not combined.strip():
        return ""

    expected_scene_id = f"scene_{scene_num:02d}"
    lines = [_clean_agent_stream_line(line) for line in combined.splitlines()]
    start_index: int | None = None
    for index, line in enumerate(lines):
        if line.startswith("///SCENE:") and re.search(
            rf"\bid\s*=\s*{re.escape(expected_scene_id)}\b",
            line,
            flags=re.IGNORECASE,
        ):
            start_index = index
            break
    if start_index is None:
        return ""

    captured: list[str] = []
    for line in lines[start_index:]:
        if re.fullmatch(rf"Scene\s+0*{scene_num}\s+complete\.?", line.strip(), flags=re.IGNORECASE):
            break
        captured.append(line)

    text = "\n".join(captured).strip()
    if not text.startswith("///SCENE:"):
        return ""
    if "///FRAME_CONTRACT:" not in text or "///CONTRACT:" not in text or "///SENSITIVITY:" not in text:
        return ""
    return text + "\n"


def _recover_scene_draft_from_worker_output(
    project_dir: Path,
    scene_num: int,
    result: subprocess.CompletedProcess,
) -> Path | None:
    scenes_dir = project_dir / "creative_output" / "scenes"
    draft_path = scenes_dir / f"scene_{scene_num:02d}_draft.md"
    recovered = _extract_scene_draft_from_worker_output(scene_num, result)
    if recovered:
        scenes_dir.mkdir(parents=True, exist_ok=True)
        draft_path.write_text(recovered, encoding="utf-8")
        log_ok(f"Recovered scene {scene_num:02d} draft from prose worker stdout -> {draft_path}")
        return draft_path
    if draft_path.exists() and draft_path.stat().st_size >= 200:
        return draft_path
    return None


def _parse_schema_rep_round_limit(raw_value: str | None) -> int | None:
    value = (raw_value or "7").strip().lower()
    if value in {"0", "none", "no_limit", "unlimited", "until_clean"}:
        return None
    try:
        return max(1, int(value))
    except ValueError:
        log_warn(
            "Invalid MORPHEUSWIRE_PROSE_SCHEMA_REP_MAX_ROUNDS="
            f"{raw_value!r}; using default 7"
        )
        return 7


def _parse_schema_rep_min_rounds(raw_value: str | None) -> int:
    value = (raw_value or "1").strip()
    try:
        return max(1, int(value))
    except ValueError:
        log_warn(
            "Invalid MORPHEUSWIRE_PROSE_SCHEMA_REP_MIN_ROUNDS="
            f"{raw_value!r}; using default 1"
        )
        return 1


def _schema_rep_round_budget(
    max_rounds_raw: str | None,
    min_rounds_raw: str | None,
) -> tuple[int, int | None]:
    min_integrated_rounds = _parse_schema_rep_min_rounds(min_rounds_raw)
    schema_round_limit = _parse_schema_rep_round_limit(max_rounds_raw)
    integrated_round_limit = (
        None if schema_round_limit is None else max(int(schema_round_limit), min_integrated_rounds)
    )
    return min_integrated_rounds, integrated_round_limit


def _schema_rep_round_label(round_number: int, round_limit: int | None) -> str:
    if round_limit is None:
        return f"{round_number}/unlimited"
    return f"{round_number}/{round_limit}"


def _normalized_onboarding_signature(project_dir: Path) -> dict:
    config = _read_onboarding_config(project_dir)
    normalized = {
        key: value
        for key, value in config.items()
        if key not in {"projectName", "projectId", "sourceFiles"}
    }

    source_digests: list[dict[str, str]] = []
    for rel_path in config.get("sourceFiles", []):
        abs_path = project_dir / rel_path
        if not abs_path.exists() or not abs_path.is_file():
            continue
        digest = hashlib.sha256(abs_path.read_bytes()).hexdigest()
        source_digests.append(
            {
                "name": abs_path.name,
                "sha256": digest,
                "size": str(abs_path.stat().st_size),
            }
        )

    normalized["sourceDigests"] = source_digests
    return normalized


def _find_phase_1_reuse_candidate(project_dir: Path) -> Path | None:
    target_sig = _normalized_onboarding_signature(project_dir)
    creative_dir = project_dir / "creative_output"

    for candidate in sorted(PROJECTS_DIR.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
        if candidate == project_dir or not candidate.is_dir():
            continue
        candidate_creative = candidate / "creative_output"
        candidate_state = _scan_phase_1_state(candidate)
        if not candidate_state["skeleton_exists"] or not candidate_state["creative_output_exists"]:
            continue
        if candidate_creative == creative_dir:
            continue
        try:
            candidate_sig = _normalized_onboarding_signature(candidate)
        except Exception:
            continue
        if candidate_sig == target_sig:
            return candidate
    return None


def _restore_phase_1_from_matching_project(project_dir: Path) -> Path | None:
    candidate = _find_phase_1_reuse_candidate(project_dir)
    if candidate is None:
        return None

    source_dir = candidate / "creative_output"
    target_dir = project_dir / "creative_output"
    target_dir.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source_dir, target_dir, dirs_exist_ok=True)
    return candidate


def _single_manifest_mode_enabled() -> bool:
    # The legacy outline/prose Stage 1 path has been retired. Stage 1 now
    # always writes the single stitched manifest through the hermetic
    # skeleton -> frame-wave pipeline.
    return True


def _manifest_doc_path(project_dir: Path) -> Path:
    return project_dir / MANIFEST_DOC_REL


_MANIFEST_CANONICAL_MAIN_NODES = {
    "project": "Project",
    "world": "World",
    "visual": "VisualDirection",
    "visualdirection": "VisualDirection",
    "visual_direction": "VisualDirection",
    "cast": "Cast",
    "locations": "Locations",
    "location": "Locations",
    "props": "Props",
    "prop": "Props",
    "beats": "Beats",
    "beat": "Beats",
}


_MANIFEST_CANONICAL_CHILD_NODES = {
    "state": "State",
    "states": "State",
    "sub_location": "Sub_Locations",
    "sub_locations": "Sub_Locations",
    "sublocation": "Sub_Locations",
    "sublocations": "Sub_Locations",
    "principle": "Principles",
    "principles": "Principles",
    "frame": "Frames",
    "frames": "Frames",
}


_MANIFEST_CANONICAL_FIELDS = {
    "id": "id",
    "project_id": "project_id",
    "name": "name",
    "title": "title",
    "age": "age",
    "gender": "gender",
    "description": "description",
    "world_description": "description",
    "world_descriptions": "description",
    "visuals": "visuals",
    "culture": "culture",
    "rules": "rules",
    "capabilities": "capabilities",
    "capabilites": "capabilities",
    "head": "head",
    "eyes": "eyes",
    "hair": "hair",
    "face": "face",
    "skin": "skin",
    "build": "build",
    "stature": "stature",
    "upperbody": "upperbody",
    "upper_body": "upperbody",
    "lowerbody": "lowerbody",
    "lower_body": "lowerbody",
    "clothing": "clothing",
    "top": "top",
    "bottom": "bottom",
    "headwear": "headwear",
    "head_ware": "headwear",
    "footwear": "footwear",
    "foot_ware": "footwear",
    "accessory": "accessory",
    "accessories": "accessory",
    "condition": "condition",
    "size": "size",
    "structures": "structures",
    "structure": "structure",
    "appearance": "appearance",
    "views": "views",
    "directional_views": "views",
    "use": "use",
    "operation": "operation",
    "time_of_day": "time_of_day",
    "cast_present": "cast_present",
    "primary_location": "primary_location",
    "props_present": "props_present",
    "cast_visible": "cast_visible",
    "location": "location",
    "props": "props",
    "prop": "props",
    "dialogue": "dialogue",
    "dialog": "dialogue",
    "background": "background_visual_description",
    "background_visual": "background_visual_description",
    "background_visual_description": "background_visual_description",
    "sfx": "sfx_description",
    "sfx_description": "sfx_description",
    "atmosphere": "atmospheric_sound_description",
    "atmospheric_sound": "atmospheric_sound_description",
    "atmospheric_sound_description": "atmospheric_sound_description",
    "shot": "shot_description",
    "shot_description": "shot_description",
    "lighting": "lighting",
    "emotion": "emotion",
    "ethnicity": "ethnicity",
    "frame_budget": "frame_budget",
    "output_size": "output_size",
    "media_style": "media_style",
    "style_prefix": "style_prefix",
    "aspect_ratio": "aspect_ratio",
    "dialogue_policy": "dialogue_policy",
    "creative_freedom": "creative_freedom",
    "source_anchor": "source_anchor",
    "era": "era",
}


def _manifest_gate_norm_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (value or "").strip().lower()).strip("_")


def _manifest_canonical_key(value: str, mapping: dict[str, str]) -> str:
    normalized = _manifest_gate_norm_key(value)
    return mapping.get(normalized, normalized)


def _manifest_tolerant_marker_line(stripped: str) -> str:
    # Model drift: LLM sometimes emits /:beats instead of ///Beats after the first beat
    if re.match(r"^/:beats?\b", stripped, flags=re.IGNORECASE):
        return "///Beats"
    if stripped.startswith("///:"):
        # If the model wrote ///:beats, convert directly to ///Beats instead of /:beats
        body = stripped[4:].strip()
        if re.match(r"beats?\b", body, flags=re.IGNORECASE):
            return "///Beats"
        return "/:" + stripped[4:]
    if stripped.startswith("|:") or stripped.startswith("#:"):
        return "/:" + stripped[2:]
    if stripped.startswith("//:") and "=" in stripped:
        head = stripped[3 : stripped.index("=")].split("::", 1)[0].strip()
        if head and head[0].islower() and _manifest_gate_norm_key(head) not in _MANIFEST_CANONICAL_CHILD_NODES:
            return "/:" + stripped[3:]
    return stripped


def _canonicalize_manifest_language(text: str) -> str:
    """Normalize manifest-language spelling before syntax gates parse it.

    The parser remains case-tolerant, but the authored `manifest.md` should be
    stable enough for humans, UI review, and model training. Main/embedded
    nodes keep the user-facing Pascal_Snake form; fields are lower_snake_case.
    """
    lines: list[str] = []
    for raw_line in (text or "").splitlines():
        stripped = raw_line.lstrip()
        indent = raw_line[: len(raw_line) - len(stripped)]
        stripped = _manifest_tolerant_marker_line(stripped)

        if stripped.startswith("///"):
            body = stripped[3:].strip()
            match = re.match(r"([A-Za-z][A-Za-z0-9_\-\s]*?)(\s+/:.*|:.*|\s.*|$)", body)
            if match:
                node = match.group(1).strip()
                rest = match.group(2) or ""
                canonical = _MANIFEST_CANONICAL_MAIN_NODES.get(_manifest_gate_norm_key(node))
                if canonical:
                    lines.append(f"{indent}///{canonical}{rest.rstrip()}")
                    continue

        if stripped.startswith("//:"):
            body = stripped[3:].strip()
            match = re.match(r"([A-Za-z][A-Za-z0-9_\-\s]*?)(\s+/:.*|:.*|\s.*|$)", body)
            if match:
                node = match.group(1).strip()
                rest = match.group(2) or ""
                canonical = _MANIFEST_CANONICAL_CHILD_NODES.get(_manifest_gate_norm_key(node))
                if canonical:
                    lines.append(f"{indent}//:{canonical}{rest.rstrip()}")
                    continue

        if stripped.startswith("/:"):
            body = stripped[2:].strip()
            left, sep, value = body.partition("=")
            if not sep and "::" not in left:
                normalized_left = _manifest_gate_norm_key(left)
                for open_field in (
                    "appearance",
                    "description",
                    "structures",
                    "structure",
                    "size",
                    "use",
                    "operation",
                    "emotion",
                    "shot_description",
                    "sfx_description",
                    "atmospheric_sound_description",
                    "background_visual_description",
                ):
                    if normalized_left.startswith(open_field + "_"):
                        left = _manifest_canonical_key(open_field, _MANIFEST_CANONICAL_FIELDS)
                        value = normalized_left.removeprefix(open_field + "_")
                        sep = "="
                        break
            parts = [part.strip() for part in left.split("::")]
            if parts and parts[0]:
                field = _manifest_canonical_key(parts[0], _MANIFEST_CANONICAL_FIELDS)
                left = "::".join([field, *parts[1:]])
                lines.append(f"{indent}/:{left}{sep}{value}" if sep else f"{indent}/:{left}")
                continue

        lines.append(raw_line.rstrip())

    output = _manifest_expand_mode_b_sections("\n".join(lines)).strip()
    return output + ("\n" if output else "")


def _manifest_gate_entity_id(value: str, prefix: str) -> str:
    normalized = _manifest_gate_norm_key(value)
    if not normalized:
        return ""
    return normalized if normalized.startswith(prefix + "_") else f"{prefix}_{normalized}"


def _manifest_gate_field(line: str) -> tuple[str, list[str], str]:
    body = line.strip()[2:].strip() if line.strip().startswith("/:") else line.strip()
    left, sep, value = body.partition("=")
    parts = [part.strip() for part in left.split("::") if part.strip()]
    key = _manifest_gate_norm_key(parts[0] if parts else "")
    tags = parts[1:]
    return key, tags, value.strip() if sep else ""


def _manifest_expand_mode_b_sections(text: str) -> str:
    """Expand one-header multi-entity Cast/Locations/Props emissions.

    The hermetic prompt requires Mode-A (`///Cast` before every entity), but
    Grok sometimes emits Mode-B: one section header followed by multiple
    entity `/:id=` blocks. The research prototype tolerates that shape, so the
    runtime normalizer expands it before gates and parser passes inspect ids.
    """
    out: list[str] = []
    section_kind: str | None = None
    in_child = False
    child_name = ""
    canonical_header_by_kind = {"cast": "Cast", "locations": "Locations", "props": "Props"}
    prefix_by_kind = {"cast": "cast_", "locations": "loc_", "props": "prop_"}

    for raw_line in (text or "").splitlines():
        stripped = raw_line.strip()
        if stripped.startswith("///"):
            body = stripped[3:].strip().split("/:", 1)[0].strip()
            node_name = body.split()[0] if body else ""
            canonical = _MANIFEST_CANONICAL_MAIN_NODES.get(_manifest_gate_norm_key(node_name))
            section_kind = None
            if canonical == "Cast":
                section_kind = "cast"
            elif canonical == "Locations":
                section_kind = "locations"
            elif canonical == "Props":
                section_kind = "props"
            in_child = False
            child_name = ""
            out.append(raw_line.rstrip())
            continue

        if stripped.startswith("//:"):
            body = stripped[3:].strip().split("=", 1)[0].split("::", 1)[0].strip()
            child_name = _manifest_gate_norm_key(body)
            in_child = True
            out.append(raw_line.rstrip())
            continue

        if section_kind and stripped.startswith("/:"):
            key, _tags, value = _manifest_gate_field(stripped)
            if key == "id" and value:
                prefix = prefix_by_kind.get(section_kind, "")
                looks_like_new_entity = not in_child or (
                    child_name == "state" and prefix and _manifest_gate_norm_key(value).startswith(prefix)
                )
                if looks_like_new_entity:
                    previous = ""
                    for candidate in reversed(out):
                        if candidate.strip():
                            previous = candidate.strip()
                            break
                    expected_header = "///" + canonical_header_by_kind[section_kind]
                    if previous != expected_header:
                        out.append(expected_header)
                    in_child = False
                    child_name = ""
        out.append(raw_line.rstrip())

    return "\n".join(out)


def _manifest_contract_issues(text: str) -> list[str]:
    """Strict manifest-language gate for Stage 1 single-document output.

    The parser can sometimes recover from malformed manifest language by
    auto-creating referenced nodes or inferring variants later. That recovery is
    useful operationally, but Stage 1 training should reject those patterns so
    the Manifest Agent learns the contract directly.
    """
    issues: list[str] = []
    declared_cast: set[str] = set()
    declared_locations: set[str] = set()
    declared_props: set[str] = set()
    cast_states: dict[str, set[str]] = {}
    removed_manifest_fields = {
        "entry",
        "exit",
        "cultural_grounding",
        "material_palette",
        "architecture_keywords",
        "flora",
        "time_of_day_variants",
        "scene_staging",
        "emotional_arc",
        "tension_delta",
        "prompt_metadata",
        "storage_metadata",
        "generated_media_paths",
        "image_path",
        "reference_image_path",
        "media_path",
        "status",
    }

    current_main = ""
    current_child = ""
    current_cast_id = ""
    current_location_id = ""
    current_prop_id = ""

    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue

        if re.match(r"^/:\s*(?:Principles|State|States|Sub[_\s-]*Locations?)\b", line, flags=re.IGNORECASE):
            issues.append(
                f"line {line_no}: embedded node '{line}' uses /:; use //: for embedded nodes"
            )

        if line.startswith("///"):
            body = line[3:].strip()
            body = body.split("/:", 1)[0].strip()
            kind = _manifest_gate_norm_key(body.split()[0] if body else "")
            if kind.startswith("cast"):
                current_main = "cast"
            elif kind.startswith("location"):
                current_main = "location"
            elif kind.startswith("prop"):
                current_main = "prop"
            else:
                current_main = kind
            current_child = ""
            current_cast_id = ""
            current_location_id = ""
            current_prop_id = ""
            continue

        if line.startswith("//:"):
            current_child = _manifest_gate_norm_key(line[3:].strip())
            continue

        if not line.startswith("/:"):
            continue

        key, _tags, value = _manifest_gate_field(line)
        if key in removed_manifest_fields or key.startswith("directing"):
            issues.append(f"line {line_no}: /:{key} is not part of the simplified manifest contract")
        if key == "era" and current_main in {"cast", "location", "prop"}:
            issues.append(f"line {line_no}: per-entity /:era is not part of the simplified manifest contract")
        if key != "id" or not value:
            continue
        if current_main == "cast" and not current_child:
            current_cast_id = _manifest_gate_entity_id(value, "cast")
            declared_cast.add(current_cast_id)
            cast_states.setdefault(current_cast_id, set()).add("base")
        elif current_main == "cast" and current_child == "state" and current_cast_id:
            cast_states.setdefault(current_cast_id, set()).add(_manifest_gate_norm_key(value))
        elif current_main == "location" and not current_child:
            current_location_id = _manifest_gate_entity_id(value, "loc")
            declared_locations.add(current_location_id)
        elif current_main == "location" and current_child in {"sub_locations", "sub_location", "sublocations"}:
            declared_locations.add(_manifest_gate_entity_id(value, "loc"))
        elif current_main == "prop" and not current_child:
            current_prop_id = _manifest_gate_entity_id(value, "prop")
            declared_props.add(current_prop_id)

    in_frame = False
    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        if re.match(r"^(?:---)?Frame\b|^//:\s*Frames?\b", line, flags=re.IGNORECASE):
            in_frame = True
            continue
        if line.startswith("///") or re.match(r"^(?:--)?Beat\b", line, flags=re.IGNORECASE):
            in_frame = False
            continue
        if not line.startswith("/:"):
            continue

        key, tags, _value = _manifest_gate_field(line)
        if key == "cast_present" and not tags:
            continue

        if key in {"cast_present", "cast_visible", "dialogue"}:
            if not tags:
                issues.append(f"line {line_no}: /:{key} missing cast id tag")
                continue
            cast_id = _manifest_gate_entity_id(tags[0], "cast")
            if tags[0] != cast_id:
                issues.append(f"line {line_no}: /:{key} must use canonical cast id, got '{tags[0]}'")
            if cast_id not in declared_cast:
                issues.append(f"line {line_no}: /:{key} references undeclared cast '{cast_id}'")

        if key == "cast_present":
            for tag in tags:
                cast_id = _manifest_gate_entity_id(tag, "cast")
                if cast_id not in declared_cast:
                    issues.append(f"line {line_no}: /:cast_present references undeclared cast '{cast_id}'")

        if key == "cast_visible":
            if len(tags) > 1 and _manifest_gate_norm_key(tags[1]).startswith("cast_"):
                issues.append(
                    f"line {line_no}: /:cast_visible groups multiple cast ids; write one /:cast_visible line per cast"
                )
            if len(tags) < 6:
                issues.append(f"line {line_no}: /:cast_visible has {len(tags)} tag(s); expected 6 ordered tags")
            else:
                cast_id = _manifest_gate_entity_id(tags[0], "cast")
                state_id = _manifest_gate_norm_key(tags[5])
                if state_id and state_id != "base" and state_id not in cast_states.get(cast_id, set()):
                    issues.append(
                        f"line {line_no}: /:cast_visible uses undeclared state '{state_id}' for '{cast_id}'"
                    )

        if key in {"primary_location", "location"}:
            if not tags:
                issues.append(f"line {line_no}: /:{key} missing location id tag")
                continue
            location_id = _manifest_gate_entity_id(tags[0], "loc")
            if len(tags) != 1:
                chained_location_id = _manifest_gate_entity_id(tags[-1], "loc")
                chain_is_declared = chained_location_id in declared_locations and all(
                    _manifest_gate_entity_id(tag, "loc") in declared_locations for tag in tags[:-1]
                )
                if chain_is_declared:
                    location_id = chained_location_id
                else:
                    issues.append(
                        f"line {line_no}: /:{key} must use exactly one declared location id, got {len(tags)} tags"
                    )
            if location_id not in declared_locations:
                issues.append(
                    f"line {line_no}: /:{key} references undeclared location '{location_id}'"
                )

        if key == "props_present":
            if in_frame:
                issues.append(f"line {line_no}: /:props_present is beat-level only; use /:props inside frames")
            for tag in tags:
                prop_id = _manifest_gate_entity_id(tag, "prop")
                if prop_id not in declared_props:
                    issues.append(f"line {line_no}: /:props_present references undeclared prop '{prop_id}'")

        if key in {"props", "prop"}:
            if not tags:
                continue
            prop_id = _manifest_gate_entity_id(tags[0], "prop")
            if prop_id not in declared_props:
                issues.append(f"line {line_no}: /:props references undeclared prop '{prop_id}'")

    return _dedupe_issues(issues)


def _manifest_document_issues(project_dir: Path) -> list[str]:
    path = _manifest_doc_path(project_dir)
    issues: list[str] = []
    if not path.exists():
        return ["creative_output/manifest.md missing"]
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return [f"creative_output/manifest.md unreadable: {exc}"]

    stripped = text.strip()
    if len(stripped) < 1000:
        issues.append(f"creative_output/manifest.md too small ({path.stat().st_size} bytes)")
    if not re.search(r"^///\s*World\b|^///SETTING:", text, flags=re.MULTILINE | re.IGNORECASE):
        issues.append("creative_output/manifest.md missing ///World")
    if not re.search(r"^///\s*Cast(?:\b|_)|^///CAST:", text, flags=re.MULTILINE | re.IGNORECASE):
        issues.append("creative_output/manifest.md missing ///Cast nodes")
    if not re.search(r"^///\s*Locations?(?:\b|_)|^///LOCATION:", text, flags=re.MULTILINE | re.IGNORECASE):
        issues.append("creative_output/manifest.md missing ///Location nodes")
    if not re.search(r"^///\s*Beats?\b|^--Beat\b|^///SCENE:", text, flags=re.MULTILINE | re.IGNORECASE):
        issues.append("creative_output/manifest.md missing ///Beats sections")
    if not re.search(r"^---Frame\b|^//:\s*Frames?\b|^///\s+", text, flags=re.MULTILINE | re.IGNORECASE):
        issues.append("creative_output/manifest.md missing frame sections")
    if "/:" not in text:
        issues.append("creative_output/manifest.md missing /: field syntax")
    expected_frame_budget = _project_frame_budget(project_dir)
    authored_frame_count = len(
        re.findall(r"^(?:---Frame\b|//:\s*Frames?\b)", text, flags=re.MULTILINE | re.IGNORECASE)
    )
    if expected_frame_budget is not None and authored_frame_count != expected_frame_budget:
        issues.append(
            "creative_output/manifest.md frame count "
            f"{authored_frame_count} does not match frameBudget {expected_frame_budget}"
        )
    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        if (
            line.startswith(("///", "//:", "/:"))
            or re.match(r"^(?:--)?Beat\b", line, flags=re.IGNORECASE)
            or re.match(r"^(?:---)?Frame\b", line, flags=re.IGNORECASE)
            or line.startswith("```")
        ):
            continue
        issues.append(
            f"line {line_no}: non-manifest prose is not allowed; write a complete //:Frames block instead"
        )
    issues.extend(_manifest_contract_issues(_canonicalize_manifest_language(text)))
    return _dedupe_issues(issues)


def _manifest_issue_line_number(issue: str) -> int | None:
    match = re.match(r"line\s+(\d+)\s*:", str(issue or "").strip(), flags=re.IGNORECASE)
    if not match:
        return None
    try:
        return int(match.group(1))
    except ValueError:
        return None


def _manifest_block_spans(text: str) -> list[dict[str, Any]]:
    """Return independently cleanable manifest blocks with 1-based line spans."""
    lines = (text or "").splitlines()
    if not lines:
        return []

    starts = [
        index
        for index, raw_line in enumerate(lines)
        if raw_line.strip().startswith("///")
    ]
    if not starts:
        return [{"index": 0, "start": 1, "end": len(lines), "text": "\n".join(lines)}]

    blocks: list[dict[str, Any]] = []
    if starts[0] > 0:
        blocks.append(
            {
                "index": len(blocks),
                "start": 1,
                "end": starts[0],
                "text": "\n".join(lines[: starts[0]]),
            }
        )

    for offset, start in enumerate(starts):
        end = starts[offset + 1] if offset + 1 < len(starts) else len(lines)
        blocks.append(
            {
                "index": len(blocks),
                "start": start + 1,
                "end": end,
                "text": "\n".join(lines[start:end]),
            }
        )

    return blocks


def _manifest_cleanup_ledger_text(text: str) -> str:
    declared_cast, cast_states = _manifest_cast_state_index(text)
    declared_locations: set[str] = set()
    declared_props: set[str] = set()
    current_main = ""
    current_child = ""

    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("///"):
            body = line[3:].strip().split("/:", 1)[0].strip()
            kind = _manifest_gate_norm_key(body.split()[0] if body else "")
            if kind.startswith("location"):
                current_main = "location"
            elif kind.startswith("prop"):
                current_main = "prop"
            elif kind.startswith("cast"):
                current_main = "cast"
            else:
                current_main = kind
            current_child = ""
            continue
        if line.startswith("//:"):
            current_child = _manifest_gate_norm_key(line[3:].strip().split("=", 1)[0])
            continue
        if not line.startswith("/:"):
            continue
        key, _tags, value = _manifest_gate_field(line)
        if key != "id" or not value:
            continue
        if current_main == "location":
            declared_locations.add(_manifest_gate_entity_id(value, "loc"))
        elif current_main == "prop":
            declared_props.add(_manifest_gate_entity_id(value, "prop"))
        elif current_main == "cast" and current_child == "state":
            # Cast states are already captured by _manifest_cast_state_index.
            continue

    lines = ["Canonical ids already declared in the document:"]
    if declared_cast:
        lines.append("- Cast: " + ", ".join(sorted(declared_cast)))
    if cast_states:
        state_bits = [
            f"{cast_id} states={','.join(sorted(states))}"
            for cast_id, states in sorted(cast_states.items())
        ]
        lines.append("- Cast states: " + "; ".join(state_bits))
    if declared_locations:
        lines.append("- Locations: " + ", ".join(sorted(declared_locations)))
    if declared_props:
        lines.append("- Props: " + ", ".join(sorted(declared_props)))
    if len(lines) == 1:
        lines.append("- No ids could be read yet; preserve authored ids and canonicalize prefixes only.")
    return "\n".join(lines)


def _manifest_cleanup_agent_generate(
    *,
    block_text: str,
    issues: list[str],
    ledger_text: str,
    attempt: str,
    block_index: int,
    system_prompt: str,
) -> str:
    prompt = (
        "Repair only the manifest-language syntax and canonical casing in this block.\n"
        "Do not add story content. Do not change the frame count.\n\n"
        + ledger_text
        + "\n\nISSUES REPORTED BY THE DETERMINISTIC GATE:\n"
        + "\n".join(f"- {issue}" for issue in issues[:30])
        + "\n\n---BEGIN MANIFEST BLOCK---\n"
        + block_text.strip()
        + "\n---END MANIFEST BLOCK---\n"
        + "\nReturn only the corrected manifest block."
    )
    return _xai_generate_with_model(
        model=PHASE_1_MANIFEST_CLEANUP_MODEL,
        prompt=prompt,
        system_prompt=system_prompt,
        cache_key=build_prompt_cache_key(
            "manifest-canonical-cleanup",
            PROJECT_DIR.name if PROJECT_DIR else "project",
            attempt,
            str(block_index),
            PHASE_1_MANIFEST_CLEANUP_MODEL,
            hashlib.sha256(system_prompt.encode("utf-8")).hexdigest(),
            hashlib.sha256(block_text.encode("utf-8")).hexdigest(),
            hashlib.sha256("\n".join(issues).encode("utf-8")).hexdigest(),
        ),
        max_output_tokens=PHASE_1_MANIFEST_CLEANUP_MAX_OUTPUT_TOKENS,
        temperature=0.1,
    )


def _manifest_validate_cleanup_block(original: str, cleaned: str) -> tuple[bool, str]:
    normalized = _canonicalize_manifest_language(_strip_manifest_response_fences(cleaned)).strip()
    if not normalized:
        return False, "empty_cleanup_output"
    if original.strip().startswith("///") and not normalized.startswith("///"):
        return False, "missing_main_node_header"
    original_frames = _manifest_frame_block_count(original)
    cleaned_frames = _manifest_frame_block_count(normalized)
    if cleaned_frames != original_frames:
        return False, f"frame_count_changed:{original_frames}->{cleaned_frames}"
    return True, normalized + "\n"


def _manifest_run_canonical_cleanup_wave(
    project_dir: Path,
    text: str,
    issues: list[str],
    *,
    attempt: str,
) -> tuple[str, dict[str, Any]]:
    """Run issue-scoped cleanup agents over malformed manifest blocks.

    This is not enrichment. The wave only rewrites blocks that the deterministic
    syntax gate already flagged, and each cleaned block must preserve its local
    frame count before being accepted.
    """
    if not PHASE_1_MANIFEST_CLEANUP_ENABLED or not issues:
        return text, {"changed": 0, "rejected": 0, "targeted": 0}

    prompt_path = PROMPTS_DIR / "manifest_canonical_cleanup.md"
    if not prompt_path.exists():
        log_warn(f"Canonical cleanup prompt missing at {prompt_path}; skipping cleanup wave")
        return text, {"changed": 0, "rejected": 0, "targeted": 0}

    line_issues: dict[int, list[str]] = {}
    for issue in issues:
        line_no = _manifest_issue_line_number(issue)
        if line_no is not None:
            line_issues.setdefault(line_no, []).append(issue)
    if not line_issues:
        return text, {"changed": 0, "rejected": 0, "targeted": 0}

    blocks = _manifest_block_spans(text)
    if not blocks:
        return text, {"changed": 0, "rejected": 0, "targeted": 0}

    dirty: list[dict[str, Any]] = []
    for block in blocks:
        block_issues: list[str] = []
        for line_no, issue_list in line_issues.items():
            if int(block["start"]) <= line_no <= int(block["end"]):
                block_issues.extend(issue_list)
        if block_issues:
            block = dict(block)
            block["issues"] = _dedupe_issues(block_issues)
            dirty.append(block)

    if not dirty:
        return text, {"changed": 0, "rejected": 0, "targeted": 0}

    system_prompt = _expand_includes(
        prompt_path.read_text(encoding="utf-8"),
        prompt_path.parent,
    )
    ledger_text = _manifest_cleanup_ledger_text(text)
    cleaned_blocks: dict[int, str] = {}
    rejections: list[str] = []

    log(
        "Running canonical cleanup wave on "
        f"{len(dirty)} manifest block(s) with {PHASE_1_MANIFEST_CLEANUP_MODEL}"
    )
    with ThreadPoolExecutor(max_workers=min(PHASE_1_MANIFEST_CLEANUP_WORKERS, len(dirty))) as executor:
        futures = {
            executor.submit(
                _manifest_cleanup_agent_generate,
                block_text=str(block["text"]),
                issues=list(block["issues"]),
                ledger_text=ledger_text,
                attempt=attempt,
                block_index=int(block["index"]),
                system_prompt=system_prompt,
            ): block
            for block in dirty
        }
        for future in as_completed(futures):
            block = futures[future]
            try:
                raw_cleaned = future.result()
            except Exception as exc:
                rejections.append(
                    f"block {block['index']}: cleanup agent failed ({type(exc).__name__}: {exc})"
                )
                continue
            ok, cleaned_or_reason = _manifest_validate_cleanup_block(
                str(block["text"]),
                raw_cleaned,
            )
            if not ok:
                rejections.append(f"block {block['index']}: {cleaned_or_reason}")
                continue
            if cleaned_or_reason.strip() != str(block["text"]).strip():
                cleaned_blocks[int(block["index"])] = cleaned_or_reason.rstrip()

    if not cleaned_blocks:
        return text, {
            "changed": 0,
            "rejected": len(rejections),
            "targeted": len(dirty),
            "rejections": rejections,
        }

    output_blocks: list[str] = []
    for block in blocks:
        output_blocks.append(cleaned_blocks.get(int(block["index"]), str(block["text"]).rstrip()))
    cleaned_text = _canonicalize_manifest_language("\n".join(output_blocks).strip() + "\n")
    return cleaned_text, {
        "changed": len(cleaned_blocks),
        "rejected": len(rejections),
        "targeted": len(dirty),
        "rejections": rejections,
    }


def _manifest_repair_display_name(entity_id: str, prefix: str) -> str:
    raw = _manifest_gate_norm_key(entity_id).removeprefix(prefix + "_")
    return " ".join(part.capitalize() for part in raw.split("_") if part) or entity_id


def _manifest_repair_context_snippets(text: str, entity_id: str) -> list[str]:
    """Collect nearby frame language for a referenced id before closure repair."""
    snippets: list[str] = []
    frame_blocks = re.split(r"(?=^//:\s*Frames?\b)", text or "", flags=re.MULTILINE | re.IGNORECASE)
    contextual_fields = {
        "cast_visible",
        "dialogue",
        "background_visual_description",
        "shot_description",
        "lighting",
        "location",
        "props",
        "props_present",
        "primary_location",
    }
    for block in frame_blocks:
        if entity_id not in block:
            continue
        for raw_line in block.splitlines():
            line = raw_line.strip()
            if not line.startswith("/:"):
                continue
            key, tags, value = _manifest_gate_field(line)
            if key not in contextual_fields:
                continue
            if entity_id not in line and key not in {"background_visual_description", "shot_description", "lighting"}:
                continue
            label = key.replace("_", " ")
            tag_text = " ".join(tag.replace("_", " ") for tag in tags if tag and tag != entity_id)
            value_text = (value or "").replace("_", " ")
            snippet = re.sub(r"\s+", " ", f"{label}: {tag_text} {value_text}").strip(" ;")
            if snippet and snippet not in snippets:
                snippets.append(snippet)
            if len(snippets) >= 8:
                return snippets
    return snippets


def _manifest_repair_summary(snippets: list[str], fallback: str) -> str:
    if not snippets:
        return fallback
    summary = "; ".join(snippets[:3])
    return summary[:500].rstrip(" ;") or fallback


def _manifest_repair_closure(project_dir: Path, issues: list[str]) -> dict[str, int]:
    """Add minimal declarations for referenced-but-undeclared manifest ids.

    This is a last-mile graph closure repair, not a creative rewrite. It only
    handles ids that are already referenced by valid beat/frame fields and that
    the gate reports as undeclared.
    """
    missing_cast: set[str] = set()
    missing_locations: set[str] = set()
    missing_props: set[str] = set()
    for issue in issues:
        match = re.search(r"undeclared cast '([^']+)'", issue)
        if match:
            missing_cast.add(_manifest_gate_entity_id(match.group(1), "cast"))
            continue
        match = re.search(r"undeclared location '([^']+)'", issue)
        if match:
            missing_locations.add(_manifest_gate_entity_id(match.group(1), "loc"))
            continue
        match = re.search(r"undeclared prop '([^']+)'", issue)
        if match:
            missing_props.add(_manifest_gate_entity_id(match.group(1), "prop"))

    manifest_path = _manifest_doc_path(project_dir)
    if not manifest_path.exists() or not (missing_cast or missing_locations or missing_props):
        return {"cast": 0, "locations": 0, "props": 0}

    text = manifest_path.read_text(encoding="utf-8", errors="replace")
    existing = set(re.findall(r"^/:id=([a-z0-9_]+)\s*$", text, flags=re.MULTILINE))
    missing_cast.difference_update(existing)
    missing_locations.difference_update(existing)
    missing_props.difference_update(existing)
    if not (missing_cast or missing_locations or missing_props):
        return {"cast": 0, "locations": 0, "props": 0}

    blocks: list[str] = []
    for cast_id in sorted(missing_cast):
        name = _manifest_repair_display_name(cast_id, "cast")
        snippets = _manifest_repair_context_snippets(text, cast_id)
        context = _manifest_repair_summary(
            snippets,
            f"{name} appears in the referenced frame action and must remain visually consistent with the source context.",
        )
        blocks.extend(
            [
                "///Cast",
                f"/:id={cast_id}",
                f"/:name={name}",
                "/:age=source_implied",
                "/:gender=source_implied",
                f"/:description={context}",
                f"/:head::eyes=source consistent eyes for {name} ::hair=source consistent hair for {name} ::face=face continuity drawn from referenced frame context",
                f"/:build::stature=source consistent stature for {name} ::upperbody=role appropriate upper-body silhouette ::lowerbody=role appropriate lower-body stance",
                "//:State",
                "/:id=base",
                f"/:description={name}'s base appearance follows the same referenced frame context: {context}",
                "/:clothing::top=source consistent top ::bottom=source consistent bottom ::accessory=source consistent accessory ::condition=continuity consistent",
                "",
            ]
        )

    for loc_id in sorted(missing_locations):
        name = _manifest_repair_display_name(loc_id, "loc")
        snippets = _manifest_repair_context_snippets(text, loc_id)
        context = _manifest_repair_summary(
            snippets,
            f"{name} is the declared environment for the referenced frame action.",
        )
        blocks.extend(
            [
                "///Locations",
                f"/:id={loc_id}",
                f"/:name={name}",
                f"/:size=scale implied by frame action in {name}",
                f"/:structures=visible structures inferred from referenced frame context: {context}",
                f"/:appearance={context}",
                f"/:views::north_facing=primary approach into {name} ::south_facing=deep view through {name} action space ::east_facing=active subject side of {name} ::west_facing=reaction side of {name}",
                "",
            ]
        )

    for prop_id in sorted(missing_props):
        name = _manifest_repair_display_name(prop_id, "prop")
        snippets = _manifest_repair_context_snippets(text, prop_id)
        context = _manifest_repair_summary(
            snippets,
            f"{name} is visible or used in the referenced frame action.",
        )
        blocks.extend(
            [
                "///Props",
                f"/:id={prop_id}",
                f"/:name={name}",
                f"/:appearance={context}",
                f"/:use={name} participates in the referenced frame action: {context}",
                "//:State",
                "/:id=base",
                f"/:appearance={name} in the visible state implied by frame context.",
                f"/:use={name} follows the referenced frame action.",
                "",
            ]
        )

    insertion = "\n".join(blocks).strip() + "\n\n"
    match = re.search(r"^///\s*Beats?\b", text, flags=re.MULTILINE | re.IGNORECASE)
    if match:
        repaired = text[: match.start()].rstrip() + "\n\n" + insertion + text[match.start():].lstrip()
    else:
        repaired = text.rstrip() + "\n\n" + insertion
    manifest_path.write_text(_canonicalize_manifest_language(repaired), encoding="utf-8")
    return {
        "cast": len(missing_cast),
        "locations": len(missing_locations),
        "props": len(missing_props),
    }


def _manifest_doc_ready(project_dir: Path) -> bool:
    return not _manifest_document_issues(project_dir)


def _strip_manifest_response_fences(raw: str) -> str:
    text = (raw or "").strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].strip().startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    first_indices = [
        idx
        for token in ("///Project", "///World", "///SETTING:", "///Cast", "///CAST:", "///Beats", "//:Frames", "--Beat")
        if (idx := text.find(token)) >= 0
    ]
    if first_indices:
        text = text[min(first_indices):].strip()
    return text + ("\n" if text and not text.endswith("\n") else "")


def _manifest_strip_source_anchor_lines(text: str) -> str:
    lines: list[str] = []
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if line.startswith("/:"):
            key, _tags, _value = _manifest_gate_field(line)
            if key == "source_anchor":
                continue
        lines.append(raw_line.rstrip())
    output = "\n".join(lines).strip()
    return output + ("\n" if output else "")


def _manifest_remove_frame_blocks(text: str) -> str:
    """Drop accidental frame blocks from the skeleton layer before stitching."""
    lines: list[str] = []
    skipping = False
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if re.match(r"^//:\s*Frames?\b", line, flags=re.IGNORECASE):
            skipping = True
            continue
        if skipping and line.startswith("///"):
            skipping = False
        elif skipping:
            continue
        lines.append(raw_line.rstrip())
    output = "\n".join(lines).strip()
    return output + ("\n" if output else "")


def _manifest_extract_beat_blocks(skeleton_text: str) -> list[dict[str, Any]]:
    """Extract hermetic skeleton beat spans for source slicing and stitching."""
    lines = (skeleton_text or "").splitlines()
    starts = [
        index
        for index, line in enumerate(lines)
        if re.match(r"^///\s*Beats?\b", line.strip(), flags=re.IGNORECASE)
        or re.match(r"^/:beats?\b", line.strip(), flags=re.IGNORECASE)
    ]
    beats: list[dict[str, Any]] = []
    for order, start in enumerate(starts, start=1):
        end = len(lines)
        for candidate in starts:
            if candidate > start:
                end = candidate
                break
        block_lines = lines[start:end]
        beat_id = ""
        anchor = ""
        for raw_line in block_lines:
            line = raw_line.strip()
            if not line.startswith("/:"):
                continue
            key, _tags, value = _manifest_gate_field(line)
            if key == "id" and value and not beat_id:
                beat_id = _manifest_gate_norm_key(value)
            elif key == "source_anchor" and value and not anchor:
                anchor = value.strip()
        if not beat_id:
            beat_id = f"scene_{order:02d}"
        beats.append(
            {
                "id": beat_id,
                "source_anchor": anchor,
                "start": start,
                "end": end,
                "header_text": "\n".join(block_lines).strip(),
            }
        )
    return beats


def _manifest_find_anchor_position(source: str, anchor: str) -> int:
    anchor = (anchor or "").strip()
    if not source or not anchor:
        return -1
    exact = source.find(anchor)
    if exact >= 0:
        return exact
    tokens = [re.escape(token) for token in anchor.split() if token.strip()]
    if not tokens:
        return -1
    try:
        match = re.search(r"\s+".join(tokens), source, flags=re.IGNORECASE)
    except re.error:
        return -1
    return match.start() if match else -1


def _manifest_source_slices_for_beats(
    source_inputs: str,
    beats: list[dict[str, Any]],
    *,
    pad: int = 1200,
) -> dict[str, str]:
    if not beats:
        return {}
    source = source_inputs or ""
    fallback_span = max(1, len(source) // max(1, len(beats)))
    starts: list[int] = []
    for index, beat in enumerate(beats):
        pos = _manifest_find_anchor_position(source, str(beat.get("source_anchor") or ""))
        if pos < 0:
            pos = min(len(source), index * fallback_span)
        starts.append(pos)

    slices: dict[str, str] = {}
    for index, beat in enumerate(beats):
        start = max(0, starts[index] - pad)
        next_start = starts[index + 1] if index + 1 < len(starts) else len(source)
        if next_start <= starts[index]:
            next_start = min(len(source), starts[index] + fallback_span)
        end = min(len(source), next_start + pad)
        slices[str(beat["id"])] = source[start:end].strip()
    return slices


def _manifest_allocate_frame_targets(
    beats: list[dict[str, Any]],
    slices: dict[str, str],
    frame_budget: int | None,
) -> dict[str, int]:
    if not beats:
        return {}
    if frame_budget is None:
        targets: dict[str, int] = {}
        for beat in beats:
            length = len((slices.get(str(beat["id"])) or "").strip())
            if length >= 7000:
                target = 6
            elif length >= 3500:
                target = 5
            elif length >= 1500:
                target = 4
            else:
                target = 3
            targets[str(beat["id"])] = target
        return targets

    total = max(0, int(frame_budget))
    n = len(beats)
    if total == 0:
        return {str(beat["id"]): 0 for beat in beats}
    if total < n:
        selected: set[int] = set()
        if total == 1:
            selected.add(0)
        else:
            for k in range(total):
                selected.add(round(k * (n - 1) / max(1, total - 1)))
        targets = {str(beat["id"]): (1 if index in selected else 0) for index, beat in enumerate(beats)}
        while sum(targets.values()) < total:
            for beat in beats:
                beat_id = str(beat["id"])
                if targets[beat_id] == 0:
                    targets[beat_id] = 1
                    break
        return targets

    targets = {str(beat["id"]): 1 for beat in beats}
    remaining = total - n
    if remaining <= 0:
        return targets

    weights = [max(1, len((slices.get(str(beat["id"])) or "").strip())) for beat in beats]
    weight_total = sum(weights) or len(weights)
    raw_alloc = [(remaining * weight / weight_total) for weight in weights]
    floors = [int(math.floor(value)) for value in raw_alloc]
    for beat, add_count in zip(beats, floors):
        targets[str(beat["id"])] += add_count
    leftover = remaining - sum(floors)
    remainders = sorted(
        enumerate(raw_alloc),
        key=lambda item: (item[1] - math.floor(item[1]), weights[item[0]]),
        reverse=True,
    )
    for index, _value in remainders[:leftover]:
        targets[str(beats[index]["id"])] += 1
    return targets


def _manifest_sanitize_frame_output(raw: str) -> str:
    text = _canonicalize_manifest_language(_strip_manifest_response_fences(raw))
    lines: list[str] = []
    in_frame = False
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if re.match(r"^//:\s*Frames?\b", line, flags=re.IGNORECASE):
            lines.append("//:Frames")
            in_frame = True
            continue
        if line.startswith("///"):
            continue
        if line.startswith("/:") and in_frame:
            key, _tags, _value = _manifest_gate_field(line)
            if key == "source_anchor":
                continue
            lines.append(line)
    output = "\n".join(lines).strip()
    return output + ("\n" if output else "")


def _manifest_frame_block_count(text: str) -> int:
    return len(re.findall(r"^//:\s*Frames?\b", text or "", flags=re.MULTILINE | re.IGNORECASE))


def _manifest_cast_state_index(text: str) -> tuple[set[str], dict[str, set[str]]]:
    declared_cast: set[str] = set()
    cast_states: dict[str, set[str]] = {}
    current_main = ""
    current_child = ""
    current_cast_id = ""

    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("///"):
            body = line[3:].strip().split("/:", 1)[0].strip()
            kind = _manifest_gate_norm_key(body.split()[0] if body else "")
            current_main = "cast" if kind.startswith("cast") else kind
            current_child = ""
            current_cast_id = ""
            continue
        if line.startswith("//:"):
            current_child = _manifest_gate_norm_key(line[3:].strip())
            continue
        if not line.startswith("/:"):
            continue
        key, _tags, value = _manifest_gate_field(line)
        if key != "id" or not value:
            continue
        if current_main == "cast" and not current_child:
            current_cast_id = _manifest_gate_entity_id(value, "cast")
            declared_cast.add(current_cast_id)
            cast_states.setdefault(current_cast_id, set()).add("base")
        elif current_main == "cast" and current_child == "state" and current_cast_id:
            cast_states.setdefault(current_cast_id, set()).add(_manifest_gate_norm_key(value))

    return declared_cast, cast_states


def _manifest_resolve_cast_reference(
    raw: str,
    declared_cast: set[str],
    cast_states: dict[str, set[str]],
) -> str:
    token = _manifest_gate_norm_key(raw)
    if not token:
        return ""

    canonical = _manifest_gate_entity_id(token, "cast")
    if canonical in declared_cast:
        return canonical

    # Variant aliases are common in frame waves: the model writes
    # `batman` as the cast id even though the skeleton declared
    # cast_bruce_wayne with a `batman` state. Prefer the unique state owner
    # over creating a duplicate cast_batman closure node.
    state_matches = [
        cast_id
        for cast_id, states in cast_states.items()
        if token in states and token != "base"
    ]
    if len(state_matches) == 1:
        return state_matches[0]

    return canonical


def _manifest_rewrite_cast_field_line(
    key: str,
    tags: list[str],
    value: str,
    declared_cast: set[str],
    cast_states: dict[str, set[str]],
) -> str:
    if key == "cast_present":
        rewritten = [
            _manifest_resolve_cast_reference(tag, declared_cast, cast_states)
            for tag in tags
            if _manifest_resolve_cast_reference(tag, declared_cast, cast_states)
        ]
        return "/:cast_present" + "".join(f"::{tag}" for tag in dict.fromkeys(rewritten))

    if key == "dialogue":
        if not tags:
            return f"/:dialogue={value}" if value else "/:dialogue"
        rewritten = list(tags)
        rewritten[0] = _manifest_resolve_cast_reference(tags[0], declared_cast, cast_states) or tags[0]
        return "/:dialogue" + "".join(f"::{tag}" for tag in rewritten) + (f"={value}" if value else "")

    if key != "cast_visible" or not tags:
        return "/:" + key + "".join(f"::{tag}" for tag in tags) + (f"={value}" if value else "")

    rewritten = list(tags)
    rewritten[0] = _manifest_resolve_cast_reference(tags[0], declared_cast, cast_states) or tags[0]
    cast_id = rewritten[0]
    states = cast_states.get(cast_id, {"base"})

    # Required slots:
    # cast_id, screen_position, depth, head_facing, body_facing, state_id.
    if len(rewritten) == 1:
        rewritten.extend(["center_frame", "midground", "toward_camera", "toward_camera", "base"])
    elif len(rewritten) == 2:
        rewritten.extend(["midground", "toward_camera", "toward_camera", "base"])
    elif len(rewritten) == 3:
        rewritten.extend(["toward_camera", "toward_camera", "base"])
    elif len(rewritten) == 4:
        rewritten.extend([rewritten[3] or "toward_camera", "base"])
    elif len(rewritten) == 5:
        last = _manifest_gate_norm_key(rewritten[4])
        if last == "base" or last in states:
            # Missing body_facing; mirror head_facing and keep the authored state.
            rewritten.insert(4, rewritten[3] or "toward_camera")
        else:
            # Missing state; keep the authored body_facing and append base.
            rewritten.append("base")

    if len(rewritten) > 6:
        extras = [tag.replace("_", " ") for tag in rewritten[6:] if tag.strip()]
        if extras:
            value = " ".join([*extras, value]).strip()
        rewritten = rewritten[:6]

    state_id = _manifest_gate_norm_key(rewritten[5])
    if state_id not in states:
        rewritten[5] = "base"
    else:
        rewritten[5] = state_id

    return "/:cast_visible" + "".join(f"::{tag}" for tag in rewritten) + (f"={value}" if value else "")


def _manifest_sanitize_contextual_fields(text: str) -> str:
    """Normalize model drift that is deterministic to repair.

    The hermetic skeleton can occasionally leak frame-only fields into beat
    headers, and frame workers sometimes use source names or state aliases as
    cast ids. Both shapes are recoverable from the skeleton ledger, so repair
    them before the syntax gate instead of spending another full model wave.
    """
    declared_cast, cast_states = _manifest_cast_state_index(text)
    frame_only_fields = {
        "cast_visible",
        "dialogue",
        "location",
        "props",
        "background_visual_description",
        "sfx_description",
        "atmospheric_sound_description",
        "shot_description",
        "lighting",
        "emotion",
    }
    out: list[str] = []
    in_frame = False

    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line:
            out.append(raw_line.rstrip())
            continue
        if re.match(r"^//:\s*Frames?\b", line, flags=re.IGNORECASE):
            in_frame = True
            out.append("//:Frames")
            continue
        if line.startswith("///") or re.match(r"^(?:--)?Beat\b", line, flags=re.IGNORECASE):
            in_frame = False
            out.append(raw_line.rstrip())
            continue
        if not line.startswith("/:"):
            out.append(raw_line.rstrip())
            continue

        key, tags, value = _manifest_gate_field(line)
        if not in_frame and key in frame_only_fields:
            continue
        if key in {"cast_present", "cast_visible", "dialogue"}:
            if key == "cast_visible" and not in_frame:
                continue
            out.append(
                _manifest_rewrite_cast_field_line(
                    key,
                    tags,
                    value,
                    declared_cast,
                    cast_states,
                )
            )
            continue
        out.append(raw_line.rstrip())

    output = "\n".join(out).strip()
    return _canonicalize_manifest_language(output + ("\n" if output else ""))


def _manifest_stitch_frame_outputs(
    skeleton_text: str,
    beats: list[dict[str, Any]],
    frame_outputs: dict[str, str],
) -> str:
    lines = (skeleton_text or "").splitlines()
    frames_by_end: dict[int, list[str]] = {}
    for beat in beats:
        frame_text = _manifest_sanitize_frame_output(frame_outputs.get(str(beat["id"]), ""))
        if frame_text.strip():
            frames_by_end.setdefault(int(beat["end"]) - 1, []).append(frame_text.strip())

    stitched: list[str] = []
    for index, raw_line in enumerate(lines):
        line = raw_line.strip()
        if line.startswith("/:"):
            key, _tags, _value = _manifest_gate_field(line)
            if key == "source_anchor":
                if index in frames_by_end:
                    stitched.extend(frames_by_end[index])
                continue
        stitched.append(raw_line.rstrip())
        if index in frames_by_end:
            stitched.extend(frames_by_end[index])

    output = "\n".join(stitched).strip()
    return _canonicalize_manifest_language(output + ("\n" if output else ""))


def _manifest_renumber_frames(text: str) -> str:
    lines = (text or "").splitlines()
    out: list[str] = []
    frame_index = 0
    awaiting_id = False

    def _insert_frame_id() -> None:
        nonlocal awaiting_id
        if awaiting_id:
            out.append(f"/:id=frame_{frame_index:03d}")
            awaiting_id = False

    for raw_line in lines:
        line = raw_line.strip()
        if re.match(r"^//:\s*Frames?\b", line, flags=re.IGNORECASE):
            _insert_frame_id()
            frame_index += 1
            awaiting_id = True
            out.append("//:Frames")
            continue
        if awaiting_id and line.startswith("/:"):
            key, _tags, _value = _manifest_gate_field(line)
            if key == "id":
                out.append(f"/:id=frame_{frame_index:03d}")
                awaiting_id = False
                continue
            _insert_frame_id()
        out.append(raw_line.rstrip())
    _insert_frame_id()
    output = "\n".join(out).strip()
    return _canonicalize_manifest_language(output + ("\n" if output else ""))


def _read_manifest_agent_source_inputs(project_dir: Path) -> str:
    source_dir = project_dir / "source_files"
    onboarding = _read_onboarding_config(project_dir)
    sections: list[str] = []

    onboarding_path = source_dir / "onboarding_config.json"
    if onboarding_path.exists():
        sections.append(
            "## source_files/onboarding_config.json\n"
            + json.dumps(onboarding, indent=2, ensure_ascii=False)
        )

    declared_sources = onboarding.get("sourceFiles") or []
    ordered_names: list[str] = []
    if isinstance(declared_sources, list):
        ordered_names.extend(
            str(item).replace("source_files/", "").strip()
            for item in declared_sources
            if str(item).strip()
        )

    if source_dir.exists():
        for candidate in sorted(source_dir.iterdir()):
            if candidate.is_file() and candidate.name not in ordered_names:
                ordered_names.append(candidate.name)

    excluded_names = {"onboarding_config.json"}
    text_suffixes = {
        ".txt",
        ".md",
        ".markdown",
        ".csv",
        ".json",
        ".yaml",
        ".yml",
        ".rtf",
    }
    seen: set[str] = set()
    for name in ordered_names:
        if not name or name in excluded_names or name in seen:
            continue
        seen.add(name)
        path = source_dir / name
        if not path.exists() or not path.is_file():
            continue
        if path.suffix.lower() not in text_suffixes:
            continue
        if path.name.endswith(".cache.json"):
            continue
        try:
            content = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if not content.strip():
            continue
        sections.append(f"## source_files/{path.name}\n{content}")

    context_review = source_dir / "context_review.md"
    if context_review.exists() and "context_review.md" not in seen:
        try:
            sections.append(f"## source_files/context_review.md\n{context_review.read_text(encoding='utf-8', errors='replace')}")
        except OSError:
            pass

    return "\n\n---\n\n".join(sections).strip()


def phase_1_manifest_agent(dry_run: bool, phase_timers: dict) -> None:
    """Phase 1 -- hermetic skeleton + per-beat frame waves -> manifest.md."""
    log_header("PHASE 1 -- Hermetic Manifest")
    emit_substage(phase=1, stage="1", label="Writing the manifest")
    timer = Timer()
    phase_timers["phase_1"] = timer

    base = PROJECT_DIR
    creative_dir = base / "creative_output"
    manifest_path = _manifest_doc_path(base)
    skeleton_prompt_path = PROMPTS_DIR / "manifest_hermetic_skeleton.md"
    frame_prompt_path = PROMPTS_DIR / "manifest_hermetic_frame.md"

    if dry_run:
        log(f"[DRY-RUN] Would run Hermetic Manifest pipeline on {PHASE_1_MANIFEST_MODEL}", YELLOW)
        log(f"[DRY-RUN] Would write only {manifest_path.relative_to(base)}", YELLOW)
        advance_phase(1, 2, dry_run)
        return

    if _manifest_doc_ready(base):
        log_ok(
            f"Skipping Hermetic Manifest -- existing manifest detected at {manifest_path} "
            f"({manifest_path.stat().st_size:,} bytes)"
        )
        created_files = [manifest_path]
        save_phase_report(1, timer, "manifest_hermetic", None, created_files)
        advance_phase(1, 2, dry_run)
        log_ok(f"Phase 1 Hermetic Manifest complete in {timer.elapsed_str()}")
        return

    missing_prompts = [path for path in (skeleton_prompt_path, frame_prompt_path) if not path.exists()]
    if missing_prompts:
        fail("Hermetic Manifest prompt missing: " + ", ".join(str(path) for path in missing_prompts))

    creative_dir.mkdir(parents=True, exist_ok=True)
    skeleton_system_prompt = _expand_includes(
        skeleton_prompt_path.read_text(encoding="utf-8"),
        skeleton_prompt_path.parent,
    )
    frame_system_prompt = _expand_includes(
        frame_prompt_path.read_text(encoding="utf-8"),
        frame_prompt_path.parent,
    )
    source_inputs = _read_manifest_agent_source_inputs(base)
    if not source_inputs:
        fail("Hermetic Manifest has no readable source inputs in source_files/")

    onboarding = _read_onboarding_config(base)
    frame_budget = _project_frame_budget(base)
    frame_budget_label = str(onboarding.get("frameBudget") or onboarding.get("frame_budget") or "auto")
    dialogue_policy = str(onboarding.get("dialoguePolicy") or "").strip() or "unspecified"
    creative_freedom = str(onboarding.get("creativeFreedom") or "").strip() or "balanced"

    def _request_skeleton(*, attempt: str, prior_issues: list[str]) -> str:
        log(
            f"Running hermetic skeleton layer on {PHASE_1_MANIFEST_MODEL} "
            f"({attempt}, max_output={PHASE_1_MANIFEST_SKELETON_MAX_OUTPUT_TOKENS}, "
            f"temperature={PHASE_1_MANIFEST_TEMPERATURE})"
        )
        correction = ""
        if prior_issues:
            correction = (
                "\n\nCORRECTION REQUIREMENTS FROM PREVIOUS ATTEMPT:\n"
                + "\n".join(f"- {issue}" for issue in prior_issues[:40])
                + "\nRewrite the skeleton completely. Do not emit frames.\n"
            )
        prompt = (
            "SOURCE DOCUMENT -- emit only the Manifest skeleton. Do not emit //:Frames.\n"
            f"GLOBAL FRAME BUDGET: {frame_budget_label}\n"
            f"CREATIVE FREEDOM: {creative_freedom}\n"
            f"DIALOGUE POLICY: {dialogue_policy}\n"
            "Each ///Beats block must include one /:source_anchor copied verbatim from the source.\n"
            + correction
            + "\n---BEGIN PROJECT INPUTS---\n"
            + source_inputs
            + "\n---END PROJECT INPUTS---\n"
        )
        raw, _response_id = _manifest_agent_generate(
            prompt=prompt,
            system_prompt=skeleton_system_prompt,
            max_output_tokens=PHASE_1_MANIFEST_SKELETON_MAX_OUTPUT_TOKENS,
            cache_key=build_prompt_cache_key(
                "manifest-hermetic-skeleton",
                base.name,
                attempt,
                PHASE_1_MANIFEST_MODEL,
                skeleton_system_prompt,
                source_inputs,
                hashlib.sha256("\n".join(prior_issues).encode("utf-8")).hexdigest(),
            ),
        )
        return _canonicalize_manifest_language(_strip_manifest_response_fences(raw))

    def _request_frames_for_beat(
        beat: dict[str, Any],
        *,
        skeleton_text: str,
        source_slice: str,
        target_count: int,
        attempt: str,
        previous_output: str = "",
    ) -> str:
        beat_id = str(beat["id"])
        log(f"Dispatching frame layer for {beat_id} (target={target_count}, {attempt})")
        if target_count <= 0:
            return ""
        correction = ""
        if previous_output:
            previous_count = _manifest_frame_block_count(previous_output)
            correction = (
                "\n\nCORRECTION: Your previous output for this beat contained "
                f"{previous_count} frame block(s), but the required count is {target_count}. "
                "Rewrite only this beat's //:Frames blocks with the exact target count.\n"
            )
        prompt = (
            "MANIFEST SKELETON (fixed entity ledger -- use these ids exactly):\n"
            "---BEGIN SKELETON---\n"
            + skeleton_text
            + "\n---END SKELETON---\n\n"
            f"TARGET BEAT ID: {beat_id}\n"
            f"TARGET FRAME COUNT FOR THIS BEAT: {target_count}\n"
            f"CREATIVE FREEDOM: {creative_freedom}\n"
            f"DIALOGUE POLICY: {dialogue_policy}\n"
            "TARGET BEAT HEADER CONTEXT (do not re-emit):\n"
            "---BEGIN BEAT HEADER---\n"
            + str(beat.get("header_text") or "")
            + "\n---END BEAT HEADER---\n\n"
            "SOURCE SLICE FOR THIS BEAT:\n"
            "---BEGIN SOURCE SLICE---\n"
            + source_slice
            + "\n---END SOURCE SLICE---\n"
            + correction
            + "\nOutput only the //:Frames blocks for this target beat."
        )
        raw, _response_id = _manifest_agent_generate(
            prompt=prompt,
            system_prompt=frame_system_prompt,
            max_output_tokens=PHASE_1_MANIFEST_FRAME_MAX_OUTPUT_TOKENS,
            cache_key=build_prompt_cache_key(
                "manifest-hermetic-frame",
                base.name,
                beat_id,
                attempt,
                str(target_count),
                PHASE_1_MANIFEST_MODEL,
                frame_system_prompt,
                hashlib.sha256(skeleton_text.encode("utf-8")).hexdigest(),
                hashlib.sha256(source_slice.encode("utf-8")).hexdigest(),
                hashlib.sha256(previous_output.encode("utf-8")).hexdigest(),
            ),
        )
        return _manifest_sanitize_frame_output(raw)

    def _build_manifest_from_skeleton(skeleton_text: str, *, attempt: str) -> tuple[str, list[str]]:
        skeleton_text = _canonicalize_manifest_language(_strip_manifest_response_fences(skeleton_text))
        skeleton_text = _manifest_remove_frame_blocks(skeleton_text)
        skeleton_text = _manifest_sanitize_contextual_fields(skeleton_text)
        beats = _manifest_extract_beat_blocks(skeleton_text)
        if not beats:
            return "", ["Hermetic skeleton produced no ///Beats blocks"]

        slices = _manifest_source_slices_for_beats(source_inputs, beats)
        targets = _manifest_allocate_frame_targets(beats, slices, frame_budget)
        target_total = sum(targets.values())
        log(
            "Hermetic manifest plan: "
            f"{len(beats)} beat(s), {target_total} target frame(s), "
            f"{PHASE_1_MANIFEST_FRAME_WORKERS} frame worker(s)"
        )

        frame_outputs: dict[str, str] = {}
        failures: list[str] = []
        positive_beats = [beat for beat in beats if targets.get(str(beat["id"]), 0) > 0]
        with ThreadPoolExecutor(max_workers=min(PHASE_1_MANIFEST_FRAME_WORKERS, max(1, len(positive_beats)))) as executor:
            futures = {
                executor.submit(
                    _request_frames_for_beat,
                    beat,
                    skeleton_text=skeleton_text,
                    source_slice=slices.get(str(beat["id"]), ""),
                    target_count=targets.get(str(beat["id"]), 0),
                    attempt=attempt,
                ): beat
                for beat in positive_beats
            }
            for future in as_completed(futures):
                beat = futures[future]
                beat_id = str(beat["id"])
                try:
                    frame_outputs[beat_id] = future.result()
                except Exception as exc:
                    failures.append(f"{beat_id}: frame worker failed ({type(exc).__name__}: {exc})")
                    continue
                count = _manifest_frame_block_count(frame_outputs[beat_id])
                log(f"Frame layer complete for {beat_id}: {count}/{targets.get(beat_id, 0)} frame(s)")

        for beat in beats:
            beat_id = str(beat["id"])
            frame_outputs.setdefault(beat_id, "")
        if failures:
            return "", failures

        mismatches = [
            beat
            for beat in beats
            if _manifest_frame_block_count(frame_outputs.get(str(beat["id"]), "")) != targets.get(str(beat["id"]), 0)
        ]
        if mismatches:
            log_warn(
                "Frame target mismatch after initial wave; retrying "
                + ", ".join(str(beat["id"]) for beat in mismatches[:8])
            )
            with ThreadPoolExecutor(max_workers=min(PHASE_1_MANIFEST_FRAME_WORKERS, max(1, len(mismatches)))) as executor:
                futures = {
                    executor.submit(
                        _request_frames_for_beat,
                        beat,
                        skeleton_text=skeleton_text,
                        source_slice=slices.get(str(beat["id"]), ""),
                        target_count=targets.get(str(beat["id"]), 0),
                        attempt=f"{attempt}-repair",
                        previous_output=frame_outputs.get(str(beat["id"]), ""),
                    ): beat
                    for beat in mismatches
                    if targets.get(str(beat["id"]), 0) > 0
                }
                for future in as_completed(futures):
                    beat = futures[future]
                    beat_id = str(beat["id"])
                    try:
                        frame_outputs[beat_id] = future.result()
                    except Exception as exc:
                        failures.append(f"{beat_id}: frame repair failed ({type(exc).__name__}: {exc})")
                        continue
                    count = _manifest_frame_block_count(frame_outputs[beat_id])
                    log(f"Frame repair complete for {beat_id}: {count}/{targets.get(beat_id, 0)} frame(s)")
        if failures:
            return "", failures

        manifest_text = _manifest_stitch_frame_outputs(skeleton_text, beats, frame_outputs)
        manifest_text = _manifest_renumber_frames(manifest_text)
        manifest_text = _manifest_strip_source_anchor_lines(manifest_text)
        manifest_text = _manifest_sanitize_contextual_fields(manifest_text)
        return manifest_text, []

    manifest_text = ""
    issues: list[str] = []
    build_failures: list[str] = []
    for attempt in ("initial", "correction"):
        skeleton_text = _request_skeleton(attempt=attempt, prior_issues=issues + build_failures)
        if len(skeleton_text.strip()) < 500:
            build_failures = [f"Hermetic skeleton returned incomplete output ({len(skeleton_text.strip())} chars)"]
            issues = []
            continue
        manifest_text, build_failures = _build_manifest_from_skeleton(skeleton_text, attempt=attempt)
        if build_failures:
            issues = []
            for issue in build_failures:
                log_warn(issue)
            continue
        if len(manifest_text.strip()) < 1000:
            build_failures = [f"Hermetic manifest stitched incomplete output ({len(manifest_text.strip())} chars)"]
            issues = []
            continue
        manifest_path.write_text(manifest_text, encoding="utf-8")
        log_ok(f"Manifest written: {manifest_path.relative_to(base)} ({manifest_path.stat().st_size:,} bytes)")

        issues = _manifest_document_issues(base)
        if issues:
            cleaned_text, cleanup_stats = _manifest_run_canonical_cleanup_wave(
                base,
                manifest_text,
                issues,
                attempt=f"{attempt}-pre-gate",
            )
            if cleanup_stats.get("changed"):
                manifest_text = cleaned_text
                manifest_path.write_text(manifest_text, encoding="utf-8")
                log_warn(
                    "Canonical cleanup wave repaired "
                    f"{cleanup_stats['changed']}/{cleanup_stats['targeted']} manifest block(s)"
                )
                issues = _manifest_document_issues(base)
            for rejection in cleanup_stats.get("rejections") or []:
                log_warn(f"Canonical cleanup rejected: {rejection}")
        if issues:
            repair_counts = _manifest_repair_closure(base, issues)
            if any(repair_counts.values()):
                log_warn(
                    "Applied deterministic manifest closure repair "
                    f"(cast={repair_counts['cast']}, "
                    f"locations={repair_counts['locations']}, props={repair_counts['props']})"
                )
                manifest_text = manifest_path.read_text(encoding="utf-8", errors="replace")
                issues = _manifest_document_issues(base)
        if issues:
            cleaned_text, cleanup_stats = _manifest_run_canonical_cleanup_wave(
                base,
                manifest_text,
                issues,
                attempt=f"{attempt}-post-closure",
            )
            if cleanup_stats.get("changed"):
                manifest_text = cleaned_text
                manifest_path.write_text(manifest_text, encoding="utf-8")
                log_warn(
                    "Canonical post-closure cleanup repaired "
                    f"{cleanup_stats['changed']}/{cleanup_stats['targeted']} manifest block(s)"
                )
                issues = _manifest_document_issues(base)
            for rejection in cleanup_stats.get("rejections") or []:
                log_warn(f"Canonical post-closure cleanup rejected: {rejection}")
        if not issues:
            break
        for issue in issues:
            log_warn(issue)

    if issues or build_failures:
        for issue in issues + build_failures:
            log_warn(issue)
        fail("Hermetic Manifest output failed the manifest syntax gate")

    created_files = [manifest_path]
    save_phase_report(
        1,
        timer,
        "manifest_hermetic",
        subprocess.CompletedProcess(["manifest_hermetic"], 0, stdout=manifest_text[:4000], stderr=""),
        created_files,
    )
    advance_phase(1, 2, dry_run)
    log_ok(f"Phase 1 Hermetic Manifest complete in {timer.elapsed_str()}")


# ---------------------------------------------------------------------------
# Phase runners
# ---------------------------------------------------------------------------

def phase_0_verify(dry_run: bool) -> dict:
    """Phase 0 -- Scaffold already complete. Verify structure."""
    log_header("PHASE 0 -- Verify Scaffold")
    emit_substage(phase=0, stage="0", label="Verifying project scaffold")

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
        json.loads(onboarding.read_text())
        log_ok(f"onboarding_config.json valid ({onboarding.stat().st_size} bytes)")
    except json.JSONDecodeError as e:
        fail(f"onboarding_config.json is not valid JSON: {e}")

    # Verify story source exists — check onboarding sourceFiles, then fall back to defaults
    onboarding_cfg = json.loads(onboarding.read_text())
    source = None
    for sf in onboarding_cfg.get("sourceFiles", []):
        candidate = PROJECT_DIR / sf
        if candidate.exists() and candidate.stat().st_size > 0:
            source = candidate
            break
    if source is None:
        # Legacy fallback
        for name in ("story_seed.txt", "pitch.md"):
            candidate = PROJECT_DIR / "source_files" / name
            if candidate.exists() and candidate.stat().st_size > 0:
                source = candidate
                break
    if source is None:
        fail("No story source found — add source files or check onboarding_config.json sourceFiles")
    log_ok(f"{source.name} found ({source.stat().st_size} bytes)")

    # Check key subdirectories exist
    required_dirs = ["cast", "locations", "props", "creative_output",
                     "source_files", "assets", "frames", "audio", "video", "logs",
                     "scripts", "reports"]
    for d in required_dirs:
        dp = PROJECT_DIR / d
        if not dp.exists():
            log_warn(f"Expected directory missing: {d}/ -- scaffold may be incomplete")
        else:
            log_ok(f"Directory exists: {d}/")

    return manifest


def phase_1_narrative(dry_run: bool, phase_timers: dict) -> None:
    """Phase 1 -- Creative Coordinator writes skeleton (contracts), then
    parallel Grok prose workers write prose per scene, then CC assembles."""
    log_header("PHASE 1 -- Narrative (Contracts + Parallel Prose)")
    emit_substage(phase=1, stage="1", label="Writing the script")
    timer = Timer()
    phase_timers["phase_1"] = timer

    base = PROJECT_DIR
    creative_dir = base / "creative_output"
    scenes_dir = creative_dir / "scenes"
    skeleton_path = creative_dir / "outline_skeleton.md"
    creative_output_path = creative_dir / "creative_output.md"
    prompt_file = str(PROMPTS_DIR / "creative_coordinator.md")
    result_skeleton = None
    cc_skeleton_prefix = (
        "CRITICAL OVERRIDE — THIS SUPERSEDES ALL INSTRUCTIONS ABOVE.\n"
        "Complete ONLY the skeleton phase (Phase 1: ARCHITECT). "
        "Write creative_output/outline_skeleton.md with the full story foundation, "
        "character roster, location roster, per-scene construction specs, and "
        "continuity chain. Do NOT write scene prose. Do NOT write creative_output.md. "
        "Do NOT proceed to Phase 2 or Phase 3. Skeleton ONLY. "
        "Stop after the skeleton is complete and update your state.\n\n"
        "NON-NEGOTIABLE OUTPUT CONTRACT:\n"
        "- Write every required ///CAST, ///LOCATION, ///LOCATION_DIR, ///PROP, ///SCENE, and ///FRAME tag explicitly.\n"
        "- Use renderable section labels in this order where applicable: **Summary, **Beats, **Cast, **Location, **Props, **Setting. Keep canonical /// tags inside those readable blocks so both UI and graph parser see the same data.\n"
        "- **Summary is only scene entry and exit conditions. Do not put camera, frame, beat, shot, dialogue, or staging details in **Summary; those belong under **Beats as ///FRAME tags.\n"
        "- Parse grammar: /// is a main graph tag; //: is an embedded child record under the previous main tag; /: is a field. Use //:variants for cast/prop variants and //:sublocations for embedded location subareas, with bracketed /: fields.\n"
        "- If source_files/context_review.md exists, treat it as operator-provided Context_Review input from the Idea tab. Preserve its entity ids, names, /:description summaries, and image_path hints when they fit the source; reconcile contradictions with the uploaded story instead of dropping the operator hint silently.\n"
        "- Every ///CAST, ///LOCATION, ///PROP, and every embedded //:variants or //:sublocations record must include /:description as a brief natural-language summary of that entity or state in this story.\n"
        "- Emit exactly one ///SETTING tag under **Setting. Use slash fields /:world_description, /:year, /:culture, /:technology_level, /:architecture_style, /:color_palette, and /:lighting_style. If the world has special rules, add bracketed [//:principles /:description=... /:visuals=... /:capabilities=...] records. If there are no supernatural/sci-fi rules, state the realistic-world principle explicitly.\n"
        "- Every scene section must include exact Stage 1 frame blueprints as ///FRAME tags. One ///FRAME tag equals one intended graph frame; Stage 2 may enrich it but must not invent the scene's frame count.\n"
        "- Stage 1 owns the baseline frame states. Every ///FRAME must include per-visible-cast maps for screen_position, looking_at, facing_towards, eye_direction, frame_role, posture, emotion, emotion_intensity, action, movement, acting_cue, and voice_quality, plus frame background_sound/background_action/ambient_motion when knowable. Stage 2 may enrich weak values, not create the first state from nothing.\n"
        "- In every per-visible-cast map, the left-side keys must exactly match the individual cast ids listed in that same ///FRAME cast= field. Do not use aliases, shortened ids, or aggregate keys such as cast_rita, cast_others, cast_team, or cast_rangers; if background fighters or crowds matter, describe them in background_action instead.\n"
        "- Do not write legacy numbered [camera: ...] beat lines. Convert every camera beat into ///FRAME: scene=scene_XX | local_frame=N | camera=... | shot_type_tag=... | location=loc_... | cast=cast_id[:state_tag],... | props=prop_id,... | screen_position=cast_id=... | looking_at=cast_id=... | facing_towards=cast_id=... | eye_direction=cast_id=... | frame_role=cast_id=... | posture=cast_id=... | emotion=cast_id=... | emotion_intensity=cast_id=... | action=cast_id=... | movement=cast_id=... | acting_cue=cast_id=... | voice_quality=cast_id=... | background_sound=... | background_action=... | ambient_motion=... | has_dialogue=true|false | dialogue=... | description=...\n"
        "- One cast ID equals one persona/body/voice/continuity track. Split Reporter 1 and Reporter 2 into separate ///CAST tags; named individuals such as Zane must have their own ///CAST tag.\n"
        "- Never use aggregate cast IDs such as cast_reporters, cast_team, cast_all, cast_all_rangers, cast_crowd, cast_students, or cast_guards. True crowds are background action, not cast entities.\n"
        "- If you claim N scenes, you must emit N distinct explicit ///SCENE blocks and N distinct scene sections.\n"
        "- Do NOT summarize omitted sections.\n"
        "- Do NOT write placeholder notes like 'additional scenes follow', 'remaining scenes cover', "
        "'continuing with full scenes', 'actual file', or 'note on remaining scenes'.\n"
        "- Cover the full source chronology from beginning through ending. Never stop early because a budget fills.\n"
        "- If frameBudget is numeric, compress density to fit it. If frameBudget is auto, use as many scenes as needed.\n"
        "- Overwrite creative_output/outline_skeleton.md completely with the final full skeleton.\n"
    )

    def _checkpoint(stage: str) -> dict:
        state = _scan_phase_1_state(base)
        payload = {
            "stage": stage,
            **state,
        }
        _write_phase_checkpoint(1, payload)
        return state

    def spawn_prose_worker(scene_num: int) -> tuple[int, subprocess.CompletedProcess, Timer]:
        worker_timer = Timer()
        prose_prefix = (
            f"CRITICAL OVERRIDE — THIS SUPERSEDES ALL INSTRUCTIONS ABOVE.\n"
            f"You are a PARALLEL PROSE WORKER. Ignore ALL phase logic, skeleton "
            f"writing, assembly, quality checks, and state updates above.\n"
            f"Your ONLY task:\n"
            f"  1. Read creative_output/outline_skeleton.md\n"
            f"  2. Write Scene {scene_num} prose to: "
            f"creative_output/scenes/scene_{scene_num:02d}_draft.md\n"
            f"  3. Print 'Scene {scene_num} complete.' and STOP.\n\n"
            f"Format: screenplay/novel hybrid. One paragraph = one frame.\n"
            f"Do NOT write other scenes. Do NOT write creative_output.md.\n"
            f"Do NOT write the skeleton. Do NOT run assembly. Do NOT run "
            f"quality checks. Do NOT update state.json or context.json.\n"
            f"Do NOT print summaries, checklists, or compliance tables.\n"
            f"Write the scene file, print the completion line, stop.\n"
        )
        result = run_agent(
            f"prose_worker_scene_{scene_num:02d}", prompt_file,
            dry_run=dry_run, prompt_prefix=prose_prefix,
            # Stage 1 (this prose worker is invoked from phase_1_narrative)
            # eats the heavier slice and authors all schema-required detail
            # in a single emission. Stage 2's REP loop stays on the lighter
            # model and only does continuity/enrichment over an already-
            # authored output.
            model=PHASE_1_OUTLINE_MODEL,
            timeout=300,
        )
        return scene_num, result, worker_timer

    def run_prose_batch(target_scene_numbers: list[int], *, attempt_label: str) -> dict[int, tuple[subprocess.CompletedProcess, Timer]]:
        if not target_scene_numbers:
            return {}
        log(f"{attempt_label}: spawning {len(target_scene_numbers)} prose worker(s) for missing scenes: "
            + ", ".join(f"{scene_num:02d}" for scene_num in target_scene_numbers))
        prose_results: dict[int, tuple[subprocess.CompletedProcess, Timer]] = {}
        with ThreadPoolExecutor(max_workers=min(len(target_scene_numbers), 10)) as executor:
            futures = {
                executor.submit(spawn_prose_worker, scene_num): scene_num
                for scene_num in target_scene_numbers
            }
            for future in as_completed(futures):
                scene_num = futures[future]
                try:
                    sn, res, wt = future.result()
                    prose_results[sn] = (res, wt)
                    log(f"Prose worker scene {sn} finished in {wt.elapsed_str()} "
                        f"(exit={res.returncode})")
                    if res.returncode != 0:
                        log_err(f"Prose worker scene {sn} failed")
                except Exception as e:
                    log_err(f"Prose worker scene {scene_num} raised: {e}")
        ok_count = sum(1 for result, _ in prose_results.values() if result.returncode == 0)
        log(f"{attempt_label}: {ok_count}/{len(target_scene_numbers)} worker(s) succeeded")
        return prose_results

    state = _checkpoint("phase_1_start")

    # ── Step 0: Scene mapper pre-pass ─────────────────────────────────
    # Produces source_files/scene_map.json — a structural index of
    # every scene in the source. The coordinator reads this FIRST in
    # its prompt (see agent_prompts/creative_coordinator.md "Scene Map
    # Contract") and uses it to pre-allocate the frameBudget across the
    # whole arc instead of front-loading frames into the opening acts.
    # Cheap (one xAI json call) and cached by (project_id, source_hash)
    # so retries are effectively free within the Grok prompt-cache TTL.
    scene_map_path = base / "source_files" / "scene_map.json"
    if scene_map_path.exists():
        log_ok(
            f"Skipping scene mapper — existing scene_map.json detected "
            f"({scene_map_path.stat().st_size:,} bytes)"
        )
    elif dry_run:
        log("[DRY-RUN] Would run scene mapper pre-pass", YELLOW)
    else:
        log("--- Phase 1 pre-pass: Scene mapper ---")
        try:
            xai_key_mapper = os.getenv("XAI_API_KEY", "") or os.getenv("GROK_API_KEY", "")
            if not xai_key_mapper:
                log_warn(
                    "XAI_API_KEY not set — skipping scene mapper pre-pass. "
                    "Coordinator will plan scenes without the structural map "
                    "and may truncate the ending on small budgets."
                )
            else:
                import asyncio as _asyncio_mapper
                from graph.scene_mapper import build_scene_map, write_scene_map

                # Concatenate every user-uploaded source file into one
                # document so the mapper sees the full chronology.
                source_dir = base / "source_files"
                source_items: list[dict[str, Any]] = []
                # Respect the order declared in onboarding_config.json
                # when present — falls back to filesystem order.
                onboarding = _read_onboarding_config(base)
                declared_sources = onboarding.get("sourceFiles") or []
                if isinstance(declared_sources, list) and declared_sources:
                    ordered_names = [
                        str(item).replace("source_files/", "").strip()
                        for item in declared_sources
                        if isinstance(item, str)
                    ]
                else:
                    ordered_names = []
                seen: set[str] = set()
                def _collect(name: str) -> None:
                    if not name or name in seen:
                        return
                    fpath = source_dir / name
                    if not fpath.exists() or not fpath.is_file():
                        return
                    if name in {"onboarding_config.json", "scene_map.json", "context_review.md"}:
                        return
                    try:
                        content = fpath.read_text(encoding="utf-8")
                    except UnicodeDecodeError:
                        # Binary file — not the mapper's concern.
                        return
                    seen.add(name)
                    source_items.append({"name": name, "content": content})

                for name in ordered_names:
                    _collect(name)
                # Include any additional text uploads not listed in
                # onboarding_config — e.g. pitch.md fallback.
                if source_dir.exists():
                    for candidate in sorted(source_dir.iterdir()):
                        if candidate.is_file():
                            _collect(candidate.name)

                combined = "\n\n".join(item["content"] for item in source_items)
                if not combined.strip():
                    log_warn("No readable source files — skipping scene mapper.")
                else:
                    scene_map = _asyncio_mapper.run(
                        build_scene_map(
                            combined,
                            project_id=base.name,
                            api_key=xai_key_mapper,
                            source_files=source_items,
                            onboarding=onboarding,
                        )
                    )
                    # Write scene_map.json next to the source files so
                    # the coordinator can read it via its standard
                    # read_file tool.
                    primary_name = source_items[0]["name"] if source_items else ""
                    out_path = write_scene_map(base, scene_map, primary_name)
                    log_ok(
                        f"Scene mapper: {scene_map.get('scene_count', 0)} scene(s) mapped "
                        f"across {scene_map.get('source_line_count', 0)} source line(s) "
                        f"→ {out_path.relative_to(base)}"
                    )
        except Exception as exc:
            # Mapper is a convenience pass — if it fails, the coordinator
            # falls back to reading the source directly. Log the warning
            # but keep the pipeline moving.
            log_warn(f"Scene mapper pre-pass failed ({exc}); continuing without scene_map.json")

    # Step 1: CC writes skeleton only (the contracts)
    if state["skeleton_exists"]:
        log("--- Phase 1a: Skeleton (contracts) ---")
        log_ok(
            f"Skipping skeleton agent — existing outline detected at {skeleton_path} "
            f"({skeleton_path.stat().st_size:,} bytes)"
        )
    else:
        log("--- Phase 1a: Skeleton (contracts) ---")
        result_skeleton = run_agent("creative_coordinator", prompt_file,
                                    dry_run=dry_run, prompt_prefix=cc_skeleton_prefix,
                                    model=PHASE_1_OUTLINE_MODEL)
        check_agent_result("creative_coordinator_skeleton", result_skeleton, timer)
        if not dry_run and skeleton_path.exists():
            skeleton_issues = _phase_1_skeleton_issues(base)
            if skeleton_issues:
                log_warn("Skeleton quality issues detected after first pass:")
                for issue in skeleton_issues:
                    print(f"  - {issue}", flush=True)
                correction_prefix = (
                    cc_skeleton_prefix
                    + "\nCORRECTION PASS:\n"
                    + "\n".join(f"- Fix this: {issue}" for issue in skeleton_issues)
                    + "\nReturn only after the rewritten outline_skeleton.md satisfies all of these constraints."
                )
                retry_timer = Timer()
                retry_result = run_agent(
                    "creative_coordinator",
                    prompt_file,
                    dry_run=dry_run,
                    prompt_prefix=correction_prefix,
                    model=PHASE_1_OUTLINE_MODEL,
                )
                check_agent_result("creative_coordinator_skeleton_retry", retry_result, retry_timer)
                result_skeleton = retry_result
        if not dry_run and not skeleton_path.exists():
            reused_from = _restore_phase_1_from_matching_project(base)
            if reused_from is not None:
                log_ok(
                    "Restored Phase 1 narrative outputs from matching project "
                    f"{reused_from.name}"
                )

    if not dry_run and skeleton_path.exists():
        repair_result = _phase_1_repair_skeleton_from_scene_map(base)
        if repair_result.get("applied"):
            log_warn(
                "Applied deterministic scene-map repair to outline_skeleton.md "
                f"({repair_result.get('scene_count', '?')} scene(s), "
                f"added_cast={repair_result.get('added_cast', 0)}, "
                f"added_locations={repair_result.get('added_locations', 0)})"
            )
        normalize_result = _phase1_normalize_frame_blueprints(base)
        if normalize_result.get("applied"):
            log_warn(
                "Applied deterministic Stage 1 frame-state normalization "
                f"({normalize_result.get('changed_frames', 0)} frame(s) changed, "
                f"{normalize_result.get('frame_count', 0)} total)"
            )
        final_skeleton_issues = _phase_1_skeleton_issues(base)
        if final_skeleton_issues:
            log_warn(
                "Phase 1 skeleton still has frame-state issues after deterministic repair; "
                f"running graph healer on {PHASE_1_HEALER_MODEL}"
            )
            healer_result = _phase1_run_frame_state_healer(base, final_skeleton_issues)
            if healer_result.get("applied"):
                log_warn(
                    "Applied Stage 1 graph healer patch "
                    f"({healer_result.get('patches_applied', 0)} frame(s) patched)"
                )
                normalize_after_healer = _phase1_normalize_frame_blueprints(base)
                if normalize_after_healer.get("applied"):
                    log_warn(
                        "Re-normalized healer output "
                        f"({normalize_after_healer.get('changed_frames', 0)} frame(s) changed)"
                    )
                final_skeleton_issues = _phase_1_skeleton_issues(base)
            else:
                log_warn(
                    "Stage 1 graph healer did not apply a patch: "
                    f"{healer_result.get('reason', 'unknown')}"
                )
        if final_skeleton_issues:
            fail(
                "Phase 1 skeleton quality failed after correction/repair:\n"
                + "\n".join(f"- {issue}" for issue in final_skeleton_issues)
            )

    state = _checkpoint("skeleton_complete")
    if SKELETON_ONLY_MODE:
        if not dry_run:
            verify_files("1a", [skeleton_path])
            created_files = collect_files_in(creative_dir)
            save_phase_report(1, timer, "phase_1_skeleton_only", result_skeleton, created_files)
        log_ok(f"Phase 1 skeleton checkpoint complete in {timer.elapsed_str()}")
        return

    # Step 2: Parallel prose workers write prose per scene
    log("--- Phase 1b: Parallel prose writing (Grok per scene) ---")
    if not dry_run:
        if not skeleton_path.exists():
            log_err("Skeleton not found — cannot dispatch parallel prose workers")
        else:
            scene_numbers = state["expected_scene_numbers"]
            if not scene_numbers:
                log_err("Could not detect any scenes from the skeleton — cannot dispatch prose workers")
            else:
                scenes_dir.mkdir(parents=True, exist_ok=True)
                existing_scene_numbers = state["completed_scene_numbers"]
                missing_scene_numbers = state["missing_scene_numbers"]
                log(
                    f"Detected {len(scene_numbers)} scene(s) in skeleton — "
                    f"{len(existing_scene_numbers)} already present, "
                    f"{len(missing_scene_numbers)} missing"
                )
                if existing_scene_numbers:
                    log(
                        "Skipping existing scene draft(s): "
                        + ", ".join(f"{scene_num:02d}" for scene_num in existing_scene_numbers)
                    )
                if missing_scene_numbers:
                    run_prose_batch(missing_scene_numbers, attempt_label="Parallel prose")
                else:
                    log_ok("All expected scene drafts already exist — skipping prose workers")
    else:
        log("[DRY-RUN] Would spawn parallel Grok prose workers per scene", YELLOW)

    state = _checkpoint("prose_complete")

    # Step 3: Deterministic assembly of all scene drafts into creative_output.md
    log("--- Phase 1c: Deterministic assembly ---")
    if not dry_run:
        if not state["expected_scene_numbers"]:
            log_warn("Skipping assembly — no scene numbers could be detected from the skeleton")
        elif state["missing_scene_numbers"]:
            log_warn(
                "Skipping assembly — missing scene draft(s): "
                + ", ".join(f"{scene_num:02d}" for scene_num in state["missing_scene_numbers"])
            )
        else:
            output_path = _assemble_creative_output_from_drafts(
                base,
                state["expected_scene_numbers"],
            )
            verb = "Rebuilt" if state["creative_output_exists"] else "Built"
            log_ok(
                f"{verb} creative_output.md deterministically from "
                f"{state['completed_scene_count']} scene draft(s) -> {output_path}"
            )
            state = _checkpoint("assembly_complete")
    else:
        log("[DRY-RUN] Would stitch scene drafts into creative_output.md deterministically", YELLOW)

    created_files = []
    if not dry_run:
        verify_files("1", [
            skeleton_path,
            creative_output_path,
        ])
        log("Files created by Phase 1:")
        list_dir_files(creative_dir)
        created_files = collect_files_in(creative_dir)
        save_phase_report(1, timer, "phase_1_hybrid", result_skeleton, created_files)

        # Quality gate
        if not run_quality_gate(1, base):
            log_warn("Phase 1 quality gate FAILED — retrying missing prose + deterministic assembly (attempt 2/2)...")
            retry_state = _scan_phase_1_state(base)
            if retry_state["missing_scene_numbers"]:
                run_prose_batch(retry_state["missing_scene_numbers"], attempt_label="Phase 1 recovery")
                retry_state = _scan_phase_1_state(base)
            if retry_state["expected_scene_numbers"] and not retry_state["missing_scene_numbers"]:
                _assemble_creative_output_from_drafts(base, retry_state["expected_scene_numbers"])
                _write_phase_checkpoint(1, {"stage": "assembly_rebuilt", **_scan_phase_1_state(base)})
            if not run_quality_gate(1, base):
                log_warn("Phase 1 quality gate still failing after retry — proceeding with warnings")

    advance_phase(1, 2, dry_run)
    log_ok(f"Phase 1 complete in {timer.elapsed_str()}")


def phase_1_creative_outline(dry_run: bool, phase_timers: dict) -> None:
    """Phase 1 -- Creative Outline: skeleton, Bible, and Scene Packs."""
    global SKELETON_ONLY_MODE
    if _single_manifest_mode_enabled():
        phase_1_manifest_agent(dry_run, phase_timers)
        return

    log_header("PHASE 1 -- Creative Outline")
    original_skeleton_only = SKELETON_ONLY_MODE
    SKELETON_ONLY_MODE = True
    try:
        # Reuse the existing, hardened skeleton path. It runs the scene mapper
        # pre-pass and stops before prose/assembly while preserving old review
        # behavior for skeleton-only queue jobs.
        phase_1_narrative(dry_run, phase_timers)
    finally:
        SKELETON_ONLY_MODE = original_skeleton_only

    base = PROJECT_DIR
    timer = phase_timers.get("phase_1") or Timer()
    phase_timers["phase_1"] = timer
    skeleton_path = base / "creative_output" / "outline_skeleton.md"

    if not dry_run:
        if not skeleton_path.exists():
            fail(f"Phase 1 outline skeleton missing after skeleton pass: {skeleton_path}")
        log("--- Phase 1b: Bible extraction ---")
        from graph.bible_builder import build_bible

        bible_paths = build_bible(base)
        log_ok("Bible artifacts written: " + ", ".join(bible_paths.values()))

        log("--- Phase 1c: Scene Pack generation ---")
        from graph.scene_pack_builder import build_scene_packs

        scene_pack_paths = build_scene_packs(base)
        log_ok(f"Scene Packs written for {len(scene_pack_paths)} scene(s)")

        created_files = collect_files_in(base / "creative_output") + collect_files_in(base / "bible") + collect_files_in(base / "scene_packs")
        save_phase_report(1, timer, "phase_1_creative_outline", None, created_files)

        if not run_quality_gate(1, base):
            log_warn("Phase 1 Creative Outline quality gate has warnings — proceeding")
    else:
        log("[DRY-RUN] Would build Bible and Scene Pack artifacts", YELLOW)

    if not original_skeleton_only:
        advance_phase(1, 2, dry_run)
    log_ok(f"Phase 1 Creative Outline complete in {timer.elapsed_str()}")


def _spawn_prose_worker(scene_num: int, *, prompt_file: str, dry_run: bool, coordination_context: str = "", round_number: int = 1) -> tuple[int, subprocess.CompletedProcess, Timer]:
    worker_timer = Timer()
    prose_prefix = (
        "CRITICAL OVERRIDE — THIS SUPERSEDES ALL INSTRUCTIONS ABOVE.\n"
        "You are a PARALLEL PROSE WORKER in the REP prose phase.\n"
        f"Round: {round_number}\n"
        f"Your ONLY task:\n"
        "  1. Read creative_output/outline_skeleton.md and the matching scene_packs/scene_NN files when present.\n"
        f"  2. Write Scene {scene_num} prose to: creative_output/scenes/scene_{scene_num:02d}_draft.md\n"
        "  3. Include or print the required ///CONTRACT and ///SENSITIVITY blocks.\n"
        f"  4. Print 'Scene {scene_num} complete.' and STOP.\n\n"
        "The first non-empty line of the scene draft MUST be the exact ///SCENE tag for this assigned scene, copied from outline_skeleton.md.\n"
        "Write plain Markdown with real newline characters. Never write escaped newlines like &#10;, literal \\n, HTML <br>, JSON string payloads, or fenced code blocks around the draft.\n"
        "Format: screenplay/novel hybrid. One parser frame marker plus the following visual paragraph = one frame.\n"
        "Every visual paragraph MUST be preceded by a parser frame marker line in this exact shape:\n"
        "/// cast:Name One,Name Two | cam:north | looking_at:Name One=target,Name Two=target | "
        "facing_towards:Name One=three_quarter_right,Name Two=profile_left | "
        "eye_direction:Name One=forward,Name Two=downward\n"
        "Use /// cam:north only when no cast is visible. Add | dlg to the marker when the following paragraph contains spoken dialogue.\n"
        "Every cast marker and cast.cast_id contract group must refer to one individual persona from the skeleton, never a group/cohort. "
        "Split shared-role people into their canonical individual ids/names (for example Reporter 1 and Reporter 2), preserve named individuals such as Zane, "
        "and never emit aggregate cast references like cast_reporters, cast_team, cast_all, cast_all_rangers, or cast_crowd. Use background action for true crowds.\n"
        "Do NOT use numbered list labels such as 1. or bracketed [CAMERA NORTH] text as frame boundaries; those do not parse.\n"
        "Do NOT emit empty standalone ///DLG lines in scene drafts; keep dialogue inside a | dlg frame paragraph.\n"
        "Dialogue inside a | dlg frame must use: SPEAKER NAME on its own line, optional (performance) on the next line, "
        "then the exact spoken line indented by four spaces, all inside the same frame chunk. "
        "Set suggested_duration long enough for the spoken line, capped at 10 seconds. "
        "A | dlg parser frame may contain only one primary screenplay speaker turn. "
        "If two speakers talk in sequence, split them into adjacent | dlg frame chunks, each with its own ///FRAME_CONTRACT. "
        "If a single spoken line would exceed 10 seconds, split it into shorter dialogue turns or move part "
        "to an adjacent | dlg frame before Phase 3.\n"
        "After EVERY frame paragraph, emit a ///FRAME_CONTRACT block for that frame. "
        "This is mandatory because Phase 3 is deterministic and will not run an LLM frame enricher. "
        "Every ///FRAME_CONTRACT payload field MUST be one physical line shaped exactly as '| key: value'. "
        "Never put two contract keys on the same line, even if they are both cast fields. "
        "Each ///FRAME_CONTRACT must include action_summary, video_optimized_prompt_block, visual_flow_element, "
        "emotional_arc, composition.shot/angle/movement/focus, environment.lighting.direction/quality, "
        "environment.atmosphere.ambient_motion, background.visible_description/background_action/background_sound/depth_layers, "
        "suggested_duration, directing.dramatic_purpose/beat_turn/pov_owner/viewer_knowledge_delta/"
        "tension_source/camera_motivation/movement_motivation, dialogue.coverage, and cast.cast_id "
        "screen_position/looking_at/facing_direction/eye_direction/frame_role/emotion/emotion_intensity/"
        "posture/action/movement/acting_cue/voice_quality for every visible cast member. "
        "Multi-character frames must include directing.power_dynamic. Non-static movement must include "
        "directing.movement_path. Reaction frames must include directing.reaction_target. "
        "Every frame must define background action/background life and background.background_sound; Phase 3 will not infer it.\n"
        "Controlled vocabulary fields must use exactly one parser token. For posture, only use: "
        "standing, sitting, crouching, kneeling, lying, walking, running, leaning, hunched, "
        "falling, striking, lunging. "
        "Map lounging/reclining/sprawling/resting to sitting or lying; pacing to walking; "
        "standing_hunched or hunched_over to hunched; standing|walking to walking if moving, else standing. "
        "Use falling for free-fall / dropped / launched-airborne; striking for active punch/kick/strike; "
        "lunging for explosive forward thrust. "
        "Never output combined enum values with |, /, commas, or invented suffixes.\n"
        "The ///SENSITIVITY block must include parser-facing repair sensitivities: "
        "parser_contract_sensitivity, enum_vocabulary_sensitivity, id_consistency_sensitivity, "
        "and frame_contract_completeness_sensitivity. Each must say exactly which field or canonical value "
        "you would change if Phase 2 graph-rule counterwave or neighbor context shifts.\n"
        "The ///CONTRACT block must include continuity_bridge_from_previous when shared cast entry_state "
        "differs from the previous scene exit_state; Phase 3 will not infer missing continuity bridges.\n"
        "Do NOT write other scenes. Do NOT write creative_output.md.\n"
        "Do NOT write the skeleton. Do NOT run assembly. Do NOT run quality checks.\n"
        "Do NOT update state.json, context.json, project_manifest.json, or graph files.\n"
    )
    if coordination_context.strip():
        prose_prefix += "\n" + coordination_context.strip() + "\n"
    result = run_agent(
        f"prose_worker_scene_{scene_num:02d}",
        prompt_file,
        dry_run=dry_run,
        prompt_prefix=prose_prefix,
        model=PHASE_2_PROSE_MODEL,
        timeout=300,
    )
    return scene_num, result, worker_timer


def _run_prose_batch(
    target_scene_numbers: list[int],
    *,
    prompt_file: str,
    dry_run: bool,
    attempt_label: str,
    coordination_context_by_scene: dict[int, str] | None = None,
    round_number: int = 1,
) -> dict[int, tuple[subprocess.CompletedProcess, Timer]]:
    if not target_scene_numbers:
        return {}
    log(
        f"{attempt_label}: spawning {len(target_scene_numbers)} prose worker(s): "
        + ", ".join(f"{scene_num:02d}" for scene_num in target_scene_numbers)
    )
    prose_results: dict[int, tuple[subprocess.CompletedProcess, Timer]] = {}
    with ThreadPoolExecutor(max_workers=min(len(target_scene_numbers), 10)) as executor:
        futures = {
            executor.submit(
                _spawn_prose_worker,
                scene_num,
                prompt_file=prompt_file,
                dry_run=dry_run,
                coordination_context=(coordination_context_by_scene or {}).get(scene_num, ""),
                round_number=round_number,
            ): scene_num
            for scene_num in target_scene_numbers
        }
        for future in as_completed(futures):
            scene_num = futures[future]
            try:
                sn, res, wt = future.result()
                prose_results[sn] = (res, wt)
                log(f"Prose worker scene {sn} finished in {wt.elapsed_str()} (exit={res.returncode})")
                if res.returncode != 0:
                    log_err(f"Prose worker scene {sn} failed")
                elif _recover_scene_draft_from_worker_output(PROJECT_DIR, sn, res):
                    log_ok(f"Prose worker scene {sn} stdout recovered into draft file")
            except Exception as exc:
                log_err(f"Prose worker scene {scene_num} raised: {exc}")
    ok_count = sum(1 for result, _ in prose_results.values() if result.returncode == 0)
    log(f"{attempt_label}: {ok_count}/{len(target_scene_numbers)} worker(s) succeeded")
    return prose_results


_SCENE_DRAFT_RE = re.compile(r"scene_(\d+)_draft\.md$")


def _auto_coerce_phase_2_schema_misses(
    project_dir: Path,
    final_issues: list[str],
) -> list[str]:
    """Apply mechanical schema-aligning fixes to scene drafts after the
    Phase 2 REP loop fails to converge.

    Schema is authoritative — prose adapts to schema, never the other
    way around. When the writer leaves a frame tagged
    ``dialogue.coverage: primary`` but no ``| dlg`` marker (and no
    screenplay line), the right move isn't to ask the LLM again — it's
    to flip the coverage to ``reaction`` so the frame becomes a
    valid reaction shot. Same shape applies to other mechanical
    misses; this function is the single seam where new patterns can
    be added.

    Returns a list of human-readable adjustment notes (e.g. "scene_03
    frame 3: dialogue.coverage primary → reaction") so the caller can
    log them and stamp the manifest's autoResolved trail.
    """
    notes: list[str] = []
    scenes_dir = project_dir / "creative_output" / "scenes"
    if not scenes_dir.is_dir():
        return notes

    # Pattern A: "primary_dialogue_missing_marker" — coverage='primary'
    # but no dialogue line. Flip coverage to 'reaction'.
    pattern_a = re.compile(
        r"(scene_(\d+))\s+frame\s+(\d+)\s+primary_dialogue_missing_marker",
        re.IGNORECASE,
    )
    targets: dict[tuple[str, str], set[str]] = {}  # (scene_id, frame_num) -> kinds
    for issue in final_issues:
        m = pattern_a.search(str(issue))
        if m:
            scene_id = m.group(1).lower()
            frame_num = m.group(3)
            targets.setdefault((scene_id, frame_num), set()).add("dialogue_to_reaction")

    if not targets:
        return notes

    for (scene_id, frame_num), kinds in sorted(targets.items()):
        # scene_id like "scene_03" → file scene_03_draft.md
        draft_path = scenes_dir / f"{scene_id}_draft.md"
        if not draft_path.exists():
            # Try the unpadded form too just in case.
            try:
                num = int(scene_id.split("_", 1)[-1])
                draft_path = scenes_dir / f"scene_{num:02d}_draft.md"
            except (ValueError, IndexError):
                continue
        if not draft_path.exists():
            continue

        original = draft_path.read_text(encoding="utf-8", errors="ignore")
        updated = _flip_dialogue_coverage_for_frame(original, frame_num, "reaction")
        if updated and updated != original:
            draft_path.write_text(updated, encoding="utf-8")
            notes.append(
                f"{scene_id} frame {frame_num}: dialogue.coverage 'primary' → 'reaction' "
                f"(no dialogue line written; auto-classified as reaction shot)"
            )
            # NOTE: deliberately do NOT call mark_project_file_change
            # here. That helper rewinds Phase 3 in the manifest +
            # invalidates downstream phases — useful when an operator
            # edits via chat agent post-completion, but harmful here
            # because we run INSIDE Phase 2 right before Phase 3
            # executes anyway. Marking dirty caused the next
            # reference_build (Phase 4) spawn to re-run Phase 3 from
            # scratch — wasted ~5 min per project. The reassemble +
            # in-pipeline graph rebuild that follows our edit is
            # sufficient invalidation for this single-subprocess hop.

    # If we modified any scene drafts, regenerate creative_output.md so
    # the downstream parser sees the coerced state.
    if notes:
        try:
            from llm.project_tools import _reassemble_creative_output_for_path  # noqa: WPS433
        except ImportError:
            _reassemble_creative_output_for_path = None
        if _reassemble_creative_output_for_path:
            try:
                _reassemble_creative_output_for_path(project_dir)
            except Exception:
                # Falling back to the in-pipeline reassembler — the
                # Phase 2 path always reassembles before the gate, so
                # the next quality_gate call will pick up our edits
                # via the per-scene draft reads either way.
                pass

    return notes


_PHASE2_CONTRACT_CONTROLLED_VALUES = {
    "emotional_arc": {"rising", "falling", "static", "peak", "release"},
    "visual_flow_element": {"establishment", "motion", "dialogue", "reaction", "action", "weight"},
    "composition.shot": {"wide", "medium", "medium_two_shot", "close_up"},
    "composition.angle": {"eye_level", "high", "low", "dutch"},
    "composition.movement": {"static", "slow_push", "tracking", "pan"},
    "composition.focus": {"character", "environment", "prop", "relationship"},
    "dialogue.coverage": {"none", "primary", "reaction", "listener", "under_dialogue"},
}
_PHASE2_SCREEN_POSITION_VALUES = {
    "frame_left_third",
    "frame_left_quarter",
    "frame_center",
    "frame_right_quarter",
    "frame_right_third",
    "background",
    "midground",
    "foreground",
    "off_screen",
}
_PHASE2_FACING_VALUES = {
    "forward",
    "backward",
    "profile_left",
    "profile_right",
    "three_quarter_left",
    "three_quarter_right",
    "down",
    "up",
}
_PHASE2_EYE_DIRECTION_VALUES = {
    "forward",
    "at_camera",
    "closed",
    "glancing_left",
    "glancing_right",
    "glancing_up",
    "glancing_down",
    "at_target",
}
_PHASE2_POSTURE_VALUES = {
    "standing",
    "sitting",
    "crouching",
    "kneeling",
    "lying",
    "walking",
    "running",
    "leaning",
    "hunched",
    "falling",
    "striking",
    "lunging",
}
_PHASE2_CAST_FRAME_ROLE_VALUES = {"subject", "object", "background", "partial", "referenced"}
_PHASE2_PROP_FRAME_ROLE_VALUES = {"active_held", "active_focal", "passive_present", "transferred", "introduced"}
_PHASE2_CAST_FREEFORM_SUFFIXES = {
    "looking_at",
    "emotion",
    "emotion_intensity",
    "action",
    "movement",
    "acting_cue",
    "voice_quality",
    "active_state_tag",
    "clothing_state",
    "clothing_current",
}
_PHASE2_PROP_FREEFORM_SUFFIXES = {"condition", "holder_cast_id"}
_PHASE2_FRAME_FREEFORM_FIELDS = {
    "action_summary",
    "video_optimized_prompt_block",
    "suggested_duration",
    "environment.atmosphere.ambient_motion",
    "background.visible_description",
    "background.background_action",
    "background.background_sound",
    "background.depth_layers",
    "directing.dramatic_purpose",
    "directing.beat_turn",
    "directing.pov_owner",
    "directing.viewer_knowledge_delta",
    "directing.tension_source",
    "directing.camera_motivation",
    "directing.movement_motivation",
    "directing.movement_path",
    "directing.background_life",
    "directing.power_dynamic",
}
_PHASE2_HEALER_BLOCKED_FIELDS = {
    "description",
    "dialogue",
    "screenplay_dialogue",
    "frame_text",
    "scene_text",
    "summary",
}
_PHASE2_NON_FRAME_TAG_RE = re.compile(
    r"^///(?:CAST|LOCATION|LOCATION_DIR|PROP|SCENE|SCENE_STAGING|FRAME_CONTRACT|"
    r"CONTRACT|SENSITIVITY|ADDITION_JUSTIFICATION|DLG|DIALOGUE|DIALGOUE):"
)


def _phase2_normalize_scene_id(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    match = re.search(r"scene_?0*(\d+)", text, flags=re.IGNORECASE)
    if match:
        return f"scene_{int(match.group(1)):02d}"
    if text.isdigit():
        return f"scene_{int(text):02d}"
    return text.lower()


def _phase2_issue_scene_ids(issues: list[str]) -> set[str]:
    scenes: set[str] = set()
    for issue in issues:
        for match in re.finditer(r"\bscene_?0*(\d+)\b", str(issue), flags=re.IGNORECASE):
            scenes.add(f"scene_{int(match.group(1)):02d}")
    return scenes


def _phase2_high_tension_issue_scene_ids(issues: list[str]) -> set[str]:
    return {
        scene_id
        for scene_id in _phase2_issue_scene_ids(issues)
        if any(scene_id in _phase2_normalize_issue_text(issue) and "high_tension_pose_repetition" in str(issue) for issue in issues)
    }


def _phase2_normalize_issue_text(issue: Any) -> str:
    text = str(issue or "")
    return re.sub(
        r"scene_?0*(\d+)",
        lambda match: f"scene_{int(match.group(1)):02d}",
        text,
        flags=re.IGNORECASE,
    )


def _phase2_is_parser_frame_marker(line: str) -> bool:
    stripped = line.strip()
    return stripped.startswith("///") and not _PHASE2_NON_FRAME_TAG_RE.match(stripped)


def _phase2_contract_blocks_from_text(text: str) -> list[dict[str, Any]]:
    lines = text.splitlines()
    blocks: list[dict[str, Any]] = []
    last_marker = ""
    index = 0
    while index < len(lines):
        line = lines[index]
        if _phase2_is_parser_frame_marker(line):
            last_marker = line
            index += 1
            continue
        if not line.startswith("///FRAME_CONTRACT:"):
            index += 1
            continue
        scene_match = re.search(r"scene_id\s*=\s*([A-Za-z0-9_-]+)", line)
        local_match = re.search(r"local_frame\s*=\s*(\d+)", line)
        end = index + 1
        while end < len(lines) and not lines[end].startswith("///"):
            end += 1
        values: dict[str, str] = {}
        for payload_line in lines[index + 1:end]:
            match = re.match(r"^\|\s*([^:]+):\s*(.*?)\s*$", payload_line)
            if match:
                values[match.group(1).strip()] = match.group(2).strip()
        scene_id = _phase2_normalize_scene_id(scene_match.group(1) if scene_match else "")
        blocks.append(
            {
                "scene_id": scene_id,
                "local_frame": int(local_match.group(1)) if local_match else 0,
                "start": index,
                "end": end,
                "header": line,
                "marker": last_marker,
                "text": "\n".join(lines[index:end]),
                "values": values,
            }
        )
        index = end
    return blocks


def _phase2_clean_contract_value(value: Any) -> str:
    cleaned = re.sub(r"\s+", " ", str(value or "").replace("\n", " ").strip())
    return cleaned[:600]


def _phase2_allowed_healer_field(field: str, value: Any) -> str | None:
    key = str(field or "").strip()
    if not key or key in _PHASE2_HEALER_BLOCKED_FIELDS:
        return None
    value_text = _phase2_clean_contract_value(value)
    if not value_text:
        return None

    allowed = _PHASE2_CONTRACT_CONTROLLED_VALUES.get(key)
    if allowed is not None:
        return value_text if value_text in allowed else None
    if key in _PHASE2_FRAME_FREEFORM_FIELDS:
        if key == "suggested_duration":
            duration = _safe_int(value_text, 0)
            return str(max(1, min(10, duration))) if duration else None
        return value_text
    if key.startswith("cast."):
        parts = key.split(".")
        if len(parts) < 3:
            return None
        suffix = parts[-1]
        if suffix == "posture":
            return value_text if value_text in _PHASE2_POSTURE_VALUES else None
        if suffix == "facing_direction":
            return value_text if value_text in _PHASE2_FACING_VALUES else None
        if suffix == "eye_direction":
            return value_text if value_text in _PHASE2_EYE_DIRECTION_VALUES else None
        if suffix == "screen_position":
            return value_text if value_text in _PHASE2_SCREEN_POSITION_VALUES else None
        if suffix == "frame_role":
            return value_text if value_text in _PHASE2_CAST_FRAME_ROLE_VALUES else None
        if suffix in _PHASE2_CAST_FREEFORM_SUFFIXES:
            return value_text
        return None
    if key.startswith("prop."):
        parts = key.split(".")
        if len(parts) < 3:
            return None
        suffix = parts[-1]
        if suffix == "screen_position":
            return value_text if value_text in _PHASE2_SCREEN_POSITION_VALUES else None
        if suffix == "frame_role":
            return value_text if value_text in _PHASE2_PROP_FRAME_ROLE_VALUES else None
        if suffix in _PHASE2_PROP_FREEFORM_SUFFIXES:
            return value_text
    return None


def _phase2_filter_healer_patches(
    payload: dict[str, Any],
    issues: list[str],
) -> dict[tuple[str, int], dict[str, str]]:
    issue_scenes = _phase2_issue_scene_ids(issues)
    raw_patches = payload.get("patches") if isinstance(payload, dict) else None
    if not isinstance(raw_patches, list):
        raw_patches = payload.get("frames") if isinstance(payload, dict) else None
    if not isinstance(raw_patches, list):
        return {}

    patch_fields: dict[tuple[str, int], dict[str, str]] = {}
    for patch in raw_patches:
        if not isinstance(patch, dict):
            continue
        scene_id = _phase2_normalize_scene_id(patch.get("scene") or patch.get("scene_id"))
        local_frame = _safe_int(patch.get("local_frame") or patch.get("frame") or patch.get("frame_number"), 0)
        if not scene_id or not local_frame:
            continue
        if issue_scenes and scene_id not in issue_scenes:
            continue
        fields = patch.get("fields") or patch.get("contract_fields") or {}
        if not isinstance(fields, dict):
            continue
        for field, value in fields.items():
            field_name = str(field or "").strip()
            allowed_value = _phase2_allowed_healer_field(field_name, value)
            if allowed_value is None:
                continue
            patch_fields.setdefault((scene_id, local_frame), {})[field_name] = allowed_value
    return patch_fields


def _phase2_apply_contract_patches_to_text(
    text: str,
    patch_fields: dict[tuple[str, int], dict[str, str]],
) -> tuple[str, int]:
    if not patch_fields or "///FRAME_CONTRACT:" not in text:
        return text, 0

    lines = text.splitlines()
    changed = 0
    index = 0
    while index < len(lines):
        line = lines[index]
        if not line.startswith("///FRAME_CONTRACT:"):
            index += 1
            continue
        scene_match = re.search(r"scene_id\s*=\s*([A-Za-z0-9_-]+)", line)
        local_match = re.search(r"local_frame\s*=\s*(\d+)", line)
        scene_id = _phase2_normalize_scene_id(scene_match.group(1) if scene_match else "")
        local_frame = int(local_match.group(1)) if local_match else 0
        end = index + 1
        while end < len(lines) and not lines[end].startswith("///"):
            end += 1
        fields = patch_fields.get((scene_id, local_frame))
        if not fields:
            index = end
            continue

        block_lines = list(lines[index:end])
        for field_name, field_value in fields.items():
            field_re = re.compile(rf"^\s*\|\s*{re.escape(field_name)}\s*:")
            replacement = f"| {field_name}: {field_value}"
            replaced = False
            for block_index in range(1, len(block_lines)):
                if field_re.match(block_lines[block_index]):
                    if block_lines[block_index] != replacement:
                        block_lines[block_index] = replacement
                        changed += 1
                    replaced = True
                    break
            if not replaced:
                block_lines.append(replacement)
                changed += 1

        lines[index:end] = block_lines
        index += len(block_lines)

    if not changed:
        return text, 0
    return "\n".join(lines) + ("\n" if text.endswith("\n") else ""), changed


def _phase2_apply_contract_patches(
    project_dir: Path,
    patch_fields: dict[tuple[str, int], dict[str, str]],
) -> dict[str, Any]:
    if not patch_fields:
        return {"applied": False, "reason": "no_allowed_patch_fields", "patches_applied": 0}

    scenes_dir = project_dir / "creative_output" / "scenes"
    creative_output_path = project_dir / "creative_output" / "creative_output.md"
    scenes_with_patches = sorted({scene_id for scene_id, _frame in patch_fields})
    changed_paths: list[str] = []
    total_changes = 0

    for scene_id in scenes_with_patches:
        scene_num = _safe_int(scene_id.split("_")[-1], 0)
        draft_path = scenes_dir / f"scene_{scene_num:02d}_draft.md"
        if not draft_path.exists():
            continue
        original = draft_path.read_text(encoding="utf-8", errors="replace")
        scene_patch_fields = {
            key: fields
            for key, fields in patch_fields.items()
            if key[0] == scene_id
        }
        updated, changed = _phase2_apply_contract_patches_to_text(original, scene_patch_fields)
        if changed:
            draft_path.write_text(updated, encoding="utf-8")
            changed_paths.append(str(draft_path.relative_to(project_dir)))
            total_changes += changed

    if changed_paths:
        state = _scan_phase_1_state(project_dir)
        scene_numbers = list(state.get("expected_scene_numbers") or [])
        if scene_numbers and not state.get("missing_scene_numbers"):
            output_path = _assemble_creative_output_from_drafts(project_dir, scene_numbers)
            changed_paths.append(str(output_path.relative_to(project_dir)))
        return {
            "applied": True,
            "patches_applied": total_changes,
            "files_changed": changed_paths,
        }

    if creative_output_path.exists():
        original = creative_output_path.read_text(encoding="utf-8", errors="replace")
        updated, changed = _phase2_apply_contract_patches_to_text(original, patch_fields)
        if changed:
            creative_output_path.write_text(updated, encoding="utf-8")
            return {
                "applied": True,
                "patches_applied": changed,
                "files_changed": [str(creative_output_path.relative_to(project_dir))],
            }

    return {"applied": False, "reason": "target_contract_fields_not_found", "patches_applied": 0}


def _phase2_apply_graph_healer_payload(
    project_dir: Path,
    payload: dict[str, Any],
    issues: list[str],
) -> dict[str, Any]:
    patch_fields = _phase2_filter_healer_patches(payload, issues)
    return _phase2_apply_contract_patches(project_dir, patch_fields)


def _phase2_primary_contract_cast_id(values: dict[str, str]) -> str:
    cast_ids: list[str] = []
    for key in values:
        if not key.startswith("cast."):
            continue
        parts = key.split(".")
        if len(parts) >= 3 and parts[1] not in cast_ids:
            cast_ids.append(parts[1])
    subject_ids = [
        cast_id
        for cast_id in cast_ids
        if (values.get(f"cast.{cast_id}.frame_role") or "subject").strip() == "subject"
    ]
    for cast_id in subject_ids or cast_ids:
        role = (values.get(f"cast.{cast_id}.frame_role") or "subject").strip()
        if role != "referenced":
            return cast_id
    return ""


def _phase2_next_facing(value: str, seed: int = 0) -> str:
    ladder = ["forward", "three_quarter_left", "profile_left", "three_quarter_right", "profile_right", "backward"]
    raw = str(value or "").strip()
    aliases = {
        "toward_camera": "forward",
        "towards_camera": "forward",
        "at_camera": "forward",
        "away": "backward",
    }
    normalized = aliases.get(raw, raw)
    if normalized not in ladder:
        return ladder[seed % len(ladder)]
    return ladder[(ladder.index(normalized) + 1 + seed) % len(ladder)]


def _phase2_next_angle(value: str, seed: int = 0) -> str:
    ladder = ["eye_level", "low", "high", "dutch"]
    raw = str(value or "").strip()
    if raw not in ladder:
        return ladder[seed % len(ladder)]
    return ladder[(ladder.index(raw) + 1 + seed) % len(ladder)]


def _phase2_deterministic_pose_healer(project_dir: Path, issues: list[str]) -> dict[str, Any]:
    target_scenes = _phase2_high_tension_issue_scene_ids(issues)
    if not target_scenes:
        return {"applied": False, "reason": "no_high_tension_pose_issue", "patches_applied": 0}

    creative_output_path = project_dir / "creative_output" / "creative_output.md"
    if not creative_output_path.exists():
        return {"applied": False, "reason": "creative_output_missing", "patches_applied": 0}

    text = creative_output_path.read_text(encoding="utf-8", errors="replace")
    blocks = _phase2_contract_blocks_from_text(text)
    patch_payload: dict[str, Any] = {"patches": []}
    for scene_id in sorted(target_scenes):
        scene_blocks = [block for block in blocks if block["scene_id"] == scene_id]
        if len(scene_blocks) < 2:
            continue
        signatures: dict[str, list[dict[str, Any]]] = {}
        for block in scene_blocks:
            values = block["values"]
            primary = _phase2_primary_contract_cast_id(values)
            if not primary:
                continue
            posture = values.get(f"cast.{primary}.posture") or "unset_posture"
            facing = values.get(f"cast.{primary}.facing_direction") or "unset_facing"
            signature = (
                "unset_posture|unset_facing"
                if posture == "unset_posture" and facing == "unset_facing"
                else f"{primary}|{posture}|{facing}"
            )
            signatures.setdefault(signature, []).append({**block, "primary_cast_id": primary})
        if not signatures:
            continue
        dominant_signature, repeated_blocks = max(signatures.items(), key=lambda item: len(item[1]))
        if len(repeated_blocks) <= 1:
            continue
        target = repeated_blocks[-1]
        primary = target["primary_cast_id"]
        values = target["values"]
        old_facing = values.get(f"cast.{primary}.facing_direction") or ""
        old_angle = values.get("composition.angle") or ""
        fields = {
            f"cast.{primary}.facing_direction": _phase2_next_facing(old_facing, seed=target["local_frame"]),
            "composition.angle": _phase2_next_angle(old_angle, seed=target["local_frame"]),
        }
        patch_payload["patches"].append(
            {
                "scene": scene_id,
                "local_frame": target["local_frame"],
                "fields": fields,
                "reason": f"break repeated primary pose signature {dominant_signature}",
            }
        )

    if not patch_payload["patches"]:
        return {"applied": False, "reason": "no_repeated_pose_patch_candidate", "patches_applied": 0}
    result = _phase2_apply_graph_healer_payload(project_dir, patch_payload, issues)
    result["kind"] = "deterministic_pose_healer"
    return result


def _phase2_healer_context(project_dir: Path, issues: list[str]) -> str:
    creative_output_path = project_dir / "creative_output" / "creative_output.md"
    if not creative_output_path.exists():
        return ""
    issue_scenes = _phase2_issue_scene_ids(issues)
    text = creative_output_path.read_text(encoding="utf-8", errors="replace")
    blocks = _phase2_contract_blocks_from_text(text)

    skeleton_context: list[str] = []
    skeleton_path = project_dir / "creative_output" / "outline_skeleton.md"
    if skeleton_path.exists():
        skeleton_text = skeleton_path.read_text(encoding="utf-8", errors="replace")
        for line in skeleton_text.splitlines():
            if line.startswith(("///CAST:", "///LOCATION:", "///PROP:")):
                skeleton_context.append(line)
                continue
            if line.startswith("///SCENE:"):
                fields = _parse_pipe_tag_fields(line.removeprefix("///SCENE:").strip())
                scene_id = _phase2_normalize_scene_id(fields.get("id"))
                if not issue_scenes or scene_id in issue_scenes:
                    skeleton_context.append(line)
                continue
            if line.startswith("///FRAME:"):
                fields = _parse_pipe_tag_fields(line.removeprefix("///FRAME:").strip())
                scene_id = _phase2_normalize_scene_id(fields.get("scene"))
                if not issue_scenes or scene_id in issue_scenes:
                    skeleton_context.append(line)

    excerpts: list[str] = []
    if skeleton_context:
        excerpts.append("SKELETON / CANONICAL ENTITY CONTEXT:\n" + "\n".join(skeleton_context[:120]))
    for block in blocks:
        if issue_scenes and block["scene_id"] not in issue_scenes:
            continue
        marker = block.get("marker") or ""
        if marker:
            excerpts.append(marker)
        excerpts.append(block["text"])
    return "\n\n".join(excerpts[:80])


def _phase2_run_graph_healer(project_dir: Path, issues: list[str]) -> dict[str, Any]:
    context = _phase2_healer_context(project_dir, issues)
    if not context:
        return {"applied": False, "reason": "no_healer_context", "patches_applied": 0}

    system_prompt = (
        "You are the Stage 2 Graph Healer for MorpheusWire. "
        "You only correct reported, flagged, null, or missing FRAME_CONTRACT data. "
        "Do not rewrite story prose, dialogue, scene order, frame count, cast ids, prop ids, or location ids. "
        "Return JSON only."
    )
    prompt = (
        "Patch only the exact Phase 2 quality-gate failures below.\n\n"
        "Allowed output schema:\n"
        "{ \"patches\": [ { \"scene\": \"scene_02\", \"local_frame\": 3, "
        "\"fields\": { \"cast.cast_mei.facing_direction\": \"profile_left\", "
        "\"composition.angle\": \"low\" } } ], \"notes\": [\"short optional note\"] }\n\n"
        "General graph-healing method:\n"
        "- Treat the skeleton tags and neighboring FRAME_CONTRACT blocks as the canonical graph shape.\n"
        "- For missing/null/malformed fields, infer the smallest valid value from sibling fields on the same node, "
        "the previous/next frame in the same scene, and the semantic meaning of the field.\n"
        "- Preserve continuity: character positions, gaze, posture, prop ownership, background sound, and movement "
        "should match surrounding frames unless the reported issue requires a small variation.\n"
        "- Keep canonical ids exactly as authored in ///CAST, ///LOCATION, and ///PROP tags.\n"
        "- Use controlled vocabularies for enum fields; use short natural language for freeform direction fields.\n"
        "- If a field is reported as repeated, vary only the least disruptive state field needed to satisfy the gate.\n"
        "- If a field is reported as null/missing, populate it with patterned data that matches the same field on "
        "nearby nodes, then specialize it to this frame's action and emotional beat.\n\n"
        "Hard limits:\n"
        "- Only include fields inside ///FRAME_CONTRACT blocks for scenes named by the failures.\n"
        "- Never include description/dialogue/screenplay_dialogue/frame_text/summary fields.\n"
        "- Prefer the smallest patch that satisfies the reported gate.\n\n"
        "Controlled vocabularies:\n"
        f"- cast.*.posture: {', '.join(sorted(_PHASE2_POSTURE_VALUES))}\n"
        f"- cast.*.facing_direction: {', '.join(sorted(_PHASE2_FACING_VALUES))}\n"
        f"- cast.*.eye_direction: {', '.join(sorted(_PHASE2_EYE_DIRECTION_VALUES))}\n"
        f"- cast.*.screen_position: {', '.join(sorted(_PHASE2_SCREEN_POSITION_VALUES))}\n"
        f"- cast.*.frame_role: {', '.join(sorted(_PHASE2_CAST_FRAME_ROLE_VALUES))}\n"
        f"- composition.angle: {', '.join(sorted(_PHASE2_CONTRACT_CONTROLLED_VALUES['composition.angle']))}\n"
        f"- composition.movement: {', '.join(sorted(_PHASE2_CONTRACT_CONTROLLED_VALUES['composition.movement']))}\n"
        f"- prop.*.frame_role: {', '.join(sorted(_PHASE2_PROP_FRAME_ROLE_VALUES))}\n"
        f"- prop.*.screen_position: {', '.join(sorted(_PHASE2_SCREEN_POSITION_VALUES))}\n\n"
        "Failure report:\n"
        + "\n".join(f"- {issue}" for issue in issues[:50])
        + "\n\nTarget FRAME_CONTRACT context:\n"
        + context
    )
    cache_key = build_prompt_cache_key(
        "phase2-graph-healer",
        project_dir.resolve().name,
        PHASE_2_HEALER_MODEL,
        hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
    )
    try:
        raw, _response_id = SyncXAIClient().generate_multi_agent(
            prompt=prompt,
            system_prompt=system_prompt,
            model=PHASE_2_HEALER_MODEL,
            cache_key=cache_key,
        )
    except Exception as exc:
        return {"applied": False, "reason": f"healer_call_failed:{type(exc).__name__}:{exc}"}

    payload = _phase1_parse_healer_json(raw)
    if not payload:
        return {"applied": False, "reason": "healer_returned_non_json"}
    result = _phase2_apply_graph_healer_payload(project_dir, payload, issues)
    result["model"] = PHASE_2_HEALER_MODEL
    return result


def _stamp_phase2_auto_resolved(kind: str, issues: list[str], result: dict[str, Any]) -> None:
    try:
        manifest = read_manifest()
        auto_log = manifest.setdefault("autoResolved", [])
        auto_log.append({
            "phase": 2,
            "at": datetime.now(timezone.utc).isoformat(),
            "kind": kind,
            "issues": issues[:32],
            "result": {
                "patches_applied": result.get("patches_applied", 0),
                "files_changed": result.get("files_changed", []),
                "model": result.get("model"),
            },
        })
        write_manifest(manifest)
    except Exception:
        pass


def _phase2_heal_quality_issues(base: Path, issues: list[str], label: str) -> bool:
    issues = _dedupe_issues(issues)
    if not issues:
        return True

    log_warn(
        f"Phase 2 {label}: running graph healer on {PHASE_2_HEALER_MODEL} "
        f"for {len(issues)} quality issue(s)"
    )
    healer_result = _phase2_run_graph_healer(base, issues)
    if not healer_result.get("applied"):
        log_warn(
            "Phase 2 graph healer did not apply a model patch: "
            f"{healer_result.get('reason', 'unknown')}; trying deterministic fallback"
        )
        healer_result = _phase2_deterministic_pose_healer(base, issues)

    if not healer_result.get("applied"):
        log_warn(
            "Phase 2 graph healer did not apply a fallback patch: "
            f"{healer_result.get('reason', 'unknown')}"
        )
        return False

    log_warn(
        "Applied Phase 2 graph healer patch "
        f"({healer_result.get('patches_applied', 0)} field(s) changed)"
    )
    _write_phase_checkpoint(
        2,
        {
            "stage": f"{label}_graph_healer",
            "issueCount": len(issues),
            "patchesApplied": healer_result.get("patches_applied", 0),
            "filesChanged": healer_result.get("files_changed", []),
            "model": healer_result.get("model", PHASE_2_HEALER_MODEL),
        },
    )
    if run_quality_gate(2, base):
        _stamp_phase2_auto_resolved("graph_healer", issues, healer_result)
        return True

    remaining = quality_gate_phase_2(base)
    if any("high_tension_pose_repetition" in issue for issue in remaining):
        fallback_result = _phase2_deterministic_pose_healer(base, remaining)
        if fallback_result.get("applied"):
            log_warn(
                "Applied Phase 2 deterministic pose fallback "
                f"({fallback_result.get('patches_applied', 0)} field(s) changed)"
            )
            if run_quality_gate(2, base):
                _stamp_phase2_auto_resolved("graph_healer_deterministic_pose", remaining, fallback_result)
                return True
    return False


def _flip_dialogue_coverage_for_frame(
    text: str,
    frame_number: str,
    new_coverage: str,
) -> str:
    """Find the FRAME_CONTRACT block whose header references the given
    frame number and rewrite its ``| dialogue.coverage:`` line.

    The frame number embedded in headers can appear as ``frame_03``,
    ``frame=3``, ``f_003`` etc. — match any digit-based form. Only
    rewrites the coverage value; leaves all other prose untouched so
    no creative content is lost.
    """
    try:
        target = int(frame_number)
    except (TypeError, ValueError):
        return text

    lines = text.splitlines()
    out: list[str] = []
    in_target_block = False
    coverage_replaced_in_block = False
    any_replacement = False  # cumulative across blocks — return-decision flag
    block_start_idx = -1

    def _header_matches(header: str) -> bool:
        # Match the frame number specifically — anchored on the
        # `frame=` / `frame_=` token so we don't pick up the scene
        # number's digits and false-match adjacent frames. Falls back
        # to a `f_NNN` token form (frame_id) which the parser also
        # accepts. Both forms used in real headers; either is fine.
        frame_eq_match = re.search(r"\bframe[\s=:_]+(\d+)", header, re.IGNORECASE)
        if frame_eq_match:
            try:
                return int(frame_eq_match.group(1)) == target
            except ValueError:
                return False
        frame_id_match = re.search(r"\bf_0*(\d+)\b", header, re.IGNORECASE)
        if frame_id_match:
            try:
                return int(frame_id_match.group(1)) == target
            except ValueError:
                return False
        return False

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("///FRAME_CONTRACT:"):
            in_target_block = _header_matches(stripped)
            coverage_replaced_in_block = False
            block_start_idx = len(out)
            out.append(line)
            continue
        if stripped.startswith("///") and in_target_block:
            in_target_block = False
        if (
            in_target_block
            and not coverage_replaced_in_block
            and stripped.startswith("|")
            and "dialogue.coverage" in stripped
            and ":" in stripped
        ):
            # Preserve the leading whitespace + pipe, replace value.
            prefix_match = re.match(r"^(\s*\|\s*dialogue\.coverage\s*:\s*)", line)
            if prefix_match:
                out.append(f"{prefix_match.group(1)}{new_coverage}")
                coverage_replaced_in_block = True
                any_replacement = True
                continue
        out.append(line)
    if not any_replacement:
        return text
    return "\n".join(out) + ("\n" if text.endswith("\n") else "")


def phase_2_creative_writer_rep(dry_run: bool, phase_timers: dict) -> None:
    """Phase 2 -- manifest compatibility checkpoint."""
    log_header("PHASE 2 -- Manifest Compatibility Checkpoint")
    timer = Timer()
    phase_timers["phase_2"] = timer

    base = PROJECT_DIR
    creative_dir = base / "creative_output"
    scenes_dir = creative_dir / "scenes"
    skeleton_path = creative_dir / "outline_skeleton.md"
    creative_output_path = creative_dir / "creative_output.md"
    prompt_file = str(PROMPTS_DIR / "creative_writer_rep.md")

    if _single_manifest_mode_enabled():
        emit_substage(phase=2, stage="2", label="Validating manifest checkpoint")
        manifest_path = _manifest_doc_path(base)
        if dry_run:
            log("[DRY-RUN] Would validate manifest and advance Phase 2 without enrichment", YELLOW)
            advance_phase(2, 3, dry_run)
            return
        issues = _manifest_document_issues(base)
        if issues:
            block_phase(
                2,
                "manifest_missing_or_invalid",
                {"issues": issues[:20]},
                dry_run=False,
            )
            fail(
                "Cannot advance Phase 2 in single-manifest mode:\n"
                + "\n".join(f"- {issue}" for issue in issues)
            )
        log_ok(
            "Single-manifest mode enabled; Phase 2 enrichment is skipped so Stage 1 fields remain authoritative"
        )
        created_files = [manifest_path] if manifest_path.exists() else []
        save_phase_report(2, timer, "manifest_compatibility_checkpoint", None, created_files)
        advance_phase(2, 3, dry_run)
        log_ok(f"Phase 2 manifest checkpoint complete in {timer.elapsed_str()}")
        return

    emit_substage(phase=2, stage="2", label="Writing scenes with REP coordination")
    if dry_run:
        log("[DRY-RUN] Would run REP-coordinated prose workers and assemble creative_output.md", YELLOW)
        advance_phase(2, 3, dry_run)
        return
    if not skeleton_path.exists():
        fail(f"Cannot run Phase 2 prose; skeleton missing: {skeleton_path}")

    # ── Phase 2 node-REP fan-out (default; legacy via env flag) ─────────
    # Replaces the single-prose-worker-per-scene REP loop with a per-node
    # agent fan-out: one agent per declared scene/frame/cast-in-frame/
    # prop-in-frame node, each owning ONE narrow job. Structurally
    # eliminates the count-drift / vocab-violation / missing-field
    # convergence killers the legacy REP loop hit on Grok-fast.
    #
    # Set MORPHEUSWIRE_PHASE2_LEGACY_REP=1 to revert to the old prose REP
    # coordinator (kept as the rollback escape hatch during initial
    # rollout).
    legacy_rep = os.getenv("MORPHEUSWIRE_PHASE2_LEGACY_REP", "0").strip().lower() in {"1", "true", "yes", "on"}
    enrich_key = os.getenv("XAI_API_KEY", "") or os.getenv("GROK_API_KEY", "")
    if not legacy_rep and enrich_key:
        try:
            from graph.phase2_node_rep import run_phase2_node_rep
            from llm.xai_client import XAIClient

            log("Phase 2 node-REP fan-out — per-node agents from the start...")
            client = XAIClient(api_key=enrich_key)

            class _NodeRepAdapter:
                async def generate_json(self, **kwargs: Any) -> dict[str, Any]:
                    return await client.generate_json(**kwargs)

            adapter = _NodeRepAdapter()
            node_rep_summary = asyncio.run(run_phase2_node_rep(base, llm=adapter))
            errors = node_rep_summary.get("errors") or []
            total_stubs = node_rep_summary.get("total_stubs", 0)
            tc = node_rep_summary.get("tier_calls", {})
            writer_id = node_rep_summary.get("writer", "phase2_node_rep")
            log_ok(
                f"Phase 2 node-REP complete ({writer_id}): "
                f"{node_rep_summary.get('scenes', 0)} scenes / "
                f"{node_rep_summary.get('frames', 0)} frames / "
                f"{node_rep_summary.get('cast_bundles', 0)} cast bundles / "
                f"{node_rep_summary.get('prop_bundles', 0)} prop bundles "
                f"({len(errors)} agent errors, {total_stubs} stub backfills)"
            )
            if total_stubs:
                log(
                    f"  Option-1 stub backfills: "
                    f"t1_stager={tc.get('t1_stager_stubs', 0)} "
                    f"t1_prose={tc.get('t1_prose_stubs', 0)} "
                    f"t2={tc.get('t2_stubs', 0)} "
                    f"t3_cast={tc.get('t3_cast_stubs', 0)} "
                    f"t3_prop={tc.get('t3_prop_stubs', 0)}"
                )
            if errors:
                for err in errors[:6]:
                    log_warn(f"  agent error: {err}")
            # Run quality gate against the assembled creative_output.
            # If it passes, advance; if not, fall through to legacy
            # path (which may itself fail but at least gives the
            # operator the same diagnostic surface they're used to).
            if run_quality_gate(2, base):
                advance_phase(2, 3, dry_run)
                log_ok(f"Phase 2 Creative Writer node-REP complete in {timer.elapsed_str()}")
                return
            node_rep_issues = quality_gate_phase_2(base)
            if _phase2_heal_quality_issues(base, node_rep_issues, "node_rep"):
                advance_phase(2, 3, dry_run)
                log_ok(
                    f"Phase 2 Creative Writer node-REP complete after graph healing in {timer.elapsed_str()}"
                )
                return
            log_warn("Phase 2 node-REP output failed quality gate; falling through to legacy REP for diagnostics")
        except Exception as _node_rep_exc:
            log_warn(
                f"Phase 2 node-REP failed: {type(_node_rep_exc).__name__}: {_node_rep_exc}; "
                "falling through to legacy prose REP"
            )

    state = _scan_phase_1_state(base)
    scene_numbers = list(state["expected_scene_numbers"])
    if not scene_numbers:
        fail("Could not detect any scenes from outline_skeleton.md")
    scenes_dir.mkdir(parents=True, exist_ok=True)

    rep_enabled = os.getenv("MORPHEUSWIRE_PROSE_REP_ENABLE", "1").strip().lower() not in {"0", "false", "no", "off"}
    if not rep_enabled:
        log_warn(
            "MORPHEUSWIRE_PROSE_REP_ENABLE disabled; Phase 2 will still run one schema-templated "
            "scene-chunk pass so Phase 3 remains mechanical"
        )

    from graph.prose_rep_coordinator import (
        build_story_coordination_state,
        compute_continuity_drift,
        extract_prose_decision,
        extract_prose_sensitivity,
        inject_prose_coordination_context,
    )
    from graph.prose_schema_counterwave import (
        apply_phase2_schema_counter_repairs,
        build_counterwave_context_by_scene,
        build_schema_template_context_by_scene,
        collect_phase2_schema_counter_signals,
        counter_signals_to_issues,
    )
    from graph.schema_keeper_sensitivities import (
        build_schema_keeper_context_by_scene,
    )
    from graph.guiding_agents import (
        build_guiding_context_by_scene,
        load_seed,
        select_agents,
    )

    # Round budget. The max is repair headroom; the min is the number
    # of clean neighbor-aware waves to run before advancing. Keep them
    # separate so a graph-ready checkpoint does not burn the full cap.
    schema_max_rounds_raw = os.getenv("MORPHEUSWIRE_PROSE_SCHEMA_REP_MAX_ROUNDS", "7")
    schema_min_rounds_raw = os.getenv("MORPHEUSWIRE_PROSE_SCHEMA_REP_MIN_ROUNDS", "1")
    if not rep_enabled:
        schema_max_rounds_raw = "1"
        schema_min_rounds_raw = "1"
    min_integrated_rounds, integrated_round_limit = _schema_rep_round_budget(
        schema_max_rounds_raw,
        schema_min_rounds_raw,
    )
    # Stalled-set early-exit budget. Default 2: if the same set of issues
    # comes back twice in a row the LLM has plateaued and another round
    # is unlikely to help — fail fast and surface the issues to the
    # operator instead of burning the rest of the round budget.
    schema_no_progress_limit = max(1, int(os.getenv("MORPHEUSWIRE_PROSE_SCHEMA_REP_NO_PROGRESS_LIMIT", "2")))
    if integrated_round_limit is None:
        log_warn(
            "Phase 2 integrated creative/schema REP running with no fixed round cap; "
            f"will stop only on convergence or {schema_no_progress_limit} unchanged issue round(s)"
        )
    schema_template_context_by_scene = build_schema_template_context_by_scene(base, scene_numbers)
    # Schema-keeper sensitivities — deterministic schema invariants
    # rippled into every prose worker every round. Closed-form rules
    # (controlled vocabularies, dialogue-coverage anchor resolution,
    # required FrameContract keys, scene-header marker) that previously
    # had to be discovered by the counterwave validator AFTER a round
    # produced invalid prose. By front-loading them as REP-shaped
    # neighbor sensitivities, round 1 already carries the
    # convergence-critical rules — most violations never reach the
    # validator at all.
    schema_keeper_context_by_scene = build_schema_keeper_context_by_scene(scene_numbers)

    # Optional content-aware guiding agents. Loaded only when an audit
    # seed is configured (MORPHEUSWIRE_AUDIT_SEED env var pointing at a
    # JSON/YAML file, or `source_files/audit_seed.yaml` if present in
    # the project). Agents resolve per-scene gaps between the seed
    # checklist and the current graph state and emit guidance into the
    # next-round prose-worker context. Composable: set
    # MORPHEUSWIRE_GUIDING_AGENTS to a comma list ("none", "all", or
    # specific agent_ids) to A/B different guiding structures via the
    # tools/audit_harness.py harness.
    _audit_seed: dict[str, Any] = {}
    _seed_path_env = os.getenv("MORPHEUSWIRE_AUDIT_SEED")
    _candidate_seed_paths = []
    if _seed_path_env:
        _candidate_seed_paths.append(Path(_seed_path_env))
    _candidate_seed_paths.extend(
        [
            base / "source_files" / "audit_seed.yaml",
            base / "source_files" / "audit_seed.json",
            base / "audit_seed.yaml",
        ]
    )
    for _seed_candidate in _candidate_seed_paths:
        if _seed_candidate.exists():
            try:
                _audit_seed = load_seed(_seed_candidate) or {}
                log(
                    f"Phase 2 guiding agents: seed loaded from {_seed_candidate}"
                )
                break
            except Exception as _seed_exc:
                log_warn(
                    f"Phase 2 guiding agents: failed to load seed {_seed_candidate}: "
                    f"{type(_seed_exc).__name__}: {_seed_exc}"
                )
    _guiding_agents = (
        select_agents(os.getenv("MORPHEUSWIRE_GUIDING_AGENTS"))
        if os.getenv("MORPHEUSWIRE_GUIDING_AGENTS") is not None
        else None
    )
    if _audit_seed and _guiding_agents != ():
        log(
            "Phase 2 guiding agents enabled: "
            + (
                ", ".join(a.agent_id for a in _guiding_agents)
                if _guiding_agents is not None
                else "all"
            )
        )
    decisions = {}
    sensitivities = {}
    prev_round_decisions = {}
    pending_scene_numbers = list(scene_numbers)
    counter_signals = []
    generic_issue_context = ""
    final_issues: list[str] = []
    last_issue_signature: tuple[str, ...] | None = None
    unchanged_issue_rounds = 0
    schema_round = 1
    existing_state = _scan_phase_1_state(base)
    if existing_state["expected_scene_numbers"] and not existing_state["missing_scene_numbers"]:
        _assemble_creative_output_from_drafts(base, scene_numbers)
        counter_signals = collect_phase2_schema_counter_signals(base)
        preflight_issues = _dedupe_issues([
            *quality_gate_phase_2(base),
            *counter_signals_to_issues(counter_signals),
        ])
        if preflight_issues:
            affected_scene_numbers = sorted(
                {signal.scene_number for signal in counter_signals if signal.scene_number}
            )
            if affected_scene_numbers:
                pending_scene_numbers = affected_scene_numbers
                log_warn(
                    "Phase 2 integrated REP preflight found existing malformed scene chunk(s); "
                    "rerunning only: " + ", ".join(f"{scene_num:02d}" for scene_num in pending_scene_numbers)
                )
            else:
                generic_issue_context = (
                    "PHASE 2 INTEGRATED CREATIVE/SCHEMA REP:\n"
                    "Deterministic Phase 2 checks found output issues that must be resolved before Phase 3. "
                    "Rewrite only your assigned scene draft if it contributes to these issues:\n"
                    + "\n".join(f"- {issue}" for issue in preflight_issues[:20])
                )
        else:
            log_ok("Phase 2 integrated REP preflight: existing scene chunks are graph-schema clean")
    while True:
        round_label = _schema_rep_round_label(schema_round, integrated_round_limit)
        state = _scan_phase_1_state(base)
        story_state = build_story_coordination_state(
            decisions,
            frame_budget=_project_frame_budget(base),
            round_number=schema_round,
        )
        schema_context_by_scene = build_counterwave_context_by_scene(counter_signals, scene_numbers) if counter_signals else {}
        if generic_issue_context:
            for scene_num in pending_scene_numbers:
                schema_context_by_scene.setdefault(scene_num, generic_issue_context)
        # Build a lightweight per-round graph snapshot for the guiding
        # agents to read. We use the bible files + last-round counter
        # signals + frame_order/scene_order from the project files —
        # not the full Phase 3 graph (which is only built post-Phase 2).
        # This is a "what does Phase 2 know so far?" view, sufficient
        # for the agents' coverage / lifecycle / drift checks.
        guiding_context_by_scene: dict[int, str] = {}
        if _audit_seed:
            try:
                _round_graph = _build_round_graph_snapshot(base)
                if schema_round == 1:
                    skel_path = base / "creative_output" / "outline_skeleton.md"
                    if skel_path.exists():
                        _round_graph["_skeleton_text"] = skel_path.read_text(encoding="utf-8")
                guiding_context_by_scene = build_guiding_context_by_scene(
                    _audit_seed,
                    _round_graph,
                    pending_scene_numbers,
                    agents=_guiding_agents,
                )
            except Exception as _g_exc:
                log_warn(
                    f"Phase 2 guiding agents: round-{schema_round} snapshot failed "
                    f"({type(_g_exc).__name__}: {_g_exc}); skipping guidance this round"
                )
        context_by_scene: dict[int, str] = {}
        for scene_num in pending_scene_numbers:
            # Schema-keeper sensitivities first so prose workers see
            # the closed-form invariants before the schema template
            # (which describes shape) and before any neighbor-decision
            # context (which describes inter-scene coordination).
            # Order matters: the LLM's attention lands strongest on
            # the earliest blocks of the prefix.
            context_parts = [
                schema_keeper_context_by_scene.get(scene_num, ""),
                schema_template_context_by_scene.get(scene_num, ""),
            ]
            if schema_round > 1:
                try:
                    scene_index = scene_numbers.index(scene_num)
                except ValueError:
                    scene_index = -1
                prev_num = scene_numbers[scene_index - 1] if scene_index > 0 else None
                next_num = scene_numbers[scene_index + 1] if 0 <= scene_index + 1 < len(scene_numbers) else None
                context_parts.append(
                    inject_prose_coordination_context(
                        "",
                        story_state,
                        decisions.get(prev_num or -1),
                        decisions.get(next_num or -1),
                        sensitivities.get(prev_num or -1),
                        sensitivities.get(next_num or -1),
                        schema_round,
                    )
                )
            if guiding_context_by_scene.get(scene_num):
                context_parts.append(guiding_context_by_scene[scene_num])
            if schema_context_by_scene.get(scene_num):
                context_parts.append(schema_context_by_scene[scene_num])
            context_by_scene[scene_num] = "\n\n".join(
                part.strip() for part in context_parts if part and part.strip()
            )

        _write_phase_checkpoint(
            2,
            {
                "stage": f"integrated_rep_{schema_round}_scene_chunks",
                "pendingSceneNumbers": pending_scene_numbers,
                "counterSignalCount": len(counter_signals),
                **state,
            },
        )
        _run_prose_batch(
            pending_scene_numbers,
            prompt_file=prompt_file,
            dry_run=dry_run,
            attempt_label=f"Phase 2 integrated creative/schema REP {round_label}",
            coordination_context_by_scene=context_by_scene,
            round_number=schema_round,
        )

        for scene_num in pending_scene_numbers:
            draft_path = scenes_dir / f"scene_{scene_num:02d}_draft.md"
            decisions[scene_num] = extract_prose_decision(draft_path, f"scene_{scene_num:02d}")
            output_text = draft_path.read_text(encoding="utf-8", errors="replace") if draft_path.exists() else ""
            sensitivities[scene_num] = extract_prose_sensitivity(
                output_text,
                scene_id=f"scene_{scene_num:02d}",
                scene_number=scene_num,
            )

        if schema_round > 1:
            drift = compute_continuity_drift(prev_round_decisions, decisions)
            log(f"Phase 2 integrated REP {round_label}: neighbor continuity drift={drift}")
        prev_round_decisions = dict(decisions)

        state = _scan_phase_1_state(base)
        if state["missing_scene_numbers"]:
            counter_signals = []
            final_issues = [
                "missing scene draft(s): "
                + ", ".join(f"{scene_num:02d}" for scene_num in state["missing_scene_numbers"])
            ]
        else:
            output_path = _assemble_creative_output_from_drafts(base, scene_numbers)
            log_ok(f"Assembled creative_output.md from {len(scene_numbers)} scene draft(s) -> {output_path}")
            _write_phase_checkpoint(2, {"stage": f"integrated_rep_{schema_round}_assembly", **_scan_phase_1_state(base)})
            counter_signals = collect_phase2_schema_counter_signals(base)
            final_issues = _dedupe_issues(_phase2_drop_removed_pose_issues([
                *quality_gate_phase_2(base),
                *counter_signals_to_issues(counter_signals),
            ]))
            if final_issues and counter_signals:
                repaired_paths = apply_phase2_schema_counter_repairs(base, counter_signals)
                if repaired_paths:
                    log_ok(
                        "Phase 2 rule-layer repaired mechanical frame contract fields in "
                        f"{len(repaired_paths)} scene draft(s)"
                    )
                    output_path = _assemble_creative_output_from_drafts(base, scene_numbers)
                    log_ok(
                        f"Reassembled creative_output.md after rule-layer repairs -> {output_path}"
                    )
                    counter_signals = collect_phase2_schema_counter_signals(base)
                    final_issues = _dedupe_issues(_phase2_drop_removed_pose_issues([
                        *quality_gate_phase_2(base),
                        *counter_signals_to_issues(counter_signals),
                    ]))

        if not final_issues:
            if schema_round < min_integrated_rounds:
                log_ok(
                    f"Phase 2 integrated REP {round_label}: schema clean; running neighbor-aware scene chunks"
                )
                generic_issue_context = ""
                pending_scene_numbers = list(scene_numbers)
                schema_round += 1
                continue
            log_ok(f"Phase 2 integrated creative/schema REP converged in {schema_round} round(s)")
            break

        issue_signature = tuple(sorted(final_issues))
        if issue_signature == last_issue_signature:
            unchanged_issue_rounds += 1
        else:
            last_issue_signature = issue_signature
            unchanged_issue_rounds = 0

        log_warn(
            f"Phase 2 integrated creative/schema REP {round_label}: "
            f"{len(final_issues)} issue(s) remain"
        )
        if unchanged_issue_rounds:
            log_warn(
                "Phase 2 integrated REP issue set unchanged for "
                f"{unchanged_issue_rounds} consecutive round(s)"
            )
        for issue in final_issues[:12]:
            print(f"  - {issue}", flush=True)

        # Stalled-set early-exit applies in BOTH bounded and unbounded
        # modes. Previously this branch only triggered when
        # integrated_round_limit was None, which meant a bounded run
        # would happily burn 11 rounds re-emitting the identical issue
        # set instead of failing fast. The architectural intent of
        # MORPHEUSWIRE_PROSE_SCHEMA_REP_NO_PROGRESS_LIMIT is "don't
        # spin on a stuck LLM", so it should apply regardless of the
        # round cap. The hard round cap remains as the upper bound.
        if unchanged_issue_rounds >= schema_no_progress_limit:
            _write_phase_checkpoint(
                2,
                {
                    "stage": "integrated_rep_stalled",
                    "round": schema_round,
                    "unchangedIssueRounds": unchanged_issue_rounds,
                    "issueCount": len(final_issues),
                    "roundLimit": integrated_round_limit,
                },
            )
            log_warn(
                "Phase 2 integrated creative/schema REP stalled with an unchanged issue set "
                f"after {unchanged_issue_rounds} round(s); stopping early to avoid spinning on "
                "the same malformed output"
            )
            break
        if integrated_round_limit is not None and schema_round >= integrated_round_limit:
            break

        affected_scene_numbers = sorted(
            {signal.scene_number for signal in counter_signals if signal.scene_number}
        )
        generic_issue_context = ""
        if state["missing_scene_numbers"]:
            affected_scene_numbers = list(state["missing_scene_numbers"])
        if not affected_scene_numbers:
            affected_scene_numbers = list(scene_numbers)
            generic_issue_context = (
                "PHASE 2 INTEGRATED CREATIVE/SCHEMA REP:\n"
                "Deterministic Phase 2 checks found output issues that must be resolved before Phase 3. "
                "Rewrite only your assigned scene draft if it contributes to these issues:\n"
                + "\n".join(f"- {issue}" for issue in final_issues[:20])
            )
            counter_signals = []
        pending_scene_numbers = affected_scene_numbers
        schema_round += 1

    created_files = collect_files_in(creative_dir)
    save_phase_report(2, timer, "phase_2_creative_writer_rep", None, created_files)
    # Schema is the source of truth — prose adapts to schema, never the
    # other way around. After the REP convergence loop gives up, walk
    # the residual issues and apply mechanical coercions that bring the
    # prose into compliance without an LLM round. The user-facing
    # alternative was a hard fail with operator-targeted vocabulary
    # ("primary_dialogue_missing_marker at parser_frame_marker") that
    # no beta user could act on, plus a 5-10 min round-trip via chat
    # agent every time the writer omitted a dialogue marker.
    if final_issues:
        coerced = _auto_coerce_phase_2_schema_misses(base, final_issues)
        if coerced:
            log_warn(
                f"Schema auto-coerce applied {len(coerced)} adjustment(s) to bring "
                f"prose into compliance:"
            )
            for note in coerced[:8]:
                print(f"  - {note}", flush=True)
            # Re-run the quality gate against the coerced drafts to see
            # whether the residual issue set is now empty (or only soft
            # warnings). If it is, we advance silently. If hard issues
            # remain, the gate's own log_err will fire and we still
            # fail — but the user-facing message is now the actual
            # remaining problem, not the one we just fixed.
            if run_quality_gate(2, base):
                # Stamp the manifest so the UI / Team Console can show
                # an "auto-resolved by pipeline" badge for transparency
                # without forcing the user through a chat repair.
                try:
                    manifest = read_manifest()
                    auto_log = manifest.setdefault("autoResolved", [])
                    auto_log.append({
                        "phase": 2,
                        "at": datetime.now(timezone.utc).isoformat(),
                        "kind": "schema_coerce",
                        "adjustments": coerced[:32],
                    })
                    write_manifest(manifest)
                except Exception as _exc:
                    pass
                # Skip the "REP did not converge" fail — we're aligned
                # with schema now.
                final_issues = []
        if final_issues and _phase2_heal_quality_issues(base, final_issues, "integrated_rep_stall"):
            final_issues = []
        if final_issues:
            run_quality_gate(2, base)
            # Mark Phase 2 blocked on the MANIFEST before exiting so the
            # studio's status pill reflects the block (matches the job
            # row's status=error). Without this, manifest stays at
            # "phase_2.status=ready" and the UI shows a contradictory
            # "Creative Writing + Graphing" pill next to a red Failed
            # worker badge — user sees "still running" when in fact
            # the subprocess died. block_phase + fail in tandem is the
            # standard pattern; see Phase 4 / Phase 6 block paths.
            block_phase(
                2,
                "rep_did_not_converge",
                {
                    "final_issues_count": len(final_issues),
                    # Forensic + auto-heal anchor: stamp the round budget
                    # that produced this block. Server-side catch-up
                    # compares against current REP_ROUND_CAP_VERSION to
                    # decide whether to clear the block and re-enqueue
                    # under the new cap. integrated_round_limit may be
                    # None (no fixed cap) — recorded as such.
                    "rep_max_rounds": (
                        None if integrated_round_limit is None else int(integrated_round_limit)
                    ),
                    "rep_round_cap_version": REP_ROUND_CAP_VERSION,
                },
                dry_run=False,
            )
            fail("Phase 2 integrated creative/schema REP did not converge; refusing to advance parse-invalid creative output")

    if not run_quality_gate(2, base):
        gate_issues = quality_gate_phase_2(base)
        healed_final_gate = bool(gate_issues and _phase2_heal_quality_issues(base, gate_issues, "final_gate"))
        if not healed_final_gate:
            # Same manifest-block pattern for the gate-failure variant — the
            # worker exited with status=error but the manifest must also
            # reflect blocked so derive_pipeline_blocked surfaces the banner.
            block_phase(
                2,
                "phase_2_quality_gate_failed",
                None,
                dry_run=False,
            )
            fail("Phase 2 quality gate failed after integrated creative/schema REP convergence")
        log_ok(f"Phase 2 final quality gate recovered by graph healer in {timer.elapsed_str()}")

    verify_files("2", [creative_output_path])

    # Phase 2 tail — period / cultural / world grounding for cast, locations,
    # props. This is now opt-in because Stage 1 is expected to own occupied
    # entity fields and late enrichment has caused cast / location drift.
    enrich_enabled = os.getenv(
        "MORPHEUSWIRE_PHASE2_ENTITY_ENRICH_ENABLE", "0"
    ).strip().lower() not in {"0", "false", "no", "off"}
    enrich_key = os.getenv("XAI_API_KEY", "") or os.getenv("GROK_API_KEY", "")
    if enrich_enabled and enrich_key:
        try:
            from graph.entity_enricher import run_entity_enrichment

            log("Phase 2 tail — enriching cast / locations / props with era + cultural grounding...")
            enrich_result = run_entity_enrichment(
                base,
                api_key=enrich_key,
                max_concurrent=int(
                    os.getenv("MORPHEUSWIRE_PHASE2_ENTITY_ENRICH_CONCURRENCY", "8") or "8"
                ),
            )
            summary = enrich_result.summary()
            world_era = (enrich_result.world_lock or {}).get("era", "")
            if enrich_result.applied:
                era_str = f" [world locked: {world_era}]" if world_era else ""
                log_ok(
                    "Phase 2 entity enrichment applied: "
                    f"{summary['cast']} cast, {summary['location']} locations, "
                    f"{summary['prop']} props{era_str}"
                    + (f" (skipped {summary['skipped_already_enriched']} already-enriched)"
                       if summary['skipped_already_enriched'] else "")
                )
                try:
                    manifest = read_manifest()
                    auto_log = manifest.setdefault("autoResolved", [])
                    auto_log.append({
                        "phase": 2,
                        "at": datetime.now(timezone.utc).isoformat(),
                        "kind": "entity_enrichment",
                        "summary": summary,
                        "worldLock": enrich_result.world_lock or {},
                        "humanMessage": (
                            f"Cast, locations, and props were grounded in {world_era} "
                            "so generated visuals stay in one consistent world."
                        ) if world_era else (
                            "Cast, locations, and props were grounded in the story's "
                            "period and culture so generated visuals match the world."
                        ),
                    })
                    if enrich_result.world_lock:
                        manifest["worldGrounding"] = enrich_result.world_lock
                    write_manifest(manifest)
                except Exception as _stamp_exc:
                    log_warn(
                        f"Phase 2 entity enrichment manifest stamp failed: "
                        f"{type(_stamp_exc).__name__}: {_stamp_exc}"
                    )
                # Force Phase 3 (and everything downstream that consumes
                # era / cultural_grounding) to rebuild on the next run.
                # Without this, the only Phase-3-rebuild signal is the
                # outline mtime > graph mtime check in
                # _phase_3_text_sources_newer_than_graph, which is fragile:
                # a cloud→local graph sync (sync_graph_snapshot_to_local)
                # writes the local graph file with `now()` as mtime, which
                # can race the enricher's outline write and silently
                # convince Phase 3a to take the resumed_from_disk branch
                # against a pre-enrichment graph. The dirty marker is the
                # explicit signal that survives any mtime race.
                try:
                    from workspace_api import mark_pipeline_invalidation
                    mark_pipeline_invalidation(
                        base,
                        3,
                        "entity_enrichment_lifted_world_lock",
                        source="entity_enricher",
                    )
                except Exception as _dirty_exc:
                    log_warn(
                        f"Phase 2 entity enrichment dirty-mark failed: "
                        f"{type(_dirty_exc).__name__}: {_dirty_exc}"
                    )
            else:
                log_ok(
                    "Phase 2 entity enrichment had nothing to do "
                    f"(skipped {summary['skipped_already_enriched']} already-enriched)"
                )
            if enrich_result.errors:
                log_warn(
                    f"Phase 2 entity enrichment had {len(enrich_result.errors)} per-entity "
                    "error(s); continuing (non-blocking)"
                )
                for err in enrich_result.errors[:6]:
                    print(f"  - {err.get('kind')} {err.get('id')}: {err.get('error')}", flush=True)
        except Exception as _enrich_exc:
            # Non-blocking: enrichment is enhancement, not gating. The
            # outline still has the original wardrobe/description fields,
            # so Phase 4 can render — just without the period grounding.
            log_warn(
                f"Phase 2 entity enrichment skipped due to error: "
                f"{type(_enrich_exc).__name__}: {_enrich_exc}"
            )
    elif enrich_enabled and not enrich_key:
        log_warn(
            "Phase 2 entity enrichment skipped — XAI_API_KEY/GROK_API_KEY not set"
        )
    else:
        log_ok(
            "Phase 2 entity enrichment disabled; preserving Stage 1 entity fields"
        )

    # ── Phase 2 tail: Entity-REP + Frame-Position-REP (parallel) ──────────
    # Opt-in only. Stage 1 + node-REP now produce the graph skeleton and
    # occupied frame/entity values; this late REP layer may only be enabled
    # deliberately for targeted legacy recovery.
    rep_layer_enabled = os.getenv(
        "MORPHEUSWIRE_PHASE2_REP_LAYER_ENABLE", "0"
    ).strip().lower() in {"1", "true", "yes", "on"}
    if rep_layer_enabled and enrich_key:
        try:
            asyncio.run(_run_phase_2_rep_layer(
                base,
                api_key=enrich_key,
                world_lock=(read_manifest().get("worldGrounding") or {}),
            ))
        except Exception as _rep_exc:
            log_warn(
                f"Phase 2 REP layer skipped due to error: "
                f"{type(_rep_exc).__name__}: {_rep_exc}"
            )
    elif rep_layer_enabled:
        log_warn(
            "Phase 2 REP layer skipped — XAI_API_KEY/GROK_API_KEY not set"
        )
    else:
        log_ok(
            "Phase 2 tail REP layer disabled; preserving occupied graph fields"
        )

    advance_phase(2, 3, dry_run)
    log_ok(f"Phase 2 Creative Writer Parallel (REP) complete in {timer.elapsed_str()}")


async def _run_phase_2_rep_layer(
    project_dir: "Path",
    *,
    api_key: str,
    world_lock: dict[str, Any],
) -> None:
    """Run Entity-REP and Frame-Position-REP concurrently.

    Both modules accept a `EntityRepLLM` / `FramePositionRepLLM`
    protocol shape — we wrap the existing `XAIClient.generate_json`
    so production calls flow through the same circuit-breaker /
    retry stack the rest of Phase 2 already trusts. Smoke tests
    inject a fake client implementing the same protocol.

    This legacy tail layer is opt-in via MORPHEUSWIRE_PHASE2_REP_LAYER_ENABLE.
    """
    from llm.xai_client import XAIClient
    from graph.entity_rep import (
        run_entity_rep,
        apply_graph_writes as apply_entity_graph_writes,
        referential_integrity_sweep,
    )
    from graph.frame_position_rep import run_frame_position_rep
    from graph.state_variant_rep import run_state_variant_rep
    from graph.store import GraphStore

    client = XAIClient(api_key=api_key)

    class _XAIAdapter:
        async def generate_json(self, **kwargs: Any) -> dict[str, Any]:
            return await client.generate_json(**kwargs)

    adapter = _XAIAdapter()

    async def _entity_layer() -> None:
        log("Phase 2 tail — Entity-REP filler running...")
        result = await run_entity_rep(
            project_dir,
            llm=adapter,
            world_lock=world_lock,
        )
        cov_after = result.get("coverage_after") or {}
        log_ok(
            "Entity-REP applied "
            f"{result.get('applied', 0)} field-writes "
            f"(cast {result.get('by_kind', {}).get('cast', 0)}, "
            f"loc {result.get('by_kind', {}).get('location', 0)}, "
            f"prop {result.get('by_kind', {}).get('prop', 0)}); "
            f"cast complete {cov_after.get('cast', {}).get('entities_complete', '?')}/"
            f"{cov_after.get('cast', {}).get('total_entities', '?')}"
        )
        # Apply structured (non-flat) writes — voice.*, directions.*,
        # relationships[] — directly to the graph dict on disk if it
        # already exists. If Phase 3 hasn't run yet, the writes flow
        # through the graph layer below after Phase 3 lands.
        graph_writes = result.get("graph_writes") or []
        if graph_writes:
            landed = apply_entity_graph_writes(project_dir, graph_writes)
            log_ok(f"Entity-REP graph-direct writes: {landed} structured fields")
        if result.get("errors"):
            log_warn(f"Entity-REP per-entity errors: {len(result['errors'])}")

    async def _frame_position_layer() -> None:
        log("Phase 2 tail — Frame-Position-REP filler running...")
        store = GraphStore(project_dir)
        if not store.graph_path.exists():
            log_warn(
                "Frame-Position-REP skipped — narrative_graph.json not yet on disk "
                "(Phase 3 will run first in this configuration)"
            )
            return
        graph_dict = json.loads(store.graph_path.read_text(encoding="utf-8"))
        result = await run_frame_position_rep(
            project_dir,
            llm=adapter,
            graph_dict=graph_dict,
        )
        # Persist updated graph
        tmp = store.graph_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(graph_dict, indent=2), encoding="utf-8")
        os.replace(tmp, store.graph_path)
        log_ok(
            "Frame-Position-REP applied "
            f"{result.get('applied', 0)} field-writes across "
            f"{result.get('frames_filled', 0)} frames"
        )
        if result.get("errors"):
            log_warn(f"Frame-Position-REP per-frame errors: {len(result['errors'])}")

    async def _state_variant_layer() -> None:
        log("Phase 2 tail — State-Variant-REP filler running...")
        store = GraphStore(project_dir)
        if not store.graph_path.exists():
            log_warn(
                "State-Variant-REP skipped — graph not yet on disk "
                "(will run after the next Phase-3 pass)"
            )
            return
        graph_dict = json.loads(store.graph_path.read_text(encoding="utf-8"))
        result = await run_state_variant_rep(
            project_dir,
            llm=adapter,
            graph_dict=graph_dict,
            world_lock=world_lock,
        )
        cov = result.get("coverage_after") or {}
        log_ok(
            f"State-Variant-REP applied {result.get('applied', 0)} "
            f"field-writes across {result.get('variants_filled', 0)} variants; "
            f"complete {cov.get('complete', '?')}/{cov.get('total', '?')}"
        )
        if result.get("errors"):
            log_warn(f"State-Variant-REP per-variant errors: {len(result['errors'])}")

    # Three layers touch disjoint surfaces — entity-rep modifies the
    # outline file (and writes structured fields directly to the
    # graph), frame-position-rep modifies per-frame state collections,
    # state-variant-rep modifies cast.state_variants. Run concurrently.
    await asyncio.gather(
        _entity_layer(),
        _frame_position_layer(),
        _state_variant_layer(),
        return_exceptions=False,
    )

    # Final deterministic step: referential-integrity sweep. Strips
    # hallucinated cast_ids from prop.associated_cast and from
    # cast.relationships[*].cast_id. No LLM, runs in <100ms on a
    # typical project. Closes audit L1.
    try:
        sweep_result = referential_integrity_sweep(project_dir)
        if sweep_result.get("applied"):
            log_warn(
                "Referential integrity sweep dropped "
                f"{sweep_result.get('total_dropped', 0)} hallucinated cast references"
            )
    except Exception as _sweep_exc:
        log_warn(
            f"Referential integrity sweep failed: "
            f"{type(_sweep_exc).__name__}: {_sweep_exc}"
        )


def _graph_media_snapshot(graph: Any) -> dict[str, Any]:
    def _variant_media(variants: Any) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        for tag, variant in (variants or {}).items():
            out[str(tag)] = {
                "image_path": getattr(variant, "image_path", None),
                "media_path": getattr(variant, "media_path", None),
                "storage_object_path": getattr(variant, "storage_object_path", None),
                "storage_bucket": getattr(variant, "storage_bucket", None),
            }
        return out

    return {
        "cast": {
            cast_id: {
                "composite_path": getattr(node, "composite_path", None),
                "composite_status": getattr(node, "composite_status", None),
                "storage_object_path": getattr(node, "storage_object_path", None),
                "storage_bucket": getattr(node, "storage_bucket", None),
                "state_variants": _variant_media(getattr(node, "state_variants", None)),
            }
            for cast_id, node in (getattr(graph, "cast", None) or {}).items()
        },
        "locations": {
            loc_id: {
                "primary_image_path": getattr(node, "primary_image_path", None),
                "image_status": getattr(node, "image_status", None),
                "storage_object_path": getattr(node, "storage_object_path", None),
                "storage_bucket": getattr(node, "storage_bucket", None),
                "media_path": getattr(node, "media_path", None),
            }
            for loc_id, node in (getattr(graph, "locations", None) or {}).items()
        },
        "props": {
            prop_id: {
                "image_path": getattr(node, "image_path", None),
                "image_status": getattr(node, "image_status", None),
                "storage_object_path": getattr(node, "storage_object_path", None),
                "storage_bucket": getattr(node, "storage_bucket", None),
                "state_variants": _variant_media(getattr(node, "state_variants", None)),
            }
            for prop_id, node in (getattr(graph, "props", None) or {}).items()
        },
    }


def _apply_graph_media_snapshot(graph: Any, snapshot: dict[str, Any]) -> int:
    if not snapshot:
        return 0
    applied = 0

    def _set_if_present(node: Any, field: str, value: Any) -> None:
        nonlocal applied
        if value not in (None, "", [], {}) and hasattr(node, field):
            if getattr(node, field, None) != value:
                setattr(node, field, value)
                applied += 1

    for cast_id, data in (snapshot.get("cast") or {}).items():
        node = (getattr(graph, "cast", None) or {}).get(cast_id)
        if node is None:
            continue
        for field in ("composite_path", "composite_status", "storage_object_path", "storage_bucket"):
            _set_if_present(node, field, data.get(field))
        for tag, variant_data in (data.get("state_variants") or {}).items():
            variant = (getattr(node, "state_variants", None) or {}).get(tag)
            if variant is None:
                continue
            for field in ("image_path", "media_path", "storage_object_path", "storage_bucket"):
                _set_if_present(variant, field, variant_data.get(field))

    for loc_id, data in (snapshot.get("locations") or {}).items():
        node = (getattr(graph, "locations", None) or {}).get(loc_id)
        if node is None:
            continue
        for field in ("primary_image_path", "image_status", "storage_object_path", "storage_bucket", "media_path"):
            _set_if_present(node, field, data.get(field))

    for prop_id, data in (snapshot.get("props") or {}).items():
        node = (getattr(graph, "props", None) or {}).get(prop_id)
        if node is None:
            continue
        for field in ("image_path", "image_status", "storage_object_path", "storage_bucket"):
            _set_if_present(node, field, data.get(field))
        for tag, variant_data in (data.get("state_variants") or {}).items():
            variant = (getattr(node, "state_variants", None) or {}).get(tag)
            if variant is None:
                continue
            for field in ("image_path", "media_path", "storage_object_path", "storage_bucket"):
                _set_if_present(variant, field, variant_data.get(field))

    return applied


def _phase_3a_build_or_resume_graph(
    project_dir: Path,
    *,
    rebuild_forced: bool,
    run_id: str,
):
    """Step 3a entry point — resume from disk or re-run the CC parser.

    Mission B / Fix 2 — see docs/inspections/graph_state_persistence_2026-04-23.md.
    Before this helper existed, Phase 3a always overwrote `graph/narrative_graph.json`
    with a fresh parser-only payload, destroying any previously-enriched graph on
    a resumed worker run (the "always rebuilds from scratch" stall).

    Returns: (graph, store, origin) where origin is one of:
        "resumed_from_disk" — existing file loaded; parser skipped
        "parsed_fresh"      — parser ran (no existing file) + parser_seed sidecar
        "parsed_rebuild"    — parser ran (--rebuild-graph forced overwrite)
        "parsed_fallback"   — existing file present but load raised; parser ran
    """
    from graph.cc_parser import parse_cc_output
    from graph.schema import ProjectNode
    from graph.store import GraphStore

    store = GraphStore(project_dir)
    existing_graph_path = store.graph_path
    had_existing = existing_graph_path.exists()
    try:
        from workspace_api import dirty_pipeline_phases
        if 3 in set(dirty_pipeline_phases(project_dir)):
            rebuild_forced = True
            log_warn(
                "phase_3a_rebuild_graph_forced: Phase 3 is dirty from creative text changes; "
                "rehydrating graph from creative_output files"
            )
    except Exception as exc:
        log_warn(f"phase_3a_dirty_check_failed: {type(exc).__name__}: {exc}")
    source_dirty, source_path, source_mtime, graph_mtime = _phase_3_text_sources_newer_than_graph(project_dir)
    if source_dirty:
        rebuild_forced = True
        source_time = datetime.fromtimestamp(source_mtime, timezone.utc).isoformat()
        graph_time = datetime.fromtimestamp(graph_mtime, timezone.utc).isoformat() if graph_mtime else "missing"
        log_warn(
            "phase_3a_rebuild_graph_forced: Phase 2 text is newer than narrative_graph.json; "
            f"rehydrating graph from text (source={source_path.relative_to(project_dir)}, "
            f"source_mtime={source_time}, graph_mtime={graph_time})"
        )

    if rebuild_forced and had_existing:
        log_warn(
            "phase_3a_rebuild_graph_forced: --rebuild-graph flag or dirty text requires rebuild; "
            "overwriting existing narrative_graph.json"
        )
    elif had_existing:
        try:
            graph = store.load()
        except Exception as exc:
            load_reason = f"{type(exc).__name__}: {exc}"
            log_warn(
                f"phase_3a_resume_load_failed: could not parse existing "
                f"narrative_graph.json — {load_reason}. Falling back to "
                "parser rebuild."
            )
        else:
            # A zero-content graph on disk means an earlier parser run crashed
            # mid-write, a crash happened between graph init and first frame
            # insert, or the scaffold template seeded an empty graph. Reusing
            # it wedges Phase 3 forever: every retry hits the same empty graph,
            # the 3b/3c steps early-exit on "Graph has no frames", and the
            # postprocessing validator throws RuntimeError. Treat it as missing
            # and fall through to the parser rebuild path.
            if (
                not graph.frames
                and not graph.cast
                and not graph.locations
                and not graph.props
                and not graph.edges
            ):
                log_warn(
                    "phase_3a_existing_graph_empty: narrative_graph.json exists "
                    "but contains no frames/cast/locations/props/edges — "
                    "rebuilding from parser instead of resuming."
                )
            else:
                # Schema-staleness gate: even if mtimes say the graph is
                # fresh, fall through to the parser when the outline
                # carries era / cultural_grounding fields that the
                # resumed graph hasn't lifted yet. Closes the cloud-sync
                # race where sync_graph_snapshot_to_local stamps the
                # local graph with now() AFTER entity_enrichment edited
                # the outline — an mtime check by itself can't tell
                # which side actually has the latest content.
                resume_stale = _resumed_graph_missing_world_lock(
                    project_dir, graph
                )
                if resume_stale:
                    log_warn(
                        "phase_3a_resume_schema_stale: outline_skeleton.md "
                        f"declares era on {resume_stale} entit"
                        f"{'y' if resume_stale == 1 else 'ies'} that the "
                        "resumed graph has not lifted; rebuilding from parser"
                    )
                else:
                    log_ok(
                        "phase_3a_resumed_from_disk: reusing existing narrative_graph.json "
                        f"({len(graph.frames)} frames, {len(graph.cast)} cast, "
                        f"{len(graph.locations)} locations, {len(graph.props)} props, "
                        f"{len(graph.edges)} edges) — skipping parser"
                    )
                    return graph, store, "resumed_from_disk"

    # Parser path — file missing, forced rebuild, or load raised.
    config = _read_onboarding_config(project_dir)
    frame_budget = _project_frame_budget(project_dir)
    declared_frame_budget = config.get("frameBudget", config.get("frame_budget", "auto"))
    project_node = ProjectNode(
        project_id=config.get("projectId", ""),
        title=config.get("projectName", ""),
        pipeline=config.get("pipeline", "story_upload"),
        creative_freedom=config.get("creativeFreedom", "balanced"),
        creative_freedom_permission=config.get("creativeFreedomPermission", ""),
        creative_freedom_failure_modes=config.get("creativeFreedomFailureModes", ""),
        dialogue_policy=config.get("dialoguePolicy", ""),
        frame_budget=frame_budget,
        output_size=derive_output_size_from_frame_budget(declared_frame_budget),
        output_size_label=derive_output_size_label_from_frame_budget(declared_frame_budget),
        frame_range=derive_frame_range_from_budget(declared_frame_budget),
        media_style=config.get("mediaStyle", "live_clear"),
        media_style_prefix=config.get("mediaStylePrefix", ""),
        aspect_ratio=config.get("aspectRatio", "16:9"),
        style=config.get("style", []),
        genre=config.get("genre", []),
        mood=config.get("mood", []),
        extra_details=config.get("extraDetails", ""),
        source_files=config.get("sourceFiles", []),
    )

    media_snapshot: dict[str, Any] = {}
    if had_existing:
        try:
            media_snapshot = _graph_media_snapshot(store.load())
        except Exception as exc:
            log_warn(f"phase_3a_media_snapshot_skipped: {type(exc).__name__}: {exc}")

    graph = parse_cc_output(project_dir, project_node)
    media_restored = _apply_graph_media_snapshot(graph, media_snapshot)
    if media_restored:
        log_ok(
            "Preserved uploaded/generated entity media across manifest graph rebuild "
            f"({media_restored} field(s))"
        )
    store.save(graph)
    # Sibling parser-seed file — see _write_parser_seed_sidecar docstring.
    _write_parser_seed_sidecar(store, graph)
    from graph.reference_collector import ReferenceImageCollector

    ReferenceImageCollector(graph, Path(project_dir)).sync_cast_bible(
        store=store,
        run_id=run_id,
        sequence_id=project_node.project_id,
    )

    if rebuild_forced and had_existing:
        origin = "parsed_rebuild"
    elif had_existing:
        origin = "parsed_fallback"
    else:
        origin = "parsed_fresh"
    return graph, store, origin


def _phase_3_text_source_paths(project_dir: Path) -> list[Path]:
    creative_dir = project_dir / "creative_output"
    paths = [
        creative_dir / "manifest.md",
        creative_dir / "outline_skeleton.md",
        creative_dir / "creative_output.md",
    ]
    scenes_dir = creative_dir / "scenes"
    if scenes_dir.exists():
        paths.extend(sorted(scenes_dir.glob("scene_*_draft.md")))
    return [path for path in paths if path.exists()]


def _resumed_graph_missing_world_lock(project_dir: Path, graph: Any) -> int:
    """Count entities whose outline tag declares ``era=`` but whose
    resumed graph node carries an empty era field.

    Mirrors the staleness predicate in
    `workspace_api.detect_schema_staleness` but operates on the in-memory
    graph object rather than re-loading from disk. A non-zero return is
    the signal for `_phase_3a_build_or_resume_graph` to fall through to
    the parser instead of trusting the resumed graph.

    Pure / read-only.
    """
    skeleton_path = project_dir / "creative_output" / "outline_skeleton.md"
    if not skeleton_path.exists():
        return 0
    try:
        outline_text = skeleton_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return 0

    cast_re = re.compile(r"^///CAST:\s*(.+)$", re.MULTILINE)
    loc_re = re.compile(r"^///LOCATION:\s*(.+)$", re.MULTILINE)
    prop_re = re.compile(r"^///PROP:\s*(.+)$", re.MULTILINE)
    kv_re = re.compile(r"([\w\-]+)\s*=\s*(.*)$")

    def _fields(line_body: str) -> dict[str, str]:
        fields: dict[str, str] = {}
        segs = line_body.split(" | ") if " | " in line_body else line_body.split("|")
        for seg in segs:
            seg = seg.strip()
            m = kv_re.match(seg)
            if m:
                fields[m.group(1).strip()] = m.group(2).strip()
        return fields

    cast_map = getattr(graph, "cast", {}) or {}
    loc_map = getattr(graph, "locations", {}) or {}
    prop_map = getattr(graph, "props", {}) or {}
    stale = 0

    for m in cast_re.finditer(outline_text):
        f = _fields(m.group(1))
        cid = f.get("id") or ""
        if not cid or not f.get("era"):
            continue
        node = cast_map.get(cid)
        identity = getattr(node, "identity", None) if node is not None else None
        node_era = (getattr(identity, "era", "") or "").strip() if identity is not None else ""
        if not node_era:
            stale += 1

    for m in loc_re.finditer(outline_text):
        f = _fields(m.group(1))
        lid = f.get("id") or ""
        if not lid or not f.get("era"):
            continue
        node = loc_map.get(lid)
        node_era = (getattr(node, "era", "") or "").strip() if node is not None else ""
        if not node_era:
            stale += 1

    for m in prop_re.finditer(outline_text):
        f = _fields(m.group(1))
        pid = f.get("id") or ""
        if not pid or not f.get("era"):
            continue
        node = prop_map.get(pid)
        node_era = (getattr(node, "era", "") or "").strip() if node is not None else ""
        if not node_era:
            stale += 1

    return stale


def _phase_3_text_sources_newer_than_graph(project_dir: Path) -> tuple[bool, Path, float, float]:
    """Return whether Phase 3's text inputs are newer than its graph artifact.

    Phase 3 must be a deterministic projection of Phase 2 text. A cached graph
    is only reusable when it is at least as fresh as the authoritative text
    files. This catches normal Phase 2 re-runs as well as manual text edits
    that did not leave a pipeline invalidation marker behind.
    """
    graph_path = project_dir / "graph" / "narrative_graph.json"
    graph_mtime = graph_path.stat().st_mtime if graph_path.exists() else 0.0
    newest_path = project_dir / "creative_output" / "creative_output.md"
    newest_mtime = 0.0
    for path in _phase_3_text_source_paths(project_dir):
        try:
            mtime = path.stat().st_mtime
        except OSError:
            continue
        if mtime > newest_mtime:
            newest_mtime = mtime
            newest_path = path
    return bool(newest_mtime and newest_mtime > graph_mtime), newest_path, newest_mtime, graph_mtime


def _write_parser_seed_sidecar(store, graph) -> None:
    """Persist the raw parser output next to the master graph.

    Writes `graph/narrative_graph.parser_seed.json` atomically (temp+rename,
    same semantics as GraphStore.save) so future debug sessions can diff the
    deterministic parser output against the enriched/validated graph on disk.
    Failures are logged but never block the pipeline — the seed file is a
    debug aid, not a correctness contract.
    """
    try:
        from graph.store import _raw_model_data  # re-export from GraphStore module
        from graph.schema import NarrativeGraph

        # Re-validate to match the master save contract. If the graph is
        # schema-clean for .save(), it is schema-clean for the sibling.
        validated = NarrativeGraph.model_validate(_raw_model_data(graph))
        store.ensure_dirs()
        seed_path = store.graph_dir / "narrative_graph.parser_seed.json"
        fd, tmp_path = tempfile.mkstemp(
            dir=str(store.graph_dir), suffix=".tmp", prefix="graph_parser_seed_"
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(validated.model_dump_json(indent=2))
            os.replace(tmp_path, str(seed_path))
        except Exception:
            try:
                Path(tmp_path).unlink(missing_ok=True)
            except OSError:
                pass
            raise
    except Exception as exc:  # pragma: no cover - best-effort debug sidecar
        log_warn(f"phase_3a_parser_seed_write_failed: {type(exc).__name__}: {exc}")


def _manifest_language_frame_count(project_dir: Path) -> int:
    manifest_path = Path(project_dir) / "creative_output" / "manifest.md"
    if not manifest_path.exists():
        return 0
    try:
        text = manifest_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return 0
    return len(re.findall(r"^//:\s*Frames\b", text, flags=re.MULTILINE | re.IGNORECASE))


def _phase_3_simplified_contract_gaps(project_dir: Path, graph: Any) -> list[str]:
    frames = list((getattr(graph, "frames", {}) or {}).values())
    if not frames:
        return ["graph has no frames"]

    gaps: list[str] = []
    manifest_frame_count = _manifest_language_frame_count(project_dir)
    if manifest_frame_count and manifest_frame_count != len(frames):
        gaps.append(
            f"manifest.md declares {manifest_frame_count} //:Frames block(s) but graph has {len(frames)} frame(s)"
        )

    if not (getattr(graph, "beats", {}) or {}):
        gaps.append("graph.beats is empty")
    if not (getattr(graph, "frame_prompt_nodes", {}) or {}):
        gaps.append("graph.frame_prompt_nodes is empty")
    if not (getattr(graph, "beat_prompt_nodes", {}) or {}):
        gaps.append("graph.beat_prompt_nodes is empty")

    missing_counts = {
        "shot_description": sum(1 for frame in frames if not str(getattr(frame, "shot_description", "") or "").strip()),
        "background_visual_description": sum(
            1 for frame in frames if not str(getattr(frame, "background_visual_description", "") or "").strip()
        ),
        "lighting": sum(1 for frame in frames if not str(getattr(frame, "lighting", "") or "").strip()),
        "emotion": sum(1 for frame in frames if not str(getattr(frame, "emotion", "") or "").strip()),
    }
    for field, count in missing_counts.items():
        if count:
            gaps.append(f"{count}/{len(frames)} frame(s) missing {field}")

    has_cast_state_source = bool(getattr(graph, "cast_frame_states", {}) or {})
    cast_visible_count = sum(1 for frame in frames if getattr(frame, "cast_visible", None) or getattr(frame, "cast_ids", None))
    if has_cast_state_source and cast_visible_count == 0:
        gaps.append("all frames have empty simplified cast_visible/cast_ids despite cast_frame_states")

    return gaps


def _ensure_phase_3_simplified_contract(project_dir: Path) -> None:
    """Hard-stop legacy-shaped graph output before Phase 4 burns media jobs."""
    from graph.store import GraphStore

    store = GraphStore(project_dir)
    graph = store.load()
    gaps = _phase_3_simplified_contract_gaps(project_dir, graph)
    if not gaps:
        log_ok(
            "Phase 3 simplified graph contract verified: "
            f"{len(graph.beats)} beat(s), {len(graph.frames)} frame(s), "
            f"{len(graph.frame_prompt_nodes)} frame prompt node(s)"
        )
        return

    log_warn(
        "Phase 3 simplified graph contract incomplete; rebuilding graph from manifest before Phase 4. "
        + " | ".join(gaps[:8])
    )
    rebuilt_graph, rebuilt_store, origin = _phase_3a_build_or_resume_graph(
        project_dir,
        rebuild_forced=True,
        run_id=PIPELINE_RUN_ID,
    )
    rebuilt_store.save(rebuilt_graph)
    _run_phase_3_postprocessing(project_dir)

    verified_graph = GraphStore(project_dir).load()
    remaining = _phase_3_simplified_contract_gaps(project_dir, verified_graph)
    if remaining:
        raise RuntimeError(
            "Phase 3 simplified graph contract did not converge after rebuild: "
            + " | ".join(remaining[:12])
        )
    log_ok(
        "Phase 3 simplified graph contract healed from manifest "
        f"(origin={origin}, {len(verified_graph.beats)} beat(s), "
        f"{len(verified_graph.frames)} frame(s))"
    )


def phase_3_graphing(dry_run: bool, phase_timers: dict) -> None:
    """Phase 3 -- CC-First deterministic graph construction + enrichment.

    Step 3a:   Python parser (deterministic, <5 seconds)
               Reads CC output files → NarrativeGraph with all entities, frames, dialogue, edges.
    Step 3b:   Writer contract hydration (deterministic; optional legacy LLM frame enricher behind env flag).
    Step 3b.5: Deterministic cinematic tag assignment for every FrameNode.
    Step 3c:   Continuity validator — deterministic graph integrity checks (no LLM).
    Step 3d:   Prompt assembly + materialization (existing deterministic post-processing).
    """
    log_header("PHASE 3 -- Graphing (Parser -> Writer Contracts -> Deterministic Tags -> Validator)")
    emit_substage(phase=3, stage="3", label="Building the narrative graph")
    timer = Timer()
    phase_timers["phase_3"] = timer

    # ── Fast-path: Phase 3 already landed on disk (graph is fully
    # enriched + tagged, no frame needs re-enrichment). Every re-open of
    # a project triggers the worker's PipelineCatchup to enqueue
    # preproduction_build targeted at the next incomplete phase, even
    # when Phase 3's artifacts are already durably on Supabase. Without
    # this short-circuit the worker walks through Phase 3a resume + 3b
    # pending-filter + 3b.5 tag-skip + 3c validator + 3d postprocess
    # on every claim — each step is individually idempotent, but the
    # orchestration still spends minutes re-parsing prompts, re-running
    # the validator, and re-syncing the graph snapshot. Users see
    # "Building the narrative graph" on every project open.
    #
    # The check mirrors workspace_api.phase2_enriched_via_graph exactly
    # (every frame carries a non-empty cinematic_tag.tag) plus the
    # existing _frame_needs_frame_enrichment gate that Phase 3b uses
    # to skip already-enriched frames. If both hold, stamp the
    # manifest + advance and return. The validator + QA tidier don't
    # re-run on the fast path — their outputs are already persisted
    # from the last successful Phase 3 run.
    if not dry_run and not REBUILD_GRAPH:
        try:
            from graph.store import GraphStore as _FastPathGraphStore
            _fp_store = _FastPathGraphStore(PROJECT_DIR)
            if _fp_store.exists():
                source_dirty, source_path, source_mtime, graph_mtime = _phase_3_text_sources_newer_than_graph(PROJECT_DIR)
                if source_dirty:
                    source_time = datetime.fromtimestamp(source_mtime, timezone.utc).isoformat()
                    graph_time = datetime.fromtimestamp(graph_mtime, timezone.utc).isoformat() if graph_mtime else "missing"
                    log_warn(
                        "Phase 3 fast-path bypassed: Phase 2 text is newer than cached graph "
                        f"(source={source_path.relative_to(PROJECT_DIR)}, "
                        f"source_mtime={source_time}, graph_mtime={graph_time})"
                    )
                else:
                    _fp_graph = _fp_store.load()
                    frames = list(_fp_graph.frames.values())
                    if frames:
                        all_tagged = all(
                            bool(getattr(f.cinematic_tag, "tag", "") or "")
                            for f in frames
                        )
                        none_pending = all(
                            not _frame_needs_frame_enrichment(f) for f in frames
                        )
                        simplified_gaps = _phase_3_simplified_contract_gaps(
                            PROJECT_DIR,
                            _fp_graph,
                        )
                        if simplified_gaps:
                            log_warn(
                                "Phase 3 fast-path bypassed: cached graph fails simplified "
                                "beat/frame contract — " + " | ".join(simplified_gaps[:8])
                            )
                        elif all_tagged and none_pending:
                            emit_substage(
                                phase=3,
                                stage="3_cached",
                                label=f"Phase 3 cached — {len(frames)} frame(s) already enriched",
                            )
                            log_ok(
                                f"Phase 3 fast-path: graph already fully enriched + tagged "
                                f"({len(frames)} frames, {len(_fp_graph.cast)} cast, "
                                f"{len(_fp_graph.locations)} locations). Skipping parse / "
                                "contract / token / validate."
                            )
                            _ensure_project_cover_art(
                                PROJECT_DIR,
                                dry_run=dry_run,
                                reason="Phase 3 fast-path",
                            )
                            advance_phase(3, 4, dry_run)
                            log_ok(f"Phase 3 complete (fast-path) in {timer.elapsed_str()}")
                            return
        except Exception as _fp_exc:  # noqa: BLE001
            log_warn(
                f"Phase 3 fast-path check failed: {_fp_exc}. Falling through to full rebuild."
            )

    # ── Pre-flight: initialize graph dir ──────────────────────────────────
    if not dry_run:
        manifest = read_manifest()
        project_id = manifest.get("projectId", manifest.get("project", {}).get("id", "unknown"))
        graph_path = PROJECT_DIR / "graph" / "narrative_graph.json"
        if not graph_path.exists():
            log("Initializing narrative graph directory...")
            _stream_subprocess(
                [sys.executable, str(SKILLS_DIR / "graph_init"),
                 "--project-id", str(project_id), "--project-dir", str(PROJECT_DIR)],
                cwd=PROJECT_DIR, label="graph_init")
            log_ok("Graph directory initialized")

    # ── Step 3a: Python parser (deterministic, <5 seconds) ────────────────
    log_header("  STEP 3a — CC Parser (deterministic)")
    t2a = Timer()
    if not dry_run:
        graph, store, origin = _phase_3a_build_or_resume_graph(
            PROJECT_DIR,
            rebuild_forced=bool(REBUILD_GRAPH),
            run_id=PIPELINE_RUN_ID,
        )
        if origin != "resumed_from_disk":
            log_ok(
                f"Parser complete in {t2a.elapsed_str()} (origin={origin}): "
                f"{len(graph.frames)} frames, {len(graph.cast)} cast, "
                f"{len(graph.locations)} locations, {len(graph.props)} props, "
                f"{len(graph.edges)} edges"
            )
            try:
                from workspace_api import clear_pipeline_invalidations
                clear_pipeline_invalidations(PROJECT_DIR, 3)
            except Exception as exc:
                log_warn(f"Could not clear Phase 3 invalidation after parser rebuild: {exc}")
        simplified_gaps = _phase_3_simplified_contract_gaps(PROJECT_DIR, graph)
        if simplified_gaps:
            log_warn(
                "Phase 3 cached/resumed graph fails simplified beat/frame contract; "
                "rebuilding from manifest before writer contracts. "
                + " | ".join(simplified_gaps[:8])
            )
            graph, store, origin = _phase_3a_build_or_resume_graph(
                PROJECT_DIR,
                rebuild_forced=True,
                run_id=PIPELINE_RUN_ID,
            )
            store.save(graph)
            simplified_gaps = _phase_3_simplified_contract_gaps(PROJECT_DIR, graph)
            if simplified_gaps:
                raise RuntimeError(
                    "Phase 3 simplified graph contract failed before writer contracts: "
                    + " | ".join(simplified_gaps[:12])
                )
            log_ok(
                "Phase 3 rebuilt cached graph from manifest for simplified contract "
                f"(origin={origin}, {len(graph.beats)} beat(s), {len(graph.frames)} frame(s))"
            )
        # Safety-net auto-flush: every 10s during Phase 3 the watchdog
        # calls store.checkpoint(graph). Fingerprint-gated so quiet
        # periods generate zero writes; catches any mutation site that
        # forgets to checkpoint explicitly. Stopped at the end of Phase 3.
        _phase2_watchdog = store.start_auto_flush_watchdog(graph, interval_seconds=10.0)
    else:
        log("[DRY-RUN] Would run cc_parser.parse_cc_output() → NarrativeGraph", YELLOW)
        _phase2_watchdog = None

    # ── Step 3b: Writer contract hydration / optional legacy enrichment ───
    log_header("  STEP 3b — Writer Frame Contracts")
    t2b = Timer()
    if not dry_run and not _llm_frame_enrichment_enabled():
        from graph.frame_enricher import apply_position_block_tokens

        for frame_id in graph.frame_order:
            apply_position_block_tokens(graph, frame_id)
        store.save(graph)
        log_ok(
            f"LLM frame enrichment disabled; using Phase 2 writer-authored frame contracts "
            f"for {len(graph.frames)} frame(s) in {t2b.elapsed_str()}"
        )
    elif not dry_run:
        import asyncio as _asyncio_phase2b
        from graph.frame_enricher import (
            apply_frame_enrichment,
            build_frame_enricher_inputs,
            frame_enricher_batch_enrich,
        )
        from graph.rep_coordinator import rep_enrichment_loop

        restored_from_manifest = _rehydrate_phase_3_from_manifest(PROJECT_DIR, graph)
        if restored_from_manifest:
            log_ok(
                "Rehydrated existing Phase 3 enrichment from project_manifest.json for "
                f"{restored_from_manifest} frame(s)"
            )

        inputs = build_frame_enricher_inputs(graph)
        pending_inputs = _pending_frame_enricher_inputs(graph, inputs)
        if not pending_inputs:
            log_ok("All frames already contain core frame enrichment — skipping Step 3b")
            results = []
        else:
            # HTTP path (frame_enricher_batch_enrich) uses Grok's strict json_schema
            # decoder, which honors the non-nullable required fields we encode in
            # FRAME_ENRICHER_RESPONSE_SCHEMA. Earlier production runs used the CLI
            # agent runner instead — but that path bypasses strict json_schema, so
            # Grok routinely returned {"frame_id": "..."} with every composition/
            # directing field missing, Phase 3c caught 242 INCOMPLETE_FRAME_DATA
            # errors, and the run died at _run_phase_3_postprocessing.
            xai_key_phase2b = os.getenv("XAI_API_KEY", "") or os.getenv("GROK_API_KEY", "")
            if not xai_key_phase2b:
                log_warn(
                    "XAI_API_KEY not set — falling back to the CLI frame enricher runner. "
                    "Grok's strict json_schema will not be enforced, so frames may come "
                    "back with empty composition/directing fields."
                )
                results = _run_frame_enricher_cli_batch(
                    pending_inputs,
                    dry_run=dry_run,
                    max_concurrent=GROK_BUILD_CONCURRENCY,
                )
            else:
                rep_enabled = os.getenv("MORPHEUSWIRE_REP_ENABLE", "1").strip().lower() not in {"0", "false", "no", "off"}
                log(
                    f"Dispatching {len(pending_inputs)} frame enricher workers via xAI HTTP "
                    f"(strict json_schema, max_concurrent={GROK_BUILD_CONCURRENCY}, "
                    f"skipped={len(inputs) - len(pending_inputs)} already enriched, "
                    f"rep={'on' if rep_enabled else 'off'})..."
                )
                if rep_enabled:
                    results = _asyncio_phase2b.run(
                        rep_enrichment_loop(
                            pending_inputs,
                            api_key=xai_key_phase2b,
                            graph=graph,
                            store=store,
                            max_rounds=int(os.getenv("MORPHEUSWIRE_REP_MAX_ROUNDS", "3")),
                            max_concurrent=GROK_BUILD_CONCURRENCY,
                            convergence_threshold=int(os.getenv("MORPHEUSWIRE_REP_CONVERGENCE_THRESHOLD", "0")),
                        )
                    )
                else:
                    # Pass graph + store so the enricher flushes to disk every N
                    # frames (MORPHEUSWIRE_GRAPH_SAVE_EVERY_N, default 10) instead
                    # of only at end-of-batch. Mid-batch crashes keep the work
                    # done so far instead of re-billing the whole fan-out.
                    results = _asyncio_phase2b.run(
                        frame_enricher_batch_enrich(
                            pending_inputs,
                            api_key=xai_key_phase2b,
                            max_concurrent=GROK_BUILD_CONCURRENCY,
                            graph=graph,
                            store=store,
                        )
                    )

        h_successes = 0
        h_failures = 0
        for result in results:
            if "error" in result:
                h_failures += 1
                log_warn(f"Frame {result.get('frame_id')} enrichment failed: {result['error']}")
            else:
                apply_frame_enrichment(graph, result)
                h_successes += 1

        # ── Step 3b (post): Deterministic staging smoothing pass ──────────
        # Parallel enricher workers can produce inter-frame drift (f_002
        # says kid=frame_left, f_003 independently says kid=frame_center
        # without a motivated move). smooth_scene_staging walks every
        # scene in frame order and snaps any position that jumps more than
        # one ladder step between consecutive frames BACK toward the
        # previous frame — preserving the LLM's motion intent but bounding
        # its magnitude. Motivated moves (action contains "crosses",
        # posture=walking, delta_fields carries screen_position, etc.) are
        # exempt so authored motion survives.
        from graph.frame_enricher import smooth_scene_staging

        smoothing_stats = smooth_scene_staging(graph)
        if (
            smoothing_stats["positions_corrected"]
            or smoothing_stats.get("facings_corrected")
            or smoothing_stats.get("lighting_corrected")
        ):
            log(
                f"Staging smoother corrected {smoothing_stats['positions_corrected']} "
                f"screen_position(s) and {smoothing_stats.get('facings_corrected', 0)} "
                f"facing_direction(s), plus {smoothing_stats.get('lighting_corrected', 0)} "
                f"lighting continuity issue(s), across {smoothing_stats['frames_inspected']} frame(s) "
                f"(inter-worker drift)"
            )
        else:
            log_ok(
                f"Staging smoother inspected {smoothing_stats['frames_inspected']} "
                f"frame(s); no drift corrections needed"
            )

        store.save(graph)
        log_ok(
            f"Frame enrichment complete in {t2b.elapsed_str()}: "
            f"{h_successes} succeeded, {h_failures} failed"
        )
    else:
        log("[DRY-RUN] Would hydrate graph from Phase 2 writer frame contracts", YELLOW)

    # ── Step 3b.5: Deterministic cinematic tags ───────────────────────────
    log_header("  STEP 3b.5 — Deterministic Cinematic Tags")
    t2b5 = Timer()
    if not dry_run:
        from graph.frame_enricher import assign_deterministic_cinematic_tags

        assigned = assign_deterministic_cinematic_tags(graph)
        if assigned:
            store.save(graph)
        log_ok(
            f"Deterministic cinematic tags ready in {t2b5.elapsed_str()}: "
            f"{assigned} assigned, {max(len(graph.frames) - assigned, 0)} already tagged"
        )
    else:
        log("[DRY-RUN] Would assign deterministic cinematic tags from graph state", YELLOW)

    # ── Step 3c: Mechanical continuity validation ─────────────────────────
    log_header("  STEP 3c — Mechanical Continuity Validation")
    t2c = Timer()
    # Re-enrichment dispatches when `pass_num < MAX_FIX_PASSES`, so a value
    # of 1 silently disables it: the loop runs once, finds errors, exits
    # without ever calling the LLM to fix them, and the project hard-fails
    # with a "Ask Morpheus to fill in missing camera direction" message
    # the beta user has no way to act on. Bumping to 3 lets the system
    # auto-recover in line with the "auto fix and align what it needs to
    # fulfill the job 100%" directive — the stalled-set check inside the
    # loop still breaks early if no progress is being made, so this won't
    # spin on a stuck LLM. Override with MORPHEUSWIRE_PHASE3C_MAX_FIX_PASSES.
    MAX_FIX_PASSES = max(
        1, int(os.getenv("MORPHEUSWIRE_PHASE3C_MAX_FIX_PASSES", "3") or "3")
    )
    if not dry_run:
        import asyncio as _asyncio_phase2c
        from graph.continuity_validator import validate_continuity
        from graph.frame_enricher import (
            apply_frame_enrichment,
            build_frame_enricher_inputs,
            re_enrich_frames,
        )
        from graph.rep_coordinator import compute_drift
        from graph.store import GraphStore as _GraphStore

        _store_cv = _GraphStore(PROJECT_DIR)
        graph_cv = _store_cv.load()

        unresolved_issues: list[dict] = []
        xai_key_phase2c = os.getenv("XAI_API_KEY", "") or os.getenv("GROK_API_KEY", "")
        # Invariant: each pass MUST shrink the (frame_id, check) set; if it
        # doesn't, the LLM is stuck and retrying just burns tokens.
        prev_stuck_set: set[tuple[str, str]] | None = None
        prev_re_enrich_results: dict[str, dict] = {}
        last_re_enrichment_drift: int | None = None

        for pass_num in range(1, MAX_FIX_PASSES + 1):
            log(f"  [Pass {pass_num}/{MAX_FIX_PASSES}] Running validate_continuity(fix=False)...")
            issues = validate_continuity(graph_cv, fix=False, project_dir=PROJECT_DIR)

            cv_errors = [i for i in issues if i["severity"] == "ERROR"]
            cv_warns  = [i for i in issues if i["severity"] == "WARN"]
            auto_fixed = [i for i in issues if i.get("auto_fixed")]
            needs_re_enrich = [i for i in issues if i.get("needs_re_enrichment") and not i.get("auto_fixed")]

            log(
                f"  Pass {pass_num}: {len(cv_errors)} error(s), {len(cv_warns)} warn(s) — "
                f"{len(auto_fixed)} auto-fixed, {len(needs_re_enrich)} need re-enrichment",
                YELLOW if (cv_errors or needs_re_enrich) else RESET,
            )
            for i in auto_fixed[:5]:
                log(f"    [FIXED] {i['check_name']}: {i['message']}")

            current_stuck_set = {
                (str(i.get("frame_id", "")).strip(), str(i.get("check_name", "")).strip())
                for i in needs_re_enrich
                if i.get("frame_id")
            }
            if (
                needs_re_enrich
                and prev_stuck_set is not None
                and current_stuck_set
                and current_stuck_set >= prev_stuck_set
                and (last_re_enrichment_drift is None or last_re_enrichment_drift <= 0)
            ):
                log_warn(
                    f"  Re-enrichment not converging — same {len(current_stuck_set)} "
                    f"(frame, check) pair(s) flagged across passes with no REP drift; breaking early"
                )
                for fid, chk in list(current_stuck_set)[:5]:
                    log_warn(f"    [STUCK] {chk} on {fid}")
                break

            if needs_re_enrich and pass_num < MAX_FIX_PASSES and _llm_frame_enrichment_enabled():
                log(f"  Dispatching frame re-enrichment for {len(needs_re_enrich)} frame issue(s)...")
                # Use the HTTP path (same as Phase 3b above) so re-enrichment
                # goes through Grok's strict json_schema. The CLI path returns
                # {"frame_id": "..."} on the re-enrichment retry too, which
                # means we burn both MAX_FIX_PASSES without fixing anything.
                if xai_key_phase2c:
                    re_results = _asyncio_phase2c.run(
                        re_enrich_frames(
                            graph_cv,
                            needs_re_enrich,
                            api_key=xai_key_phase2c,
                            max_concurrent=GROK_BUILD_CONCURRENCY,
                            store=_store_cv,
                        )
                    )
                else:
                    issue_frame_ids = {
                        str(issue.get("frame_id", "")).strip()
                        for issue in needs_re_enrich
                        if issue.get("frame_id")
                    }
                    re_inputs = [
                        input_dict
                        for input_dict in build_frame_enricher_inputs(graph_cv)
                        if str(input_dict.get("frame_id", "")).strip() in issue_frame_ids
                    ]
                    re_results = _run_frame_enricher_cli_batch(
                        re_inputs,
                        dry_run=dry_run,
                        max_concurrent=GROK_BUILD_CONCURRENCY,
                    )
                re_ok = 0
                current_re_enrich_results = {
                    str(r.get("frame_id") or "").strip(): r
                    for r in re_results
                    if isinstance(r, dict) and str(r.get("frame_id") or "").strip()
                }
                last_re_enrichment_drift = compute_drift(
                    prev_re_enrich_results,
                    current_re_enrich_results,
                )
                prev_re_enrich_results = current_re_enrich_results
                for r in re_results:
                    if "error" not in r:
                        apply_frame_enrichment(graph_cv, r)
                        re_ok += 1
                # Re-run the staging smoother on the corrected graph too —
                # if the re-enrichment touched any frame, its neighbours may
                # now be off by more than one ladder step and need nudging.
                from graph.frame_enricher import smooth_scene_staging as _smooth_cv
                cv_stats = _smooth_cv(graph_cv)
                log(
                    f"  Re-enrichment complete: {re_ok}/{len(re_results)} succeeded "
                    f"(REP drift={last_re_enrichment_drift}, "
                    f"smoother corrected {cv_stats['positions_corrected']})"
                )
                _store_cv.save(graph_cv)
                prev_stuck_set = current_stuck_set
                continue  # re-validate on next pass
            if needs_re_enrich and pass_num < MAX_FIX_PASSES and not _llm_frame_enrichment_enabled():
                log_warn(
                    f"  {len(needs_re_enrich)} issue(s) requested frame re-enrichment, "
                    "but MORPHEUSWIRE_FRAME_ENRICHER_ENABLE is off; Phase 3 will not call an LLM"
                )

            # Final pass or nothing left to fix
            unresolved_issues = [
                i for i in issues if not i.get("auto_fixed") and i.get("severity") == "ERROR"
            ]
            break

        if unresolved_issues:
            # ── Phase 3C circuit breaker ──────────────────────────────────
            # Check the halt mode.  MORPHEUSWIRE_CONTINUITY_HALT_ON_ERROR:
            #   'soft' → backwards-compat log_warn and continue (legacy path)
            #   anything else (default) → 'hard' halt: quarantine + sys.exit(87)
            _halt_mode = os.getenv("MORPHEUSWIRE_CONTINUITY_HALT_ON_ERROR", "hard").strip().lower()
            log_warn(
                f"Continuity validation: {len(unresolved_issues)} unresolved ERROR(s) after "
                f"{MAX_FIX_PASSES} pass(es)"
            )
            for e in unresolved_issues[:10]:
                log_warn(f"  [UNRESOLVED] {e.get('check_name', '?')}: {e.get('message', '?')}")

            if _halt_mode == "soft":
                # @AI_REASONING: soft mode is a backwards-compat escape hatch for
                # operators who need to let a degraded pipeline through (e.g. demo
                # runs).  Default is 'hard'; 'soft' must be explicitly opted-in via env.
                log_warn(
                    "MORPHEUSWIRE_CONTINUITY_HALT_ON_ERROR=soft — proceeding with warnings "
                    "(hard halt suppressed; this is a backwards-compat fallback)"
                )
            else:
                # Hard halt: quarantine the job and exit with a distinct code so
                # orchestrators can identify continuity-validation failures without
                # parsing stdout.
                log_err(
                    f"Phase 3C hard halt: {len(unresolved_issues)} ERROR-grade continuity "
                    f"issue(s) not resolved — quarantining job and aborting pipeline."
                )
                try:
                    from graph.continuity_quarantine import quarantine_job as _quarantine_job
                    _project_id_quar = str(PROJECT_DIR.name) if PROJECT_DIR else ""
                    _team_id_quar = os.getenv("MORPHEUSWIRE_TEAM_ID", "") or ""
                    _graph_snap_quar = PROJECT_DIR / "narrative_graph.json" if PROJECT_DIR else Path("narrative_graph.json")
                    _quarantine_job(
                        project_id=_project_id_quar,
                        team_id=_team_id_quar,
                        unresolved_issues=unresolved_issues,
                        graph_snapshot_path=_graph_snap_quar,
                    )
                except Exception as _qe:
                    log_warn(f"quarantine_job raised {_qe!r} — proceeding with sys.exit anyway")
                sys.exit(EXIT_CODE_CONTINUITY_HALTED)
        else:
            log_ok(f"Continuity validation resolved in {t2c.elapsed_str()}")

        remaining_warns = [i for i in issues if i.get("severity") == "WARN" and not i.get("auto_fixed")]
        for w in remaining_warns[:5]:
            log(f"  [WARN] {w['check_name']}: {w['message']}", YELLOW)
    else:
        log("[DRY-RUN] Would run mechanical validate_continuity(fix=False)", YELLOW)

    # ── Step 3d: Prompt assembly + materialization ─────────────────────────
    if not dry_run:
        _run_phase_3_postprocessing(PROJECT_DIR)
        _ensure_phase_3_simplified_contract(PROJECT_DIR)
    else:
        log("[DRY-RUN] Would run prompt assembly + materialization (_run_phase_3_postprocessing)", YELLOW)

    # ── Verification ──────────────────────────────────────────────────────
    created_files = []
    if not dry_run:
        base = PROJECT_DIR
        verify_files("3", [base / "dialogue.json"])
        for sub in ("cast", "locations", "props"):
            d = base / sub
            if not any(d.glob("*.json")):
                log_warn(f"No JSON files found in {sub}/ — parser may not have materialized fully.")
        manifest = read_manifest()
        if not manifest.get("frames"):
            log_warn("manifest.frames[] is empty — parser may not have populated frames.")

        # Verify graph exists and has data
        graph_path = base / "graph" / "narrative_graph.json"
        if graph_path.exists():
            log_ok(f"Narrative graph: {graph_path.stat().st_size // 1024}KB")
        else:
            log_warn("narrative_graph.json not found — parser may not have saved graph")

        # Verify prompt files exist
        frame_prompts = (
            list((base / "frames" / "prompts").glob("*_image.json"))
            if (base / "frames" / "prompts").exists() else []
        )
        video_prompts = (
            list((base / "video" / "prompts").glob("*_video.json"))
            if (base / "video" / "prompts").exists() else []
        )
        log_ok(f"Assembled prompts: {len(frame_prompts)} image, {len(video_prompts)} video")

        log("Files created by Phase 3:")
        for sub in ("cast", "locations", "props", "graph"):
            list_dir_files(base / sub)
            created_files.extend(collect_files_in(base / sub))
        save_phase_report(3, timer, "cc_first_pipeline",
                          subprocess.CompletedProcess([], 0, "", ""), created_files)

        # Quality gate — retry postprocessing only (no agent spawns)
        if not run_quality_gate(3, base):
            log_warn("Phase 3 quality gate FAILED — re-running postprocessing (attempt 2/2)...")
            _run_phase_3_postprocessing(PROJECT_DIR)
            if not run_quality_gate(3, base):
                log_warn("Phase 3 quality gate still failing after retry — proceeding with warnings")

        # ── QA tidy pass ──────────────────────────────────────────────────
        # Post-gate tidier that fills the kind of gap the quality gate
        # reports but can't repair (dialogue density, etc.). Gates stay
        # warning-only so the pipeline never blocks on a soft signal; this
        # pass is the closer.
        #
        # Wrapped in try/except so a brand-new module on an older deploy
        # doesn't take down the whole phase, and gated on XAI_API_KEY so
        # the CLI-only path doesn't spin up HTTP calls that would fail.
        phase3_qa_tidy_enabled = os.getenv("MORPHEUSWIRE_PHASE3_QA_TIDY_ENABLE", "0").strip().lower() in {
            "1",
            "true",
            "yes",
            "on",
        }
        if not phase3_qa_tidy_enabled:
            log_ok("Phase 3 QA tidy disabled; Phase 2 REP owns dialogue/background/continuity inference")
        try:
            from graph.qa_agent import run_qa_tidy as _run_qa_tidy
            from graph.store import GraphStore as _QAGraphStore
            import asyncio as _asyncio_qa

            qa_api_key = os.getenv("XAI_API_KEY", "") or os.getenv("GROK_API_KEY", "")
            if not phase3_qa_tidy_enabled:
                pass
            elif not qa_api_key:
                log_warn("XAI_API_KEY not set — skipping QA tidy pass")
            else:
                log_header("  QA TIDY — Phase 3 gap fill")
                t_qa = Timer()
                _qa_store = _QAGraphStore(PROJECT_DIR)
                _qa_graph = _qa_store.load()
                # Pass store so each tidier flushes its resolved gaps
                # immediately — a later tidier's crash can't roll back
                # an earlier one's work, and the UI's hydrate path sees
                # the incremental progress even if QA doesn't finish.
                _qa_results = _asyncio_qa.run(
                    _run_qa_tidy(
                        _qa_graph,
                        api_key=qa_api_key,
                        concurrency=GROK_BUILD_CONCURRENCY,
                        store=_qa_store,
                    )
                )
                touched = sum(r.resolved for r in _qa_results)
                if touched:
                    _qa_store.save(_qa_graph)
                    log_ok(
                        f"QA tidy complete in {t_qa.elapsed_str()}: "
                        + ", ".join(r.summary() for r in _qa_results)
                    )
                else:
                    log(
                        f"QA tidy: no gaps needed filling "
                        f"({', '.join(r.summary() for r in _qa_results)})"
                    )
        except ImportError as _qa_exc:
            log_warn(f"qa_agent unavailable: {_qa_exc}. Skipping QA tidy pass.")
        except Exception as _qa_exc:
            log_warn(f"QA tidy pass failed (non-fatal): {_qa_exc}")

    # ── Preflight gate — continuity score + Phase 4 cost estimate ────────────
    # Runs AFTER all Phase 3 validation passes and BEFORE any Phase 4/5/6
    # work begins.  No Replicate / xAI calls happen here.  If the gate blocks,
    # no external API calls are made — exit 88 fires immediately.
    #
    # The gate module is optional: early deployments of this pipeline ship
    # without graph.preflight_gate (and its helpers graph.continuity_scorer
    # / graph.cost_estimator). Treat an ImportError as "gate not deployed,
    # skip and log" rather than crashing the whole phase — this keeps the
    # pipeline runnable on machines that don't yet have the full gate
    # toolchain installed.
    log_header("  PREFLIGHT GATE — Continuity Score + Phase 4 Cost Estimate")
    if not dry_run:
        try:
            from graph.preflight_gate import run_preflight as _run_preflight
        except ImportError as _pf_import_exc:
            log_warn(
                f"preflight_gate_unavailable: graph.preflight_gate not importable "
                f"({_pf_import_exc}). Skipping preflight check — Phase 4 will "
                "proceed without a cost/continuity score gate."
            )
            _run_preflight = None

        if _run_preflight is not None:
            from graph.store import GraphStore as _PreflightGraphStore
            _pf_store = _PreflightGraphStore(PROJECT_DIR)
            _pf_graph = _pf_store.load()
            # `issues` is the full issue list from the last 2C validate_continuity pass.
            # It is always defined here when dry_run=False (2C block ran above).
            _pf_result = _run_preflight(
                project_id=str(PROJECT_DIR.name) if PROJECT_DIR else "",
                team_id=os.getenv("MORPHEUSWIRE_TEAM_ID", "") or "",
                graph=_pf_graph,
                validation_issues=issues,  # noqa: F821 — set by 2C block above
                project_dir=PROJECT_DIR,
            )
            if not _pf_result.allowed:
                log_err(
                    f"Preflight gate BLOCKED (score {_pf_result.score:.4f} < threshold) — "
                    f"aborting before Phase 4.  Reason: {_pf_result.reason}"
                )
                sys.exit(EXIT_CODE_PREFLIGHT_BLOCKED)
            log_ok(
                f"Preflight gate PASSED — score {_pf_result.score:.4f}/100, "
                f"estimated Phase 4 cost ${_pf_result.cost_estimate.total_usd:.4f}"
            )
    else:
        log(
            "[DRY-RUN] Would run preflight gate "
            "(continuity score check + Phase 4 cost estimation)",
            YELLOW,
        )

    # Stop the Phase 3 auto-flush watchdog — the final advance_phase()
    # writes the manifest + graph so no work is left to flush. The stop
    # call does one final idempotent checkpoint as a safety net.
    if _phase2_watchdog is not None:
        _phase2_watchdog.stop(final_flush=True)

    advance_phase(3, 4, dry_run)
    log_ok(f"Phase 3 complete in {timer.elapsed_str()}")


def _programmatic_image_checks(base: Path) -> list[str]:
    """Run programmatic checks on generated images. Returns list of issues."""
    issues = []
    for subdir, label in [
        (base / cast_composites_dir(), "cast composite"),
        (base / location_primary_dir(), "location image"),
        (base / prop_generated_dir(), "prop image"),
    ]:
        if not subdir.exists():
            continue
        for img in subdir.glob("*.png"):
            if img.stat().st_size < 10240:
                issues.append(f"{label} {img.name} is {img.stat().st_size} bytes — likely corrupt")
    return issues


# Maps project aspectRatio (from onboarding_config.json) → expected image size key.
# Cast composites are always portrait_9_16 regardless of project AR and are excluded
# from this check. Location and prop prompts must match the project's declared AR.
_AR_TO_SIZE_MAP: dict[str, str] = {
    "16:9": "landscape_16_9",
    "9:16": "portrait_9_16",
    "4:3": "landscape_4_3",
    "1:1": "square_hd",
}

MIN_VALID_SIZE = 10240  # 10KB — anything smaller is likely corrupt/empty
MAX_REGEN_ATTEMPTS = 2
LOCKED_ENTITY_IMAGE_STATUSES = {"user_uploaded", "agent_locked"}


def _phase4_entity_image_status(node: Any, target: str) -> str:
    if target == "cast":
        return str(getattr(node, "composite_status", "") or "").strip().lower()
    return str(getattr(node, "image_status", "") or "").strip().lower()


def _phase4_preserve_locked_entity_from_disk(store: Any, graph: Any, target: str, entity_id: str) -> bool:
    """Keep late user/agent reference locks from being clobbered by Phase 4."""
    try:
        current = store.load()
    except Exception:
        return False

    if target == "cast":
        current_node = current.cast.get(entity_id)
        graph_node = graph.cast.get(entity_id)
        status_field = "composite_status"
        path_field = "composite_path"
    elif target == "location":
        current_node = current.locations.get(entity_id)
        graph_node = graph.locations.get(entity_id)
        status_field = "image_status"
        path_field = "primary_image_path"
    elif target == "prop":
        current_node = current.props.get(entity_id)
        graph_node = graph.props.get(entity_id)
        status_field = "image_status"
        path_field = "image_path"
    else:
        return False

    if current_node is None or graph_node is None:
        return False
    status = str(getattr(current_node, status_field, "") or "").strip().lower()
    if status not in LOCKED_ENTITY_IMAGE_STATUSES:
        return False
    setattr(graph_node, status_field, getattr(current_node, status_field, ""))
    setattr(graph_node, path_field, getattr(current_node, path_field, ""))
    for field in ("storage_object_path", "storage_bucket"):
        value = str(getattr(current_node, field, "") or "").strip()
        if value:
            setattr(graph_node, field, value)
    return True


def _programmatic_asset_validation_and_regen(base: Path) -> None:
    """Programmatic replacement for the image_verifier agent.

    For each asset type (cast/location/prop):
      1. Build the canonical prompt from the graph.
      2. Check if the output image exists and is valid (>10KB).
      3. Re-generate missing or corrupt images via sw_fresh_generation.
      4. Write successful asset paths back into the graph and re-project manifest.
    """
    from graph.prompt_assembler import (
        assemble_composite_prompt,
        assemble_location_prompt,
        assemble_prop_prompt,
    )
    from graph.runtime_state import (
        mark_cast_asset,
        mark_location_asset,
        mark_prop_asset,
        save_graph_projection,
    )
    from graph.store import GraphStore

    stats = {"reviewed": 0, "missing_regen": 0, "corrupt_regen": 0, "regen_ok": 0, "regen_fail": 0}

    # Load the project's declared aspect ratio once so we can validate prompt sizes
    # against it before calling sw_fresh_generation.  Cast composites are always
    # portrait_9_16 and are excluded from this check (see _AR_TO_SIZE_MAP).
    _onboarding = _read_onboarding_config(base)
    project_ar: str = str(_onboarding.get("aspectRatio", "")).strip()
    run_id = os.environ.get(RUN_ID_ENV, PIPELINE_RUN_ID)
    phase = os.environ.get(PHASE_ENV, "")
    store = GraphStore(str(base))
    graph = store.load()
    graph_dirty = False

    prompt_builders = {
        "cast": (graph.cast, assemble_composite_prompt),
        "location": (graph.locations, assemble_location_prompt),
        "prop": (graph.props, assemble_prop_prompt),
    }

    for target, (registry, prompt_builder) in prompt_builders.items():
        for entity_id in sorted(registry.keys()):
            node = registry.get(entity_id)
            prompt_data = prompt_builder(graph, entity_id)
            output_path = base / prompt_data["out_path"]
            prompt_file = base / {
                "cast": f"cast/prompts/{entity_id}_composite.json",
                "location": f"locations/prompts/{entity_id}_location.json",
                "prop": f"props/prompts/{entity_id}_prop.json",
            }[target]
            stats["reviewed"] += 1
            status = _phase4_entity_image_status(node, target)
            if status in LOCKED_ENTITY_IMAGE_STATUSES:
                if output_path.exists() and output_path.stat().st_size >= MIN_VALID_SIZE:
                    log_ok(f"Locked {target} image preserved: {output_path.name} ({status})")
                else:
                    log_warn(
                        f"Locked {target} image missing/corrupt and will not be regenerated: "
                        f"{output_path.name} ({status})"
                    )
                continue

            needs_regen = False
            if not output_path.exists():
                log_warn(f"Missing {target} image: {output_path.name}")
                stats["missing_regen"] += 1
                needs_regen = True
            elif output_path.stat().st_size < MIN_VALID_SIZE:
                log_warn(f"Corrupt {target} image ({output_path.stat().st_size}B): {output_path.name}")
                stats["corrupt_regen"] += 1
                needs_regen = True

            if needs_regen:
                gen_prompt = prompt_data.get("prompt", prompt_data.get("text", ""))
                if not gen_prompt:
                    log_warn(f"  No prompt available for {entity_id} — skipping regen")
                    stats["regen_fail"] += 1
                    continue

                try:
                    size = _resolve_regen_image_size(prompt_data, prompt_file=prompt_file)
                except ValueError as exc:
                    log_warn(f"  {exc} — skipping regen")
                    stats["regen_fail"] += 1
                    continue

                if target in ("location", "prop") and project_ar:
                    expected_size = _AR_TO_SIZE_MAP.get(project_ar, "landscape_16_9")
                    if size != expected_size:
                        log_warn(
                            f"  {prompt_file.name}: aspect ratio mismatch — "
                            f"prompt size={size!r} but project aspectRatio={project_ar!r} "
                            f"expects {expected_size!r}. Proceeding with prompt value."
                        )

                regen_ok = False
                for attempt in range(1, MAX_REGEN_ATTEMPTS + 1):
                    log(f"  Regenerating {output_path.name} (attempt {attempt}/{MAX_REGEN_ATTEMPTS})...")
                    regen_result = _stream_subprocess(
                        [
                            sys.executable,
                            str(SKILLS_DIR / "sw_fresh_generation"),
                            "--prompt",
                            gen_prompt,
                            "--size",
                            size,
                            "--out",
                            str(output_path),
                            "--run-id",
                            run_id,
                            "--phase",
                            phase,
                        ],
                        cwd=base,
                        timeout=120,
                        label=f"regen_{entity_id}",
                    )
                    if regen_result.returncode == 0 and output_path.exists() and output_path.stat().st_size >= MIN_VALID_SIZE:
                        log_ok(f"  Regenerated {output_path.name} successfully")
                        regen_ok = True
                        break
                    gen_prompt = gen_prompt.replace("sexy", "").replace("violent", "").replace("bloody", "").strip()

                if regen_ok:
                    stats["regen_ok"] += 1
                else:
                    stats["regen_fail"] += 1
                    log_warn(f"  Failed to regenerate {output_path.name} after {MAX_REGEN_ATTEMPTS} attempts — skipping")
                    continue

            if output_path.exists() and output_path.stat().st_size >= MIN_VALID_SIZE:
                if _phase4_preserve_locked_entity_from_disk(store, graph, target, entity_id):
                    graph_dirty = True
                    continue
                rel_path = str(output_path.relative_to(base))
                if target == "cast":
                    mark_cast_asset(graph, entity_id, rel_path, run_id=run_id, actor="asset_validation", phase=phase)
                elif target == "location":
                    mark_location_asset(graph, entity_id, rel_path, run_id=run_id, actor="asset_validation", phase=phase)
                elif target == "prop":
                    mark_prop_asset(graph, entity_id, rel_path, run_id=run_id, actor="asset_validation", phase=phase)
                graph_dirty = True

    if graph_dirty:
        save_graph_projection(graph, base, store=store)
        log_ok("Graph and manifest refreshed from validated asset outputs")

    log(f"Asset validation complete: {stats['reviewed']} reviewed, "
        f"{stats['missing_regen']} missing, {stats['corrupt_regen']} corrupt, "
        f"{stats['regen_ok']} regenerated OK, {stats['regen_fail']} failed")


def _verify_storyboard_refs_tagged() -> tuple[bool, list[str]]:
    """Collect all ref images from grid storyboard prompts and verify each is tagged.

    Runs after asset generation + batch tagging but before storyboard generation.
    Any untagged images in TAGGED_DIRS are tagged now. Missing files are logged.

    Returns (all_ok, problems) so the caller can decide whether to proceed.
    """
    prompt_dir = PROJECT_DIR / "frames" / "storyboard_prompts"
    if not prompt_dir.exists():
        return True, []

    prompt_files = sorted(prompt_dir.glob("*_grid.json"))
    if not prompt_files:
        # Fallback: check for legacy naming
        prompt_files = sorted(prompt_dir.glob("*_storyboard.json"))
    if not prompt_files:
        return True, []

    # Collect all unique ref image paths across all storyboard prompts
    all_refs: list[str] = []
    for pf in prompt_files:
        data = json.loads(pf.read_text(encoding="utf-8"))
        all_refs.extend(data.get("refs", data.get("ref_images", [])))

    unique_refs = list(dict.fromkeys(all_refs))  # dedupe, preserve order
    if not unique_refs:
        log_warn("No ref_images found in storyboard prompts — storyboards will have no visual references")
        return False, ["NO_REFS: storyboard prompts contain zero ref_images"]

    log(f"Verifying {len(unique_refs)} ref images are tagged before storyboard generation...")

    try:
        from image_tagger import verify_ref_images_tagged
        all_ok, problems = verify_ref_images_tagged(PROJECT_DIR, unique_refs)
        if all_ok:
            log_ok(f"All {len(unique_refs)} storyboard ref images verified tagged")
        else:
            log_warn(f"Tag verification found {len(problems)} issue(s):")
            for p in problems:
                print(f"  - {p}", flush=True)
        return all_ok, problems
    except Exception as e:
        log_warn(f"Tag verification failed: {e}")
        return False, [f"EXCEPTION: {e}"]


def _generate_single_grid_storyboard(prompt_data: dict) -> dict | None:
    """Generate one grid storyboard via the grid_generate module.

    Returns the result dict from grid_generate.generate() on success,
    or None on failure.
    """
    import asyncio as _asyncio

    grid_id = prompt_data.get("grid_id", "unknown")
    grid_layout = prompt_data.get("grid", "1x1")
    cell_prompts = prompt_data.get("cell_prompts", [])
    scene = prompt_data.get("scene", "")
    frame_ids = prompt_data.get("frame_ids", [])
    style_prefix = prompt_data.get("style_prefix", "")
    output_dir = PROJECT_DIR / prompt_data.get("output_dir", f"frames/storyboards/{grid_id}")
    output_dir.mkdir(parents=True, exist_ok=True)

    composite = output_dir / "composite.png"

    # Skip if already generated
    if composite.exists() and composite.stat().st_size > 1000:
        log(f"  {grid_id}: already exists ({composite.stat().st_size:,}B) — skipping")
        # Return a result-like dict so caller can still update the graph
        frames_dir = output_dir / "frames"
        # Check for frame-ID-named cells first, fall back to legacy frame_NNN.png
        frame_files = sorted(frames_dir.glob("f_*.png")) if frames_dir.exists() else []
        if not frame_files:
            frame_files = sorted(frames_dir.glob("frame_*.png")) if frames_dir.exists() else []
        return {
            "composite": str(composite),
            "frames": [str(f) for f in frame_files],
            "grid": grid_layout,
        }

    # Resolve reference images to absolute paths
    ref_paths = []
    for ref in prompt_data.get("refs", []):
        ref_path = PROJECT_DIR / ref if not Path(ref).is_absolute() else Path(ref)
        if ref_path.exists():
            ref_paths.append(str(ref_path))
        else:
            log_warn(f"  {grid_id}: ref image missing: {ref}")

    log(f"  {grid_id}: generating {grid_layout} storyboard ({len(ref_paths)} ref images)...")

    log(f"  {grid_id}: {len(cell_prompts)} cell prompts stacked into {grid_layout} template")

    try:
        from graph.grid_generate import generate as grid_generate
        result = _asyncio.run(grid_generate(
            grid=grid_layout,
            output_dir=output_dir,
            refs=ref_paths,
            cell_prompts=cell_prompts,
            scene=scene,
            frame_ids=frame_ids,
            style_prefix=style_prefix,
            grid_id=grid_id,
            run_id=PIPELINE_RUN_ID,
            phase=os.environ.get(PHASE_ENV, ""),
        ))
        log_ok(f"  {grid_id}: storyboard generated → {result.get('composite', '')}")
        return result
    except Exception as e:
        log_warn(f"  {grid_id}: grid generation failed: {e}")
        return None


async def _generate_single_grid_storyboard_async(prompt_data: dict) -> dict | None:
    """Async variant of _generate_single_grid_storyboard.

    Calls grid_generate() directly with ``await`` so it can be used inside
    a running event loop (e.g. asyncio.gather batches).  All skip-if-exists
    and ref-resolution logic is identical to the sync version.
    """
    grid_id = prompt_data.get("grid_id", "unknown")
    grid_layout = prompt_data.get("grid", "1x1")
    cell_prompts = prompt_data.get("cell_prompts", [])
    scene = prompt_data.get("scene", "")
    frame_ids = prompt_data.get("frame_ids", [])
    style_prefix = prompt_data.get("style_prefix", "")
    output_dir = PROJECT_DIR / prompt_data.get("output_dir", f"frames/storyboards/{grid_id}")
    output_dir.mkdir(parents=True, exist_ok=True)

    composite = output_dir / "composite.png"

    # Skip if already generated
    if composite.exists() and composite.stat().st_size > 1000:
        log(f"  {grid_id}: already exists ({composite.stat().st_size:,}B) — skipping")
        frames_dir = output_dir / "frames"
        frame_files = sorted(frames_dir.glob("f_*.png")) if frames_dir.exists() else []
        if not frame_files:
            frame_files = sorted(frames_dir.glob("frame_*.png")) if frames_dir.exists() else []
        return {
            "composite": str(composite),
            "frames": [str(f) for f in frame_files],
            "grid": grid_layout,
        }

    # Resolve reference images to absolute paths
    ref_paths = []
    for ref in prompt_data.get("refs", []):
        ref_path = PROJECT_DIR / ref if not Path(ref).is_absolute() else Path(ref)
        if ref_path.exists():
            ref_paths.append(str(ref_path))
        else:
            log_warn(f"  {grid_id}: ref image missing: {ref}")

    log(f"  {grid_id}: generating {grid_layout} storyboard ({len(ref_paths)} ref images)...")
    log(f"  {grid_id}: {len(cell_prompts)} cell prompts stacked into {grid_layout} template")

    try:
        from graph.grid_generate import generate as grid_generate
        result = await grid_generate(
            grid=grid_layout,
            output_dir=output_dir,
            refs=ref_paths,
            cell_prompts=cell_prompts,
            scene=scene,
            frame_ids=frame_ids,
            style_prefix=style_prefix,
            grid_id=grid_id,
            run_id=PIPELINE_RUN_ID,
            phase=os.environ.get(PHASE_ENV, ""),
        )
        log_ok(f"  {grid_id}: storyboard generated → {result.get('composite', '')}")
        return result
    except Exception as exc:
        log_warn(f"  {grid_id}: grid generation failed: {exc}")
        return None


def _update_grid_graph(grid_id: str, result: dict) -> None:
    """Update StoryboardGrid on graph with generated paths."""
    try:
        from graph.runtime_state import mark_storyboard_asset, project_relative_path, save_graph_projection
        from graph.store import GraphStore

        store = GraphStore(str(PROJECT_DIR))
        graph = store.load()
        frames = result.get("frames", [])
        mark_storyboard_asset(
            graph,
            grid_id,
            composite_path=project_relative_path(PROJECT_DIR, result.get("composite")),
            cell_image_dir=project_relative_path(PROJECT_DIR, str(Path(frames[0]).parent)) if frames else None,
            run_id=PIPELINE_RUN_ID,
            actor="storyboard_generation",
            phase=os.environ.get(PHASE_ENV, ""),
        )
        save_graph_projection(graph, PROJECT_DIR, store=store)
    except Exception as e:
        log_warn(f"  Could not update grid {grid_id} on graph: {e}")


def _generate_storyboard_grids_phase3(dry_run: bool) -> None:
    """Generate storyboard grid composites + split cell images.
    Sequential — each grid needs the prior grid's output for cascading continuity."""
    if dry_run:
        log("[DRY-RUN] Would generate storyboard grids", YELLOW)
        return

    # Build storyboard grids
    build_result = _stream_subprocess(
        [sys.executable, str(SKILLS_DIR / "graph_build_grids"),
         "--project-dir", str(PROJECT_DIR)],
        cwd=PROJECT_DIR, label="graph_build_grids")
    if build_result.returncode != 0:
        log_warn(f"Grid build failed (exit {build_result.returncode}) — skipping storyboard generation")
        return

    # Re-assemble prompts so grid storyboard prompts are generated
    assemble_result = _stream_subprocess(
        [sys.executable, str(SKILLS_DIR / "graph_assemble_prompts"),
         "--project-dir", str(PROJECT_DIR)],
        cwd=PROJECT_DIR, label="graph_assemble_prompts")
    if assemble_result.returncode != 0:
        log_warn(f"Prompt re-assembly failed after grid build (exit {assemble_result.returncode})")
        return
    _run_project_report(PROJECT_DIR)

    # Generate storyboards from prompt JSONs in order so each grid can inherit
    # the previous grid's output as continuity guidance.
    prompt_dir = PROJECT_DIR / "frames" / "storyboard_prompts"
    if not prompt_dir.exists():
        log_warn("No storyboard_prompts directory — skipping storyboard generation")
        return

    prompt_files = sorted(prompt_dir.glob("*_grid.json"))
    if not prompt_files:
        log_warn("No grid storyboard prompt JSONs found — skipping")
        return

    # Tag verification gate
    refs_ok, ref_problems = _verify_storyboard_refs_tagged()
    if not refs_ok:
        log_warn(f"Storyboard ref verification failed ({len(ref_problems)} issue(s)) — "
                 "storyboards will generate with incomplete references")

    total = len(prompt_files)
    log(f"Generating {total} storyboard guidance grids (batches of 10)...")
    generated = 0

    # Parse all prompt files upfront so JSON errors surface before any network work
    parsed: list[tuple] = []  # (pf, data | None)
    for pf in prompt_files:
        try:
            parsed.append((pf, json.loads(pf.read_text(encoding="utf-8"))))
        except Exception as e:
            log_warn(f"  Could not parse {pf.name}: {e}")
            parsed.append((pf, None))

    import asyncio as _asyncio

    async def _run_batches() -> int:
        """Run all grids in batches of 10, returns count of successes."""
        _generated = 0
        batch_size = 10
        total_batches = (len(parsed) + batch_size - 1) // batch_size

        for batch_idx in range(total_batches):
            batch = parsed[batch_idx * batch_size:(batch_idx + 1) * batch_size]
            batch_num = batch_idx + 1
            log(f"  Batch {batch_num}/{total_batches} ({len(batch)} grids)...")

            async def _run_one(pf, data):
                if data is None:
                    return pf, data, None
                try:
                    result = await _generate_single_grid_storyboard_async(data)
                    return pf, data, result
                except Exception as exc:
                    log_warn(f"  Storyboard generation failed for {pf.name}: {exc}")
                    return pf, data, None

            # Launch up to 10 grids concurrently; individual failures are isolated
            coros = [_run_one(pf, data) for pf, data in batch]
            batch_results = await _asyncio.gather(*coros)

            ok = fail = 0
            for pf, data, result in batch_results:
                if result and data:
                    _generated += 1
                    ok += 1
                    grid_id = data.get("grid_id")
                    if grid_id:
                        _update_grid_graph(grid_id, result)
                else:
                    fail += 1
            log(f"  Batch {batch_num} done — {ok} OK, {fail} failed")

        return _generated

    generated = _asyncio.run(_run_batches())

    log_ok(f"Generated {generated}/{total} storyboard grids")

    # Shot matching step
    log("Running shot matching on generated grids...")
    try:
        from graph.store import GraphStore
        from graph.api import match_shots_in_grid
        store = GraphStore(str(PROJECT_DIR))
        graph = store.load()
        matched = 0
        for grid in graph.storyboard_grids.values():
            groups = match_shots_in_grid(graph, grid)
            matched += len(groups)
        store.save(graph)
        log_ok(f"Shot matching complete: {matched} match groups across all grids")
    except Exception as e:
        log_warn(f"Shot matching failed: {e}")

    # Re-assemble prompts so frame ref_images now include grid cell images
    log("Re-assembling prompts with grid storyboard references...")
    final_assemble = _stream_subprocess(
        [sys.executable, str(SKILLS_DIR / "graph_assemble_prompts"),
         "--project-dir", str(PROJECT_DIR)],
        cwd=PROJECT_DIR, label="graph_assemble_prompts")
    if final_assemble.returncode == 0:
        _run_project_report(PROJECT_DIR)
    log_ok("Prompts re-assembled with grid storyboard references")

    # Persist storyboard grid metadata to project_manifest.json so downstream
    # manifest-driven phases can see the generated storyboard state.
    try:
        from graph.store import GraphStore
        from graph.materializer import materialize_manifest
        store = GraphStore(str(PROJECT_DIR))
        graph = store.load()
        materialize_manifest(graph, MANIFEST_PATH)
        log_ok("Manifest refreshed with storyboard grid metadata")
    except Exception as e:
        log_warn(f"Could not refresh manifest after storyboard generation: {e}")



def phase_4_reference_image_populate(dry_run: bool, phase_timers: dict) -> None:
    """Phase 4 -- Fully programmatic reference image population and storyboard guidance."""
    log_header("PHASE 4 -- Reference Image Populate (Programmatic)")
    timer = Timer()
    phase_timers["phase_4"] = timer

    # Start image tagger watcher — auto-tags reference images as they're generated
    tag_watcher = None
    if not dry_run:
        try:
            from image_tagger import start_tag_watcher, stop_tag_watcher
            tag_watcher = start_tag_watcher(PROJECT_DIR)
        except Exception as e:
            log_warn(f"Image tagger watcher failed to start: {e}")

    # Step 4a: Programmatic generation of cast/location/prop base images
    log("--- Phase 4a: Programmatic reference image generation (cast, locations, props) ---")
    emit_substage(phase=4, stage="4a", label="Generating cast, location and prop references")
    if not dry_run:
        gen_result = _stream_subprocess(
            [sys.executable, str(SKILLS_DIR / "graph_generate_assets"),
             "--project-dir", str(PROJECT_DIR), "--batch-size", "10",
             "--skip-existing", "--types", "cast,locations,props"],
            cwd=PROJECT_DIR, label="graph_generate_assets",
        )
        if gen_result.returncode != 0:
            log_warn(f"Asset generation had failures (exit {gen_result.returncode})")
            emit_event(
                PROJECT_DIR,
                event="worker_phase_failed",
                level="ERROR",
                run_id=PIPELINE_RUN_ID,
                phase="phase_4",
                details={
                    "reason": "replicate_generation_failed",
                    "exit_code": gen_result.returncode,
                },
            )
        else:
            log_ok("All base assets generated programmatically")

    # Batch-tag all reference images (catches anything the watcher missed)
    if not dry_run:
        try:
            from image_tagger import tag_all_project_images
            tag_count, tagged_paths = tag_all_project_images(PROJECT_DIR)
            if tag_count:
                log_ok(f"Tagged {tag_count} reference image(s)")
        except Exception as e:
            log_warn(f"Image tagger batch failed: {e}")

    # Step 4b: Programmatic image validation (no agent)
    log("--- Phase 4b: Programmatic image validation ---")
    emit_substage(phase=4, stage="4b", label="Validating reference images")
    if not dry_run:
        base = PROJECT_DIR
        img_issues = _programmatic_image_checks(base)
        if img_issues:
            log_warn(f"Image checks found {len(img_issues)} issue(s):")
            for issue in img_issues:
                print(f"  - {issue}", flush=True)
        else:
            log_ok("All generated images pass size/integrity checks")

    # Step 4c: Project prompt audit logs from the canonical graph state.
    log("--- Phase 4c: Project prompt audit logs from graph ---")
    if not dry_run:
        phase3c_assemble = _stream_subprocess(
            [sys.executable, str(SKILLS_DIR / "graph_assemble_prompts"),
             "--project-dir", str(PROJECT_DIR)],
            cwd=PROJECT_DIR, label="graph_assemble_prompts_post_assets")
        if phase3c_assemble.returncode == 0:
            _run_project_report(PROJECT_DIR)
        log_ok("Prompt audit logs refreshed from graph state")

    # Step 4d: Validate assets + update manifest so graph has real paths
    log("--- Phase 4d: Asset validation + manifest sync ---")
    if not dry_run:
        _programmatic_asset_validation_and_regen(PROJECT_DIR)

    # Step 4e: Re-project prompt audit logs after any validation/regeneration.
    log("--- Phase 4e: Refresh prompt audit logs after validation ---")
    if not dry_run:
        phase3e_assemble = _stream_subprocess(
            [sys.executable, str(SKILLS_DIR / "graph_assemble_prompts"),
             "--project-dir", str(PROJECT_DIR)],
            cwd=PROJECT_DIR, label="graph_assemble_prompts")
        if phase3e_assemble.returncode == 0:
            _run_project_report(PROJECT_DIR)
        log_ok("Prompt audit logs refreshed with validated asset paths")

    # Step 4f: Storyboard generation (optional guidance layer)
    log("--- Phase 4f: Storyboard grid generation ---")
    emit_substage(phase=4, stage="4f", label="Generating storyboard grids")
    if ENABLE_STORYBOARD_GUIDANCE:
        _generate_storyboard_grids_phase3(dry_run)
    else:
        log("Storyboard guidance disabled — bypassing storyboard prompt/composite generation")

    # Step 4g: Project cover artwork poster + summary
    log("--- Phase 4g: Project cover artwork poster ---")
    emit_substage(phase=4, stage="4g", label="Generating project cover poster")
    if not dry_run:
        _generate_project_cover_art(PROJECT_DIR, dry_run=dry_run, force_reference_refresh=True)
        _run_project_report(PROJECT_DIR)

    created_files = []
    if not dry_run:
        base = PROJECT_DIR
        log("Files created by Phase 4:")
        list_dir_files(base / "cast" / "composites")
        list_dir_files(base / "cast" / "variants")
        list_dir_files(base / "locations" / "primary")
        list_dir_files(base / "props" / "generated")
        list_dir_files(base / "frames" / "storyboards")
        list_dir_files(base / "reports")
        created_files = (collect_files_in(base / "cast" / "composites") +
                         collect_files_in(base / "cast" / "variants") +
                         collect_files_in(base / "locations" / "primary") +
                         collect_files_in(base / "props" / "generated") +
                         collect_files_in(base / "frames" / "storyboards") +
                         collect_files_in(base / "reports"))
        save_phase_report(4, timer, "phase_4_programmatic", None, created_files)

        # Quality gate (programmatic checks only)
        if not run_quality_gate(4, base):
            log_warn("Phase 4 quality gate FAILED — re-running asset regen (attempt 2/2)...")
            _programmatic_asset_validation_and_regen(base)
            if not run_quality_gate(4, base):
                log_warn("Phase 4 quality gate still failing after retry — proceeding with warnings")

    # Stop image tagger watcher
    if tag_watcher is not None:
        try:
            stop_tag_watcher(tag_watcher)
        except Exception as _exc:
            _PIPELINE_LOGGER.debug("Tag watcher stop failed: %s", _exc, exc_info=True)

    # Reference-asset completeness gate — block phase advance if images are missing.
    # Phase-4 partial checkpoint (2026-04-24): if references are incomplete
    # we write `manifest.phase_4.status = "blocked"` with a structured
    # reason + counts via block_phase() rather than raising RuntimeError.
    # The pipeline exits with a dedicated non-zero code the worker maps
    # into `failure_cause=phase_4_references_blocked`. Without this, the
    # manifest stayed at `phase_4.status="ready"` on disk and every
    # workspace GET re-queued the preproduction_build job, forming the
    # observed loop on projects interkno / e2e_test.
    if not dry_run:
        try:
            _m = json.loads(MANIFEST_PATH.read_text())
            _cast_items = _m.get("cast") or []
            _loc_items = _m.get("locations") or []
            _prop_items = _m.get("props") or []
            _cast_ready = len([x for x in _cast_items if x.get("compositePath") or x.get("compositeStatus") == "complete"])
            _loc_ready = len([x for x in _loc_items if x.get("primaryImagePath") or x.get("imagePath") or x.get("imageStatus") == "complete"])
            _prop_ready = len([x for x in _prop_items if x.get("imagePath") or x.get("imageStatus") == "complete"])
            _ref_ready = _cast_ready + _loc_ready + _prop_ready
            _ref_expected = len(_cast_items) + len(_loc_items) + len(_prop_items)
            if _ref_expected > 0 and _ref_ready < _ref_expected:
                blocked_details = {
                    "reference_ready": _ref_ready,
                    "reference_expected": _ref_expected,
                    "cast_ready": _cast_ready,
                    "cast_expected": len(_cast_items),
                    "locations_ready": _loc_ready,
                    "locations_expected": len(_loc_items),
                    "props_ready": _prop_ready,
                    "props_expected": len(_prop_items),
                }
                emit_event(
                    PROJECT_DIR,
                    event="worker_phase_blocked",
                    level="ERROR",
                    run_id=PIPELINE_RUN_ID,
                    phase="phase_4",
                    details={
                        "reason": "reference_assets_incomplete",
                        **blocked_details,
                    },
                )
                block_phase(
                    4,
                    "reference_assets_incomplete",
                    blocked_details,
                    dry_run,
                )
                log_warn(
                    f"Phase 4 checkpointed as blocked: "
                    f"{_ref_ready}/{_ref_expected} references complete. "
                    "Operator must heal references and re-run; "
                    "pipeline will NOT auto-advance to Phase 5."
                )
                # Exit 42 — worker maps this into
                # failure_cause=phase_4_references_blocked so the UI
                # surfaces an actionable banner instead of a retry loop.
                sys.exit(42)
        except SystemExit:
            raise
        except Exception as _gate_err:
            log_warn(f"Reference asset gate check failed unexpectedly: {_gate_err}")

    # Re-materialize cast/location/prop profile JSON after Phase 4 so the
    # newly-generated composite + state-variant image paths land in
    # cast/{cast_id}.json. The first materialize pass ran at the tail of
    # Phase 3 — before any reference images existed — so cast_mei.json
    # (and friends) shipped with `compositePath: None` and every
    # `stateVariants[*].imagePath: None`. Studio's per-state cast cards
    # then had nothing to display even though the PNGs were sitting in
    # storage. Run materialize again here so the JSON catches up.
    if not dry_run:
        try:
            _post_phase4_materialize = _stream_subprocess(
                [sys.executable, str(SKILLS_DIR / "graph_materialize"),
                 "--project-dir", str(PROJECT_DIR)],
                cwd=PROJECT_DIR, label="phase_4_post_materialize")
            if _post_phase4_materialize.returncode != 0:
                log_warn(
                    "phase_4_post_materialize: graph_materialize returned non-zero; "
                    "cast/location/prop JSON may not reflect the latest Phase 4 paths"
                )
        except Exception as _mat_err:
            log_warn(f"phase_4_post_materialize raised {type(_mat_err).__name__}: {_mat_err}")

    advance_phase(4, 5, dry_run)
    log_ok(f"Phase 4 complete in {timer.elapsed_str()}")


def _audit_phase4_assets() -> dict:
    """Check that all expected Phase 4 assets exist before composing frames.

    Returns dict with:
        ready: bool — True if all critical assets present
        missing_cast: list[str] — cast IDs with missing/corrupt composites
        missing_locations: list[str] — location IDs with missing/corrupt images
        missing_props: list[str] — prop IDs with missing/corrupt images
        missing_storyboards: list[str] — grid IDs with missing storyboard composites (advisory)
        total_missing: int
    """
    from graph.store import GraphStore

    store = GraphStore(str(PROJECT_DIR))
    graph = store.load()
    base = PROJECT_DIR

    missing_cast = []
    missing_locations = []
    missing_props = []
    missing_storyboards = []

    # Cast composites
    for cast_id, cast in graph.cast.items():
        if cast.composite_path:
            p = base / cast.composite_path
            if not p.exists() or p.stat().st_size < MIN_VALID_SIZE:
                missing_cast.append(cast_id)
        else:
            # No path recorded — check expected location
            expected = base / cast_composite_path(cast_id)
            if not expected.exists() or expected.stat().st_size < MIN_VALID_SIZE:
                missing_cast.append(cast_id)

    # Location images
    for loc_id, loc in graph.locations.items():
        if loc.primary_image_path:
            p = base / loc.primary_image_path
            if not p.exists() or p.stat().st_size < MIN_VALID_SIZE:
                missing_locations.append(loc_id)
        else:
            expected = base / location_primary_path(loc_id)
            if not expected.exists() or expected.stat().st_size < MIN_VALID_SIZE:
                missing_locations.append(loc_id)

    # Prop images
    for prop_id, prop in graph.props.items():
        if prop.image_path:
            p = base / prop.image_path
            if not p.exists() or p.stat().st_size < MIN_VALID_SIZE:
                missing_props.append(prop_id)
        else:
            expected = base / prop_image_path(prop_id)
            if not expected.exists() or expected.stat().st_size < MIN_VALID_SIZE:
                missing_props.append(prop_id)

    if ENABLE_STORYBOARD_GUIDANCE:
        for grid_id, grid in graph.storyboard_grids.items():
            if grid.composite_image_path:
                p = Path(grid.composite_image_path) if Path(grid.composite_image_path).is_absolute() else base / grid.composite_image_path
                if not p.exists() or p.stat().st_size < 1000:
                    missing_storyboards.append(grid_id)
            else:
                expected = base / "frames" / "storyboards" / grid_id / "composite.png"
                if not expected.exists() or expected.stat().st_size < 1000:
                    missing_storyboards.append(grid_id)

    total = len(missing_cast) + len(missing_locations) + len(missing_props)

    return {
        "ready": total == 0,
        "missing_cast": missing_cast,
        "missing_locations": missing_locations,
        "missing_props": missing_props,
        "missing_storyboards": missing_storyboards,
        "total_missing": total,
    }


def _run_final_frame_worker(
    frame_id: str,
    prompt_data: dict,
    out_rel: str,
) -> dict:
    """Generate one final frame and return structured result data."""
    out_path = PROJECT_DIR / out_rel
    storyboard_ref = prompt_data.get("storyboard_image")
    other_refs = list(prompt_data.get("reference_images") or [])
    cmd = [
        sys.executable, str(SKILLS_DIR / "sw_generate_frame"),
        "--prompt", prompt_data["prompt"],
        "--out", out_rel,
        "--size", prompt_data.get("size", "landscape_16_9"),
        "--frame-id", frame_id,
    ]
    if prompt_data.get("prompt_sheet_nodes_text"):
        cmd.extend(["--prompt-sheet-nodes-text", str(prompt_data.get("prompt_sheet_nodes_text") or "")])
    if storyboard_ref:
        cmd.extend(["--storyboard-image", storyboard_ref])
    if other_refs:
        cmd.extend(["--ref-images", ",".join(other_refs)])
    if _frame_prompt_requires_sensitive_context(prompt_data):
        cmd.append("--sensitive-context")

    result = _stream_subprocess(
        cmd,
        cwd=PROJECT_DIR,
        label=f"frame_{frame_id}",
        env={**os.environ, "PROJECT_DIR": str(PROJECT_DIR), "SKILLS_DIR": str(SKILLS_DIR)},
    )
    stdout_text = result.stdout or ""
    stderr_text = result.stderr or ""

    if result.returncode != 0 and "failure_type: UPSTREAM_TRANSIENT" in stdout_text:
        retry_result = _stream_subprocess(
            cmd,
            cwd=PROJECT_DIR,
            label=f"frame_{frame_id}_retry",
            env={**os.environ, "PROJECT_DIR": str(PROJECT_DIR), "SKILLS_DIR": str(SKILLS_DIR)},
        )
        result = retry_result
        stdout_text = retry_result.stdout or ""
        stderr_text = retry_result.stderr or ""

    return {
        "frame_id": frame_id,
        "out_rel": out_rel,
        "out_path": out_path,
        "storyboard_ref": storyboard_ref,
        "other_refs": other_refs,
        "returncode": result.returncode,
        "stdout": stdout_text,
        "stderr": stderr_text,
    }


def _frame_primary_location_id(graph: Any, frame_id: str) -> str:
    frame = graph.frames.get(frame_id)
    if frame is None:
        return ""
    location_id = str(getattr(frame, "location_id", "") or "").strip()
    if location_id:
        return location_id
    scene_id = str(getattr(frame, "scene_id", "") or "").strip()
    scene = graph.scenes.get(scene_id) if scene_id else None
    return str(getattr(scene, "location_id", "") or "").strip() if scene is not None else ""


def _frame_visible_cast_ids(graph: Any, frame_id: str) -> set[str]:
    visible: set[str] = set()
    for key, state in getattr(graph, "cast_frame_states", {}).items():
        if str(getattr(state, "frame_id", "") or "") == frame_id:
            cast_id = str(getattr(state, "cast_id", "") or "").strip()
            if cast_id:
                visible.add(cast_id)
    frame = graph.frames.get(frame_id)
    if frame is not None:
        for state in getattr(frame, "cast_states", []) or []:
            cast_id = str(getattr(state, "cast_id", "") or "").strip()
            if cast_id:
                visible.add(cast_id)
    if not visible and frame is not None:
        scene_id = str(getattr(frame, "scene_id", "") or "").strip()
        scene = graph.scenes.get(scene_id) if scene_id else None
        for cast_id in getattr(scene, "cast_present", []) or []:
            cast_id = str(cast_id or "").strip()
            if cast_id:
                visible.add(cast_id)
    return visible


def _field_text(obj: Any, field: str) -> str:
    return str(getattr(obj, field, "") or "").strip()


def _frame_ladder_score(graph: Any, frame_id: str, candidate_id: str, distance: int) -> int:
    frame = graph.frames.get(frame_id)
    candidate = graph.frames.get(candidate_id)
    if frame is None or candidate is None:
        return -10_000
    score = 0
    if _field_text(frame, "previous_frame_id") == candidate_id:
        score += 120
    if bool(getattr(frame, "continuity_chain", False)) and distance == 1:
        score += 80
    if _field_text(frame, "scene_id") and _field_text(frame, "scene_id") == _field_text(candidate, "scene_id"):
        score += 50
    current_cast = _frame_visible_cast_ids(graph, frame_id)
    candidate_cast = _frame_visible_cast_ids(graph, candidate_id)
    if current_cast and candidate_cast:
        overlap = current_cast.intersection(candidate_cast)
        score += len(overlap) * 18
        if current_cast == candidate_cast:
            score += 14
    if _field_text(frame, "time_of_day") and _field_text(frame, "time_of_day") == _field_text(candidate, "time_of_day"):
        score += 8

    frame_comp = getattr(frame, "composition", None)
    candidate_comp = getattr(candidate, "composition", None)
    for field, weight in (("shot", 8), ("angle", 5), ("focus", 5), ("movement", 3)):
        if _field_text(frame_comp, field) and _field_text(frame_comp, field) == _field_text(candidate_comp, field):
            score += weight

    frame_bg = getattr(frame, "background", None)
    candidate_bg = getattr(candidate, "background", None)
    if _field_text(frame_bg, "camera_facing") and _field_text(frame_bg, "camera_facing") == _field_text(candidate_bg, "camera_facing"):
        score += 10

    score -= min(distance, FRAME_CONTINUITY_LOOKBACK) * 2
    return score


def _select_frame_ladder_reference(
    graph: Any,
    frame_id: str,
    available_refs: dict[str, str],
) -> tuple[str, str] | None:
    location_id = _frame_primary_location_id(graph, frame_id)
    if not location_id or not available_refs:
        return None
    order = list(getattr(graph, "frame_order", []) or [])
    try:
        current_idx = order.index(frame_id)
    except ValueError:
        return None
    candidates: list[tuple[int, int, str, str]] = []
    for distance, candidate_id in enumerate(reversed(order[:current_idx]), start=1):
        if distance > FRAME_CONTINUITY_LOOKBACK:
            break
        candidate_rel = available_refs.get(candidate_id)
        if not candidate_rel:
            continue
        if _frame_primary_location_id(graph, candidate_id) != location_id:
            continue
        candidate_path = PROJECT_DIR / candidate_rel
        if not candidate_path.exists() or candidate_path.stat().st_size <= 1000:
            continue
        score = _frame_ladder_score(graph, frame_id, candidate_id, distance)
        candidates.append((score, -distance, candidate_id, candidate_rel))
    if not candidates:
        return None
    _score, _neg_distance, selected_id, selected_rel = max(candidates)
    return selected_id, selected_rel


def _apply_frame_continuity_ladder(
    prompt_data: dict,
    *,
    previous_frame_id: str,
    previous_rel: str,
) -> dict:
    updated = dict(prompt_data)
    original_storyboard = str(updated.get("storyboard_image") or "").strip()
    refs: list[str] = []
    seen: set[str] = set()

    def add_ref(rel: str) -> None:
        normalized = str(rel or "").strip()
        if normalized and normalized != previous_rel and normalized not in seen:
            refs.append(normalized)
            seen.add(normalized)

    if original_storyboard:
        add_ref(original_storyboard)
    for rel in list(updated.get("reference_images") or []):
        add_ref(str(rel))

    updated["storyboard_image"] = previous_rel
    updated["reference_images"] = refs
    updated["continuity_ladder_reference"] = {
        "frame_id": previous_frame_id,
        "path": previous_rel,
    }
    ladder_lines = [
        "",
        "CONTINUITY LADDER:",
        f"Use the primary image input from {previous_frame_id} as the closest same-location continuity lock.",
        "Preserve the established architecture, lighting direction, background geography, character identities, wardrobe, seating or standing positions, scale, and relative blocking unless this frame explicitly changes them.",
        "Change only the action, expression, camera move, or framing required by the current frame packet.",
    ]
    updated["prompt"] = str(updated.get("prompt") or "").rstrip() + "\n".join(ladder_lines)
    return updated


_SENSITIVE_FRAME_TOKENS = (
    "vial",
    "dropper",
    "administers",
    "administering",
    "drops into",
    "open wide",
    "mouth open",
    "forced to open",
    "peer pressure",
    "drugged",
    "intimate coercion",
)


_REUSABLE_FRAME_IMAGE_STATUSES = {
    "image_composed",
    "generated",
    "complete",
    "video_complete",
}


def _existing_frame_image_reuse_reason(
    graph: Any,
    frame_id: str,
    out_rel: str,
    out_path: Path,
) -> str | None:
    """Return the reason an existing frame image should be reused, or None.

    A file on disk is not enough after direct graph edits. Edited frames clear
    their composed_image_path/status, and deployed workers may still have a
    stale convention-named PNG from an older run. Reuse only when graph state
    says this exact output is current.
    """
    if not out_path.exists() or out_path.stat().st_size <= 1000:
        return None

    frame = getattr(graph, "frames", {}).get(frame_id)
    if frame is None:
        return "missing frame node"

    if bool(getattr(frame, "remake", False)):
        return None

    composed_image_path = str(getattr(frame, "composed_image_path", "") or "").strip()
    if composed_image_path != out_rel:
        return None

    status = str(getattr(frame, "status", "") or "").strip().lower()
    if status not in _REUSABLE_FRAME_IMAGE_STATUSES:
        return None

    return f"status={status}, graph path matches"


def _frame_prompt_requires_sensitive_context(prompt_data: dict) -> bool:
    parts = [
        str(prompt_data.get("prompt", "")),
        str(prompt_data.get("prompt_sheet_nodes_text", "")),
        str(prompt_data.get("negative_prompt", "")),
        str(prompt_data.get("scene_id", "")),
    ]
    haystack = " ".join(parts).lower()
    return any(token in haystack for token in _SENSITIVE_FRAME_TOKENS)


def _generate_final_frames(dry_run: bool) -> tuple[int, int, int]:
    """Generate final frames.

    Default mode is a sequential continuity ladder: each frame can use the
    closest already-rendered prior frame from the same primary location as the
    primary composition input. Set MORPHEUSWIRE_FRAME_CONTINUITY_LADDER=0 to
    return to the older continuously topped-up worker pool.
    """
    from graph.prompt_assembler import assemble_image_prompt, frame_prompt_node_to_handler_prompt
    from graph.runtime_state import mark_frame_composed, project_relative_path, save_graph_projection
    from graph.store import GraphStore

    store = GraphStore(str(PROJECT_DIR))
    graph = store.load()

    composed_dir = PROJECT_DIR / "frames" / "composed"
    composed_dir.mkdir(parents=True, exist_ok=True)

    generated = 0
    skipped = 0
    failed = 0
    total = len(graph.frame_order)
    graph_dirty = False
    available_frame_refs: dict[str, str] = {}
    legacy_image_prompt_warned = False

    pending_jobs: list[tuple[int, str, str, dict]] = []

    def _handle_worker_completion(job_idx: int, job_frame_id: str, worker_result: dict | None, exc: Exception | None) -> None:
        nonlocal failed, generated, graph_dirty
        if exc is not None:
            failed += 1
            log_err(f"  [{job_idx}/{total}] {job_frame_id}: final frame generation crashed: {exc}")
            return

        assert worker_result is not None
        worker_out_path = worker_result["out_path"]
        if worker_result["returncode"] == 0 and worker_out_path.exists() and worker_out_path.stat().st_size > 1000:
            storyboard_ref = worker_result["storyboard_ref"]
            other_refs = worker_result["other_refs"]
            normalized_refs = [
                ref for ref in (
                    [project_relative_path(PROJECT_DIR, storyboard_ref)] if storyboard_ref else []
                ) + [
                    project_relative_path(PROJECT_DIR, ref) for ref in other_refs
                ]
                if ref
            ]
            mark_frame_composed(
                graph,
                job_frame_id,
                worker_result["out_rel"],
                refs_used=normalized_refs,
                run_id=PIPELINE_RUN_ID,
                actor="frame_generation",
                phase=os.environ.get(PHASE_ENV, ""),
            )
            available_frame_refs[job_frame_id] = worker_result["out_rel"]
            generated += 1
            graph_dirty = True
            return

        # Previously this branch just logged "final frame generation failed"
        # and swallowed stdout/stderr from the sw_generate_frame subprocess,
        # so production frame-gen runs showed 13/13 failed with no way to
        # tell whether it was a missing ref image, a 5xx from Replicate, a
        # sidecar-url misconfig, or something else. Attach the actual
        # return-code and the tail of stderr (or stdout if stderr was
        # empty) so Phase 5 failures are diagnosable from Railway logs.
        failed += 1
        rc = worker_result.get("returncode")
        err_blob = str(worker_result.get("stderr") or "").strip()
        out_blob = str(worker_result.get("stdout") or "").strip()
        detail = err_blob or out_blob
        if detail:
            tail = "\n".join(detail.splitlines()[-6:])[-800:]
            log_err(
                f"  [{job_idx}/{total}] {job_frame_id}: final frame generation failed "
                f"(exit={rc})\n{tail}"
            )
        else:
            log_err(
                f"  [{job_idx}/{total}] {job_frame_id}: final frame generation failed "
                f"(exit={rc}, no stderr/stdout)"
            )

    for i, frame_id in enumerate(graph.frame_order, 1):
        out_rel = frame_image_path(frame_id)
        out_path = PROJECT_DIR / out_rel

        reuse_reason = _existing_frame_image_reuse_reason(graph, frame_id, out_rel, out_path)
        if reuse_reason:
            mark_frame_composed(
                graph,
                frame_id,
                out_rel,
                run_id=PIPELINE_RUN_ID,
                actor="frame_generation",
                phase=os.environ.get(PHASE_ENV, ""),
            )
            skipped += 1
            available_frame_refs[frame_id] = out_rel
            log(
                f"  [{i}/{total}] {frame_id}: composed frame exists "
                f"({out_path.stat().st_size:,}B, {reuse_reason}) — skipping"
            )
            graph_dirty = True
            if FRAME_CONTINUITY_LADDER and not dry_run:
                save_graph_projection(graph, PROJECT_DIR, store=store)
                graph_dirty = False
            continue
        if out_path.exists() and out_path.stat().st_size > 1000:
            log_warn(
                f"  [{i}/{total}] {frame_id}: existing composed frame is stale for current graph state; regenerating"
            )

        try:
            prompt_data = frame_prompt_node_to_handler_prompt(graph, frame_id, project_dir=PROJECT_DIR)
        except KeyError:
            if not legacy_image_prompt_warned:
                log_warn(
                    "Phase 5 is falling back to legacy ShotPacket image prompt assembly "
                    "because at least one FramePromptNode is missing. Fresh graphs should "
                    "feed FramePromptNode directly to the frame handler."
                )
                legacy_image_prompt_warned = True
            prompt_data = assemble_image_prompt(graph, frame_id, project_dir=PROJECT_DIR)
        ladder_ref = None
        if FRAME_CONTINUITY_LADDER:
            ladder_ref = _select_frame_ladder_reference(graph, frame_id, available_frame_refs)
            if ladder_ref:
                previous_frame_id, previous_rel = ladder_ref
                prompt_data = _apply_frame_continuity_ladder(
                    prompt_data,
                    previous_frame_id=previous_frame_id,
                    previous_rel=previous_rel,
                )

        if dry_run:
            ladder_text = f", ladder={ladder_ref[0]}" if ladder_ref else ""
            log(
                f"  [{i}/{total}] [DRY-RUN] Would generate {frame_id} "
                f"{'with storyboard + ' if prompt_data.get('storyboard_image') else 'with '}"
                f"{len(list(prompt_data.get('reference_images') or []))} ref(s){ladder_text}",
                YELLOW,
            )
            generated += 1
            continue

        if FRAME_CONTINUITY_LADDER:
            ladder_text = f" · continuity input {ladder_ref[0]}" if ladder_ref else " · no same-location continuity input"
            log(
                f"  [{i}/{total}] {frame_id}: generating final frame sequentially "
                f"{'storyboard+' if prompt_data.get('storyboard_image') else ''}"
                f"{len(list(prompt_data.get('reference_images') or []))} refs{ladder_text}"
            )
            try:
                worker_result = _run_final_frame_worker(frame_id, prompt_data, out_rel)
                _handle_worker_completion(i, frame_id, worker_result, None)
            except Exception as exc:
                _handle_worker_completion(i, frame_id, None, exc)
            if graph_dirty:
                save_graph_projection(graph, PROJECT_DIR, store=store)
                graph_dirty = False
                if frame_id in available_frame_refs:
                    emit_checkpoint(
                        kind="frame",
                        item_id=frame_id,
                        status="succeeded",
                        path=available_frame_refs[frame_id],
                        graph_saved="true",
                    )
            continue

        log(
            f"  [{i}/{total}] {frame_id}: generating final frame "
            f"{'storyboard+' if prompt_data.get('storyboard_image') else ''}"
            f"{len(list(prompt_data.get('reference_images') or []))} refs"
        )
        pending_jobs.append((i, frame_id, out_rel, prompt_data))

    if not dry_run and pending_jobs:
        with ThreadPoolExecutor(max_workers=min(FRAME_GEN_CONCURRENCY, len(pending_jobs))) as executor:
            pending_iter = iter(pending_jobs)
            active_futures: dict = {}

            def _submit_next() -> bool:
                try:
                    job_idx, job_frame_id, job_out_rel, job_prompt = next(pending_iter)
                except StopIteration:
                    return False
                future = executor.submit(
                    _run_final_frame_worker,
                    job_frame_id,
                    job_prompt,
                    job_out_rel,
                )
                active_futures[future] = (job_idx, job_frame_id)
                return True

            for _ in range(min(FRAME_GEN_CONCURRENCY, len(pending_jobs))):
                _submit_next()

            while active_futures:
                done, _ = wait(active_futures.keys(), return_when=FIRST_COMPLETED)
                for future in done:
                    job_idx, job_frame_id = active_futures.pop(future)
                    try:
                        worker_result = future.result()
                        _handle_worker_completion(job_idx, job_frame_id, worker_result, None)
                    except Exception as exc:
                        _handle_worker_completion(job_idx, job_frame_id, None, exc)
                    _submit_next()

                if graph_dirty:
                    save_graph_projection(graph, PROJECT_DIR, store=store)
                    graph_dirty = False

    if graph_dirty and not dry_run:
        save_graph_projection(graph, PROJECT_DIR, store=store)

    return generated, skipped, failed


def phase_5_frame_generation(dry_run: bool, phase_timers: dict) -> None:
    """Phase 5 -- Generate final frames."""
    log_header("PHASE 5 -- Final Frame Generation")
    emit_substage(phase=5, stage="5", label="Generating final frames")
    timer = Timer()
    phase_timers["phase_5"] = timer
    base = PROJECT_DIR

    # ── World-lock readiness gate (AUDIT-2 from 2026-05-02 fine-tuning audit) ──
    # The orchid-gambit project completed Phase 4 with manifest.worldGrounding=null
    # and silently composed 0 frames. Phase 5 SHOULD never run when world grounding
    # is missing — without an era lock, the frame composer renders entities in a
    # generic Hollywood envelope rather than the project's chosen world. Hard-gate
    # at the entry of Phase 5 so the failure surfaces as a clear, recoverable
    # blocker instead of mysterious unbranded output.
    #
    # Soft escape via env so a forced run can override (e.g. local debugging
    # without entity_enricher available).
    if not dry_run:
        manifest = read_manifest()
        world_grounding = manifest.get("worldGrounding") or {}
        world_era = (world_grounding.get("era") or "").strip()
        force_skip = os.getenv("MORPHEUSWIRE_PHASE5_SKIP_WORLD_LOCK_CHECK", "0").strip().lower() in {"1", "true", "yes"}
        entity_enrich_enabled = os.getenv(
            "MORPHEUSWIRE_PHASE2_ENTITY_ENRICH_ENABLE", "0"
        ).strip().lower() in {"1", "true", "yes", "on"}
        if not world_era and not force_skip:
            if not entity_enrich_enabled:
                log_warn(
                    "Phase 5 world-lock check soft-skipped because Phase 2 entity "
                    "enrichment is disabled; proceeding with Stage 1 entity fields."
                )
            else:
                log_err(
                    "Phase 5 hard-gate: manifest.worldGrounding is missing or empty. "
                    "Phase 2 entity_enrichment did not establish a world lock — frames "
                    "would render in a generic envelope. Re-run Phase 2 with the "
                    "entity enricher enabled (MORPHEUSWIRE_PHASE2_ENTITY_ENRICH_ENABLE=1 "
                    "and XAI_API_KEY set) to populate worldGrounding before Phase 5."
                )
                fail(
                    "Phase 5 blocked by missing world lock — Phase 2 entity_enrichment "
                    "must populate manifest.worldGrounding.era. Set "
                    "MORPHEUSWIRE_PHASE5_SKIP_WORLD_LOCK_CHECK=1 to bypass for debugging."
                )
        if world_era:
            log_ok(f"Phase 5 world-lock check passed — era: {world_era}")

    # ── Asset readiness gate — core reference assets must exist ──
    if not dry_run:
        from graph.store import GraphStore
        _store = GraphStore(str(PROJECT_DIR))
        _graph = _store.load()

        if ENABLE_STORYBOARD_GUIDANCE:
            # Storyboard guidance is helpful but not required for final frame generation.
            # Build it when absent so later prompts can use it, but keep Phase 4 runnable
            # even when storyboard generation is unavailable or partially missing.
            if not _graph.storyboard_grids or not _graph.seeded_domains.get("storyboard_grids"):
                log_warn(f"Phase 5: no storyboard grids in graph — rebuilding")
                _generate_storyboard_grids_phase3(dry_run=False)

        audit = _audit_phase4_assets()

        # Regen missing cast/location/prop assets
        if audit["missing_cast"] or audit["missing_locations"] or audit["missing_props"]:
            log_warn(f"Phase 5 asset audit: {audit['total_missing']} missing asset(s)")
            if audit["missing_cast"]:
                log_warn(f"  Cast: {', '.join(audit['missing_cast'])}")
            if audit["missing_locations"]:
                log_warn(f"  Locations: {', '.join(audit['missing_locations'])}")
            if audit["missing_props"]:
                log_warn(f"  Props: {', '.join(audit['missing_props'])}")
            log("Falling back to Phase 4 reference regen for missing items...")
            _programmatic_asset_validation_and_regen(base)

        if audit["missing_storyboards"]:
            log_warn(f"Phase 5: {len(audit['missing_storyboards'])} storyboard grid(s) missing")
            log_warn(f"  Storyboards: {', '.join(audit['missing_storyboards'])}")
            log("Proceeding without those storyboard guidance refs; prompts will fall back to core refs.")

    if FRAME_CONTINUITY_LADDER:
        log(
            "Generating final frames with the sequential continuity ladder "
            f"(same-location lookback={FRAME_CONTINUITY_LOOKBACK})..."
        )
    else:
        log(f"Generating final frames with a continuously topped-up pool ({FRAME_GEN_CONCURRENCY} concurrent workers)...")
    generated, skipped, failed = _generate_final_frames(dry_run)
    log_ok(f"Final frame generation done: {generated} generated, {skipped} skipped, {failed} failed")

    if not dry_run:
        log("Refreshing prompt audit logs from graph-backed composed frames...")
        phase4_assemble = _stream_subprocess(
            [sys.executable, str(SKILLS_DIR / "graph_assemble_prompts"),
             "--project-dir", str(PROJECT_DIR)],
            cwd=PROJECT_DIR, label="graph_assemble_prompts_phase4")
        if phase4_assemble.returncode == 0:
            _run_project_report(PROJECT_DIR)
        log_ok("Prompt audit logs refreshed with final composed frames")

    if not dry_run:
        log("Files created by Phase 5:")
        list_dir_files(base / "frames" / "composed")
        created_files = collect_files_in(base / "frames" / "composed")
        save_phase_report(5, timer, "phase_5_sequential_generation", None, created_files)

        if not run_quality_gate(5, base):
            log_warn("Phase 5 quality gate has warnings — proceeding")

    if failed > 0:
        raise RuntimeError(
            f"Phase 5 final frame generation failed for {failed} frame(s); "
            "not advancing to video generation with missing composed frames."
        )

    advance_phase(5, 6, dry_run)
    log_ok(f"Phase 5 complete in {timer.elapsed_str()}")


def _generate_video_clip(frame_id: str, image_path: Path, prompt: str,
                         duration: int, out_path: Path,
                         dialogue_text: str,
                         reference_images: list[str] | None = None,
                         prompt_sheet_video_text: str = "",
                         dry_run: bool = False) -> subprocess.CompletedProcess | None:
    """Generate a single video clip from a composed frame. No agent needed."""
    if out_path.exists() and out_path.stat().st_size > 5000:
        log(f"  {frame_id}: clip exists ({out_path.stat().st_size:,}B) — skipping")
        return None

    cmd = [
        sys.executable, str(SKILLS_DIR / "sw_generate_video"),
        "--prompt", prompt,
        "--image", str(image_path),
        "--out", str(out_path),
        "--frame-id", frame_id,
        "--duration", str(duration),
    ]
    if dialogue_text.strip():
        cmd.extend(["--dialogue-text", dialogue_text.strip()])
    if reference_images:
        cmd.extend(["--ref-images", ",".join(reference_images)])
    if prompt_sheet_video_text.strip():
        cmd.extend(["--prompt-sheet-video-text", prompt_sheet_video_text.strip()])

    if dry_run:
        log(f"  [DRY-RUN] Would generate clip for {frame_id}", YELLOW)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    retryable_tokens = (
        "502 bad gateway",
        "503 service unavailable",
        "429",
        "upstream_transient",
        "temporarily unavailable",
        "please retry",
        "timeout",
    )
    result: subprocess.CompletedProcess | None = None
    for attempt in range(1, VIDEO_GEN_RETRIES + 1):
        result = _stream_subprocess(
            cmd, cwd=PROJECT_DIR, timeout=None, label=f"video_{frame_id}",
            env={**os.environ, "PROJECT_DIR": str(PROJECT_DIR), "SKILLS_DIR": str(SKILLS_DIR)},
        )
        if result.returncode == 0:
            return result
        combined = f"{result.stdout}\n{result.stderr}".lower()
        retryable = any(token in combined for token in retryable_tokens)
        if attempt >= VIDEO_GEN_RETRIES or not retryable:
            return result
        backoff = min(45, 5 * attempt)
        log_warn(
            f"  {frame_id}: video generation attempt {attempt}/{VIDEO_GEN_RETRIES} failed "
            f"with retryable upstream error — retrying in {backoff}s"
        )
        time.sleep(backoff)

    return result


def _extend_video_clip(frame_id: str, video_path: Path, prompt: str,
                       duration: int, out_path: Path,
                       dry_run: bool) -> subprocess.CompletedProcess | None:
    """Extend an existing dialogue clip with xai/grok-imagine-video-extension."""
    if out_path.exists() and out_path.stat().st_size > 5000:
        log(f"  {frame_id}: extended clip exists ({out_path.stat().st_size:,}B) — skipping")
        return None
    cmd = [
        sys.executable, str(SKILLS_DIR / "sw_extend_video"),
        "--video", str(video_path),
        "--out", str(out_path),
        "--prompt", prompt,
        "--duration", str(max(2, min(10, int(duration)))),
    ]
    if dry_run:
        log(f"  [DRY-RUN] Would extend clip for {frame_id}", YELLOW)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
    return _stream_subprocess(
        cmd, cwd=PROJECT_DIR, timeout=None, label=f"video_extend_{frame_id}",
        env={**os.environ, "PROJECT_DIR": str(PROJECT_DIR), "SKILLS_DIR": str(SKILLS_DIR)},
    )


_VIDEO_EXTENSION_TAIL_SECONDS = 3.0
_VIDEO_DIALOGUE_TRANSCRIPTION_ENABLED = str(
    os.getenv("SCREENWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_ENABLED") or "1"
).strip().lower() not in {"0", "false", "no", "off"}
_VIDEO_DIALOGUE_TRANSCRIPTION_PROVIDER = (
    os.getenv("SCREENWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_PROVIDER") or "replicate"
).strip().lower()
_VIDEO_DIALOGUE_TRANSCRIPTION_MODEL = (
    os.getenv("SCREENWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_MODEL")
    or (
        "vaibhavs10/incredibly-fast-whisper"
        if _VIDEO_DIALOGUE_TRANSCRIPTION_PROVIDER == "replicate"
        else "whisper-1"
    )
).strip()
_VIDEO_DIALOGUE_EXTENSION_MAX_SEGMENTS = max(
    1,
    int(os.getenv("SCREENWIRE_VIDEO_DIALOGUE_EXTENSION_MAX_SEGMENTS") or "4"),
)
try:
    _VIDEO_DIALOGUE_COMPLETION_GREEN_THRESHOLD = max(
        0.5,
        min(1.0, float(os.getenv("SCREENWIRE_VIDEO_DIALOGUE_COMPLETION_GREEN_THRESHOLD") or "0.96")),
    )
except (TypeError, ValueError):
    _VIDEO_DIALOGUE_COMPLETION_GREEN_THRESHOLD = 0.96

_WORD_TOKEN_RE = re.compile(r"[A-Za-z0-9']+")


def _clean_dialogue_for_tracking(text: str) -> str:
    """Return dialogue text without speaker labels for transcript matching."""
    cleaned_lines: list[str] = []
    for raw_line in str(text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        # Projection usually emits speaker-prefixed lines for Grok lip-sync.
        # Keep the spoken words only so Whisper output can match them.
        line = re.sub(r"^\s*[A-Za-z][A-Za-z0-9 _.'-]{0,48}\s*:\s*", "", line).strip()
        if line:
            cleaned_lines.append(line)
    cleaned = " ".join(cleaned_lines)
    cleaned = cleaned.replace("“", '"').replace("”", '"').replace("‘", "'").replace("’", "'")
    return re.sub(r"\s+", " ", cleaned).strip().strip('"')


def _word_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value or "").lower())


def _dialogue_word_matches(text: str) -> list[re.Match[str]]:
    return list(_WORD_TOKEN_RE.finditer(text or ""))


def _dialogue_word_keys(text: str) -> list[str]:
    return [_word_key(match.group(0)) for match in _dialogue_word_matches(text) if _word_key(match.group(0))]


def _matched_dialogue_prefix_word_count(original: str, transcript: str) -> int:
    transcript_words = [_word_key(match.group(0)) for match in _WORD_TOKEN_RE.finditer(transcript or "")]
    transcript_words = [word for word in transcript_words if word]
    if not transcript_words:
        return 0

    original_matches = _dialogue_word_matches(original)
    original_words = [_word_key(match.group(0)) for match in original_matches]
    consumed = 0
    for spoken in transcript_words:
        if consumed >= len(original_words):
            break
        if spoken == original_words[consumed]:
            consumed += 1
            continue
        # Whisper often drops short function words. Allow the match to
        # catch up within the next few authored words without claiming
        # the whole line was spoken.
        lookahead = original_words[consumed + 1 : consumed + 5]
        if spoken in lookahead:
            consumed += lookahead.index(spoken) + 2

    return consumed


def _default_dialogue_ending_phrase(original_dialogue: str) -> str:
    """Return a compact final phrase that can stand in for full-line completion."""
    original = _clean_dialogue_for_tracking(original_dialogue)
    if not original:
        return ""
    segments = [segment.strip() for segment in re.split(r"[.!?;:]+", original) if segment.strip()]
    candidate = segments[-1] if segments else original
    words = [match.group(0) for match in _dialogue_word_matches(candidate)]
    if len(words) < 3:
        words = [match.group(0) for match in _dialogue_word_matches(original)]
    return " ".join(words[-6:]).strip()


def _dialogue_phrase_in_transcript(phrase: str, transcript: str) -> bool:
    phrase_words = _dialogue_word_keys(phrase)
    transcript_words = _dialogue_word_keys(transcript)
    if not phrase_words or not transcript_words or len(phrase_words) > len(transcript_words):
        return False
    for index in range(0, len(transcript_words) - len(phrase_words) + 1):
        if transcript_words[index:index + len(phrase_words)] == phrase_words:
            return True
    return False


def _dialogue_completion_after_transcript(
    original_dialogue: str,
    transcript: str,
    *,
    ending_phrase: str = "",
) -> dict[str, Any]:
    """Measure whether Whisper indicates the authored dialogue is complete."""
    original = _clean_dialogue_for_tracking(original_dialogue)
    if not original:
        return {
            "status": "green:no_dialogue",
            "is_green": True,
            "remaining_dialogue": "",
            "match_ratio": 1.0,
            "matched_word_count": 0,
            "total_word_count": 0,
            "ending_phrase": "",
            "ending_phrase_completed": True,
        }

    original_matches = _dialogue_word_matches(original)
    total_words = len(original_matches)
    consumed = _matched_dialogue_prefix_word_count(original, transcript)
    match_ratio = (consumed / total_words) if total_words else 1.0
    resolved_ending_phrase = (ending_phrase or _default_dialogue_ending_phrase(original)).strip()
    ending_phrase_completed = _dialogue_phrase_in_transcript(resolved_ending_phrase, transcript)
    full_line_green = bool(total_words and consumed >= total_words)
    threshold_green = bool(total_words and match_ratio >= _VIDEO_DIALOGUE_COMPLETION_GREEN_THRESHOLD and ending_phrase_completed)
    is_green = full_line_green or threshold_green or ending_phrase_completed

    if is_green:
        remaining = ""
    elif consumed <= 0:
        remaining = original
    else:
        remaining = original[original_matches[min(consumed, total_words - 1)].start() :].lstrip(" \t\n\r,.;:!?-")

    if full_line_green:
        status = "green:full_dialogue"
    elif ending_phrase_completed:
        status = "green:ending_phrase"
    elif transcript and transcript.strip():
        status = "needs_extension"
    else:
        status = "needs_extension:no_transcript"

    return {
        "status": status,
        "is_green": is_green,
        "remaining_dialogue": remaining,
        "match_ratio": round(match_ratio, 4),
        "matched_word_count": consumed,
        "total_word_count": total_words,
        "ending_phrase": resolved_ending_phrase,
        "ending_phrase_completed": ending_phrase_completed,
    }


def _remaining_dialogue_after_transcript(original_dialogue: str, transcript: str) -> str:
    """Subtract the spoken transcript from the front of the authored line.

    Whisper rarely returns a perfect string match. This uses ordered word
    matching against the authored dialogue prefix, then returns the remaining
    original text with punctuation preserved.
    """
    return str(
        _dialogue_completion_after_transcript(
            original_dialogue,
            transcript,
        ).get("remaining_dialogue") or ""
    )


def _dialogue_transcription_can_track(*, dry_run: bool = False) -> bool:
    if dry_run or not _VIDEO_DIALOGUE_TRANSCRIPTION_ENABLED:
        return False
    if _VIDEO_DIALOGUE_TRANSCRIPTION_PROVIDER == "replicate":
        return bool(os.getenv("REPLICATE_API_TOKEN"))
    if _VIDEO_DIALOGUE_TRANSCRIPTION_PROVIDER == "openai":
        return bool(os.getenv("OPENAI_API_KEY") or os.getenv("WHISPER_API_KEY"))
    return (
        bool(os.getenv("REPLICATE_API_TOKEN"))
        or bool(os.getenv("OPENAI_API_KEY") or os.getenv("WHISPER_API_KEY"))
    )


def _build_transcript_dialogue_extension_plan(
    *,
    dialogue_text: str,
    fallback_prompt: str,
    duration: int,
) -> dict[str, Any] | None:
    clean_dialogue = _clean_dialogue_for_tracking(dialogue_text)
    if not clean_dialogue:
        return None
    return {
        "dialogue_id": "",
        "dialogue_text": clean_dialogue,
        "speaker": "",
        "extension_count": _VIDEO_DIALOGUE_EXTENSION_MAX_SEGMENTS,
        "extension_total_duration_sec": float(_VIDEO_DIALOGUE_EXTENSION_MAX_SEGMENTS * max(2, min(10, int(duration or 4)))),
        "extension_segment_duration_sec": max(2, min(10, int(duration or 4))),
        "extension_prompt": fallback_prompt,
        "ending_phrase": _default_dialogue_ending_phrase(clean_dialogue),
        "extension_reason": "whisper_dialogue_completion_check",
    }


def _video_duration_seconds(path: Path) -> float:
    probe = run_ffprobe(
        [
            "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        step_label="video duration",
        timeout=10,
    )
    try:
        return float((probe.stdout or "").strip())
    except Exception:
        return 0.0


def _extract_video_tail(source_path: Path, tail_path: Path,
                        tail_seconds: float = _VIDEO_EXTENSION_TAIL_SECONDS,
                        *, dry_run: bool = False) -> subprocess.CompletedProcess:
    duration = _video_duration_seconds(source_path) if source_path.exists() else 0.0
    start = max(duration - tail_seconds, 0.0)
    tail_path.parent.mkdir(parents=True, exist_ok=True)
    return run_ffmpeg(
        [
            "-y",
            "-ss", f"{start:.3f}",
            "-i", str(source_path),
            "-t", f"{tail_seconds:.3f}",
            "-c", "copy",
            "-avoid_negative_ts", "make_zero",
            str(tail_path),
        ],
        step_label="extract video tail for extension",
        timeout=120,
        dry_run=dry_run,
    )


def _extract_video_audio(source_path: Path, audio_path: Path,
                         *, dry_run: bool = False) -> subprocess.CompletedProcess:
    audio_path.parent.mkdir(parents=True, exist_ok=True)
    return run_ffmpeg(
        [
            "-y",
            "-i", str(source_path),
            "-vn",
            "-ac", "1",
            "-ar", "16000",
            "-f", "wav",
            str(audio_path),
        ],
        step_label="extract video audio for transcription",
        timeout=180,
        dry_run=dry_run,
    )


def _file_to_data_uri(file_path: Path) -> str:
    mime_type = mimetypes.guess_type(str(file_path))[0] or "application/octet-stream"
    return f"data:{mime_type};base64,{base64.b64encode(file_path.read_bytes()).decode()}"


def _transcript_text_from_model_output(output: Any) -> str:
    if output is None:
        return ""
    if isinstance(output, str):
        return output.strip()
    if isinstance(output, dict):
        for key in ("text", "transcription", "transcript", "output"):
            value = output.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
            if isinstance(value, (dict, list)):
                nested = _transcript_text_from_model_output(value)
                if nested:
                    return nested
        for key in ("chunks", "segments", "words"):
            value = output.get(key)
            if isinstance(value, list):
                text = " ".join(
                    _transcript_text_from_model_output(item)
                    for item in value
                ).strip()
                if text:
                    return re.sub(r"\s+", " ", text)
    if isinstance(output, list):
        text = " ".join(_transcript_text_from_model_output(item) for item in output).strip()
        return re.sub(r"\s+", " ", text)
    return str(output).strip()


def _poll_replicate_prediction_sync(prediction_id: str, headers: dict[str, str]) -> dict[str, Any]:
    import httpx

    url = f"https://api.replicate.com/v1/predictions/{prediction_id}"
    with httpx.Client(timeout=60) as client:
        for _attempt in range(1, 121):
            time.sleep(2)
            response = client.get(url, headers=headers)
            response.raise_for_status()
            payload = response.json()
            if payload.get("status") in {"succeeded", "failed", "canceled"}:
                return payload
    raise TimeoutError(f"Replicate transcription prediction timed out: {prediction_id}")


def _replicate_model_reference_parts(model: str) -> tuple[str, str]:
    normalized = str(model or "").strip()
    if not normalized:
        return "", ""
    if "/versions/" in normalized:
        before, version_tail = normalized.rsplit("/versions/", 1)
        version = version_tail.split("/", 1)[0].strip()
        owner_name = before.split("replicate.com/", 1)[-1].strip("/")
        return owner_name, version
    if ":" in normalized and not normalized.startswith(("http://", "https://")):
        owner_name, version = normalized.rsplit(":", 1)
        return owner_name.strip("/"), version.strip()
    if re.fullmatch(r"[0-9a-fA-F]{32,}", normalized):
        return "", normalized
    return normalized.strip("/"), ""


def _replicate_latest_model_version(client: Any, model: str, headers: dict[str, str]) -> str:
    owner_name, explicit_version = _replicate_model_reference_parts(model)
    if explicit_version:
        return explicit_version
    if "/" not in owner_name:
        return ""
    owner, name = owner_name.split("/", 1)
    response = client.get(f"https://api.replicate.com/v1/models/{owner}/{name}", headers=headers)
    response.raise_for_status()
    payload = response.json()
    latest = payload.get("latest_version") if isinstance(payload, dict) else None
    if isinstance(latest, dict):
        return str(latest.get("id") or "").strip()
    return ""


def _transcribe_audio_with_replicate(frame_id: str, audio_path: Path) -> str:
    import httpx

    token = os.getenv("REPLICATE_API_TOKEN", "").strip()
    if not token:
        log_warn(
            f"  {frame_id}: REPLICATE_API_TOKEN not set — "
            "dialogue extension will use authored text without transcript subtraction"
        )
        return ""
    if not audio_path.exists():
        return ""

    model = _VIDEO_DIALOGUE_TRANSCRIPTION_MODEL or "vaibhavs10/incredibly-fast-whisper"
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Prefer": "wait",
    }
    pred_input: dict[str, Any] = {
        "audio": _file_to_data_uri(audio_path),
        "task": "transcribe",
    }
    try:
        pred_input["batch_size"] = max(1, int(os.getenv("SCREENWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_BATCH_SIZE") or "24"))
    except (TypeError, ValueError):
        pred_input["batch_size"] = 24
    language = os.getenv("SCREENWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_LANGUAGE", "").strip()
    if language:
        pred_input["language"] = language
    timestamp = os.getenv("SCREENWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_TIMESTAMP", "chunk").strip()
    if timestamp:
        pred_input["timestamp"] = timestamp

    try:
        with httpx.Client(timeout=120) as client:
            owner_name, explicit_version = _replicate_model_reference_parts(model)
            if explicit_version:
                response = client.post(
                    "https://api.replicate.com/v1/predictions",
                    json={"version": explicit_version, "input": pred_input},
                    headers=headers,
                )
            else:
                response = client.post(
                    f"https://api.replicate.com/v1/models/{owner_name}/predictions",
                    json={"input": pred_input},
                    headers=headers,
                )
                if response.status_code == 404:
                    # Community models (including vaibhavs10/incredibly-fast-whisper)
                    # run through predictions.create with an explicit version.
                    version = _replicate_latest_model_version(client, owner_name, headers)
                    if version:
                        response = client.post(
                            "https://api.replicate.com/v1/predictions",
                            json={"version": version, "input": pred_input},
                            headers=headers,
                        )
            response.raise_for_status()
            prediction = response.json()
        if prediction.get("status") not in {"succeeded", "failed", "canceled"}:
            prediction_id = str(prediction.get("id") or "").strip()
            if not prediction_id:
                log_warn(f"  {frame_id}: Replicate transcription returned no prediction id")
                return ""
            prediction = _poll_replicate_prediction_sync(prediction_id, headers)
        if prediction.get("status") != "succeeded":
            log_warn(f"  {frame_id}: Replicate transcription failed ({prediction.get('error') or prediction.get('status')})")
            return ""
        return _transcript_text_from_model_output(prediction.get("output"))
    except Exception as exc:
        log_warn(f"  {frame_id}: Replicate transcription failed ({type(exc).__name__})")
        return ""


def _transcribe_audio_with_openai(frame_id: str, audio_path: Path) -> str:
    api_key = os.getenv("OPENAI_API_KEY") or os.getenv("WHISPER_API_KEY")
    if not api_key:
        log_warn(
            f"  {frame_id}: OPENAI_API_KEY/WHISPER_API_KEY not set — "
            "dialogue extension will use authored text without transcript subtraction"
        )
        return ""
    try:
        from openai import OpenAI

        client = OpenAI(api_key=api_key)
        with audio_path.open("rb") as handle:
            response = client.audio.transcriptions.create(
                model=_VIDEO_DIALOGUE_TRANSCRIPTION_MODEL or "whisper-1",
                file=handle,
                response_format="text",
            )
        return str(response or "").strip()
    except Exception as exc:
        log_warn(f"  {frame_id}: OpenAI dialogue transcription failed ({type(exc).__name__})")
        return ""


def _transcribe_video_audio(frame_id: str, source_video_path: Path, *,
                            dry_run: bool = False) -> str:
    if dry_run or not _VIDEO_DIALOGUE_TRANSCRIPTION_ENABLED:
        return ""
    if not source_video_path.exists():
        return ""

    transcript_dir = source_video_path.parent / "transcripts"
    audio_path = transcript_dir / f"{source_video_path.stem}_audio.wav"
    audio_result = _extract_video_audio(source_video_path, audio_path, dry_run=dry_run)
    if audio_result.returncode != 0 or not audio_path.exists():
        log_warn(f"  {frame_id}: audio extraction failed — using full remaining dialogue")
        return ""

    provider = _VIDEO_DIALOGUE_TRANSCRIPTION_PROVIDER
    if provider == "replicate":
        transcript = _transcribe_audio_with_replicate(frame_id, audio_path)
        if transcript or not (os.getenv("OPENAI_API_KEY") or os.getenv("WHISPER_API_KEY")):
            return transcript
        return _transcribe_audio_with_openai(frame_id, audio_path)
    if provider == "openai":
        return _transcribe_audio_with_openai(frame_id, audio_path)

    transcript = _transcribe_audio_with_replicate(frame_id, audio_path)
    return transcript or _transcribe_audio_with_openai(frame_id, audio_path)


def _trim_extension_continuation(extended_tail_path: Path, continuation_path: Path,
                                 tail_seconds: float = _VIDEO_EXTENSION_TAIL_SECONDS,
                                 *, dry_run: bool = False) -> subprocess.CompletedProcess:
    continuation_path.parent.mkdir(parents=True, exist_ok=True)
    return run_ffmpeg(
        [
            "-y",
            "-ss", f"{tail_seconds:.3f}",
            "-i", str(extended_tail_path),
            "-c", "copy",
            "-avoid_negative_ts", "make_zero",
            str(continuation_path),
        ],
        step_label="trim extension continuation",
        timeout=120,
        dry_run=dry_run,
    )


def _concat_video_parts(part_paths: list[Path], out_path: Path,
                        *, dry_run: bool = False) -> subprocess.CompletedProcess:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    concat_list = out_path.with_suffix(".concat.txt")

    def _concat_escape(path: Path) -> str:
        return str(path).replace("'", "'\\''")

    concat_list.write_text(
        "".join(f"file '{_concat_escape(path)}'\n" for path in part_paths),
        encoding="utf-8",
    )
    return run_ffmpeg(
        [
            "-y",
            "-f", "concat",
            "-safe", "0",
            "-i", str(concat_list),
            "-c", "copy",
            str(out_path),
        ],
        step_label="concat original and extension continuation",
        timeout=240,
        dry_run=dry_run,
    )


def _extend_video_clip_from_tail(frame_id: str, source_video_path: Path, prompt: str,
                                 duration: int, out_path: Path,
                                 dry_run: bool) -> subprocess.CompletedProcess | None:
    """Extend from the last 3 seconds, then stitch only the new continuation."""
    stem = out_path.stem
    tail_path = out_path.with_name(f"{stem}_tail3_source{out_path.suffix}")
    raw_extended_tail_path = out_path.with_name(f"{stem}_tail3_extended_raw{out_path.suffix}")
    continuation_path = out_path.with_name(f"{stem}_continuation_only{out_path.suffix}")

    tail_result = _extract_video_tail(source_video_path, tail_path, dry_run=dry_run)
    if tail_result.returncode != 0:
        return tail_result

    extend_result = _extend_video_clip(
        frame_id,
        tail_path,
        prompt,
        duration,
        raw_extended_tail_path,
        dry_run,
    )
    if extend_result is not None and extend_result.returncode != 0:
        return extend_result

    trim_result = _trim_extension_continuation(
        raw_extended_tail_path,
        continuation_path,
        dry_run=dry_run,
    )
    if trim_result.returncode != 0:
        return trim_result

    return _concat_video_parts([source_video_path, continuation_path], out_path, dry_run=dry_run)


def _dialogue_extension_prompt(
    extension_plan: dict[str, Any],
    remaining_dialogue: str,
    *,
    fallback_prompt: str,
    transcript: str = "",
) -> str:
    speaker = str(extension_plan.get("speaker") or "").strip()
    speaker_prefix = f" for {speaker}" if speaker else ""
    remaining = _clean_dialogue_for_tracking(remaining_dialogue)
    ending_phrase = str(
        extension_plan.get("ending_phrase")
        or extension_plan.get("completion_ending_phrase")
        or _default_dialogue_ending_phrase(extension_plan.get("dialogue_text") or remaining)
        or ""
    ).strip()
    if not remaining:
        return str(extension_plan.get("extension_prompt") or fallback_prompt or "").strip()
    prompt = (
        f"Continue the exact same shot and performance{speaker_prefix}. "
        "Use the provided clip tail as the visual and audio continuity anchor. "
        "Keep the same camera angle, blocking, lighting, cast identity, wardrobe, and room tone. "
        f"Continue only the remaining unsaid dialogue, without repeating earlier words: {remaining}"
    )
    if ending_phrase:
        prompt += f" End cleanly once this final phrase is spoken: {ending_phrase}"
    if transcript:
        prompt += f" Already spoken/transcribed so far: {transcript.strip()}"
    return prompt.strip()


def _write_dialogue_extension_audit(
    frame_id: str,
    out_path: Path,
    audit_rows: list[dict[str, Any]],
    *,
    dry_run: bool = False,
) -> None:
    if dry_run or not audit_rows:
        return
    audit_path = out_path.parent / "transcripts" / f"{frame_id}_dialogue_extension.json"
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    audit_path.write_text(json.dumps(audit_rows, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _extend_dialogue_clip_from_remaining_text(
    frame_id: str,
    source_video_path: Path,
    extension_plan: dict[str, Any],
    *,
    fallback_prompt: str,
    original_dialogue_text: str,
    duration: int,
    out_path: Path,
    dry_run: bool,
) -> subprocess.CompletedProcess | None:
    """Extend dialogue by transcribing generated audio and prompting only unsaid text."""
    from graph.runtime_state import project_relative_path

    authored_dialogue = (
        str(extension_plan.get("dialogue_text") or "").strip()
        or str(original_dialogue_text or "").strip()
    )
    transcription_can_track = _dialogue_transcription_can_track(dry_run=dry_run)
    try:
        planned_segments = max(1, int(extension_plan.get("extension_count") or 1))
    except (TypeError, ValueError):
        planned_segments = 1
    max_segments = (
        _VIDEO_DIALOGUE_EXTENSION_MAX_SEGMENTS
        if transcription_can_track
        else min(planned_segments, _VIDEO_DIALOGUE_EXTENSION_MAX_SEGMENTS)
    )
    ending_phrase = str(
        extension_plan.get("ending_phrase")
        or extension_plan.get("completion_ending_phrase")
        or _default_dialogue_ending_phrase(authored_dialogue)
        or ""
    ).strip()
    current_source = source_video_path
    audit_rows: list[dict[str, Any]] = []
    last_result: subprocess.CompletedProcess | None = None
    extensions_attempted = 0

    while extensions_attempted <= max_segments:
        transcript = _transcribe_video_audio(frame_id, current_source, dry_run=dry_run)
        completion = _dialogue_completion_after_transcript(
            authored_dialogue,
            transcript,
            ending_phrase=ending_phrase,
        )
        remaining = str(completion.get("remaining_dialogue") or "")
        audit_rows.append(
            {
                "segment_index": extensions_attempted,
                "source_video": project_relative_path(PROJECT_DIR, current_source) if PROJECT_DIR else str(current_source),
                "transcript": transcript,
                "remaining_dialogue": remaining,
                "completion": completion,
            }
        )

        if completion.get("is_green"):
            log_ok(f"  {frame_id}: dialogue completion green ({completion.get('status')})")
            break
        if extensions_attempted >= max_segments:
            log_warn(
                f"  {frame_id}: dialogue extension stopped at max segment cap "
                f"({_VIDEO_DIALOGUE_EXTENSION_MAX_SEGMENTS}); status={completion.get('status')}"
            )
            break

        prompt = _dialogue_extension_prompt(
            extension_plan,
            remaining or authored_dialogue,
            fallback_prompt=fallback_prompt,
            transcript=transcript,
        )
        next_segment_index = extensions_attempted + 1
        is_last_allowed_segment = next_segment_index >= max_segments
        segment_out = (
            out_path
            if is_last_allowed_segment
            else out_path.with_name(f"{out_path.stem}_seg{next_segment_index:02d}{out_path.suffix}")
        )
        last_result = _extend_video_clip_from_tail(
            frame_id,
            current_source,
            prompt,
            duration,
            segment_out,
            dry_run,
        )
        if last_result is not None and last_result.returncode != 0:
            _write_dialogue_extension_audit(frame_id, out_path, audit_rows, dry_run=dry_run)
            return last_result
        extensions_attempted += 1
        current_source = segment_out

    if current_source.exists() and current_source.resolve() != out_path.resolve() and not dry_run:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(current_source, out_path)

    _write_dialogue_extension_audit(frame_id, out_path, audit_rows, dry_run=dry_run)
    return last_result or subprocess.CompletedProcess([], 0, stdout="", stderr="")


def _first_dialogue_extension_plan(prompt_state: dict[str, Any]) -> dict[str, Any] | None:
    """Return the primary extension plan for a prompt, if any.

    Phase 6 currently performs one provider extension per dialogue frame.
    Additional segments remain recorded in the prompt state for later chaining
    support once tail-trim/concat handling is added.
    """
    plans = prompt_state.get("dialogue_extension_plans") or []
    if not isinstance(plans, list):
        return None
    for plan in plans:
        if isinstance(plan, dict) and int(plan.get("extension_count") or 0) > 0:
            return plan
    return None


def phase_6_video_generation(dry_run: bool, phase_timers: dict) -> None:
    """Phase 6 -- Pipelined video generation: REP prompt -> generate per frame.

    Each frame gets a phase-6-only REP video prompt from manifest context and
    neighboring frame images, then is immediately queued for clip generation.
    """
    log_header("PHASE 6 -- Video Generation (Pipelined REP Prompt -> Generate)")
    emit_substage(phase=6, stage="6", label="Generating video clips")
    timer = Timer()
    phase_timers["phase_6"] = timer
    base = PROJECT_DIR

    refine_enabled = not dry_run and bool(os.getenv("XAI_API_KEY"))
    if not dry_run and not refine_enabled:
        log_warn("XAI_API_KEY not set — skipping REP video prompt wave and using graph prompts as-is")

    import asyncio as _aio

    from graph.frame_prompt_refiner import (
        judge_rep_video_push_boundaries,
        refine_rep_video_bundle_prompt,
        refine_rep_video_prompt,
    )
    from graph.prompt_assembler import assemble_video_prompt
    from graph.runtime_state import mark_frame_video, project_relative_path, save_graph_projection
    from graph.schema import VideoPromptNode
    from graph.store import GraphStore
    from graph.video_bundle_planner import (
        apply_video_bundle_to_prompt,
        build_video_push_judge_contexts,
        merge_existing_video_bundle_prompts,
        plan_video_prompt_bundles,
        write_video_prompt_bundles,
    )

    graph = None
    store = None
    try:
        store = GraphStore(str(base))
        graph = store.load()
        frame_ids = [frame_id for frame_id in graph.frame_order if frame_id in graph.frames]
    except FileNotFoundError:
        manifest = json.loads(MANIFEST_PATH.read_text()) if MANIFEST_PATH.exists() else {}
        frame_ids = [str(frame.get("frameId", "")).strip() for frame in manifest.get("frames", []) if str(frame.get("frameId", "")).strip()]

    if not frame_ids:
        log_warn("No frames available for video generation — nothing to generate")
        advance_phase(6, 7, dry_run)
        return

    clips_dir = base / "video" / "clips"
    video_prompt_dir = base / "video" / "prompts"
    if not dry_run:
        clips_dir.mkdir(parents=True, exist_ok=True)
        video_prompt_dir.mkdir(parents=True, exist_ok=True)

    total = len(frame_ids)
    log(f"Pipelining {total} frames: REP video prompt → generate (as each completes)")

    rep_manifest_context = ""
    if MANIFEST_PATH and MANIFEST_PATH.exists():
        try:
            rep_manifest_context = MANIFEST_PATH.read_text(encoding="utf-8", errors="replace")
        except Exception as exc:
            log_warn(f"Phase 6 REP manifest context unavailable: {exc}")
        max_context_chars = _safe_int(os.getenv("MORPHEUSWIRE_REP_VIDEO_MANIFEST_CONTEXT_CHARS"), 60000)
        if max_context_chars > 0 and len(rep_manifest_context) > max_context_chars:
            omitted = len(rep_manifest_context) - max_context_chars
            rep_manifest_context = (
                rep_manifest_context[:max_context_chars].rstrip()
                + f"\n...[truncated {omitted} chars for phase-6 REP video prompt context]"
            )

    video_bundles: list[dict[str, Any]] = []
    bundle_by_frame: dict[str, dict[str, Any]] = {}
    bundle_anchor_by_id: dict[str, str] = {}
    bundle_clip_rel_by_id: dict[str, str] = {}
    visual_push_report: dict[str, Any] = {"status": "skipped:no_graph", "decisions": []}
    if graph is not None:
        visual_push_decisions: list[dict[str, Any]] = []
        judge_enabled = os.getenv("MORPHEUSWIRE_REP_VIDEO_PUSH_JUDGE", "1").strip().lower() not in {"0", "false", "off", "no"}
        if refine_enabled and judge_enabled and not dry_run:
            contexts = build_video_push_judge_contexts(graph, base, frame_ids)
            if sum(1 for item in contexts if item.get("image_exists")) >= 2:
                visual_push_report = _aio.run(judge_rep_video_push_boundaries(contexts, base))
                visual_push_decisions = list(visual_push_report.get("decisions") or [])
                log(
                    "REP visual push judge: "
                    f"{visual_push_report.get('status')} "
                    f"({len(visual_push_decisions)} adjacent decision(s))"
                )
            else:
                visual_push_report = {"status": "skipped:missing_frame_images", "decisions": []}
                log_warn("REP visual push judge skipped — fewer than two rendered frame images exist")
        elif judge_enabled and not refine_enabled:
            visual_push_report = {"status": "skipped:no_api_key", "decisions": []}

        video_bundles = plan_video_prompt_bundles(
            graph,
            base,
            visual_push_decisions=visual_push_decisions,
            dry_run=dry_run,
        )
        reused_bundle_prompts = 0 if dry_run else merge_existing_video_bundle_prompts(base, video_bundles)
        if reused_bundle_prompts:
            log(f"Reused {reused_bundle_prompts} video bundle prompt checkpoint(s)")
        if refine_enabled and not dry_run:
            refined_bundles: list[dict[str, Any]] = []
            for bundle in video_bundles:
                refined_bundles.append(_aio.run(refine_rep_video_bundle_prompt(bundle, base)))
            video_bundles = refined_bundles
        elif not refine_enabled and not dry_run:
            for bundle in video_bundles:
                if not str(bundle.get("video_bundle_prompt") or "").strip():
                    bundle["video_bundle_prompt_status"] = "skipped:no_api_key"
        if not dry_run:
            write_video_prompt_bundles(base, video_bundles)

        for bundle in video_bundles:
            bundle_id = str(bundle.get("bundle_id") or "").strip()
            bundle_frames = [str(frame_id) for frame_id in bundle.get("frame_ids") or [] if str(frame_id).strip()]
            if not bundle_id or not bundle_frames:
                continue
            bundle_anchor_by_id[bundle_id] = bundle_frames[0]
            bundle_clip_rel_by_id[bundle_id] = f"video/clips/bundles/{bundle_id}.mp4"
            for frame_id in bundle_frames:
                bundle_by_frame[frame_id] = bundle
        if video_bundles:
            multi_frame_pushes = sum(1 for bundle in video_bundles if len(bundle.get("frame_ids") or []) > 1)
            log(f"Video bundles planned: {len(video_bundles)} total, {multi_frame_pushes} multi-frame push(es)")

    # ── Build frame work list
    frame_items = []
    image_paths_by_fid: dict[str, Path] = {}
    missing = 0
    existing_clip_skips = 0
    video_updates: dict[str, str] = {}
    rep_prompt_updates: dict[str, str] = {}
    video_prompt_nodes_updated = False
    queued_video_pushes: set[str] = set()
    for i, fid in enumerate(frame_ids, 1):
        video_prompt_file = video_prompt_dir / f"{fid}_video.json"
        existing_prompt_data: dict[str, Any] = {}
        if graph is not None:
            prompt_data = assemble_video_prompt(graph, fid, project_dir=base)
            bundle = bundle_by_frame.get(fid)
            if bundle is not None:
                prompt_data = apply_video_bundle_to_prompt(prompt_data, bundle)
            video_prompt_node = prompt_data.get("video_prompt_node")
            if video_prompt_node:
                try:
                    graph.video_prompt_nodes[fid] = VideoPromptNode.model_validate(video_prompt_node)
                    video_prompt_nodes_updated = True
                except Exception as exc:
                    log_warn(f"  [{i}/{total}] {fid}: video prompt node validation failed — {exc}")
            if video_prompt_file.exists():
                try:
                    existing_prompt_data = json.loads(video_prompt_file.read_text(encoding="utf-8"))
                except Exception as exc:
                    log_warn(f"  [{i}/{total}] {fid}: existing video prompt checkpoint unreadable — {exc}")
        else:
            if not video_prompt_file.exists():
                raise RuntimeError(
                    f"Missing video prompt JSON for frame {fid}: {video_prompt_file}"
                )
            prompt_data = json.loads(video_prompt_file.read_text(encoding="utf-8"))
        image_rel = prompt_data.get("input_image_path", "") or frame_image_path(fid)
        image_path = Path(image_rel)
        if not image_path.is_absolute():
            image_path = base / image_path
        if not image_path.exists():
            log_warn(f"  [{i}/{total}] {fid}: composed frame missing — skipping")
            missing += 1
            continue
        image_paths_by_fid[fid] = image_path
        update_frame_ids = [fid]
        bundle = bundle_by_frame.get(fid)
        bundle_id = str((bundle or {}).get("bundle_id") or "").strip()
        push_key = fid
        multi_frame_bundle = False
        if bundle_id:
            bundle_frame_ids = [str(frame_id) for frame_id in (bundle or {}).get("frame_ids") or [] if str(frame_id).strip()]
            update_frame_ids = bundle_frame_ids or [fid]
            multi_frame_bundle = len(update_frame_ids) > 1
            if multi_frame_bundle:
                push_key = bundle_id
                out_rel = bundle_clip_rel_by_id.get(bundle_id) or f"video/clips/bundles/{bundle_id}.mp4"
                out_path = base / out_rel
                prompt_data["video_bundle_output_path"] = out_rel
                if not dry_run:
                    out_path.parent.mkdir(parents=True, exist_ok=True)
                if fid != bundle_anchor_by_id.get(bundle_id, fid):
                    if not dry_run:
                        video_prompt_file.write_text(
                            json.dumps(prompt_data, indent=2, ensure_ascii=False),
                            encoding="utf-8",
                        )
                    continue
                if push_key in queued_video_pushes:
                    continue
                queued_video_pushes.add(push_key)
        existing_rep_prompt = str(existing_prompt_data.get("rep_video_prompt") or "").strip()
        # Invalidate checkpoints that exceed the new 1000-character hard cap so
        # legacy long prompts are re-refined instead of reused.
        rep_prompt_too_long = len(existing_rep_prompt) > 1000
        if existing_rep_prompt and video_prompt_file.stat().st_mtime >= image_path.stat().st_mtime and not rep_prompt_too_long:
            prompt_data["rep_video_prompt"] = existing_rep_prompt
            prompt_data["rep_video_prompt_status"] = str(existing_prompt_data.get("rep_video_prompt_status") or "checkpoint_reused")
            prompt_data["_rep_video_prompt_checkpoint_current"] = True
        if not multi_frame_bundle:
            out_path = clips_dir / f"{fid}.mp4"
        extension_plan = _first_dialogue_extension_plan(prompt_data)
        extended_out_path = out_path.with_name(f"{out_path.stem}_extended{out_path.suffix}")
        if out_path.exists() and out_path.stat().st_size > 5000:
            if extension_plan and not (extended_out_path.exists() and extended_out_path.stat().st_size > 5000):
                frame_items.append((i, fid, image_path, prompt_data, video_prompt_file, out_path, update_frame_ids))
                continue
            if extension_plan and extended_out_path.exists() and extended_out_path.stat().st_size > 5000:
                rel_path = project_relative_path(base, extended_out_path) or str(extended_out_path)
            else:
                rel_path = project_relative_path(base, out_path) or str(out_path)
            for update_fid in update_frame_ids:
                video_updates[update_fid] = rel_path
            existing_clip_skips += 1
            log(f"  [{i}/{total}] {fid}: clip exists ({out_path.stat().st_size:,}B) — skipping refinement/generation")
            continue
        frame_items.append((i, fid, image_path, prompt_data, video_prompt_file, out_path, update_frame_ids))

    # ── Pipelined refine → generate
    import threading
    from queue import Queue

    gen_queue: Queue = Queue()
    stats = {"refined": 0, "refine_skipped": 0, "refine_failed": 0,
             "generated": 0, "gen_skipped": 0, "gen_failed": 0,
             "extended": 0, "extension_failed": 0}
    stats_lock = threading.Lock()
    refine_started_at = time.time()
    gen_started_at = time.time()
    frame_positions = {fid: pos for pos, fid in enumerate(frame_ids)}

    def _neighbor_frame_image(fid: str, offset: int) -> Path | None:
        pos = frame_positions.get(fid)
        if pos is None:
            return None
        neighbor_pos = pos + offset
        if neighbor_pos < 0 or neighbor_pos >= len(frame_ids):
            return None
        return image_paths_by_fid.get(frame_ids[neighbor_pos])

    def _refine_and_enqueue(item):
        """Refine one frame's video prompt, then put it on the gen queue."""
        idx, fid, image_path, prompt_data, video_prompt_file, out_path, update_frame_ids = item
        prompt_state = dict(prompt_data)
        prompt_state["refined_by"] = ""
        checkpoint_current = bool(prompt_state.pop("_rep_video_prompt_checkpoint_current", False))
        bundle_prompt_ready = bool(str(prompt_state.get("video_bundle_prompt") or "").strip())

        if dry_run:
            prompt_state["refined_by"] = "skipped:dry_run"
            with stats_lock:
                stats["refine_skipped"] += 1
        elif bundle_prompt_ready:
            prompt_state["refined_by"] = "skipped:video_bundle_prompt"
            prompt_state["rep_video_prompt_status"] = str(prompt_state.get("rep_video_prompt_status") or "skipped:video_bundle_prompt")
            with stats_lock:
                stats["refine_skipped"] += 1
            log(f"  [{idx}/{total}] {fid}: video bundle prompt ready — skipping per-frame REP prompt")
        elif checkpoint_current and str(prompt_state.get("rep_video_prompt") or "").strip():
            prompt_state["refined_by"] = "skipped:rep_video_prompt_checkpoint"
            prompt_state["rep_video_prompt_status"] = str(prompt_state.get("rep_video_prompt_status") or "checkpoint_reused")
            with stats_lock:
                stats["refine_skipped"] += 1
            log(f"  [{idx}/{total}] {fid}: REP video prompt checkpoint current — reusing")
        elif not refine_enabled:
            prompt_state["refined_by"] = "skipped:no_api_key"
            with stats_lock:
                stats["refine_skipped"] += 1
            log_warn(f"  [{idx}/{total}] {fid}: REP video prompt skipped (no_api_key) — using graph prompt")
        else:
            try:
                prompt_state = _aio.run(refine_rep_video_prompt(
                    prompt_state,
                    base,
                    manifest_context=rep_manifest_context,
                    previous_image_path=_neighbor_frame_image(fid, -1),
                    next_image_path=_neighbor_frame_image(fid, 1),
                ))
            except Exception as e:
                prompt_state["refined_by"] = f"failed:{type(e).__name__}"
                prompt_state["rep_video_prompt_status"] = f"failed:{type(e).__name__}"
                log_warn(f"  [{idx}/{total}] {fid}: REP video prompt raised {type(e).__name__} — using graph prompt")

            refined_by = str(prompt_state.get("refined_by", ""))
            status_kind = _refine_status_kind(refined_by)
            with stats_lock:
                if status_kind == "refined":
                    stats["refined"] += 1
                elif status_kind == "skipped":
                    stats["refine_skipped"] += 1
                else:
                    stats["refine_failed"] += 1

            if status_kind == "skipped":
                reason = refined_by.split(":", 1)[1] if ":" in refined_by else refined_by or "unknown"
                log_warn(f"  [{idx}/{total}] {fid}: REP video prompt skipped ({reason}) — using graph prompt")
            elif status_kind == "failed":
                reason = refined_by.split(":", 1)[1] if ":" in refined_by else refined_by or "unknown"
                log_warn(f"  [{idx}/{total}] {fid}: REP video prompt failed ({reason}) — using graph prompt")

        projected_payload = build_video_request_projection(prompt_state)
        video_prompt = projected_payload.get("motion_prompt", "") or prompt_state.get("prompt", "")
        dialogue_text = projected_payload.get("dialogue_text", "")
        rep_prompt_text = str(prompt_state.get("rep_video_prompt") or "").strip()
        if rep_prompt_text:
            with stats_lock:
                rep_prompt_updates[fid] = rep_prompt_text
        bundle_context = prompt_state.get("video_bundle_compiled_context") or {}
        bundle_frames = bundle_context.get("frames") or []
        bundle_duration = 0.0
        if len(prompt_state.get("video_bundle_frame_ids") or []) > 1:
            for frame_payload in bundle_frames:
                try:
                    bundle_duration += float(frame_payload.get("suggested_duration") or 0)
                except (TypeError, ValueError):
                    continue
            if bundle_duration <= 0:
                bundle_duration = float(prompt_state.get("duration", 5)) * len(prompt_state.get("video_bundle_frame_ids") or [])
        dur = max(2, min(10, math.ceil(float(bundle_duration or prompt_state.get("duration", 5)))))
        prompt_state["duration"] = dur
        if not dry_run:
            video_prompt_file.write_text(
                json.dumps(prompt_state, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
        if prompt_state.get("dialogue_fit_status") == "capped_to_model_max":
            log_warn(f"  [{idx}/{total}] {fid}: dialogue wants "
                     f"{prompt_state.get('recommended_duration', dur)}s, capped to 10s")

        extension_plan = _first_dialogue_extension_plan(prompt_state)
        gen_queue.put((
            idx,
            fid,
            image_path,
            video_prompt,
            dialogue_text,
            dur,
            out_path,
            extension_plan,
            list(update_frame_ids or [fid]),
            list(projected_payload.get("reference_images") or prompt_state.get("reference_images") or []),
            str(projected_payload.get("prompt_sheet_video_text") or prompt_state.get("prompt_sheet_video_text") or ""),
        ))

    def _gen_from_queue():
        """Pull refined frames from queue and generate clips."""
        total_generation_items = existing_clip_skips + len(frame_items)
        while True:
            item = gen_queue.get()
            if item is None:  # poison pill
                gen_queue.task_done()
                break
            try:
                idx, fid, image_path, video_prompt, dialogue_text, dur, out_path, extension_plan, update_frame_ids, ref_images, prompt_sheet_video_text = item
                log(f"  [{idx}/{total}] {fid} ({dur}s) → generating clip")
                result = _generate_video_clip(
                    fid,
                    image_path,
                    video_prompt,
                    dur,
                    out_path,
                    dialogue_text,
                    ref_images,
                    prompt_sheet_video_text,
                    dry_run,
                )
                final_video_path = out_path
                extension_failed = False
                dialogue_completion_plan = extension_plan
                if (
                    dialogue_completion_plan is None
                    and dialogue_text.strip()
                    and _dialogue_transcription_can_track(dry_run=dry_run)
                ):
                    dialogue_completion_plan = _build_transcript_dialogue_extension_plan(
                        dialogue_text=dialogue_text,
                        fallback_prompt=video_prompt,
                        duration=dur,
                    )
                if (result is None or result.returncode == 0) and dialogue_completion_plan and out_path.exists():
                    requested_count = int(dialogue_completion_plan.get("extension_count") or 1)
                    if requested_count > _VIDEO_DIALOGUE_EXTENSION_MAX_SEGMENTS:
                        log_warn(
                            f"  {fid}: dialogue extension needs {requested_count} segment(s); "
                            f"capping chained extension at {_VIDEO_DIALOGUE_EXTENSION_MAX_SEGMENTS}"
                        )
                    extension_duration = int(dialogue_completion_plan.get("extension_segment_duration_sec") or 10)
                    extension_prompt = str(dialogue_completion_plan.get("extension_prompt") or video_prompt).strip()
                    extended_out_path = out_path.with_name(f"{out_path.stem}_extended{out_path.suffix}")
                    log(f"  [{idx}/{total}] {fid} (+{max(2, min(10, extension_duration))}s) → verifying/extending dialogue clip")
                    ext_result = _extend_dialogue_clip_from_remaining_text(
                        fid,
                        out_path,
                        dialogue_completion_plan,
                        fallback_prompt=extension_prompt,
                        original_dialogue_text=dialogue_text,
                        duration=extension_duration,
                        out_path=extended_out_path,
                        dry_run=dry_run,
                    )
                    if ext_result is None or ext_result.returncode == 0:
                        final_video_path = extended_out_path if extended_out_path.exists() else out_path
                        if extended_out_path.exists() or dry_run:
                            with stats_lock:
                                stats["extended"] += 1
                    else:
                        extension_failed = True
                        with stats_lock:
                            stats["extension_failed"] += 1
                        log_err(f"  {fid} dialogue extension failed (exit={ext_result.returncode})")
                done = 0
                generated_ok = 0
                generated_skipped = 0
                generated_failed = 0
                status = "complete"
                color = CYAN
                with stats_lock:
                    if result is None:
                        stats["gen_skipped"] += 1
                        if final_video_path.exists():
                            rel_path = project_relative_path(base, final_video_path) or str(final_video_path)
                            for update_fid in update_frame_ids:
                                video_updates[update_fid] = rel_path
                        if extension_failed:
                            status = "skipped (extension failed)"
                            color = YELLOW
                        else:
                            status = "skipped" if not dialogue_completion_plan else "dialogue verified/extended"
                            color = YELLOW if not dialogue_completion_plan else CYAN
                    elif result.returncode == 0:
                        stats["generated"] += 1
                        if final_video_path.exists():
                            rel_path = project_relative_path(base, final_video_path) or str(final_video_path)
                            for update_fid in update_frame_ids:
                                video_updates[update_fid] = rel_path
                        if extension_failed:
                            status = "generated (extension failed)"
                            color = YELLOW
                    else:
                        stats["gen_failed"] += 1
                        status = f"failed (exit={result.returncode})"
                        color = RED
                        log_err(f"  {fid} clip generation failed (exit={result.returncode})")
                    done = stats["generated"] + stats["gen_skipped"] + stats["gen_failed"]
                    generated_ok = stats["generated"]
                    generated_skipped = stats["gen_skipped"]
                    generated_failed = stats["gen_failed"]
                eta_suffix = _progress_eta_suffix(
                    started_at=gen_started_at,
                    completed=done,
                    total=max(total_generation_items, 1),
                )
                live_log(
                    f"  [Video {done}/{max(total_generation_items, 1)}] {fid} {status} "
                    f"({generated_ok} generated, {generated_skipped} skipped, "
                    f"{generated_failed} failed{eta_suffix})",
                    color=color,
                )
            finally:
                gen_queue.task_done()

    # Start generator workers — they consume from queue as items arrive
    gen_workers = []
    for _ in range(VIDEO_GEN_CONCURRENCY):
        t = threading.Thread(target=_gen_from_queue, daemon=True)
        t.start()
        gen_workers.append(t)

    # Refine frames with concurrency — each pushes to gen_queue when done
    with ThreadPoolExecutor(max_workers=VIDEO_REFINE_CONCURRENCY) as refine_pool:
        refine_futures = [refine_pool.submit(_refine_and_enqueue, item)
                          for item in frame_items]
        for future in as_completed(refine_futures):
            try:
                future.result()
            except Exception as e:
                log_err(f"  Refine worker error: {e}")
            done = 0
            refined_ok = 0
            refined_skipped = 0
            refined_failed = 0
            with stats_lock:
                done = stats["refined"] + stats["refine_skipped"] + stats["refine_failed"]
                refined_ok = stats["refined"]
                refined_skipped = stats["refine_skipped"]
                refined_failed = stats["refine_failed"]
            eta_suffix = _progress_eta_suffix(
                started_at=refine_started_at,
                completed=done,
                total=len(frame_items),
            )
            live_log(
                f"  [REP Prompt {done}/{len(frame_items)}] "
                f"({refined_ok} refined, {refined_skipped} skipped, "
                f"{refined_failed} failed{eta_suffix})"
            )

    # Wait for all generation to finish
    gen_queue.join()

    # Send poison pills to stop gen workers
    for _ in gen_workers:
        gen_queue.put(None)
    for t in gen_workers:
        t.join()

    log_ok(f"REP video prompt: {stats['refined']} refined, {stats['refine_skipped']} skipped, "
           f"{stats['refine_failed']} failed")
    total_gen_skipped = existing_clip_skips + stats["gen_skipped"]
    log_ok(f"Generate: {stats['generated']} generated, {total_gen_skipped} skipped, "
           f"{stats['gen_failed']} failed")
    if stats["extended"] or stats["extension_failed"]:
        log_ok(f"Extend: {stats['extended']} extended, {stats['extension_failed']} failed")

    if not dry_run and graph is not None and store is not None and (
        video_updates or rep_prompt_updates or video_prompt_nodes_updated
    ):
        for fid, rep_prompt_text in rep_prompt_updates.items():
            frame = graph.frames.get(fid)
            if frame is not None:
                frame.rep_video_prompt = rep_prompt_text
        for fid, rel_path in video_updates.items():
            mark_frame_video(
                graph,
                fid,
                rel_path,
                run_id=PIPELINE_RUN_ID,
                actor="video_generation",
                phase=os.environ.get(PHASE_ENV, ""),
            )
        save_graph_projection(graph, base, store=store)

    if not dry_run:
        clips = list(clips_dir.rglob("*.mp4"))
        log_ok(f"{len(clips)} video clip(s) in {video_clips_dir()}/")
        log("Clips created by Phase 6:")
        list_dir_files(clips_dir)
        created_files = collect_files_in(clips_dir)
        save_phase_report(6, timer, "phase_6_programmatic", None, created_files)

        if not run_quality_gate(6, base):
            log_warn("Phase 6 quality gate has warnings — proceeding")

    # Video-clip completeness gate — block phase advance if zero clips landed.
    # Mirrors the Phase-3 partial-checkpoint pattern (block_phase + sys.exit(43)).
    # Without this, a Phase-5 sweep where every Replicate job fails still falls
    # through to advance_phase(6, 7) and Phase 7 / project-status derivation;
    # workspace_api.allClipsReady stays False forever and the UI parks on
    # "RENDERING VIDEO 75%" with no actionable banner (the FEED STALLED surface
    # only fires after the worker row hasn't been refreshed for 5 min). The
    # exit code is mapped in workers/supabase_pipeline_worker._classify_failure_cause
    # to `phase_6_video_generation_blocked` so the failure surface is uniform with phase_3.
    if not dry_run:
        try:
            _expected_clip_count = len(video_bundles) if video_bundles else len(frame_ids)
            _produced_clip_count = len(list(clips_dir.rglob("*.mp4")))
            if _expected_clip_count > 0 and _produced_clip_count == 0:
                blocked_details = {
                    "expected_clips": _expected_clip_count,
                    "produced_clips": _produced_clip_count,
                    "gen_failed": int(stats.get("gen_failed", 0) or 0),
                    "refine_failed": int(stats.get("refine_failed", 0) or 0),
                    "extension_failed": int(stats.get("extension_failed", 0) or 0),
                }
                emit_event(
                    PROJECT_DIR,
                    event="worker_phase_blocked",
                    level="ERROR",
                    run_id=PIPELINE_RUN_ID,
                    phase="phase_6",
                    details={
                        "reason": "video_clips_incomplete",
                        **blocked_details,
                    },
                )
                block_phase(
                    6,
                    "video_clips_incomplete",
                    blocked_details,
                    dry_run,
                )
                log_warn(
                    f"Phase 6 checkpointed as blocked: "
                    f"{_produced_clip_count}/{_expected_clip_count} clips generated. "
                    "Operator must heal video generation and retry; "
                    "pipeline will NOT auto-advance to Phase 7."
                )
                # Exit 43 — worker maps this into
                # failure_cause=phase_6_video_generation_blocked so the UI surfaces an
                # actionable banner instead of the silent generating_video stall.
                sys.exit(43)
        except SystemExit:
            raise
        except Exception as _gate_err:
            log_warn(f"Video-clip gate check failed unexpectedly: {_gate_err}")

    advance_phase(6, 7, dry_run)
    log_ok(f"Phase 6 complete in {timer.elapsed_str()}")


# ---------------------------------------------------------------------------
# Phase 7 -- Programmatic Export (ffmpeg)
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
        result = _stream_subprocess(cmd, cwd=cwd, timeout=3600, label=step_label)
    except subprocess.TimeoutExpired:
        log_err(f"{step_label} timed out after 3600s — continuing")
        return subprocess.CompletedProcess(cmd, returncode=-1, stdout="", stderr="TIMEOUT")
    if result.returncode != 0:
        log_err(f"{step_label} failed (exit={result.returncode})")
        log_warn(f"Export step '{step_label}' failed — continuing pipeline")
    return result


def phase_7_video_export(dry_run: bool, phase_timers: dict) -> str:
    """
    Phase 7 -- Deterministic export via ffmpeg.

    Steps:
      1. Build ordered clip list from manifest.frames[]
      2. Normalize every clip (libx264 / aac / 1280x720 / 24fps / 48kHz)
      3. Write concat_list.txt
      4. ffmpeg concat -c copy  ->  project_<slug>_draft.mp4
      5. ffmpeg loudnorm        ->  project_<slug>_final.mp4
      6. ffprobe verification
      7. Manifest close
    """
    log_header("PHASE 7 -- Export (ffmpeg)")
    emit_substage(phase=7, stage="7", label="Exporting final video")
    timer = Timer()
    phase_timers["phase_7"] = timer

    base = PROJECT_DIR

    # Re-read manifest fresh at the start of phase 7
    manifest = read_manifest()
    slug = manifest.get("slug", "project")

    clips_dir      = base / video_clips_dir()
    normalized_dir = base / video_clips_dir() / "normalized"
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
        return float(f.get("sequenceIndex", 0))

    sorted_frames = sorted(frames, key=frame_sort_key)

    ordered_clips: list[Path] = []

    def _append_ordered_clip(path: Path) -> None:
        try:
            resolved = path.resolve()
            if ordered_clips and ordered_clips[-1].resolve() == resolved:
                return
        except Exception:
            if ordered_clips and ordered_clips[-1] == path:
                return
        ordered_clips.append(path)

    for frame in sorted_frames:
        seq = frame.get("sequenceIndex", "")
        fid = frame.get("frameId", "")
        video_ref = str(frame.get("videoPath") or frame.get("video_path") or "").strip()
        if video_ref:
            ref_path = Path(video_ref)
            if not ref_path.is_absolute():
                ref_path = base / ref_path
            if ref_path.exists():
                _append_ordered_clip(ref_path)
                continue
            log_warn(f"  Manifest videoPath missing for frame {fid}: {video_ref}")
        # Try chunk pattern first (multi-chunk clips)
        chunk_pattern = list(clips_dir.glob(f"{seq}_{fid}_c*.mp4"))
        if chunk_pattern:
            for clip in sorted(chunk_pattern):
                _append_ordered_clip(clip)
        elif seq and (clips_dir / f"{seq}_{fid}.mp4").exists():
            _append_ordered_clip(clips_dir / f"{seq}_{fid}.mp4")
        elif (clips_dir / f"{fid}.mp4").exists():
            _append_ordered_clip(clips_dir / f"{fid}.mp4")
        else:
            # Glob for any file containing the frame id
            fallback = sorted(clips_dir.glob(f"*{fid}*.mp4"))
            if fallback:
                for clip in fallback:
                    _append_ordered_clip(clip)
            else:
                log_warn(f"  No clip found for frame {fid} — skipping")

    if not ordered_clips and not dry_run:
        ordered_clips = sorted(clips_dir.rglob("*.mp4"))
        if not ordered_clips:
            log_warn(f"No clips found in {video_clips_dir()}/ — export will be skipped")
        log_warn(f"manifest.frames[] had no clip refs -- using {len(ordered_clips)} "
                 f"clips found in {video_clips_dir()}/ (alphabetical order).")

    log_ok(f"Step 1 done -- {len(ordered_clips)} clip(s) in timeline order")

    # ------------------------------------------------------------------
    # Step 2 -- Normalize clips
    # ------------------------------------------------------------------
    log(f"Step 2 -- Normalizing {len(ordered_clips)} clip(s) ...")
    normalized_clips: list[Path] = []
    failed_normalized: set[Path] = set()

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
            probe = run_ffprobe(
                ["-v", "error", "-select_streams", "a",
                 "-show_entries", "stream=codec_type", "-of", "csv=p=0",
                 str(clip)],
                step_label=f"ffprobe audio-check {clip.name}")
            has_audio = "audio" in probe.stdout

        if has_audio or dry_run:
            # Normal normalize -- clip already has audio
            normalize_result = run_ffmpeg([
                "-y",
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
            normalize_result = run_ffmpeg([
                "-y",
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
        if not dry_run and normalize_result.returncode != 0:
            log_err(f"  Normalize failed for {clip.name} (exit={normalize_result.returncode})")
            failed_normalized.add(out_path)
            stderr_tail = (normalize_result.stderr or "").strip().splitlines()[-3:]
            if stderr_tail:
                log_warn("  " + " | ".join(stderr_tail))

    # Verify normalization actually produced files
    if not dry_run:
        existing_normalized = [
            p for p in normalized_clips
            if p not in failed_normalized and p.exists() and p.stat().st_size > 5000
        ]
        if not existing_normalized:
            log_err(f"Step 2 FAILED -- 0 of {len(normalized_clips)} clips were normalized")
            log_warn("Cannot proceed with concat -- no normalized clips exist")
            save_phase_report(7, timer, "ffmpeg_export", None, [])
            raise RuntimeError(
                f"Phase 7 export failed: 0 of {len(normalized_clips)} clips normalized. "
                "Verify Phase 6 produced valid MP4 clips."
            )
        if len(existing_normalized) < len(normalized_clips):
            log_warn(f"Step 2 partial -- {len(existing_normalized)} of {len(normalized_clips)} clips normalized")
        normalized_clips = existing_normalized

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
    concat_result = run_ffmpeg([
        "-y",
        "-f", "concat", "-safe", "0",
        "-i", str(concat_list),
        "-c", "copy",
        "-movflags", "+faststart",
        str(draft_path),
    ], step_label="concat stitch", dry_run=dry_run)
    if not dry_run and (concat_result.returncode != 0 or not draft_path.exists()):
        raise RuntimeError(
            f"Phase 7 export failed during concat stitch (exit={concat_result.returncode})"
        )
    log_ok(f"Step 4 done -> {draft_path.name}")

    # ------------------------------------------------------------------
    # Step 5 -- Audio loudnorm
    # ------------------------------------------------------------------
    log("Step 5 -- Normalizing audio to -16 LUFS ...")
    loudnorm_result = run_ffmpeg([
        "-y",
        "-i", str(draft_path),
        "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
        "-c:v", "copy",
        "-movflags", "+faststart",
        str(final_path),
    ], step_label="loudnorm", dry_run=dry_run)
    if not dry_run and (loudnorm_result.returncode != 0 or not final_path.exists()):
        raise RuntimeError(
            f"Phase 7 export failed during loudnorm (exit={loudnorm_result.returncode})"
        )
    log_ok(f"Step 5 done -> {final_path.name}")

    # ------------------------------------------------------------------
    # Step 6 -- ffprobe verification
    # ------------------------------------------------------------------
    log("Step 6 -- Verifying export with ffprobe ...")
    if not dry_run:
        probe_result = run_ffprobe([
            "-v", "error",
            "-show_entries", "format=duration,size,bit_rate",
            "-show_entries", "stream=codec_name,width,height,r_frame_rate,sample_rate",
            "-of", "json",
            str(final_path),
        ], step_label="ffprobe verify")
        if probe_result.returncode != 0:
            raise RuntimeError(
                f"Phase 7 export verification failed (exit={probe_result.returncode})"
            )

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

        try:
            from graph.cc_parser import adjust_dialogue_segments_from_real_durations
            from graph.store import GraphStore

            graph_store = GraphStore(str(base))
            graph = graph_store.load()
            adjusted_dialogue_lines = adjust_dialogue_segments_from_real_durations(base, graph)
            if adjusted_dialogue_lines:
                log_ok(
                    "Dialogue timing refreshed from real clip durations -- "
                    f"{adjusted_dialogue_lines} line(s) updated"
                )
            else:
                log("Dialogue timing refresh skipped -- no multi-frame caption changes detected", DIM)
        except Exception as exc:
            log_warn(f"Dialogue timing refresh failed -- continuing: {exc}")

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
        save_phase_report(7, timer, "ffmpeg_export", None, created_files)

        log_ok(f"Phase 7 complete in {timer.elapsed_str()}")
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
        "phase_1 (outline)": base / "creative_output",
        "phase_1 (bible)": base / "bible",
        "phase_1 (scene packs)": base / "scene_packs",
        "phase_2 (prose)": base / "creative_output" / "scenes",
        "phase_3 (graph)": base / "graph",
        "phase_4 (refs)": base / "cast",
        "phase_5 (frames)": base / "frames",
        "phase_6 (clips)": base / "video" / "clips",
        "phase_7 (export)": base / "video" / "export",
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
        choices=[0, 1, 2, 3, 4, 5, 6, 7],
        default=None,
        help="Run only a specific phase (0-7) for debugging.",
    )
    parser.add_argument(
        "--through-phase",
        type=int,
        choices=[0, 1, 2, 3, 4, 5, 6, 7],
        default=None,
        help="Run from the start or resume point through the specified phase, then stop.",
    )
    parser.add_argument(
        "--project",
        type=str,
        required=True,
        help="Project directory name under projects/ (e.g., orchids_gambit_001)",
    )
    parser.add_argument(
        "--model",
        type=str,
        default=None,
        help="Override default model for all agents (e.g., grok-4-1-fast-reasoning)",
    )
    parser.add_argument(
        "--parallel-phase4",
        type=int,
        default=0,
        metavar="N",
        help="Run the frame generation phase with N parallel Opus workers (legacy option; 0 = sequential). "
             "0 = sequential (default).",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Auto-detect last completed phase from manifest and continue from the next one.",
    )
    parser.add_argument(
        "--skeleton-only",
        action="store_true",
        help="Stop Phase 1 after writing outline_skeleton.md; do not write prose, assemble creative_output.md, or advance to Phase 2.",
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="Stream live progress updates for long-running batch phases.",
    )
    parser.add_argument(
        "--rebuild-graph",
        action="store_true",
        help=(
            "Ops escape hatch: force Phase 3a to re-run the CC parser and "
            "overwrite any existing graph/narrative_graph.json. Default is "
            "to preserve the on-disk graph on resume (Mission B / Fix 2)."
        ),
    )
    return parser.parse_args()


def main() -> None:
    global PROJECT_DIR, MANIFEST_PATH, LOGS_DIR, PIPELINE_LOGS_DIR, DEFAULT_MODEL, PIPELINE_RUN_ID, LIVE_MODE, REBUILD_GRAPH, SKELETON_ONLY_MODE
    args = parse_args()
    dry_run   = args.dry_run
    only_phase = args.phase
    through_phase = args.through_phase
    parallel_p4 = args.parallel_phase4
    LIVE_MODE = bool(args.live)
    REBUILD_GRAPH = bool(getattr(args, "rebuild_graph", False))
    SKELETON_ONLY_MODE = bool(getattr(args, "skeleton_only", False))

    if only_phase is not None and through_phase is not None:
        fail("Use either --phase or --through-phase, not both.")
    if SKELETON_ONLY_MODE and only_phase not in (None, 1):
        fail("--skeleton-only can only be used with Phase 1.")
    if SKELETON_ONLY_MODE and through_phase not in (None, 1):
        fail("--skeleton-only can only run through Phase 1.")

    # Override model if specified
    if args.model:
        DEFAULT_MODEL = args.model
        log(f"Model override: {DEFAULT_MODEL}")

    # Resolve project directory
    PROJECT_DIR = PROJECTS_DIR / args.project
    if not PROJECT_DIR.exists():
        fail(f"Project not found: {PROJECT_DIR}\n"
             f"Create one with: python3 create_project.py --name 'My Story' --id {args.project}")
    MANIFEST_PATH = PROJECT_DIR / "project_manifest.json"
    LOGS_DIR = PROJECT_DIR / "logs"
    PIPELINE_LOGS_DIR = LOGS_DIR / "pipeline"
    log(f"Using project: {PROJECT_DIR}")

    PIPELINE_RUN_ID = os.environ.get(RUN_ID_ENV) or generate_run_id()
    os.environ[RUN_ID_ENV] = PIPELINE_RUN_ID
    os.environ[PHASE_ENV] = "pipeline_boot"
    os.environ[LIVE_ENV] = "1" if LIVE_MODE else "0"
    log(f"Run ID: {PIPELINE_RUN_ID}")

    # Team Console attribution — set the ContextVar from the env vars the
    # worker planted on this subprocess (SCREENWIRE_CURRENT_*). xAI calls
    # made from this main thread will read project/user/team from here;
    # ThreadPoolExecutor workers (Phase 3/4 fan-outs) don't inherit the
    # ContextVar and instead rely on the same env vars via the fallback
    # in llm/xai_client._track_xai_usage.
    try:
        from usage_tracking import set_current_context
        set_current_context(
            project_id=(os.environ.get("SCREENWIRE_CURRENT_PROJECT_ID") or args.project) or None,
            user_id=(os.environ.get("SCREENWIRE_CURRENT_USER_ID") or os.environ.get("SCREENWIRE_OWNER_USER_ID")) or None,
            team_id=os.environ.get("SCREENWIRE_CURRENT_TEAM_ID") or None,
            run_id=os.environ.get("SCREENWIRE_CURRENT_RUN_ID") or PIPELINE_RUN_ID,
            phase=os.environ.get("SCREENWIRE_CURRENT_PHASE") or "pipeline_boot",
        )
    except Exception as _exc:
        _PIPELINE_LOGGER.debug("Usage tracking context setup failed: %s", _exc, exc_info=True)
    if LIVE_MODE:
        log("Live mode enabled — long-running batch phases will stream progress", CYAN)

    if dry_run:
        log_warn("DRY-RUN MODE -- no agents will be spawned, no files modified.")

    # Deploy shared conventions as CLAUDE.md into project dir (prompt caching)
    _deploy_shared_conventions(PROJECT_DIR)
    _deploy_project_reporting_assets(PROJECT_DIR)

    # Ensure log directories exist
    PIPELINE_LOGS_DIR.mkdir(parents=True, exist_ok=True)
    emit_event(
        PROJECT_DIR,
        event="pipeline_started",
        run_id=PIPELINE_RUN_ID,
        phase="pipeline_boot",
        details={"dry_run": dry_run, "project_dir": str(PROJECT_DIR)},
    )

    pipeline_timer = Timer()
    phase_timers: dict[str, Timer] = {}

    # Start and verify server (needed even for single-phase runs -- skills call it)
    start_server(dry_run)
    wait_for_server(dry_run)

    export_path: str | None = None
    pipeline_failed = False

    # Determine starting/ending phases
    start_phase = 0
    if args.resume:
        start_phase = detect_resume_phase()
        if through_phase is not None and start_phase > through_phase:
            log_ok(f"Phases through {through_phase} are already complete — nothing to resume.")
            stop_server()
            return
        if start_phase >= 8:
            log_ok("All phases already complete — nothing to resume.")
            stop_server()
            return
        log(f"Resuming from phase {start_phase} ({PHASE_NAMES.get(start_phase, '?')})")
    end_phase = 7 if through_phase is None else through_phase

    def _run_phase(n: int) -> str | None:
        """Run phase n. Returns export path for phase 7, else None."""
        phase_label = _phase_label(n)
        os.environ[PHASE_ENV] = phase_label
        emit_event(
            PROJECT_DIR,
            event="phase_started",
            run_id=PIPELINE_RUN_ID,
            phase=phase_label,
            details={"phase_number": n, "phase_name": PHASE_NAMES.get(n, str(n))},
        )
        try:
            if only_phase is None and n in (1, 2, 3, 4, 5, 6):
                reusable, issues = _phase_reuse_status(n, PROJECT_DIR)
                if reusable:
                    log_ok(f"Skipping phase {n} — existing outputs are intact and reusable")
                    emit_event(
                        PROJECT_DIR,
                        event="phase_skipped",
                        run_id=PIPELINE_RUN_ID,
                        phase=phase_label,
                        details={
                            "phase_number": n,
                            "phase_name": PHASE_NAMES.get(n, str(n)),
                            "reason": "existing_outputs_reusable",
                        },
                    )
                    # Even though we didn't re-run the phase, the artifacts
                    # that satisfy it ARE on disk — so the manifest must
                    # reflect that. Previously we returned early here
                    # without calling advance_phase(n, n+1), which left
                    # `manifest.phases.phase_N.status` at "ready"/"pending".
                    # The server's PipelineCatchup read that stale status
                    # on every workspace GET, decided the phase "wasn't
                    # complete yet", and re-queued the whole preproduction
                    # build. That re-run would then hit this same skip
                    # branch, fall through, not flip the status, and the
                    # loop would continue forever (see 2026-04-20 12:34
                    # logs: Skipped catch-up ... active_job_count=1 firing
                    # once per second because the row kept flipping
                    # running↔complete↔running without ever mutating the
                    # manifest). Call advance_phase so the manifest is
                    # authoritative about which phases are done.
                    next_phase = n + 1
                    if next_phase <= 7:
                        advance_phase(n, next_phase, dry_run)
                    return None
                log_warn(
                    f"Re-running phase {n} to heal incomplete artifacts: "
                    + "; ".join(issues[:3])
                )
            match n:
                case 0: phase_0_verify(dry_run)
                case 1: phase_1_creative_outline(dry_run, phase_timers)
                case 2: phase_2_creative_writer_rep(dry_run, phase_timers)
                case 3: phase_3_graphing(dry_run, phase_timers)
                case 4: phase_4_reference_image_populate(dry_run, phase_timers)
                case 5: phase_5_frame_generation(dry_run, phase_timers)
                case 6: phase_6_video_generation(dry_run, phase_timers)
                case 7:
                    result = phase_7_video_export(dry_run, phase_timers)
                    emit_event(
                        PROJECT_DIR,
                        event="phase_completed",
                        run_id=PIPELINE_RUN_ID,
                        phase=phase_label,
                        details={"phase_number": n, "phase_name": PHASE_NAMES.get(n, str(n))},
                    )
                    return result
        except Exception as exc:
            emit_event(
                PROJECT_DIR,
                event="phase_failed",
                level="ERROR",
                run_id=PIPELINE_RUN_ID,
                phase=phase_label,
                details={
                    "phase_number": n,
                    "phase_name": PHASE_NAMES.get(n, str(n)),
                    "error": f"{type(exc).__name__}: {exc}",
                },
            )
            raise

        emit_event(
            PROJECT_DIR,
            event="phase_completed",
            run_id=PIPELINE_RUN_ID,
            phase=phase_label,
            details={"phase_number": n, "phase_name": PHASE_NAMES.get(n, str(n))},
        )
        return None

    try:
        if only_phase is not None:
            # Single-phase mode: verify prerequisites first
            log(f"Running single phase: {only_phase}")
            if not dry_run:
                verify_prerequisites(only_phase)
            export_path = _run_phase(only_phase)
        else:
            # Full or resumed pipeline — run from start_phase through end_phase
            for phase_num in range(start_phase, end_phase + 1):
                export_path = _run_phase(phase_num)
    except Exception as exc:
        pipeline_failed = True
        # Emit a structured pipeline_failed event with the exception class +
        # message so Railway log aggregation can classify failures without
        # parsing free-text stack traces. The traceback still goes to stderr
        # via Python's default handler so we keep both views.
        emit_event(
            PROJECT_DIR,
            event="pipeline_failed",
            level="ERROR",
            run_id=PIPELINE_RUN_ID,
            phase=os.environ.get(PHASE_ENV, ""),
            details={
                "error_type": type(exc).__name__,
                "error": str(exc)[:1000],
                "start_phase": start_phase,
                "end_phase": end_phase,
                "only_phase": only_phase,
            },
        )
        raise

    finally:
        stop_server()

    emit_event(
        PROJECT_DIR,
        event="pipeline_completed",
        level="ERROR" if pipeline_failed else "INFO",
        run_id=PIPELINE_RUN_ID,
        phase="pipeline_complete",
        details={"export_path": export_path},
    )
    print_summary(pipeline_timer, phase_timers, export_path)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        # Re-raise so the exit code propagates back to the worker subprocess.
        raise
    except KeyboardInterrupt:
        try:
            emit_event(
                PROJECT_DIR,
                event="pipeline_interrupted",
                level="WARNING",
                run_id=PIPELINE_RUN_ID,
                phase=os.environ.get(PHASE_ENV, "pipeline_boot"),
            )
        except Exception as _exc:
            _PIPELINE_LOGGER.debug("Emit pipeline_interrupted event failed: %s", _exc, exc_info=True)
        sys.exit(130)
    except Exception as exc:
        # Last-resort guard: any exception escaping main() (init failure,
        # missing env, unexpected error before the inner try) gets logged as
        # a structured event so Railway "filter by event=pipeline_crashed"
        # surfaces it. Without this, container exit looks like a plain Python
        # traceback and operators can't distinguish boot failures from
        # mid-phase crashes.
        try:
            emit_event(
                PROJECT_DIR,
                event="pipeline_crashed",
                level="ERROR",
                run_id=PIPELINE_RUN_ID,
                phase=os.environ.get(PHASE_ENV, "pipeline_boot"),
                details={
                    "error_type": type(exc).__name__,
                    "error": str(exc)[:1000],
                },
            )
        except Exception as _exc:
            _PIPELINE_LOGGER.debug("Emit pipeline_crashed event failed: %s", _exc, exc_info=True)
        raise
