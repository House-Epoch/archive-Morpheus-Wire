"""Phase 2 FRAME_CONTRACT healer utilities."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Callable


PHASE2_CONTRACT_CONTROLLED_VALUES = {
    "emotional_arc": {"rising", "falling", "static", "peak", "release"},
    "visual_flow_element": {"establishment", "motion", "dialogue", "reaction", "action", "weight"},
    "dialogue.coverage": {"none", "primary", "reaction", "listener", "under_dialogue"},
}
PHASE2_SCREEN_POSITION_VALUES = {
    "frame_left_third",
    "frame_left_quarter",
    "frame_center",
    "frame_right_quarter",
    "frame_right_third",
    "background",
    "midground",
    "foreground",
    "off_screen",
}
PHASE2_FACING_VALUES = {
    "forward",
    "backward",
    "profile_left",
    "profile_right",
    "three_quarter_left",
    "three_quarter_right",
    "down",
    "up",
}
PHASE2_EYE_DIRECTION_VALUES = {
    "forward",
    "at_camera",
    "closed",
    "glancing_left",
    "glancing_right",
    "glancing_up",
    "glancing_down",
    "at_target",
}
PHASE2_POSTURE_VALUES = {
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
PHASE2_CAST_FRAME_ROLE_VALUES = {"subject", "object", "background", "partial", "referenced"}
PHASE2_PROP_FRAME_ROLE_VALUES = {"active_held", "active_focal", "passive_present", "transferred", "introduced"}

_PHASE2_CAST_FREEFORM_SUFFIXES = {
    "looking_at",
    "emotion",
    "emotion_intensity",
    "action",
    "movement",
    "acting_cue",
    "voice_quality",
    "active_state_tag",
    "clothing_state",
    "clothing_current",
}
_PHASE2_PROP_FREEFORM_SUFFIXES = {"condition", "holder_cast_id"}
_PHASE2_FRAME_FREEFORM_FIELDS = {
    "action_summary",
    "video_optimized_prompt_block",
    "suggested_duration",
    "shot_description",
    "lighting",
    "background_visual_description",
    "sfx_description",
    "atmospheric_sound_description",
}
_PHASE2_HEALER_BLOCKED_FIELDS = {
    "description",
    "dialogue",
    "screenplay_dialogue",
    "frame_text",
    "scene_text",
    "summary",
}
_PHASE2_NON_FRAME_TAG_RE = re.compile(
    r"^///(?:CAST|LOCATION|LOCATION_DIR|PROP|BEAT|BEAT_STAGING|SCENE|SCENE_STAGING|FRAME_CONTRACT|"
    r"CONTRACT|SENSITIVITY|ADDITION_JUSTIFICATION|DLG|DIALOGUE|DIALGOUE):"
)

ScanPhase1State = Callable[[Path], dict[str, Any]]
AssembleCreativeOutput = Callable[[Path, list[int]], Path]


def _safe_int(value: Any, fallback: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return fallback


def drop_removed_pose_issues(issues: list[str]) -> list[str]:
    return [
        issue
        for issue in issues
        if "high_tension_pose_repetition" not in str(issue)
    ]


def normalize_scene_id(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    match = re.search(r"scene_?0*(\d+)", text, flags=re.IGNORECASE)
    if match:
        return f"scene_{int(match.group(1)):02d}"
    if text.isdigit():
        return f"scene_{int(text):02d}"
    return text.lower()


def issue_scene_ids(issues: list[str]) -> set[str]:
    scenes: set[str] = set()
    for issue in issues:
        for match in re.finditer(r"\bscene_?0*(\d+)\b", str(issue), flags=re.IGNORECASE):
            scenes.add(f"scene_{int(match.group(1)):02d}")
    return scenes


def normalize_issue_text(issue: Any) -> str:
    text = str(issue or "")
    return re.sub(
        r"scene_?0*(\d+)",
        lambda match: f"scene_{int(match.group(1)):02d}",
        text,
        flags=re.IGNORECASE,
    )


def high_tension_issue_scene_ids(issues: list[str]) -> set[str]:
    return {
        scene_id
        for scene_id in issue_scene_ids(issues)
        if any(scene_id in normalize_issue_text(issue) and "high_tension_pose_repetition" in str(issue) for issue in issues)
    }


def is_parser_frame_marker(line: str) -> bool:
    stripped = line.strip()
    return stripped.startswith("///") and not _PHASE2_NON_FRAME_TAG_RE.match(stripped)


def contract_blocks_from_text(text: str) -> list[dict[str, Any]]:
    lines = text.splitlines()
    blocks: list[dict[str, Any]] = []
    last_marker = ""
    index = 0
    while index < len(lines):
        line = lines[index]
        if is_parser_frame_marker(line):
            last_marker = line
            index += 1
            continue
        if not line.startswith("///FRAME_CONTRACT:"):
            index += 1
            continue
        scene_match = re.search(r"scene_id\s*=\s*([A-Za-z0-9_-]+)", line)
        local_match = re.search(r"local_frame\s*=\s*(\d+)", line)
        end = index + 1
        while end < len(lines) and not lines[end].startswith("///"):
            end += 1
        values: dict[str, str] = {}
        for payload_line in lines[index + 1:end]:
            match = re.match(r"^\|\s*([^:]+):\s*(.*?)\s*$", payload_line)
            if match:
                values[match.group(1).strip()] = match.group(2).strip()
        scene_id = normalize_scene_id(scene_match.group(1) if scene_match else "")
        blocks.append(
            {
                "scene_id": scene_id,
                "local_frame": int(local_match.group(1)) if local_match else 0,
                "start": index,
                "end": end,
                "header": line,
                "marker": last_marker,
                "text": "\n".join(lines[index:end]),
                "values": values,
            }
        )
        index = end
    return blocks


def clean_contract_value(value: Any) -> str:
    cleaned = re.sub(r"\s+", " ", str(value or "").replace("\n", " ").strip())
    return cleaned[:600]


def allowed_healer_field(field: str, value: Any) -> str | None:
    key = str(field or "").strip()
    if not key or key in _PHASE2_HEALER_BLOCKED_FIELDS:
        return None
    value_text = clean_contract_value(value)
    if not value_text:
        return None

    allowed = PHASE2_CONTRACT_CONTROLLED_VALUES.get(key)
    if allowed is not None:
        return value_text if value_text in allowed else None
    if key in _PHASE2_FRAME_FREEFORM_FIELDS:
        if key == "suggested_duration":
            duration = _safe_int(value_text, 0)
            return str(max(1, min(10, duration))) if duration else None
        return value_text
    if key.startswith("cast."):
        parts = key.split(".")
        if len(parts) < 3:
            return None
        suffix = parts[-1]
        if suffix == "posture":
            return value_text if value_text in PHASE2_POSTURE_VALUES else None
        if suffix == "facing_direction":
            return value_text if value_text in PHASE2_FACING_VALUES else None
        if suffix == "eye_direction":
            return value_text if value_text in PHASE2_EYE_DIRECTION_VALUES else None
        if suffix == "screen_position":
            return value_text if value_text in PHASE2_SCREEN_POSITION_VALUES else None
        if suffix == "frame_role":
            return value_text if value_text in PHASE2_CAST_FRAME_ROLE_VALUES else None
        if suffix in _PHASE2_CAST_FREEFORM_SUFFIXES:
            return value_text
        return None
    if key.startswith("prop."):
        parts = key.split(".")
        if len(parts) < 3:
            return None
        suffix = parts[-1]
        if suffix == "screen_position":
            return value_text if value_text in PHASE2_SCREEN_POSITION_VALUES else None
        if suffix == "frame_role":
            return value_text if value_text in PHASE2_PROP_FRAME_ROLE_VALUES else None
        if suffix in _PHASE2_PROP_FREEFORM_SUFFIXES:
            return value_text
    return None


def filter_healer_patches(
    payload: dict[str, Any],
    issues: list[str],
) -> dict[tuple[str, int], dict[str, str]]:
    issue_scenes = issue_scene_ids(issues)
    raw_patches = payload.get("patches") if isinstance(payload, dict) else None
    if not isinstance(raw_patches, list):
        raw_patches = payload.get("frames") if isinstance(payload, dict) else None
    if not isinstance(raw_patches, list):
        return {}

    patch_fields: dict[tuple[str, int], dict[str, str]] = {}
    for patch in raw_patches:
        if not isinstance(patch, dict):
            continue
        scene_id = normalize_scene_id(patch.get("scene") or patch.get("scene_id"))
        local_frame = _safe_int(patch.get("local_frame") or patch.get("frame") or patch.get("frame_number"), 0)
        if not scene_id or not local_frame:
            continue
        if issue_scenes and scene_id not in issue_scenes:
            continue
        fields = patch.get("fields") or patch.get("contract_fields") or {}
        if not isinstance(fields, dict):
            continue
        for field, value in fields.items():
            field_name = str(field or "").strip()
            allowed_value = allowed_healer_field(field_name, value)
            if allowed_value is None:
                continue
            patch_fields.setdefault((scene_id, local_frame), {})[field_name] = allowed_value
    return patch_fields


def apply_contract_patches_to_text(
    text: str,
    patch_fields: dict[tuple[str, int], dict[str, str]],
) -> tuple[str, int]:
    if not patch_fields or "///FRAME_CONTRACT:" not in text:
        return text, 0

    lines = text.splitlines()
    changed = 0
    index = 0
    while index < len(lines):
        line = lines[index]
        if not line.startswith("///FRAME_CONTRACT:"):
            index += 1
            continue
        scene_match = re.search(r"scene_id\s*=\s*([A-Za-z0-9_-]+)", line)
        local_match = re.search(r"local_frame\s*=\s*(\d+)", line)
        scene_id = normalize_scene_id(scene_match.group(1) if scene_match else "")
        local_frame = int(local_match.group(1)) if local_match else 0
        end = index + 1
        while end < len(lines) and not lines[end].startswith("///"):
            end += 1
        fields = patch_fields.get((scene_id, local_frame))
        if not fields:
            index = end
            continue

        block_lines = list(lines[index:end])
        for field_name, field_value in fields.items():
            field_re = re.compile(rf"^\s*\|\s*{re.escape(field_name)}\s*:")
            replacement = f"| {field_name}: {field_value}"
            replaced = False
            for block_index in range(1, len(block_lines)):
                if field_re.match(block_lines[block_index]):
                    if block_lines[block_index] != replacement:
                        block_lines[block_index] = replacement
                        changed += 1
                    replaced = True
                    break
            if not replaced:
                block_lines.append(replacement)
                changed += 1

        lines[index:end] = block_lines
        index += len(block_lines)

    if not changed:
        return text, 0
    return "\n".join(lines) + ("\n" if text.endswith("\n") else ""), changed


def apply_contract_patches(
    project_dir: Path,
    patch_fields: dict[tuple[str, int], dict[str, str]],
    *,
    scan_phase_1_state: ScanPhase1State | None = None,
    assemble_creative_output_from_drafts: AssembleCreativeOutput | None = None,
) -> dict[str, Any]:
    if not patch_fields:
        return {"applied": False, "reason": "no_allowed_patch_fields", "patches_applied": 0}

    scenes_dir = project_dir / "creative_output" / "scenes"
    creative_output_path = project_dir / "creative_output" / "creative_output.md"
    scenes_with_patches = sorted({scene_id for scene_id, _frame in patch_fields})
    changed_paths: list[str] = []
    total_changes = 0

    for scene_id in scenes_with_patches:
        scene_num = _safe_int(scene_id.split("_")[-1], 0)
        draft_path = scenes_dir / f"scene_{scene_num:02d}_draft.md"
        if not draft_path.exists():
            continue
        original = draft_path.read_text(encoding="utf-8", errors="replace")
        scene_patch_fields = {
            key: fields
            for key, fields in patch_fields.items()
            if key[0] == scene_id
        }
        updated, changed = apply_contract_patches_to_text(original, scene_patch_fields)
        if changed:
            draft_path.write_text(updated, encoding="utf-8")
            changed_paths.append(str(draft_path.relative_to(project_dir)))
            total_changes += changed

    if changed_paths:
        if scan_phase_1_state is not None and assemble_creative_output_from_drafts is not None:
            state = scan_phase_1_state(project_dir)
            scene_numbers = list(state.get("expected_scene_numbers") or [])
            if scene_numbers and not state.get("missing_scene_numbers"):
                output_path = assemble_creative_output_from_drafts(project_dir, scene_numbers)
                changed_paths.append(str(output_path.relative_to(project_dir)))
        return {
            "applied": True,
            "patches_applied": total_changes,
            "files_changed": changed_paths,
        }

    if creative_output_path.exists():
        original = creative_output_path.read_text(encoding="utf-8", errors="replace")
        updated, changed = apply_contract_patches_to_text(original, patch_fields)
        if changed:
            creative_output_path.write_text(updated, encoding="utf-8")
            return {
                "applied": True,
                "patches_applied": changed,
                "files_changed": [str(creative_output_path.relative_to(project_dir))],
            }

    return {"applied": False, "reason": "target_contract_fields_not_found", "patches_applied": 0}


def apply_graph_healer_payload(
    project_dir: Path,
    payload: dict[str, Any],
    issues: list[str],
    *,
    scan_phase_1_state: ScanPhase1State | None = None,
    assemble_creative_output_from_drafts: AssembleCreativeOutput | None = None,
) -> dict[str, Any]:
    patch_fields = filter_healer_patches(payload, issues)
    return apply_contract_patches(
        project_dir,
        patch_fields,
        scan_phase_1_state=scan_phase_1_state,
        assemble_creative_output_from_drafts=assemble_creative_output_from_drafts,
    )


def primary_contract_cast_id(values: dict[str, str]) -> str:
    cast_ids: list[str] = []
    for key in values:
        if not key.startswith("cast."):
            continue
        parts = key.split(".")
        if len(parts) >= 3 and parts[1] not in cast_ids:
            cast_ids.append(parts[1])
    subject_ids = [
        cast_id
        for cast_id in cast_ids
        if (values.get(f"cast.{cast_id}.frame_role") or "subject").strip() == "subject"
    ]
    for cast_id in subject_ids or cast_ids:
        role = (values.get(f"cast.{cast_id}.frame_role") or "subject").strip()
        if role != "referenced":
            return cast_id
    return ""


def next_facing(value: str, seed: int = 0) -> str:
    ladder = ["forward", "three_quarter_left", "profile_left", "three_quarter_right", "profile_right", "backward"]
    raw = str(value or "").strip()
    aliases = {
        "toward_camera": "forward",
        "towards_camera": "forward",
        "at_camera": "forward",
        "away": "backward",
    }
    normalized = aliases.get(raw, raw)
    if normalized not in ladder:
        return ladder[seed % len(ladder)]
    return ladder[(ladder.index(normalized) + 1 + seed) % len(ladder)]


def deterministic_pose_healer(
    project_dir: Path,
    issues: list[str],
    *,
    scan_phase_1_state: ScanPhase1State | None = None,
    assemble_creative_output_from_drafts: AssembleCreativeOutput | None = None,
) -> dict[str, Any]:
    target_scenes = high_tension_issue_scene_ids(issues)
    if not target_scenes:
        return {"applied": False, "reason": "no_high_tension_pose_issue", "patches_applied": 0}

    creative_output_path = project_dir / "creative_output" / "creative_output.md"
    if not creative_output_path.exists():
        return {"applied": False, "reason": "creative_output_missing", "patches_applied": 0}

    text = creative_output_path.read_text(encoding="utf-8", errors="replace")
    blocks = contract_blocks_from_text(text)
    patch_payload: dict[str, Any] = {"patches": []}
    for scene_id in sorted(target_scenes):
        scene_blocks = [block for block in blocks if block["scene_id"] == scene_id]
        if len(scene_blocks) < 2:
            continue
        signatures: dict[str, list[dict[str, Any]]] = {}
        for block in scene_blocks:
            values = block["values"]
            primary = primary_contract_cast_id(values)
            if not primary:
                continue
            posture = values.get(f"cast.{primary}.posture") or "unset_posture"
            facing = values.get(f"cast.{primary}.facing_direction") or "unset_facing"
            signature = (
                "unset_posture|unset_facing"
                if posture == "unset_posture" and facing == "unset_facing"
                else f"{primary}|{posture}|{facing}"
            )
            signatures.setdefault(signature, []).append({**block, "primary_cast_id": primary})
        if not signatures:
            continue
        dominant_signature, repeated_blocks = max(signatures.items(), key=lambda item: len(item[1]))
        if len(repeated_blocks) <= 1:
            continue
        target = repeated_blocks[-1]
        primary = target["primary_cast_id"]
        values = target["values"]
        old_facing = values.get(f"cast.{primary}.facing_direction") or ""
        fields = {
            f"cast.{primary}.facing_direction": next_facing(old_facing, seed=target["local_frame"]),
        }
        patch_payload["patches"].append(
            {
                "scene": scene_id,
                "local_frame": target["local_frame"],
                "fields": fields,
                "reason": f"break repeated primary pose signature {dominant_signature}",
            }
        )

    if not patch_payload["patches"]:
        return {"applied": False, "reason": "no_repeated_pose_patch_candidate", "patches_applied": 0}
    result = apply_graph_healer_payload(
        project_dir,
        patch_payload,
        issues,
        scan_phase_1_state=scan_phase_1_state,
        assemble_creative_output_from_drafts=assemble_creative_output_from_drafts,
    )
    result["kind"] = "deterministic_pose_healer"
    return result
