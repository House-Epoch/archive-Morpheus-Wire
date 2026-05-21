"""Normalizer — Stage 1 (§4.1) of morpheuswire_plan.md.

Deterministic, no LLM. Reads the raw source text (screenplay, treatment,
premise, or idea) and produces the normalized source grid consumed by the
Outline Agent. The normalizer:

  - Detects input format (screenplay, treatment, premise, idea).
  - Counts tokens (approximate) to infer creative_freedom default if not set.
  - Normalizes newlines and strips non-printing control characters.
  - Hard-wraps text at a fixed configurable width.
  - Emits ``source.txt`` and canonical ``source.index.json`` with line-number
    to byte-offset coordinates for citations.

The canonical index file is destructive with respect to the previous
``source_index.json`` sidecar: new pipeline code reads ``source.index.json``.
"""

from __future__ import annotations

import json
import logging
import re
import textwrap
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# Approximate token count threshold for creative_freedom auto-assignment (§6 open decision 3)
UNBOUND_TOKEN_THRESHOLD = 500  # under this → unbound
CREATIVE_TOKEN_THRESHOLD = 2000  # under this → creative
DEFAULT_WRAP_WIDTH = 100
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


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


def _clean_source_text(text: str) -> str:
    """Normalize newlines and remove control characters not allowed in source grid."""
    cleaned = text.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = _CONTROL_CHARS_RE.sub("", cleaned)
    cleaned = cleaned.replace("\t", "    ")
    return "\n".join(line.rstrip() for line in cleaned.split("\n")).strip()


def _hard_wrap(text: str, width: int) -> str:
    """Hard-wrap every source line while preserving blank paragraph breaks."""
    wrapped_lines: list[str] = []
    for line in text.split("\n"):
        if not line.strip():
            wrapped_lines.append("")
            continue
        wrapped = textwrap.wrap(
            line,
            width=max(20, width),
            break_long_words=True,
            break_on_hyphens=False,
            drop_whitespace=True,
            replace_whitespace=False,
        )
        wrapped_lines.extend(wrapped or [""])
    return "\n".join(wrapped_lines).strip() + "\n"


def _line_offsets(text: str) -> list[dict[str, Any]]:
    """Build a 1-based source coordinate index with byte offsets."""
    rows: list[dict[str, Any]] = []
    byte_offset = 0
    char_offset = 0
    lines = text.splitlines()
    for line_number, line in enumerate(lines, start=1):
        rows.append(
            {
                "line_number": line_number,
                "byte_offset": byte_offset,
                "char_offset": char_offset,
                "width": len(line),
                "text": line,
            }
        )
        byte_offset += len((line + "\n").encode("utf-8"))
        char_offset += len(line) + 1
    return rows


def _split_spans(text: str, fmt: str, line_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Split text into addressable spans depending on detected format."""
    line_lookup = {row["line_number"]: row["byte_offset"] for row in line_rows}

    def _line_for_char(char_offset: int) -> int:
        consumed = 0
        for idx, line in enumerate(text.splitlines(), start=1):
            next_consumed = consumed + len(line) + 1
            if char_offset < next_consumed:
                return idx
            consumed = next_consumed
        return max(1, len(line_rows))

    def _span(span_id: str, chunk: str, kind: str, start_char: int) -> dict[str, Any]:
        start_line = _line_for_char(start_char)
        end_line = _line_for_char(start_char + max(0, len(chunk) - 1))
        return {
            "span_id": span_id,
            "type": kind,
            "start_line": start_line,
            "end_line": end_line,
            "start_byte": line_lookup.get(start_line, 0),
            "text": chunk.strip(),
        }

    if fmt == "screenplay":
        # Split on scene headings
        scenes = [
            match for match in re.finditer(
                r"(?ms)^\s*(?:INT\.|EXT\.|INT/EXT\.)\s+.*?(?=^\s*(?:INT\.|EXT\.|INT/EXT\.)\s+|\Z)",
                text,
            )
        ]
        return [
            _span(f"span_{i:04d}", match.group(0), "scene", match.start())
            for i, match in enumerate(scenes, 1) if match.group(0).strip()
        ]
    elif fmt == "treatment":
        # Split on double newlines (paragraphs)
        paragraphs = list(re.finditer(r"(?ms)\S.*?(?=\n\s*\n|\Z)", text))
        return [
            _span(f"span_{i:04d}", match.group(0), "paragraph", match.start())
            for i, match in enumerate(paragraphs, 1) if match.group(0).strip()
        ]
    else:
        # Whole text as single span
        return [_span("span_0001", text, "whole", 0)]


def normalize(
    source_text: str,
    project_dir: Path,
    creative_freedom: str = "",
    width: int = DEFAULT_WRAP_WIDTH,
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
    cleaned = _clean_source_text(source_text)
    fmt = _detect_format(cleaned)
    tokens = _estimate_tokens(cleaned)

    if not creative_freedom:
        if tokens < UNBOUND_TOKEN_THRESHOLD:
            creative_freedom = "unbound"
        elif tokens < CREATIVE_TOKEN_THRESHOLD:
            creative_freedom = "creative"
        else:
            creative_freedom = "balanced"

    normalized_source = _hard_wrap(cleaned, width)
    lines = _line_offsets(normalized_source)
    spans = _split_spans(normalized_source, fmt, lines)

    # Write normalised source
    out_dir = project_dir / "source_files"
    out_dir.mkdir(parents=True, exist_ok=True)

    source_path = out_dir / "source.txt"
    source_path.write_text(normalized_source, encoding="utf-8")

    index_data = {
        "schema_version": "morpheus_source_index/v1",
        "format": fmt,
        "creative_freedom": creative_freedom,
        "token_estimate": tokens,
        "wrap_width": width,
        "line_count": len(lines),
        "line_offsets": lines,
        "span_count": len(spans),
        "spans": spans,
    }
    index_path = out_dir / "source.index.json"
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
        "line_count": len(lines),
        "wrap_width": width,
        "source_path": str(source_path),
        "index_path": str(index_path),
    }
