"""Pipeline orchestration entrypoint.

This is the stable package entrypoint for the pipeline. It owns:
- CLI shell (parse_args, main, print_summary)
- Per-phase setup pattern wiring
- Phase dispatch table + dispatch_phase()
- Process-tracking signal handlers + module-level state

Historical note: the pipeline lifecycle code used to live in
``pipeline.legacy_runner``. B.2 slice 20 inverted the relationship —
this module is now the workhorse, and ``pipeline.legacy_runner`` is a
re-import shim retained for backwards compatibility with worker
spawns and any external tooling that imports ``pipeline.legacy_runner``.

Usage:
    python3 pipeline/orchestrator.py [--dry-run] [--phase N] [--through-phase N] [--resume]
"""

from __future__ import annotations

import os
import sys
from collections.abc import Sequence
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
ORCHESTRATOR_PATH = Path(__file__).resolve()

# Put the repo root on sys.path so pipeline imports resolve when this module
# is invoked as a script (`python pipeline/orchestrator.py …`).
_repo_root_str = str(REPO_ROOT)
if _repo_root_str not in sys.path:
    sys.path.insert(0, _repo_root_str)
# The legacy MORPHEUSWIRE_* env-var compat layer (core/env_compat.py) was
# retired in C.1 step 5 of docs/CLEANUP_PLAN.md. All readers now reference
# the canonical MORPHEUSWIRE_* names directly; the Railway dev env was
# scrubbed of legacy keys in C.1 step 4.



import argparse
import asyncio
import atexit
import hashlib
import json
import math
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
APP_DIR = Path(os.getenv("MORPHEUSWIRE_APP_ROOT", Path(__file__).resolve().parents[1])).resolve()
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))
# Skip dotenv loading when a parent process already handled it — otherwise
# override=True would clobber per-spawn overrides like MORPHEUSWIRE_PROJECTS_ROOT.
if not os.getenv("MORPHEUSWIRE_DOTENV_LOADED"):
    load_dotenv(APP_DIR / ".env")
    load_dotenv(APP_DIR / ".env.local", override=True)
    os.environ["MORPHEUSWIRE_DOTENV_LOADED"] = "1"


from media.ffmpeg_runner import run_ffmpeg, run_ffprobe
from media.paths import (
    frame_image_path,
    frame_video_path,
    video_clips_dir,
)
from core.project_paths import default_projects_root, project_template_root
from pipeline.llm.xai_client import (
    DEFAULT_REASONING_MODEL,
    DEFAULT_STAGE1_REASONING_MODEL,
    SyncXAIClient,
    build_prompt_cache_key,
    resolve_model_alias,
)
from pipeline.phases.phase_0_onboard import Phase0Context, run_phase_0
from pipeline.phases.phase_1_outline import Phase1OutlineContext, run_phase_1_outline
from pipeline.phases.phase_2_writer import Phase2WriterContext, run_phase_2_writer
from pipeline.phases.phase_3_graph import Phase3GraphContext, run_phase_3_graph
from pipeline.phases.phase_4_references import Phase4ReferencesContext, run_phase_4_references
from pipeline.phases.phase_5_frames import Phase5FramesContext, run_phase_5_frames
from pipeline.phase6_video_driver import Phase6VideoDriverContext
from pipeline.phases.phase_6_video import Phase6VideoContext, run_phase_6_video
from pipeline.phases.phase_7_export import Phase7ExportContext, run_phase_7_export
from pipeline import project_runtime_config as _project_runtime_config
from pipeline import quality_gates as _quality_gates
from pipeline import reporting as _pipeline_reporting
from pipeline import phase3_graph_builder as _phase3_graph_builder
from pipeline import phase3_graph_staleness as _phase3_graph_staleness
from pipeline import phase3_media_snapshot as _phase3_media_snapshot
from pipeline import phase3_postprocessing as _phase3_postprocessing
from pipeline import phase3_simplified_contract as _phase3_simplified_contract
from pipeline import phase5_frame_worker as _phase5_frame_worker
from pipeline import manifest_runtime as _manifest_runtime
from pipeline import manifest_language as _manifest_language
from pipeline import manifest_language_assembly as _manifest_language_assembly
from pipeline import phase1_blueprints as _phase1_blueprints
from pipeline import project_cover as _project_cover
from pipeline import phase6_dialogue_extension as _phase6_dialogue_extension
from pipeline import phase6_video_clips as _phase6_video_clips
from pipeline import phase6_video_driver as _phase6_video_driver
from pipeline import phase6_video_extension as _phase6_video_extension
from pipeline import phase6_video_media as _phase6_video_media
from pipeline import phase6_video_stitching as _phase6_video_stitching
from pipeline import phase6_video_transcription as _phase6_video_transcription
from pipeline import phase_reuse as _phase_reuse
from pipeline.cast_identity_quality import (
    is_aggregate_cast_identifier as _cast_is_aggregate_cast_identifier,
)
from core.morpheuswire_contracts import (
    creative_freedom_contract,
    default_dialogue_workflow,
    derive_frame_range_from_budget,
    derive_output_size_from_frame_budget,
    derive_output_size_label_from_frame_budget,
    minimum_scene_count_for_frame_budget,
)
from core.telemetry import PHASE_ENV, RUN_ID_ENV, emit_event, generate_run_id, with_run_context
from pipeline.kernel.workflow_ledger import create_local_workflow_ledger
from pipeline.graph.api import bind_correlation_id, install_correlation_log_filter
from pipeline.video_prompt_projection import build_video_request_projection, generate_video_prompt_projection
from pipeline import whisper_check as _whisper_check

# ---------------------------------------------------------------------------
# Process tracking & graceful shutdown
# ---------------------------------------------------------------------------
#
# State + leaf primitives moved to pipeline/runtime/processes.py per B.2
# slice 1 of docs/archive/B2_LEGACY_RUNNER_DRAIN_PLAN.md. _shutdown_handler stays
# here because it calls stop_server() (slice 5) and prints with the color
# constants; once those land it can follow.
from pipeline.runtime import processes as _proc_state
from pipeline.runtime.processes import (
    _active_procs,
    _register_proc,
    _unregister_proc,
    _with_repo_pythonpath,
)


