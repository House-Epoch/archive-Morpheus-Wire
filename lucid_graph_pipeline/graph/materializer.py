"""
Graph Materializer — Export graph to flat files
=================================================

Exports the NarrativeGraph into the flat file format that existing
ScreenWire skills and downstream agents expect:
  - cast/{cast_id}.json
  - locations/{location_id}.json
  - props/{prop_id}.json
  - dialogue.json
  - project_manifest.json updates
  - logs/scene_coordinator/visual_analysis.json
"""

from __future__ import annotations

import json
from pathlib import Path

from datetime import datetime, timezone

from .schema import (
    CastFrameState,
    EdgeType,
    GraphEdge,
    NarrativeGraph,
    Provenance,
)


def link_continuity_chains(graph: NarrativeGraph) -> int:
    """Deterministically wire previous/next/continuity_chain on every frame.

    Promoted from test006/process_scene_*.py. Walks graph.frame_order and,
    for each consecutive pair, sets previous_frame_id / next_frame_id, and
    marks continuity_chain=True when the pair shares both scene_id and
    location_id. This is the source-of-truth rule for chain membership and
    must not depend on any agent populating it correctly.

    Returns the number of frames marked as part of a continuity chain.
    """
    order = list(graph.frame_order) if graph.frame_order else list(graph.frames.keys())
    linked = 0
    for i, fid in enumerate(order):
        frame = graph.frames.get(fid)
        if not frame:
            continue
        prev_fid = order[i - 1] if i > 0 else None
        next_fid = order[i + 1] if i < len(order) - 1 else None
        frame.previous_frame_id = prev_fid
        frame.next_frame_id = next_fid
        if prev_fid:
            prev_frame = graph.frames.get(prev_fid)
            same_setting = (
                prev_frame is not None
                and prev_frame.scene_id == frame.scene_id
                and prev_frame.location_id == frame.location_id
                and frame.location_id is not None
            )
            frame.continuity_chain = bool(same_setting)
            if same_setting:
                linked += 1
        else:
            frame.continuity_chain = False
    return linked


def _norm_prov(note: str) -> Provenance:
    return Provenance(
        source_prose_chunk=note,
        generated_by="materializer.normalize_graph",
        confidence=1.0,
        created_at=datetime.now(timezone.utc).isoformat(),
    )


def renumber_sequence_index(graph: NarrativeGraph) -> int:
    """Rule 2: Monotonic sequence_index 1..N across frame_order."""
    n = 0
    for i, fid in enumerate(graph.frame_order):
        frame = graph.frames.get(fid)
        if frame:
            frame.sequence_index = i + 1
            n += 1
    return n


def ensure_follows_edges(graph: NarrativeGraph) -> int:
    """Rule 3: Create FOLLOWS edges between each consecutive pair in frame_order
    (idempotent — skips pairs that already have a FOLLOWS edge)."""
    existing = {
        (e.source_id, e.target_id)
        for e in graph.edges
        if e.edge_type == EdgeType.FOLLOWS
    }
    created = 0
    prov = _norm_prov("normalize_graph: FOLLOWS edges")
    for i in range(len(graph.frame_order) - 1):
        src = graph.frame_order[i]
        tgt = graph.frame_order[i + 1]
        if (src, tgt) in existing:
            continue
        graph.edges.append(
            GraphEdge(source_id=src, target_id=tgt, edge_type=EdgeType.FOLLOWS, provenance=prov)
        )
        created += 1
    return created


def recompute_scene_frame_lists(graph: NarrativeGraph) -> int:
    """Rule 4: Recompute scene.frame_ids + frame_count from each frame's scene_id.
    Respects frame_order for stable sorting."""
    by_scene: dict[str, list[str]] = {sid: [] for sid in graph.scenes}
    for fid in graph.frame_order:
        frame = graph.frames.get(fid)
        if frame and frame.scene_id in by_scene:
            by_scene[frame.scene_id].append(fid)
    updated = 0
    for sid, fids in by_scene.items():
        scene = graph.scenes.get(sid)
        if scene is None:
            continue
        scene.frame_ids = fids
        scene.frame_count = len(fids)
        updated += 1
    return updated


