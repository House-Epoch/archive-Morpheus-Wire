"""Legacy payload migrations for loading pre-collapse graph snapshots."""

from __future__ import annotations

from enum import Enum
from typing import Any

from pipeline.graph.directional import normalize_camera_facing


def _legacy_frame_value(container: Any, key: str) -> Any:
    if not container:
        return ""
    if isinstance(container, dict):
        return container.get(key, "")
    return getattr(container, key, "")


def _legacy_frame_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, Enum):
        return str(value.value)
    if isinstance(value, (list, tuple, set)):
        return ", ".join(part for part in (_legacy_frame_text(item) for item in value) if part)
    return str(value).strip()


def _legacy_frame_join(parts: list[Any]) -> str:
    seen: set[str] = set()
    result: list[str] = []
    for part in parts:
        text = _legacy_frame_text(part)
        if not text or text in seen:
            continue
        seen.add(text)
        result.append(text)
    return " | ".join(result)


def _legacy_frame_labeled(container: Any, label: str, key: str) -> str:
    text = _legacy_frame_text(_legacy_frame_value(container, key))
    return f"{label}: {text}" if text else ""


def _set_legacy_flat_text(data: dict[str, Any], key: str, parts: list[Any]) -> None:
    if _legacy_frame_text(data.get(key)):
        return
    text = _legacy_frame_join(parts)
    if text:
        data[key] = text


def _migrate_legacy_frame_wrappers(data: dict[str, Any]) -> None:
    composition = data.pop("composition", None) or {}
    directing = data.pop("directing", None) or {}
    background = data.pop("background", None) or {}
    environment = data.pop("environment", None) or {}
    cinematic_tag = data.pop("cinematic_tag", None) or {}

    lighting = _legacy_frame_value(environment, "lighting")
    atmosphere = _legacy_frame_value(environment, "atmosphere")

    _set_legacy_flat_text(data, "lighting", [
        _legacy_frame_labeled(lighting, "direction", "direction"),
        _legacy_frame_labeled(lighting, "quality", "quality"),
        _legacy_frame_labeled(lighting, "color temp", "color_temp"),
        _legacy_frame_labeled(lighting, "motivated source", "motivated_source"),
        _legacy_frame_labeled(lighting, "shadow behavior", "shadow_behavior"),
    ])
    _set_legacy_flat_text(data, "shot_description", [
        _legacy_frame_value(cinematic_tag, "ai_prompt_language"),
        _legacy_frame_value(cinematic_tag, "definition"),
        _legacy_frame_value(cinematic_tag, "lens_guidance"),
        _legacy_frame_value(cinematic_tag, "dof_guidance"),
        _legacy_frame_labeled(composition, "shot", "shot"),
        _legacy_frame_labeled(composition, "angle", "angle"),
        _legacy_frame_labeled(composition, "movement", "movement"),
        _legacy_frame_labeled(composition, "focus", "focus"),
        _legacy_frame_labeled(composition, "placement", "placement"),
        _legacy_frame_labeled(composition, "grouping", "grouping"),
        _legacy_frame_labeled(composition, "blocking", "blocking"),
        _legacy_frame_labeled(composition, "rule", "rule"),
        _legacy_frame_labeled(composition, "transition", "transition"),
        _legacy_frame_labeled(directing, "dramatic purpose", "dramatic_purpose"),
        _legacy_frame_labeled(directing, "beat turn", "beat_turn"),
        _legacy_frame_labeled(directing, "POV owner", "pov_owner"),
        _legacy_frame_labeled(directing, "viewer learns", "viewer_knowledge_delta"),
        _legacy_frame_labeled(directing, "power dynamic", "power_dynamic"),
        _legacy_frame_labeled(directing, "tension source", "tension_source"),
        _legacy_frame_labeled(directing, "camera motivation", "camera_motivation"),
        _legacy_frame_labeled(directing, "movement motivation", "movement_motivation"),
        _legacy_frame_labeled(directing, "movement path", "movement_path"),
        _legacy_frame_labeled(directing, "reaction target", "reaction_target"),
    ])
    _set_legacy_flat_text(data, "background_visual_description", [
        _legacy_frame_value(background, "visible_description"),
        _legacy_frame_labeled(background, "camera facing", "camera_facing"),
        _legacy_frame_labeled(background, "background action", "background_action"),
        _legacy_frame_labeled(background, "depth layers", "depth_layers"),
        _legacy_frame_labeled(environment, "materials", "materials_present"),
        _legacy_frame_labeled(environment, "foreground objects", "foreground_objects"),
        _legacy_frame_labeled(environment, "midground", "midground_detail"),
        _legacy_frame_labeled(environment, "background depth", "background_depth"),
        _legacy_frame_labeled(atmosphere, "weather", "weather"),
        _legacy_frame_labeled(atmosphere, "particles", "particles"),
        _legacy_frame_labeled(atmosphere, "ambient motion", "ambient_motion"),
        _legacy_frame_labeled(atmosphere, "temperature", "temperature_feel"),
        _legacy_frame_labeled(directing, "background life", "background_life"),
    ])
    # Promote the legacy nested background.camera_facing into the structured
    # FrameNode.camera_facing so migrated snapshots drive the directional
    # engine (location-view selection + reference variants), not just the
    # flattened background text above.
    if not _legacy_frame_text(data.get("camera_facing")):
        legacy_facing = normalize_camera_facing(_legacy_frame_value(background, "camera_facing"))
        if legacy_facing:
            data["camera_facing"] = legacy_facing
    _set_legacy_flat_text(data, "sfx_description", [
        _legacy_frame_value(background, "background_sound"),
    ])
    _set_legacy_flat_text(data, "atmospheric_sound_description", [
        _legacy_frame_value(background, "background_music"),
        _legacy_frame_labeled(atmosphere, "ambient motion", "ambient_motion"),
    ])

