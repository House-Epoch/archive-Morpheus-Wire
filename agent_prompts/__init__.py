"""
agent_prompts — runtime loader for Stage-2 system prompts.

Each Stage-2 module loads its system prompt from
`agent_prompts/stage2/<name>.md` at process start, and inlines any
`#include shared/<name>.md` directives from the same directory.

Usage from a Stage-2 module:

    from agent_prompts import load_system_prompt
    SYSTEM_PROMPT = load_system_prompt("stage2/entity_rep_filler.md")

If the file is missing the loader returns the supplied
`fallback` string and logs a warning — pipeline doesn't hard-fail
on a missing prompt, but the agent quality drops without the craft
layer.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Optional


_logger = logging.getLogger("agent_prompts")
_AGENT_PROMPTS_DIR = Path(__file__).parent
_INCLUDE_RE = re.compile(r"^#include\s+(\S+)\s*$", re.MULTILINE)


def load_system_prompt(rel_path: str, *, fallback: Optional[str] = None) -> str:
    """Load a prompt file from agent_prompts/, inlining any
    `#include <rel/path.md>` directives.

    Path resolution is relative to the agent_prompts directory; the
    include directive is also resolved relative to agent_prompts/.

    Returns the assembled text. Returns `fallback` (or a minimal
    placeholder) if the file is missing.
    """
    path = _AGENT_PROMPTS_DIR / rel_path
    if not path.exists():
        _logger.warning(
            "agent_prompts: %s missing — using fallback (agent quality reduced)",
            rel_path,
        )
        return fallback or f"(missing prompt file: {rel_path})"
    try:
        text = path.read_text(encoding="utf-8")
    except Exception as exc:  # pragma: no cover - I/O safety
        _logger.warning(
            "agent_prompts: %s read failed (%s: %s) — using fallback",
            rel_path, type(exc).__name__, exc,
        )
        return fallback or f"(read failed: {rel_path})"

    # Walk #include directives and inline.
    seen: set[str] = set()

    def _include(match: re.Match[str]) -> str:
        ref = match.group(1).strip()
        if ref in seen:
            return f"<!-- (skipped duplicate include: {ref}) -->"
        seen.add(ref)
        sub_path = _AGENT_PROMPTS_DIR / ref
        if not sub_path.exists():
            _logger.warning("agent_prompts: include %s missing", ref)
            return f"<!-- (missing include: {ref}) -->"
        try:
            sub_text = sub_path.read_text(encoding="utf-8")
        except Exception as exc:
            _logger.warning(
                "agent_prompts: include %s read failed (%s: %s)",
                ref, type(exc).__name__, exc,
            )
            return f"<!-- (read failed include: {ref}) -->"
        # One level of nested includes — recurse once but don't
        # allow runaway recursion.
        return _INCLUDE_RE.sub(_include, sub_text)

    return _INCLUDE_RE.sub(_include, text)


__all__ = ["load_system_prompt"]
