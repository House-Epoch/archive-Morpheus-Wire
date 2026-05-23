"""Per-run PDF frame report renderer.

Stack: Jinja2 → markdown source → weasyprint → PDF.

Fallback: if Jinja2 is missing, raise. If weasyprint is missing, write the
markdown source and warn — the .md alone is diffable across runs.

The "assembled rendering prompt" per frame is built mechanically from
FrameNode fields so the report shows the same frame-owned state that production
prompt assembly consumes.
"""

from __future__ import annotations

import json
import logging
from collections import defaultdict
from pathlib import Path
from typing import Any

logger = logging.getLogger("rep_overlay.report")


def _load_jsons(run_dir: Path) -> dict[str, Any]:
    out: dict[str, Any] = {
        "summary": {},
        "graph": {},
        "theta_history": [],
        "decisions_by_round": {},
        "sensitivities_by_round": {},
    }
    summary_path = run_dir / "run_summary.json"
    graph_path = run_dir / "narrative_graph.json"
    theta_path = run_dir / "theta_history.json"
    legacy_theta_path = run_dir / "θ_history.json"
    if summary_path.exists():
        out["summary"] = json.loads(summary_path.read_text(encoding="utf-8"))
    if graph_path.exists():
        out["graph"] = json.loads(graph_path.read_text(encoding="utf-8"))
    if theta_path.exists():
        out["theta_history"] = json.loads(theta_path.read_text(encoding="utf-8"))
    elif legacy_theta_path.exists():
        out["theta_history"] = json.loads(legacy_theta_path.read_text(encoding="utf-8"))

    decisions_dir = run_dir / "decisions"
    if decisions_dir.exists():
        for fp in sorted(decisions_dir.glob("round_*.json")):
            out["decisions_by_round"][fp.stem] = json.loads(fp.read_text(encoding="utf-8"))
    sens_dir = run_dir / "sensitivities"
    if sens_dir.exists():
        for fp in sorted(sens_dir.glob("round_*.json")):
            out["sensitivities_by_round"][fp.stem] = json.loads(fp.read_text(encoding="utf-8"))
    return out


