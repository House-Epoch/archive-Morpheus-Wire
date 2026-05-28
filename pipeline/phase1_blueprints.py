"""Stage 1 frame blueprint normalization and validation helpers."""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any

from core.morpheuswire_contracts import minimum_scene_count_for_frame_budget
from pipeline import project_runtime_config as _project_runtime_config
from pipeline.cast_identity_quality import is_aggregate_cast_identifier as _cast_is_aggregate_cast_identifier
from pipeline.llm.xai_client import SyncXAIClient, build_prompt_cache_key, resolve_model_alias

PHASE_1_HEALER_MODEL = resolve_model_alias(
    os.getenv("MORPHEUSWIRE_STAGE1_HEALER_MODEL", "grok-latest"),
    task_hint="phase1_graph_healer",
)
_CAST_ID_META_TOKENS = {"cast_id", "cast_ids", "cast_states"}
_PHASE1_STRUCTURED_CAST_REFERENCE_FIELDS = {
    "cast",
    "cast_ids",
    "cast_states",
    "primary_cast",
    "primary_cast_id",
    "primary_cast_ids",
    "speaker",
    "speaker_id",
}


def _phase_1_min_scene_count(project_dir: Path) -> int:
    config = _project_runtime_config.read_onboarding_config(project_dir)
    return minimum_scene_count_for_frame_budget(config.get("frameBudget"))


def _phase_1_scene_map_count(project_dir: Path) -> int:
    scene_map_path = project_dir / "source_files" / "scene_map.json"
    if not scene_map_path.exists():
        return 0
    try:
        payload = json.loads(scene_map_path.read_text(encoding="utf-8"))
    except Exception:
        return 0
    scenes = payload.get("scenes") if isinstance(payload, dict) else None
    return len(scenes) if isinstance(scenes, list) else 0


def _phase_1_skeleton_issues(project_dir: Path) -> list[str]:
    skeleton_path = project_dir / "creative_output" / "outline_skeleton.md"
    if not skeleton_path.exists() or skeleton_path.stat().st_size == 0:
        return ["outline_skeleton.md missing"]

    text = skeleton_path.read_text(encoding="utf-8", errors="replace")
    issues: list[str] = []
    total_frame_count = len(re.findall(r"^///FRAME:\s*", text, re.MULTILINE))
    if total_frame_count == 0:
        issues.append(
            "outline_skeleton.md has 0 ///FRAME tags; Stage 1 must emit parser frame blueprints"
        )
    expected_frame_budget = _project_runtime_config.project_frame_budget(project_dir)
    if expected_frame_budget is not None and total_frame_count != expected_frame_budget:
        issues.append(
            f"outline_skeleton.md has {total_frame_count} ///FRAME tags; expected exactly "
            f"{expected_frame_budget} from frameBudget"
        )

    scene_count = len(re.findall(r"^///(?:BEAT|SCENE):\s*", text, re.MULTILINE))
    min_scene_count = _phase_1_min_scene_count(project_dir)
    if scene_count < min_scene_count:
        issues.append(
            f"only {scene_count} explicit ///BEAT/SCENE tags found; expected at least {min_scene_count}"
        )
    scene_map_count = _phase_1_scene_map_count(project_dir)
    if scene_map_count and scene_count < scene_map_count:
        issues.append(
            f"only {scene_count} explicit ///BEAT/SCENE tags found; expected {scene_map_count} "
            "from source_files/scene_map.json"
        )
    scene_tag_matches = list(re.finditer(r"^///(?:BEAT|SCENE):\s*(.*)$", text, re.MULTILINE))
    scenes_without_frames: list[str] = []
    for index, match in enumerate(scene_tag_matches):
        block_end = scene_tag_matches[index + 1].start() if index + 1 < len(scene_tag_matches) else len(text)
        scene_block = text[match.end():block_end]
        fields = _merge_phase1_tag_fields(match.group(1), scene_block)
        scene_id = fields.get("id") or f"scene_{index + 1:02d}"
        if not re.search(r"^///FRAME:\s*", scene_block, re.MULTILINE):
            scenes_without_frames.append(scene_id)
    if scenes_without_frames:
        issues.append(
            "scene section(s) missing explicit ///FRAME blueprint tags: "
            + ", ".join(scenes_without_frames[:8])
            + ("..." if len(scenes_without_frames) > 8 else "")
        )

    placeholder_patterns = (
        r"\(Additional [^)]+ would follow",
        r"Additional .* follow",
        r"Continuing for all",
        r"Repeat full block",
        r"remaining \d+ scenes? follow",
        r"follow similar detailed format",
        r"same pattern for brevity",
        r"due to length",
        r"scenes? \d+(?:-\d+)? .* cover",
        r"continuing with full scenes",
        r"remaining chronology",
        r"actual file",
        r"note on remaining scenes",
        r"removed per override",
    )
    for pattern in placeholder_patterns:
        if re.search(pattern, text, re.IGNORECASE):
            issues.append(f"skeleton contains placeholder/summary text matching: {pattern}")

    referenced_scene_numbers = [
        int(match)
        for match in re.findall(r"\bscene[_ ]0*(\d+)\b", text, re.IGNORECASE)
    ]
    if scene_count and referenced_scene_numbers:
        max_referenced_scene = max(referenced_scene_numbers)
        if max_referenced_scene > scene_count:
            issues.append(
                f"skeleton references scene_{max_referenced_scene:02d} but only defines "
                f"{scene_count} explicit ///BEAT/SCENE blocks"
            )

    if "## B. Character Roster" not in text:
        issues.append("missing character roster section")
    if "## C. Location Roster" not in text:
        issues.append("missing location roster section")
    if "## D. Prop Roster" not in text:
        issues.append("missing prop roster section")

    declared_cast_ids = {
        cast_id
        for cast_id in _phase1_ids_for_tag(text, "CAST")
        if cast_id not in _CAST_ID_META_TOKENS
    }
    reference_scope_fields: list[dict[str, str]] = []
    for line in text.splitlines():
        stripped = line.strip()
        if (
            stripped.startswith("///BEAT:")
            or stripped.startswith("///SCENE:")
            or stripped.startswith("///BEAT_STAGING:")
            or stripped.startswith("///SCENE_STAGING:")
            or stripped.startswith("///FRAME:")
        ):
            reference_scope_fields.append(_parse_pipe_tag_fields(stripped.split(":", 1)[1]))
        elif stripped.startswith("| start:") or stripped.startswith("| mid:") or stripped.startswith("| end:"):
            reference_scope_fields.append(_parse_pipe_tag_fields(stripped))
    referenced_cast_ids: set[str] = set()
    for fields in reference_scope_fields:
        referenced_cast_ids.update(_phase1_structured_cast_references_from_fields(fields))
    aggregate_cast_ids = sorted(
        cid for cid in declared_cast_ids.union(referenced_cast_ids)
        if _cast_is_aggregate_cast_identifier(cid)
    )
    if aggregate_cast_ids:
        issues.append(
            "aggregate/plural cast id(s) detected; split into individual personas or move to background: "
            + ", ".join(aggregate_cast_ids[:8])
            + ("..." if len(aggregate_cast_ids) > 8 else "")
        )
    missing_cast_ids = sorted(
        cid for cid in referenced_cast_ids - declared_cast_ids
        if not _cast_is_aggregate_cast_identifier(cid)
    )
    if missing_cast_ids:
        issues.append(
            "scene/staging references missing individual ///CAST declaration(s): "
            + ", ".join(missing_cast_ids[:8])
            + ("..." if len(missing_cast_ids) > 8 else "")
        )

    issues.extend(_phase1_frame_blueprint_issues(text))

    return issues


