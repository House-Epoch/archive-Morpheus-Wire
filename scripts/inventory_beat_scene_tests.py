#!/usr/bin/env python3
"""Inventory tests that assume beat ≈ scene (G-C4 / dual-read period).

Scans ``tests/`` for patterns that encode the live ontology v1 shape
(BeatNode is scene-like; ``parent_beat_id`` means scene; ``graph.scenes``
aliases ``beats``).

Usage:
  py -3 scripts/inventory_beat_scene_tests.py
  py -3 scripts/inventory_beat_scene_tests.py --write docs/inspections/beat_scene_test_inventory.md

Exit 0 always (inventory is informational). Use the generated markdown as
the G-C4 deliverable; mark brittle tests ``@pytest.mark.ontology_v1``.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = REPO_ROOT / "tests"

# (regex, short label, severity: high|medium|low)
# high = almost certainly assumes beat-as-scene topology
# medium = likely fragile under Scene→Beat→Frame
# low = uses beat/scene vocabulary but may be fine via dual-read
PATTERNS: list[tuple[re.Pattern[str], str, str]] = [
    (
        re.compile(
            r"assert\s+.*\bscene_id\b\s*==\s*.*\bparent_beat_id\b"
            r"|assert\s+.*\bparent_beat_id\b\s*==\s*.*\bscene_id\b"
            r"|assert\s+.*\bbeat_id\b\s*==\s*.*\bscene_id\b",
            re.I,
        ),
        "asserts scene_id == parent_beat_id (v1 conflation)",
        "high",
    ),
    (
        re.compile(r"\bframe\.beat_id\s*=|\.beat_id\s*=\s*[\"']beat_", re.I),
        "sets frame.beat_id (mirrors scene under v1)",
        "medium",
    ),
    (
        re.compile(r"graph\.scenes\b|\.scenes\s*==|\.scenes\[", re.I),
        "uses graph.scenes (v1 alias to beats)",
        "medium",
    ),
    (
        re.compile(r"beat.as.scene|beat-as-scene|beat_as_scene|BeatNode.*scene-like", re.I),
        "explicit beat-as-scene language",
        "high",
    ),
    (
        re.compile(r"beats\s*\[\s*[\"'][^\"']+[\"']\s*\]\s*\.frame_ids|\.beats\[.*\]\.frame_ids", re.I),
        "reads beat.frame_ids (scene-shaped list)",
        "high",
    ),
    (
        re.compile(
            r"BeatNode\s*\(\s*[\s\S]{0,200}frame_ids\s*=",
            re.I,
        ),
        "constructs BeatNode with frame_ids (v1 scene shape)",
        "high",
    ),
    (
        re.compile(
            r"BeatNode\s*\(\s*[\s\S]{0,120}primary_location\s*=",
            re.I,
        ),
        "constructs BeatNode with primary_location (scene field)",
        "medium",
    ),
    (
        re.compile(r"\"beats\"\s*:\s*\{|beats\s*=\s*\{", re.I),
        "builds beats registry dict",
        "low",
    ),
    (
        re.compile(r"beat_order|scene_order", re.I),
        "beat_order / scene_order",
        "low",
    ),
    (
        re.compile(r"///Beats|///BEAT|//:Frames", re.I),
        "manifest beat/frame markers",
        "low",
    ),
    (
        re.compile(
            r"FrameNode\s*\([^)]*parent_beat_id\s*=\s*[\"'][^\"']+[\"'][^)]*scene_id\s*=\s*[\"'][^\"']+[\"']",
            re.I | re.S,
        ),
        "FrameNode sets both parent_beat_id and scene_id",
        "medium",
    ),
    (
        re.compile(r"resolve_scene_id|iter_scenes|iter_beats|graph_schema_version", re.I),
        "already uses dual-read / ontology helpers",
        "low",
    ),
]

# Files that are dual-read aware — force severity to low even if other patterns match.
DUAL_READ_AWARE = {
    "test_graph_ontology_v1_v2.py",
    "test_graph_fixtures_dual_read.py",
    "test_stage1_beat_only.py",
}


@dataclass
class FileHit:
    path: Path
    labels: list[str] = field(default_factory=list)
    severities: set[str] = field(default_factory=set)
    line_samples: list[str] = field(default_factory=list)

    @property
    def max_severity(self) -> str:
        if "high" in self.severities:
            return "high"
        if "medium" in self.severities:
            return "medium"
        return "low"


def scan_tests(tests_dir: Path = TESTS_DIR) -> list[FileHit]:
    hits: list[FileHit] = []
    for path in sorted(tests_dir.rglob("test_*.py")):
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        labels: list[str] = []
        severities: set[str] = set()
        samples: list[str] = []
        for pattern, label, severity in PATTERNS:
            if pattern.search(text):
                labels.append(label)
                severities.add(severity)
        if not labels:
            continue
        if path.name in DUAL_READ_AWARE:
            severities = {"low"}
            labels = sorted(set(labels + ["dual-read aware (inventory demoted)"]))
        # Capture a few matching lines for the report
        for i, line in enumerate(text.splitlines(), start=1):
            if any(
                p.search(line)
                for p, _lab, sev in PATTERNS
                if sev in {"high", "medium"}
            ):
                samples.append(f"L{i}: {line.strip()[:160]}")
                if len(samples) >= 5:
                    break
        hits.append(
            FileHit(
                path=path.relative_to(REPO_ROOT),
                labels=sorted(set(labels)),
                severities=severities,
                line_samples=samples,
            )
        )
    # high first
    order = {"high": 0, "medium": 1, "low": 2}
    hits.sort(key=lambda h: (order[h.max_severity], str(h.path)))
    return hits


def render_markdown(hits: list[FileHit]) -> str:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    high = [h for h in hits if h.max_severity == "high"]
    medium = [h for h in hits if h.max_severity == "medium"]
    low = [h for h in hits if h.max_severity == "low"]
    lines = [
        "# Beat ≈ scene test inventory (G-C4)",
        "",
        f"**Generated:** {now} UTC via `scripts/inventory_beat_scene_tests.py`",
        f"**Files matched:** {len(hits)}  "
        f"(high={len(high)}, medium={len(medium)}, low={len(low)})",
        "",
        "Live ontology **v1** treats `BeatNode` as a scene block and often uses",
        "`parent_beat_id` as the scene id. Dual-read helpers",
        "(`pipeline/graph/ontology.py`) keep v1 working while v2 introduces",
        "true Scene → Beat → Frame.",
        "",
        "## How to use",
        "",
        "1. Prefer dual-read helpers over raw `graph.beats` when you mean *scene*:",
        "   `iter_scenes` / `iter_beats` / `iter_frames` / `resolve_scene_id` /",
        "   `resolve_parent_beat_id` in `pipeline/graph/ontology.py`.",
        "2. Prefer golden fixtures + builders:",
        "   - `tests/fixtures/graph_v1/minimal_snapshot.json`",
        "   - `tests/fixtures/graph_v2/minimal_snapshot.json`",
        "   - pytest fixtures `graph_v1_minimal` / `graph_v2_minimal`",
        "   - `make_minimal_v1_graph()` / `make_minimal_v2_graph()` in",
        "     `tests/helpers/ontology_fixtures.py`",
        "3. Mark tests that **require** v1 shape with `@pytest.mark.ontology_v1`.",
        "4. Quarantine (xfail) only after a dual-read fix attempt fails.",
        "",
        "Dual-read suite: `tests/test_graph_fixtures_dual_read.py` +",
        "`tests/test_graph_ontology_v1_v2.py`.",
        "",
        "## High severity",
        "",
        "| File | Signals |",
        "|---|---|",
    ]
    for h in high:
        lines.append(f"| `{h.path.as_posix()}` | {'; '.join(h.labels)} |")
    if not high:
        lines.append("| — | none |")
    lines.extend(
        [
            "",
            "## Medium severity",
            "",
            "| File | Signals |",
            "|---|---|",
        ]
    )
    for h in medium:
        lines.append(f"| `{h.path.as_posix()}` | {'; '.join(h.labels)} |")
    if not medium:
        lines.append("| — | none |")
    lines.extend(
        [
            "",
            "## Low severity (vocabulary / markers)",
            "",
            "These mention beats/scenes/manifest markers but may already be dual-read safe.",
            "",
            "| File | Signals |",
            "|---|---|",
        ]
    )
    for h in low:
        lines.append(f"| `{h.path.as_posix()}` | {'; '.join(h.labels)} |")
    if not low:
        lines.append("| — | none |")
    lines.extend(["", "## High-severity line samples", ""])
    for h in high:
        lines.append(f"### `{h.path.as_posix()}`")
        lines.append("")
        if h.line_samples:
            lines.append("```")
            lines.extend(h.line_samples)
            lines.append("```")
        else:
            lines.append("_no single-line samples (multi-line patterns)_")
        lines.append("")
    lines.append("---")
    lines.append("")
    lines.append("Regenerate: `py -3 scripts/inventory_beat_scene_tests.py --write docs/inspections/beat_scene_test_inventory.md`")
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--write",
        type=Path,
        default=None,
        help="Write markdown report to this path",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print compact JSON summary to stdout",
    )
    args = parser.parse_args(argv)
    hits = scan_tests()
    md = render_markdown(hits)
    if args.write:
        out = args.write if args.write.is_absolute() else REPO_ROOT / args.write
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(md, encoding="utf-8")
        print(f"Wrote {out.relative_to(REPO_ROOT)} ({len(hits)} files)", file=sys.stderr)
    if args.json:
        import json

        print(
            json.dumps(
                [
                    {
                        "path": h.path.as_posix(),
                        "severity": h.max_severity,
                        "labels": h.labels,
                    }
                    for h in hits
                ],
                indent=2,
            )
        )
    elif not args.write:
        print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
