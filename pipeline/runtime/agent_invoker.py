"""Agent invocation surface — spawn Grok-backed agent runners.

Extracted from ``pipeline.legacy_runner`` per B.2 slice 10 of
``docs/archive/B2_LEGACY_RUNNER_DRAIN_PLAN.md``.

This module is the one place that knows how to:

- Resolve the agent's system prompt (loads the prompt file, expands
  ``{{include:path}}`` markers, prepends a context seed, appends a
  per-worker override).
- Compute the prompt cache key the xAI client uses to share the
  cacheable prompt prefix across parallel swarm workers.
- Spawn ``pipeline.agent.runner`` as a child process via
  :mod:`pipeline.runtime.streaming`, registering it with
  :mod:`pipeline.runtime.processes` so a SIGINT can kill it.
- Print + log the agent's outcome (``check_agent_result``).

Configuration the module needs:

- ``PROJECT_DIR`` — only mutable runtime input; ``setup_agent_invoker(...)``
  populates it from ``legacy_runner.main()`` after ``--project`` resolves.
- Everything else (model, agent-runner command vector, phase timeout,
  ``SKILLS_DIR``, ``APP_DIR``, logger) is env-derived and resolves at
  import time, the same way ``legacy_runner.py`` resolved it before.
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from pipeline import reporting as _pipeline_reporting
from pipeline.llm.xai_client import (
    DEFAULT_REASONING_MODEL,
    build_prompt_cache_key,
)
from pipeline.runtime.log import YELLOW, fail, log, log_err, log_warn
from pipeline.runtime.processes import _with_repo_pythonpath
from pipeline.runtime.streaming import _stream_subprocess
from pipeline.runtime.timer import Timer

APP_DIR = Path(
    os.getenv("MORPHEUSWIRE_APP_ROOT", Path(__file__).resolve().parents[2])
).resolve()
SKILLS_DIR = APP_DIR / "pipeline" / "agent" / "skills"
AGENT_RUNNER_CMD = [sys.executable, "-m", "pipeline.agent.runner"]
DEFAULT_MODEL = DEFAULT_REASONING_MODEL


def _phase_timeout_from_env() -> int | None:
    """Optional agent timeout (seconds) via MORPHEUSWIRE_AGENT_TIMEOUT_SECONDS.

    Default None preserves the historical behavior (agents run until
    complete); set a positive integer to bound a wedged agent.
    """
    raw = str(os.getenv("MORPHEUSWIRE_AGENT_TIMEOUT_SECONDS") or "").strip()
    if not raw:
        return None
    try:
        seconds = int(raw)
    except ValueError:
        return None
    return seconds if seconds > 0 else None


PHASE_TIMEOUT = _phase_timeout_from_env()

_PIPELINE_LOGGER = logging.getLogger("morpheuswire-pipeline")


class AgentRunFailure(RuntimeError):
    """Raised when an agent fails after its retry — halts the phase.

    The exception propagates out of the phase driver into the orchestrator's
    ``_run_phase`` exception handler, which emits a ``phase_failed`` /
    ``pipeline_failed`` event pair and stops the sidecar server in its
    ``finally`` block — a clean halt instead of continuing the pipeline with
    truncated/missing agent outputs (whose next consumer used to be the
    destructive Stage-1 repair).
    """


_active_project_dir: Path | None = None


def setup_agent_invoker(*, project_dir: Path) -> None:
    """Bind the active project directory.

    Called once by ``pipeline.legacy_runner.main()`` after ``--project``
    has resolved ``PROJECT_DIR``. Without this, ``run_agent`` and
    ``check_agent_result`` raise instead of dispatching against an
    unset default.
    """
    global _active_project_dir
    _active_project_dir = project_dir


def _require_active_project_dir() -> Path:
    if _active_project_dir is None:
        raise RuntimeError(
            "agent_invoker is not initialized — call "
            "setup_agent_invoker(project_dir=...) before run_agent / "
            "check_agent_result, or pass project_dir explicitly."
        )
    return _active_project_dir


def _expand_includes(text: str, base_dir: Path) -> str:
    return _pipeline_reporting.expand_includes(text, base_dir, warn_fn=log_warn)


def _agent_cache_family(agent_id: str) -> str:
    lowered = (agent_id or "").lower()
    if lowered.startswith("prose_worker_scene_"):
        return "phase2-prose"
    if lowered in {"creative_coordinator", "director"}:
        return "phase1-outline"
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
        project_dir = _require_active_project_dir()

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
    prompt_cache_dir = project_dir / ".cache" / "agent_prompts"
    prompt_cache_dir.mkdir(parents=True, exist_ok=True)
    prompt_tmpfile = tempfile.NamedTemporaryFile(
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
        if result.returncode != 0:
            # One automatic retry before the failure halts the phase in
            # check_agent_result — transient agent crashes (API hiccup,
            # truncated stream) usually clear on a clean re-run.
            log_warn(
                f"Agent '{agent_id}' failed (exit={result.returncode}) — "
                "retrying once before halting the phase."
            )
            result = _stream_subprocess(
                cmd,
                cwd=project_dir,
                env=env,
                timeout=effective_timeout,
                label=f"{agent_id}-retry",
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


def check_agent_result(
    agent_id: str,
    result: subprocess.CompletedProcess,
    timer: Timer,
) -> None:
    """Print timing; raise AgentRunFailure on non-zero exit (halts the phase).

    ``run_agent`` already retried the agent once before returning a failing
    result, so a non-zero exit here means the agent failed twice. Continuing
    with truncated/missing outputs would silently degrade story content (the
    next consumer is the destructive Stage-1 repair), so halt explicitly.
    """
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
        project_dir = _require_active_project_dir()
        events_path = project_dir / "logs" / agent_id / "events.jsonl"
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
        raise AgentRunFailure(
            f"Agent '{agent_id}' failed (exit={result.returncode}) after one "
            "retry — halting phase instead of continuing with truncated/"
            "missing agent outputs."
        )


__all__ = [
    "APP_DIR",
    "SKILLS_DIR",
    "AGENT_RUNNER_CMD",
    "DEFAULT_MODEL",
    "PHASE_TIMEOUT",
    "AgentRunFailure",
    "_agent_cache_family",
    "_agent_prompt_cache_key",
    "_expand_includes",
    "check_agent_result",
    "run_agent",
    "setup_agent_invoker",
]