_PHASE1_FRAME_REQUIRED_FIELDS = (
    "screen_position",
    "looking_at",
    "facing_towards",
    "eye_direction",
    "frame_role",
    "posture",
    "emotion",
    "emotion_intensity",
    "action",
    "movement",
    "acting_cue",
    "voice_quality",
)
_PHASE1_FRAME_LEVEL_REQUIRED_FIELDS = (
    "background_sound",
    "background_action",
    "ambient_motion",
)
_PHASE1_FRAME_ROLE_VALUES = {"subject", "object", "background", "partial", "referenced"}
_PHASE1_POSTURE_VALUES = {
    "standing",
    "sitting",
    "crouching",
    "kneeling",
    "lying",
    "walking",
    "running",
    "leaning",
    "hunched",
    "falling",
    "striking",
    "lunging",
}
_PHASE1_SCREEN_POSITION_VALUES = {
    "frame_left_third",
    "frame_left_quarter",
    "frame_center",
    "frame_right_quarter",
    "frame_right_third",
}
_PHASE1_FACING_VALUES = {
    "forward",
    "backward",
    "profile_left",
    "profile_right",
    "three_quarter_left",
    "three_quarter_right",
}
_PHASE1_EYE_DIRECTION_VALUES = {
    "forward",
    "at_camera",
    "closed",
    "glancing_left",
    "glancing_right",
    "glancing_up",
    "glancing_down",
    "at_target",
}
_PHASE1_FRAME_ORDER = (
    "scene",
    "local_frame",
    "camera",
    "shot_type_tag",
    "location",
    "cast",
    "props",
    "screen_position",
    "looking_at",
    "facing_towards",
    "eye_direction",
    "frame_role",
    "posture",
    "emotion",
    "emotion_intensity",
    "action",
    "movement",
    "acting_cue",
    "voice_quality",
    "background_sound",
    "background_action",
    "ambient_motion",
    "has_dialogue",
    "dialogue",
    "description",
)
_PHASE1_FRAME_LEVEL_DEFAULTS = {
    "background_sound": "steady location room tone",
    "background_action": "ambient continuity",
    "ambient_motion": "subtle atmospheric movement",
}


def _phase1_frame_cast_ids(fields: dict[str, str]) -> list[str]:
    cast_ids: list[str] = []
    for raw_item in str(fields.get("cast") or "").split(","):
        cast_id = raw_item.strip().split(":", 1)[0].strip()
        if cast_id and cast_id.startswith("cast_") and cast_id not in cast_ids:
            cast_ids.append(cast_id)
    return cast_ids