def _shutdown_handler(signum, frame):
    """Handle Ctrl+C / SIGINT: kill all child processes, stop server, exit."""
    if _proc_state.is_shutting_down():
        # Second interrupt — force exit
        print(f"\n{RED}Force exit.{RESET}", flush=True)
        os._exit(1)

    _proc_state.set_shutting_down(True)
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

PROJECTS_DIR = Path(os.getenv("MORPHEUSWIRE_PROJECTS_ROOT", default_projects_root())).resolve()
PROJECT_DIR: Path | None = None  # Set in main() via --project
PROMPTS_DIR = APP_DIR / "agent_prompts"
SKILLS_DIR = APP_DIR / "pipeline" / "agent" / "skills"
SERVER_URL = os.getenv("SW_SERVER_URL", "http://localhost:8000").rstrip("/")
SERVER_SCRIPT = APP_DIR / "web" / "sidecar_app.py"
SKIP_SERVER_BOOT = str(os.getenv("MORPHEUSWIRE_SKIP_SERVER_BOOT") or "").strip().lower() in {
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
PHASE_1_MANIFEST_MODEL = resolve_model_alias(
    os.getenv("MORPHEUSWIRE_MANIFEST_AGENT_MODEL", "grok-latest"),
    task_hint="manifest_agent",
)
PHASE_1_MANIFEST_TEMPERATURE = float(os.getenv("MORPHEUSWIRE_MANIFEST_TEMPERATURE", "0.6"))
PHASE_1_MANIFEST_SKELETON_MAX_OUTPUT_TOKENS = int(
    # See phase_1_outline.py: DeepSeek reasoning model needs a high cap or the
    # large skeleton manifest JSON truncates mid-string. v4-flash allows 65536.
    os.getenv("MORPHEUSWIRE_MANIFEST_SKELETON_MAX_OUTPUT_TOKENS", "49152")
)
PHASE_1_MANIFEST_FRAME_MAX_OUTPUT_TOKENS = int(
    # See phase_1_outline.py: DeepSeek frame JSON truncated at 8000; raise headroom.
    os.getenv("MORPHEUSWIRE_MANIFEST_FRAME_MAX_OUTPUT_TOKENS", "16000")
)
PHASE_1_MANIFEST_FRAME_WORKERS = max(
    1, int(os.getenv("MORPHEUSWIRE_MANIFEST_FRAME_WORKERS", "6"))
)
PHASE_1_HEALER_MODEL = resolve_model_alias(
    os.getenv("MORPHEUSWIRE_STAGE1_HEALER_MODEL", "grok-latest"),
    task_hint="phase1_graph_healer",
)
REBUILD_GRAPH = False  # Set to True via --rebuild-graph flag to force Phase 3a parser to overwrite an existing narrative_graph.json (ops escape hatch; see docs/inspections/graph_state_persistence_2026-04-23.md §Fix 2).
MANIFEST_DOC_REL = Path("creative_output") / "manifest.md"


_manifest_agent_generate = _manifest_language._manifest_agent_generate

VIDEO_GEN_CONCURRENCY = max(1, int(os.getenv("MORPHEUSWIRE_VIDEO_CONCURRENCY", "2")))
VIDEO_REFINE_CONCURRENCY = max(1, int(os.getenv("MORPHEUSWIRE_VIDEO_REFINE_CONCURRENCY", "5")))
VIDEO_GEN_RETRIES = max(1, int(os.getenv("MORPHEUSWIRE_VIDEO_RETRIES", "3")))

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

AGENT_RUNNER_CMD = [sys.executable, "-m", "pipeline.agent.runner"]

LOGS_DIR: Path | None = None          # Set in main() after --project
PIPELINE_LOGS_DIR: Path | None = None  # Set in main() after --project
PIPELINE_RUN_ID = ""
LIVE_MODE = False
LIVE_ENV = "MORPHEUSWIRE_LIVE"


# Phase names for reporting
PHASE_NAMES = {
    0: "Onboard",
    1: "Hermetic Manifest",
    2: "Stage 2 node-REP Frame Contracts",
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
_PIPELINE_LOGGER = _logging.getLogger("morpheuswire-pipeline")
install_correlation_log_filter(_logging.getLogger())
_TRACE_CONTEXT_TOKENS = None
_INBOUND_CORRELATION_ID = str(os.getenv("MORPHEUSWIRE_CORRELATION_ID") or "").strip()
if _INBOUND_CORRELATION_ID:
    _TRACE_CONTEXT_TOKENS = bind_correlation_id(_INBOUND_CORRELATION_ID, "pipeline", trusted=True)

# Logging helpers + ANSI color constants + worker-stdout markers moved
# to pipeline/runtime/log.py per B.2 slice 2 of docs/archive/B2_LEGACY_RUNNER_DRAIN_PLAN.md.
# LIVE_MODE stays here because main() mutates the module-level constant via
# the --live CLI flag; live_log() reads that constant directly.
from pipeline.runtime.log import (
    BOLD,
    CYAN,
    DIM,
    GREEN,
    RED,
    RESET,
    YELLOW,
    _format_eta,
    _phase_label,
    _progress_eta_suffix,
    emit_checkpoint,
    emit_substage,
    fail,
    log,
    log_err,
    log_header,
    log_ok,
    log_warn,
)


def live_log(msg: str, color: str = CYAN) -> None:
    """Emit a console progress line only when live mode is enabled."""
    if LIVE_MODE:
        log(msg, color)


# ---------------------------------------------------------------------------
# Streaming subprocess helper
# ---------------------------------------------------------------------------
#
# Implementation moved to pipeline/runtime/streaming.py per B.2 slice 3 of
# docs/archive/B2_LEGACY_RUNNER_DRAIN_PLAN.md. Imports preserved at the original
# location so all phase-driver callsites continue to resolve unchanged.
from pipeline.runtime.streaming import _stream_subprocess, _stream_subprocess_windows


# ---------------------------------------------------------------------------
# Timing helpers
# ---------------------------------------------------------------------------
#
# Timer moved to pipeline/runtime/timer.py per B.2 slice 4 of
# docs/archive/B2_LEGACY_RUNNER_DRAIN_PLAN.md.
from pipeline.runtime.timer import Timer


# ---------------------------------------------------------------------------
# Server management
# ---------------------------------------------------------------------------
#
# Implementation moved to pipeline/runtime/server.py per B.2 slice 5 of
# docs/archive/B2_LEGACY_RUNNER_DRAIN_PLAN.md. Env-derived configuration
# (SW_SERVER_URL, MORPHEUSWIRE_SKIP_SERVER_BOOT, etc.) is resolved inside
# the new module; the few runtime values that depend on --project
# (LOGS_DIR, PROJECT_DIR, PIPELINE_RUN_ID) are passed as kwargs from
# main() at the start_server / wait_for_server callsites below.
from pipeline.runtime.server import (
    SERVER_POLL_INTERVAL,
    SERVER_SCRIPT,
    SERVER_START_TIMEOUT,
    SERVER_URL,
    SKIP_SERVER_BOOT,
    _server_already_running,
    start_server as _runtime_start_server,
    stop_server,
    wait_for_server as _runtime_wait_for_server,
)


def start_server(dry_run: bool) -> None:
    """Thin wrapper that supplies the runtime context from module globals."""
    _runtime_start_server(
        dry_run,
        project_dir=PROJECT_DIR,
        logs_dir=LOGS_DIR,
        run_id=PIPELINE_RUN_ID,
    )


def wait_for_server(dry_run: bool) -> None:
    """Thin wrapper that supplies the runtime context from module globals."""
    _runtime_wait_for_server(dry_run, logs_dir=LOGS_DIR)


# ---------------------------------------------------------------------------
# Manifest helpers
# ---------------------------------------------------------------------------
#
# The thin wrappers around _manifest_runtime were retired in B.2 slice 6 per
# docs/archive/B2_LEGACY_RUNNER_DRAIN_PLAN.md. main() now calls
# _manifest_runtime.setup_manifest_runtime(...) once at boot, after which the
# public no-arg API (read_manifest / write_manifest / block_phase /
# advance_phase / mark_project_complete) is re-exported below for the ~38
# phase-driver callsites still inside this module.
from pipeline.manifest_runtime import (
    advance_phase,
    block_phase,
    mark_project_complete,
    read_manifest,
    write_manifest,
)

MANIFEST_PATH: Path | None = None  # Set in main() after --project


# ---------------------------------------------------------------------------
# Phase report saving
# ---------------------------------------------------------------------------

# save_phase_report / collect_files_in / print_file_summary moved to
# pipeline.runtime.phase_reports per B.2 slice 19. main() calls
# setup_phase_reports(...) at boot. Re-exported below for backwards compat.
from pipeline.runtime.phase_reports import (  # noqa: E402
    collect_files_in,
    print_file_summary,
    save_phase_report,
)


# ---------------------------------------------------------------------------
# Prompt caching: include expansion + shared conventions deployment
# ---------------------------------------------------------------------------
#
# _expand_includes / run_agent / check_agent_result / _agent_cache_family /
# _agent_prompt_cache_key moved to pipeline/runtime/agent_invoker.py per
# B.2 slice 10. main() calls setup_agent_invoker(project_dir=...) at boot.
from pipeline.runtime import agent_invoker as _agent_invoker
from pipeline.runtime.agent_invoker import (
    _agent_cache_family,
    _agent_prompt_cache_key,
    _expand_includes,
    check_agent_result,
    run_agent,
)


# _deploy_shared_conventions / _resolve_report_template /
# _deploy_project_reporting_assets / _run_project_report moved to
# pipeline.runtime.phase_reports per B.2 slice 19.
from pipeline.runtime.phase_reports import (  # noqa: E402
    _deploy_project_reporting_assets,
    _deploy_shared_conventions,
    _resolve_report_template,
    _run_project_report,
)




# _run_phase_3_postprocessing + _reconcile_scene_cast_presence moved to
# pipeline.phases.phase_3_graph per B.2 slice 15 follow-up.

# ---------------------------------------------------------------------------
# Verification + quality-gate helpers
# ---------------------------------------------------------------------------
#
# Definitions moved to pipeline/quality_gates.py per B.2 slice 7 of
# docs/archive/B2_LEGACY_RUNNER_DRAIN_PLAN.md. Imports preserved at the original
# location so all phase-driver callsites continue to resolve unchanged.
from pipeline.quality_gates import (
    MAX_QUALITY_RETRIES,
    QUALITY_GATES,
    _dedupe_issues,
    _phase2_node_rep_json_issues,
    quality_gate_phase_1,
    quality_gate_phase_2,
    quality_gate_phase_3,
    quality_gate_phase_4,
    quality_gate_phase_5,
    run_quality_gate,
    verify_files,
)


def _resolve_regen_image_size(prompt_data: dict, *, prompt_file: Path) -> str:
    return _project_runtime_config.resolve_regen_image_size(
        prompt_data,
        prompt_file=prompt_file,
        warn=log_warn,
    )


# list_dir_files moved to pipeline.runtime.phase_reports per B.2 slice 19.
from pipeline.runtime.phase_reports import list_dir_files  # noqa: E402


# detect_resume_phase + verify_prerequisites + _assemble_creative_output_from_drafts
# wrappers retired in B.2 slice 8 — phase_reuse already owns the implementations;
# callsites in main() and the phase-1 recovery branch now invoke _phase_reuse /
# _manifest_language_assembly directly.

_phase_1_reuse_issues = _phase_reuse.phase_1_reuse_issues
_phase_2_reuse_issues = _phase_reuse.phase_2_reuse_issues
_phase_3_outputs_cover_scene_drafts = _phase_reuse.phase_3_outputs_cover_scene_drafts
_phase_3_reuse_issues = _phase_reuse.phase_3_reuse_issues
_phase_4_reuse_issues = _phase_reuse.phase_4_reuse_issues
_phase_5_reuse_issues = _phase_reuse.phase_5_reuse_issues
_phase_6_reuse_issues = _phase_reuse.phase_6_reuse_issues


def _phase_reuse_status(phase_num: int, project_dir: Path) -> tuple[bool, list[str]]:
    return _phase_reuse.phase_reuse_status(
        phase_num,
        project_dir,
        log_warn=log_warn,
    )


# ---------------------------------------------------------------------------
# Phase 1 helpers
# ---------------------------------------------------------------------------

_detect_scene_numbers_from_skeleton = _phase_reuse.detect_scene_numbers_from_skeleton
_detect_existing_scene_drafts = _phase_reuse.detect_existing_scene_drafts
_scan_phase_1_state = _phase_reuse.scan_phase_1_state


# Stage 1 frame-blueprint helpers live in pipeline.phase1_blueprints.
_phase1_blueprints.PHASE_1_HEALER_MODEL = PHASE_1_HEALER_MODEL
_phase_1_min_scene_count = _phase1_blueprints._phase_1_min_scene_count
_phase_1_scene_map_count = _phase1_blueprints._phase_1_scene_map_count
_phase_1_skeleton_issues = _phase1_blueprints._phase_1_skeleton_issues
_phase1_frame_cast_ids = _phase1_blueprints._phase1_frame_cast_ids
_parse_phase1_assignment_map = _phase1_blueprints._parse_phase1_assignment_map
_phase1_cast_ids_from_csv = _phase1_blueprints._phase1_cast_ids_from_csv
_phase1_structured_cast_references_from_fields = _phase1_blueprints._phase1_structured_cast_references_from_fields
_phase1_assignment_string = _phase1_blueprints._phase1_assignment_string
_phase1_token = _phase1_blueprints._phase1_token
_phase1_normalize_screen_position = _phase1_blueprints._phase1_normalize_screen_position
_phase1_normalize_facing = _phase1_blueprints._phase1_normalize_facing
_phase1_normalize_eye_direction = _phase1_blueprints._phase1_normalize_eye_direction
_phase1_normalize_frame_role = _phase1_blueprints._phase1_normalize_frame_role
_phase1_normalize_posture = _phase1_blueprints._phase1_normalize_posture
_phase1_normalize_frame_map = _phase1_blueprints._phase1_normalize_frame_map
_phase1_parse_frame_body = _phase1_blueprints._phase1_parse_frame_body
_phase1_normalize_frame_body = _phase1_blueprints._phase1_normalize_frame_body
_sync_phase1_frame_count_state = _phase1_blueprints._sync_phase1_frame_count_state
_phase1_normalize_frame_blueprints = _phase1_blueprints._phase1_normalize_frame_blueprints
_phase1_frame_issue_targets = _phase1_blueprints._phase1_frame_issue_targets
_phase1_frame_lines_for_targets = _phase1_blueprints._phase1_frame_lines_for_targets
_phase1_parse_healer_json = _phase1_blueprints._phase1_parse_healer_json
_phase1_rebuild_frame_line = _phase1_blueprints._phase1_rebuild_frame_line
_phase1_apply_healer_payload = _phase1_blueprints._phase1_apply_healer_payload
_phase1_run_frame_state_healer = _phase1_blueprints._phase1_run_frame_state_healer
_phase1_frame_blueprint_issues = _phase1_blueprints._phase1_frame_blueprint_issues
_phase1_valid_scene_map_items = _phase1_blueprints._phase1_valid_scene_map_items
_phase1_allocated_scene_frame_counts = _phase1_blueprints._phase1_allocated_scene_frame_counts
_slug_id = _phase1_blueprints._slug_id
_compact_name = _phase1_blueprints._compact_name
_parse_pipe_tag_fields = _phase1_blueprints._parse_pipe_tag_fields
_parse_slash_tag_fields = _phase1_blueprints._parse_slash_tag_fields
_phase1_block_after_tag = _phase1_blueprints._phase1_block_after_tag
_merge_phase1_tag_fields = _phase1_blueprints._merge_phase1_tag_fields
_phase1_ids_for_tag = _phase1_blueprints._phase1_ids_for_tag
_synthetic_phase1_cast_tag = _phase1_blueprints._synthetic_phase1_cast_tag
_synthetic_phase1_location_tags = _phase1_blueprints._synthetic_phase1_location_tags
_phase1_scene_mood = _phase1_blueprints._phase1_scene_mood
_phase1_scene_int_ext = _phase1_blueprints._phase1_scene_int_ext
_phase1_props_for_scene = _phase1_blueprints._phase1_props_for_scene
_phase1_tag_value = _phase1_blueprints._phase1_tag_value
_safe_int = _phase1_blueprints._safe_int
_phase1_frame_cast_maps = _phase1_blueprints._phase1_frame_cast_maps
_phase1_frame_cast_state_maps = _phase1_blueprints._phase1_frame_cast_state_maps
_phase_1_repair_skeleton_from_scene_map = _phase1_blueprints._phase_1_repair_skeleton_from_scene_map


_phase_reuse.PROJECTS_DIR = PROJECTS_DIR
_normalized_onboarding_signature = _phase_reuse.normalized_onboarding_signature
_find_phase_1_reuse_candidate = lambda project_dir: _phase_reuse.find_phase_1_reuse_candidate(
    project_dir,
    projects_dir=PROJECTS_DIR,
)
_restore_phase_1_from_matching_project = lambda project_dir: _phase_reuse.restore_phase_1_from_matching_project(
    project_dir,
    projects_dir=PROJECTS_DIR,
)



# Manifest-language helpers live in pipeline.manifest_language. These local
# aliases set the manifest-language module's runtime state from this
# orchestrator's resolved env-derived config (prompts dir, manifest model,
# log functions, etc.) at module-import time. The Phase 1 driver in
# pipeline.phases.phase_1_outline reads from manifest_language directly.
_manifest_language.PROMPTS_DIR = PROMPTS_DIR
_manifest_language.MANIFEST_DOC_REL = MANIFEST_DOC_REL
_manifest_language.PHASE_1_MANIFEST_MODEL = PHASE_1_MANIFEST_MODEL
_manifest_language.PHASE_1_MANIFEST_TEMPERATURE = PHASE_1_MANIFEST_TEMPERATURE
_manifest_language.log = log
_manifest_language.log_warn = log_warn
_single_manifest_mode_enabled = _manifest_language._single_manifest_mode_enabled
_manifest_doc_path = _manifest_language._manifest_doc_path
_manifest_gate_norm_key = _manifest_language._manifest_gate_norm_key
_manifest_canonical_key = _manifest_language._manifest_canonical_key
_manifest_tolerant_marker_line = _manifest_language._manifest_tolerant_marker_line
_canonicalize_manifest_language = _manifest_language._canonicalize_manifest_language
_manifest_gate_entity_id = _manifest_language._manifest_gate_entity_id
_manifest_gate_field = _manifest_language._manifest_gate_field
_manifest_expand_mode_b_sections = _manifest_language._manifest_expand_mode_b_sections
_manifest_contract_issues = _manifest_language._manifest_contract_issues
_manifest_document_issues = _manifest_language._manifest_document_issues
_manifest_issue_line_number = _manifest_language._manifest_issue_line_number
_manifest_block_spans = _manifest_language._manifest_block_spans
_manifest_cleanup_ledger_text = _manifest_language._manifest_cleanup_ledger_text
_manifest_cleanup_agent_generate = _manifest_language._manifest_cleanup_agent_generate
_manifest_validate_cleanup_block = _manifest_language._manifest_validate_cleanup_block
_manifest_run_canonical_cleanup_wave = _manifest_language._manifest_run_canonical_cleanup_wave
_manifest_repair_display_name = _manifest_language._manifest_repair_display_name
_manifest_repair_context_snippets = _manifest_language._manifest_repair_context_snippets
_manifest_repair_summary = _manifest_language._manifest_repair_summary
_manifest_repair_closure = _manifest_language._manifest_repair_closure
_manifest_doc_ready = _manifest_language._manifest_doc_ready
_strip_manifest_response_fences = _manifest_language._strip_manifest_response_fences
_manifest_strip_source_anchor_lines = _manifest_language._manifest_strip_source_anchor_lines
_manifest_remove_frame_blocks = _manifest_language._manifest_remove_frame_blocks
_manifest_extract_beat_blocks = _manifest_language._manifest_extract_beat_blocks
_manifest_find_anchor_position = _manifest_language._manifest_find_anchor_position
_manifest_source_slices_for_beats = _manifest_language._manifest_source_slices_for_beats
_manifest_allocate_frame_targets = _manifest_language._manifest_allocate_frame_targets
_manifest_sanitize_frame_output = _manifest_language._manifest_sanitize_frame_output
_manifest_frame_block_count = _manifest_language._manifest_frame_block_count
_manifest_cast_state_index = _manifest_language._manifest_cast_state_index
_manifest_resolve_cast_reference = _manifest_language._manifest_resolve_cast_reference
_manifest_rewrite_cast_field_line = _manifest_language._manifest_rewrite_cast_field_line
_manifest_sanitize_contextual_fields = _manifest_language._manifest_sanitize_contextual_fields
_manifest_stitch_frame_outputs = _manifest_language._manifest_stitch_frame_outputs
_manifest_renumber_frames = _manifest_language._manifest_renumber_frames
_read_manifest_agent_source_inputs = _manifest_language._read_manifest_agent_source_inputs
_manifest_visual_reference_inputs = _manifest_language._manifest_visual_reference_inputs
_manifest_visual_reference_fingerprint = _manifest_language._manifest_visual_reference_fingerprint


# Phase driver re-exports — orchestrator dispatch resolves these via
# getattr(legacy_runner, name); per-slice moves landed in B.2 slices
# 12 / 13 / 14 / 15 / 16 / 17 / 18.
from pipeline.phases.phase_0_onboard import phase_0_verify  # noqa: E402
from pipeline.phases.phase_1_outline import (  # noqa: E402
    phase_1_creative_outline,
    phase_1_manifest_agent,
    phase_1_narrative,
)
from pipeline.phases.phase_2_writer import (  # noqa: E402
    phase_2_creative_writer_rep,
)
from pipeline.phases.phase_3_graph import (  # noqa: E402
    _phase_3a_build_or_resume_graph,
    phase_3_graphing,
)
from pipeline.phases.phase_4_references import (  # noqa: E402
    phase_4_reference_image_populate,
)
from pipeline.phases.phase_5_frames import (  # noqa: E402
    phase_5_frame_generation,
)
# tests/test_phase6_video_extension.py exercises the legacy_runner wrapper —
# re-export _build_transcript_dialogue_extension_plan so the test contract
# continues to hold against the moved implementation.
from pipeline.phases.phase_6_video import (  # noqa: E402
    _build_transcript_dialogue_extension_plan,
    phase_6_video_generation,
)
from pipeline.phases.phase_7_export import (  # noqa: E402
    phase_7_video_export,
)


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
        description="Morpheus Wire -- Headless Pipeline Runner"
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
        help="Legacy model override; normalized to grok-latest by the runtime.",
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
        DEFAULT_MODEL = resolve_model_alias(args.model, task_hint="legacy_runner_cli")
        log(f"Model override: {DEFAULT_MODEL}")

    # Resolve project directory.
    # The hosted worker layout puts each project under <root>/<user_uuid>/<project_id>,
    # and the supervising worker stamps the absolute path on PROJECT_DIR. Honour
    # that env when present so multi-user local-dev / hosted runs land on the
    # same path the gateway/sidecar wrote, and only fall back to <root>/<project_id>
    # when no caller has staged a full path (CLI / scripted runs).
    project_dir_env = (os.environ.get("PROJECT_DIR") or "").strip()
    if project_dir_env:
        PROJECT_DIR = Path(project_dir_env).resolve()
    else:
        PROJECT_DIR = PROJECTS_DIR / args.project
    if not PROJECT_DIR.exists():
        fail(f"Project not found: {PROJECT_DIR}\n"
             f"Create one with: python3 scripts/create_project.py --name 'My Story' --id {args.project}")
    MANIFEST_PATH = PROJECT_DIR / "project_manifest.json"
    LOGS_DIR = PROJECT_DIR / "logs"
    PIPELINE_LOGS_DIR = LOGS_DIR / "pipeline"
    log(f"Using project: {PROJECT_DIR}")
    # Default-on observability from the very first LLM call: phases 1-2 author
    # BEFORE any GraphStore exists (the store's __init__ is the other choke
    # point), so arm the prompt trace + continuity contact log here where the
    # project dir is first known. Env overrides still win inside each recorder.
    try:
        from pipeline.llm._prompt_trace import set_default_trace_dir
        from observability.continuity_report import set_default_report_dir

        set_default_trace_dir(LOGS_DIR)
        set_default_report_dir(LOGS_DIR)
    except Exception:  # noqa: BLE001 - observability never breaks the run
        pass

    _manifest_runtime.setup_manifest_runtime(
        manifest_path=MANIFEST_PATH,
        project_dir=PROJECT_DIR,
        log_warn=log_warn,
        log_ok=log_ok,
        debug=_PIPELINE_LOGGER.debug,
    )
    from pipeline.runtime import phase_reports as _phase_reports  # noqa: E402
    _phase_reports.setup_phase_reports(
        projects_dir=PROJECTS_DIR,
        app_dir=APP_DIR,
        logs_dir=PIPELINE_LOGS_DIR,
        phase_names=PHASE_NAMES,
    )
    _agent_invoker.setup_agent_invoker(project_dir=PROJECT_DIR)
    from pipeline.phases import phase_0_onboard as _phase_0_onboard  # noqa: E402
    _phase_0_onboard.setup_phase_0(project_dir=PROJECT_DIR, manifest_path=MANIFEST_PATH)
    from pipeline.phases import phase_2_writer as _phase_2_writer  # noqa: E402
    _phase_2_writer.setup_phase_2(
        project_dir=PROJECT_DIR,
        save_phase_report_fn=save_phase_report,
    )

    PIPELINE_RUN_ID = os.environ.get(RUN_ID_ENV) or generate_run_id()
    os.environ[RUN_ID_ENV] = PIPELINE_RUN_ID
    os.environ[PHASE_ENV] = "pipeline_boot"
    os.environ[LIVE_ENV] = "1" if LIVE_MODE else "0"
    log(f"Run ID: {PIPELINE_RUN_ID}")

    from pipeline.phases import phase_5_frames as _phase_5_frames  # noqa: E402
    _phase_5_frames.setup_phase_5(
        project_dir=PROJECT_DIR,
        skills_dir=SKILLS_DIR,
        pipeline_run_id=PIPELINE_RUN_ID,
        save_phase_report_fn=save_phase_report,
        run_project_report_fn=_run_project_report,
        list_dir_files_fn=list_dir_files,
    )
    from pipeline.phases import phase_3_graph as _phase_3_graph  # noqa: E402
    _phase_3_graph.setup_phase_3(
        project_dir=PROJECT_DIR,
        skills_dir=SKILLS_DIR,
        app_dir=APP_DIR,
        pipeline_run_id=PIPELINE_RUN_ID,
        rebuild_graph=bool(REBUILD_GRAPH),
        save_phase_report_fn=save_phase_report,
        list_dir_files_fn=list_dir_files,
        run_project_report_fn=_run_project_report,
    )
    from pipeline.phases import phase_4_references as _phase_4_references  # noqa: E402
    _phase_4_references.setup_phase_4(
        project_dir=PROJECT_DIR,
        manifest_path=MANIFEST_PATH,
        skills_dir=SKILLS_DIR,
        pipeline_run_id=PIPELINE_RUN_ID,
        save_phase_report_fn=save_phase_report,
        run_project_report_fn=_run_project_report,
        list_dir_files_fn=list_dir_files,
        collect_files_in_fn=collect_files_in,
    )
    from pipeline.phases import phase_7_export as _phase_7_export  # noqa: E402
    _phase_7_export.setup_phase_7(
        project_dir=PROJECT_DIR,
        save_phase_report_fn=save_phase_report,
    )
    from pipeline.phases import phase_6_video as _phase_6_video  # noqa: E402
    _phase_6_video.setup_phase_6(
        project_dir=PROJECT_DIR,
        manifest_path=MANIFEST_PATH,
        skills_dir=SKILLS_DIR,
        pipeline_run_id=PIPELINE_RUN_ID,
        save_phase_report_fn=save_phase_report,
        list_dir_files_fn=list_dir_files,
        live_log_fn=live_log,
    )

    def _skeleton_only_mode_getter() -> bool:
        return SKELETON_ONLY_MODE

    def _skeleton_only_mode_setter(value: bool) -> None:
        global SKELETON_ONLY_MODE
        SKELETON_ONLY_MODE = value

    from pipeline.phases import phase_1_outline as _phase_1_outline  # noqa: E402
    _phase_1_outline.setup_phase_1(
        project_dir=PROJECT_DIR,
        prompts_dir=PROMPTS_DIR,
        save_phase_report_fn=save_phase_report,
        list_dir_files_fn=list_dir_files,
        skeleton_only_mode_getter=_skeleton_only_mode_getter,
        skeleton_only_mode_setter=_skeleton_only_mode_setter,
    )

    # Admin Console attribution — set the ContextVar from the env vars the
    # worker planted on this subprocess (MORPHEUSWIRE_CURRENT_*). xAI calls
    # made from this main thread will read project/user/team from here;
    # ThreadPoolExecutor workers (Phase 3/4 fan-outs) don't inherit the
    # ContextVar and instead rely on the same env vars via the fallback
    # in pipeline.llm.xai_client._track_xai_usage.
    try:
        from core.usage_tracking import install_usage_tracker, set_current_context
        set_current_context(
            project_id=(os.environ.get("MORPHEUSWIRE_CURRENT_PROJECT_ID") or args.project) or None,
            user_id=(os.environ.get("MORPHEUSWIRE_CURRENT_USER_ID") or os.environ.get("MORPHEUSWIRE_OWNER_USER_ID")) or None,
            team_id=os.environ.get("MORPHEUSWIRE_CURRENT_TEAM_ID") or None,
            run_id=os.environ.get("MORPHEUSWIRE_CURRENT_RUN_ID") or PIPELINE_RUN_ID,
            phase=os.environ.get("MORPHEUSWIRE_CURRENT_PHASE") or os.environ.get("MORPHEUSWIRE_PHASE") or "pipeline_boot",
        )
        # Orchestrator is a short-lived subprocess: install the drain loop so
        # token_usage rows actually flush to Supabase (and Admin Console cost
        # panels) instead of dying with the process when only create_task is used.
        install_usage_tracker()
    except Exception as _exc:
        _PIPELINE_LOGGER.warning("Usage tracking context setup failed: %s", _exc, exc_info=True)

    # Location spectrum + solid-lit previs + frame cam packing standards.
    # Applied once at boot so Phase 4/5 and handlers share the same defaults
    # after deploy to dev without requiring operator env flags.
    try:
        from pipeline.spatial.runtime_defaults import ensure_pipeline_visual_standards

        _std = ensure_pipeline_visual_standards()
        log(
            "Visual standards: "
            f"grid={_std.get('MORPHEUSWIRE_LOCATION_GRID_MODE')} "
            f"loc_previs={_std.get('MORPHEUSWIRE_LOCATION_PREVIS')} "
            f"density={_std.get('MORPHEUSWIRE_LOCATION_PROMPT_DENSITY')} "
            f"spatial={_std.get('MORPHEUSWIRE_SPATIAL_BACKEND')}"
        )
    except Exception as _exc:
        _PIPELINE_LOGGER.warning("Visual standards setup failed: %s", _exc, exc_info=True)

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

    # Local-first shadow ledger.  This never participates in claims or leases;
    # pipeline_jobs remains the sole execution authority.  The UI-side local
    # launcher sets MORPHEUSWIRE_WORKFLOW_LEDGER=shadow by default, while
    # direct/hosted runs remain opt-in through the exact three-value flag.
    workflow_ledger = create_local_workflow_ledger(
        PROJECT_DIR,
        run_id=PIPELINE_RUN_ID,
        project_id=(os.environ.get("MORPHEUSWIRE_CURRENT_PROJECT_ID") or args.project),
    )
    if workflow_ledger is not None and not workflow_ledger.safe_start_run(
        dry_run=dry_run,
        start_phase=only_phase if only_phase is not None else 0,
        end_phase=only_phase if only_phase is not None else (7 if through_phase is None else through_phase),
        only_phase=only_phase,
        job_id=os.environ.get("MORPHEUSWIRE_CURRENT_RUN_ID", ""),
        metadata={
            "resume": bool(args.resume),
            "skeletonOnly": bool(SKELETON_ONLY_MODE),
            "live": bool(LIVE_MODE),
        },
    ):
        workflow_ledger = None

    # Start and verify server (needed even for single-phase runs -- pipeline skills call it)
    try:
        start_server(dry_run)
        wait_for_server(dry_run)
    except BaseException as exc:
        if workflow_ledger is not None:
            workflow_ledger.safe_finish_run(
                status="failed",
                duration_seconds=pipeline_timer.elapsed(),
                error=exc,
            )
            workflow_ledger.safe_export_report()
        raise

    export_path: str | None = None

    # Determine starting/ending phases
    start_phase = 0
    if args.resume:
        start_phase = _phase_reuse.detect_resume_phase(
            read_manifest(),
            project_dir=PROJECT_DIR,
            phase_reuse_status_fn=_phase_reuse_status,
            log_warn=log_warn,
        )
        if through_phase is not None and start_phase > through_phase:
            log_ok(f"Phases through {through_phase} are already complete — nothing to resume.")
            if workflow_ledger is not None:
                workflow_ledger.safe_update_run_scope(
                    start_phase=start_phase,
                    end_phase=through_phase,
                    only_phase=only_phase,
                )
                workflow_ledger.safe_finish_run(
                    status="skipped",
                    duration_seconds=pipeline_timer.elapsed(),
                    metadata={"reason": "requested_phases_already_complete"},
                )
                workflow_ledger.safe_export_report()
            stop_server()
            return
        if start_phase >= 8:
            log_ok("All phases already complete — nothing to resume.")
            if workflow_ledger is not None:
                workflow_ledger.safe_update_run_scope(
                    start_phase=start_phase,
                    end_phase=7,
                    only_phase=only_phase,
                )
                workflow_ledger.safe_finish_run(
                    status="skipped",
                    duration_seconds=pipeline_timer.elapsed(),
                    metadata={"reason": "pipeline_already_complete"},
                )
                workflow_ledger.safe_export_report()
            stop_server()
            return
        log(f"Resuming from phase {start_phase} ({PHASE_NAMES.get(start_phase, '?')})")
    end_phase = 7 if through_phase is None else through_phase
    if workflow_ledger is not None:
        workflow_ledger.safe_update_run_scope(
            start_phase=only_phase if only_phase is not None else start_phase,
            end_phase=only_phase if only_phase is not None else end_phase,
            only_phase=only_phase,
        )

    def _run_phase(n: int) -> str | None:
        """Run phase n. Returns export path for phase 7, else None."""
        phase_label = _phase_label(n)
        os.environ[PHASE_ENV] = phase_label
        # Keep usage-context phase in lockstep so token_usage.metadata.phase
        # (and Admin Console cost-by-stage) attribute to the live phase, not
        # the boot-time "pipeline_boot" sticky value.
        try:
            from core.usage_tracking import set_current_context
            set_current_context(phase=phase_label)
        except Exception:
            pass
        ledger_stage = (
            workflow_ledger.safe_begin_stage(
                n,
                metadata={
                    "telemetryPhase": phase_label,
                    "dryRun": bool(dry_run),
                    "onlyPhase": only_phase,
                },
            )
            if workflow_ledger is not None
            else None
        )

        def _commit_stage_2_handoff() -> None:
            if dry_run or n != 2:
                return
            if workflow_ledger is None or ledger_stage is None:
                if os.getenv("MORPHEUSWIRE_STAGE_CONTRACTS_REQUIRED") == "1":
                    raise RuntimeError(
                        "Stage 2 transactional commit requires MORPHEUSWIRE_WORKFLOW_LEDGER=shadow"
                    )
                return
            from pipeline.kernel.transactional_stage import commit_existing_stage_outputs

            commit = commit_existing_stage_outputs(workflow_ledger, ledger_stage)
            log_ok(
                "Stage 2 transaction committed: "
                f"fence={commit.fence_version}, artifacts={len(commit.artifacts)}, "
                f"contract={commit.contract_hash[:12]}"
            )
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
                    if n == 2 and not dry_run:
                        from pipeline.contracts.stage2_bundle import publish_stage2_bundle

                        bundle = publish_stage2_bundle(PROJECT_DIR, run_id=PIPELINE_RUN_ID)
                        log_ok(
                            "Published Stage 2 handoff before reuse: "
                            f"contract={bundle.stage_contract_hash[:12]}"
                        )
                        _commit_stage_2_handoff()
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
                    if workflow_ledger is not None:
                        workflow_ledger.safe_finish_stage(
                            ledger_stage,
                            status="skipped",
                            skip_reason="existing_outputs_reusable",
                            issues=[],
                        )
                        workflow_ledger.safe_export_report()
                    return None
                log_warn(
                    f"Re-running phase {n} to heal incomplete artifacts: "
                    + "; ".join(issues[:3])
                )
            from pipeline import orchestrator as _pipeline_orchestrator

            result = _pipeline_orchestrator.dispatch_phase(
                sys.modules[__name__],
                n,
                dry_run=dry_run,
                phase_timers=phase_timers,
            )
            _commit_stage_2_handoff()
            if n == 2 and not dry_run:
                # The project lifecycle marker advances only after the fenced,
                # content-addressed Stage 2 commit is authoritative.
                advance_phase(2, 3, dry_run)
            if n == 7:
                if workflow_ledger is not None:
                    workflow_ledger.safe_finish_stage(
                        ledger_stage,
                        status="completed",
                        issues=[],
                        diagnostics={"exportPath": result},
                    )
                    workflow_ledger.safe_export_report()
                emit_event(
                    PROJECT_DIR,
                    event="phase_completed",
                    run_id=PIPELINE_RUN_ID,
                    phase=phase_label,
                    details={"phase_number": n, "phase_name": PHASE_NAMES.get(n, str(n))},
                )
                return result
        except BaseException as exc:
            if workflow_ledger is not None:
                workflow_ledger.safe_finish_stage(
                    ledger_stage,
                    status="failed",
                    error=exc,
                )
                workflow_ledger.safe_export_report()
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

        quality_issues: list[str] = []
        if not dry_run and n in (1, 2, 3, 4, 5, 6) and not (SKELETON_ONLY_MODE and n == 1):
            try:
                reusable, quality_issues = _phase_reuse_status(n, PROJECT_DIR)
                if reusable:
                    quality_issues = []
            except Exception as exc:
                quality_issues = [f"post-stage quality check failed: {type(exc).__name__}: {exc}"]
        if workflow_ledger is not None:
            workflow_ledger.safe_finish_stage(
                ledger_stage,
                status="completed",
                issues=quality_issues,
            )
            workflow_ledger.safe_export_report()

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
                def _prereq_schedule_sync(project_dir: Path, reason: str) -> None:
                    try:
                        from persistence.runtime import schedule_manifest_sync

                        schedule_manifest_sync(project_dir, reason=reason)
                    except Exception as exc:
                        _PIPELINE_LOGGER.warning(
                            "Manifest sync on prerequisite heal failed: %s",
                            exc,
                            exc_info=True,
                        )

                _phase_reuse.verify_prerequisites(
                    only_phase,
                    project_dir=PROJECT_DIR,
                    manifest_path=MANIFEST_PATH,
                    phase_reuse_status_fn=_phase_reuse_status,
                    fail_fn=fail,
                    log_warn=log_warn,
                    log_ok=log_ok,
                    schedule_manifest_sync=_prereq_schedule_sync,
                )
            export_path = _run_phase(only_phase)
        else:
            # Full or resumed pipeline — run from start_phase through end_phase
            for phase_num in range(start_phase, end_phase + 1):
                export_path = _run_phase(phase_num)
    except BaseException as exc:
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
        if workflow_ledger is not None:
            workflow_ledger.safe_finish_run(
                status="failed",
                duration_seconds=pipeline_timer.elapsed(),
                error=exc,
                metadata={"startPhase": start_phase, "endPhase": end_phase, "onlyPhase": only_phase},
            )
            workflow_ledger.safe_export_report()
        raise

    finally:
        stop_server()

    # Only reachable on success — the failure path emits `pipeline_failed`
    # above and re-raises, so this event is always INFO.
    emit_event(
        PROJECT_DIR,
        event="pipeline_completed",
        run_id=PIPELINE_RUN_ID,
        phase="pipeline_complete",
        details={
            "export_path": export_path,
            # Phase-by-phase wall-clock breakdown, persisted so it lands in
            # Supabase pipeline_events (and local project logs) instead of
            # only ever being visible in the console print_summary() below.
            # Timer itself is unchanged (pipeline/runtime/timer.py) -- this
            # just captures the same numbers this call already had on hand.
            "total_duration_seconds": round(pipeline_timer.elapsed(), 2),
            "phase_durations_seconds": {
                phase: round(t.elapsed(), 2) for phase, t in phase_timers.items()
            },
        },
    )
    if workflow_ledger is not None:
        workflow_ledger.safe_finish_run(
            status="completed",
            duration_seconds=pipeline_timer.elapsed(),
            metadata={"exportPath": export_path},
        )
        workflow_ledger.safe_export_report()
    print_summary(pipeline_timer, phase_timers, export_path)



PHASE_DISPATCH: dict[int, str] = {
    0: "phase_0_verify",
    1: "phase_1_creative_outline",
    2: "phase_2_creative_writer_rep",
    3: "phase_3_graphing",
    4: "phase_4_reference_image_populate",
    5: "phase_5_frame_generation",
    6: "phase_6_video_generation",
    7: "phase_7_video_export",
}


def dispatch_phase(
    runner,
    phase_number: int,
    *,
    dry_run: bool,
    phase_timers: dict,
):
    """Dispatch one pipeline phase through the current runner dependency provider."""
    function_name = PHASE_DISPATCH.get(phase_number)
    if function_name is None:
        raise ValueError(f"Unsupported pipeline phase: {phase_number}")
    phase_fn = getattr(runner, function_name)
    if phase_number == 0:
        phase_fn(dry_run)
        return None
    return phase_fn(dry_run, phase_timers)


def _drain_persistence_on_exit() -> None:
    """Drain the persistence background loop so in-flight graph/manifest snapshot
    syncs finish before the interpreter tears the loop down. Without this, a
    direct orchestrator run (which, unlike the worker, never called
    shutdown_persistence) closed the bg loop mid-await, raising
    'RuntimeError: Event loop is closed' once per pending sync. Fail-safe."""
    try:
        from persistence.runtime import shutdown_persistence

        shutdown_persistence()
    except Exception as _exc:  # noqa: bare-except-ok - teardown must never raise
        _PIPELINE_LOGGER.warning("persistence drain on exit failed: %s", _exc, exc_info=True)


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
            _PIPELINE_LOGGER.warning("Emit pipeline_interrupted event failed: %s", _exc, exc_info=True)
        sys.exit(130)
    except Exception as exc:
        # Last-resort guard: any exception escaping main() (init failure,
        # missing env, unexpected error before the inner try) gets logged
        # as a structured event so Railway "filter by event=pipeline_crashed"
        # surfaces it. Without this, container exit looks like a plain
        # Python traceback and operators can't distinguish boot failures
        # from mid-phase crashes.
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
            _PIPELINE_LOGGER.warning("Emit pipeline_crashed event failed: %s", _exc, exc_info=True)
        raise
    finally:
        # Always drain the persistence background loop so in-flight cloud snapshot
        # syncs complete before exit (prevents "Event loop is closed" spam).
        _drain_persistence_on_exit()
