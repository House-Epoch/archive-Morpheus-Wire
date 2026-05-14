"""Audit harness — score a project's graph against a seed checklist.

Two modes:

  1. **Score-only** (cheap, deterministic, no Replicate):
       python -m scripts.audit_harness score \
           --seed tests/audit_seeds/ten_frame.yaml \
           --project ten_frame_audit_1777583729719

     Loads the existing project's bibles + creative_output.md +
     narrative_graph.json (if present) and grades it against the seed
     checklist. Prints a per-criterion validity score and the gaps.

  2. **A/B compositions** (still cheap — re-evaluates an existing graph
     with each guiding-composition's agent set, useful for previewing
     what guidance WOULD have fired in each composition):
       python -m scripts.audit_harness compositions \
           --seed tests/audit_seeds/ten_frame.yaml \
           --project ten_frame_audit_1777583729719

     Each composition's score is reported side-by-side. The agents
     don't actually rewrite prose here — they just emit the guidance
     they WOULD have rippled. To run a real Phase 2 with a
     composition, set MORPHEUSWIRE_GUIDING_AGENTS=<spec> and
     MORPHEUSWIRE_AUDIT_SEED=<path> in the worker's env, then trigger
     a retry of the project's preproduction_build job.

The harness intentionally avoids spawning workers / Replicate — those
are runtime concerns. The harness is for grading and previewing.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# Make sibling modules importable when this file is run as a CLI.
_THIS_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _THIS_DIR.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from pipeline.graph.guiding_agents import (  # noqa: E402
    GUIDING_AGENTS,
    GUIDING_AGENTS_BY_ID,
    build_guiding_context_by_scene,
    load_seed,
    select_agents,
)
from core.project_paths import default_projects_root  # noqa: E402


# ---------------------------------------------------------------------------
# Project loader
# ---------------------------------------------------------------------------

PROJECTS_ROOT = Path(
    os.getenv("SCREENWIRE_PROJECTS_ROOT")
    or default_projects_root()
).expanduser()


def find_project_dir(project_id: str) -> Path:
    """Resolve to either the flat or owner-namespaced layout, whichever
    has the most-recently-modified narrative_graph.json (or any bible
    file if no graph yet)."""
    candidates: list[Path] = []
    flat = PROJECTS_ROOT / project_id
    if flat.exists():
        candidates.append(flat)
    if PROJECTS_ROOT.exists():
        for owner_dir in PROJECTS_ROOT.iterdir():
            if owner_dir.is_dir() and owner_dir.name not in {"_template"}:
                p = owner_dir / project_id
                if p.exists():
                    candidates.append(p)
    if not candidates:
        raise FileNotFoundError(
            f"project '{project_id}' not found under {PROJECTS_ROOT}"
        )
    # Pick the latest by mtime of the graph file (or dir mtime as fallback).
    def _key(p: Path) -> float:
        graph = p / "graph" / "narrative_graph.json"
        if graph.exists():
            return graph.stat().st_mtime
        return p.stat().st_mtime
    return max(candidates, key=_key)


def load_graph(project_dir: Path) -> dict:
    graph_path = project_dir / "graph" / "narrative_graph.json"
    if graph_path.exists():
        return json.loads(graph_path.read_text(encoding="utf-8"))
    # Fall back to the in-progress snapshot via run_pipeline's helper.
    try:
        from pipeline.legacy_runner import _build_round_graph_snapshot  # type: ignore[attr-defined]
    except ImportError:
        return {}
    snap = _build_round_graph_snapshot(project_dir)
    skel = project_dir / "creative_output" / "outline_skeleton.md"
    if skel.exists():
        snap["_skeleton_text"] = skel.read_text(encoding="utf-8")
    return snap


# ---------------------------------------------------------------------------
# Score: per-criterion grades
# ---------------------------------------------------------------------------

@dataclass
class CriterionScore:
    name: str
    weight: float
    score: float        # 0.0 - 1.0
    detail: str
    gaps: list[str] = field(default_factory=list)


@dataclass
class AuditReport:
    project_id: str
    seed_path: str
    criteria: list[CriterionScore] = field(default_factory=list)

    @property
    def total(self) -> float:
        if not self.criteria:
            return 0.0
        weighted = sum(c.score * c.weight for c in self.criteria)
        weights = sum(c.weight for c in self.criteria)
        return (weighted / weights * 100) if weights else 0.0


def _score_cast_coverage(seed: dict, graph: dict) -> CriterionScore:
    expected = (seed.get("expected") or {}).get("cast") or []
    expected_ids = [c.get("id") if isinstance(c, dict) else c for c in expected]
    expected_ids = [x for x in expected_ids if x]
    cast_present = set((graph.get("cast") or {}).keys())
    matched = [x for x in expected_ids if x in cast_present]
    missing = [x for x in expected_ids if x not in cast_present]
    score = (len(matched) / len(expected_ids)) if expected_ids else 1.0
    return CriterionScore(
        name="cast_coverage",
        weight=2.0,
        score=score,
        detail=f"{len(matched)}/{len(expected_ids)} expected cast present",
        gaps=[f"missing cast: {c}" for c in missing],
    )


def _score_state_tag_coverage(seed: dict, graph: dict) -> CriterionScore:
    expected = (seed.get("expected") or {}).get("cast") or []
    cast_graph = graph.get("cast") or {}
    matched = total = 0
    gaps: list[str] = []
    for c in expected:
        if not isinstance(c, dict):
            continue
        cid = c.get("id")
        required_tags = set(c.get("must_have_state_tags") or [])
        if not cid or not required_tags:
            continue
        present_variants = (cast_graph.get(cid) or {}).get("state_variants") or {}
        present_tags = set(present_variants.keys()) if isinstance(present_variants, dict) else set()
        for tag in required_tags:
            total += 1
            if tag in present_tags:
                matched += 1
            else:
                gaps.append(f"{cid} missing state_tag={tag!r}")
    score = matched / total if total else 1.0
    return CriterionScore(
        name="state_tag_coverage",
        weight=1.5,
        score=score,
        detail=f"{matched}/{total} required state_tags present",
        gaps=gaps,
    )


def _score_location_coverage(seed: dict, graph: dict) -> CriterionScore:
    expected = (seed.get("expected") or {}).get("locations") or []
    expected_ids = [l.get("id") if isinstance(l, dict) else l for l in expected]
    expected_ids = [x for x in expected_ids if x]
    loc_present = set((graph.get("locations") or {}).keys())
    matched = [x for x in expected_ids if x in loc_present]
    missing = [x for x in expected_ids if x not in loc_present]
    score = (len(matched) / len(expected_ids)) if expected_ids else 1.0
    return CriterionScore(
        name="location_coverage",
        weight=1.5,
        score=score,
        detail=f"{len(matched)}/{len(expected_ids)} expected locations present",
        gaps=[f"missing location: {l}" for l in missing],
    )


def _score_prop_coverage(seed: dict, graph: dict) -> CriterionScore:
    expected = (seed.get("expected") or {}).get("props") or []
    expected_ids = [p.get("id") if isinstance(p, dict) else p for p in expected]
    expected_ids = [x for x in expected_ids if x]
    prop_present = set((graph.get("props") or {}).keys())
    matched = [x for x in expected_ids if x in prop_present]
    missing = [x for x in expected_ids if x not in prop_present]
    score = (len(matched) / len(expected_ids)) if expected_ids else 1.0
    return CriterionScore(
        name="prop_coverage",
        weight=1.0,
        score=score,
        detail=f"{len(matched)}/{len(expected_ids)} expected props present",
        gaps=[f"missing prop: {p}" for p in missing],
    )


def _score_frames_count(seed: dict, graph: dict) -> CriterionScore:
    expected = (seed.get("expected") or {}).get("frames_count") or {}
    target = expected.get("exact")
    minv = expected.get("min")
    maxv = expected.get("max")
    actual = len(graph.get("frames") or {})
    if target is not None:
        score = 1.0 if actual == target else max(0.0, 1.0 - abs(actual - target) / max(target, 1))
        return CriterionScore(
            name="frames_count",
            weight=1.0,
            score=score,
            detail=f"actual={actual}, target={target}",
            gaps=[] if actual == target else [f"actual={actual}, target={target}"],
        )
    if minv is not None and maxv is not None:
        if minv <= actual <= maxv:
            return CriterionScore("frames_count", 1.0, 1.0, f"actual={actual}, range=[{minv},{maxv}]")
        return CriterionScore(
            "frames_count", 1.0, 0.0,
            f"actual={actual} outside [{minv},{maxv}]",
            [f"frames_count out of range: {actual}"],
        )
    return CriterionScore("frames_count", 1.0, 1.0, "(no target specified)")


def _score_scene_count(seed: dict, graph: dict) -> CriterionScore:
    expected = (seed.get("expected") or {}).get("scenes_count") or {}
    minv = expected.get("min")
    maxv = expected.get("max")
    actual = len(graph.get("scenes") or {})
    if minv is not None and maxv is not None:
        if minv <= actual <= maxv:
            return CriterionScore("scenes_count", 1.0, 1.0, f"actual={actual}, range=[{minv},{maxv}]")
        return CriterionScore(
            "scenes_count", 1.0, 0.0,
            f"actual={actual} outside [{minv},{maxv}]",
            [f"scenes_count out of range: {actual}"],
        )
    return CriterionScore("scenes_count", 1.0, 1.0, "(no range specified)")


def _score_source_anchor_recall(seed: dict, graph: dict) -> CriterionScore:
    anchors = (seed.get("expected") or {}).get("source_anchors") or []
    skel_text = (graph.get("_skeleton_text") or "").lower()
    if not anchors or not skel_text:
        return CriterionScore("source_anchor_recall", 1.5, 1.0, "(skipped — no anchors or no skeleton)")
    matched = []
    missing = []
    for a in anchors:
        a_lower = (a or "").lower().strip()
        if not a_lower:
            continue
        words = a_lower.split()
        if len(words) <= 5:
            present = a_lower in skel_text
        else:
            present = any(
                " ".join(words[i:i + 5]) in skel_text
                for i in range(len(words) - 4)
            )
        (matched if present else missing).append(a)
    score = len(matched) / (len(matched) + len(missing)) if (matched or missing) else 1.0
    return CriterionScore(
        name="source_anchor_recall",
        weight=1.5,
        score=score,
        detail=f"{len(matched)}/{len(matched) + len(missing)} expected anchors recalled",
        gaps=[f"unrecalled anchor: {a!r}" for a in missing],
    )


def _score_schema_field_population(seed: dict, graph: dict) -> CriterionScore:
    """Aggregate null-rate across the populated nodes. Lower null rate
    = higher score. Skips fields known to be Phase-6-only (video, audio).
    """
    deferred_fields = {
        "video_path", "video_storage_object_path", "video_storage_bucket",
        "video_extension_prompt", "video_extension_paths",
        "background_sound", "background_music",
        "framing_tier", "explicit_time", "rule",  # already-recommended deprecations
    }
    populations = [
        ("frames", graph.get("frames")),
        ("cast_frame_states", graph.get("cast_frame_states")),
        ("prop_frame_states", graph.get("prop_frame_states")),
        ("location_frame_states", graph.get("location_frame_states")),
    ]
    total = 0
    nulls = 0
    for name, container in populations:
        if not container:
            continue
        for v in (container.values() if isinstance(container, dict) else []):
            if not isinstance(v, dict):
                continue
            for k, val in v.items():
                if k in deferred_fields:
                    continue
                total += 1
                if val in (None, "", [], {}):
                    nulls += 1
    if total == 0:
        return CriterionScore("schema_field_population", 1.0, 1.0, "(no records)")
    populated = total - nulls
    score = populated / total
    return CriterionScore(
        name="schema_field_population",
        weight=1.0,
        score=score,
        detail=f"{populated}/{total} non-deferred fields populated ({nulls} nulls)",
    )


def _score_continuity_signal_count(seed: dict, graph: dict) -> CriterionScore:
    """Run the continuity-drift guiding agent against every scene; score
    inversely to the number of issues raised."""
    agent = GUIDING_AGENTS_BY_ID["guiding.continuity_drift"]
    scenes = sorted({(f.get("scene_id") or "") for f in (graph.get("frames") or {}).values()})
    scenes = [s for s in scenes if s]
    issue_count = 0
    for s in scenes:
        emitted = agent.emit(seed, graph, s) or ""
        issue_count += emitted.count("\n  - ")
    if not scenes:
        return CriterionScore("continuity_drift_free", 1.0, 1.0, "(no frames)")
    # 0 issues = 1.0, 1+ issues degrade linearly to 0 by the time we
    # hit one issue per scene.
    score = max(0.0, 1.0 - (issue_count / max(1, len(scenes))))
    return CriterionScore(
        name="continuity_drift_free",
        weight=1.0,
        score=score,
        detail=f"{issue_count} drift issues across {len(scenes)} scenes",
    )


def grade(seed: dict, graph: dict) -> AuditReport:
    rep = AuditReport(
        project_id=seed.get("project_id", "(unknown)"),
        seed_path=seed.get("_seed_path", ""),
    )
    rep.criteria = [
        _score_cast_coverage(seed, graph),
        _score_state_tag_coverage(seed, graph),
        _score_location_coverage(seed, graph),
        _score_prop_coverage(seed, graph),
        _score_frames_count(seed, graph),
        _score_scene_count(seed, graph),
        _score_source_anchor_recall(seed, graph),
        _score_schema_field_population(seed, graph),
        _score_continuity_signal_count(seed, graph),
    ]
    return rep


def render_report(rep: AuditReport) -> str:
    lines = []
    lines.append(f"Audit report — project {rep.project_id}")
    lines.append("=" * 68)
    for c in rep.criteria:
        bar = "█" * int(c.score * 20)
        bar = bar.ljust(20, "·")
        pct = f"{c.score * 100:5.1f}%"
        lines.append(f"  {c.name:<28} [{bar}] {pct}  weight={c.weight:.1f}  {c.detail}")
        for g in c.gaps[:3]:
            lines.append(f"      ↳ {g}")
        if len(c.gaps) > 3:
            lines.append(f"      ↳ (... +{len(c.gaps) - 3} more)")
    lines.append("─" * 68)
    lines.append(f"  TOTAL                       {rep.total:5.1f}% (weighted)")
    return "\n".join(lines)


def render_compositions(seed: dict, graph: dict) -> str:
    """Preview which guidance each composition would emit on the
    current graph. Doesn't run Phase 2; just shows the agent output."""
    compositions = seed.get("guiding_compositions") or {}
    if not compositions:
        return "(no guiding_compositions defined in seed)"
    lines = []
    scenes = sorted({(f.get("scene_id") or "") for f in (graph.get("frames") or {}).values()})
    scene_numbers = [int(s.split("_", 1)[1]) for s in scenes if s.startswith("scene_")]
    for name, cfg in compositions.items():
        agents = select_agents(cfg.get("agents"))
        lines.append(f"\n=== composition: {name}  ({cfg.get('description','')}) ===")
        lines.append(f"    agents: {', '.join(a.agent_id for a in agents) if agents else '(none — schema keepers only)'}")
        guidance = build_guiding_context_by_scene(
            seed, graph, scene_numbers, agents=agents,
        ) if agents else {}
        if not guidance:
            lines.append("    (no guidance emitted — graph is consistent or agents=[])")
            continue
        for sn, block in guidance.items():
            lines.append(f"    scene_{sn:02d}:")
            for line in block.splitlines():
                lines.append(f"      {line}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Morpheus Wire audit harness")
    sub = parser.add_subparsers(dest="cmd", required=True)

    score_p = sub.add_parser("score", help="Score a project's graph against a seed checklist")
    score_p.add_argument("--seed", required=True)
    score_p.add_argument("--project", required=True)

    comp_p = sub.add_parser("compositions", help="Preview each guiding composition's output on the existing graph")
    comp_p.add_argument("--seed", required=True)
    comp_p.add_argument("--project", required=True)

    args = parser.parse_args(argv)

    seed = load_seed(args.seed)
    seed["_seed_path"] = str(args.seed)
    project_dir = find_project_dir(args.project)
    graph = load_graph(project_dir)

    if args.cmd == "score":
        report = grade(seed, graph)
        print(render_report(report))
        return 0
    if args.cmd == "compositions":
        report = grade(seed, graph)
        print(render_report(report))
        print()
        print(render_compositions(seed, graph))
        return 0
    parser.error(f"unknown cmd {args.cmd!r}")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