def _parse_phase1_assignment_map(raw: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for segment in str(raw or "").split(","):
        if "=" not in segment:
            continue
        key, value = segment.split("=", 1)
        key = key.strip()
        value = value.strip()
        if key:
            values[key] = value
    return values


def _phase1_cast_ids_from_csv(raw: str) -> set[str]:
    ids: set[str] = set()
    for segment in str(raw or "").split(","):
        token = segment.strip()
        if not token:
            continue
        token = token.split("=", 1)[0].strip()
        token = token.split(":", 1)[0].strip()
        if re.fullmatch(r"cast_[A-Za-z0-9_]+", token) and token not in _CAST_ID_META_TOKENS:
            ids.add(token)
    return ids


def _phase1_structured_cast_references_from_fields(fields: dict[str, str]) -> set[str]:
    ids: set[str] = set()
    for field in _PHASE1_STRUCTURED_CAST_REFERENCE_FIELDS:
        ids.update(_phase1_cast_ids_from_csv(fields.get(field, "")))

    for field in _PHASE1_FRAME_REQUIRED_FIELDS:
        assignments = _parse_phase1_assignment_map(fields.get(field, ""))
        for cast_id, value in assignments.items():
            if re.fullmatch(r"cast_[A-Za-z0-9_]+", cast_id) and cast_id not in _CAST_ID_META_TOKENS:
                ids.add(cast_id)
            # Free-text values in action/movement/acting notes may mention or
            # truncate cast ids. Only target-bearing fields may introduce a
            # referenced cast id from the value side.
            if field == "looking_at":
                target = value.strip().split(":", 1)[0].strip()
                if re.fullmatch(r"cast_[A-Za-z0-9_]+", target) and target not in _CAST_ID_META_TOKENS:
                    ids.add(target)
    return ids


def _phase1_assignment_string(values: dict[str, str], ordered_ids: list[str]) -> str:
    ordered_keys = [key for key in ordered_ids if key in values]
    ordered_keys.extend(key for key in values if key not in ordered_keys)
    return ",".join(f"{key}={_phase1_tag_value(values[key])}" for key in ordered_keys)


def _phase1_token(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(value or "").strip().lower()).strip("_")


def _phase1_normalize_screen_position(value: Any, fallback_index: int = 0) -> str:
    raw = _phase1_token(value)
    aliases = {
        "frame_left": "frame_left_third",
        "left": "frame_left_third",
        "left_third": "frame_left_third",
        "frame_right": "frame_right_third",
        "right": "frame_right_third",
        "right_third": "frame_right_third",
        "center": "frame_center",
        "centre": "frame_center",
        "middle": "frame_center",
    }
    candidate = aliases.get(raw, raw)
    if candidate in _PHASE1_SCREEN_POSITION_VALUES:
        return candidate
    return _PHASE1_SCREEN_POSITIONS[fallback_index % len(_PHASE1_SCREEN_POSITIONS)]


def _phase1_normalize_facing(value: Any, fallback_index: int = 0) -> str:
    raw = _phase1_token(value)
    aliases = {
        "toward_camera": "forward",
        "towards_camera": "forward",
        "to_camera": "forward",
        "at_camera": "forward",
        "camera": "forward",
        "front": "forward",
        "away": "backward",
        "away_from_camera": "backward",
        "back": "backward",
        "left_profile": "profile_left",
        "right_profile": "profile_right",
        "three_quarter_left_profile": "three_quarter_left",
        "three_quarter_right_profile": "three_quarter_right",
    }
    candidate = aliases.get(raw, raw)
    if candidate in _PHASE1_FACING_VALUES:
        return candidate
    if "profile" in raw and "left" in raw:
        return "profile_left"
    if "profile" in raw and "right" in raw:
        return "profile_right"
    if "quarter" in raw and "left" in raw:
        return "three_quarter_left"
    if "quarter" in raw and "right" in raw:
        return "three_quarter_right"
    return _PHASE1_FACING_LADDER[fallback_index % len(_PHASE1_FACING_LADDER)]


def _phase1_normalize_eye_direction(value: Any, fallback_index: int = 0) -> str:
    raw = _phase1_token(value)
    aliases = {
        "up": "glancing_up",
        "upward": "glancing_up",
        "looking_up": "glancing_up",
        "down": "glancing_down",
        "downward": "glancing_down",
        "looking_down": "glancing_down",
        "left": "glancing_left",
        "looking_left": "glancing_left",
        "right": "glancing_right",
        "looking_right": "glancing_right",
        "camera": "at_camera",
        "to_camera": "at_camera",
        "target": "at_target",
        "toward_target": "at_target",
    }
    candidate = aliases.get(raw, raw)
    if candidate in _PHASE1_EYE_DIRECTION_VALUES:
        return candidate
    return "forward" if fallback_index % 2 == 0 else "at_target"


def _phase1_normalize_frame_role(value: Any) -> str:
    raw = _phase1_token(value)
    aliases = {
        "primary": "subject",
        "main": "subject",
        "lead": "subject",
        "secondary": "object",
        "listener": "object",
        "bg": "background",
        "ambient": "background",
        "mentioned": "referenced",
        "offscreen": "referenced",
        "off_screen": "referenced",
    }
    candidate = aliases.get(raw, raw)
    return candidate if candidate in _PHASE1_FRAME_ROLE_VALUES else "subject"


def _phase1_normalize_posture(value: Any, fallback: str = "standing") -> str:
    raw = _phase1_token(value)
    aliases = {
        "stand": "standing",
        "stands": "standing",
        "standing_still": "standing",
        "standing_at_door": "standing",
        "standing_barefoot": "standing",
        "seated": "sitting",
        "sit": "sitting",
        "sits": "sitting",
        "sitting_stunned": "sitting",
        "bowed": "hunched",
        "bowing": "hunched",
        "bent": "hunched",
        "standing_leaning": "leaning",
        "leans": "leaning",
        "lean": "leaning",
    }
    candidate = aliases.get(raw, raw)
    if candidate in _PHASE1_POSTURE_VALUES:
        return candidate
    for token in (
        "running",
        "walking",
        "kneeling",
        "crouching",
        "lying",
        "falling",
        "striking",
        "lunging",
        "sitting",
        "leaning",
        "hunched",
        "standing",
    ):
        if token in raw:
            return token
    return fallback if fallback in _PHASE1_POSTURE_VALUES else "standing"


def _phase1_normalize_frame_map(
    field: str,
    raw: str,
    cast_ids: list[str],
    defaults: dict[str, str],
) -> str:
    existing = _parse_phase1_assignment_map(raw)
    default_values = _parse_phase1_assignment_map(defaults.get(field, ""))
    normalized: dict[str, str] = {}
    for index, cast_id in enumerate(cast_ids):
        value = existing.get(cast_id) or default_values.get(cast_id) or ""
        fallback = default_values.get(cast_id, "")
        if field == "screen_position":
            value = _phase1_normalize_screen_position(value, index)
        elif field == "facing_towards":
            value = _phase1_normalize_facing(value, index)
        elif field == "eye_direction":
            value = _phase1_normalize_eye_direction(value, index)
        elif field == "frame_role":
            value = _phase1_normalize_frame_role(value)
        elif field == "posture":
            value = _phase1_normalize_posture(value, fallback)
        else:
            value = _phase1_tag_value(value or fallback)
        normalized[cast_id] = value
    return _phase1_assignment_string(normalized, cast_ids)


def _phase1_parse_frame_body(body: str) -> tuple[dict[str, str], list[str]]:
    fields: dict[str, str] = {}
    order: list[str] = []
    for segment in (body.split(" | ") if " | " in body else body.split("|")):
        segment = segment.strip()
        match = re.match(r"([\w\-]+)\s*=\s*(.*)$", segment)
        if not match:
            continue
        key = match.group(1).strip()
        fields[key] = match.group(2).strip()
        if key not in order:
            order.append(key)
    return fields, order


def _phase1_normalize_frame_body(body: str, ordinal: int) -> tuple[str, bool]:
    fields, order = _phase1_parse_frame_body(body)
    cast_ids = _phase1_frame_cast_ids(fields)
    local_frame = _safe_int(fields.get("local_frame"), ordinal) or ordinal
    has_dialogue = str(fields.get("has_dialogue") or "").strip().lower() == "true"
    description = fields.get("description") or fields.get("dialogue") or ""
    screen_map, looking_map, facing_map, eye_map = _phase1_frame_cast_maps(
        cast_ids,
        local_frame,
        has_dialogue=has_dialogue,
    )
    state_defaults = _phase1_frame_cast_state_maps(
        cast_ids,
        local_frame,
        has_dialogue=has_dialogue,
        description=description,
    )
    defaults = {
        "screen_position": screen_map,
        "looking_at": looking_map,
        "facing_towards": facing_map,
        "eye_direction": eye_map,
        **state_defaults,
    }

    next_fields = dict(fields)
    for field in _PHASE1_FRAME_REQUIRED_FIELDS:
        next_fields[field] = _phase1_normalize_frame_map(
            field,
            next_fields.get(field, ""),
            cast_ids,
            defaults,
        )
    for field, fallback in _PHASE1_FRAME_LEVEL_DEFAULTS.items():
        next_fields[field] = _phase1_tag_value(next_fields.get(field) or fallback)
    if "has_dialogue" not in next_fields:
        next_fields["has_dialogue"] = "false"
    if "dialogue" not in next_fields:
        next_fields["dialogue"] = "none"

    key_order = [key for key in _PHASE1_FRAME_ORDER if key in next_fields]
    key_order.extend(key for key in order if key not in key_order and key in next_fields)
    key_order.extend(key for key in next_fields if key not in key_order)
    normalized = " | ".join(f"{key}={next_fields[key]}" for key in key_order)
    return normalized, normalized != body.strip()


def _sync_phase1_frame_count_state(project_dir: Path, frame_count: int) -> None:
    state_path = project_dir / "logs" / "creative_coordinator" / "state.json"
    if not state_path.exists():
        return
    try:
        data = json.loads(state_path.read_text(encoding="utf-8"))
    except Exception:
        return
    if not isinstance(data, dict):
        return
    if data.get("frameCountEstimate") == frame_count and data.get("actualFrameCount") == frame_count:
        return
    data["frameCountEstimate"] = frame_count
    data["actualFrameCount"] = frame_count
    data["frameCountSource"] = "outline_skeleton_frame_tags"
    state_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _phase1_normalize_frame_blueprints(project_dir: Path) -> dict[str, Any]:
    skeleton_path = project_dir / "creative_output" / "outline_skeleton.md"
    if not skeleton_path.exists():
        return {"applied": False, "reason": "missing_skeleton", "frame_count": 0}

    text = skeleton_path.read_text(encoding="utf-8", errors="replace")
    changed = 0
    frame_count = 0
    next_lines: list[str] = []
    for line in text.splitlines():
        match = re.match(r"^(///FRAME:\s*)(.*)$", line)
        if not match:
            next_lines.append(line)
            continue
        frame_count += 1
        normalized_body, did_change = _phase1_normalize_frame_body(match.group(2), frame_count)
        if did_change:
            changed += 1
        next_lines.append(f"{match.group(1)}{normalized_body}")

    _sync_phase1_frame_count_state(project_dir, frame_count)
    if not changed:
        return {"applied": False, "reason": "not_needed", "frame_count": frame_count}

    trailing_newline = "\n" if text.endswith("\n") else ""
    skeleton_path.write_text("\n".join(next_lines) + trailing_newline, encoding="utf-8")
    return {"applied": True, "changed_frames": changed, "frame_count": frame_count}


def _phase1_frame_issue_targets(issues: list[str]) -> dict[tuple[str, int], set[str]]:
    targets: dict[tuple[str, int], set[str]] = {}
    for issue in issues:
        match = re.match(
            r"^(scene_[A-Za-z0-9_]+) frame (\d+) "
            r"(?:(?:missing required ///FRAME field)|(?:field)|(?:invalid)) "
            r"([A-Za-z0-9_]+)",
            issue,
        )
        if not match:
            continue
        scene_id = match.group(1)
        local_frame = _safe_int(match.group(2), 0)
        field = match.group(3)
        if not scene_id or local_frame <= 0:
            continue
        targets.setdefault((scene_id, local_frame), set()).add(field)
    return targets


def _phase1_frame_lines_for_targets(text: str, targets: dict[tuple[str, int], set[str]]) -> list[str]:
    lines: list[str] = []
    for line in text.splitlines():
        if not line.startswith("///FRAME:"):
            continue
        fields = _parse_pipe_tag_fields(line.removeprefix("///FRAME:").strip())
        scene_id = fields.get("scene") or ""
        local_frame = _safe_int(fields.get("local_frame"), 0)
        if (scene_id, local_frame) in targets:
            lines.append(line)
    return lines


def _phase1_parse_healer_json(raw: str) -> dict[str, Any]:
    text = (raw or "").strip()
    fence_match = re.match(r"^\s*```(?:json|JSON)?\s*(.*?)\s*```\s*$", text, re.DOTALL)
    if fence_match:
        text = fence_match.group(1).strip()
    try:
        payload = json.loads(text)
        return payload if isinstance(payload, dict) else {}
    except json.JSONDecodeError:
        decoder = json.JSONDecoder()
        for index, char in enumerate(text):
            if char != "{":
                continue
            try:
                payload, _end = decoder.raw_decode(text, index)
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict):
                return payload
    return {}


