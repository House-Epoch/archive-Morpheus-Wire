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
import logging
from pathlib import Path

from .api import build_shot_packet, get_frame_cast_records, get_frame_prop_records

_logger = logging.getLogger("graph.materializer")
from .schema import NarrativeGraph
from .reference_collector import ReferenceImageCollector, cast_bible_snapshot_for_frame
from .store import GraphStore


def _join_text(*values: object) -> str:
    parts: list[str] = []
    for value in values:
        if isinstance(value, str):
            text = value.strip()
            if text:
                parts.append(text)
        elif isinstance(value, list):
            text = ", ".join(str(item).strip() for item in value if str(item).strip())
            if text:
                parts.append(text)
    return "; ".join(dict.fromkeys(parts))


_WORLD_FIELD_NAMES = (
    "era",
    "culture",
    "technology_level",
    "world_description",
    "architecture_style",
    "principles",
)


def _world_fields_from_node(node: object | None) -> dict[str, str]:
    if node is None:
        return {}
    return {
        field: text
        for field in _WORLD_FIELD_NAMES
        for text in [str(getattr(node, field, "") or "").strip()]
        if text
    }


def materialize_all(graph: NarrativeGraph, project_dir: str | Path) -> dict:
    """Export the full graph to flat files. Returns summary."""
    project_dir = Path(project_dir)
    counts = {}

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
        ident = cast.identity
        prompt_node = graph.cast_prompt_nodes.get(cast_id)
        canonical_appearance = _join_text(
            ident.head,
            ident.eyes,
            ident.hair,
            ident.face,
            ident.skin,
            ident.build,
            ident.stature,
            ident.upperbody,
            ident.lowerbody,
        )
        profile = {
            "castId": cast.cast_id,
            "name": cast.name,
            "displayName": cast.display_name,
            "appearance": canonical_appearance,
            "personality": cast.personality,
            "role": cast.role.value if hasattr(cast.role, 'value') else cast.role,
            "arcSummary": cast.arc_summary,
            "storySummary": cast.story_summary,
            "relationships": cast.relationships,
            "firstAppearance": cast.first_appearance,
            "scenesPresent": cast.scenes_present,
            "dialogueLineCount": cast.dialogue_line_count,
            "sceneCount": cast.scene_count,
            "importanceScore": cast.importance_score,
            "voiceNotes": cast.voice_notes,
            "referencePreset": prompt_node.reference_preset if prompt_node else "single_subject_full_body",
            "worldPrompt": prompt_node.world_prompt if prompt_node else "",
            "worldFields": prompt_node.world_fields if prompt_node else {},
            "identityPrompt": prompt_node.identity_prompt if prompt_node else canonical_appearance,
            "baseStatePrompt": prompt_node.base_state_prompt if prompt_node else "",
            "promptText": prompt_node.prompt_text if prompt_node else "",
            "statePrompts": prompt_node.state_prompts if prompt_node else {},
            "mediaPaths": prompt_node.media_paths if prompt_node else [],
            "stateMediaPaths": prompt_node.state_media_paths if prompt_node else {},
            "identity": {
                "ageDescriptor": ident.age_descriptor,
                "gender": ident.gender,
                "ethnicity": ident.ethnicity,
                "head": ident.head,
                "eyes": ident.eyes,
                "hair": ident.hair,
                "face": ident.face,
                "skin": ident.skin,
                "build": ident.build,
                "stature": ident.stature,
                "upperbody": ident.upperbody,
                "lowerbody": ident.lowerbody,
            },
            "stateVariants": {k: {"stateTag": v.state_tag, "description": v.description,
                                  "clothing": v.clothing, "top": v.top,
                                  "bottom": v.bottom, "headwear": v.headwear,
                                  "footwear": v.footwear, "accessory": v.accessory,
                                  "condition": v.condition,
                                  "derivedFrom": v.derived_from,
                                  "mediaPath": v.media_path,
                                  "triggerFrame": v.trigger_frame}
                              for k, v in cast.state_variants.items()},
            # Generation tracking
            "compositePath": cast.composite_path,
            "compositeStatus": cast.composite_status,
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
        prompt_node = graph.location_prompt_nodes.get(loc_id)
        profile = {
            "locationId": loc.location_id,
            "name": loc.name,
            "description": loc.description,
            "size": loc.size,
            "structures": loc.structures,
            "appearance": loc.appearance,
            "northfacing": loc.northfacing,
            "southfacing": loc.southfacing,
            "eastfacing": loc.eastfacing,
            "westfacing": loc.westfacing,
            "exteriorView": loc.exterior_view,
            "storySummary": loc.story_summary,
            "scenesUsed": loc.scenes_used,
            "referencePreset": prompt_node.reference_preset if prompt_node else "single_environment_reference",
            "worldPrompt": prompt_node.world_prompt if prompt_node else "",
            "worldFields": prompt_node.world_fields if prompt_node else _world_fields_from_node(loc),
            "promptText": prompt_node.prompt_text if prompt_node else _join_text(
                loc.description,
                loc.size,
                loc.structures,
                loc.appearance,
                loc.northfacing,
                loc.southfacing,
                loc.eastfacing,
                loc.westfacing,
                loc.exterior_view,
            ),
            "sublocationPrompts": prompt_node.sublocation_prompts if prompt_node else {},
            "mediaPaths": prompt_node.media_paths if prompt_node else [],
            "sublocationMediaPaths": prompt_node.sublocation_media_paths if prompt_node else {},
            "primaryImagePath": loc.primary_image_path,
            "imageStatus": loc.image_status,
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
        prompt_node = graph.prop_prompt_nodes.get(prop_id)
        profile = {
            "propId": prop.prop_id,
            "name": prop.name,
            "description": prop.description,
            "appearance": prop.appearance,
            "use": prop.use,
            "states": prop.states,
            "storySummary": prop.story_summary,
            "scenesUsed": prop.scenes_used,
            "referencePreset": prompt_node.reference_preset if prompt_node else "single_object_reference",
            "worldPrompt": prompt_node.world_prompt if prompt_node else "",
            "worldFields": prompt_node.world_fields if prompt_node else _world_fields_from_node(prop),
            "promptText": prompt_node.prompt_text if prompt_node else _join_text(
                prop.description,
                prop.appearance,
                prop.use,
            ),
            "statePrompts": prompt_node.state_prompts if prompt_node else {},
            "mediaPaths": prompt_node.media_paths if prompt_node else [],
            "stateMediaPaths": prompt_node.state_media_paths if prompt_node else {},
            "imagePath": prop.image_path,
        }
        path = prop_dir / f"{prop_id}.json"
        path.write_text(json.dumps(profile, indent=2, ensure_ascii=False), encoding="utf-8")
        count += 1

    return count


def materialize_dialogue(graph: NarrativeGraph, output_path: Path) -> int:
    """Write dialogue.json with all dialogue lines and full metadata."""
    output_path.parent.mkdir(parents=True, exist_ok=True)

    lines = []
    for frame_id in graph.frame_order:
        frame = graph.frames.get(frame_id)
        if frame is None:
            continue
        environment = getattr(frame, "dialogue_environment", None)
        for index, turn in enumerate(getattr(frame, "dialogue", []) or [], start=1):
            line = str(getattr(turn, "text", "") or "").strip()
            cast_id = str(getattr(turn, "cast_id", "") or "").strip()
            speaker = str(getattr(turn, "speaker_tag", "") or cast_id).strip()
            if not line and not speaker and not cast_id:
                continue
            dialogue_id = str(
                getattr(turn, "text_coordinate", "")
                or f"{frame_id}_dialogue_{index:02d}"
            )
            extension_prompts = list(getattr(frame, "video_extension_prompts", []) or [])
            lines.append({
                "dialogueId": dialogue_id,
                "beatId": frame.beat_id,
                "sceneId": frame.beat_id,
                "frameId": frame_id,
                "startFrame": frame_id,
                "endFrame": frame_id,
                "primaryVisualFrame": frame_id,
                "reactionFrameIds": [],
                "speaker": speaker,
                "castId": cast_id,
                "line": line,
                "rawLine": line,
                "performanceDirection": str(getattr(turn, "tone_delivery", "") or "").strip(),
                "envTags": "",
                "envLocation": None,
                "envDistance": None,
                "envMedium": getattr(environment, "medium", None) if environment is not None else None,
                "envIntensity": getattr(environment, "intensity", None) if environment is not None else None,
                "envAtmosphere": list(getattr(environment, "atmosphere", []) or []) if environment is not None else [],
                "estimatedDurationSec": getattr(frame, "estimated_dialogue_duration_sec", None),
                "primaryClipDurationSec": getattr(frame, "primary_clip_duration_sec", None),
                "videoExtensionRequired": bool(getattr(frame, "video_extension_required", False)),
                "videoExtensionCount": int(getattr(frame, "video_extension_count", 0) or 0),
                "videoExtensionTotalDurationSec": float(getattr(frame, "video_extension_total_duration_sec", 0.0) or 0.0),
                "videoExtensionSegmentDurationSec": None,
                "videoExtensionPrompt": extension_prompts[0] if extension_prompts else "",
                "videoExtensionPrompts": extension_prompts,
                "videoExtensionPaths": list(getattr(frame, "video_extension_paths", []) or []),
                "order": len(lines),
            })

    if not lines:
        for did in graph.dialogue_order:
            dnode = graph.dialogue.get(did)
            if not dnode:
                continue
            extension_prompt = getattr(dnode, "video_extension_prompt", "")
            extension_prompts = list(getattr(dnode, "video_extension_prompts", []) or [])
            if extension_prompt and not extension_prompts:
                extension_prompts = [extension_prompt]
            lines.append({
                "dialogueId": dnode.dialogue_id,
                "beatId": dnode.beat_id,
                "sceneId": dnode.beat_id,
                "frameId": dnode.primary_visual_frame,
                "startFrame": dnode.start_frame,
                "endFrame": dnode.end_frame,
                "primaryVisualFrame": dnode.primary_visual_frame,
                "reactionFrameIds": dnode.reaction_frame_ids,
                "speaker": dnode.speaker,
                "castId": dnode.cast_id,
                "line": dnode.line,
                "rawLine": dnode.raw_line,
                "performanceDirection": dnode.performance_direction,
                "envTags": dnode.env_tags,
                "envLocation": dnode.env_location,
                "envDistance": dnode.env_distance,
                "envMedium": dnode.env_medium,
                "envIntensity": dnode.env_intensity,
                "envAtmosphere": dnode.env_atmosphere,
                "estimatedDurationSec": dnode.estimated_duration_sec,
                "primaryClipDurationSec": dnode.primary_clip_duration_sec,
                "videoExtensionRequired": dnode.video_extension_required,
                "videoExtensionCount": dnode.video_extension_count,
                "videoExtensionTotalDurationSec": dnode.video_extension_total_duration_sec,
                "videoExtensionSegmentDurationSec": dnode.video_extension_segment_duration_sec,
                "videoExtensionPrompt": extension_prompt,
                "videoExtensionPrompts": extension_prompts,
                "videoExtensionPaths": dnode.video_extension_paths,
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

    visual = graph.visual
    analysis = {
        "mediaStyle": visual.media_style,
        "stylePrefix": visual.style_prefix,
        "generationPriority": [],
        "entitiesToSkip": [],
        "skipReason": {},
    }

    # Build generation priority: mood boards -> cast by dialogue count -> locations -> props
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
    """Update project_manifest.json with frames, cast, locations, props, and storyboard grids."""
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
    existing_frames_by_id = {
        frame.get("frameId"): frame
        for frame in manifest.get("frames", [])
        if isinstance(frame, dict) and frame.get("frameId")
    }

    store = GraphStore(manifest_path.parent)
    sequence_id = getattr(graph.project, "project_id", "") or ""
    cast_bible = store.load_latest_cast_bible(sequence_id=sequence_id)
    if cast_bible is None:
        cast_bible = ReferenceImageCollector(graph, manifest_path.parent).build_cast_bible(
            sequence_id=sequence_id
        )

    # Project metadata from onboarding
    manifest["mediaStyle"] = graph.project.media_style
    manifest["mediaStylePrefix"] = graph.project.media_style_prefix
    manifest["frameBudget"] = graph.project.frame_budget if graph.project.frame_budget is not None else "auto"
    manifest["outputSize"] = graph.project.output_size
    manifest["creativeFreedom"] = graph.project.creative_freedom
    manifest["creativeFreedomPermission"] = graph.project.creative_freedom_permission
    manifest["creativeFreedomFailureModes"] = graph.project.creative_freedom_failure_modes
    manifest["dialoguePolicy"] = graph.project.dialogue_policy

    # Cast array
    manifest["cast"] = [
        {
            "castId": c.cast_id,
            "name": c.name,
            "role": c.role.value if hasattr(c.role, 'value') else c.role,
            "profilePath": f"cast/{c.cast_id}.json",
            "compositePath": c.composite_path,
            "dialogueLineCount": c.dialogue_line_count,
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
    manifest["castBible"] = {
        "version": cast_bible.get("version") if cast_bible else None,
        "runId": cast_bible.get("run_id") if cast_bible else None,
        "sequenceId": cast_bible.get("sequence_id") if cast_bible else None,
        "characterCount": len(cast_bible.get("characters") or {}) if cast_bible else 0,
        "locationCount": len(cast_bible.get("locations") or {}) if cast_bible else 0,
    }

    # Frames array
    projected_frame_keys = {
        "frameId",
        "beatId",
        "sceneId",
        "sequenceIndex",
        "cinematicTag",
        "castIds",
        "locationId",
        "propIds",
        "narrativeBeat",
        "actionSummary",
        "videoOptimizedPromptBlock",
        "suggestedDuration",
        "isDialogue",
        "dialogueIds",
        "dialogueRef",
        "dialogue",
        "sourceText",
        "timeOfDay",
        "emotionalArc",
        "visualFlowElement",
        "composition",
        "background",
        "directing",
        "backgroundVisualDescription",
        "sfxDescription",
        "atmosphericSoundDescription",
        "shotDescription",
        "lighting",
        "emotion",
        "repVideoPrompt",
        "promptNode",
        "castBibleSnapshot",
        "continuityChain",
        "previousFrameId",
        "nextFrameId",
        "status",
        "generatedImagePath",
        "videoPath",
    }
    manifest["frames"] = []
    for fid in graph.frame_order:
        frame = graph.frames.get(fid)
        if not frame:
            continue

        cast_states = get_frame_cast_records(graph, fid)
        prop_states = get_frame_prop_records(graph, fid)

        cast_ids = [cs.cast_id for cs in cast_states
                    if cs.frame_role not in ("referenced",)]
        try:
            shot_packet = build_shot_packet(graph, fid)
            if shot_packet.visible_cast_ids:
                cast_ids = list(shot_packet.visible_cast_ids)
        except Exception as _exc:
            _logger.debug("build_shot_packet failed for %s: %s", fid, _exc, exc_info=True)
        prop_ids = [ps.prop_id for ps in prop_states]
        frame_prompt = graph.frame_prompt_nodes.get(fid)
        if frame_prompt:
            if frame_prompt.visible_prop_ids:
                prop_ids = list(frame_prompt.visible_prop_ids)
            if frame_prompt.location_id:
                location_id = frame_prompt.location_id
            else:
                location_id = frame.location_id
            prompt_text = frame_prompt.prompt_text
        else:
            location_id = frame.location_id
            prompt_text = frame.shot_description or frame.narrative_beat or frame.source_text

        existing_frame = existing_frames_by_id.get(frame.frame_id, {})
        runtime_fields = {
            key: value
            for key, value in existing_frame.items()
            if key not in projected_frame_keys
        }

        ct = frame.cinematic_tag
        projected_frame = {
            "frameId": frame.frame_id,
            "beatId": frame.beat_id,
            "sceneId": frame.beat_id,
            "sequenceIndex": frame.sequence_index,
            "cinematicTag": {
                "tag": ct.tag,
                "family": ct.family,
                "ai_prompt_language": ct.ai_prompt_language,
            },
            "castIds": cast_ids,
            "locationId": location_id,
            "propIds": prop_ids,
            "narrativeBeat": frame.narrative_beat,
            "videoOptimizedPromptBlock": prompt_text,
            "sourceText": frame.source_text,
            "dialogue": [turn.model_dump() for turn in frame.dialogue],
            "backgroundVisualDescription": frame.background_visual_description,
            "sfxDescription": frame.sfx_description,
            "atmosphericSoundDescription": frame.atmospheric_sound_description,
            "shotDescription": frame.shot_description,
            "lighting": frame.lighting,
            "emotion": frame.emotion,
            "repVideoPrompt": frame.rep_video_prompt,
            "promptNode": frame_prompt.model_dump(exclude={"frame"}) if frame_prompt else None,
            "castBibleSnapshot": cast_bible_snapshot_for_frame(
                cast_bible,
                graph,
                frame.frame_id,
                cast_ids=cast_ids,
            ),
            "status": frame.status,
            "generatedImagePath": frame.composed_image_path,
            "videoPath": frame.video_path,
        }
        projected_frame.update(runtime_fields)
        manifest["frames"].append(projected_frame)

    # Storyboard grids
    manifest["storyboardGrids"] = [
        {
            "gridId": g.grid_id,
            "frameIds": g.frame_ids,
            "frameCount": g.frame_count,
            "rows": g.rows,
            "cols": g.cols,
            "beatIds": g.scene_ids,
            "sceneIds": g.scene_ids,
            "breakReason": g.break_reason,
            "previousGridId": g.previous_grid_id,
            "nextGridId": g.next_grid_id,
            "compositeImagePath": g.composite_image_path,
            "cellImageDir": g.cell_image_dir,
            "cellMap": {str(k): v for k, v in g.cell_map.items()},
            "castPresent": g.cast_present,
            "propsPresent": g.props_present,
            "storyboardStatus": g.storyboard_status,
            "shotMatchGroups": [
                {
                    "groupId": smg.group_id,
                    "frameIds": smg.frame_ids,
                    "matchBasis": smg.match_basis,
                    "confidence": smg.confidence,
                }
                for smg in g.shot_match_groups
            ],
        }
        for g in graph.storyboard_grids.values()
    ]

    manifest["dialoguePath"] = "dialogue.json"

    # Restore preserved fields that other processes own
    manifest["phases"] = existing_phases
    if existing_status:
        manifest["status"] = existing_status
    manifest["version"] = existing_version + 1

    # Write
    tmp_path = manifest_path.with_suffix(".json.tmp")
    tmp_path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    tmp_path.replace(manifest_path)
    return len(manifest.get("frames", []))
