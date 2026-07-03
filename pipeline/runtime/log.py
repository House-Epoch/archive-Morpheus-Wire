"""Pipeline logging helpers + ANSI color constants + worker-stdout markers.

Extracted from ``pipeline.legacy_runner`` per B.2 slice 2 of
``docs/archive/B2_LEGACY_RUNNER_DRAIN_PLAN.md``.

Four layers live in this module:

1. **Color constants** (``RESET``, ``BOLD``, ``GREEN``, ``YELLOW``, ``RED``,
   ``CYAN``, ``DIM``). ANSI escapes used by the timestamped console log.
2. **Console log** (``log``, ``log_header``, ``log_ok``, ``log_warn``,
   ``log_err``, ``fail``). Timestamped, color-coded stdout used by the
   phase drivers. ``fail()`` aborts with ``sys.exit(1)``.
3. **Worker-stdout markers** (``emit_substage``, ``emit_checkpoint``).
   Structured single-line tokens the Supabase pipeline worker grep-parses
   off the subprocess's stdout and pushes into the
   ``morpheuswire_pipeline_jobs.payload.subStage`` field so the UI shows
   sub-step labels.
4. **ETA helpers** (``_format_eta``, ``_progress_eta_suffix``,
   ``_phase_label``). Small formatting utilities used by the console log
   for "in-flight progress" lines.

What is **not** here (yet):

- ``LIVE_MODE`` and ``live_log`` stay in ``legacy_runner.py`` for this
  slice because the module-level ``LIVE_MODE`` constant is mutated from
  ``main()`` via the ``--live`` CLI flag; relocating that requires
  threading the mode through a setter, which fits the future CLI/main
  slice (slice 20 in the drain plan).
"""

from __future__ import annotations

import sys
import time
from datetime import datetime

# ANSI escape sequences. The string literals are kept verbatim so a
# greppable diff against legacy_runner.py history shows identity.
RESET = "\033[0m"
BOLD = "\033[1m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
RED = "\033[31m"
CYAN = "\033[36m"
DIM = "\033[2m"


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

    Picked up by ``workers/supabase_pipeline_worker._stream_subprocess_output``
    and pushed into ``morpheuswire_pipeline_jobs.payload.subStage`` so the UI
    shows "Phase 3 → Cast composites" instead of just "Phase 3". Skills
    already emit ACTIVITY/CHECKPOINT for per-asset visibility; SUBSTAGE is
    for the coarser sub-step labels.
    """
    parts = ["[SUBSTAGE]", f"phase={phase}", f"stage={stage}"]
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


__all__ = [
    "RESET",
    "BOLD",
    "GREEN",
    "YELLOW",
    "RED",
    "CYAN",
    "DIM",
    "log",
    "log_header",
    "log_ok",
    "log_warn",
    "log_err",
    "fail",
    "_phase_label",
    "emit_substage",
    "emit_checkpoint",
    "_format_eta",
    "_progress_eta_suffix",
]