def sync_cast_frame_states(graph: NarrativeGraph) -> tuple[int, int]:
    """Rule 5: Mirror flat graph.cast_frame_states <-> inline FrameNode.cast_states.
    Returns (inline_added, registry_added)."""
    inline_added = 0
    registry_added = 0
    # flat -> inline
    for key, state in list(graph.cast_frame_states.items()):
        frame = graph.frames.get(state.frame_id)
        if not frame:
            continue
        if not any(cs.cast_id == state.cast_id for cs in frame.cast_states):
            frame.cast_states.append(state)
            inline_added += 1
    # inline -> flat
    for fid, frame in graph.frames.items():
        for cs in frame.cast_states:
            key = f"{cs.cast_id}@{fid}"
            if key not in graph.cast_frame_states:
                graph.cast_frame_states[key] = cs
                registry_added += 1
    return inline_added, registry_added


def propagate_dialogue_to_frames(graph: NarrativeGraph) -> int:
    """Rule 6: For each dialogue, add its ID to {start, primary_visual, end} frames'
    dialogue_ids (deduped) and set is_dialogue=True on those frames."""
    touched = 0
    for did, dial in graph.dialogue.items():
        targets = {
            getattr(dial, "start_frame", None),
            getattr(dial, "primary_visual_frame", None),
            getattr(dial, "end_frame", None),
        }
        for fid in targets:
            if not fid:
                continue
            frame = graph.frames.get(fid)
            if not frame:
                continue
            if did not in frame.dialogue_ids:
                frame.dialogue_ids.append(did)
                touched += 1
            frame.is_dialogue = True
    return touched


def recompute_cast_dialogue_counts(graph: NarrativeGraph) -> int:
    """Rule 7: Recompute cast.dialogue_line_count from dialogue nodes."""
    counts: dict[str, int] = {}
    for dial in graph.dialogue.values():
        cid = getattr(dial, "cast_id", None)
        if cid:
            counts[cid] = counts.get(cid, 0) + 1
    updated = 0
    for cid, cast in graph.cast.items():
        new_count = counts.get(cid, 0)
        if cast.dialogue_line_count != new_count:
            cast.dialogue_line_count = new_count
            updated += 1
    return updated


def ensure_dialogue_speakers_present(graph: NarrativeGraph) -> int:
    """Rule 8: Ensure every dialogue's primary_visual_frame contains the speaker
    in its cast_states. Creates a minimal CastFrameState if missing."""
    prov = _norm_prov("normalize_graph: dialogue speaker presence")
    added = 0
    for did, dial in graph.dialogue.items():
        pvf = getattr(dial, "primary_visual_frame", None)
        cid = getattr(dial, "cast_id", None)
        if not pvf or not cid:
            continue
        frame = graph.frames.get(pvf)
        if not frame:
            continue
        if any(cs.cast_id == cid for cs in frame.cast_states):
            continue
        key = f"{cid}@{pvf}"
        existing = graph.cast_frame_states.get(key)
        if existing is None:
            existing = CastFrameState(
                cast_id=cid,
                frame_id=pvf,
                frame_role="subject",
                action="speaking",
                posture="standing",
                emotion="neutral",
                emotion_intensity=0.5,
                screen_position="frame_center",
                looking_at="distance",
                provenance=prov,
            )
            graph.cast_frame_states[key] = existing
        frame.cast_states.append(existing)
        added += 1
    return added


def ensure_continuity_chain_edges(graph: NarrativeGraph) -> int:
    """Rule 9: Create CONTINUITY_CHAIN edges where continuity_chain=True.
    Complements FOLLOWS edges — CONTINUITY_CHAIN is the subset that shares
    scene+location."""
    existing = {
        (e.source_id, e.target_id)
        for e in graph.edges
        if e.edge_type == EdgeType.CONTINUITY_CHAIN
    }
    prov = _norm_prov("normalize_graph: CONTINUITY_CHAIN edges")
    created = 0
    for i in range(len(graph.frame_order) - 1):
        src = graph.frame_order[i]
        tgt = graph.frame_order[i + 1]
        tgt_frame = graph.frames.get(tgt)
        if not tgt_frame or not tgt_frame.continuity_chain:
            continue
        if (src, tgt) in existing:
            continue
        graph.edges.append(
            GraphEdge(source_id=src, target_id=tgt, edge_type=EdgeType.CONTINUITY_CHAIN, provenance=prov)
        )
        created += 1
    return created