def _index_by_frame(decisions_by_round: dict, sensitivities_by_round: dict, frame_ids: list[str]) -> dict:
    """Index every decision/sensitivity by frame for the per-frame sections."""
    frame_position_by_frame: dict[str, list[dict]] = defaultdict(list)
    state_variants_by_frame: dict[str, list[dict]] = defaultdict(list)
    shot_composition_by_frame: dict[str, dict] = {}
    continuity_by_frame: dict[str, list[dict]] = defaultdict(list)
    rational_logic_by_frame: dict[str, list[dict]] = defaultdict(list)
    sensitivities_by_frame: dict[str, list[dict]] = defaultdict(list)

    # Index state variants by (cast_id, state_tag) so we can resolve them from
    # cast_visible[i].state on each frame downstream.
    state_variants_by_key: dict[tuple[str, str], dict] = {}

    for round_key, by_worker in decisions_by_round.items():
        for worker, decisions in by_worker.items():
            for d in decisions:
                fid = d.get("frame_id") or ""
                if worker == "frame_position_rep" and fid:
                    # Tolerate three shapes:
                    # (a) {cast_id, fields:{...}}            — prompt-spec shape
                    # (b) {cast_frame_states:{cast_X:{...}}} — nested dict shape
                    # (c) {cast_id, frame_id, screen_position, posture, ...} — flat shape
                    if "cast_frame_states" in d and isinstance(d["cast_frame_states"], dict):
                        for cid, fields in d["cast_frame_states"].items():
                            frame_position_by_frame[fid].append({
                                "cast_id": cid,
                                "fields": fields or {},
                            })
                    elif "fields" in d and isinstance(d["fields"], dict):
                        frame_position_by_frame[fid].append({
                            "cast_id": d.get("cast_id", "?"),
                            "fields": d["fields"],
                        })
                    elif "cast_id" in d:
                        # flat shape — every cast_frame_state field lives at the
                        # top level alongside cast_id and frame_id
                        flat_fields = {
                            k: v for k, v in d.items()
                            if k not in {"cast_id", "frame_id"}
                        }
                        frame_position_by_frame[fid].append({
                            "cast_id": d["cast_id"],
                            "fields": flat_fields,
                        })
                elif worker == "state_variant_rep":
                    cid = d.get("cast_id") or ""
                    tag = d.get("state_tag") or ""
                    if cid and tag:
                        state_variants_by_key[(cid, tag)] = d
                    target_fid = d.get("frame_id") or ""
                    if target_fid:
                        state_variants_by_frame[target_fid].append(d)
                elif worker == "shot_composition" and fid:
                    shot_composition_by_frame[fid] = d
                elif worker == "cast_continuity":
                    # corrections may target a specific frame via field_path
                    for c in d.get("continuity_corrections", []) if isinstance(d, dict) else []:
                        target = ""
                        fp = c.get("field_path", "")
                        for fid_cand in frame_ids:
                            if fid_cand in fp:
                                target = fid_cand
                                break
                        continuity_by_frame[target or "__global__"].append(c)
                elif worker == "rational_logic":
                    fp = d.get("field_path", "")
                    target = ""
                    for fid_cand in frame_ids:
                        if fid_cand in fp:
                            target = fid_cand
                            break
                    rational_logic_by_frame[target or "__global__"].append(d)

    # findings live in result.findings rather than decisions for rational_logic
    # — but our harness records them in decisions for simplicity in this layer.
    # Add a second sweep over sensitivities to bucket by frame mention.
    for round_key, by_worker in sensitivities_by_round.items():
        for worker, sens_list in by_worker.items():
            for s in sens_list:
                fp = (s.get("field_path") or "")
                target = ""
                for fid_cand in frame_ids:
                    if fid_cand in fp:
                        target = fid_cand
                        break
                bucket = sensitivities_by_frame[target or "__global__"]
                bucket.append({**s, "writer": f"{worker}:{round_key}"})

    return {
        "frame_position_by_frame": dict(frame_position_by_frame),
        "state_variants_by_frame": dict(state_variants_by_frame),
        "state_variants_by_key": state_variants_by_key,
        "shot_composition_by_frame": shot_composition_by_frame,
        "continuity_by_frame": dict(continuity_by_frame),
        "rational_logic_by_frame": dict(rational_logic_by_frame),
        "sensitivities_by_frame": dict(sensitivities_by_frame),
    }


# ─── REP-relevant schema field lists (mirrors pipeline/graph/schema.py) ────

# ─── REP-overlay tracked fields (post-deprecation pass) ─────────────────────
# Slimmed per user directive — see pipeline/graph/schema.py for the
# ACTIVE FIELDS vs DEPRECATED lists per node class.

# Entity-REP owns the identity scaffold (excluding deprecated wardrobe_description)
CAST_IDENTITY_SCAFFOLD_FIELDS = [
    "age_descriptor", "gender", "ethnicity", "build", "skin",
    "hair_length", "hair_style", "hair_color",
    "physical_description",
    "era", "cultural_grounding",
]

# Physical-Detail-REP owns anatomical render-primitives
CAST_PHYSICAL_DETAIL_FIELDS = [
    "head", "eyes", "hair", "face", "stature", "upperbody", "lowerbody",
]

# DEPRECATED — Cast wardrobe baseline removed from tracking.
# State-Variant-REP now owns all per-appearance clothing via CastStateVariant.

# DEPRECATED — Cast voice removed from tracking entirely (no agent does voice).

# Cast frame state — fields that Frame-Position-REP owns per appearance,
# post-deprecation pass. DROPPED: frame_role, voice_quality,
# facing_direction (→ head_facing+body_facing), spatial_position (→ depth+position),
# screen_position (→ position), looking_at (→ eye_direction),
# emotion (→ FrameNode.emotion), emotion_intensity.
CAST_FRAME_STATE_FIELDS = [
    "position", "depth", "head_facing", "body_facing",
    "eye_direction", "posture", "action", "movement", "acting_cue",
    "state", "active_state_tag", "clothing_state", "clothing_current",
    "injury", "hair_state",
    "props_held", "props_interacted", "prop_relations",
    "interaction_document",
]