def _phase1_rebuild_frame_line(fields: dict[str, str], order: list[str]) -> str:
    key_order = [key for key in _PHASE1_FRAME_ORDER if key in fields]
    key_order.extend(key for key in order if key not in key_order and key in fields)
    key_order.extend(key for key in fields if key not in key_order)
    return "///FRAME: " + " | ".join(f"{key}={fields[key]}" for key in key_order)


def _phase1_apply_healer_payload(
    project_dir: Path,
    payload: dict[str, Any],
    issues: list[str],
) -> dict[str, Any]:
    skeleton_path = project_dir / "creative_output" / "outline_skeleton.md"
    if not skeleton_path.exists():
        return {"applied": False, "reason": "missing_skeleton", "patches_applied": 0}

    targets = _phase1_frame_issue_targets(issues)
    if not targets:
        return {"applied": False, "reason": "no_frame_field_targets", "patches_applied": 0}

    raw_patches = payload.get("patches") if isinstance(payload, dict) else None
    if not isinstance(raw_patches, list):
        return {"applied": False, "reason": "missing_patches", "patches_applied": 0}

    patch_fields_by_key: dict[tuple[str, int], dict[str, str]] = {}
    for patch in raw_patches:
        if not isinstance(patch, dict):
            continue
        scene_id = str(patch.get("scene") or patch.get("scene_id") or "").strip()
        local_frame = _safe_int(patch.get("local_frame"), 0)
        key = (scene_id, local_frame)
        if key not in targets:
            continue
        fields = patch.get("fields") or {}
        if not isinstance(fields, dict):
            continue
        allowed = targets[key]
        for field, value in fields.items():
            field_name = str(field or "").strip()
            if field_name not in allowed:
                continue
            if (
                field_name not in _PHASE1_FRAME_REQUIRED_FIELDS
                and field_name not in _PHASE1_FRAME_LEVEL_REQUIRED_FIELDS
            ):
                continue
            field_value = _phase1_tag_value(str(value or ""))
            if not field_value:
                continue
            patch_fields_by_key.setdefault(key, {})[field_name] = field_value

    if not patch_fields_by_key:
        return {"applied": False, "reason": "no_allowed_patch_fields", "patches_applied": 0}

    text = skeleton_path.read_text(encoding="utf-8", errors="replace")
    changed = 0
    next_lines: list[str] = []
    for line in text.splitlines():
        if not line.startswith("///FRAME:"):
            next_lines.append(line)
            continue
        body = line.removeprefix("///FRAME:").strip()
        fields, order = _phase1_parse_frame_body(body)
        key = (fields.get("scene") or "", _safe_int(fields.get("local_frame"), 0))
        patch_fields = patch_fields_by_key.get(key)
        if not patch_fields:
            next_lines.append(line)
            continue
        fields.update(patch_fields)
        next_line = _phase1_rebuild_frame_line(fields, order)
        next_lines.append(next_line)
        if next_line != line:
            changed += 1

    if not changed:
        return {"applied": False, "reason": "no_line_changes", "patches_applied": 0}

    trailing_newline = "\n" if text.endswith("\n") else ""
    skeleton_path.write_text("\n".join(next_lines) + trailing_newline, encoding="utf-8")
    return {
        "applied": True,
        "patches_applied": changed,
        "targeted_frames": len(patch_fields_by_key),
    }


def _phase1_run_frame_state_healer(project_dir: Path, issues: list[str]) -> dict[str, Any]:
    skeleton_path = project_dir / "creative_output" / "outline_skeleton.md"
    if not skeleton_path.exists():
        return {"applied": False, "reason": "missing_skeleton"}

    targets = _phase1_frame_issue_targets(issues)
    if not targets:
        return {"applied": False, "reason": "no_frame_field_targets"}

    text = skeleton_path.read_text(encoding="utf-8", errors="replace")
    frame_lines = _phase1_frame_lines_for_targets(text, targets)
    if not frame_lines:
        return {"applied": False, "reason": "target_frame_lines_not_found"}

    system_prompt = (
        "You are the Stage 1 Graph Healer for MorpheusWire. "
        "You only correct reported, flagged, null, or missing frame-state data. "
        "Do not rewrite story content, add scenes, remove frames, change frame counts, "
        "rename cast/location/prop ids, or alter dialogue/description unless explicitly flagged. "
        "Return JSON only."
    )
    prompt = (
        "Patch only the reported Stage 1 ///FRAME field failures below.\n\n"
        "Allowed output schema:\n"
        "{ \"patches\": [ { \"scene\": \"scene_01\", \"local_frame\": 1, "
        "\"fields\": { \"screen_position\": \"cast_id=frame_center\" } } ], "
        "\"notes\": [\"short optional note\"] }\n\n"
        "General graph-healing method:\n"
        "- Treat ///CAST, ///LOCATION, ///PROP, ///BEAT, and neighboring ///FRAME tags as the canonical graph shape.\n"
        "- For missing/null/malformed fields, infer the smallest valid value from same-frame entity ids, "
        "previous/next frame continuity, and the semantic meaning of the field.\n"
        "- Preserve canonical ids exactly. Do not combine multiple personas into one entity.\n"
        "- Preserve dialogue and description unless that exact field is named by the failure report.\n"
        "- For per-cast map fields, every visible cast id in the frame must receive a cast_id=value assignment.\n"
        "- Use controlled vocabularies for enum fields; use concise natural-language tags for freeform action, "
        "movement, acting cue, voice, and background fields.\n\n"
        "Only include fields named by the failure report for that exact scene/local_frame. "
        "Use these controlled vocabularies:\n"
        f"- screen_position: {', '.join(sorted(_PHASE1_SCREEN_POSITION_VALUES))}\n"
        f"- facing_towards: {', '.join(sorted(_PHASE1_FACING_VALUES))}\n"
        f"- eye_direction: {', '.join(sorted(_PHASE1_EYE_DIRECTION_VALUES))}\n"
        f"- frame_role: {', '.join(sorted(_PHASE1_FRAME_ROLE_VALUES))}\n"
        f"- posture: {', '.join(sorted(_PHASE1_POSTURE_VALUES))}\n"
        "For per-cast map fields, preserve every visible cast id and return comma-separated cast_id=value assignments.\n\n"
        "Failure report:\n"
        + "\n".join(f"- {issue}" for issue in issues[:80])
        + "\n\nTarget frame lines:\n"
        + "\n".join(frame_lines[:80])
    )
    cache_key = build_prompt_cache_key(
        "phase1-graph-healer",
        project_dir.resolve().name,
        PHASE_1_HEALER_MODEL,
        hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
    )
    model = resolve_model_alias(PHASE_1_HEALER_MODEL, task_hint="phase1_graph_healer")
    try:
        raw = SyncXAIClient().generate_text(
            prompt=prompt,
            system_prompt=system_prompt,
            model=model,
            task_hint="phase1_graph_healer",
            cache_key=cache_key,
        )
    except Exception as exc:
        return {"applied": False, "reason": f"healer_call_failed:{type(exc).__name__}:{exc}"}

    payload = _phase1_parse_healer_json(raw)
    if not payload:
        return {"applied": False, "reason": "healer_returned_non_json"}

    result = _phase1_apply_healer_payload(project_dir, payload, issues)
    result["model"] = model
    return result


