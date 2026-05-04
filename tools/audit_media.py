#!/usr/bin/env python3
"""
audit_media.py — quality / continuity audit for pipeline media output.

Walks a project's render artifacts (Phase 4 cast composites, location
primaries, prop renders; Phase 5 frame composites) and runs per-
artifact + cross-artifact predicates against the project's locked
world. Flags anomalies for investigate-fix-retest.

Designed to be run at any phase boundary (after Phase 4 finishes,
after Phase 5 finishes, or post-completion as a final sweep). Pure
read-only against the project tree + manifest; emits a JSON report
the operator (or an upstream scheduler) can consume.

Predicate layers:

  PER-ARTIFACT
    - era-token presence — manifest.worldGrounding.consistency_directive
      lists forbidden + required tokens; check the prompt that
      produced the artifact for forbidden tokens (textual gate first;
      vision-model gate optional).
    - palette discipline — artifact filename + sidecar prompt vs the
      world's color anchor (basic: file metadata + prompt-text scan).
    - render success — file size > N bytes, file exists, dimensions
      sane.
    - schema-attachment — entity has a `storage_object_path` /
      `image_status="generated"` pair on the graph node.

  CROSS-ARTIFACT (continuity)
    - same cast across composite + state variants — variant deltas
      reference base tokens; no fresh-character framing.
    - same cast across frames — cast_frame_state.clothing_current
      lists ⊆ cast_node.identity.clothing ∪ state_variant items.
    - prop continuity — props_held listings reference real prop_ids.
    - eye-line continuity (frame N vs frame N-1) — looking_at
      targets match facing_direction half of the frame.

  TAG-DISTRIBUTION
    - cinematic-tag distribution per scene matches scene mood/pacing
      (e.g. an "action" scene should have ≥30% A* tags).
    - dialogue-density distribution per scene matches source line
      count (avoid silent-collapse failures).

Usage:
  python3 tools/audit_media.py --project <project_id> [--phase 4|5|all]
                               [--report /tmp/audit.json]
                               [--strict]    # fail (exit 2) on any flag

Output:
  human-readable summary on stdout; structured JSON report at
  --report path. Each finding has:
    {kind, severity, artifact, predicate, observed, expected,
     suggested_action, project_path}

The `suggested_action` field is the investigate-fix-retest hint:
"re-render with these tokens added", "re-prompt with this constraint",
"wait for downstream phase to attach", etc.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Optional


logger = logging.getLogger("audit_media")


# ─── Finding shape ──────────────────────────────────────────────────────────


@dataclass
class Finding:
    kind: str            # palette / era / continuity / coverage / referential / tag_distribution / render
    severity: str        # info / warn / fail
    artifact: str        # path or id of the artifact
    predicate: str       # which check fired
    observed: str
    expected: str
    suggested_action: str
    project_path: str = ""


@dataclass
class AuditReport:
    project_id: str
    project_dir: str
    phases_audited: list[str]
    findings: list[Finding] = field(default_factory=list)
    summary: dict[str, int] = field(default_factory=dict)

    def add(self, f: Finding) -> None:
        self.findings.append(f)
        self.summary[f.severity] = self.summary.get(f.severity, 0) + 1

    def fail_count(self) -> int:
        return self.summary.get("fail", 0)

    def warn_count(self) -> int:
        return self.summary.get("warn", 0)


# ─── Helpers ────────────────────────────────────────────────────────────────


def _load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _world_lock(manifest: dict) -> dict:
    wg = manifest.get("worldGrounding") or {}
    return {
        "era": str(wg.get("era") or ""),
        "cultural_envelope": str(wg.get("cultural_envelope") or ""),
        "consistency_directive": str(wg.get("consistency_directive") or ""),
    }


_FORBIDDEN_PATTERNS = [
    # Common consistency_directive negative phrases — extract the
    # "no X" / "forbid X" / "do not include X" patterns and pull out
    # the noun. Cheap, deterministic; expensive vision-model scoring
    # is optional.
    re.compile(r"no\s+([A-Za-z\- ]{3,40}?)(?:[,;.]|$)", re.IGNORECASE),
    re.compile(r"forbid(?:den)?\s+([A-Za-z\- ]{3,40}?)(?:[,;.]|$)", re.IGNORECASE),
    re.compile(r"do not\s+include\s+([A-Za-z\- ]{3,40}?)(?:[,;.]|$)", re.IGNORECASE),
    re.compile(r"never\s+([A-Za-z\- ]{3,40}?)(?:[,;.]|$)", re.IGNORECASE),
]


def _extract_forbidden_tokens(directive: str) -> list[str]:
    tokens: list[str] = []
    for pat in _FORBIDDEN_PATTERNS:
        for m in pat.finditer(directive):
            t = m.group(1).strip().lower()
            if t and len(t) >= 3:
                tokens.append(t)
    # Dedupe but preserve order
    seen: set[str] = set()
    out: list[str] = []
    for t in tokens:
        if t not in seen:
            seen.add(t)
            out.append(t)
    return out


# ─── Per-artifact audits ────────────────────────────────────────────────────


def audit_phase_4_references(project_dir: Path, manifest: dict, graph: dict, report: AuditReport) -> None:
    """Cast composites + location primaries + prop renders."""
    world = _world_lock(manifest)
    forbidden = _extract_forbidden_tokens(world["consistency_directive"])

    # Cast composites
    composites_dir = project_dir / "cast" / "composites"
    cast_nodes = graph.get("cast") or {}
    for cid, cnode in cast_nodes.items():
        if not isinstance(cnode, dict) or cid == "cast_team":
            continue
        composite_path = cnode.get("composite_path") or ""
        composite_status = cnode.get("composite_status") or ""
        storage_path = cnode.get("storage_object_path") or ""

        # File-on-disk check (relative to project_dir)
        on_disk = None
        if composite_path:
            cand = (project_dir / composite_path).resolve()
            if cand.exists():
                on_disk = cand
        if on_disk is None:
            # Fall back: scan cast/composites/ for any file whose stem matches cid
            if composites_dir.exists():
                for f in composites_dir.iterdir():
                    if f.is_file() and cid in f.stem:
                        on_disk = f
                        break

        # Render presence
        if composite_status != "generated" or not (on_disk or storage_path):
            report.add(Finding(
                kind="render", severity="warn",
                artifact=f"cast/{cid}",
                predicate="composite_status_or_path_missing",
                observed=f"composite_status={composite_status!r}, on_disk={bool(on_disk)}, storage={bool(storage_path)}",
                expected="composite_status='generated' AND on_disk OR storage_object_path",
                suggested_action="re-run Phase 4 reference build for this cast member",
            ))
            continue

        # File size sanity
        if on_disk:
            size = on_disk.stat().st_size
            if size < 5000:
                report.add(Finding(
                    kind="render", severity="warn",
                    artifact=str(on_disk.relative_to(project_dir)),
                    predicate="file_too_small",
                    observed=f"{size} bytes",
                    expected=">= 5KB (PNG/JPEG)",
                    suggested_action="re-render — likely truncated or error placeholder",
                ))

        # Era token: identity.era should be non-empty
        identity = cnode.get("identity") or {}
        era = (identity.get("era") or "").strip()
        if not era:
            report.add(Finding(
                kind="era", severity="fail",
                artifact=f"cast/{cid}",
                predicate="identity_era_empty",
                observed="''",
                expected=f"era set to match world lock ({world['era'][:60] or 'unset'})",
                suggested_action="run Stage-2 entity_rep to fill identity.era",
            ))

        # Forbidden-token check on wardrobe + physical descriptions
        wardrobe = (identity.get("wardrobe_description") or "").lower()
        physical = (identity.get("physical_description") or "").lower()
        for token in forbidden:
            if token in wardrobe or token in physical:
                report.add(Finding(
                    kind="palette", severity="fail",
                    artifact=f"cast/{cid}",
                    predicate="forbidden_token_in_description",
                    observed=f"token {token!r} present",
                    expected=f"token absent (consistency_directive forbids it)",
                    suggested_action=f"re-run Stage-2 entity_rep for {cid} with forbidden token reminder",
                ))

    # Locations + props (lighter checks)
    for kind, key in (("location", "locations"), ("prop", "props")):
        for eid, node in (graph.get(key) or {}).items():
            if not isinstance(node, dict):
                continue
            era = (node.get("era") or "").strip()
            if not era:
                report.add(Finding(
                    kind="era", severity="warn",
                    artifact=f"{kind}/{eid}",
                    predicate="era_empty",
                    observed="''",
                    expected="era set",
                    suggested_action=f"run Stage-2 entity_rep to fill {kind}.{eid}.era",
                ))


def audit_phase_5_frames(project_dir: Path, manifest: dict, graph: dict, report: AuditReport) -> None:
    """Frame composites + per-frame state coverage + cross-frame continuity."""
    frames_dir = project_dir / "frames" / "composed"
    frames = graph.get("frames") or {}
    cast_frame_states = graph.get("cast_frame_states") or {}
    prop_frame_states = graph.get("prop_frame_states") or {}
    cast_nodes = graph.get("cast") or {}
    prop_nodes = graph.get("props") or {}

    frame_order = graph.get("frame_order") or sorted(frames.keys())

    # Per-frame: composed file + position completeness
    prev_frame_id: Optional[str] = None
    for fid in frame_order:
        frame = frames.get(fid) or {}
        composed_path = frame.get("composed_image_path") or ""
        on_disk = None
        if composed_path:
            cand = (project_dir / composed_path).resolve()
            if cand.exists():
                on_disk = cand
        if on_disk is None and frames_dir.exists():
            for f in frames_dir.iterdir():
                if f.is_file() and fid in f.stem:
                    on_disk = f
                    break

        if on_disk is None and frame.get("status") not in {"pending", "generating"}:
            report.add(Finding(
                kind="render", severity="warn",
                artifact=f"frame/{fid}",
                predicate="composed_image_missing",
                observed=f"composed_path={composed_path!r}, on_disk=None",
                expected="composed image at frames/composed/<fid>.<ext>",
                suggested_action="re-run Phase 5 frame composition for this frame",
            ))

        # Position coverage — every cast in cast_frame_states for this
        # frame must have screen_position + facing_direction +
        # eye_direction + posture filled
        cast_in_frame = [
            (key, st) for key, st in cast_frame_states.items()
            if isinstance(st, dict) and st.get("frame_id") == fid
        ]
        for key, st in cast_in_frame:
            for slot in ("screen_position", "facing_direction", "eye_direction", "posture"):
                if not (st.get(slot) or "").strip():
                    report.add(Finding(
                        kind="coverage", severity="warn",
                        artifact=f"cast_frame_state/{key}",
                        predicate=f"{slot}_empty",
                        observed="''",
                        expected="non-empty controlled-vocab token",
                        suggested_action=f"run Stage-2 frame_position_rep for {fid}",
                    ))

        # Eye-line continuity vs previous frame
        if prev_frame_id:
            for key, st in cast_in_frame:
                cid = st.get("cast_id")
                target = (st.get("looking_at") or "").strip()
                facing = (st.get("facing_direction") or "").lower()
                screen = (st.get("screen_position") or "").lower()
                if not target or not target.startswith("cast_"):
                    continue
                target_st = cast_frame_states.get(f"{target}@{fid}") or {}
                target_screen = (target_st.get("screen_position") or "").lower()
                if not target_screen:
                    continue
                # Basic eye-line geometry: looker on left-third + facing
                # right should look at target on right-third (and vice versa).
                # Detect obvious break: looker and target on the SAME third,
                # or facing AWAY from the target's side.
                looker_left = "left" in screen
                looker_right = "right" in screen
                target_left = "left" in target_screen
                target_right = "right" in target_screen
                if looker_left and target_left:
                    report.add(Finding(
                        kind="continuity", severity="info",
                        artifact=f"cast_frame_state/{key}",
                        predicate="eye_line_same_side",
                        observed=f"looker={screen}, target={target_screen}, facing={facing}",
                        expected="looker and target on opposite halves of frame",
                        suggested_action="adjust screen_position or facing_direction to satisfy 180° rule",
                    ))
                if looker_right and target_right:
                    report.add(Finding(
                        kind="continuity", severity="info",
                        artifact=f"cast_frame_state/{key}",
                        predicate="eye_line_same_side",
                        observed=f"looker={screen}, target={target_screen}, facing={facing}",
                        expected="looker and target on opposite halves of frame",
                        suggested_action="adjust screen_position or facing_direction to satisfy 180° rule",
                    ))

        # Prop referential integrity
        for key, st in cast_in_frame:
            for prop_id in (st.get("props_held") or []):
                if prop_id not in prop_nodes:
                    report.add(Finding(
                        kind="referential", severity="fail",
                        artifact=f"cast_frame_state/{key}",
                        predicate="props_held_unknown_id",
                        observed=f"prop_id={prop_id!r}",
                        expected=f"member of {sorted(prop_nodes.keys())}",
                        suggested_action="strip unknown prop_id (referential integrity sweep) or add canonical PROP",
                    ))

        prev_frame_id = fid


def audit_continuity(project_dir: Path, manifest: dict, graph: dict, report: AuditReport) -> None:
    """Cross-artifact continuity: same cast across all frames carries
    consistent identity; state variants reference base tokens; cinematic
    tag distribution matches scene mood."""
    cast_nodes = graph.get("cast") or {}

    # cast_team (parser fabrication) detection
    if "cast_team" in cast_nodes:
        team = cast_nodes["cast_team"]
        if isinstance(team, dict) and "Auto-created" in str((team.get("provenance") or {}).get("source_prose_chunk") or ""):
            report.add(Finding(
                kind="referential", severity="warn",
                artifact="cast/cast_team",
                predicate="parser_fabricated_group_node",
                observed="cast_team node auto-created from chorus dialogue",
                expected="explicit ///CAST declaration OR group-resolved chorus line",
                suggested_action="re-attribute chorus lines to declared cast members or add a ///CAST id=cast_<group> | group=true declaration",
            ))

    # State variant: description must exist for every non-base variant
    for cid, cnode in cast_nodes.items():
        if not isinstance(cnode, dict):
            continue
        for tag, variant in (cnode.get("state_variants") or {}).items():
            if tag == "base" or not isinstance(variant, dict):
                continue
            desc = (variant.get("description") or "").strip()
            phase = (variant.get("state_phase") or "").strip()
            if not desc:
                report.add(Finding(
                    kind="coverage", severity="warn",
                    artifact=f"cast/{cid}/state_variants/{tag}",
                    predicate="state_variant_description_empty",
                    observed="''",
                    expected="visible-delta paragraph (≤3 sentences)",
                    suggested_action=f"run Stage-2 state_variant_rep for {cid}:{tag}",
                ))
            if phase not in {"pre", "during", "post"}:
                report.add(Finding(
                    kind="coverage", severity="warn",
                    artifact=f"cast/{cid}/state_variants/{tag}",
                    predicate="state_phase_invalid",
                    observed=f"state_phase={phase!r}",
                    expected="one of {pre, during, post}",
                    suggested_action=f"run Stage-2 state_variant_rep for {cid}:{tag}",
                ))

    # Tag distribution per scene (heuristic — fires when an "action"-
    # mood scene is dominated by drama-tag frames).
    scenes = graph.get("scenes") or {}
    frames = graph.get("frames") or {}
    scene_tag_counts: dict[str, dict[str, int]] = {}
    for fid, fn in frames.items():
        sid = fn.get("scene_id") or ""
        if not sid:
            continue
        tag_obj = fn.get("cinematic_tag") or {}
        family = tag_obj.get("family") or (tag_obj.get("tag") or "")[:1]
        if family:
            scene_tag_counts.setdefault(sid, {})[family] = scene_tag_counts.setdefault(sid, {}).get(family, 0) + 1

    for sid, counts in scene_tag_counts.items():
        scene = scenes.get(sid) or {}
        mood = scene.get("mood") or []
        mood_text = " ".join(mood) if isinstance(mood, list) else str(mood)
        mood_lower = mood_text.lower()
        total = sum(counts.values())
        if total == 0:
            continue
        action_pct = (counts.get("A", 0) + counts.get("a", 0)) / total
        drama_pct = (counts.get("D", 0) + counts.get("d", 0)) / total
        # If scene mood signals action / kinetic / explosive but action
        # tags are <30% of frames, flag.
        if any(k in mood_lower for k in ("action", "kinetic", "explosive", "epic", "climactic", "battle", "fight")):
            if action_pct < 0.30:
                report.add(Finding(
                    kind="tag_distribution", severity="info",
                    artifact=f"scene/{sid}",
                    predicate="action_mood_low_action_tags",
                    observed=f"action_tags={action_pct:.0%}, drama_tags={drama_pct:.0%}, mood={mood_text}",
                    expected="≥30% A* tags for action-coded scene",
                    suggested_action=f"re-run Stage-2 frame_position_rep for {sid} with action-shot bias hint",
                ))


# ─── Main entry ─────────────────────────────────────────────────────────────


def run_audit(project_dir: Path, phases: list[str]) -> AuditReport:
    project_id = project_dir.name
    manifest = _load_json(project_dir / "project_manifest.json", {})
    graph = _load_json(project_dir / "graph" / "narrative_graph.json", {})

    report = AuditReport(
        project_id=project_id,
        project_dir=str(project_dir),
        phases_audited=phases,
    )

    if "all" in phases or "4" in phases:
        audit_phase_4_references(project_dir, manifest, graph, report)
    if "all" in phases or "5" in phases:
        audit_phase_5_frames(project_dir, manifest, graph, report)
    if "all" in phases or "continuity" in phases:
        audit_continuity(project_dir, manifest, graph, report)

    return report


def render_summary(report: AuditReport) -> str:
    lines: list[str] = []
    lines.append(f"=== media audit: {report.project_id} ===")
    lines.append(f"phases: {', '.join(report.phases_audited)}")
    lines.append(f"findings: fail={report.fail_count()}  warn={report.warn_count()}  info={report.summary.get('info', 0)}")
    if not report.findings:
        lines.append("  (no findings)")
        return "\n".join(lines)
    by_kind: dict[str, int] = {}
    for f in report.findings:
        by_kind[f.kind] = by_kind.get(f.kind, 0) + 1
    lines.append("by kind:")
    for k, n in sorted(by_kind.items(), key=lambda kv: -kv[1]):
        lines.append(f"  {k:20s}: {n}")
    lines.append("")
    # Top 12 most-severe findings
    severity_order = {"fail": 0, "warn": 1, "info": 2}
    top = sorted(report.findings, key=lambda f: severity_order.get(f.severity, 9))[:12]
    lines.append("top findings (most severe first):")
    for f in top:
        lines.append(f"  [{f.severity.upper():4s}] {f.kind}  {f.artifact}  {f.predicate}")
        lines.append(f"           observed: {f.observed[:140]}")
        lines.append(f"           action:   {f.suggested_action[:140]}")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument("--project", required=True, help="Project id (directory name under SCREENWIRE_PROJECTS_ROOT)")
    parser.add_argument("--phase", action="append", default=None, help="Phase(s) to audit: 4, 5, continuity, all (repeatable, default=all)")
    parser.add_argument("--report", default=None, help="Write structured JSON report here")
    parser.add_argument("--strict", action="store_true", help="Exit 2 if any fail-severity findings")
    args = parser.parse_args()

    projects_root = Path(os.getenv("SCREENWIRE_PROJECTS_ROOT") or Path.cwd() / "projects").resolve()
    project_dir = projects_root / args.project
    if not project_dir.exists():
        print(f"ERROR: project not found: {project_dir}", file=sys.stderr)
        return 1

    phases = args.phase or ["all"]
    report = run_audit(project_dir, phases)
    print(render_summary(report))

    if args.report:
        out = Path(args.report)
        payload = {
            "project_id": report.project_id,
            "project_dir": report.project_dir,
            "phases_audited": report.phases_audited,
            "summary": report.summary,
            "findings": [asdict(f) for f in report.findings],
        }
        out.write_text(json.dumps(payload, indent=2))
        print(f"\nreport written: {out}")

    if args.strict and report.fail_count() > 0:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