def _legacy_model_dict(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return dict(value)
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    try:
        return dict(value)
    except Exception:
        return {}


def _legacy_state_items(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, dict):
        raw_items = value.values()
    elif isinstance(value, list):
        raw_items = value
    else:
        raw_items = []
    return [_legacy_model_dict(item) for item in raw_items]


def _ensure_frame_payload(frames: dict[str, Any], frame_id: str) -> dict[str, Any] | None:
    frame = frames.get(frame_id)
    if frame is None:
        return None
    if isinstance(frame, dict):
        return frame
    if hasattr(frame, "model_dump"):
        payload = frame.model_dump(mode="json")
        frames[frame_id] = payload
        return payload
    return None


def _upsert_frame_cast_payload(frame: dict[str, Any], state: dict[str, Any]) -> None:
    cast_id = str(state.get("cast_id") or "").strip()
    if not cast_id:
        return
    records = frame.setdefault("cast_visible", [])
    if not isinstance(records, list):
        records = []
        frame["cast_visible"] = records
    existing = next(
        (item for item in records if isinstance(item, dict) and item.get("cast_id") == cast_id),
        None,
    )
    if existing is None:
        existing = {"cast_id": cast_id}
        records.append(existing)
    existing["frame_id"] = str(state.get("frame_id") or "")
    field_map = {
        "frame_role": "frame_role",
        "action": "action",
        "movement": "movement",
        "acting_cue": "acting_cue",
        "voice_quality": "voice_quality",
        "posture": "posture",
        "facing_direction": "facing_direction",
        "spatial_position": "spatial_position",
        "eye_direction": "eye_direction",
        "screen_position": "screen_position",
        "looking_at": "looking_at",
        "emotion": "emotion",
        "emotion_intensity": "emotion_intensity",
        "clothing_state": "clothing_state",
        "clothing_current": "clothing_current",
        "injury": "injury",
        "hair_state": "hair_state",
        "active_state_tag": "active_state_tag",
        "props_held": "props_held",
        "props_interacted": "props_interacted",
        "prop_relations": "prop_relations",
    }
    for source_key, target_key in field_map.items():
        value = state.get(source_key)
        if value not in (None, "", []):
            existing[target_key] = value
    active_state = str(existing.get("active_state_tag") or existing.get("state") or "base")
    existing["state"] = active_state
    existing["active_state_tag"] = active_state
    if state.get("screen_position") and not existing.get("position"):
        existing["position"] = state["screen_position"]
    if state.get("spatial_position") and not existing.get("depth"):
        existing["depth"] = state["spatial_position"]
    if state.get("eye_direction") and not existing.get("head_facing"):
        existing["head_facing"] = state["eye_direction"]
    if state.get("facing_direction") and not existing.get("body_facing"):
        existing["body_facing"] = state["facing_direction"]
    interaction_parts = [
        state.get("action"),
        state.get("movement"),
        state.get("acting_cue"),
    ]
    if not existing.get("interaction_document"):
        existing["interaction_document"] = "; ".join(
            str(part).strip() for part in interaction_parts if str(part or "").strip()
        )
    cast_ids = frame.setdefault("cast_ids", [])
    if isinstance(cast_ids, list) and cast_id not in cast_ids:
        cast_ids.append(cast_id)
    if state.get("emotion") and not frame.get("emotion"):
        frame["emotion"] = state["emotion"]


def _upsert_frame_prop_payload(frame: dict[str, Any], state: dict[str, Any]) -> None:
    prop_id = str(state.get("prop_id") or "").strip()
    if not prop_id:
        return
    records = frame.setdefault("prop_visible", [])
    if not isinstance(records, list):
        records = []
        frame["prop_visible"] = records
    existing = next(
        (item for item in records if isinstance(item, dict) and item.get("prop_id") == prop_id),
        None,
    )
    if existing is None:
        existing = {"prop_id": prop_id}
        records.append(existing)
    existing["frame_id"] = str(state.get("frame_id") or "")
    for key in (
        "holder_cast_id",
        "condition",
        "condition_detail",
        "spatial_position",
        "screen_position",
        "visibility",
        "size_hint",
        "frame_role",
        "interacting_cast",
    ):
        value = state.get(key)
        if value not in (None, "", []):
            existing[key] = value
    if not existing.get("condition_or_action"):
        existing["condition_or_action"] = " ".join(
            str(part).strip()
            for part in (
                state.get("condition_detail"),
                state.get("condition"),
                state.get("spatial_position"),
            )
            if str(part or "").strip()
        )
    prop_ids = frame.setdefault("prop_ids", [])
    if isinstance(prop_ids, list) and prop_id not in prop_ids:
        prop_ids.append(prop_id)


def _apply_frame_location_payload(frame: dict[str, Any], state: dict[str, Any]) -> None:
    if state.get("condition_modifiers"):
        frame["location_condition_modifiers"] = list(state.get("condition_modifiers") or [])
    if state.get("atmosphere_override"):
        frame["location_atmosphere_override"] = state["atmosphere_override"]
    if state.get("lighting_override"):
        frame["location_lighting_override"] = state["lighting_override"]
    if state.get("damage_level"):
        frame["location_damage_level"] = state["damage_level"]
    background_parts = [
        frame.get("background_visual_description"),
        "; ".join(frame.get("location_condition_modifiers") or []),
        frame.get("location_atmosphere_override"),
        frame.get("location_lighting_override"),
        "" if frame.get("location_damage_level") in (None, "", "none") else f"damage={frame.get('location_damage_level')}",
    ]
    frame["background_visual_description"] = "; ".join(
        str(part).strip() for part in background_parts if str(part or "").strip()
    )


def _coerce_beat_registry(value: Any, beat_model_cls: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        raw_items = value.items()
    elif isinstance(value, list):
        raw_items = ((None, item) for item in value)
    else:
        raw_items = []

    beats: dict[str, Any] = {}
    for raw_id, payload in raw_items:
        data = _legacy_model_dict(payload)
        if raw_id and not data.get("beat_id") and not data.get("scene_id"):
            data["beat_id"] = str(raw_id)
        beat = beat_model_cls.model_validate(data)
        beats[beat.beat_id] = beat
    return beats

def migrate_dialogue_registry_to_frames(data: Any) -> Any:
    if not isinstance(data, dict):
        return data
    migrated = dict(data)
    frames = migrated.get("frames")
    dialogue = migrated.get("dialogue")
    if not isinstance(frames, dict) or not isinstance(dialogue, dict):
        return migrated

    def _as_dict(value: Any) -> dict[str, Any]:
        if isinstance(value, dict):
            return dict(value)
        if hasattr(value, "model_dump"):
            return value.model_dump(mode="json")
        return {}

    for dialogue_id, raw_node in dialogue.items():
        node = _as_dict(raw_node)
        if not node:
            continue
        target_frame_id = str(
            node.get("primary_visual_frame")
            or node.get("start_frame")
            or node.get("frame_id")
            or ""
        ).strip()
        frame = frames.get(target_frame_id)
        if not isinstance(frame, dict):
            continue

        turn = {
            "speaker_tag": node.get("speaker") or node.get("speaker_tag") or "",
            "cast_id": node.get("cast_id") or "",
            "tone_delivery": node.get("performance_direction") or node.get("tone_delivery") or "",
            "text": node.get("raw_line") or node.get("line") or node.get("text") or "",
            "text_coordinate": node.get("dialogue_id") or str(dialogue_id),
        }
        existing_turns = frame.get("dialogue")
        if not isinstance(existing_turns, list):
            existing_turns = []
        existing_coordinates = {
            str(_as_dict(item).get("text_coordinate") or _as_dict(item).get("dialogue_id") or "")
            for item in existing_turns
        }
        if turn["text"] and turn["text_coordinate"] not in existing_coordinates:
            frame["dialogue"] = [*existing_turns, turn]

        dialogue_ids = frame.get("dialogue_ids")
        if not isinstance(dialogue_ids, list):
            dialogue_ids = []
        if str(dialogue_id) not in dialogue_ids:
            frame["dialogue_ids"] = [*dialogue_ids, str(dialogue_id)]

        frame["is_dialogue"] = True
        if not frame.get("text_coordinate"):
            frame["text_coordinate"] = turn["text_coordinate"]
        if not frame.get("speaker_tag"):
            frame["speaker_tag"] = turn["speaker_tag"]
        if not frame.get("tone_delivery"):
            frame["tone_delivery"] = turn["tone_delivery"]

        dialogue_environment = frame.get("dialogue_environment")
        if not isinstance(dialogue_environment, dict):
            dialogue_environment = {}
        if not dialogue_environment.get("medium") and node.get("env_medium"):
            dialogue_environment["medium"] = node.get("env_medium")
        if not dialogue_environment.get("intensity") and node.get("env_intensity"):
            dialogue_environment["intensity"] = node.get("env_intensity")
        if not dialogue_environment.get("atmosphere") and node.get("env_atmosphere"):
            dialogue_environment["atmosphere"] = node.get("env_atmosphere")
        if not dialogue_environment.get("location") and node.get("env_location"):
            dialogue_environment["location"] = node.get("env_location")
        if not dialogue_environment.get("distance") and node.get("env_distance"):
            dialogue_environment["distance"] = node.get("env_distance")
        if not dialogue_environment.get("tags") and node.get("env_tags"):
            dialogue_environment["tags"] = node.get("env_tags")
        if dialogue_environment:
            frame["dialogue_environment"] = dialogue_environment

        if node.get("estimated_duration_sec") is not None and frame.get("estimated_dialogue_duration_sec") is None:
            frame["estimated_dialogue_duration_sec"] = node.get("estimated_duration_sec")
        if node.get("primary_clip_duration_sec") is not None and frame.get("primary_clip_duration_sec") is None:
            frame["primary_clip_duration_sec"] = node.get("primary_clip_duration_sec")
        for source_key, frame_key in (
            ("video_extension_required", "video_extension_required"),
            ("video_extension_count", "video_extension_count"),
            ("video_extension_total_duration_sec", "video_extension_total_duration_sec"),
        ):
            if node.get(source_key) not in (None, "", []) and frame.get(frame_key) in (None, "", [], 0, False):
                frame[frame_key] = node.get(source_key)
        if node.get("video_extension_paths") and not frame.get("video_extension_paths"):
            frame["video_extension_paths"] = node.get("video_extension_paths")
        if node.get("video_extension_prompts") and not frame.get("video_extension_prompts"):
            frame["video_extension_prompts"] = node.get("video_extension_prompts")
        elif node.get("video_extension_prompt") and not frame.get("video_extension_prompts"):
            frame["video_extension_prompts"] = [node.get("video_extension_prompt")]

    migrated["frames"] = frames
    return migrated


def backfill_frame_cast_roles(data: Any) -> Any:
    """Tolerant backfill for snapshots saved while presence fields were
    ``exclude=True`` (audit G1).

    Older snapshots carry ``cast_visible`` records with no ``frame_role`` key;
    validating them would silently coerce every cast member to the
    authored-BACKGROUND default. Where the parser's own inference is
    unambiguous — a frame with exactly one cast appearance — restore SUBJECT
    instead, mirroring ``parser/core.extract_frame_markers``. Records that
    already carry a ``frame_role`` (including explicit "background") are left
    untouched, as are multi-cast frames where the role genuinely cannot be
    recovered.
    """
    if not isinstance(data, dict):
        return data
    frames = data.get("frames")
    if not isinstance(frames, dict):
        return data
    for frame in frames.values():
        if not isinstance(frame, dict):
            continue
        records = frame.get("cast_visible")
        if not isinstance(records, list):
            continue
        dict_records = [item for item in records if isinstance(item, dict)]
        if len(dict_records) == 1 and "frame_role" not in dict_records[0]:
            dict_records[0]["frame_role"] = "subject"
    return data


def normalize_graph_schema_version(data: Any) -> Any:
    """Ensure graph_schema_version is present; missing ⇒ ontology v1."""
    if not isinstance(data, dict):
        return data
    migrated = dict(data)
    raw = migrated.get("graph_schema_version", None)
    if raw is None or raw == "":
        migrated["graph_schema_version"] = 1
    else:
        try:
            migrated["graph_schema_version"] = int(raw)
        except (TypeError, ValueError):
            migrated["graph_schema_version"] = 1
    return migrated


def migrate_legacy_scenes_to_beats(data: Any, beat_model_cls: Any) -> Any:
    if not isinstance(data, dict):
        return data
    migrated = dict(data)
    try:
        ontology_version = int(migrated.get("graph_schema_version") or 1)
    except (TypeError, ValueError):
        ontology_version = 1

    # Ontology v2: `scenes` / `scene_nodes` is a first-class SceneNode registry.
    # Do not fold it into beats. Accept either JSON key and normalize to scene_nodes.
    if ontology_version >= 2:
        scenes_payload = migrated.get("scene_nodes")
        if not scenes_payload:
            scenes_payload = migrated.get("scenes")
        if scenes_payload:
            migrated["scene_nodes"] = scenes_payload
        # Drop the dual-read alias key so it does not collide with the v1 property path.
        if "scenes" in migrated and migrated.get("scene_nodes") is not None:
            migrated.pop("scenes", None)
        scene_order = migrated.get("scene_order")
        if scene_order and not migrated.get("scene_order_ids"):
            migrated["scene_order_ids"] = list(scene_order)
        # Do not pop scene_order into beat_order on v2.
        return migrated

    scenes = migrated.pop("scenes", None)
    if scenes and not migrated.get("beats"):
        migrated["beats"] = {
            beat_id: beat.model_dump(mode="json")
            for beat_id, beat in _coerce_beat_registry(scenes, beat_model_cls).items()
        }
    scene_order = migrated.pop("scene_order", None)
    if scene_order and not migrated.get("beat_order"):
        migrated["beat_order"] = list(scene_order)
    seeded = migrated.get("seeded_domains")
    if isinstance(seeded, dict) and "scenes" in seeded and "beats" not in seeded:
        seeded["beats"] = seeded["scenes"]
    return migrated


def migrate_legacy_frame_sidecars(data: Any) -> Any:
    """Fold legacy per-entity frame state payloads into FrameNode records."""
    if not isinstance(data, dict):
        return data
    frames = data.get("frames")
    if not isinstance(frames, dict):
        return data

    for state in _legacy_state_items(data.get("cast_frame_states")):
        frame_id = str(state.get("frame_id") or "").strip()
        frame = _ensure_frame_payload(frames, frame_id)
        if frame is not None:
            _upsert_frame_cast_payload(frame, state)
    for state in _legacy_state_items(data.get("prop_frame_states")):
        frame_id = str(state.get("frame_id") or "").strip()
        frame = _ensure_frame_payload(frames, frame_id)
        if frame is not None:
            _upsert_frame_prop_payload(frame, state)
    for state in _legacy_state_items(data.get("location_frame_states")):
        frame_id = str(state.get("frame_id") or "").strip()
        frame = _ensure_frame_payload(frames, frame_id)
        if frame is not None:
            _apply_frame_location_payload(frame, state)

    data.pop("cast_frame_states", None)
    data.pop("prop_frame_states", None)
    data.pop("location_frame_states", None)
    seeded = data.get("seeded_domains")
    if isinstance(seeded, dict):
        seeded.pop("cast_frame_states", None)
        seeded.pop("prop_frame_states", None)
        seeded.pop("location_frame_states", None)
    return data
