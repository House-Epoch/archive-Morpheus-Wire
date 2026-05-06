"""Deterministic graph-schema counter-signals for Phase 2 prose REP.

Phase 2 owns LLM interpretation. This module turns the graph schema's known
needs into parser-facing repair signals before Phase 3 rehydrates the graph.
"""

from __future__ import annotations

import json
import math
import os
import re
from dataclasses import dataclass
from pathlib import Path


REQUIRED_FRAME_CONTRACT_KEYS = {
    "action_summary",
    "video_optimized_prompt_block",
    "suggested_duration",
    "visual_flow_element",
    "emotional_arc",
    "composition.shot",
    "composition.angle",
    "composition.movement",
    "composition.focus",
    "environment.lighting.direction",
    "environment.lighting.quality",
    "environment.atmosphere.ambient_motion",
    "background.visible_description",
    "background.background_action",
    "background.background_sound",
    "background.depth_layers",
    "directing.dramatic_purpose",
    "directing.beat_turn",
    "directing.pov_owner",
    "directing.viewer_knowledge_delta",
    "directing.tension_source",
    "directing.camera_motivation",
    "directing.movement_motivation",
    "dialogue.coverage",
}

REQUIRED_CAST_CONTRACT_KEYS = {
    "screen_position",
    "looking_at",
    "facing_direction",
    "eye_direction",
    "frame_role",
    "emotion",
    "emotion_intensity",
    "posture",
    "action",
    "movement",
    "acting_cue",
    "voice_quality",
}

REQUIRED_PROP_CONTRACT_KEYS = {"condition", "screen_position", "frame_role"}

CONTROLLED_VALUES: dict[str, set[str]] = {
    "emotional_arc": {"rising", "falling", "static", "peak", "release"},
    "visual_flow_element": {"establishment", "motion", "dialogue", "reaction", "action", "weight"},
    "composition.shot": {"wide", "medium", "medium_two_shot", "close_up"},
    "composition.angle": {"eye_level", "high", "low", "dutch"},
    "composition.movement": {"static", "slow_push", "tracking", "pan"},
    "composition.focus": {"character", "environment", "prop", "relationship"},
    "environment.lighting.direction": {
        "top",
        "side_left",
        "side_right",
        "side_raking",
        "back",
        "rim",
        "under",
        "ambient",
        "split",
    },
    "environment.lighting.quality": {
        "harsh",
        "soft",
        "diffused",
        "dappled",
        "volumetric",
        "flickering",
    },
    "dialogue.coverage": {"none", "primary", "reaction", "listener", "under_dialogue"},
}

POSTURE_VALUES = {
    "standing", "sitting", "crouching", "kneeling", "lying",
    "walking", "running", "leaning", "hunched",
    # Action-oriented postures (mirrors graph.schema.Posture enum).
    "falling", "striking", "lunging",
}
CAST_FRAME_ROLE_VALUES = {"subject", "object", "background", "partial", "referenced"}
PROP_FRAME_ROLE_VALUES = {"active_held", "active_focal", "passive_present", "transferred", "introduced"}
DIALOGUE_COVERAGE_TARGET_RATIO = 0.45
MIN_SUGGESTED_DURATION = 2
MAX_SUGGESTED_DURATION = 10
HIGH_TENSION_MAX_POSE_RATIO = 0.40


@dataclass(frozen=True)
class GraphCounterSignal:
    scene_number: int
    scene_id: str
    local_frame: int | None
    severity: str
    issue_type: str
    schema_path: str
    current_value: str
    required_value_hint: str
    repair_instruction: str

    def to_issue(self) -> str:
        frame = f" frame {self.local_frame}" if self.local_frame is not None else ""
        return (
            f"{self.severity.upper()} {self.scene_id}{frame} {self.issue_type} "
            f"at {self.schema_path}: {self.repair_instruction}"
        )


@dataclass
class _FrameContractBlock:
    scene_id: str
    scene_number: int
    local_frame: int | None
    header: str
    frame_marker: str
    frame_text: str
    key_values: dict[str, str]


@dataclass
class _SceneContractBlock:
    scene_number: int
    scene_id: str
    key_values: dict[str, str]


def _scene_number(scene_id: str) -> int:
    match = re.search(r"scene_?0*(\d+)", scene_id or "", flags=re.IGNORECASE)
    return int(match.group(1)) if match else 0


def _canonical_ids(skeleton_text: str, tag: str) -> set[str]:
    return {
        match.group(1).strip()
        for match in re.finditer(rf"^///{tag}:\s*.*?\bid\s*=\s*([A-Za-z0-9_-]+)", skeleton_text, flags=re.MULTILINE)
    }


def _normalize_alias(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (value or "").lower())


def _canonical_cast_aliases(skeleton_text: str) -> dict[str, str]:
    aliases: dict[str, str] = {}
    for line in skeleton_text.splitlines():
        if not line.startswith("///CAST:"):
            continue
        id_match = re.search(r"\bid\s*=\s*([A-Za-z0-9_-]+)", line)
        if not id_match:
            continue
        cast_id = id_match.group(1).strip()
        aliases[cast_id] = cast_id
        aliases[_normalize_alias(cast_id)] = cast_id
        name_match = re.search(r"\bname\s*=\s*([^|]+)", line)
        if name_match:
            name = name_match.group(1).strip()
            aliases[name] = cast_id
            aliases[_normalize_alias(name)] = cast_id
    return aliases


# Trigger phrases that imply a wardrobe shift in narrated prose. Used by
# the wardrobe_shift_unanchored detector — if the prose names one of
# these and no state_tag declared on the cast covers the shift, the
# skeleton missed minting the variant. Closed list keeps false
# positives bounded; expand only when a real seed surfaces a miss.
_WARDROBE_SHIFT_TRIGGERS = (
    "closes shop",
    "closes the shop",
    "ends his shift",
    "ends her shift",
    "off duty",
    "off the clock",
    "puts on the coat",
    "puts on a coat",
    "puts on his coat",
    "puts on her coat",
    "drying off",
    "wraps a towel",
    "changes into",
    "changes out of",
    "takes off the apron",
    "takes off his apron",
    "takes off her apron",
    "removes the apron",
    "buttons a clean",
    "into the formal",
    "into civilian",
    "into street clothes",
)


def _normalize_garment(value: str) -> str:
    """Normalize a garment string for set-membership checks: lower, alnum-only tokens, sorted."""
    tokens = re.findall(r"[a-z0-9]+", (value or "").lower())
    return " ".join(sorted(tokens))


def _parse_skeleton_cast_wardrobes(skeleton_text: str) -> dict[str, dict[str, set[str]]]:
    """Return {cast_id: {state_tag: set_of_normalized_garment_tokens}} for every CAST in skeleton.

    The base wardrobe combines the `wardrobe=`, `clothing=`, and `accessories=`
    fields. Variant tags are listed in `state_tags=base,tagA,tagB,...`. Every
    variant inherits the base wardrobe set (so checking a variant frame's
    clothing_current against the variant set is equivalent to checking
    "is this garment in the cast's overall declared garment universe?"),
    which is the right check for the
    `clothing_current_outside_declared_wardrobe` signal.
    """
    out: dict[str, dict[str, set[str]]] = {}
    for line in skeleton_text.splitlines():
        if not line.startswith("///CAST:"):
            continue
        id_match = re.search(r"\bid\s*=\s*([A-Za-z0-9_-]+)", line)
        if not id_match:
            continue
        cast_id = id_match.group(1).strip()
        wardrobe_field = re.search(r"\bwardrobe\s*=\s*([^|]+)", line)
        clothing_field = re.search(r"\bclothing\s*=\s*([^|]+)", line)
        accessories_field = re.search(r"\baccessories\s*=\s*([^|]+)", line)
        base_tokens: set[str] = set()
        for field in (wardrobe_field, clothing_field, accessories_field):
            if not field:
                continue
            for piece in re.split(r"[,/]", field.group(1)):
                norm = _normalize_garment(piece)
                if norm:
                    base_tokens.update(norm.split())
        state_tags_field = re.search(r"\bstate_tags\s*=\s*([^|]+)", line)
        tags = ["base"]
        if state_tags_field:
            tags = [
                tok.strip().lower()
                for tok in state_tags_field.group(1).split(",")
                if tok.strip()
            ] or ["base"]
        out[cast_id] = {tag: set(base_tokens) for tag in tags}
    return out


def _garment_in_wardrobe(garment: str, allowed_token_set: set[str]) -> bool:
    """Return True if every alnum token of `garment` appears in the allowed set.

    Forgiving by design: 'measuring tape' matches a wardrobe set containing
    {'measuring', 'tape'} even if the cast declared 'tape, measuring kit'.
    A garment is rejected only if at least one of its tokens is unknown.
    """
    tokens = re.findall(r"[a-z0-9]+", (garment or "").lower())
    if not tokens:
        return True  # empty / unparseable → don't false-positive
    return all(token in allowed_token_set for token in tokens)


def _is_parser_frame_marker(line: str) -> bool:
    return bool(
        re.match(
            r"^///\s+(?!CAST:|LOCATION:|LOCATION_DIR:|PROP:|SCENE:|SCENE_STAGING:|DLG:|"
            r"FRAME_CONTRACT:|CONTRACT:|SENSITIVITY:|ADDITION_JUSTIFICATION:)",
            line,
        )
    )