def propagate_dialogue_to_reaction_frames(graph: NarrativeGraph) -> int:
    """Rule 10: For each dialogue with reaction_frame_ids, add dialogue_id
    to those frames' dialogue_ids and set is_dialogue=True. Also ensure
    reaction_frame_ids reference valid frames."""
    touched = 0
    for did, dial in graph.dialogue.items():
        reaction_ids = getattr(dial, "reaction_frame_ids", []) or []
        valid_reactions = []
        for fid in reaction_ids:
            frame = graph.frames.get(fid)
            if not frame:
                continue
            valid_reactions.append(fid)
            if did not in frame.dialogue_ids:
                frame.dialogue_ids.append(did)
                touched += 1
            frame.is_dialogue = True
        dial.reaction_frame_ids = valid_reactions
    return touched


def sync_prop_possession(graph: NarrativeGraph) -> int:
    """Rule 11: Ensure prop holder_cast_id and cast props_held are consistent.

    For each PropFrameState with a holder_cast_id, ensure the corresponding
    CastFrameState at the same frame has the prop in props_held.
    For each CastFrameState with props_held, ensure the corresponding
    PropFrameState (if it exists) has holder_cast_id set.
    Also mark transferred/interacted props: if a prop's holder_cast_id
    changes between consecutive frames, mark it in both the old and new
    holder's props_interacted."""
    prov = _norm_prov("normalize_graph: prop possession sync")
    fixed = 0

    # Build frame→prop_states and frame→cast_states lookups
    prop_states_by_frame: dict[str, dict[str, object]] = {}
    for key, ps in graph.prop_frame_states.items() if hasattr(graph, "prop_frame_states") else []:
        prop_states_by_frame.setdefault(ps.frame_id, {})[ps.prop_id] = ps

    # For each frame in order, sync props_held ↔ holder_cast_id
    for fid in graph.frame_order:
        frame = graph.frames.get(fid)
        if not frame:
            continue

        frame_prop_states = prop_states_by_frame.get(fid, {})

        for cs in frame.cast_states:
            # Cast → Prop direction: if cast holds a prop, ensure PropFrameState reflects it
            for prop_id in cs.props_held:
                ps = frame_prop_states.get(prop_id)
                if ps and ps.holder_cast_id != cs.cast_id:
                    ps.holder_cast_id = cs.cast_id
                    fixed += 1

            # Prop → Cast direction: check for props whose holder is this cast
            for prop_id, ps in frame_prop_states.items():
                if ps.holder_cast_id == cs.cast_id and prop_id not in cs.props_held:
                    cs.props_held.append(prop_id)
                    fixed += 1

    # Detect prop transfers between consecutive frames
    prev_holders: dict[str, str | None] = {}  # prop_id -> cast_id
    for fid in graph.frame_order:
        frame_ps = prop_states_by_frame.get(fid, {})
        for prop_id, ps in frame_ps.items():
            prev_holder = prev_holders.get(prop_id)
            curr_holder = ps.holder_cast_id

            if prev_holder and curr_holder and prev_holder != curr_holder:
                # Prop transferred — mark in both holders' props_interacted
                prev_key = f"{prev_holder}@{fid}"
                curr_key = f"{curr_holder}@{fid}"
                for key in (prev_key, curr_key):
                    cs = graph.cast_frame_states.get(key)
                    if cs and prop_id not in cs.props_interacted:
                        cs.props_interacted.append(prop_id)
                        if "props_held" not in cs.delta_fields:
                            cs.delta_fields.append("props_held")
                        fixed += 1

            prev_holders[prop_id] = curr_holder

    return fixed


