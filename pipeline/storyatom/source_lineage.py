"""Evidence-backed Story Atom coordinates against one canonical source grid.

This module does not import ``vendors/story_atom``. It refuses guessed repairs:
out-of-range spans stay invalid until an owner or bounded authoring retry cites
a verified range.
"""
from __future__ import annotations

import hashlib
import re
from typing import Any


class SourceLineageError(ValueError):
    def __init__(self, code: str, path: str, message: str):
        self.code = code
        self.path = path
        super().__init__(f"{code} at {path}: {message}")


def excerpt_sha256(grid_rows: list[dict[str, Any]], start: int, end: int) -> str:
    texts = []
    for row in grid_rows:
        number = int(row["r"])
        if start <= number <= end:
            texts.append(str(row.get("text") or ""))
    return hashlib.sha256("\n".join(texts).encode("utf-8")).hexdigest()


def validate_source_span(
    *,
    start: int,
    end: int,
    source_line_count: int,
    source_revision: str = "",
    expected_source_revision: str = "",
    excerpt_hash: str = "",
    expected_excerpt_hash: str = "",
    path: str = "/extent",
) -> None:
    if expected_source_revision and source_revision != expected_source_revision:
        raise SourceLineageError(
            "stale_source_revision",
            path,
            "node source revision differs from the authoritative source",
        )
    if start < 1:
        raise SourceLineageError("invalid_source_span", path, "source span start must be a 1-based row")
    if end < start:
        raise SourceLineageError("invalid_source_span", path, "source span is reversed")
    if end > source_line_count or start > source_line_count:
        raise SourceLineageError(
            "invalid_source_span",
            path,
            f"claimed rows {start}-{end} exceed authoritative source length {source_line_count}",
        )
    if excerpt_hash and expected_excerpt_hash and excerpt_hash != expected_excerpt_hash:
        raise SourceLineageError("source_hash_mismatch", path, "excerpt hash does not match the cited rows")


_ROW_TOKEN = re.compile(r"^[rR](\d+)(?:[cC]\d+)?$")


def _pair_from_token(token: str) -> tuple[int, int] | None:
    parts = re.split(r"\s*[-–—]\s*", token.strip().strip("()"))
    if len(parts) == 1:
        match = _ROW_TOKEN.match(parts[0])
        if not match:
            return None
        row = int(match.group(1))
        return row, row
    if len(parts) != 2:
        return None
    left, right = _ROW_TOKEN.match(parts[0]), _ROW_TOKEN.match(parts[1])
    if not left or not right:
        return None
    return int(left.group(1)), int(right.group(1))


def extent_row_pairs(extent: Any) -> list[tuple[int, int]]:
    if isinstance(extent, list) and len(extent) == 2 and all(type(value) is int for value in extent):
        return [(extent[0], extent[1])]
    if isinstance(extent, list) and extent and all(isinstance(value, str) for value in extent):
        pairs = [_pair_from_token(value) for value in extent]
        if all(pairs):
            return [pair for pair in pairs if pair is not None]
        return []
    if isinstance(extent, str):
        pair = _pair_from_token(extent)
        return [pair] if pair else []
    return []


def validate_projected_graph_lineage(graph: dict[str, Any], source: dict[str, Any]) -> None:
    """Refuse paid-media preparation when any evidence node cites impossible rows."""
    grid = source.get("grid") if isinstance(source, dict) else None
    if not isinstance(grid, dict) or not isinstance(grid.get("rows"), list) or not grid["rows"]:
        return
    rows = grid["rows"]
    line_count = len(rows)
    expected_revision = str(source.get("source_sha256") or "")
    nodes = graph.get("nodes") if isinstance(graph, dict) else None
    if not isinstance(nodes, list):
        return
    for node in nodes:
        if not isinstance(node, dict):
            continue
        cid = str(node.get("cid") or "")
        if cid.startswith(("frame_", "image_", "video_", "media_")):
            continue
        fields = node.get("fields") if isinstance(node.get("fields"), dict) else {}
        extent = fields.get("extent")
        if extent is None:
            continue
        pairs = extent_row_pairs(extent)
        if not pairs:
            raise SourceLineageError(
                "invalid_source_span",
                f"/nodes/{cid}/extent",
                "source owner must repair malformed extent",
            )
        provenance = fields.get("source") if isinstance(fields.get("source"), dict) else {}
        node_revision = str(provenance.get("revision") or "")
        excerpt_hash = str(provenance.get("excerpt_sha256") or "")
        for start, end in pairs:
            expected_excerpt = excerpt_sha256(rows, start, end) if excerpt_hash else ""
            validate_source_span(
                start=start,
                end=end,
                source_line_count=line_count,
                source_revision=node_revision,
                expected_source_revision=expected_revision if node_revision else "",
                excerpt_hash=excerpt_hash,
                expected_excerpt_hash=expected_excerpt,
                path=f"/nodes/{cid}/extent",
            )