# State variant fields
CAST_STATE_VARIANT_FIELDS = [
    "state_tag", "state_phase", "description", "clothing",
    "top", "bottom", "headwear", "footwear", "accessory", "condition",
]

# FrameNode REP-relevant fields after deprecation pass.
# DROPPED per user directive: emotional_arc, tension_delta, visual_flow_element,
# suggested_duration, action_summary, video_optimized_prompt_block,
# estimated_dialogue_duration_sec, primary_clip_duration_sec, continuity_chain,
# previous_frame_id, next_frame_id.
FRAME_NODE_FIELDS = [
    "frame_id", "scene_id", "sequence_index", "parent_beat_id",
    "location_id", "time_of_day", "framing_tier",
    "narrative_beat", "source_text",
    "shot_description", "background_visual_description",
    "lighting", "emotion", "tone_delivery",
    "sfx_description", "atmospheric_sound_description",
    "location_atmosphere_override", "location_lighting_override",
    "location_damage_level", "location_condition_modifiers",
    "is_dialogue", "speaker_tag", "dialogue_ids",
    "cast_visible", "cast_ids", "prop_visible", "prop_ids",
]


def _is_filled(value) -> bool:
    """A field is 'filled' if it's a non-empty/non-default value."""
    if value is None:
        return False
    if value == "":
        return False
    if value == "none":
        return False
    if isinstance(value, (list, dict)) and len(value) == 0:
        return False
    return True


def _state_variants_for_frame(frame: dict, state_variants_by_key: dict) -> list[dict]:
    """For each cast_visible[i] on a frame, resolve its variant by (cast_id, state)."""
    out: list[dict] = []
    for cv in frame.get("cast_visible") or []:
        if isinstance(cv, dict):
            cid = cv.get("cast_id") or ""
            tag = cv.get("state") or ""
        else:
            cid = str(cv)
            tag = "base"
        key = (cid, tag)
        variant = state_variants_by_key.get(key)
        if variant:
            row = {
                "cast_id": cid,
                "state_tag": tag,
                **(variant.get("fields") or {}),
            }
            # Pull fields from top level if they aren't nested
            for fkey in ("description", "state_phase", "clothing", "condition", "top", "bottom", "headwear", "footwear", "accessory"):
                if fkey in variant and fkey not in row:
                    row[fkey] = variant[fkey]
            out.append(row)
        else:
            out.append({"cast_id": cid, "state_tag": tag, "description": "(no variant resolved)"})
    return out