def fill_composition_from_formula(graph: NarrativeGraph) -> int:
    """Rule 12: If a frame has a formula_tag but missing composition fields
    (shot, angle, lens, movement), fill them from FORMULA_LENS_MAP.
    Promoted from test007/process_all.py LENS_MAP."""
    from .prompt_assembler import FORMULA_LENS_MAP

    filled = 0
    for fid in graph.frame_order:
        frame = graph.frames.get(fid)
        if not frame or not frame.formula_tag:
            continue
        tag = frame.formula_tag.value if hasattr(frame.formula_tag, "value") else str(frame.formula_tag)
        if tag not in FORMULA_LENS_MAP:
            continue
        shot, angle, lens, movement = FORMULA_LENS_MAP[tag]
        comp = frame.composition
        changed = False
        if not comp.shot:
            comp.shot = shot
            changed = True
        if not comp.angle:
            comp.angle = angle
            changed = True
        if not comp.lens:
            comp.lens = lens
            changed = True
        if not comp.movement:
            comp.movement = movement
            changed = True
        if changed:
            filled += 1
    return filled


def validate_frame_required_fields(graph: NarrativeGraph) -> dict:
    """Rule 12: Validate and report frames missing critical fields.
    Returns dict with counts of issues found per field category."""
    issues: dict[str, list[str]] = {
        "missing_narrative_beat": [],
        "missing_action_summary": [],
        "missing_suggested_duration": [],
        "missing_location_id": [],
        "missing_formula_tag": [],
        "missing_composition_shot": [],
        "missing_time_of_day": [],
        "empty_cast_states": [],
    }

    for fid in graph.frame_order:
        frame = graph.frames.get(fid)
        if not frame:
            continue
        if not frame.narrative_beat:
            issues["missing_narrative_beat"].append(fid)
        if not frame.action_summary:
            issues["missing_action_summary"].append(fid)
        if frame.suggested_duration is None:
            issues["missing_suggested_duration"].append(fid)
        if not frame.location_id:
            issues["missing_location_id"].append(fid)
        if not frame.formula_tag:
            issues["missing_formula_tag"].append(fid)
        if not frame.composition.shot:
            issues["missing_composition_shot"].append(fid)
        if not frame.time_of_day:
            issues["missing_time_of_day"].append(fid)
        if not frame.cast_states:
            issues["empty_cast_states"].append(fid)

    return {k: len(v) for k, v in issues.items() if v}


def validate_dialogue_temporal_spans(graph: NarrativeGraph) -> dict:
    """Rule 13: Validate every DialogueNode's temporal span references valid frames.
    Fix start_frame/end_frame/primary_visual_frame if they reference non-existent frames
    by snapping to nearest valid frame in the scene."""
    fixed = 0
    invalid = 0

    for did, dial in graph.dialogue.items():
        for attr in ("start_frame", "end_frame", "primary_visual_frame"):
            fid = getattr(dial, attr, None)
            if fid and fid not in graph.frames:
                # Try to find nearest frame in same scene
                scene_frames = [
                    f for f in graph.frame_order
                    if graph.frames.get(f) and graph.frames[f].scene_id == dial.scene_id
                ]
                if scene_frames:
                    setattr(dial, attr, scene_frames[-1] if attr == "end_frame" else scene_frames[0])
                    fixed += 1
                else:
                    invalid += 1

    return {"fixed": fixed, "invalid": invalid}


def inherit_scene_time_of_day(graph: NarrativeGraph) -> int:
    """Rule 14: If a frame has no time_of_day, inherit from its scene.
    Ensures every frame has consistent time context for lighting."""
    inherited = 0
    for fid in graph.frame_order:
        frame = graph.frames.get(fid)
        if not frame or frame.time_of_day:
            continue
        scene = graph.scenes.get(frame.scene_id)
        if scene and getattr(scene, "time_of_day", None):
            frame.time_of_day = scene.time_of_day
            inherited += 1
    return inherited


def update_cast_scenes_present(graph: NarrativeGraph) -> int:
    """Rule 15: Recompute cast.scenes_present from actual frame appearances."""
    updated = 0
    for cid, cast in graph.cast.items():
        scenes = set()
        for fid in graph.frame_order:
            frame = graph.frames.get(fid)
            if not frame:
                continue
            if any(cs.cast_id == cid for cs in frame.cast_states):
                scenes.add(frame.scene_id)
        scene_list = sorted(scenes)
        if cast.scenes_present != scene_list:
            cast.scenes_present = scene_list
            updated += 1
    return updated


