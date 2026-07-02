"""Phase 3 graph cache staleness checks."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Sidecar recording which creative_output/manifest.md the persisted graph was
# built from. Lives next to the graph so the two artifacts travel together.
GRAPH_SOURCE_FINGERPRINT_FILENAME = ".graph_source_fingerprint.json"

# Mirror of the parser's stage-2 prose sniff (pipeline/graph/parser/core.py,
# parse_cc_output): when creative_output/creative_output.md contains any of
# these markers, the parser prefers its node-REP frame contracts over the
# manifest frame projection. The parser imports THIS tuple so the two sides
# can never drift.
STAGE2_PROSE_OVERRIDE_MARKERS: tuple[str, ...] = ("phase2_node_rep", "///FRAME_CONTRACT:")


def phase_3_text_source_paths(project_dir: Path) -> list[Path]:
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


def resumed_graph_missing_world_lock(project_dir: Path, graph: Any) -> int:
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

    def fields(line_body: str) -> dict[str, str]:
        parsed: dict[str, str] = {}
        segments = line_body.split(" | ") if " | " in line_body else line_body.split("|")
        for segment in segments:
            segment = segment.strip()
            match = kv_re.match(segment)
            if match:
                parsed[match.group(1).strip()] = match.group(2).strip()
        return parsed

    cast_map = getattr(graph, "cast", {}) or {}
    loc_map = getattr(graph, "locations", {}) or {}
    prop_map = getattr(graph, "props", {}) or {}
    stale = 0

    for match in cast_re.finditer(outline_text):
        parsed = fields(match.group(1))
        cast_id = parsed.get("id") or ""
        if not cast_id or not parsed.get("era"):
            continue
        node = cast_map.get(cast_id)
        identity = getattr(node, "identity", None) if node is not None else None
        node_era = (getattr(identity, "era", "") or "").strip() if identity is not None else ""
        if not node_era:
            stale += 1

    for match in loc_re.finditer(outline_text):
        parsed = fields(match.group(1))
        location_id = parsed.get("id") or ""
        if not location_id or not parsed.get("era"):
            continue
        node = loc_map.get(location_id)
        node_era = (getattr(node, "era", "") or "").strip() if node is not None else ""
        if not node_era:
            stale += 1

    for match in prop_re.finditer(outline_text):
        parsed = fields(match.group(1))
        prop_id = parsed.get("id") or ""
        if not prop_id or not parsed.get("era"):
            continue
        node = prop_map.get(prop_id)
        node_era = (getattr(node, "era", "") or "").strip() if node is not None else ""
        if not node_era:
            stale += 1

    return stale


def phase_3_text_sources_newer_than_graph(project_dir: Path) -> tuple[bool, Path, float, float]:
    graph_path = project_dir / "graph" / "narrative_graph.json"
    graph_mtime = graph_path.stat().st_mtime if graph_path.exists() else 0.0
    newest_path = project_dir / "creative_output" / "creative_output.md"
    newest_mtime = 0.0
    for path in phase_3_text_source_paths(project_dir):
        try:
            mtime = path.stat().st_mtime
        except OSError:
            continue
        if mtime > newest_mtime:
            newest_mtime = mtime
            newest_path = path
    return bool(newest_mtime and newest_mtime > graph_mtime), newest_path, newest_mtime, graph_mtime


# ---------------------------------------------------------------------------
# Content-fingerprint staleness (G2, docs/PROMPT_PIPELINE_REFINEMENT_2026-07-01.md)
#
# mtime-based staleness proved unreliable in production: worker hydration sets
# file mtimes at download time, and the asset-sync process writes storage keys
# INTO graph/narrative_graph.json after media unlink, refreshing the graph's
# mtime AFTER a newer manifest.md was authored. The functions below decide
# resume-vs-rebuild from the CONTENT of manifest.md instead. All of them are
# pure path-based helpers so they stay unit-testable without the graph schema.
# ---------------------------------------------------------------------------


def manifest_source_path(project_dir: Path) -> Path:
    return Path(project_dir) / "creative_output" / "manifest.md"


def phase_3_graph_file_path(project_dir: Path) -> Path:
    return Path(project_dir) / "graph" / "narrative_graph.json"


def graph_source_fingerprint_path(project_dir: Path) -> Path:
    return Path(project_dir) / "graph" / GRAPH_SOURCE_FINGERPRINT_FILENAME


def manifest_sha256(project_dir: Path) -> str:
    """SHA-256 of creative_output/manifest.md bytes ('' when absent/unreadable).

    Hashes the raw bytes with no newline normalization so the same file yields
    the same fingerprint on Windows dev machines and Linux workers alike.
    """
    try:
        return hashlib.sha256(manifest_source_path(project_dir).read_bytes()).hexdigest()
    except OSError:
        return ""


def read_graph_source_fingerprint(project_dir: Path) -> dict[str, Any] | None:
    try:
        raw = json.loads(graph_source_fingerprint_path(project_dir).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return raw if isinstance(raw, dict) else None


def write_graph_source_fingerprint(project_dir: Path, *, frame_count: int) -> Path | None:
    """Atomically record which manifest.md the persisted graph was built from.

    Called after every successful parse-build. Returns None (writing nothing)
    when the project has no manifest.md — legacy skeleton-only projects keep
    their mtime-based staleness behavior unchanged.
    """
    digest = manifest_sha256(project_dir)
    if not digest:
        return None
    path = graph_source_fingerprint_path(project_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(
        {
            "manifest_sha256": digest,
            "built_at": datetime.now(timezone.utc).isoformat(),
            "frame_count": int(frame_count),
        },
        indent=2,
    )
    fd, tmp_path = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp", prefix="graph_fingerprint_")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
        os.replace(tmp_path, str(path))
    except Exception:
        try:
            Path(tmp_path).unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return path


@dataclass(frozen=True)
class ManifestFingerprintDecision:
    """Outcome of comparing manifest.md content against the graph's recorded source."""

    action: str  # "build" | "resume" | "rebuild"
    reason: str  # "no_graph" | "no_manifest" | "fingerprint_missing" | "fingerprint_match" | "fingerprint_mismatch"
    recorded_sha256: str
    current_sha256: str