def _assemble_rendering_prompt(graph: dict, frame_id: str, shot_composition_by_frame: dict) -> str:
    """Build a mechanical prompt preview directly from FrameNode fields."""
    frame = (graph.get("frames") or {}).get(frame_id) or {}
    shot_block = shot_composition_by_frame.get(frame_id) or {}

    # cast_visible may be list[str] OR list[{"cast_id": ...}] depending on origin
    raw_cv = frame.get("cast_visible") or frame.get("cast_ids") or []
    cast_id_strings: list[str] = []
    for entry in raw_cv:
        if isinstance(entry, str):
            cast_id_strings.append(entry)
        elif isinstance(entry, dict):
            cid = entry.get("cast_id") or entry.get("id") or ""
            if cid:
                cast_id_strings.append(cid)

    raw_pv = frame.get("prop_visible") or frame.get("prop_ids") or []
    prop_id_strings: list[str] = []
    for entry in raw_pv:
        if isinstance(entry, str):
            prop_id_strings.append(entry)
        elif isinstance(entry, dict):
            pid = entry.get("prop_id") or entry.get("id") or ""
            if pid:
                prop_id_strings.append(pid)

    cast_state_lines: list[str] = []
    for entry in raw_cv:
        if not isinstance(entry, dict):
            continue
        cid = entry.get("cast_id") or entry.get("id") or ""
        parts = [
            f"cast_id={cid}",
            f"state={entry.get('state') or entry.get('active_state_tag') or 'base'}",
            f"position={entry.get('position') or entry.get('screen_position') or ''}",
            f"depth={entry.get('depth') or ''}",
            f"head_facing={entry.get('head_facing') or ''}",
            f"body_facing={entry.get('body_facing') or entry.get('facing_direction') or ''}",
            f"eye_direction={entry.get('eye_direction') or entry.get('looking_at') or ''}",
            f"interaction={entry.get('interaction_document') or ''}",
            f"media_path={entry.get('media_path') or ''}",
        ]
        cast_state_lines.append("  - " + " | ".join(part for part in parts if not part.endswith("=")))

    lines = [
        f"FRAME ID: {frame_id}",
        f"BEAT ID: {frame.get('parent_beat_id') or frame.get('scene_id') or '(none)'}",
        f"LOCATION: {frame.get('location_id') or '(none)'}",
        f"VISIBLE CAST: {', '.join(cast_id_strings) or '(none)'}",
        f"VISIBLE PROPS: {', '.join(prop_id_strings) or '(none)'}",
        "CAST FRAME STATE:",
        "\n".join(cast_state_lines) or "  (none)",
        f"BACKGROUND: {frame.get('background_visual_description') or '(none)'}",
        f"LIGHTING: {frame.get('lighting') or '(none)'}",
        f"EMOTION: {frame.get('emotion') or '(none)'}",
        "",
        "SHOT DESCRIPTION:",
        (shot_block.get("shot_description") if shot_block else None) or frame.get("shot_description") or "(empty)",
    ]
    # video_optimized_prompt_block is the canonical assembled string in
    # production; if Phase 4/5 has already written one to FrameNode, include it
    # at the bottom for reference.
    vop = frame.get("video_optimized_prompt_block") or ""
    if vop:
        lines.append("")
        lines.append("VIDEO OPTIMIZED PROMPT BLOCK (existing on FrameNode):")
        lines.append(vop)
    return "\n".join(lines)


