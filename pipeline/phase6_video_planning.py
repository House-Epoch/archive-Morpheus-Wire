"""Phase 6 REP video context helpers."""

from __future__ import annotations

from pathlib import Path
from typing import Callable


def load_rep_manifest_context(
    manifest_path: Path | None,
    *,
    max_context_chars: int,
    log_warn: Callable[[str], None],
) -> str:
    if not manifest_path or not manifest_path.exists():
        return ""
    try:
        rep_manifest_context = manifest_path.read_text(encoding="utf-8", errors="replace")
    except Exception as exc:
        log_warn(f"Phase 6 REP manifest context unavailable: {exc}")
        return ""

    if max_context_chars > 0 and len(rep_manifest_context) > max_context_chars:
        omitted = len(rep_manifest_context) - max_context_chars
        return (
            rep_manifest_context[:max_context_chars].rstrip()
            + f"\n...[truncated {omitted} chars for phase-6 REP video prompt context]"
        )
    return rep_manifest_context
