"""Structured progress markers emitted on stdout by the graph/* modules.

The worker (`workers/supabase_pipeline_worker.py::_stream_subprocess_output`)
parses these lines and mirrors them into `screenwire_pipeline_jobs.payload`
so the UI can render a live "Currently doing X" label instead of a static
"Building the narrative graph" headline.

Wire format (see `supabase_pipeline_worker._parse_marker` — the regex there
is authoritative):

    [SUBSTAGE] phase=2 stage=2b label="Enriching frames with Grok"
    [ACTIVITY] kind=frame id=f_023 action=grok_enrich total=85 done=23
    [CHECKPOINT] kind=frame id=f_023 status=succeeded duration_ms=4820

Values with spaces or `=` characters are automatically quoted. Values with
existing `"` get demoted to `'` so the key-value regex in the worker stays
simple.

Why a dedicated module: run_pipeline.py has its own `emit_substage()` but
the graph/* modules (frame_enricher, grok_tagger, continuity_validator,
qa_agent) run either inline in the subprocess OR imported by scripts that
don't see run_pipeline's helpers. A shared module keeps the wire format
in one place so the worker regex and the producers never drift.
"""

from __future__ import annotations

import sys
from typing import Any


def _fmt_value(value: Any) -> str:
    """Format one KV value — quote if whitespace/= present, swap bad chars."""
    text = str(value) if value is not None else ""
    needs_quote = (not text) or any(ch.isspace() for ch in text) or "=" in text or '"' in text
    if needs_quote:
        return '"' + text.replace('"', "'") + '"'
    return text


def _print_marker(kind: str, fields: dict[str, Any]) -> None:
    parts = [f"[{kind}]"]
    for key, value in fields.items():
        if value is None:
            continue
        parts.append(f"{key}={_fmt_value(value)}")
    # flush=True is critical: the worker's stream reader is linewise and
    # runs in a different process, so without flush the marker can lag
    # behind the actual step by seconds or never surface at all if the
    # subprocess exits quickly.
    print(" ".join(parts), flush=True)
    try:
        sys.stdout.flush()
    except Exception:  # noqa: BLE001 — closed stdout in unit tests
        pass


def emit_substage(*, phase: int | str, stage: str, label: str, **extra: Any) -> None:
    """Emit a SUBSTAGE marker — the coarse "we are now in phase X, step Y"
    heading the UI renders next to the progress bar."""
    fields: dict[str, Any] = {"phase": phase, "stage": stage, "label": label}
    fields.update({k: v for k, v in extra.items() if v is not None})
    _print_marker("SUBSTAGE", fields)


def emit_activity(
    *,
    kind: str,
    id: str,
    action: str,
    **extra: Any,
) -> None:
    """Emit an ACTIVITY marker — the "currently doing X" pointer that
    changes every few hundred ms during a fan-out. Prefer `done` + `total`
    keys in extra to surface progress ratios (e.g. 23/85)."""
    fields: dict[str, Any] = {"kind": kind, "id": id, "action": action}
    fields.update({k: v for k, v in extra.items() if v is not None})
    _print_marker("ACTIVITY", fields)


def emit_checkpoint(
    *,
    kind: str,
    id: str,
    status: str,
    **extra: Any,
) -> None:
    """Emit a CHECKPOINT marker — one per-item terminal event that moves
    the item from the live ACTIVITY into the completed/failed list."""
    fields: dict[str, Any] = {"kind": kind, "id": id, "status": status}
    fields.update({k: v for k, v in extra.items() if v is not None})
    _print_marker("CHECKPOINT", fields)
