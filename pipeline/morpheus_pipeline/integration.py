"""Morpheus Pipeline Integration — wires new schema into the legacy pipeline.

This module provides hook functions that the legacy_runner calls at key points
to populate the new schema fields (sensitivity packs, context packs, DSL
preamble, plan structure) on the NarrativeGraph.

Hook points:
  - after_phase_1():  Runs the Normalizer (§4.1) on the source text.
  - after_phase_3():  Populates plan entities (World, Cast, Location, Prop,
                      Series/Chapter/Act/Scene), builds initial context packs,
                      writes DSL preamble, and persists augmented graph.
  - enrich_phase_4(): Supplies sub-location, cast-state, and prop-state fields
                      for reference image generation targets.
  - assemble_frame_prompts(): Runs the new §4.7 frame prompt assembler alongside
                              the legacy assembler.

Design rule: These hooks are additive. If they fail, the legacy pipeline
continues unaffected. All new fields default to None/empty on schema models
so a missing hook run never breaks deserialization.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════════════════════
# Phase 1 hook — Normalizer
# ═══════════════════════════════════════════════════════════════════════════════


def after_phase_1(project_dir: Path) -> dict[str, Any] | None:
    """Run the Normalizer (§4.1) after Phase 1 manifest generation.

    Reads source text from source_files/ and produces source_index.json
    with format detection, token estimate, and addressable spans.

    Returns the normalizer result dict, or None on failure.
    """
    try:
        from pipeline.morpheus_pipeline.normalizer import normalize

        source_dir = project_dir / "source_files"
        # Find the source text — try pitch.md first, then any .md/.txt
        source_text = ""
        for candidate in ["pitch.md", "source.txt", "screenplay.txt"]:
            path = source_dir / candidate
            if path.exists():
                source_text = path.read_text(encoding="utf-8")
                break
        if not source_text:
            # Try any text file in source_files
            for path in sorted(source_dir.glob("*.md")) + sorted(source_dir.glob("*.txt")):
                source_text = path.read_text(encoding="utf-8")
                if source_text:
                    break
        if not source_text:
            logger.warning("Normalizer: no source text found in %s", source_dir)
            return None

        result = normalize(source_text, project_dir)
        logger.info(
            "Normalizer complete: format=%s, tokens≈%d, spans=%d",
            result["format"], result["token_estimate"], result["span_count"],
        )
        return result
    except Exception as exc:
        logger.warning("Normalizer hook failed (non-fatal): %s", exc)
        return None


# ═══════════════════════════════════════════════════════════════════════════════
# Phase 3 hook — populate plan entities on the graph
# ═══════════════════════════════════════════════════════════════════════════════


def after_phase_3(project_dir: Path) -> bool:
    """Populate new schema fields on the NarrativeGraph after Phase 3 graphing.

    Reads the existing graph, translates legacy entities to plan entities,
    infers Series/Chapter/Act/Scene structure, builds DSL preamble, and
    persists the augmented graph.

    Returns True on success, False on failure (non-fatal).
    """
    try:
        from pipeline.graph.store import GraphStore
        from pipeline.graph.dsl.translation import (
            infer_structure_from_graph,
            to_plan_cast,
            to_plan_location,
            to_plan_prop,
            to_plan_world,
        )
        from pipeline.graph.dsl.emitter import emit_dsl_block
        from pipeline.graph.dsl.schema import (
            BlockingSection,
            BeatSensitivityPack,
            BeatWriterSection,
            FrameContextPack,
            FrameSensitivityPack,
            LocationTrackerSection,
            SceneContextPack,
            ShotDescriptionSection,
            StateManagerSection,
        )

        store = GraphStore(project_dir)
        if not store.exists():
            logger.warning("after_phase_3: no graph found at %s", project_dir)
            return False

        graph = store.load()

        # ── Translate legacy entities to plan entities ──────────────────────
        world_ctx = getattr(graph, "world", None)
        plan_world = to_plan_world(world_ctx) if world_ctx else None

        plan_cast: dict[str, Any] = {}
        for cid, cnode in (getattr(graph, "cast", {}) or {}).items():
            plan_cast[cid] = to_plan_cast(cnode).model_dump(mode="json")

        plan_locations: dict[str, Any] = {}
        sublocs = getattr(graph, "sublocations", {}) or {}
        for lid, lnode in (getattr(graph, "locations", {}) or {}).items():
            plan_locations[lid] = to_plan_location(lnode, sublocs).model_dump(mode="json")

        plan_props: dict[str, Any] = {}
        for pid, pnode in (getattr(graph, "props", {}) or {}).items():
            plan_props[pid] = to_plan_prop(pnode).model_dump(mode="json")

        # ── Infer Series/Chapter/Act/Scene structure ───────────────────────
        series, chapter, acts, scenes = infer_structure_from_graph(graph)

        # ── Build DSL preamble ─────────────────────────────────────────────
        def _model_to_dsl_dict(tag: str, model_data: dict[str, Any]) -> dict[str, Any]:
            """Convert a pydantic model dict to emit_dsl_block format."""
            fields = {}
            children = []
            for k, v in model_data.items():
                if isinstance(v, str):
                    fields[k] = v
                elif isinstance(v, list) and v and isinstance(v[0], dict):
                    for item in v:
                        child_tag = item.get("tag", item.get("scene_id", item.get("act_id", k)))
                        child_fields = {ck: str(cv) for ck, cv in item.items()
                                        if isinstance(cv, (str, int, float)) and ck != "tag"}
                        children.append({"_tag": f"{k.upper()}_{child_tag}", "_fields": child_fields})
                elif isinstance(v, (int, float)):
                    fields[k] = str(v)
            return {"_tag": tag, "_fields": fields, "_children": children}

        dsl_dicts: list[dict[str, Any]] = []
        if plan_world:
            dsl_dicts.append(_model_to_dsl_dict("WORLD", plan_world.model_dump(mode="json")))
        dsl_dicts.append(_model_to_dsl_dict(f"SERIES_{series.tag}", series.model_dump(mode="json")))
        dsl_dicts.append(_model_to_dsl_dict(f"CHAPTER_{chapter.chapter_id}", chapter.model_dump(mode="json")))
        for a in acts:
            dsl_dicts.append(_model_to_dsl_dict(f"ACT_{a.act_id}", a.model_dump(mode="json")))
        for cid, cdata in plan_cast.items():
            dsl_dicts.append(_model_to_dsl_dict(f"CAST_{cid}", cdata))
        for lid, ldata in plan_locations.items():
            dsl_dicts.append(_model_to_dsl_dict(f"LOCATION_{lid}", ldata))
        for pid, pdata in plan_props.items():
            dsl_dicts.append(_model_to_dsl_dict(f"PROP_{pid}", pdata))
        for s in scenes:
            dsl_dicts.append(_model_to_dsl_dict(f"SCENE_{s.scene_id}", s.model_dump(mode="json")))

        try:
            dsl_preamble = emit_dsl_block(dsl_dicts)
        except Exception as dsl_exc:
            logger.warning("DSL preamble emission failed: %s", dsl_exc)
            dsl_preamble = ""

        # ── Persist new fields onto graph JSON ─────────────────────────────
        graph_path = project_dir / "graph" / "narrative_graph.json"
        if not graph_path.exists():
            logger.warning("after_phase_3: graph JSON not found at %s", graph_path)
            return False

        graph_data = json.loads(graph_path.read_text(encoding="utf-8"))

        # Plan structure (dicts keyed by ID to match NarrativeGraph Pydantic fields)
        graph_data["plan_series"] = {series.tag: series.model_dump(mode="json")}
        graph_data["plan_chapters"] = {chapter.chapter_id: chapter.model_dump(mode="json")}
        graph_data["plan_acts"] = {a.act_id: a.model_dump(mode="json") for a in acts}
        graph_data["plan_scenes"] = {s.scene_id: s.model_dump(mode="json") for s in scenes}

        # World entity (plan version)
        if plan_world:
            graph_data["plan_world"] = plan_world.model_dump(mode="json")

        # Cast/location/prop plan entities
        graph_data["plan_cast"] = plan_cast
        graph_data["plan_locations"] = plan_locations
        graph_data["plan_props"] = plan_props

        # DSL preamble
        if dsl_preamble:
            graph_data["dsl_preamble"] = dsl_preamble

        # Orchestrator state
        graph_data["morpheus_job_state"] = "phase_3_complete"
        graph_data["morpheus_job_config"] = {
            "plan_populated": True,
        }

        # Build initial context packs for each scene
        scene_context_packs: dict[str, Any] = {}
        for scene in scenes:
            scene_context_packs[scene.scene_id] = {
                "scene_id": scene.scene_id,
                "parent_act": scene.parent_act,
                "involved_cast": scene.involved_cast,
                "sub_location": scene.sub_location,
                "beat_count": len(scene.beats),
            }
        graph_data["scene_context_packs"] = scene_context_packs

        # Build initial sensitivity packs for each beat
        beat_sensitivity_packs: dict[str, Any] = {}
        beat_order = graph_data.get("beat_order", [])
        beats_dict = graph_data.get("beats", {})
        for bid in beat_order:
            bdata = beats_dict.get(bid, {}) if isinstance(beats_dict, dict) else {}
            pack = BeatSensitivityPack(
                beat_id=bid,
                location_tracker=LocationTrackerSection(
                    final_sub_location=bdata.get("location_id", ""),
                    final_facing="",
                ),
                state_manager=StateManagerSection(),
                beat_writer=BeatWriterSection(
                    summary_of_action=bdata.get("description", ""),
                ),
            )
            beat_sensitivity_packs[bid] = pack.model_dump(mode="json")
        graph_data["beat_sensitivity_packs"] = beat_sensitivity_packs

        # Build frame-level sensitivity pack stubs
        frame_sensitivity_packs: dict[str, Any] = {}
        frames = graph_data.get("frames", {})
        if isinstance(frames, dict):
            for fid, fdata in frames.items():
                fpack = FrameSensitivityPack(
                    frame_id=fid,
                    shot_description=ShotDescriptionSection(
                        camera_intent=fdata.get("shot_description", ""),
                    ),
                    blocking=BlockingSection(
                        cast_positions_summary=fdata.get("blocking", ""),
                    ),
                )
                frame_sensitivity_packs[fid] = fpack.model_dump(mode="json")
        elif isinstance(frames, list):
            for fdata in frames:
                fid = fdata.get("id", "")
                fpack = FrameSensitivityPack(
                    frame_id=fid,
                    shot_description=ShotDescriptionSection(
                        camera_intent=fdata.get("shot_description", ""),
                    ),
                    blocking=BlockingSection(
                        cast_positions_summary=fdata.get("blocking", ""),
                    ),
                )
                frame_sensitivity_packs[fid] = fpack.model_dump(mode="json")
        graph_data["frame_sensitivity_packs"] = frame_sensitivity_packs

        # Ripple history stub
        graph_data["ripple_history"] = []

        # Write augmented graph
        graph_path.write_text(
            json.dumps(graph_data, indent=2, ensure_ascii=False, default=str),
            encoding="utf-8",
        )

        # Also save DSL preamble as standalone file
        if dsl_preamble:
            dsl_path = project_dir / "graph" / "dsl_preamble.txt"
            dsl_path.write_text(dsl_preamble, encoding="utf-8")

        # Save plan entities as standalone JSON for tooling
        plan_path = project_dir / "graph" / "plan_entities.json"
        plan_path.write_text(
            json.dumps({
                "series": series.model_dump(mode="json"),
                "chapters": [chapter.model_dump(mode="json")],
                "acts": [a.model_dump(mode="json") for a in acts],
                "scenes": [s.model_dump(mode="json") for s in scenes],
                "world": plan_world.model_dump(mode="json") if plan_world else None,
                "cast": plan_cast,
                "locations": plan_locations,
                "props": plan_props,
            }, indent=2, ensure_ascii=False, default=str),
            encoding="utf-8",
        )

        logger.info(
            "after_phase_3: populated plan fields — %d scenes, %d cast, "
            "%d locations, %d props, %d beat packs, %d frame packs, DSL=%d chars",
            len(scenes), len(plan_cast), len(plan_locations), len(plan_props),
            len(beat_sensitivity_packs), len(frame_sensitivity_packs), len(dsl_preamble),
        )
        return True

    except Exception as exc:
        logger.warning("after_phase_3 hook failed (non-fatal): %s", exc)
        return False


# ═══════════════════════════════════════════════════════════════════════════════
# Phase 4 hook — enrich reference image targets
# ═══════════════════════════════════════════════════════════════════════════════


def enrich_phase_4_manifest(project_dir: Path) -> bool:
    """Enrich the manifest with sub-location and state-based reference targets.

    Reads the plan entities from the graph and adds:
      - Sub-location reference image entries under each location
      - Cast state variant reference image entries
      - Prop state variant reference image entries

    Returns True on success, False on failure (non-fatal).
    """
    try:
        plan_path = project_dir / "graph" / "plan_entities.json"
        if not plan_path.exists():
            logger.info("enrich_phase_4: no plan_entities.json — skipping")
            return False

        plan_data = json.loads(plan_path.read_text(encoding="utf-8"))
        manifest_path = project_dir / "project_manifest.json"
        if not manifest_path.exists():
            return False

        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

        # Enrich locations with sub-location references
        plan_locs = plan_data.get("locations", {})
        for loc_entry in manifest.get("locations", []):
            loc_id = loc_entry.get("locationId", "")
            plan_loc = plan_locs.get(loc_id, {})
            sub_locs = plan_loc.get("sub_locations", [])
            if sub_locs:
                loc_entry["subLocationRefs"] = [
                    {
                        "tag": sl.get("tag", ""),
                        "description": sl.get("description", ""),
                        "visualDescription": sl.get("north_view", "") or sl.get("description", ""),
                        "status": "pending",
                    }
                    for sl in sub_locs
                ]

        # Enrich cast with state variant references
        plan_cast = plan_data.get("cast", {})
        for cast_entry in manifest.get("cast", []):
            cast_id = cast_entry.get("castId", "")
            plan_c = plan_cast.get(cast_id, {})
            states = plan_c.get("states", [])
            if states:
                cast_entry["stateRefs"] = [
                    {
                        "tag": st.get("tag", ""),
                        "when": st.get("when", ""),
                        "condition": st.get("condition", ""),
                        "status": "pending",
                    }
                    for st in states
                    if st.get("tag", "") != "base"
                ]

        # Enrich props with state variant references
        plan_props = plan_data.get("props", {})
        for prop_entry in manifest.get("props", []):
            prop_id = prop_entry.get("propId", "")
            plan_p = plan_props.get(prop_id, {})
            states = plan_p.get("states", [])
            if states:
                prop_entry["stateRefs"] = [
                    {
                        "tag": st.get("tag", ""),
                        "when": st.get("when", ""),
                        "visualDescription": st.get("visual_description", ""),
                        "status": "pending",
                    }
                    for st in states
                ]

        # NOTE: We don't write the manifest directly (single-writer rule).
        # Instead, save the enrichment data alongside for the manifest reconciler
        # or the Phase 4 reference builder to consume.
        enrichment_path = project_dir / "graph" / "phase4_enrichment.json"
        enrichment_path.write_text(
            json.dumps({
                "locations": {
                    loc.get("locationId", ""): loc.get("subLocationRefs", [])
                    for loc in manifest.get("locations", [])
                    if loc.get("subLocationRefs")
                },
                "cast": {
                    c.get("castId", ""): c.get("stateRefs", [])
                    for c in manifest.get("cast", [])
                    if c.get("stateRefs")
                },
                "props": {
                    p.get("propId", ""): p.get("stateRefs", [])
                    for p in manifest.get("props", [])
                    if p.get("stateRefs")
                },
            }, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

        logger.info("enrich_phase_4: wrote phase4_enrichment.json")
        return True

    except Exception as exc:
        logger.warning("enrich_phase_4 hook failed (non-fatal): %s", exc)
        return False


# ═══════════════════════════════════════════════════════════════════════════════
# Frame prompt assembly hook
# ═══════════════════════════════════════════════════════════════════════════════


def assemble_new_frame_prompts(project_dir: Path) -> bool:
    """Run the new §4.7 frame prompt assembler alongside legacy prompts.

    For each frame, reads the graph data and produces a new-schema prompt
    that feeds sensitivity/context pack fields into the downstream model.
    Saves these alongside the legacy prompts in frames/prompts/.

    Returns True on success, False on failure (non-fatal).
    """
    try:
        from pipeline.morpheus_pipeline.frame_prompt_assembler import assemble_frame_prompt

        graph_path = project_dir / "graph" / "narrative_graph.json"
        if not graph_path.exists():
            return False

        graph_data = json.loads(graph_path.read_text(encoding="utf-8"))
        plan_world = graph_data.get("plan_world", {})
        plan_locations = graph_data.get("plan_locations", {})
        frame_sens_packs = graph_data.get("frame_sensitivity_packs", {})

        # Get frames
        frames = graph_data.get("frames", {})
        if isinstance(frames, list):
            frames = {f.get("id", f"f_{i}"): f for i, f in enumerate(frames)}

        prompts_dir = project_dir / "frames" / "prompts"
        prompts_dir.mkdir(parents=True, exist_ok=True)

        count = 0
        for fid, fdata in frames.items():
            # Get frame sensitivity pack
            fpack = frame_sens_packs.get(fid, {})
            shot_desc = fpack.get("shot_description", "") or fdata.get("shot_description", "")

            # Get location info
            loc_id = fdata.get("location_id", "")
            plan_loc = plan_locations.get(loc_id, {})
            sub_locs = plan_loc.get("sub_locations", [])
            sub_loc_tag = sub_locs[0].get("tag", "") if sub_locs else ""
            visible_desc = sub_locs[0].get("description", "") if sub_locs else ""

            # Cast visible
            cast_visible = []
            for cv in fdata.get("cast_visible", []) or []:
                if isinstance(cv, dict):
                    cast_visible.append({
                        "cast_tag": cv.get("cast_id", ""),
                        "state_tag": cv.get("active_state_tag", "base"),
                        "frame_position": cv.get("staging_position", ""),
                        "distance": cv.get("distance_descriptor", ""),
                        "action": cv.get("action", ""),
                        "facing": cv.get("facing_direction", ""),
                        "pose": cv.get("pose", ""),
                        "general": cv.get("description", ""),
                    })

            # Spatial relations from sensitivity pack
            spatial_rels = fpack.get("spatial_relations", [])
            if not spatial_rels and fdata.get("blocking"):
                spatial_rels = [fdata["blocking"]]

            prompt = assemble_frame_prompt(
                world_context=plan_world,
                shot_description=shot_desc,
                sub_location_tag=sub_loc_tag,
                visible_description_interaction=visible_desc,
                cast_visible=cast_visible,
                spatial_relations=spatial_rels,
            )

            # Save new-schema prompt alongside legacy prompt
            prompt_path = prompts_dir / f"{fid}_morpheus.json"
            prompt_path.write_text(
                json.dumps({
                    "frame_id": fid,
                    "prompt": prompt,
                    "schema_version": "morpheuswire_plan",
                    "sensitivity_pack": fpack,
                    "world_context": plan_world,
                }, indent=2, ensure_ascii=False, default=str),
                encoding="utf-8",
            )
            count += 1

        logger.info("assemble_new_frame_prompts: wrote %d new-schema prompts", count)
        return True

    except Exception as exc:
        logger.warning("assemble_new_frame_prompts hook failed (non-fatal): %s", exc)
        return False