def normalize_active_state_tags(graph: NarrativeGraph) -> dict[str, int]:
    """Rule 16: Canonicalize frame-level active_state_tag values.

    Morpheus often captures the right wardrobe in clothing_current but leaves
    active_state_tag at "base" or uses a tag name that does not exist on the
    cast node. Prompt assembly and runtime ref selection depend on this field,
    so repair it deterministically from the declared variant descriptions.
    """
    from .prompt_assembler import infer_active_state_tag, normalize_state_tag_key

    normalized = 0
    invalid_remaining = 0

    for fid in graph.frame_order:
        frame = graph.frames.get(fid)
        if not frame:
            continue
        for cs in frame.cast_states:
            cast = graph.cast.get(cs.cast_id)
            if not cast:
                continue

            current_tag = normalize_state_tag_key(cs.active_state_tag)
            resolved_tag = infer_active_state_tag(cast, cs)

            if cs.active_state_tag != resolved_tag:
                cs.active_state_tag = resolved_tag
                if "active_state_tag" not in cs.delta_fields:
                    cs.delta_fields.append("active_state_tag")
                normalized += 1

            registry_key = f"{cs.cast_id}@{cs.frame_id}"
            registry_state = graph.cast_frame_states.get(registry_key)
            if registry_state and registry_state.active_state_tag != cs.active_state_tag:
                registry_state.active_state_tag = cs.active_state_tag
                if "active_state_tag" not in registry_state.delta_fields:
                    registry_state.delta_fields.append("active_state_tag")

            variants = cast.state_variants or {}
            normalized_variants = {
                normalize_state_tag_key(getattr(variant, "state_tag", None) or key)
                for key, variant in variants.items()
            }
            if cs.active_state_tag not in {"base", *normalized_variants}:
                invalid_remaining += 1

    return {"normalized": normalized, "invalid_remaining": invalid_remaining}


def normalize_graph(graph: NarrativeGraph) -> dict:
    """Run all deterministic graph invariants. Promoted from test006 local
    scripts (process_scene_*.py, fix_graph.py, sync_cast_states.py) so every
    project gets them uniformly. Idempotent — safe to re-run."""
    stats: dict = {}

    # --- Structural linking ---
    stats["chain_linked_frames"] = link_continuity_chains(graph)
    stats["sequence_indexed"] = renumber_sequence_index(graph)
    stats["follows_edges_created"] = ensure_follows_edges(graph)
    stats["continuity_chain_edges_created"] = ensure_continuity_chain_edges(graph)
    stats["scenes_updated"] = recompute_scene_frame_lists(graph)

    # --- Cast state sync ---
    inline_added, registry_added = sync_cast_frame_states(graph)
    stats["cast_states_inlined"] = inline_added
    stats["cast_states_registered"] = registry_added
    stats["cast_scenes_present_updated"] = update_cast_scenes_present(graph)

    # --- Dialogue wiring ---
    stats["dialogue_refs_propagated"] = propagate_dialogue_to_frames(graph)
    stats["dialogue_reaction_refs_propagated"] = propagate_dialogue_to_reaction_frames(graph)
    stats["cast_dialogue_counts_updated"] = recompute_cast_dialogue_counts(graph)
    stats["dialogue_speakers_added"] = ensure_dialogue_speakers_present(graph)
    stats["dialogue_temporal_spans"] = validate_dialogue_temporal_spans(graph)

    # --- Prop consistency ---
    stats["prop_possession_fixed"] = sync_prop_possession(graph)

    # --- Field inheritance ---
    stats["time_of_day_inherited"] = inherit_scene_time_of_day(graph)
    stats["composition_filled_from_formula"] = fill_composition_from_formula(graph)
    stats["active_state_tags"] = normalize_active_state_tags(graph)

    # --- Validation (reports, doesn't fix) ---
    stats["frame_field_warnings"] = validate_frame_required_fields(graph)

    return stats


def materialize_all(graph: NarrativeGraph, project_dir: str | Path) -> dict:
    """Export the full graph to flat files. Returns summary."""
    project_dir = Path(project_dir)
    counts: dict = {}

    # Deterministic normalization pass — enforces graph invariants promoted
    # from the test006 local scripts before any flat-file export.
    counts["normalize"] = normalize_graph(graph)

    counts["cast"] = materialize_cast_profiles(graph, project_dir)
    counts["locations"] = materialize_location_profiles(graph, project_dir)
    counts["props"] = materialize_prop_profiles(graph, project_dir)
    counts["dialogue"] = materialize_dialogue(graph, project_dir / "dialogue.json")
    counts["visual_analysis"] = materialize_visual_analysis(
        graph, project_dir / "logs" / "scene_coordinator" / "visual_analysis.json"
    )
    counts["manifest"] = materialize_manifest(graph, project_dir / "project_manifest.json")

    return counts