def _phase1_frame_blueprint_issues(text: str) -> list[str]:
    issues: list[str] = []
    for index, match in enumerate(re.finditer(r"^///FRAME:\s*(.*)$", text, re.MULTILINE), start=1):
        fields = _parse_pipe_tag_fields(match.group(1))
        cast_ids = _phase1_frame_cast_ids(fields)
        scene = fields.get("scene") or "unknown_scene"
        local_frame = fields.get("local_frame") or str(index)
        label = f"{scene} frame {local_frame}"

        for field in (*_PHASE1_FRAME_REQUIRED_FIELDS, *_PHASE1_FRAME_LEVEL_REQUIRED_FIELDS):
            if not str(fields.get(field) or "").strip():
                issues.append(f"{label} missing required ///FRAME field {field}")

        for field in _PHASE1_FRAME_REQUIRED_FIELDS:
            assignments = _parse_phase1_assignment_map(fields.get(field, ""))
            missing = [cast_id for cast_id in cast_ids if cast_id not in assignments]
            if missing:
                issues.append(
                    f"{label} field {field} missing cast assignment(s): "
                    + ", ".join(missing[:6])
                    + ("..." if len(missing) > 6 else "")
                )
                continue

            for cast_id in cast_ids:
                value = assignments.get(cast_id, "")
                if field == "screen_position" and value not in _PHASE1_SCREEN_POSITION_VALUES:
                    issues.append(f"{label} invalid screen_position for {cast_id}: {value!r}")
                elif field == "facing_towards" and value not in _PHASE1_FACING_VALUES:
                    issues.append(f"{label} invalid facing_towards for {cast_id}: {value!r}")
                elif field == "eye_direction" and value not in _PHASE1_EYE_DIRECTION_VALUES:
                    issues.append(f"{label} invalid eye_direction for {cast_id}: {value!r}")
                elif field == "frame_role" and value not in _PHASE1_FRAME_ROLE_VALUES:
                    issues.append(f"{label} invalid frame_role for {cast_id}: {value!r}")
                elif field == "posture" and value not in _PHASE1_POSTURE_VALUES:
                    issues.append(f"{label} invalid posture for {cast_id}: {value!r}")
    return issues


def _phase1_valid_scene_map_items(mapped_scenes: list[Any]) -> list[dict[str, Any]]:
    valid_scenes: list[dict[str, Any]] = []
    for raw_scene in mapped_scenes:
        if not isinstance(raw_scene, dict):
            continue
        scene_number = _safe_int(raw_scene.get("scene_number"), 0)
        if scene_number <= 0:
            continue
        valid_scenes.append(raw_scene)
    return valid_scenes


def _phase1_allocated_scene_frame_counts(
    mapped_scenes: list[dict[str, Any]],
    frame_budget: int | None,
) -> list[int]:
    estimates = [
        max(1, _safe_int(raw_scene.get("estimated_frames"), 3) or 3)
        for raw_scene in mapped_scenes
    ]
    if not estimates:
        return []
    if frame_budget is None:
        return estimates

    target = int(frame_budget)
    if target < len(estimates):
        # A single frame per mapped scene is the minimum structural shape.
        # Let the quality gate surface the impossible budget mismatch.
        return [1 for _ in estimates]

    counts = [1 for _ in estimates]
    remaining = target - len(estimates)
    if remaining <= 0:
        return counts

    total_weight = sum(estimates) or len(estimates)
    weighted: list[tuple[int, float]] = []
    assigned = 0
    for index, estimate in enumerate(estimates):
        exact = remaining * (estimate / total_weight)
        extra = int(exact)
        counts[index] += extra
        assigned += extra
        weighted.append((index, exact - extra))

    for index, _fraction in sorted(weighted, key=lambda item: item[1], reverse=True)[: remaining - assigned]:
        counts[index] += 1
    return counts


def _slug_id(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", str(value or "").strip().lower()).strip("_")
    return slug or "unknown"


def _compact_name(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value or "").strip().lower())


