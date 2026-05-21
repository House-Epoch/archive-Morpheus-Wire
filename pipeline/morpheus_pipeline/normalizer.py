"""Normalizer — Stage 1 (§4.1) of morpheuswire_plan.md.

Deterministic, no LLM.  Reads the raw source text (screenplay, treatment,
premise, or idea) and produces a normalized index that the Outline Agent
consumes.  The normalizer:

  - Detects input format (screenplay, treatment, premise, idea).
  - Counts tokens (approximate) to infer creative_freedom default if not set.
  - Splits into addressable spans (pages, paragraphs, or whole-text).
  - Produces the normalised ``source.txt`` and ``source_index.json``.

This module plugs into the existing project scaffold by writing into the
project's ``source_files/`` directory without altering any existing files.
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# Approximate token count threshold for creative_freedom auto-assignment (§6 open decision 3)
UNBOUND_TOKEN_THRESHOLD = 500  # under this → unbound
CREATIVE_TOKEN_THRESHOLD = 2000  # under this → creative


def _estimate_tokens(text: str) -> int:
    """Rough word-based token estimate (1 token ≈ 0.75 words)."""
    words = len(text.split())
    return int(words / 0.75)


def _detect_format(text: str) -> str:
    """Detect input format from content heuristics."""
    lines = text.strip().splitlines()
    if not lines:
        return "idea"

    # Screenplay detection: scene headings like INT. / EXT.
    screenplay_pattern = re.compile(r"^\s*(INT\.|EXT\.|INT/EXT\.)\s+", re.IGNORECASE)
    screenplay_lines = sum(1 for line in lines if screenplay_pattern.match(line))
    if screenplay_lines >= 3:
        return "screenplay"

    # Treatment detection: multi-paragraph prose with act/scene markers
    if len(lines) > 20 and any(
        re.match(r"^\s*(ACT|SCENE|CHAPTER)\s+", line, re.IGNORECASE)
        for line in lines[:30]
    ):
        return "treatment"

    # Premise: moderate length without structural markers
    if len(text) > 200:
        return "premise"

    return "idea"


def _split_spans(text: str, fmt: str) -> list[dict[str, Any]]:
    """Split text into addressable spans depending on detected format."""
    if fmt == "screenplay":
        # Split on scene headings
        scenes = re.split(r"(?=^\s*(?:INT\.|EXT\.|INT/EXT\.)\s+)", text, flags=re.MULTILINE)
        return [
            {"span_id": f"span_{i:04d}", "text": s.strip(), "type": "scene"}
            for i, s in enumerate(scenes, 1) if s.strip()
        ]
    elif fmt == "treatment":
        # Split on double newlines (paragraphs)
        paragraphs = re.split(r"\n\s*\n", text)
        return [
            {"span_id": f"span_{i:04d}", "text": p.strip(), "type": "paragraph"}
            for i, p in enumerate(paragraphs, 1) if p.strip()
        ]
    else:
        # Whole text as single span
        return [{"span_id": "span_0001", "text": text.strip(), "type": "whole"}]


def normalize(
    source_text: str,
    project_dir: Path,
    creative_freedom: str = "",
) -> dict[str, Any]:
    """Run the normalizer on raw source text.

    Parameters
    ----------
    source_text : the raw input text.
    project_dir : project directory (writes into ``source_files/``).
    creative_freedom : override; if empty, auto-detected from length.

    Returns
    -------
    Dict with ``format``, ``creative_freedom``, ``token_estimate``,
    ``span_count``, and ``index_path``.
    """
    fmt = _detect_format(source_text)
    tokens = _estimate_tokens(source_text)

    if not creative_freedom:
        if tokens < UNBOUND_TOKEN_THRESHOLD:
            creative_freedom = "unbound"
        elif tokens < CREATIVE_TOKEN_THRESHOLD:
            creative_freedom = "creative"
        else:
            creative_freedom = "balanced"

    spans = _split_spans(source_text, fmt)

    # Write normalised source
    out_dir = project_dir / "source_files"
    out_dir.mkdir(parents=True, exist_ok=True)

    source_path = out_dir / "source.txt"
    source_path.write_text(source_text, encoding="utf-8")

    index_data = {
        "format": fmt,
        "creative_freedom": creative_freedom,
        "token_estimate": tokens,
        "span_count": len(spans),
        "spans": spans,
    }
    index_path = out_dir / "source_index.json"
    index_path.write_text(json.dumps(index_data, indent=2, ensure_ascii=False), encoding="utf-8")

    logger.info(
        "Normalizer: format=%s, tokens≈%d, spans=%d, creative_freedom=%s",
        fmt, tokens, len(spans), creative_freedom,
    )

    return {
        "format": fmt,
        "creative_freedom": creative_freedom,
        "token_estimate": tokens,
        "span_count": len(spans),
        "index_path": str(index_path),
    }