def materialize_cast_profiles(graph: NarrativeGraph, project_dir: Path) -> int:
    """Write cast/{cast_id}.json for each cast member."""
    cast_dir = project_dir / "cast"
    cast_dir.mkdir(parents=True, exist_ok=True)

    count = 0
    for cast_id, cast in graph.cast.items():
        profile = {
            "castId": cast.cast_id,
            "name": cast.name,
            "physicalDescription": cast.identity.physical_description,
            "personality": cast.personality,
            "role": cast.role.value if hasattr(cast.role, 'value') else cast.role,
            "arcSummary": cast.arc_summary,
            "relationships": cast.relationships,
            "wardrobe": cast.identity.wardrobe_description or ", ".join(cast.identity.clothing),
            "firstAppearance": cast.first_appearance,
            "scenesPresent": cast.scenes_present,
            "dialogueLineCount": cast.dialogue_line_count,
            "voiceNotes": cast.voice_notes,
            "stateVariants": {k: {"stateTag": v.state_tag, "description": v.description,
                                  "derivedFrom": v.derived_from, "imagePath": v.image_path,
                                  "triggerFrame": v.trigger_frame}
                              for k, v in cast.state_variants.items()},
        }
        path = cast_dir / f"{cast_id}.json"
        path.write_text(json.dumps(profile, indent=2, ensure_ascii=False), encoding="utf-8")
        count += 1

    return count


def materialize_location_profiles(graph: NarrativeGraph, project_dir: Path) -> int:
    """Write locations/{location_id}.json for each location."""
    loc_dir = project_dir / "locations"
    loc_dir.mkdir(parents=True, exist_ok=True)

    count = 0
    for loc_id, loc in graph.locations.items():
        profile = {
            "locationId": loc.location_id,
            "name": loc.name,
            "description": loc.description,
            "atmosphere": loc.atmosphere,
            "narrativePurpose": loc.narrative_purpose,
            "scenesUsed": loc.scenes_used,
            "timeOfDayVariants": loc.time_of_day_variants,
            "moodPerScene": loc.mood_per_scene,
            "directions": {
                "north": loc.directions.north,
                "south": loc.directions.south,
                "east": loc.directions.east,
                "west": loc.directions.west,
                "exterior": loc.directions.exterior,
            } if loc.directions else {},
        }
        path = loc_dir / f"{loc_id}.json"
        path.write_text(json.dumps(profile, indent=2, ensure_ascii=False), encoding="utf-8")
        count += 1

    return count


def materialize_prop_profiles(graph: NarrativeGraph, project_dir: Path) -> int:
    """Write props/{prop_id}.json for each prop."""
    prop_dir = project_dir / "props"
    prop_dir.mkdir(parents=True, exist_ok=True)

    count = 0
    for prop_id, prop in graph.props.items():
        profile = {
            "propId": prop.prop_id,
            "name": prop.name,
            "description": prop.description,
            "narrativeSignificance": prop.narrative_significance,
            "scenesUsed": prop.scenes_used,
            "associatedCast": prop.associated_cast,
        }
        path = prop_dir / f"{prop_id}.json"
        path.write_text(json.dumps(profile, indent=2, ensure_ascii=False), encoding="utf-8")
        count += 1

    return count