def _parse_pipe_tag_fields(body: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for segment in (body.split(" | ") if " | " in body else body.split("|")):
        segment = segment.strip()
        match = re.match(r"([\w\-]+)\s*=\s*(.*)$", segment)
        if match:
            fields[match.group(1).strip()] = match.group(2).strip()
    for key, value in _parse_slash_tag_fields(body).items():
        fields.setdefault(key, value)
    return fields


def _parse_slash_tag_fields(text: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for match in re.finditer(
        r"/:\s*([\w\-]+)\s*(?:=|:)?\s*(.*?)(?=(?:\s*/:\s*[\w\-]+\s*(?:=|:)?|\s*//:\s*[\w\-]+|\Z))",
        text or "",
        re.DOTALL,
    ):
        key = match.group(1).strip()
        value = re.sub(r"\s+", " ", match.group(2)).strip(" ,;\n\t")
        if key and value:
            fields[key] = value
    return fields


def _phase1_block_after_tag(text: str, start_index: int) -> str:
    match = re.search(
        r"^///(?:CAST|LOCATION|LOCATION_DIR|PROP|BEAT|BEAT_STAGING|SCENE|SCENE_STAGING|FRAME|FRAME_CONTRACT|DLG|ADDITION_JUSTIFICATION):",
        text[start_index:],
        flags=re.MULTILINE,
    )
    end_index = start_index + match.start() if match else len(text)
    return text[start_index:end_index]


def _merge_phase1_tag_fields(raw: str, block: str = "") -> dict[str, str]:
    fields = _parse_pipe_tag_fields(raw)
    parent_text = raw + "\n" + re.sub(r"\[\s*//:\s*[\w\-]+.*?\]", "", block or "", flags=re.DOTALL)
    for key, value in _parse_slash_tag_fields(parent_text).items():
        fields.setdefault(key, value)
    return fields


def _phase1_ids_for_tag(text: str, tag_name: str) -> set[str]:
    ids: set[str] = set()
    for match in re.finditer(rf"^///{re.escape(tag_name)}:\s*(.*)$", text, re.MULTILINE):
        fields = _merge_phase1_tag_fields(match.group(1), _phase1_block_after_tag(text, match.end()))
        entity_id = fields.get("id") or fields.get(f"{tag_name.lower()}_id") or ""
        if entity_id:
            ids.add(entity_id)
    return ids


def _synthetic_phase1_cast_tag(cast_id: str, name: str) -> str:
    display = name.strip() or cast_id.removeprefix("cast_").replace("_", " ").title()
    return (
        f"///CAST: id={cast_id} | name={display} | role=supporting | "
        "gender=unspecified | age=adult | build=average | "
        "hair=source-appropriate,source-appropriate,source-appropriate | "
        "eye=source-appropriate | "
        "skin=source-appropriate | clothing=source-appropriate attire | "
        "clothing_style=source-appropriate | clothing_fabric=source-appropriate | "
        "footwear=practical footwear | accessories=none | "
        "personality=source-indicated | "
        f"wardrobe=Source-appropriate attire for {display} inferred from source context | "
        "arc=source-supported presence -> source-supported outcome | state_tags=base"
    )


def _synthetic_phase1_location_tags(location_id: str, name: str) -> list[str]:
    display = name.strip() or location_id.removeprefix("loc_").replace("_", " ").title()
    lowered = display.lower()
    loc_type = "exterior" if any(token in lowered for token in ("forest", "rooftop", "mountain", "street", "arena")) else "interior"
    return [
        (
            f"///LOCATION: id={location_id} | name={display} | type={loc_type} | "
            "atmosphere=source-grounded atmosphere | material_palette=source-grounded materials | "
            "architecture=source-grounded architecture | flora=source-grounded flora | "
            f"description=Source-derived setting for {display}"
        ),
        f"///LOCATION_DIR: id={location_id} | direction=north | description={display} north view | features=source-grounded features | depth=foreground,midground,background",
        f"///LOCATION_DIR: id={location_id} | direction=south | description={display} south view | features=source-grounded features | depth=foreground,midground,background",
        f"///LOCATION_DIR: id={location_id} | direction=east | description={display} east view | features=source-grounded features | depth=foreground,midground,background",
        f"///LOCATION_DIR: id={location_id} | direction=west | description={display} west view | features=source-grounded features | depth=foreground,midground,background",
    ]


def _phase1_scene_mood(arc_position: str) -> tuple[str, str]:
    arc = str(arc_position or "").strip().lower()
    if arc == "opening":
        return "energetic,introducing", "measured"
    if arc == "turn":
        return "tense,revealing", "tense"
    if arc == "falling":
        return "urgent,emotional", "frenetic"
    if arc == "close":
        return "redemptive,alert", "slow-burn"
    return "dramatic,rising", "measured"


def _phase1_scene_int_ext(location_hint: str) -> str:
    lowered = str(location_hint or "").lower()
    if any(token in lowered for token in ("forest", "rooftop", "mountain", "street", "arena")):
        return "EXT"
    if " and " in lowered or "/" in lowered:
        return "INT/EXT"
    return "INT"


def _phase1_props_for_scene(summary: str, prop_ids: set[str]) -> list[str]:
    lowered = str(summary or "").lower()
    props: list[str] = []
    rules = (
        ("poster", "prop_red_ranger_poster"),
        ("dagger", "prop_dagger_message"),
        ("solstice", "prop_solstice_coin"),
        ("coin", "prop_power_coins"),
        ("morph", "prop_power_coins"),
        ("ranger", "prop_power_coins"),
    )
    for token, prop_id in rules:
        if token in lowered and prop_id in prop_ids and prop_id not in props:
            props.append(prop_id)
    return props


def _phase1_tag_value(value: str) -> str:
    return re.sub(r"\s+", " ", str(value or "").replace("|", " ").strip())


def _safe_int(value: Any, fallback: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return fallback


_PHASE1_SCREEN_POSITIONS = (
    "frame_left_third",
    "frame_center",
    "frame_right_third",
    "frame_left_quarter",
    "frame_right_quarter",
)
_PHASE1_FACING_LADDER = (
    "three_quarter_right",
    "forward",
    "three_quarter_left",
    "profile_right",
    "profile_left",
)


def _phase1_frame_cast_maps(
    cast_ids: list[str],
    frame_index: int,
    *,
    has_dialogue: bool = False,
) -> tuple[str, str, str, str]:
    screen_parts: list[str] = []
    looking_parts: list[str] = []
    facing_parts: list[str] = []
    eye_parts: list[str] = []
    for index, cast_id in enumerate(cast_ids):
        position = _PHASE1_SCREEN_POSITIONS[(index + frame_index - 1) % len(_PHASE1_SCREEN_POSITIONS)]
        screen_parts.append(f"{cast_id}={position}")

        if len(cast_ids) > 1 and has_dialogue:
            target = cast_ids[1] if index == 0 else cast_ids[0]
            eye = "at_target"
        elif len(cast_ids) > 1:
            target = cast_ids[(index + 1) % len(cast_ids)]
            eye = "forward"
        else:
            target = "scene"
            eye = "forward"
        looking_parts.append(f"{cast_id}={target}")
        facing_parts.append(f"{cast_id}={_PHASE1_FACING_LADDER[(index + frame_index - 1) % len(_PHASE1_FACING_LADDER)]}")
        eye_parts.append(f"{cast_id}={eye}")

    return (
        ",".join(screen_parts),
        ",".join(looking_parts),
        ",".join(facing_parts),
        ",".join(eye_parts),
    )


def _phase1_frame_cast_state_maps(
    cast_ids: list[str],
    frame_index: int,
    *,
    has_dialogue: bool = False,
    description: str = "",
) -> dict[str, str]:
    field_parts: dict[str, list[str]] = {
        "frame_role": [],
        "posture": [],
        "emotion": [],
        "emotion_intensity": [],
        "action": [],
        "movement": [],
        "acting_cue": [],
        "voice_quality": [],
    }
    action_seed = re.sub(r"[\n\r|,]+", " ", description or "holds continuity position").strip()
    for index, cast_id in enumerate(cast_ids):
        is_primary = index == 0
        role = "subject" if is_primary else ("object" if has_dialogue else "background")
        field_parts["frame_role"].append(f"{cast_id}={role}")
        field_parts["posture"].append(f"{cast_id}=standing")
        field_parts["emotion"].append(f"{cast_id}={'focused' if is_primary else 'attentive'}")
        field_parts["emotion_intensity"].append(f"{cast_id}={'0.6' if is_primary else '0.45'}")
        field_parts["action"].append(f"{cast_id}={(action_seed if is_primary else 'reacts within the frame')[:180]}")
        field_parts["movement"].append(f"{cast_id}={'motivated action beat' if is_primary else 'holds continuity position'}")
        field_parts["acting_cue"].append(
            f"{cast_id}={'play the beat cleanly' if is_primary else 'listen and react'}"
        )
        field_parts["voice_quality"].append(f"{cast_id}={'clear and grounded' if has_dialogue and is_primary else 'silent'}")
    return {key: ",".join(parts) for key, parts in field_parts.items()}


def _phase_1_repair_skeleton_from_scene_map(project_dir: Path) -> dict[str, Any]:
    """Use scene_map.json as a structural backstop for truncated Stage 1 output."""
    skeleton_path = project_dir / "creative_output" / "outline_skeleton.md"
    scene_map_path = project_dir / "source_files" / "scene_map.json"
    if not skeleton_path.exists() or not scene_map_path.exists():
        return {"applied": False, "reason": "missing_inputs"}

    text = skeleton_path.read_text(encoding="utf-8", errors="replace")
    try:
        scene_map = json.loads(scene_map_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"applied": False, "reason": f"scene_map_parse_error:{exc}"}
    mapped_scenes = scene_map.get("scenes") if isinstance(scene_map, dict) else None
    if not isinstance(mapped_scenes, list) or not mapped_scenes:
        return {"applied": False, "reason": "empty_scene_map"}
    valid_mapped_scenes = _phase1_valid_scene_map_items(mapped_scenes)
    if not valid_mapped_scenes:
        return {"applied": False, "reason": "empty_valid_scene_map"}

    scene_count = len(re.findall(r"^///(?:BEAT|SCENE):\s*", text, re.MULTILINE))
    frame_count = len(re.findall(r"^///FRAME:\s*", text, re.MULTILINE))
    frame_budget = _project_runtime_config.project_frame_budget(project_dir)
    scene_tags_for_repair = list(re.finditer(r"^///(?:BEAT|SCENE):\s*(.*)$", text, re.MULTILINE))
    scenes_missing_frames = 0
    for index, match in enumerate(scene_tags_for_repair):
        block_end = scene_tags_for_repair[index + 1].start() if index + 1 < len(scene_tags_for_repair) else len(text)
        if not re.search(r"^///FRAME:\s*", text[match.end():block_end], re.MULTILINE):
            scenes_missing_frames += 1
    needs_repair = scene_count < len(valid_mapped_scenes) or any(
        re.search(pattern, text, re.IGNORECASE)
        for pattern in (
            r"Repeat full block",
            r"same pattern for brevity",
            r"Additional .* follow",
            r"Continuing for all",
        )
    ) or scenes_missing_frames > 0 or (
        frame_budget is not None and frame_count != frame_budget
    )
    if not needs_repair:
        return {"applied": False, "reason": "not_needed"}

    cast_fields_by_id: dict[str, dict[str, str]] = {}
    cast_id_by_name: dict[str, str] = {}
    for match in re.finditer(r"^///CAST:\s*(.*)$", text, re.MULTILINE):
        fields = _merge_phase1_tag_fields(match.group(1), _phase1_block_after_tag(text, match.end()))
        cast_id = fields.get("id") or ""
        if not cast_id:
            continue
        cast_fields_by_id[cast_id] = fields
        name_key = _compact_name(fields.get("name") or cast_id.removeprefix("cast_"))
        if name_key:
            cast_id_by_name[name_key] = cast_id

    location_fields_by_id: dict[str, dict[str, str]] = {}
    location_id_by_name: dict[str, str] = {}
    for match in re.finditer(r"^///LOCATION:\s*(.*)$", text, re.MULTILINE):
        fields = _merge_phase1_tag_fields(match.group(1), _phase1_block_after_tag(text, match.end()))
        location_id = fields.get("id") or ""
        if not location_id:
            continue
        location_fields_by_id[location_id] = fields
        name_key = _compact_name(fields.get("name") or location_id.removeprefix("loc_"))
        if name_key:
            location_id_by_name[name_key] = location_id

    prop_ids = {
        fields.get("id") or ""
        for fields in (
            _merge_phase1_tag_fields(match.group(1), _phase1_block_after_tag(text, match.end()))
            for match in re.finditer(r"^///PROP:\s*(.*)$", text, re.MULTILINE)
        )
    }
    prop_ids.discard("")

    extra_cast_tags: list[str] = []
    extra_location_tags: list[str] = []

    def cast_id_for_name(name: str) -> str:
        key = _compact_name(name)
        if key in cast_id_by_name:
            return cast_id_by_name[key]
        cast_id = "cast_" + _slug_id(name)
        if cast_id not in cast_fields_by_id:
            cast_fields_by_id[cast_id] = {"id": cast_id, "name": name}
            cast_id_by_name[key] = cast_id
            extra_cast_tags.append(_synthetic_phase1_cast_tag(cast_id, name))
        return cast_id

    def location_id_for_hint(hint: str) -> str:
        key = _compact_name(hint)
        if key in location_id_by_name:
            return location_id_by_name[key]
        for name_key, location_id in location_id_by_name.items():
            if name_key and (name_key in key or key in name_key):
                return location_id
        location_id = "loc_" + _slug_id(hint)
        if location_id not in location_fields_by_id:
            location_fields_by_id[location_id] = {"id": location_id, "name": hint}
            location_id_by_name[key] = location_id
            extra_location_tags.extend(_synthetic_phase1_location_tags(location_id, hint))
        return location_id

    scene_blocks: list[str] = ["## E. Per-Beat Construction Specs — ///BEAT, ///BEAT_STAGING, ///DLG Tags"]
    allocated_frame_counts = _phase1_allocated_scene_frame_counts(
        valid_mapped_scenes,
        frame_budget,
    )
    for raw_scene, allocated_frame_count in zip(valid_mapped_scenes, allocated_frame_counts):
        scene_number = _safe_int(raw_scene.get("scene_number"), 0)
        scene_id = f"scene_{scene_number:02d}"
        title = str(raw_scene.get("title") or f"Scene {scene_number}").strip()
        location_hint = str(raw_scene.get("location_hint") or "Source Setting").strip()
        location_id = location_id_for_hint(location_hint)
        cast_ids = [
            cast_id_for_name(str(name).strip())
            for name in (raw_scene.get("cast_hint") or [])
            if str(name).strip()
        ]
        cast_ids = [cid for cid in cast_ids if not _cast_is_aggregate_cast_identifier(cid)]
        if not cast_ids and cast_fields_by_id:
            cast_ids = [next(iter(cast_fields_by_id))]
        summary = str(raw_scene.get("summary") or "").strip()
        props = _phase1_props_for_scene(summary + " " + title, prop_ids)
        mood, pacing = _phase1_scene_mood(str(raw_scene.get("arc_position") or ""))
        time_of_day = str(raw_scene.get("time_of_day_hint") or "indeterminate").strip()
        cast_states = ",".join(f"{cid}:base" for cid in cast_ids)
        cast_csv = ",".join(cast_ids)
        prop_csv = ",".join(props)
        frame_count = max(1, int(allocated_frame_count or 1))
        camera_cycle = ("north", "east", "south", "west", "above", "low")
        scene_blocks.append("")
        scene_blocks.append(
            f"///BEAT: id={scene_id} | title={title} | location={location_id} | "
            f"time_of_day={time_of_day} | int_ext={_phase1_scene_int_ext(location_hint)} | "
            f"cast={cast_csv} | mood={mood} | pacing={pacing} | "
            f"cast_states={cast_states} | props={prop_csv} | provenance=source"
        )
        scene_blocks.append(f"///BEAT_STAGING: id={scene_id} | location={location_id}")
        staging_targets = cast_ids[:4]
        if staging_targets:
            start = " | ".join(
                f"{cid}=frame_{'left' if idx % 3 == 0 else 'center' if idx % 3 == 1 else 'right'},scene,three_quarter_right,forward"
                for idx, cid in enumerate(staging_targets)
            )
            mid = " | ".join(
                f"{cid}=frame_{'right' if idx % 3 == 0 else 'left' if idx % 3 == 1 else 'center'},scene,profile_left,at_target"
                for idx, cid in enumerate(staging_targets)
            )
            end = " | ".join(
                f"{cid}=frame_{'center' if idx % 2 == 0 else 'right'},scene,three_quarter_left,forward"
                for idx, cid in enumerate(staging_targets)
            )
        else:
            start = mid = end = "audience=frame_center,scene,forward,forward"
        scene_blocks.extend([f"| start: {start}", f"| mid: {mid}", f"| end: {end}"])
        source_lines = raw_scene.get("source_lines") or []
        line_span = ""
        if isinstance(source_lines, list) and len(source_lines) >= 2:
            line_span = f" Source lines {source_lines[0]}-{source_lines[1]}."
        dialogue_hints = [
            str(item).strip()
            for item in (raw_scene.get("key_dialogue_hints") or [])
            if str(item).strip()
        ]
        scene_blocks.append("**Summary")
        scene_blocks.append(f"Entry: Source-mapped scene begins at {location_hint}.{line_span}")
        scene_blocks.append(f"Exit: {summary or title}")
        scene_blocks.append("**Beats")
        for frame_index in range(1, frame_count + 1):
            dialogue_hint = ""
            if dialogue_hints and 1 < frame_index <= len(dialogue_hints) + 1:
                dialogue_hint = dialogue_hints[frame_index - 2]
            has_dialogue = bool(dialogue_hint)
            screen_map, looking_map, facing_map, eye_map = _phase1_frame_cast_maps(
                cast_ids,
                frame_index,
                has_dialogue=has_dialogue,
            )
            if frame_count == 1:
                description = summary or title
                shot = "wide"
            elif frame_index == 1:
                description = f"Establish {location_hint} and the separate positions of {', '.join(cast_ids) or 'the scene subjects'}"
                shot = "wide"
            elif frame_index == frame_count:
                description = f"Close on the concrete change: {summary or title}"
                shot = "close_up"
            elif dialogue_hint:
                description = f"Dialogue turn lands while individual blocking remains clear: {dialogue_hint}"
                shot = "medium_two_shot" if len(cast_ids) >= 2 else "medium"
            else:
                description = "Advance the source-mapped action while preserving separate cast positions and continuity"
                shot = "medium_two_shot" if len(cast_ids) >= 2 else "medium"
            cast_state_maps = _phase1_frame_cast_state_maps(
                cast_ids,
                frame_index,
                has_dialogue=has_dialogue,
                description=description,
            )
            scene_blocks.append(
                f"///FRAME: scene={scene_id} | local_frame={frame_index} | "
                f"camera={camera_cycle[(frame_index - 1) % len(camera_cycle)]} | "
                f"shot_type_tag={shot} | location={location_id} | "
                f"cast={cast_csv} | props={prop_csv} | "
                f"screen_position={screen_map} | looking_at={looking_map} | "
                f"facing_towards={facing_map} | eye_direction={eye_map} | "
                f"frame_role={cast_state_maps['frame_role']} | "
                f"posture={cast_state_maps['posture']} | "
                f"emotion={cast_state_maps['emotion']} | "
                f"emotion_intensity={cast_state_maps['emotion_intensity']} | "
                f"action={cast_state_maps['action']} | "
                f"movement={cast_state_maps['movement']} | "
                f"acting_cue={cast_state_maps['acting_cue']} | "
                f"voice_quality={cast_state_maps['voice_quality']} | "
                f"background_sound=steady location room tone | "
                f"background_action=ambient continuity | "
                f"ambient_motion=subtle atmospheric movement | "
                f"has_dialogue={'true' if has_dialogue else 'false'} | "
                f"dialogue={_phase1_tag_value(dialogue_hint) if dialogue_hint else 'none'} | "
                f"description={_phase1_tag_value(description)}"
            )
        if dialogue_hints:
            scene_blocks.append("Dialogue gists:")
            speaker = cast_ids[0] if cast_ids else "unknown"
            for hint in dialogue_hints:
                scene_blocks.append(f"{speaker}: {_phase1_tag_value(hint)}")
        else:
            scene_blocks.append("Dialogue gists: none")
        scene_blocks.append(f"Exit conditions: {summary or title}")
        scene_blocks.append("Continuity carries forward: Preserve source chronology and all individual cast identities into the next scene.")
        scene_blocks.append("Visual requirements: Source-grounded cinematic staging; no grouped cast entities.")

    scene_blocks.extend([
        "",
        "## F. Continuity Chain",
        "Continuity is keyed to source_files/scene_map.json scene order. Cast identities remain individual across all scenes; group/team concepts stay in prose or background action.",
        "",
        "## G. Creative Freedom Enforcement",
        "Deterministic scene-map repair applied after the skeleton writer returned placeholders. No new source beats were invented; missing structural tags were rebuilt from scene_map.json.",
    ])

    split_match = re.search(r"^## E\. Per-(?:Scene|Beat) Construction Specs\b.*$", text, flags=re.MULTILINE)
    prefix = (
        text[:split_match.start()]
        if split_match
        else re.split(r"^///(?:BEAT|SCENE):\s", text, maxsplit=1, flags=re.MULTILINE)[0]
    )
    cleaned_prefix_lines = []
    for line in prefix.splitlines():
        if re.search(r"Additional .* follow|Continuing for all|same pattern for brevity|Repeat full block", line, re.IGNORECASE):
            continue
        cleaned_prefix_lines.append(line)
    prefix = "\n".join(cleaned_prefix_lines).rstrip()

    if extra_cast_tags:
        marker = re.search(r"^## C\. Location Roster\b", prefix, flags=re.MULTILINE)
        insert = "\n\n".join(extra_cast_tags) + "\n\n"
        if marker:
            prefix = prefix[:marker.start()] + insert + prefix[marker.start():]
        else:
            prefix += "\n\n" + insert

    if extra_location_tags:
        marker = re.search(r"^## D\. Prop Roster\b", prefix, flags=re.MULTILINE)
        insert = "\n".join(extra_location_tags) + "\n\n"
        if marker:
            prefix = prefix[:marker.start()] + insert + prefix[marker.start():]
        else:
            prefix += "\n\n" + insert

    repaired_text = prefix + "\n\n" + "\n".join(scene_blocks).strip() + "\n"
    skeleton_path.write_text(repaired_text, encoding="utf-8")
    return {
        "applied": True,
        "scene_count": len(valid_mapped_scenes),
        "frame_count": sum(allocated_frame_counts),
        "added_cast": len(extra_cast_tags),
        "added_locations": len(extra_location_tags),
    }