def render_report(run_dir: Path, *, seed_dir: Path) -> Path:
    """Render frame_report.md + frame_report.pdf into run_dir.

    Returns path to the PDF (or .md if weasyprint is unavailable).
    """
    run_dir = Path(run_dir)
    seed_dir = Path(seed_dir)

    try:
        from jinja2 import Environment, FileSystemLoader, select_autoescape
    except ImportError as exc:
        raise RuntimeError(
            "jinja2 is required for the frame report. Install: pip install jinja2"
        ) from exc

    data = _load_jsons(run_dir)
    graph = data["graph"]
    frame_order = list(graph.get("frame_order") or [])
    frames = graph.get("frames") or {}
    if not frame_order and frames:
        frame_order = list(frames.keys())

    indexed = _index_by_frame(
        data["decisions_by_round"],
        data["sensitivities_by_round"],
        frame_order,
    )

    assembled = {
        fid: _assemble_rendering_prompt(graph, fid, indexed["shot_composition_by_frame"])
        for fid in frame_order
    }

    # Per-frame state variants resolved from cast_visible[i].state
    state_variants_by_appearance: dict[str, list[dict]] = {
        fid: _state_variants_for_frame(frames[fid], indexed["state_variants_by_key"])
        for fid in frame_order
        if fid in frames
    }

    # Per-frame R2 vs R4 frame_position diffs (Movie Coordination second-stage vote)
    fp_by_round: dict[str, dict[str, dict]] = {}  # round_key -> {(cast_id, frame_id): row}
    for round_key, by_worker in data["decisions_by_round"].items():
        fp_rows = by_worker.get("frame_position_rep") or []
        bucket: dict[tuple[str, str], dict] = {}
        for d in fp_rows:
            cid = d.get("cast_id") or ""
            fid = d.get("frame_id") or ""
            if cid and fid:
                # capture position fields whether nested or flat
                if "fields" in d and isinstance(d["fields"], dict):
                    flat = dict(d["fields"])
                else:
                    flat = {k: v for k, v in d.items() if k not in {"cast_id", "frame_id"}}
                bucket[(cid, fid)] = flat
        if bucket:
            fp_by_round[round_key] = bucket

    position_diffs_by_frame: dict[str, list[dict]] = defaultdict(list)
    r2 = fp_by_round.get("round_02", {})
    r4 = fp_by_round.get("round_04", {})
    all_keys = set(r2.keys()) | set(r4.keys())
    for (cid, fid) in sorted(all_keys):
        r2_row = r2.get((cid, fid))
        r4_row = r4.get((cid, fid))
        if not r2_row or not r4_row:
            continue
        changed_fields = []
        for f in (
            "position",
            "depth",
            "head_facing",
            "body_facing",
            "eye_direction",
            "posture",
            "action",
            "interaction_document",
        ):
            v2 = (r2_row.get(f) or "") or ""
            v4 = (r4_row.get(f) or "") or ""
            if v2 and v4 and v2 != v4:
                changed_fields.append({"field": f, "r2": v2, "r4": v4})
        if changed_fields:
            position_diffs_by_frame[fid].append({
                "cast_id": cid,
                "changes": changed_fields,
                "blocking_break": r4_row.get("blocking_break"),
            })

    # Blocking consensus from final θ
    final_theta = (data["theta_history"] or [{}])[-1]
    blocking_consensus = final_theta.get("cast_blocking_consensus") or {}

    # Socratic probes — LLM emits them under `findings`, dry-run stub also
    # writes them there; read from both decisions and findings buckets per round.
    socratic_probes: list[dict] = []
    for round_key in sorted(data["decisions_by_round"].keys()):
        socratic_probes.extend(data["decisions_by_round"][round_key].get("socratic_probe") or [])
    # Findings buckets aren't loaded by _load_jsons (they live inside response
    # payloads). Look at raw_calls dir for socratic responses if no decisions found.
    if not socratic_probes:
        raw_dir = run_dir / "raw_calls"
        if raw_dir.exists():
            for sub in sorted(raw_dir.glob("r05_socratic_probe_*")):
                try:
                    resp_text = (sub / "response.txt").read_text(encoding="utf-8")
                    parsed = json.loads(resp_text)
                    socratic_probes.extend(parsed.get("findings") or [])
                    socratic_probes.extend(parsed.get("probes") or [])
                except Exception:
                    continue

    # ─── Entity coverage: per-CastNode field-by-field fill status ─────────────
    # Pull latest entity_rep decisions (R4 if present, else R1) for each cast
    entity_rep_latest: dict[str, dict] = {}
    for round_key in sorted(data["decisions_by_round"].keys()):
        for d in (data["decisions_by_round"][round_key].get("entity_rep") or []):
            cid = d.get("cast_id") or d.get("entity_id")
            if cid and (d.get("entity_type", "cast") == "cast" or "identity" in d):
                entity_rep_latest[cid] = d

    # Latest physical-detail decisions per cast (Physical-Detail-REP owns
    # head/eyes/hair/face/stature/upperbody/lowerbody)
    physical_detail_latest: dict[str, dict] = {}
    for round_key in sorted(data["decisions_by_round"].keys()):
        for d in (data["decisions_by_round"][round_key].get("physical_detail_rep") or []):
            cid = d.get("cast_id") or d.get("entity_id")
            if cid:
                physical_detail_latest[cid] = d

    cast_coverage_rows: list[dict] = []
    cast_in_graph = list((graph.get("cast") or {}).keys())
    for cid in cast_in_graph:
        decision = entity_rep_latest.get(cid, {})
        identity = dict(decision.get("identity") or {})

        # Merge Physical-Detail-REP fields into identity (they overlay scaffold)
        pd = physical_detail_latest.get(cid, {})
        pd_fields = pd.get("fields") or pd.get("identity") or {}
        for f in CAST_PHYSICAL_DETAIL_FIELDS:
            if f in pd:
                identity[f] = pd[f]
            elif f in pd_fields:
                identity[f] = pd_fields[f]

        scaffold_rows = []
        scaffold_filled = 0
        for f in CAST_IDENTITY_SCAFFOLD_FIELDS:
            v = identity.get(f)
            filled = _is_filled(v)
            if filled:
                scaffold_filled += 1
            scaffold_rows.append({"field": f, "value": v, "filled": filled})

        physical_detail_rows = []
        physical_detail_filled = 0
        for f in CAST_PHYSICAL_DETAIL_FIELDS:
            v = identity.get(f)
            filled = _is_filled(v)
            if filled:
                physical_detail_filled += 1
            physical_detail_rows.append({"field": f, "value": v, "filled": filled})

        # State variants for this cast — primary place wardrobe lives now.
        cast_state_variants = []
        for (svc, st), variant in indexed["state_variants_by_key"].items():
            if svc == cid:
                row = {"state_tag": st}
                payload = variant.get("fields") if isinstance(variant.get("fields"), dict) else variant
                for f in CAST_STATE_VARIANT_FIELDS:
                    if f == "state_tag":
                        continue
                    row[f] = payload.get(f)
                cast_state_variants.append(row)

        total_fields = len(CAST_IDENTITY_SCAFFOLD_FIELDS) + len(CAST_PHYSICAL_DETAIL_FIELDS)
        total_filled = scaffold_filled + physical_detail_filled

        cast_coverage_rows.append({
            "cast_id": cid,
            "name": (graph.get("cast") or {}).get(cid, {}).get("name", cid),
            "scaffold_rows": scaffold_rows,
            "scaffold_filled": scaffold_filled,
            "physical_detail_rows": physical_detail_rows,
            "physical_detail_filled": physical_detail_filled,
            "state_variants": cast_state_variants,
            "total_filled": total_filled,
            "total_fields": total_fields,
            "fill_percent": round(100 * total_filled / total_fields) if total_fields else 0,
        })

    # ─── Per-FrameNode field coverage ─────────────────────────────────────────
    # For each frame, walk every FRAME_NODE_FIELDS and mark filled/unfilled.
    # Also collect the cast_frame_state rows (Frame-Position-REP) per cast.
    frame_coverage: dict[str, dict] = {}
    fp_decisions_all: list[dict] = []
    for round_key in sorted(data["decisions_by_round"].keys()):
        fp_decisions_all.extend(
            data["decisions_by_round"][round_key].get("frame_position_rep") or []
        )
    fp_index: dict[tuple[str, str], dict] = {}
    for d in fp_decisions_all:
        cid = d.get("cast_id") or ""
        fid = d.get("frame_id") or ""
        if cid and fid:
            payload = d.get("fields") if isinstance(d.get("fields"), dict) else d
            # later round overwrites earlier
            fp_index[(cid, fid)] = payload

    for fid in frame_order:
        frame_obj = frames.get(fid) or {}
        field_rows = []
        filled_count = 0
        for f in FRAME_NODE_FIELDS:
            v = frame_obj.get(f)
            filled = _is_filled(v)
            if filled:
                filled_count += 1
            field_rows.append({"field": f, "value": v, "filled": filled})

        # Per-cast frame state coverage
        cast_state_table = []
        for cv in frame_obj.get("cast_visible") or []:
            cid = cv["cast_id"] if isinstance(cv, dict) else cv
            state_tag = cv.get("state", "base") if isinstance(cv, dict) else "base"
            row_payload = fp_index.get((cid, fid), {})
            row = {"cast_id": cid, "state_tag": state_tag}
            cfs_filled = 0
            cfs_rows = []
            for f in CAST_FRAME_STATE_FIELDS:
                v = row_payload.get(f)
                fl = _is_filled(v)
                if fl:
                    cfs_filled += 1
                cfs_rows.append({"field": f, "value": v, "filled": fl})
            row["state_fields"] = cfs_rows
            row["state_filled"] = cfs_filled
            row["state_total"] = len(CAST_FRAME_STATE_FIELDS)
            cast_state_table.append(row)

        frame_coverage[fid] = {
            "field_rows": field_rows,
            "filled_count": filled_count,
            "total_fields": len(FRAME_NODE_FIELDS),
            "fill_percent": round(100 * filled_count / len(FRAME_NODE_FIELDS)) if FRAME_NODE_FIELDS else 0,
            "cast_state_table": cast_state_table,
        }

    template_dir = Path(__file__).resolve().parent / "templates"
    env = Environment(
        loader=FileSystemLoader(str(template_dir)),
        autoescape=select_autoescape(disabled_extensions=("md", "j2"), default=False),
        trim_blocks=True,
        lstrip_blocks=True,
    )
    template = env.get_template("frame_report.md.j2")
    md = template.render(
        run_dir=str(run_dir),
        seed_dir=str(seed_dir),
        summary=data["summary"],
        theta_history=data["theta_history"] or [{}],
        frame_order=frame_order,
        frames=frames,
        assembled_prompt_by_frame=assembled,
        state_variants_by_appearance=state_variants_by_appearance,
        position_diffs_by_frame=dict(position_diffs_by_frame),
        blocking_consensus=blocking_consensus,
        socratic_probes=socratic_probes,
        cast_coverage_rows=cast_coverage_rows,
        frame_coverage=frame_coverage,
        **indexed,
    )

    md_path = run_dir / "frame_report.md"
    md_path.write_text(md, encoding="utf-8")
    logger.info("wrote markdown report: %s (%d bytes)", md_path, len(md))

    pdf_path = run_dir / "frame_report.pdf"
    try:
        import markdown as md_lib  # type: ignore
        from weasyprint import CSS, HTML  # type: ignore
    except ImportError as exc:
        logger.warning(
            "weasyprint or markdown not installed (%s). Skipping PDF — markdown is still at %s. "
            "To enable PDF: pip install weasyprint markdown",
            exc,
            md_path,
        )
        return md_path

    html_body = md_lib.markdown(
        md, extensions=["tables", "fenced_code", "toc"]
    )
    html_doc = f"""<!doctype html>
<html><head><meta charset="utf-8"><title>REP-Overlay Frame Report</title></head>
<body>{html_body}</body></html>"""
    css = CSS(string="""
        @page { size: A4; margin: 1.5cm; }
        body { font-family: -apple-system, BlinkMacSystemFont, sans-serif; font-size: 9pt; line-height: 1.35; color: #1a1a1a; }
        h1 { font-size: 16pt; border-bottom: 2px solid #333; padding-bottom: 4px; }
        h2 { font-size: 13pt; margin-top: 1.4em; border-bottom: 1px solid #888; padding-bottom: 2px; page-break-before: auto; }
        h2:first-of-type { page-break-before: avoid; }
        h3 { font-size: 11pt; margin-top: 1em; color: #444; }
        h4 { font-size: 10pt; margin-top: 0.8em; color: #555; }
        table { border-collapse: collapse; width: 100%; margin: 0.5em 0; font-size: 8pt; }
        th, td { border: 1px solid #ccc; padding: 4px 6px; text-align: left; vertical-align: top; }
        th { background: #eee; }
        code { font-family: ui-monospace, "SF Mono", Menlo, monospace; font-size: 8.5pt; background: #f4f4f4; padding: 0 2px; }
        pre { background: #f4f4f4; padding: 8px; border-left: 3px solid #888; white-space: pre-wrap; word-wrap: break-word; font-size: 8pt; }
        blockquote { border-left: 3px solid #555; margin-left: 0; padding-left: 8px; color: #444; }
        hr { border: none; border-top: 1px dashed #aaa; margin: 1.6em 0; page-break-after: always; }
    """)
    HTML(string=html_doc).write_pdf(str(pdf_path), stylesheets=[css])
    logger.info("wrote PDF report: %s", pdf_path)
    return pdf_path


__all__ = ["render_report"]