def materialize_dialogue(graph: NarrativeGraph, output_path: Path) -> int:
    """Write dialogue.json with all dialogue lines."""
    output_path.parent.mkdir(parents=True, exist_ok=True)

    lines = []
    for did in graph.dialogue_order:
        dnode = graph.dialogue.get(did)
        if not dnode:
            continue
        lines.append({
            "dialogueId": dnode.dialogue_id,
            "sceneId": dnode.scene_id,
            "frameId": dnode.primary_visual_frame,
            "speaker": dnode.speaker,
            "castId": dnode.cast_id,
            "line": dnode.line,
            "rawLine": dnode.raw_line,
            "envTags": dnode.env_tags,
            "order": dnode.order,
        })

    output_path.write_text(
        json.dumps({"dialogue": lines}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return len(lines)


def materialize_visual_analysis(graph: NarrativeGraph, output_path: Path) -> int:
    """Write visual_analysis.json from graph visual direction."""
    output_path.parent.mkdir(parents=True, exist_ok=True)

    visual = graph.project.visual
    analysis = {
        "mediaType": visual.media_type,
        "styleDirection": visual.style_direction,
        "genreInfluence": visual.genre_influence,
        "moodPalette": visual.mood_palette,
        "visualTonePerAct": visual.visual_tone_per_act,
        "generationPriority": [],
        "entitiesToSkip": [],
        "skipReason": {},
    }

    # Build generation priority: mood boards → cast by dialogue count → locations → props
    priority = ["mood_001"]
    cast_sorted = sorted(graph.cast.values(), key=lambda c: c.dialogue_line_count, reverse=True)
    priority.extend(c.cast_id for c in cast_sorted)
    priority.extend(graph.locations.keys())
    priority.extend(graph.props.keys())
    analysis["generationPriority"] = priority

    output_path.write_text(
        json.dumps(analysis, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return 1


def materialize_manifest(graph: NarrativeGraph, manifest_path: Path) -> int:
    """Update project_manifest.json with frames, cast, locations, props arrays."""
    manifest_path.parent.mkdir(parents=True, exist_ok=True)

    # Load existing manifest or create new — ALWAYS preserve phases and status
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    else:
        manifest = {}

    # Preserve phase statuses (other processes write these, we must not drop them)
    existing_phases = manifest.get("phases", {})
    existing_status = manifest.get("status", "")
    existing_version = manifest.get("version", 0)

    # Cast array
    manifest["cast"] = [
        {
            "castId": c.cast_id,
            "name": c.name,
            "role": c.role.value if hasattr(c.role, 'value') else c.role,
            "profilePath": f"cast/{c.cast_id}.json",
            "compositePath": c.composite_path,
            "stateImages": {
                tag: {
                    "stateTag": variant.state_tag or tag,
                    "description": variant.description,
                    "imagePath": variant.image_path,
                    "triggerFrame": variant.trigger_frame,
                    "activeThrough": variant.active_through,
                }
                for tag, variant in c.state_variants.items()
            },
            "voiceProfilePath": c.voice_profile_path,
        }
        for c in graph.cast.values()
    ]

    # Locations array
    manifest["locations"] = [
        {
            "locationId": loc.location_id,
            "name": loc.name,
            "profilePath": f"locations/{loc.location_id}.json",
            "primaryImagePath": loc.primary_image_path,
        }
        for loc in graph.locations.values()
    ]

    # Props array
    manifest["props"] = [
        {
            "propId": p.prop_id,
            "name": p.name,
            "profilePath": f"props/{p.prop_id}.json",
            "imagePath": p.image_path,
        }
        for p in graph.props.values()
    ]

    # Frames array
    manifest["frames"] = []
    for fid in graph.frame_order:
        frame = graph.frames.get(fid)
        if not frame:
            continue

        cast_ids = [cs.cast_id for cs in frame.cast_states
                    if cs.frame_role not in ("referenced",)]
        prop_ids = [ps.prop_id for ps in frame.prop_states]

        manifest["frames"].append({
            "frameId": frame.frame_id,
            "sceneId": frame.scene_id,
            "formulaTag": frame.formula_tag.value if frame.formula_tag else None,
            "castIds": cast_ids,
            "locationId": frame.location_id,
            "propIds": prop_ids,
            "narrativeBeat": frame.narrative_beat,
            "isDialogue": frame.is_dialogue,
            "dialogueRef": frame.dialogue_ids[0] if frame.dialogue_ids else None,
            "sourceText": frame.source_text,
            "status": frame.status,
            "generatedImagePath": frame.composed_image_path,
            "videoPath": frame.video_path,
        })

    manifest["dialoguePath"] = "dialogue.json"

    # Restore preserved fields that other processes own
    manifest["phases"] = existing_phases
    if existing_status:
        manifest["status"] = existing_status
    manifest["version"] = existing_version + 1

    # Write
    manifest_path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return len(manifest.get("frames", []))