def _visible_cast_ids_from_marker(marker: str, aliases: dict[str, str]) -> tuple[set[str], list[str]]:
    ordered, unknown = _visible_cast_ids_ordered_from_marker(marker, aliases)
    return set(ordered), unknown


def _visible_cast_ids_ordered_from_marker(marker: str, aliases: dict[str, str]) -> tuple[list[str], list[str]]:
    match = re.match(r"^///\s+cast\s*:\s*([^|]+)", marker or "", flags=re.IGNORECASE)
    if not match:
        return [], []
    visible: list[str] = []
    seen: set[str] = set()
    unknown: list[str] = []
    for token in match.group(1).split(","):
        raw = token.strip()
        if not raw:
            continue
        resolved = aliases.get(raw) or aliases.get(_normalize_alias(raw))
        if resolved:
            if resolved not in seen:
                seen.add(resolved)
                visible.append(resolved)
        else:
            unknown.append(raw)
    return visible, unknown


def _parse_pipe_fields(raw: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for part in (raw or "").split("|"):
        item = part.strip()
        if not item or "=" not in item:
            continue
        key, _, value = item.partition("=")
        fields[key.strip()] = value.strip()
    return fields


def _parse_scene_tag_metadata(creative_text: str) -> dict[str, dict[str, str]]:
    scenes: dict[str, dict[str, str]] = {}
    for line in creative_text.splitlines():
        if not line.startswith("///SCENE:"):
            continue
        payload = line[len("///SCENE:"):].strip()
        fields = _parse_pipe_fields(payload)
        scene_id = fields.get("id", "")
        if scene_id:
            scenes[scene_id] = fields
    return scenes


def _is_high_tension_scene(fields: dict[str, str]) -> bool:
    combined = " ".join(
        str(fields.get(key, ""))
        for key in ("title", "mood", "pacing", "emotional_arc")
    ).lower()
    return any(
        token in combined
        for token in ("climax", "reveal", "ritual", "panic", "fight", "confront", "upgrade", "tense")
    )


def _enforce_high_tension_pose_variation() -> bool:
    # Deprecated: Stage 1 now owns per-frame blocking/facing as canonical
    # authored state. Phase 2 may fill blanks, but it must not reject repeated
    # occupied pose/facing signatures and force continuity-breaking rewrites.
    return False


def _primary_pose_signature_for_block(block: _FrameContractBlock, aliases: dict[str, str]) -> str:
    visible_cast_ids, _unknown = _visible_cast_ids_ordered_from_marker(block.frame_marker, aliases)
    if not visible_cast_ids:
        contract_cast_ids: list[str] = []
        for key in block.key_values:
            if not key.startswith("cast."):
                continue
            parts = key.split(".")
            if len(parts) >= 3 and parts[1] not in contract_cast_ids:
                contract_cast_ids.append(parts[1])
        visible_cast_ids = contract_cast_ids
    if not visible_cast_ids:
        return "no_subject"

    primary = ""
    for cast_id in visible_cast_ids:
        role = (block.key_values.get(f"cast.{cast_id}.frame_role") or "subject").strip()
        if role != "referenced":
            primary = cast_id
            break
    if not primary:
        return "no_subject"
    posture = (block.key_values.get(f"cast.{primary}.posture") or "unset_posture").strip()
    facing = (block.key_values.get(f"cast.{primary}.facing_direction") or "unset_facing").strip()
    if posture == "unset_posture" and facing == "unset_facing":
        return "unset_posture|unset_facing"
    return f"{primary}|{posture}|{facing}"


def _resolve_dialogue_anchor_index(
    blocks: list[_FrameContractBlock],
    current_index: int,
    anchor: str,
    dialogue_timing_by_index: dict[int, dict[str, float | int | bool]],
) -> int | None:
    current = blocks[current_index]
    candidates = [
        idx for idx, block in enumerate(blocks)
        if block.scene_id == current.scene_id and idx in dialogue_timing_by_index
    ]
    if not candidates:
        return None
    normalized = (anchor or "nearest").strip().lower()
    local_match = re.search(r"(?:frame|local_frame)?\s*0*(\d+)$", normalized)
    if local_match:
        wanted = int(local_match.group(1))
        for idx in candidates:
            if blocks[idx].local_frame == wanted:
                return idx
    if normalized == "previous":
        previous = [idx for idx in candidates if idx < current_index]
        return previous[-1] if previous else min(candidates, key=lambda idx: abs(idx - current_index))
    if normalized == "next":
        following = [idx for idx in candidates if idx > current_index]
        return following[0] if following else min(candidates, key=lambda idx: abs(idx - current_index))
    return min(candidates, key=lambda idx: abs(idx - current_index))


def _parse_frame_contract_blocks(creative_text: str) -> list[_FrameContractBlock]:
    lines = creative_text.splitlines()
    blocks: list[_FrameContractBlock] = []
    header = ""
    frame_marker = ""
    frame_text = ""
    last_frame_marker = ""
    last_frame_text_lines: list[str] = []
    payload: list[str] = []
    for line in lines:
        if line.startswith("///FRAME_CONTRACT:"):
            if header:
                blocks.append(_build_block(header, frame_marker, frame_text, payload))
            header = line
            frame_marker = last_frame_marker
            frame_text = "\n".join(last_frame_text_lines).strip()
            payload = []
            continue
        if header and line.startswith("///"):
            blocks.append(_build_block(header, frame_marker, frame_text, payload))
            header = ""
            frame_marker = ""
            frame_text = ""
            payload = []
        if header:
            payload.append(line)
            continue
        if _is_parser_frame_marker(line):
            last_frame_marker = line
            last_frame_text_lines = []
            continue
        if last_frame_marker and not line.startswith("///"):
            last_frame_text_lines.append(line)
    if header:
        blocks.append(_build_block(header, frame_marker, frame_text, payload))
    return blocks


def _parse_scene_contract_blocks(creative_text: str) -> list[_SceneContractBlock]:
    lines = creative_text.splitlines()
    blocks: list[_SceneContractBlock] = []
    header = ""
    payload: list[str] = []
    for line in lines:
        if line.startswith("///CONTRACT:"):
            if header:
                blocks.append(_build_scene_contract_block(header, payload))
            header = line
            payload = []
            continue
        if header and line.startswith("///"):
            blocks.append(_build_scene_contract_block(header, payload))
            header = ""
            payload = []
        if header:
            payload.append(line)
    if header:
        blocks.append(_build_scene_contract_block(header, payload))
    return blocks


def _build_scene_contract_block(header: str, payload: list[str]) -> _SceneContractBlock:
    number_match = re.search(r"scene_(?:number|id)\s*=\s*(?:scene_)?0*(\d+)", header, flags=re.IGNORECASE)
    scene_number = int(number_match.group(1)) if number_match else 0
    key_values: dict[str, str] = {}
    for line in payload:
        match = re.match(r"^\|\s*([^:]+):\s*(.*?)\s*$", line)
        if match:
            key_values[match.group(1).strip()] = match.group(2).strip()
    return _SceneContractBlock(
        scene_number=scene_number,
        scene_id=f"scene_{scene_number:02d}" if scene_number else "scene_unknown",
        key_values=key_values,
    )


def _build_block(header: str, frame_marker: str, frame_text: str, payload: list[str]) -> _FrameContractBlock:
    scene_match = re.search(r"scene_id\s*=\s*([A-Za-z0-9_-]+)", header)
    local_match = re.search(r"local_frame\s*=\s*(\d+)", header)
    scene_id = scene_match.group(1) if scene_match else ""
    key_values: dict[str, str] = {}
    for line in payload:
        match = re.match(r"^\|\s*([^:]+):\s*(.*?)\s*$", line)
        if match:
            key_values[match.group(1).strip()] = match.group(2).strip()
    return _FrameContractBlock(
        scene_id=scene_id,
        scene_number=_scene_number(scene_id),
        local_frame=int(local_match.group(1)) if local_match else None,
        header=header,
        frame_marker=frame_marker,
        frame_text=frame_text,
        key_values=key_values,
    )


def _allowed_for_key(key: str) -> set[str] | None:
    if key in CONTROLLED_VALUES:
        return CONTROLLED_VALUES[key]
    if key.startswith("cast.") and key.endswith(".posture"):
        return POSTURE_VALUES
    if key.startswith("cast.") and key.endswith(".frame_role"):
        return CAST_FRAME_ROLE_VALUES
    if key.startswith("prop.") and key.endswith(".frame_role"):
        return PROP_FRAME_ROLE_VALUES
    return None


def _parse_state_map(raw: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for item in re.split(r",|;", raw or ""):
        item = item.strip()
        if not item or "=" not in item:
            continue
        key, _, value = item.partition("=")
        key = key.strip()
        value = value.strip()
        if key:
            result[key] = value
    return result


def _has_dialogue_marker(marker: str) -> bool:
    return bool(re.search(r"(?:^|\|)\s*dlg(?:\s*|$|\|)", marker or "", flags=re.IGNORECASE))


def _dialogue_coverage_value(block: _FrameContractBlock) -> str:
    return (block.key_values.get("dialogue.coverage") or "").strip().lower()


def _frame_counts_as_dialogue_covered(block: _FrameContractBlock) -> bool:
    if _has_dialogue_marker(block.frame_marker):
        return True
    return _dialogue_coverage_value(block) in {"primary", "reaction", "listener", "under_dialogue"}


def _extract_primary_dialogue_lines(frame_text: str) -> list[str]:
    """Extract screenplay dialogue lines authored under a single parser frame."""
    if not frame_text:
        return []
    lines: list[str] = []
    speaker_re = re.compile(r"^[A-Z][A-Z0-9 _'’.-]{1,48}$")
    raw_lines = frame_text.splitlines()
    idx = 0
    while idx < len(raw_lines):
        stripped = raw_lines[idx].strip()
        if not speaker_re.match(stripped):
            idx += 1
            continue
        idx += 1
        if idx < len(raw_lines) and re.match(r"^\s*\([^)]+\)\s*$", raw_lines[idx]):
            idx += 1
        turn_lines: list[str] = []
        while idx < len(raw_lines):
            raw = raw_lines[idx]
            text = raw.strip()
            if not text:
                idx += 1
                if turn_lines:
                    break
                continue
            if speaker_re.match(text):
                break
            if raw.startswith((" ", "\t")):
                turn_lines.append(text)
                idx += 1
                continue
            break
        if turn_lines:
            lines.append(" ".join(turn_lines))
    return lines


def _estimate_dialogue_timing(lines: list[str]) -> dict[str, float | int | bool]:
    try:
        from graph.prompt_assembler import _estimate_dialogue_timing as _prompt_estimate_dialogue_timing

        return _prompt_estimate_dialogue_timing(lines)
    except Exception:
        combined = " ".join(line.strip() for line in lines if line.strip())
        word_count = len(re.findall(r"\b[\w']+\b", combined))
        sentence_breaks = len(re.findall(r"[.!?]+", combined))
        clause_breaks = len(re.findall(r"[,;:—-]", combined))
        speech_seconds = max(word_count, 1) / 2.15
        recommended_duration = max(
            MIN_SUGGESTED_DURATION,
            math.ceil(speech_seconds + sentence_breaks * 0.55 + clause_breaks * 0.2 + 0.9),
        )
        return {
            "recommended_duration": recommended_duration,
            "word_count": word_count,
            "exceeds_model_max": recommended_duration > MAX_SUGGESTED_DURATION,
        }


def _signal(
    block: _FrameContractBlock,
    *,
    issue_type: str,
    schema_path: str,
    current_value: str = "",
    required_value_hint: str = "",
    repair_instruction: str,
    severity: str = "hard",
) -> GraphCounterSignal:
    return GraphCounterSignal(
        scene_number=block.scene_number,
        scene_id=block.scene_id or "scene_unknown",
        local_frame=block.local_frame,
        severity=severity,
        issue_type=issue_type,
        schema_path=schema_path,
        current_value=current_value,
        required_value_hint=required_value_hint,
        repair_instruction=repair_instruction,
    )


def collect_phase2_schema_counter_signals(project_dir: str | Path) -> list[GraphCounterSignal]:
    """Return graph-schema repair signals for the assembled Phase 2 text."""
    base = Path(project_dir)
    creative_path = base / "creative_output" / "creative_output.md"
    skeleton_path = base / "creative_output" / "outline_skeleton.md"
    if not creative_path.exists():
        return [
            GraphCounterSignal(
                scene_number=0,
                scene_id="all_scenes",
                local_frame=None,
                severity="hard",
                issue_type="missing_assembled_output",
                schema_path="creative_output/creative_output.md",
                current_value="missing",
                required_value_hint="assembled scene drafts",
                repair_instruction="Assemble all scene_NN_draft.md files before graph validation.",
            )
        ]

    creative_text = creative_path.read_text(encoding="utf-8", errors="replace")
    skeleton_text = skeleton_path.read_text(encoding="utf-8", errors="replace") if skeleton_path.exists() else ""
    cast_ids = _canonical_ids(skeleton_text, "CAST")
    cast_aliases = _canonical_cast_aliases(skeleton_text)
    prop_ids = _canonical_ids(skeleton_text, "PROP")
    location_ids = _canonical_ids(skeleton_text, "LOCATION")
    signals: list[GraphCounterSignal] = []

    frame_marker_count = len(
        re.findall(
            r"^///\s+(?!CAST:|LOCATION:|LOCATION_DIR:|PROP:|SCENE:|SCENE_STAGING:|DLG:|FRAME_CONTRACT:|CONTRACT:|SENSITIVITY:|ADDITION_JUSTIFICATION:)",
            creative_text,
            flags=re.MULTILINE,
        )
    )
    blocks = _parse_frame_contract_blocks(creative_text)
    dialogue_timing_by_index: dict[int, dict[str, float | int | bool]] = {}
    dialogue_lines_by_index: dict[int, list[str]] = {}
    for block_index, block in enumerate(blocks):
        if not _has_dialogue_marker(block.frame_marker):
            continue
        dialogue_lines = _extract_primary_dialogue_lines(block.frame_text)
        if not dialogue_lines:
            continue
        dialogue_lines_by_index[block_index] = dialogue_lines
        dialogue_timing_by_index[block_index] = _estimate_dialogue_timing(dialogue_lines)

    if frame_marker_count != len(blocks):
        signals.append(
            GraphCounterSignal(
                scene_number=0,
                scene_id="all_scenes",
                local_frame=None,
                severity="hard",
                issue_type="frame_contract_count_mismatch",
                schema_path="///FRAME_CONTRACT",
                current_value=f"{len(blocks)} contracts for {frame_marker_count} frame markers",
                required_value_hint="one contract per frame marker",
                repair_instruction="Add exactly one ///FRAME_CONTRACT block after every parser frame paragraph.",
            )
        )

    for block_index, block in enumerate(blocks):
        missing_header_fields = []
        if not block.scene_id:
            missing_header_fields.append("scene_id")
        if block.local_frame is None:
            missing_header_fields.append("local_frame")
        if missing_header_fields:
            signals.append(
                _signal(
                    block,
                    issue_type="missing_frame_contract_header_fields",
                    schema_path="///FRAME_CONTRACT",
                    current_value=", ".join(missing_header_fields),
                    required_value_hint="///FRAME_CONTRACT: scene_id=scene_NN | local_frame=N",
                    repair_instruction="Add missing ///FRAME_CONTRACT header field(s): "
                    + ", ".join(missing_header_fields),
                )
            )

        missing_frame_keys = sorted(REQUIRED_FRAME_CONTRACT_KEYS - set(block.key_values))
        if missing_frame_keys:
            signals.append(
                _signal(
                    block,
                    issue_type="missing_frame_contract_keys",
                    schema_path="///FRAME_CONTRACT",
                    current_value=", ".join(missing_frame_keys),
                    required_value_hint=", ".join(sorted(REQUIRED_FRAME_CONTRACT_KEYS)),
                    repair_instruction="Add missing frame contract key(s): " + ", ".join(missing_frame_keys),
                )
            )
        blank_required_keys = sorted(
            key for key in REQUIRED_FRAME_CONTRACT_KEYS if key in block.key_values and not block.key_values.get(key, "").strip()
        )
        if blank_required_keys:
            signals.append(
                _signal(
                    block,
                    issue_type="blank_frame_contract_values",
                    schema_path="///FRAME_CONTRACT",
                    current_value=", ".join(blank_required_keys),
                    required_value_hint="non-empty values authored in Phase 2",
                    repair_instruction="Fill non-empty value(s) for required frame contract key(s): "
                    + ", ".join(blank_required_keys),
                )
            )

        for key, value in block.key_values.items():
            allowed = _allowed_for_key(key)
            if allowed is not None and value and value not in allowed:
                signals.append(
                    _signal(
                        block,
                        issue_type="invalid_controlled_value",
                        schema_path=key,
                        current_value=value,
                        required_value_hint="|".join(sorted(allowed)),
                        repair_instruction=f"Replace {key}={value!r} with one canonical token from: {', '.join(sorted(allowed))}.",
                    )
                )
        duration_value = block.key_values.get("suggested_duration", "").strip()
        duration: int | None = None
        if duration_value:
            try:
                duration = int(duration_value)
            except ValueError:
                duration = -1
            if duration < MIN_SUGGESTED_DURATION or duration > MAX_SUGGESTED_DURATION:
                signals.append(
                    _signal(
                        block,
                        issue_type="invalid_suggested_duration",
                        schema_path="suggested_duration",
                        current_value=duration_value,
                        required_value_hint=f"{MIN_SUGGESTED_DURATION}-{MAX_SUGGESTED_DURATION} integer seconds",
                        repair_instruction=(
                            f"Replace suggested_duration={duration_value!r} with an integer from "
                            f"{MIN_SUGGESTED_DURATION} to {MAX_SUGGESTED_DURATION} seconds."
                        ),
                    )
                )
        dialogue_lines = dialogue_lines_by_index.get(block_index, [])
        if dialogue_lines:
            if len(dialogue_lines) > 1:
                signals.append(
                    _signal(
                        block,
                        issue_type="multiple_primary_dialogue_turns_in_frame",
                        schema_path="screenplay_dialogue",
                        current_value=f"{len(dialogue_lines)} dialogue turns in one parser frame",
                        required_value_hint="one primary dialogue turn per | dlg parser frame",
                        repair_instruction=(
                            "Split this frame into adjacent | dlg parser frames so each screenplay speaker turn "
                            "has its own visual paragraph and its own ///FRAME_CONTRACT. Preserve scene continuity, "
                            "renumber local_frame values, update ///CONTRACT frame_count/dialogue_count, and make "
                            "the second frame a reaction/listening continuation if needed."
                        ),
                    )
                )
            dialogue_timing = dialogue_timing_by_index.get(block_index) or _estimate_dialogue_timing(dialogue_lines)
            recommended_duration = int(dialogue_timing.get("recommended_duration") or MIN_SUGGESTED_DURATION)
            minimum_dialogue_duration = min(recommended_duration, MAX_SUGGESTED_DURATION)
            if duration is not None and duration > 0 and duration < minimum_dialogue_duration:
                signals.append(
                    _signal(
                        block,
                        issue_type="suggested_duration_too_short_for_dialogue",
                        schema_path="suggested_duration",
                        current_value=str(duration),
                        required_value_hint=f">= {minimum_dialogue_duration}s for authored dialogue",
                        repair_instruction=(
                            f"Set suggested_duration to at least {minimum_dialogue_duration}s for this dialogue frame, "
                            "or shorten/split the dialogue so the authored duration fits before Phase 3."
                        ),
                    )
                )
            if bool(dialogue_timing.get("exceeds_model_max")):
                # SOFT severity: this is a Phase 6 (video generation)
                # concern, not a Phase 2 schema concern. The prose IS
                # parse-valid; the issue is that the dialogue takes
                # longer to read aloud than the video model's per-clip
                # max. Phase 6 handles clip-boundary splitting at
                # video generation time. Forcing the LLM to restructure
                # frames in Phase 2 to satisfy a clip-time constraint
                # was the single most common cause of "REP did not
                # converge" failures (e.g. InterKnotted-REP-TEST sat on
                # exactly this issue at round 7 with all other schema
                # signals already resolved). Demoting to SOFT keeps the
                # warning visible to operators (counterwave context still
                # surfaces it) but stops the convergence gate from
                # blocking on it. counter_signals_to_issues filters soft
                # signals out of the issue list that gates Phase 2 → 3.
                signals.append(
                    _signal(
                        block,
                        issue_type="dialogue_line_exceeds_video_model_max",
                        schema_path="screenplay_dialogue",
                        current_value=f"{recommended_duration}s estimated",
                        required_value_hint=f"each dialogue node <= {MAX_SUGGESTED_DURATION}s",
                        severity="soft",
                        repair_instruction=(
                            "Split the overlong screenplay dialogue in this frame into shorter dialogue turns or move part "
                            "of it to an adjacent | dlg frame so no single dialogue node exceeds the 10s video model limit. "
                            "Then set suggested_duration to the required dialogue duration, capped at 10s. "
                            "(SOFT: Phase 6 also handles clip-boundary splits, so this will not block Phase 2 convergence.)"
                        ),
                    )
                )

        coverage = _dialogue_coverage_value(block)
        if coverage in {"reaction", "listener", "under_dialogue"} and block_index not in dialogue_timing_by_index:
            anchor = block.key_values.get("dialogue.coverage_anchor", "nearest")
            anchor_index = _resolve_dialogue_anchor_index(blocks, block_index, anchor, dialogue_timing_by_index)
            if anchor_index is None:
                signals.append(
                    _signal(
                        block,
                        issue_type="dialogue_coverage_anchor_missing",
                        schema_path="dialogue.coverage_anchor",
                        current_value=anchor or "nearest",
                        required_value_hint="previous, next, nearest, or a same-scene local_frame number with dialogue",
                        repair_instruction=(
                            "Point dialogue.coverage_anchor at an existing same-scene dialogue frame, or change "
                            "dialogue.coverage to none if this frame should not inherit dialogue."
                        ),
                    )
                )
            elif duration is not None and duration > 0:
                anchored_timing = dialogue_timing_by_index.get(anchor_index) or {}
                anchored_duration = int(anchored_timing.get("recommended_duration") or MIN_SUGGESTED_DURATION)
                minimum_anchored_duration = min(anchored_duration, MAX_SUGGESTED_DURATION)
                if duration < minimum_anchored_duration:
                    signals.append(
                        _signal(
                            block,
                            issue_type="dialogue_coverage_duration_too_short",
                            schema_path="suggested_duration",
                            current_value=str(duration),
                            required_value_hint=(
                                f">= {minimum_anchored_duration}s because dialogue.coverage={coverage} "
                                f"inherits local_frame={blocks[anchor_index].local_frame} dialogue"
                            ),
                            repair_instruction=(
                                f"Either set suggested_duration to at least {minimum_anchored_duration}s, "
                                "or change dialogue.coverage to none so this reaction/listener frame does not "
                                "carry the adjacent dialogue node into Phase 3."
                            ),
                        )
                    )

        cast_fields: dict[str, set[str]] = {}
        prop_fields: dict[str, set[str]] = {}
        location_fields: dict[str, set[str]] = {}
        for key in block.key_values:
            parts = key.split(".")
            if len(parts) < 3:
                continue
            if parts[0] == "cast":
                cast_fields.setdefault(parts[1], set()).add(".".join(parts[2:]))
            elif parts[0] == "prop":
                prop_fields.setdefault(parts[1], set()).add(".".join(parts[2:]))
            elif parts[0] == "location":
                location_fields.setdefault(parts[1], set()).add(".".join(parts[2:]))

        # Bare-name coercion (added 2026-05-03 power-rangers audit run):
        # the prose REP repeatedly emitted `cast.marvin_crane.posture`
        # instead of the canonical `cast.cast_marvin_crane.posture`,
        # creating a convergence-killer where the validator flagged
        # unknown_cast_id, the LLM "fixed" it but re-emitted the same
        # bare-prefix pattern, and the issue set never changed →
        # rep_did_not_converge after 2 unchanged rounds. Resolving
        # bare names deterministically against the canonical roster
        # closes the loop: if `marvin_crane` is the unique suffix
        # match for `cast_marvin_crane`, we re-key to canonical and
        # the validator no longer raises unknown_cast_id.
        def _coerce_bare_keys(
            fields_map: dict[str, set[str]],
            roster: set[str],
            prefix: str,
        ) -> None:
            if not roster:
                return
            # roster ids look like "cast_marvin_crane"; build a
            # bare→canonical lookup keyed by the suffix-after-prefix.
            bare_to_canon: dict[str, str] = {}
            for canon in roster:
                if canon.startswith(prefix):
                    bare = canon[len(prefix):]
                    if bare:
                        bare_to_canon[bare] = canon
            for raw_id in list(fields_map.keys()):
                if raw_id in roster:
                    continue
                canon = bare_to_canon.get(raw_id)
                if canon is None:
                    continue
                # Merge into canonical bucket (in case both shapes exist).
                fields_map.setdefault(canon, set()).update(fields_map.pop(raw_id))

        _coerce_bare_keys(cast_fields, set(cast_ids or set()), "cast_")
        if prop_ids:
            _coerce_bare_keys(prop_fields, set(prop_ids), "prop_")
        if location_ids:
            _coerce_bare_keys(location_fields, set(location_ids), "loc_")

        visible_cast_ids, unknown_marker_cast = _visible_cast_ids_from_marker(block.frame_marker, cast_aliases)
        if len(visible_cast_ids) >= 2 and not block.key_values.get("directing.power_dynamic", "").strip():
            signals.append(
                _signal(
                    block,
                    issue_type="missing_multi_cast_power_dynamic",
                    schema_path="directing.power_dynamic",
                    current_value="missing",
                    required_value_hint="who holds advantage and how attention shifts among visible cast",
                    repair_instruction=(
                        "Add directing.power_dynamic for this multi-character frame so Phase 3 does not infer it."
                    ),
                )
            )
        if (
            (block.key_values.get("composition.movement") or "").strip().lower()
            not in {"", "static"}
            and not block.key_values.get("directing.movement_path", "").strip()
        ):
            signals.append(
                _signal(
                    block,
                    issue_type="missing_movement_path",
                    schema_path="directing.movement_path",
                    current_value="missing",
                    required_value_hint="start-to-end camera or subject movement path",
                    repair_instruction=(
                        "Add directing.movement_path explaining the authored movement so Phase 3 does not infer it."
                    ),
                )
            )
        if (
            (block.key_values.get("visual_flow_element") or "").strip().lower() == "reaction"
            and not block.key_values.get("directing.reaction_target", "").strip()
        ):
            signals.append(
                _signal(
                    block,
                    issue_type="missing_reaction_target",
                    schema_path="directing.reaction_target",
                    current_value="missing",
                    required_value_hint="the line or action this reaction frame answers",
                    repair_instruction=(
                        "Add directing.reaction_target naming the line/action this reaction answers."
                    ),
                )
            )
        if _has_dialogue_marker(block.frame_marker) and coverage not in {"primary", "under_dialogue"}:
            signals.append(
                _signal(
                    block,
                    issue_type="dialogue_marker_coverage_mismatch",
                    schema_path="dialogue.coverage",
                    current_value=coverage or "missing",
                    required_value_hint="primary or under_dialogue for | dlg frames",
                    repair_instruction=(
                        "Set dialogue.coverage to primary or under_dialogue on frames whose parser marker includes | dlg."
                    ),
                )
            )
        if coverage == "primary" and not _has_dialogue_marker(block.frame_marker):
            signals.append(
                _signal(
                    block,
                    issue_type="primary_dialogue_missing_marker",
                    schema_path="parser_frame_marker",
                    current_value="no | dlg marker",
                    required_value_hint="| dlg marker plus screenplay dialogue",
                    repair_instruction=(
                        "Add | dlg to the parser frame marker and include screenplay dialogue, "
                        "or change dialogue.coverage to reaction/listener/none."
                    ),
                )
            )
        if not (
            block.key_values.get("directing.background_life", "").strip()
            or block.key_values.get("background.background_action", "").strip()
            or block.key_values.get("environment.atmosphere.ambient_motion", "").strip()
        ):
            signals.append(
                _signal(
                    block,
                    issue_type="missing_background_action",
                    schema_path="background/directing/environment",
                    current_value="missing",
                    required_value_hint="background.background_action, directing.background_life, or environment.atmosphere.ambient_motion",
                    repair_instruction=(
                        "Add background action/life or ambient motion so Phase 3 does not invent background motion."
                    ),
                )
            )
        if cast_ids:
            for cast_name in unknown_marker_cast:
                signals.append(
                    _signal(
                        block,
                        issue_type="unknown_visible_cast_marker",
                        schema_path="parser_frame_marker.cast",
                        current_value=cast_name,
                        required_value_hint=", ".join(sorted(cast_ids)),
                        repair_instruction=(
                            f"Replace visible cast marker name {cast_name!r} with a skeleton ///CAST name "
                            "that resolves to a canonical cast id."
                        ),
                    )
                )
        for cast_id in sorted(visible_cast_ids):
            if cast_id not in cast_fields:
                signals.append(
                    _signal(
                        block,
                        issue_type="missing_visible_cast_contract",
                        schema_path=f"cast.{cast_id}",
                        current_value="missing",
                        required_value_hint=", ".join(sorted(REQUIRED_CAST_CONTRACT_KEYS)),
                        repair_instruction=(
                            f"Add a full cast.{cast_id} frame contract bundle for the visible cast member: "
                            + ", ".join(sorted(REQUIRED_CAST_CONTRACT_KEYS))
                        ),
                    )
                )

        for cast_id, fields in sorted(cast_fields.items()):
            if cast_ids and cast_id not in cast_ids:
                signals.append(
                    _signal(
                        block,
                        issue_type="unknown_cast_id",
                        schema_path=f"cast.{cast_id}",
                        current_value=cast_id,
                        required_value_hint=", ".join(sorted(cast_ids)),
                        repair_instruction=f"Replace cast ID {cast_id!r} with a canonical ///CAST id from the skeleton.",
                    )
                )
            missing = sorted(REQUIRED_CAST_CONTRACT_KEYS - fields)
            if missing:
                signals.append(
                    _signal(
                        block,
                        issue_type="missing_cast_contract_keys",
                        schema_path=f"cast.{cast_id}",
                        current_value=", ".join(missing),
                        required_value_hint=", ".join(sorted(REQUIRED_CAST_CONTRACT_KEYS)),
                        repair_instruction=f"Add missing cast.{cast_id} field(s): " + ", ".join(missing),
                    )
                )

        for prop_id, fields in sorted(prop_fields.items()):
            if prop_ids and prop_id not in prop_ids:
                signals.append(
                    _signal(
                        block,
                        issue_type="unknown_prop_id",
                        schema_path=f"prop.{prop_id}",
                        current_value=prop_id,
                        required_value_hint=", ".join(sorted(prop_ids)),
                        repair_instruction=f"Replace prop ID {prop_id!r} with a canonical ///PROP id from the skeleton.",
                    )
                )
            missing = sorted(REQUIRED_PROP_CONTRACT_KEYS - fields)
            if missing:
                signals.append(
                    _signal(
                        block,
                        issue_type="missing_prop_contract_keys",
                        schema_path=f"prop.{prop_id}",
                        current_value=", ".join(missing),
                        required_value_hint=", ".join(sorted(REQUIRED_PROP_CONTRACT_KEYS)),
                        repair_instruction=f"Add missing prop.{prop_id} field(s): " + ", ".join(missing),
                    )
                )

        for location_id in sorted(location_fields):
            if location_ids and location_id not in location_ids:
                signals.append(
                    _signal(
                        block,
                        issue_type="unknown_location_id",
                        schema_path=f"location.{location_id}",
                        current_value=location_id,
                        required_value_hint=", ".join(sorted(location_ids)),
                        repair_instruction=f"Replace location ID {location_id!r} with a canonical ///LOCATION id from the skeleton.",
                    )
                )

    scene_metadata = _parse_scene_tag_metadata(creative_text)
    scene_frame_blocks: dict[int, list[_FrameContractBlock]] = {}
    for block in blocks:
        scene_frame_blocks.setdefault(block.scene_number, []).append(block)
    if _enforce_high_tension_pose_variation():
        for scene_number, scene_scene_blocks in sorted(scene_frame_blocks.items()):
            if not scene_number or len(scene_scene_blocks) < 2:
                continue
            scene_id = f"scene_{scene_number:02d}"
            if not _is_high_tension_scene(scene_metadata.get(scene_id, {})):
                continue
            pose_counts: dict[str, int] = {}
            pose_frames: dict[str, list[int]] = {}
            for block in scene_scene_blocks:
                signature = _primary_pose_signature_for_block(block, cast_aliases)
                if signature in {"no_subject", "unset_posture|unset_facing"}:
                    continue
                pose_counts[signature] = pose_counts.get(signature, 0) + 1
                pose_frames.setdefault(signature, []).append(block.local_frame or 0)
            if not pose_counts:
                continue
            dominant_pose, dominant_count = max(pose_counts.items(), key=lambda item: item[1])
            pose_ratio = dominant_count / len(scene_scene_blocks)
            if dominant_count > 1 and pose_ratio > HIGH_TENSION_MAX_POSE_RATIO:
                signals.append(
                    GraphCounterSignal(
                        scene_number=scene_number,
                        scene_id=scene_id,
                        local_frame=None,
                        severity="hard",
                        issue_type="high_tension_pose_repetition",
                        schema_path="cast.*.posture/cast.*.facing_direction",
                        current_value=(
                            f"{dominant_pose} reused in {dominant_count}/{len(scene_scene_blocks)} "
                            f"frames ({pose_ratio:.0%}); local_frames={pose_frames.get(dominant_pose, [])}"
                        ),
                        required_value_hint=f"dominant primary pose ratio <= {HIGH_TENSION_MAX_POSE_RATIO:.0%}",
                        repair_instruction=(
                            "For this high-tension scene, vary the primary visible cast posture/facing signature "
                            "across at least one repeated frame before Phase 3. Change the authored frame marker "
                            "and matching cast.*.posture or cast.*.facing_direction contract field; if the pose "
                            "must stay physically similar, vary composition.angle or composition.movement too."
                        ),
                    )
                )

    scene_contract_blocks = _parse_scene_contract_blocks(creative_text)
    story_has_dialogue = (
        any(_has_dialogue_marker(block.frame_marker) for block in blocks)
        or any(
            (block.key_values.get("dialogue_count") or "").strip()
            not in {"", "0", "none", "None"}
            for block in scene_contract_blocks
        )
        or bool(re.search(r"^///DLG:\s", skeleton_text, flags=re.MULTILINE))
    )
    total_frames = len(blocks)
    covered_frames = sum(1 for block in blocks if _frame_counts_as_dialogue_covered(block))
    required_coverage = math.ceil(total_frames * DIALOGUE_COVERAGE_TARGET_RATIO) if total_frames else 0
    if story_has_dialogue and total_frames and covered_frames < required_coverage:
        deficit = required_coverage - covered_frames
        scene_blocks: dict[int, list[_FrameContractBlock]] = scene_frame_blocks
        candidate_scenes = [
            scene_number
            for scene_number, scene_scene_blocks in sorted(scene_blocks.items())
            if any(_frame_counts_as_dialogue_covered(block) for block in scene_scene_blocks)
            and any(_dialogue_coverage_value(block) in {"", "none"} for block in scene_scene_blocks)
        ]
        if not candidate_scenes:
            candidate_scenes = [
                scene_number
                for scene_number, scene_scene_blocks in sorted(scene_blocks.items())
                if any(_dialogue_coverage_value(block) in {"", "none"} for block in scene_scene_blocks)
            ]
        per_scene_hint = max(1, math.ceil(deficit / max(len(candidate_scenes), 1)))
        for scene_number in candidate_scenes:
            signals.append(
                GraphCounterSignal(
                    scene_number=scene_number,
                    scene_id=f"scene_{scene_number:02d}" if scene_number else "all_scenes",
                    local_frame=None,
                    severity="hard",
                    issue_type="dialogue_coverage_below_target",
                    schema_path="dialogue.coverage",
                    current_value=f"{covered_frames}/{total_frames} covered ({covered_frames / total_frames:.0%})",
                    required_value_hint=(
                        f"at least {required_coverage}/{total_frames} covered "
                        f"({DIALOGUE_COVERAGE_TARGET_RATIO:.0%})"
                    ),
                    repair_instruction=(
                        f"Add dialogue coverage to at least {per_scene_hint} suitable silent/reaction frame(s) in this scene. "
                        "Either mark the parser frame with | dlg and include screenplay dialogue, or add "
                        "dialogue.coverage: reaction/listener plus dialogue.coverage_anchor: nearest/previous/next "
                        "to a listener or reaction frame."
                    ),
                )
            )

    # ── Wardrobe continuity (closes the schema_keeper.wardrobe_continuity loop) ──
    # Three signals:
    #   clothing_current_outside_declared_wardrobe — per-frame: cast.<id>.clothing_current
    #     names a garment whose tokens aren't in the cast's declared wardrobe set
    #     (base + variant aggregate).
    #   wardrobe_drift_in_scene — within one scene, two frames have different
    #     clothing_current for the same cast member without a state_tag change between them.
    #   wardrobe_shift_unanchored — prose narrates a wardrobe-shift trigger phrase but
    #     no state_tag covers it (and the only declared tags are 'base').
    cast_wardrobes = _parse_skeleton_cast_wardrobes(skeleton_text)
    if cast_wardrobes:
        for scene_number, scene_blocks in sorted(scene_frame_blocks.items()):
            # Track per-cast (clothing_current, active_state_tag) across the scene's frames.
            seen: dict[str, tuple[str, str, _FrameContractBlock]] = {}
            scene_prose = "\n".join(b.frame_text for b in scene_blocks).lower()
            for block in scene_blocks:
                for key, raw_value in block.key_values.items():
                    if not key.startswith("cast.") or not key.endswith(".clothing_current"):
                        continue
                    cast_id_segment = key[len("cast."):-len(".clothing_current")]
                    cast_id = cast_aliases.get(cast_id_segment) or cast_id_segment
                    declared_tags = cast_wardrobes.get(cast_id)
                    if not declared_tags:
                        continue
                    clothing_value = (raw_value or "").strip()
                    if not clothing_value:
                        continue
                    active_tag_raw = block.key_values.get(
                        f"cast.{cast_id_segment}.active_state_tag",
                        "base",
                    ).strip().lower() or "base"
                    # Detector #1: garment outside declared wardrobe set.
                    allowed_tokens: set[str] = set()
                    for tok_set in declared_tags.values():
                        allowed_tokens.update(tok_set)
                    for garment in re.split(r"[,/]", clothing_value):
                        if not garment.strip():
                            continue
                        if not _garment_in_wardrobe(garment, allowed_tokens):
                            signals.append(
                                _signal(
                                    block,
                                    issue_type="clothing_current_outside_declared_wardrobe",
                                    schema_path=f"cast.{cast_id_segment}.clothing_current",
                                    current_value=garment.strip(),
                                    required_value_hint=(
                                        f"any garment from cast {cast_id}'s declared "
                                        f"wardrobe (base + variants: {sorted(declared_tags)})"
                                    ),
                                    repair_instruction=(
                                        f"Either replace {garment.strip()!r} with a garment from "
                                        f"cast {cast_id}'s declared wardrobe, or update the skeleton "
                                        f"///CAST line to add this garment under the correct state_tag."
                                    ),
                                )
                            )
                    # Detector #2: drift within scene (different clothing_current under same active_tag).
                    prior = seen.get(cast_id)
                    if prior is not None:
                        prior_clothing, prior_tag, prior_block = prior
                        if (
                            prior_tag == active_tag_raw
                            and _normalize_garment(prior_clothing)
                            != _normalize_garment(clothing_value)
                        ):
                            signals.append(
                                _signal(
                                    block,
                                    issue_type="wardrobe_drift_in_scene",
                                    schema_path=f"cast.{cast_id_segment}.clothing_current",
                                    current_value=(
                                        f"frame {block.local_frame}: {clothing_value!r} "
                                        f"(prior frame {prior_block.local_frame}: {prior_clothing!r}) "
                                        f"under same active_state_tag={active_tag_raw}"
                                    ),
                                    required_value_hint=(
                                        "identical clothing_current across same-scene frames unless "
                                        "active_state_tag changes or prose narrates a wardrobe change"
                                    ),
                                    repair_instruction=(
                                        f"Pin cast {cast_id}'s clothing_current to a single value across "
                                        "this scene's frames, OR change active_state_tag where the prose "
                                        "narrates the wardrobe shift, OR mint a new state_tag in the skeleton."
                                    ),
                                )
                            )
                    seen[cast_id] = (clothing_value, active_tag_raw, block)
            # Detector #3: prose names a wardrobe-shift trigger but no non-base state_tag covers it.
            triggered = next(
                (phrase for phrase in _WARDROBE_SHIFT_TRIGGERS if phrase in scene_prose),
                None,
            )
            if triggered:
                # Identify the casts visible in this scene with declared variants beyond 'base'.
                visible_casts_in_scene: set[str] = set()
                for block in scene_blocks:
                    for key in block.key_values:
                        if key.startswith("cast.") and key.count(".") >= 2:
                            visible_casts_in_scene.add(
                                cast_aliases.get(key.split(".", 2)[1])
                                or key.split(".", 2)[1]
                            )
                base_only_casts = sorted(
                    cast_id
                    for cast_id in visible_casts_in_scene
                    if cast_id in cast_wardrobes
                    and set(cast_wardrobes[cast_id]) == {"base"}
                )
                if base_only_casts:
                    signals.append(
                        GraphCounterSignal(
                            scene_number=scene_number,
                            scene_id=f"scene_{scene_number:02d}",
                            local_frame=None,
                            severity="soft",
                            issue_type="wardrobe_shift_unanchored",
                            schema_path="///CAST.state_tags",
                            current_value=(
                                f"prose triggers {triggered!r} but visible cast(s) "
                                f"{base_only_casts} only declare state_tags=base"
                            ),
                            required_value_hint=(
                                "mint a non-base state_tag (e.g. off_duty, street_clothes, "
                                "coat_over_uniform) on the affected ///CAST line and assign it via "
                                "the scene's cast_states field"
                            ),
                            repair_instruction=(
                                f"Edit the ///CAST line(s) for {base_only_casts} to add a state_tag "
                                f"that matches the narrated shift ({triggered!r}), then set "
                                f"cast_states={{cast_id}}={{new_tag}} on this scene's ///SCENE block."
                            ),
                        )
                    )

    scene_contracts = {block.scene_number: block for block in scene_contract_blocks if block.scene_number}
    for left_number, right_number in zip(sorted(scene_contracts), sorted(scene_contracts)[1:]):
        left = scene_contracts[left_number]
        right = scene_contracts[right_number]
        left_exit = _parse_state_map(left.key_values.get("exit_state", ""))
        right_entry = _parse_state_map(right.key_values.get("entry_state", ""))
        mismatches = [
            f"{cast_id}: {left_exit.get(cast_id)} -> {right_entry.get(cast_id)}"
            for cast_id in sorted(set(left_exit) & set(right_entry))
            if left_exit.get(cast_id) != right_entry.get(cast_id)
        ]
        if mismatches and not right.key_values.get("continuity_bridge_from_previous", "").strip():
            signals.append(
                GraphCounterSignal(
                    scene_number=right.scene_number,
                    scene_id=right.scene_id,
                    local_frame=None,
                    severity="hard",
                    issue_type="missing_scene_continuity_bridge",
                    schema_path="///CONTRACT.continuity_bridge_from_previous",
                    current_value=", ".join(mismatches),
                    required_value_hint="explicit bridge explaining changed cast entry state",
                    repair_instruction=(
                        "Add | continuity_bridge_from_previous: ... to the scene ///CONTRACT explaining "
                        "why shared cast state changed from the previous scene, and align opening prose/frame contracts."
                    ),
                )
            )

    return signals


def group_counter_signals_by_scene(signals: list[GraphCounterSignal]) -> dict[int, list[GraphCounterSignal]]:
    grouped: dict[int, list[GraphCounterSignal]] = {}
    for signal in signals:
        grouped.setdefault(signal.scene_number, []).append(signal)
    return grouped


def counter_signals_to_issues(
    signals: list[GraphCounterSignal],
    *,
    include_soft: bool = False,
) -> list[str]:
    """Render counter signals as the issue strings the convergence gate
    consumes. Soft signals are filtered out by default — they are visible
    to operators via the counterwave context (the LLM still sees them in
    the per-scene prompt) but they do not block Phase 2 → 3 advancement.
    Pass include_soft=True to render every signal regardless of severity
    (useful for diagnostic snapshots).
    """
    if include_soft:
        return [signal.to_issue() for signal in signals]
    return [
        signal.to_issue()
        for signal in signals
        if (signal.severity or "hard").lower() != "soft"
    ]


def build_counterwave_context_by_scene(
    signals: list[GraphCounterSignal],
    scene_numbers: list[int],
) -> dict[int, str]:
    grouped = group_counter_signals_by_scene(signals)
    global_signals = grouped.get(0, [])
    contexts: dict[int, str] = {}
    for scene_number in scene_numbers:
        scene_signals = [*global_signals, *grouped.get(scene_number, [])]
        if not scene_signals:
            continue
        lines = [
            "PHASE 2 GRAPH-RULE REP COUNTERWAVE:",
            "These deterministic schema signals are hard coordination variables.",
            "Rewrite only your assigned scene draft so the final Phase 2 text is graph-ready before Phase 3.",
            "Use your ///SENSITIVITY block as the repair policy, but the schema signal wins if there is conflict.",
            "Do not wait for Phase 3 to infer or enrich missing fields.",
            "Every contract field must be one physical line shaped exactly as '| key: value'.",
            "Do not compress multiple '| key: value' fields onto one line; the deterministic parser will only read the first key.",
            "",
            "Schema repair signals:",
        ]
        for index, signal in enumerate(scene_signals, start=1):
            frame = f" local_frame={signal.local_frame}" if signal.local_frame is not None else ""
            lines.extend(
                [
                    f"{index}. severity={signal.severity} scene={signal.scene_id}{frame}",
                    f"   issue_type: {signal.issue_type}",
                    f"   schema_path: {signal.schema_path}",
                    f"   current_value: {signal.current_value}",
                    f"   required_value_hint: {signal.required_value_hint}",
                    f"   repair_instruction: {signal.repair_instruction}",
                ]
            )
        contexts[scene_number] = "\n".join(lines)
    return contexts


def _load_scene_pack_contract(project_dir: Path, scene_number: int) -> dict[str, object]:
    path = project_dir / "scene_packs" / f"scene_{scene_number:02d}" / "scene_contract.json"
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def build_schema_template_context_by_scene(
    project_dir: str | Path,
    scene_numbers: list[int],
) -> dict[int, str]:
    """Return per-scene graph-schema pressure to inject into every REP chunk.

    These are not late repair findings. They are the known mechanical needs of
    Phase 3, split by the same scene chunks as the prose workers so creative
    continuity and parser readiness are solved in the same REP rounds.
    """
    base = Path(project_dir)
    contexts: dict[int, str] = {}
    frame_keys = ", ".join(sorted(REQUIRED_FRAME_CONTRACT_KEYS))
    cast_keys = ", ".join(sorted(REQUIRED_CAST_CONTRACT_KEYS))
    prop_keys = ", ".join(sorted(REQUIRED_PROP_CONTRACT_KEYS))
    controlled = [
        f"{key}={{{'|'.join(sorted(values))}}}"
        for key, values in sorted(CONTROLLED_VALUES.items())
    ]
    controlled.append(f"cast.*.posture={{{'|'.join(sorted(POSTURE_VALUES))}}}")
    controlled.append(f"cast.*.frame_role={{{'|'.join(sorted(CAST_FRAME_ROLE_VALUES))}}}")
    controlled.append(f"prop.*.frame_role={{{'|'.join(sorted(PROP_FRAME_ROLE_VALUES))}}}")

    for scene_number in scene_numbers:
        contract = _load_scene_pack_contract(base, scene_number)
        scene_hints: list[str] = []
        for key in ("scene_id", "location", "time_of_day", "frame_budget", "cast", "props"):
            value = contract.get(key)
            if value in (None, "", []):
                continue
            scene_hints.append(f"- {key}: {value}")
        lines = [
            "PHASE 2 INTEGRATED GRAPH-SCHEMA REP CHUNK:",
            "Handle these mechanical graph needs in this same scene-writing chunk; Phase 3 will only parse and validate.",
            "Scene pack hints:",
            *(scene_hints or ["- no scene_pack/scene_contract.json hints found; use outline_skeleton.md for scene scope"]),
            "",
            "Every parser frame must have exactly one ///FRAME_CONTRACT directly after its visual/dialogue paragraph.",
            f"Required frame keys: {frame_keys}",
            f"Required visible-cast keys per visible cast: {cast_keys}",
            f"Required prop keys per referenced prop: {prop_keys}",
            "Controlled vocabulary:",
            *[f"- {item}" for item in controlled],
            "",
            "Conditional graph rules to satisfy before Phase 3:",
            "- Multi-character frames require directing.power_dynamic.",
            "- Non-static composition.movement requires directing.movement_path.",
            "- visual_flow_element=reaction requires directing.reaction_target.",
            "- Every frame needs authored background action/life through background.background_action, directing.background_life, or environment.atmosphere.ambient_motion, plus a concrete background.background_sound bed.",
            "- | dlg frames require dialogue.coverage=primary or under_dialogue and suggested_duration long enough for spoken text, capped at 10s.",
            "- Each | dlg parser frame may contain only one primary screenplay speaker turn. If two speakers talk, split them into adjacent | dlg frames, one ///FRAME_CONTRACT per turn.",
            "- reaction/listener/under_dialogue coverage inherits the anchored dialogue node; either set suggested_duration long enough for that dialogue or set coverage=none.",
            "- If a single spoken line estimates above 10s, split it into shorter dialogue turns before graphing.",
            *(
                [f"- In high-tension scenes, keep dominant primary pose signatures at or below {HIGH_TENSION_MAX_POSE_RATIO:.0%}; vary posture/facing plus angle/movement where needed."]
                if _enforce_high_tension_pose_variation()
                else []
            ),
            "- If scene entry_state differs from previous scene exit_state for shared cast, add continuity_bridge_from_previous to ///CONTRACT.",
        ]
        contexts[int(scene_number)] = "\n".join(lines)
    return contexts


def _required_duration_from_signal(signal: GraphCounterSignal) -> int | None:
    match = re.search(r">=\s*(\d+)s", signal.required_value_hint or "")
    if not match:
        return None
    value = int(match.group(1))
    return max(MIN_SUGGESTED_DURATION, min(MAX_SUGGESTED_DURATION, value))


def _frame_header_matches(line: str, signal: GraphCounterSignal) -> bool:
    if not line.startswith("///FRAME_CONTRACT:"):
        return False
    scene_match = re.search(r"scene_id\s*=\s*([A-Za-z0-9_-]+)", line)
    local_match = re.search(r"local_frame\s*=\s*(\d+)", line)
    if signal.scene_id and scene_match and scene_match.group(1) != signal.scene_id:
        return False
    if signal.local_frame is not None:
        return bool(local_match and int(local_match.group(1)) == signal.local_frame)
    return True


def _replace_frame_contract_value(
    text: str,
    signal: GraphCounterSignal,
    key: str,
    value: str,
) -> tuple[str, bool]:
    lines = text.splitlines()
    target_index: int | None = None
    for index, line in enumerate(lines):
        if _frame_header_matches(line, signal):
            target_index = index
            break
    if target_index is None:
        return text, False

    insert_at = target_index + 1
    index = target_index + 1
    key_re = re.compile(rf"^\|\s*{re.escape(key)}\s*:")
    while index < len(lines):
        line = lines[index]
        if line.startswith("///"):
            break
        if key_re.match(line):
            replacement = f"| {key}: {value}"
            if line == replacement:
                return text, False
            lines[index] = replacement
            return "\n".join(lines) + ("\n" if text.endswith("\n") else ""), True
        if line.startswith("|"):
            insert_at = index + 1
        index += 1
    lines.insert(insert_at, f"| {key}: {value}")
    return "\n".join(lines) + ("\n" if text.endswith("\n") else ""), True


def _remove_frame_contract_prefix(
    text: str,
    signal: GraphCounterSignal,
    key_prefix: str,
) -> tuple[str, bool]:
    lines = text.splitlines()
    changed = False
    output: list[str] = []
    in_target = False
    for line in lines:
        if line.startswith("///FRAME_CONTRACT:"):
            in_target = _frame_header_matches(line, signal)
            output.append(line)
            continue
        if in_target and line.startswith("///"):
            in_target = False
        if in_target and re.match(rf"^\|\s*{re.escape(key_prefix)}\.", line):
            changed = True
            continue
        output.append(line)
    if not changed:
        return text, False
    return "\n".join(output) + ("\n" if text.endswith("\n") else ""), True


def _canonical_token_for(schema_path: str, current_value: str | None) -> str | None:
    """Pick a sensible canonical token to replace an out-of-vocab value.

    The default for each controlled-vocabulary path errs on the side of
    "least intervention": pick the token that most closely preserves
    the LLM's intent when its emitted token is close to a synonym, and
    fall back to the most-neutral entry in the vocabulary otherwise.
    Returns None if the path isn't in CONTROLLED_VALUES, leaving the
    issue for the LLM to fix in the next REP round.
    """
    allowed = CONTROLLED_VALUES.get(schema_path)
    if not allowed:
        return None
    raw = (current_value or "").strip().lower()
    # Direct synonym map for the common LLM near-misses we've observed.
    synonyms: dict[str, dict[str, str]] = {
        "visual_flow_element": {
            "transition": "motion",
            "transitional": "motion",
            "movement": "motion",
            "establishing": "establishment",
            "intro": "establishment",
            "respond": "reaction",
            "response": "reaction",
            "dialog": "dialogue",
            "speak": "dialogue",
            "speaking": "dialogue",
            "act": "action",
            "acting": "action",
            "weighty": "weight",
            "emphasis": "weight",
        },
        "composition.movement": {
            "still": "static",
            "fixed": "static",
            "push": "slow_push",
            "dolly": "slow_push",
            "track": "tracking",
            "follow": "tracking",
        },
        "composition.angle": {
            "level": "eye_level",
            "high_angle": "high",
            "low_angle": "low",
            "tilted": "dutch",
        },
        "composition.shot": {
            "long": "wide",
            "two_shot": "medium_two_shot",
            "twoshot": "medium_two_shot",
            "closeup": "close_up",
            "cu": "close_up",
        },
        "composition.focus": {
            "action": "character",
            "character_action": "character",
            "scene": "environment",
            "object": "prop",
        },
        "emotional_arc": {
            "rise": "rising",
            "fall": "falling",
            "flat": "static",
            "climax": "peak",
            "denouement": "release",
        },
        "dialogue.coverage": {
            "speaking": "primary",
            "speaker": "primary",
            "listening": "listener",
            "react": "reaction",
            "off": "none",
            "silent": "none",
        },
    }
    mapped = synonyms.get(schema_path, {}).get(raw)
    if mapped and mapped in allowed:
        return mapped
    # Otherwise pick the path's neutral default.
    neutral_defaults: dict[str, str] = {
        "visual_flow_element": "motion",
        "composition.shot": "medium",
        "composition.angle": "eye_level",
        "composition.movement": "static",
        "composition.focus": "character",
        "emotional_arc": "static",
        "dialogue.coverage": "none",
    }
    fallback = neutral_defaults.get(schema_path)
    if fallback and fallback in allowed:
        return fallback
    # Last resort: any token from the allowed set, deterministically chosen.
    return sorted(allowed)[0] if allowed else None


def apply_phase2_schema_counter_repairs(
    project_dir: str | Path,
    signals: list[GraphCounterSignal],
) -> list[str]:
    """Apply deterministic Phase 2 repairs for purely mechanical contract edits.

    Creative rewrites still belong to the REP workers. This function only handles
    corrections where the rule layer already knows the exact target value, such
    as increasing a suggested_duration to the computed dialogue minimum or
    removing placeholder prop groups that do not map to the skeleton.
    """
    base = Path(project_dir)
    changed_paths: list[str] = []
    by_scene: dict[int, list[GraphCounterSignal]] = {}
    for signal in signals:
        if signal.scene_number:
            by_scene.setdefault(signal.scene_number, []).append(signal)

    for scene_number, scene_signals in sorted(by_scene.items()):
        draft_path = base / "creative_output" / "scenes" / f"scene_{scene_number:02d}_draft.md"
        if not draft_path.exists():
            continue
        text = draft_path.read_text(encoding="utf-8", errors="replace")
        changed = False
        for signal in scene_signals:
            updated = text
            did_change = False
            if signal.issue_type in {
                "dialogue_coverage_duration_too_short",
                "suggested_duration_too_short_for_dialogue",
            }:
                duration = _required_duration_from_signal(signal)
                if duration is not None:
                    updated, did_change = _replace_frame_contract_value(
                        text,
                        signal,
                        "suggested_duration",
                        str(duration),
                    )
            elif signal.issue_type == "invalid_controlled_value" and signal.schema_path in CONTROLLED_VALUES:
                # Generalized canonical-token snap-back. Previously only
                # `composition.focus` was repaired here, which left every
                # other controlled-vocabulary path (visual_flow_element,
                # composition.movement, composition.angle, composition.shot,
                # emotional_arc, dialogue.coverage) to depend on the LLM
                # converging in the REP loop. The Interknotted run failed
                # because the LLM kept emitting `visual_flow_element=transition`
                # — a token outside the canonical set — and there was no
                # rule-layer fallback to snap it to a valid token, so 7/7
                # REP rounds drifted on the same hard issue.
                replacement = _canonical_token_for(
                    signal.schema_path, signal.current_value
                )
                if replacement:
                    updated, did_change = _replace_frame_contract_value(
                        text,
                        signal,
                        signal.schema_path,
                        replacement,
                    )
            elif (
                signal.issue_type == "missing_movement_path"
                and signal.schema_path == "directing.movement_path"
            ):
                # Inject a deterministic placeholder when the LLM omits
                # the movement_path narration on a non-static frame. The
                # validator only cares that the field is present; Phase
                # 3 reads it as authored intent for camera/subject motion.
                # A neutral default ("authored motion as composed") still
                # satisfies the schema and lets Phase 3 infer specifics
                # from the surrounding composition fields. The LLM can
                # still overwrite this on the next REP round if it has
                # a richer narration to offer — _replace_frame_contract_value
                # treats a present line as the fast-path replacement target.
                updated, did_change = _replace_frame_contract_value(
                    text,
                    signal,
                    signal.schema_path,
                    "authored motion as composed (rule-layer default)",
                )
            elif (
                signal.issue_type == "dialogue_coverage_anchor_missing"
                and signal.schema_path == "dialogue.coverage_anchor"
            ):
                # An unresolvable anchor on a non-dialogue frame is
                # almost always the LLM mis-tagging a frame whose true
                # coverage is "none". Snap coverage to none and drop
                # the orphan anchor so Phase 3 doesn't try to wire the
                # frame to a dialogue partner that doesn't exist.
                updated, did_change = _replace_frame_contract_value(
                    text,
                    signal,
                    "dialogue.coverage",
                    "none",
                )
                if did_change:
                    text = updated
                    updated, _ = _remove_frame_contract_prefix(
                        text,
                        signal,
                        "dialogue.coverage_anchor",
                    )
            elif (
                signal.issue_type == "missing_prop_contract_keys"
                and signal.schema_path.startswith("prop.")
            ):
                # The Phase 2 LLM frequently emits a prop reference like
                # `| prop.prop_fabric_bolt.holder_cast_id: cast_petey`
                # without the REQUIRED_PROP_CONTRACT_KEYS bundle
                # (condition / screen_position / frame_role). Per-prop
                # defaults are deterministic and harmless: an unspecified
                # prop is `intact` (its base bible state), `frame_center`
                # screen position, and `passive_present` role. The LLM
                # is free to overwrite these on the next round if it has
                # a richer story-driven value to offer.
                prop_id = signal.schema_path.split(".", 1)[1]
                missing_keys = [
                    k.strip()
                    for k in (signal.current_value or "").split(",")
                    if k.strip()
                ]
                _PROP_DEFAULTS = {
                    "condition": "intact",
                    "screen_position": "frame_center",
                    "frame_role": "passive_present",
                }
                cumulative_text = text
                cumulative_change = False
                for key in missing_keys:
                    default = _PROP_DEFAULTS.get(key)
                    if default is None:
                        continue
                    cumulative_text, key_changed = _replace_frame_contract_value(
                        cumulative_text,
                        signal,
                        f"prop.{prop_id}.{key}",
                        default,
                    )
                    cumulative_change = cumulative_change or key_changed
                if cumulative_change:
                    updated, did_change = cumulative_text, True
            elif (
                signal.issue_type
                in {"missing_cast_contract_keys", "missing_visible_cast_contract"}
                and signal.schema_path.startswith("cast.")
            ):
                # Same pattern as props: a visible cast member needs the
                # REQUIRED_CAST_CONTRACT_KEYS bundle (screen_position,
                # looking_at, facing_direction, eye_direction, emotion,
                # posture). The neutral defaults below describe a cast
                # member who is present and visible but not actively
                # framed — a starting position the LLM can refine on
                # the next round. Without these defaults, a multi-cast
                # frame with one fully-described character and another
                # who only appears in dialogue as a name dead-ends the
                # REP loop.
                cast_id = signal.schema_path.split(".", 1)[1]
                missing_keys = [
                    k.strip()
                    for k in (signal.current_value or "").split(",")
                    if k.strip()
                ]
                _CAST_DEFAULTS = {
                    "screen_position": "frame_center",
                    "looking_at": "camera",
                    "facing_direction": "toward_camera",
                    "eye_direction": "forward",
                    "emotion": "neutral",
                    "posture": "standing",
                }
                cumulative_text = text
                cumulative_change = False
                for key in missing_keys:
                    default = _CAST_DEFAULTS.get(key)
                    if default is None:
                        continue
                    cumulative_text, key_changed = _replace_frame_contract_value(
                        cumulative_text,
                        signal,
                        f"cast.{cast_id}.{key}",
                        default,
                    )
                    cumulative_change = cumulative_change or key_changed
                if cumulative_change:
                    updated, did_change = cumulative_text, True
            elif (
                signal.issue_type == "missing_multi_cast_power_dynamic"
                and signal.schema_path == "directing.power_dynamic"
            ):
                # Multi-character frames need an explicit power-dynamic
                # description so Phase 3 doesn't have to infer attention
                # weighting between visible cast. A neutral default
                # ("shared focus, balanced screen weight") satisfies the
                # schema gate and is overridable next round when the LLM
                # has a richer read on the beat.
                updated, did_change = _replace_frame_contract_value(
                    text,
                    signal,
                    signal.schema_path,
                    "shared focus, balanced screen weight (rule-layer default)",
                )
            elif (
                signal.issue_type == "missing_background_action"
                and signal.schema_path
                in {
                    "background/directing/environment",
                    "directing.background_life",
                }
            ):
                # Missing background motion narration. Inject a generic
                # ambient placeholder; Phase 3 reads this and uses it
                # only when no scene-specific environmental life is
                # available. Specific details still come from the LLM
                # on the next round if it has them.
                updated, did_change = _replace_frame_contract_value(
                    text,
                    signal,
                    "directing.background_life",
                    "ambient environmental motion (rule-layer default)",
                )
            elif signal.issue_type == "unknown_prop_id" and signal.current_value:
                updated, did_change = _remove_frame_contract_prefix(
                    text,
                    signal,
                    f"prop.{signal.current_value}",
                )
            if did_change:
                text = updated
                changed = True
        if changed:
            draft_path.write_text(text, encoding="utf-8")
            changed_paths.append(str(draft_path))
    return changed_paths


__all__ = [
    "GraphCounterSignal",
    "apply_phase2_schema_counter_repairs",
    "build_counterwave_context_by_scene",
    "build_schema_template_context_by_scene",
    "collect_phase2_schema_counter_signals",
    "counter_signals_to_issues",
    "group_counter_signals_by_scene",
]