def manifest_fingerprint_decision(project_dir: Path) -> ManifestFingerprintDecision:
    """Content-fingerprint resume/rebuild decision for the persisted Phase-3 graph.

    Decision table (pure function of on-disk paths):
      - no graph file                     -> ("build",   "no_graph")            build fresh
      - graph but no manifest.md          -> ("resume",  "no_manifest")         legacy projects: mtime rules keep deciding
      - graph + manifest, no fingerprint  -> ("rebuild", "fingerprint_missing") provenance unknown; fail closed
      - fingerprint sha == manifest sha   -> ("resume",  "fingerprint_match")   hot checkpoint-resume path, unchanged
      - fingerprint sha != manifest sha   -> ("rebuild", "fingerprint_mismatch") manifest re-authored; graph is stale
    """
    current = manifest_sha256(project_dir)
    if not phase_3_graph_file_path(project_dir).exists():
        return ManifestFingerprintDecision("build", "no_graph", "", current)
    if not current:
        return ManifestFingerprintDecision("resume", "no_manifest", "", "")
    recorded = read_graph_source_fingerprint(project_dir) or {}
    recorded_sha = str(recorded.get("manifest_sha256") or "")
    if not recorded_sha:
        return ManifestFingerprintDecision("rebuild", "fingerprint_missing", "", current)
    if recorded_sha != current:
        return ManifestFingerprintDecision("rebuild", "fingerprint_mismatch", recorded_sha, current)
    return ManifestFingerprintDecision("resume", "fingerprint_match", recorded_sha, current)


def set_aside_stale_graph(project_dir: Path) -> Path | None:
    """Copy graph/narrative_graph.json to graph/narrative_graph.stale.<ts>.json.

    Keeps exactly ONE .stale file (the new one; older ones are deleted). The
    live file is intentionally COPIED, not renamed: the rebuild path reads the
    old graph one last time to carry uploaded/generated entity media across the
    rebuild (pipeline/phase3_media_snapshot.py) and then atomically overwrites
    it with the fresh parse. The .stale.<ts>.json name matches no loader
    pattern (narrative_graph.json / overlay_*.json), so the set-aside copy can
    never leak back into a resume or an overlay merge.
    """
    graph_path = phase_3_graph_file_path(project_dir)
    if not graph_path.exists():
        return None
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    stale_path = graph_path.with_name(f"narrative_graph.stale.{stamp}.json")
    shutil.copy2(graph_path, stale_path)
    for candidate in sorted(graph_path.parent.glob("narrative_graph.stale.*.json")):
        if candidate != stale_path:
            try:
                candidate.unlink()
            except OSError:
                pass
    return stale_path


def discard_stale_overlays(project_dir: Path) -> list[str]:
    """Delete graph/overlay_*.json fragments written against a replaced manifest.

    Overlay files hold additive node/frame fragments keyed to the OLD graph; a
    later merge (GraphStore.load_and_merge_overlays) would fold stale frames
    back into the freshly rebuilt graph, so a fingerprint-driven rebuild
    discards them. Returns the deleted file names.
    """
    graph_dir = Path(project_dir) / "graph"
    removed: list[str] = []
    if not graph_dir.exists():
        return removed
    for overlay in sorted(graph_dir.glob("overlay_*.json")):
        try:
            overlay.unlink()
            removed.append(overlay.name)
        except OSError:
            pass
    return removed


def stage2_prose_would_override(project_dir: Path) -> bool:
    """True when creative_output.md would override the manifest frame projection.

    Mirrors the parser's sniff in parse_cc_output (which imports
    STAGE2_PROSE_OVERRIDE_MARKERS from here): stage-2 node-REP prose takes
    precedence over the manifest frame projection whenever these markers are
    present.
    """
    prose_path = Path(project_dir) / "creative_output" / "creative_output.md"
    try:
        text = prose_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    return any(marker in text for marker in STAGE2_PROSE_OVERRIDE_MARKERS)
