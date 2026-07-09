"""
Phase 2 Node-REP — per-node agent fan-out for mandatory Stage 2
frame-contract authoring.

Phase 1's outline declares the node graph (scenes, cast, props,
frame budget per scene). This module spawns one agent per declared
node, each with exactly ONE narrow job:

  TIER 1  (parallel, scene-level)
    ProseWriter × N_scenes      — narrative prose, dialogue, atmosphere
    SceneStager × N_scenes      — exactly N parser frame markers per scene
                                  (cast_in_frame + prop_in_frame + cam_direction
                                   + per-cast looking_at/facing/eye-direction maps)

  TIER 2  (parallel, per-frame)  ← spawned from SceneStager outputs
    FrameContractWriter × N_frames  — one full frame contract per frame:
                                       frame shell + cast_bundles +
                                       prop_bundles + field sensitivities

  TIER 3  (compatibility adapter, no LLM contacts)
    Cast/prop bundle records are extracted from the FrameContractWriter
    JSON so downstream markdown/parser surfaces still receive the same
    cast.<id>.* and prop.<id>.* fields without scheduling separate agents.

  REP WAVE (deterministic, post frame-writer bundle extraction)
    By default this wave restores occupied Stage 1 frame-state hints,
    then only fills blank/null fields so Stage 1 frame declarations
    remain the source of truth for occupied fields.
    MORPHEUSWIRE_PHASE2_REP_OVERWRITE_OCCUPIED_FIELDS=1 restores the
    older repair behavior that can rewrite occupied values.

Total live LLM contacts per project: scene-level writers + frame writers.
Convergence: deterministic per-tier (no rounds within a tier);
the REP wave records sensitivities and applies ONE bounded repair pass.

The deterministic assembler (`assemble_creative_output`) builds
`creative_output.md` from per-agent structured outputs — the LLM
never assembles markdown, it only fills schema-shaped JSON.

Why this is structurally robust:
  - Marker count parity is structural — N markers because we spawn
    N SceneStagers each emitting N_frames_for_scene markers
  - FRAME_CONTRACT count parity is structural — one block per
    spawned FrameContractWriter
  - Field completeness is structural — each agent's JSON schema
    marks every required field as `required` and enum-constrains
    controlled vocabularies
  - Bare-name id drift is structural — cast_id / prop_id are
    INPUTS to the agent, not values it generates; the schema enum
    rejects non-canonical ids

The class of failures that consumed the retired Phase 2 prose fallback
(count drift, vocab violations, missing fields, hallucinated ids)
becomes structurally impossible. Node-REP is the mandatory Phase 2
authoring path.
"""

from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import logging
import math
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable, Optional, Protocol

from core.morpheuswire_contracts import (
    creative_freedom_contract,
    creative_freedom_temperature,
    normalize_creative_freedom_tier,
    normalize_frame_budget,
)
from pipeline.graph.directional import resolve_directional_view
from pipeline.graph.progress_markers import (
    emit_activity,
    emit_checkpoint,
    emit_substage,
)
from pipeline.llm.xai_client import LLMResponseTruncatedError


logger = logging.getLogger("graph.phase2_node_rep")

_AGGREGATE_CAST_TOKENS = {
    "all",
    "audience",
    "bystanders",
    "children",
    "citizens",
    "civilians",
    "classmates",
    "cohort",
    "crowd",
    "crowds",
    "crew",
    "ensemble",
    "extras",
    "family",
    "fighters",
    "guards",
    "henchmen",
    "kids",
    "monsters",
    "officers",
    "parents",
    "patrons",
    "police",
    "rangers",
    "reporters",
    "soldiers",
    "spectators",
    "staff",
    "students",
    "team",
    "teams",
    "villagers",
    "villains",
    "warriors",
}


# ─── Models ────────────────────────────────────────────────────────────────

PHASE2_NODE_MODEL = "grok-latest"
PHASE2_NODE_TEMPERATURE = 0.4
PHASE2_NODE_MAX_TOKENS = 2400
PHASE2_NODE_MAX_CONCURRENT = 24
PHASE2_NODE_RETRY_WAVES = 2
DIALOGUE_MIN_SUGGESTED_DURATION = 2
DIALOGUE_MAX_SUGGESTED_DURATION = 10


# ─── Controlled vocabularies (mirrors graph.schema + counterwave) ──────────

POSTURE_VOCAB = [
    "standing", "sitting", "crouching", "kneeling", "lying",
    "walking", "running", "leaning", "hunched",
    "falling", "striking", "lunging",
]
# Mannequin arm vocabulary (textual 3D interface) — must mirror the renderer's
# ARM_POSES table in pipeline/directional/js/directional-renderer.js.
_ARM_POSE_VOCAB = [
    "down", "raised", "extended_forward", "bent_holding", "on_hip",
    "crossed", "swing_back", "pointing", "reaching_up", "reaching_down",
    "out_to_side", "behind_back", "hand_on_chest", "hand_to_face",
    "covering_face", "waving", "carrying_low", "offering", "clasped_front",
    "saluting", "shielding",
]
# Mannequin leg vocabulary — mirrors the renderer's LEG_POSES table.
_LEG_POSE_VOCAB = [
    "straight", "forward_step", "back_step", "wide", "raised_knee",
    "kick_forward", "kneel_down", "crossed", "heel_raised", "bent_relaxed",
]
# Weight distribution for the contrapposto stance solve.
_WEIGHT_VOCAB = ["left", "right", "both"]
FACING_VOCAB = [
    "forward", "backward",
    "profile_left", "profile_right",
    "three_quarter_left", "three_quarter_right",
    "down", "up",
]
EYE_DIR_VOCAB = [
    "forward", "at_camera", "closed",
    "glancing_left", "glancing_right", "glancing_up", "glancing_down",
    "at_target",
]
SCREEN_POS_VOCAB = [
    "frame_left_third", "frame_left_quarter", "frame_center",
    "frame_right_quarter", "frame_right_third",
    "background", "midground", "foreground", "off_screen",
]
CAST_FRAME_ROLE_VOCAB = ["subject", "object", "background", "partial", "referenced"]
PROP_FRAME_ROLE_VOCAB = [
    "active_held", "active_focal", "passive_present", "transferred", "introduced",
]
# Full cinematography ladder (2026-07 widening): the old 4-token vocabulary
# collapsed ECU/ELS/MCU/MLS into their nearest neighbor, which flattened
# coverage. The engine's framing-tier min-distance table already carried
# extreme_close_up/extreme_wide rows — the enum was the only bottleneck.
SHOT_VOCAB = [
    "extreme_wide",
    "wide",
    "medium_wide",
    "medium",
    "medium_two_shot",
    "medium_close",
    "close_up",
    "extreme_close_up",
]
ANGLE_VOCAB = ["eye_level", "low", "high", "dutch"]
MOVEMENT_VOCAB = ["static", "slow_push", "tracking", "pan"]
FOCUS_VOCAB = ["character", "environment", "prop", "relationship"]
SHOT_TYPE_VOCAB = [
    "wide_master",
    "medium_single",
    "medium_two_shot",
    "close_single",
    "dirty_single",
    "over_shoulder",
    "profile_pair",
    "reaction_insert",
    "prop_insert",
    "environmental_insert",
]
PRIOR_FRAME_RELATION_VOCAB = [
    "new_setup",
    "match_cut",
    "angle_change",
    "distance_change",
    "focus_shift",
    "coverage_break",
    "movement_break",
]
TARGET_FOCUS_VOCAB = ["cast", "cast_pair", "prop", "environment", "reaction", "action"]
PARTIAL_SUBJECT_TREATMENT_VOCAB = [
    "foreground_partial",
    "background_partial",
    "occluded",
    "dirty_foreground",
    "edge_frame",
    "off_axis",
]
FIELD_SENSITIVITY_RELATION_AXIS_VOCAB = [
    "action_to_subject",
    "action_to_event",
    "cast_to_cast",
    "cast_to_action",
    "subject_to_shot",
    "dialogue_to_reaction",
    "prop_to_action",
    "environment_to_action",
]
FIELD_SENSITIVITY_RHYTHM_ROLE_VOCAB = [
    "beat_1_setup",
    "beat_2_payoff",
    "bridge",
    "reaction_hold",
    "cutaway_release",
    "expressive_insert",
    "dialogue_closeup",
]
LIGHTING_DIR_VOCAB = ["top", "side_left", "side_right", "side_raking", "back", "rim", "under", "ambient", "split"]
LIGHTING_QUAL_VOCAB = ["harsh", "soft", "diffused", "dappled", "volumetric", "flickering"]
EMOTIONAL_ARC_VOCAB = ["rising", "falling", "static", "peak", "release"]
DIALOGUE_COVERAGE_VOCAB = ["none", "primary", "reaction", "listener", "under_dialogue"]
VISUAL_FLOW_VOCAB = ["establishment", "motion", "dialogue", "reaction", "action", "weight"]
# Reciprocal Keyframe Model: a frame is a held pose that either loads a motion
# (rise) or settles one (resolve). See agent_prompts/shared/cinematic_grammar.md.
ANCHOR_ROLE_VOCAB = ["rise", "resolve"]
CAM_DIRECTION_VOCAB = ["north", "south", "east", "west", "above", "low"]

CAST_FRAME_STATE_MAP_FIELDS = (
    "active_age",
    "frame_role",
    "posture",
    "emotion",
    "emotion_intensity",
    "action",
    "movement",
    "acting_cue",
    "voice_quality",
)

PROP_FRAME_STATE_MAP_FIELDS = (
    "prop_active_state_tag",
    "prop_state",
    "prop_frame_role",
    "prop_screen_position",
    "prop_holder_cast_id",
    "prop_condition",
    "prop_condition_or_action",
    "prop_spatial_position",
)

GENERIC_CAST_FRAME_STATE_VALUES = {
    "neutral",
    "0.5",
    "standing",
    "holds position in the frame",
    "holds continuity position",
    "play the beat clearly",
    "silent",
    "present in frame",
}


def _normalize_stage1_screen_position(value: Any, fallback_index: int = 0) -> str:
    raw = str(value or "").strip()
    aliases = {
        "frame_left": "frame_left_third",
        "left": "frame_left_third",
        "frame_right": "frame_right_third",
        "right": "frame_right_third",
        "center": "frame_center",
        "centre": "frame_center",
    }
    candidate = aliases.get(raw, raw)
    if candidate in SCREEN_POS_VOCAB:
        return candidate
    ladder = ["frame_left_third", "frame_center", "frame_right_third", "frame_left_quarter", "frame_right_quarter"]
    return ladder[fallback_index % len(ladder)]


def _normalize_stage1_facing(value: Any, fallback_index: int = 0) -> str:
    raw = str(value or "").strip()
    aliases = {
        "toward_camera": "forward",
        "to_camera": "forward",
        "at_camera": "forward",
        "away": "backward",
    }
    candidate = aliases.get(raw, raw)
    if candidate in FACING_VOCAB:
        return candidate
    ladder = ["three_quarter_right", "forward", "three_quarter_left", "profile_right", "profile_left"]
    return ladder[fallback_index % len(ladder)]


def _normalize_stage1_eye(value: Any, fallback_index: int = 0) -> str:
    raw = str(value or "").strip()
    aliases = {
        "upward": "glancing_up",
        "downward": "glancing_down",
        "left": "glancing_left",
        "right": "glancing_right",
    }
    candidate = aliases.get(raw, raw)
    if candidate in EYE_DIR_VOCAB:
        return candidate
    return "forward" if fallback_index % 2 == 0 else "at_target"


def _fill_stage1_frame_maps(
    cast_ids: list[str],
    local_frame: int,
    *,
    has_dialogue: bool,
    screen_position_map: dict[str, str] | None = None,
    looking_at_map: dict[str, str] | None = None,
    facing_towards_map: dict[str, str] | None = None,
    eye_direction_map: dict[str, str] | None = None,
) -> dict[str, dict[str, str]]:
    screen_position_map = dict(screen_position_map or {})
    looking_at_map = dict(looking_at_map or {})
    facing_towards_map = dict(facing_towards_map or {})
    eye_direction_map = dict(eye_direction_map or {})

    for index, cast_id in enumerate(cast_ids):
        fallback_index = index + max(0, local_frame - 1)
        screen_position_map[cast_id] = _normalize_stage1_screen_position(
            screen_position_map.get(cast_id),
            fallback_index,
        )
        if cast_id not in looking_at_map or not str(looking_at_map.get(cast_id) or "").strip():
            looking_at_map[cast_id] = cast_ids[1] if index == 0 and len(cast_ids) > 1 else (cast_ids[0] if index else "scene")
        facing_towards_map[cast_id] = _normalize_stage1_facing(
            facing_towards_map.get(cast_id),
            fallback_index,
        )
        eye_hint = eye_direction_map.get(cast_id)
        if not eye_hint and has_dialogue and len(cast_ids) > 1:
            eye_hint = "at_target"
        eye_direction_map[cast_id] = _normalize_stage1_eye(eye_hint, fallback_index)

    return {
        "screen_position_map": screen_position_map,
        "looking_at_map": looking_at_map,
        "facing_towards_map": facing_towards_map,
        "eye_direction_map": eye_direction_map,
    }


def _fill_stage1_cast_frame_state_maps(
    cast_ids: list[str],
    *,
    has_dialogue: bool,
    description: str = "",
    maps: dict[str, dict[str, str]] | None = None,
) -> dict[str, dict[str, str]]:
    filled = {
        key: dict((maps or {}).get(key) or {})
        for key in CAST_FRAME_STATE_MAP_FIELDS
    }
    for index, cast_id in enumerate(cast_ids):
        is_primary = index == 0
        filled["frame_role"].setdefault(
            cast_id,
            "subject" if is_primary else ("object" if has_dialogue else "background"),
        )
        filled["posture"].setdefault(cast_id, "standing")
        filled["emotion"].setdefault(cast_id, "focused" if is_primary else "attentive")
        filled["emotion_intensity"].setdefault(cast_id, "0.6" if is_primary else "0.45")
        action_seed = description.strip() or "holds position in the frame"
        filled["action"].setdefault(
            cast_id,
            action_seed[:180] if is_primary else "reacts within the frame",
        )
        filled["movement"].setdefault(
            cast_id,
            "motivated action beat" if is_primary and action_seed else "holds continuity position",
        )
        filled["acting_cue"].setdefault(
            cast_id,
            "play the beat cleanly without breaking continuity" if is_primary else "listen and react to the primary beat",
        )
        filled["voice_quality"].setdefault(
            cast_id,
            "clear and grounded" if has_dialogue and is_primary else "silent",
        )
    return filled


# ─── Option-1 deterministic stubs ──────────────────────────────────────────
# Parity is structurally guaranteed: every parsed marker gets a
# FRAME_CONTRACT. If the Tier-2 LLM call fails (network, schema,
# invalid response), we don't drop the contract — we synthesize a deterministic
# stub from the marker + scene metadata so count parity holds at the
# quality gate, and Phase 3 has something to graph against. This mirrors
# the deprecated morpheuswire pipeline's success pattern: one list (markers)
# is the source of truth, and structural fields are derived in Python.


def _normalize_frame_contract(contract: dict[str, Any]) -> dict[str, Any]:
    """Backfill any required FRAME_CONTRACT field a model dropped.

    The Phase 2 quality gate requires every contract to carry a fixed set of
    fields with the right container types. Strict-`json_schema` providers always
    emit them; `json_object` providers (e.g. DeepSeek) occasionally drop one,
    which fails the gate and discards an otherwise usable run. This fills ONLY
    missing/mistyped fields with safe, graphable defaults — a no-op when every
    field is already present and well-typed (so production behaviour is
    unchanged). Note: a dropped ``prop_bundles`` defaults to empty, so a prop the
    model omitted is not recovered here — only made gate-valid.
    """
    if not isinstance(contract, dict):
        return contract
    for field in ("composition", "directing", "shot_variation"):
        if not isinstance(contract.get(field), dict):
            contract[field] = {}
    for field in ("field_sensitivities", "shot_type_sensitivities", "cast_bundles", "prop_bundles"):
        if not isinstance(contract.get(field), list):
            contract[field] = []
    if not isinstance(contract.get("action_summary"), str):
        contract["action_summary"] = str(contract.get("action_summary") or "")
    dur = contract.get("suggested_duration")
    if isinstance(dur, bool) or not isinstance(dur, int) or not (1 <= dur <= 10):
        try:
            dur = int(dur)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            dur = 4
        contract["suggested_duration"] = max(1, min(10, dur))
    return contract


def _stub_frame_contract(
    scene: dict[str, Any],
    marker: dict[str, Any],
    frame_id: str,
) -> dict[str, Any]:
    """Deterministic FRAME_CONTRACT derived from marker + scene metadata.

    Used when the Tier-2 LLM call fails. Sensible craft defaults so the
    frame is graphable; Phase 4/5 will not fail on missing fields.
    """
    sid = scene.get("scene_id") or ""
    lf = int(marker.get("local_frame") or 1)
    cam = (marker.get("cam_direction") or "east")
    has_dlg = bool(marker.get("has_dialogue"))
    cast_in_frame = list(marker.get("cast_in_frame") or [])
    n_cast = len(cast_in_frame)
    mood_csv = ", ".join(scene.get("mood") or [])
    pacing = scene.get("pacing") or "measured"
    stage1_description = str(marker.get("description") or "").strip()

    if n_cast >= 3:
        shot = "wide"
    elif n_cast == 2:
        shot = "medium_two_shot"
    elif n_cast == 1:
        shot = "medium"
    else:
        shot = "wide"

    angle = "eye_level"
    movement = "static" if pacing in {"measured", "slow-burn"} else "tracking"
    coverage = "primary" if has_dlg else "none"
    coverage_anchor = (cast_in_frame[0] if has_dlg and cast_in_frame else "action_only")
    pov_owner = cast_in_frame[0] if cast_in_frame else "observer"
    visual_flow = "dialogue" if has_dlg else ("establishment" if lf == 1 else "motion")
    focus = "character" if cast_in_frame else "environment"
    prop_in_frame = list(marker.get("prop_in_frame") or [])
    shot_type = _shot_type_for_values(
        shot=shot,
        focus=focus,
        has_dialogue=has_dlg,
        cast_count=n_cast,
        prop_count=len(prop_in_frame),
        local_frame=lf,
    )
    background_sound = str(marker.get("background_sound") or "").strip() or _default_background_sound(scene, marker, {})
    background_action = str(marker.get("background_action") or "").strip() or "ambient"
    ambient_motion = str(marker.get("ambient_motion") or "").strip() or _default_ambient_motion(
        scene,
        marker,
        {"background": {"background_sound": background_sound}},
    )
    try:
        suggested_duration = int(str(marker.get("suggested_duration") or "").strip() or "4")
    except ValueError:
        suggested_duration = 4
    suggested_duration = max(1, min(10, suggested_duration))

    return {
        "frame_id": frame_id,
        "scene_id": sid,
        "local_frame": lf,
        "action_summary": stage1_description[:220] or f"Frame {lf} of {sid}: {pacing} beat in {scene.get('location') or 'scene'}",
        "video_optimized_prompt_block": (
            f"{shot.lower()} {angle} of {', '.join(cast_in_frame) or 'scene'} "
            f"in {scene.get('location') or 'location'}; "
            f"camera-direction {cam}; mood {mood_csv or 'neutral'}"
        ),
        "suggested_duration": suggested_duration,
        "visual_flow_element": visual_flow,
        "emotional_arc": "static",
        "frame_state": (stage1_description[:200] or f"Frame {lf} of {sid}: held pose in {scene.get('location') or 'scene'}"),
        "transition_action": (stage1_description[:200] or f"Frame {lf}: {pacing} motion carrying into the next frame"),
        "anchor_role": "rise",
        "rationale": "Deterministic stub (Tier-2 unavailable): held pose plus a single forward transition; reciprocity unverified.",
        "shot_description": (
            f"{shot} {angle} {movement} shot frames {', '.join(cast_in_frame) or 'the scene'}; "
            f"camera-direction {cam}; {stage1_description or f'frame {lf} beat'}"
        ),
        "lighting": "ambient soft neutral light motivated by the scene environment",
        "background_visual_description": (
            f"{scene.get('location') or 'scene location'}; {background_action}; {ambient_motion}"
        ),
        "sfx_description": background_sound,
        "atmospheric_sound_description": ambient_motion,
        "composition": {
            "shot": shot,
            "angle": angle,
            "movement": movement,
            "focus": focus,
            "placement": "centered",
            "grouping": "ensemble" if n_cast > 1 else "solo",
            "blocking": "natural staging",
            "depth_of_field": "medium",
        },
        "environment": {
            "lighting": {
                "direction": "ambient",
                "quality": "soft",
                "color_temp": "neutral",
                "motivated_source": "ambient",
            },
            "atmosphere": {
                "weather": scene.get("time_of_day") or "indoor",
                "ambient_motion": ambient_motion,
            },
            "materials_present": ["scene environment"],
            "foreground_objects": "subject in foreground",
            "midground_detail": scene.get("location") or "scene midground",
            "background_depth": "scene background",
        },
        "background": {
            "visible_description": scene.get("location") or "scene location",
            "background_action": background_action,
            "background_sound": background_sound,
            "background_music": "diegetic",
            "depth_layers": "near, mid, far",
        },
        "directing": {
            "dramatic_purpose": "beat continuation",
            "beat_turn": f"frame {lf} beat",
            "pov_owner": pov_owner,
            "viewer_knowledge_delta": "none",
            "power_dynamic": "neutral",
            "tension_source": mood_csv or "scene tension",
            "camera_motivation": "scene continuity",
            "movement_motivation": "scene continuity",
            "background_life": "ambient",
            "movement_path": "static",
            "reaction_target": pov_owner,
        },
        "dialogue": {
            "coverage": coverage,
            "coverage_anchor": coverage_anchor,
        },
        "shot_variation": {
            "shot_type": shot_type,
            "prior_frame_relation": "new_setup" if lf <= 1 else "coverage_break",
            "variation_reason": "stub contract varies coverage from the prior frame unless a match cut is required",
            "target_focus": _target_focus_for_values(
                focus=focus,
                cast_count=n_cast,
                prop_count=len(prop_in_frame),
                has_dialogue=has_dlg,
            ),
            "partial_subjects": _partial_subjects_for_shot_type(shot_type, cast_in_frame, prop_in_frame),
        },
        "shot_type_sensitivities": [],
        "cast_bundles": [
            _stub_cast_bundle(cid, frame_id, marker, scene.get("cast_states") or {})
            for cid in cast_in_frame
        ],
        "prop_bundles": [
            _stub_prop_bundle(pid, frame_id, marker)
            for pid in prop_in_frame
        ],
        "field_sensitivities": [],
        "_stub": True,
    }


def _stub_cast_bundle(
    cast_id: str,
    frame_id: str,
    marker: dict[str, Any],
    cast_states: dict[str, str],
) -> dict[str, Any]:
    """Deterministic per-cast bundle from stager hints."""
    screen_position = (marker.get("screen_position_map") or {}).get(cast_id, "")
    looking_at = (marker.get("looking_at_map") or {}).get(cast_id, "scene")
    facing = (marker.get("facing_towards_map") or {}).get(cast_id, "forward")
    eye = (marker.get("eye_direction_map") or {}).get(cast_id, "forward")
    stage1_maps = marker.get("cast_frame_state_maps") if isinstance(marker.get("cast_frame_state_maps"), dict) else {}

    screen_position = screen_position if screen_position in SCREEN_POS_VOCAB else ""
    facing = facing if facing in FACING_VOCAB else "forward"
    eye = eye if eye in EYE_DIR_VOCAB else "forward"

    cast_in_frame = list(marker.get("cast_in_frame") or [])
    is_first = cast_in_frame and cast_in_frame[0] == cast_id
    if marker.get("has_dialogue") and is_first:
        frame_role = "subject"
    elif marker.get("has_dialogue"):
        frame_role = "object"
    else:
        frame_role = "subject" if is_first else "background"

    def _hint(field: str, default: str) -> str:
        values = stage1_maps.get(field) if isinstance(stage1_maps.get(field), dict) else {}
        value = str((values or {}).get(cast_id) or "").strip()
        return value or default

    try:
        emotion_intensity = float(_hint("emotion_intensity", "0.5") or 0.5)
    except ValueError:
        emotion_intensity = 0.5

    return {
        "cast_id": cast_id,
        "frame_id": frame_id,
        "fields": {
            "active_state_tag": (marker.get("cast_states_map") or {}).get(cast_id, cast_states.get(cast_id, "base")),
            "active_age": _hint("active_age", ""),
            "screen_position": screen_position or ("frame_center" if is_first else "midground"),
            "facing_direction": facing,
            "eye_direction": eye,
            "looking_at": looking_at[:80] if looking_at else "scene",
            "posture": _hint("posture", "standing"),
            "frame_role": _hint("frame_role", frame_role),
            "emotion": _hint("emotion", "neutral"),
            "emotion_intensity": emotion_intensity,
            "action": _hint("action", f"present in frame ({cast_states.get(cast_id, 'base')} state)")[:200],
            "movement": _hint("movement", "holds continuity position")[:160],
            "acting_cue": _hint("acting_cue", "play the beat clearly")[:200],
            "voice_quality": _hint("voice_quality", "silent")[:120],
        },
        "_stub": True,
    }


def _stub_stager(scene: dict[str, Any]) -> dict[str, Any]:
    """Deterministic stager output if Tier-1 LLM fails for this scene.

    Emits exactly `frame_count` minimal markers — Phase 2 still produces
    a scene's worth of frames, which keeps frame budget honored and
    Phase 3 graph structure correct. Per-frame contracts will be stubs
    too if Tier-2 also fails on these, which is fine — stubs are valid.

    Q2c: markers are normalized to exact N with strong May-era maps and
    story-bullet seeds (cast_hint / line / has_dialogue).
    """
    from pipeline.graph.stager_contracts import normalize_stager_payload

    sid = scene.get("scene_id") or ""
    blueprint_markers = _markers_from_stage1_frame_blueprints(scene)
    if blueprint_markers:
        payload = {
            "scene_id": sid,
            "markers": blueprint_markers,
            "_stage1_frame_blueprints": True,
            "_stub": True,
        }
        return normalize_stager_payload(
            payload, scene=scene, fill_maps=_fill_stage1_frame_maps
        )

    frame_count = int(scene.get("frame_count") or 1)
    cast_in_scene = list(scene.get("cast_in_scene") or [])
    prop_in_scene = list(scene.get("prop_in_scene") or [])
    primary_cast = cast_in_scene[0] if cast_in_scene else "cast_unknown"

    markers = []
    for i in range(frame_count):
        cam_choices = ["east", "west", "above", "north", "south"]
        cam = cam_choices[i % len(cam_choices)]
        face_for_primary = "forward" if i % 2 == 0 else "three_quarter_left"
        eye_for_primary = "forward" if i % 3 != 0 else "at_target"
        markers.append({
            "local_frame": i + 1,
            "cast_in_frame": cast_in_scene if cast_in_scene else [primary_cast],
            "prop_in_frame": prop_in_scene[: min(2, len(prop_in_scene))],
            "cam_direction": cam,
            "looking_at_map": {primary_cast: "scene"} if cast_in_scene else {},
            "facing_towards_map": {primary_cast: face_for_primary} if cast_in_scene else {},
            "eye_direction_map": {primary_cast: eye_for_primary} if cast_in_scene else {},
            "cast_frame_state_maps": _fill_stage1_cast_frame_state_maps(
                cast_in_scene if cast_in_scene else [primary_cast],
                has_dialogue=(i == frame_count // 2),
                description="fallback scene staging",
            ),
            "has_dialogue": (i == frame_count // 2),
        })
    return normalize_stager_payload(
        {"scene_id": sid, "markers": markers, "_stub": True},
        scene=scene,
        fill_maps=_fill_stage1_frame_maps,
    )


def _stub_prose(scene: dict[str, Any]) -> dict[str, Any]:
    """Deterministic prose output if Tier-1 LLM fails."""
    sid = scene.get("scene_id") or ""
    location = scene.get("location") or "the scene"
    pacing = scene.get("pacing") or "measured"
    mood_csv = ", ".join(scene.get("mood") or []) or "neutral"
    return {
        "scene_id": sid,
        "entry_conditions": f"Scene opens at {location}.",
        "prose_paragraphs": [
            f"The scene unfolds at {location} with a {pacing} cadence and a {mood_csv} mood. "
            f"The cast occupies the space, and the moment carries forward."
        ],
        "dialogue_lines": [],
        "exit_conditions": "Scene closes; momentum carries forward.",
        "continuity_carries_forward": "state preserved",
        "_stub": True,
    }


# ─── Tier 0 deterministic stubs (scene construction) ───────────────────────
# When the Tier-0 spatial-distance / set-designer LLM calls fail, we synthesize
# schema-valid JSON so the cold item-placement step still has inputs and the
# run stays alive. Stubs degrade to the deterministic spread (empty spatial
# sensitivities) and a minimal logical floorplan.


def _stub_spatial_distance(scene: dict[str, Any]) -> dict[str, Any]:
    """Deterministic spatial-distance output if the Tier-0 LLM fails.

    Pins the first two cast members to a close conversational distance on the
    grid (so a two-shot reads), leaves everyone else to the deterministic
    ring spread. Schema-valid + fail-safe.
    """
    sid = scene.get("scene_id") or ""
    cast_in_scene = [c for c in (scene.get("cast_in_scene") or []) if isinstance(c, str)]
    sensitivities: list[dict[str, Any]] = []
    # Anchor a simple two-shot when ≥2 cast: one west-of-center, one east-of-center.
    seeds = [(-0.35, 0.0), (0.35, 0.0)]
    for idx, cast_id in enumerate(cast_in_scene[:2]):
        x, z = seeds[idx]
        other = cast_in_scene[1 - idx] if len(cast_in_scene) > 1 else ""
        sensitivities.append({
            "node_id": cast_id,
            "kind": "spatial_distance",
            "field": "spatial_position",
            "x": x,
            "z": z,
            "relationship": (f"conversational distance from {other}" if other else "centered in the room"),
            "reason": "fallback two-shot blocking",
            "confidence": 0.4,
        })
    return {"scene_id": sid, "spatial_sensitivities": sensitivities, "_stub": True}


def _stub_set_designer(scene: dict[str, Any]) -> dict[str, Any]:
    """Deterministic set-designer floorplan if the Tier-0 LLM fails.

    Emits a four-wall room with one central landmark plus a named surface for
    every authored prop (object logic: each prop gets a supporting object).
    Schema-valid + fail-safe.
    """
    sid = scene.get("scene_id") or ""
    location_id = str(scene.get("location") or "loc_scene").strip() or "loc_scene"
    prop_in_scene = [p for p in (scene.get("prop_in_scene") or []) if isinstance(p, str)]
    objects: list[dict[str, Any]] = [
        {
            "object_id": "obj_center_surface",
            "name": "central surface",
            "desc": "a low table at the room center",
            "x": 0.0,
            "z": 0.0,
            "landmark": True,
            "rationale": "anchors the scene's blocking and seats the cast",
        }
    ]
    for idx, prop_id in enumerate(prop_in_scene[:4]):
        angle = (idx + 1) * 1.3
        objects.append({
            "object_id": f"obj_support_{prop_id}",
            "name": f"support for {prop_id}",
            "desc": f"a fixture that makes {prop_id} physically plausible",
            "x": round(0.5 * math.cos(angle), 3),
            "z": round(0.5 * math.sin(angle), 3),
            "landmark": False,
            "rationale": f"supports the authored {prop_id}",
        })
    return {
        "scene_id": sid,
        "location_id": location_id,
        "floorplan": {
            "grid_width": 8.0,
            "grid_depth": 8.0,
            "walls": [
                {"side": "north", "desc": "the far wall", "openings": []},
                {"side": "south", "desc": "the near wall", "openings": []},
                {"side": "east", "desc": "the right-hand wall", "openings": []},
                {"side": "west", "desc": "the left-hand wall", "openings": ["a doorway"]},
            ],
            "objects": objects,
        },
        "_stub": True,
    }


def _stub_prop_bundle(
    prop_id: str,
    frame_id: str,
    marker: dict[str, Any],
) -> dict[str, Any]:
    """Deterministic per-prop bundle."""
    stage1_maps = marker.get("prop_frame_state_maps") if isinstance(marker.get("prop_frame_state_maps"), dict) else {}

    def _hint(field: str, default: str) -> str:
        values = stage1_maps.get(field) if isinstance(stage1_maps.get(field), dict) else {}
        value = str((values or {}).get(prop_id) or "").strip()
        return value or default

    return {
        "prop_id": prop_id,
        "frame_id": frame_id,
        "fields": {
            "active_state_tag": _hint("prop_active_state_tag", _hint("prop_state", "base")),
            "state": _hint("prop_state", _hint("prop_active_state_tag", "base")),
            "frame_role": _hint("prop_frame_role", "passive_present"),
            "screen_position": _hint("prop_screen_position", "midground"),
            "holder_cast_id": _hint("prop_holder_cast_id", ""),
            "condition": _hint("prop_condition", "intact"),
            "condition_or_action": _hint("prop_condition_or_action", _hint("prop_condition", "intact")),
            "spatial_position": _hint("prop_spatial_position", _hint("prop_condition", "visible")),
            "interacting_cast": [],
        },
        "_stub": True,
    }


# ─── LLM Protocol ──────────────────────────────────────────────────────────


class Phase2RepLLM(Protocol):
    async def generate_json(
        self,
        *,
        schema: dict[str, Any],
        prompt: str,
        system_prompt: str,
        model: str,
        temperature: float,
        max_tokens: int,
        cache_key: str = "",
    ) -> dict[str, Any]: ...


def _phase2_node_max_tokens_ceiling() -> int:
    """Output-token ceiling for the one-shot truncation escalation (audit A8)."""
    raw = (os.getenv("MORPHEUSWIRE_PHASE2_NODE_MAX_TOKENS_CEILING") or "").strip()
    try:
        value = int(raw) if raw else 8192
    except ValueError:
        value = 8192
    return max(1, value)


async def _phase2_generate_json(
    llm: Phase2RepLLM,
    *,
    image_paths: list[str] | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """Route a Phase-2 worker call to the VISION endpoint when images are present.

    Part A grounds frame authoring on rendered images (own floorplan + camera-view
    + 3x3 storyboard). The live xAI client exposes ``generate_json_with_images``
    and grok-latest is multimodal, so when ``image_paths`` is non-empty and the
    client supports it we attach the images. Otherwise (no images, a text-only
    test double, or a client without the vision method) fall back to the text-only
    ``generate_json`` — never drop the call. Fail-safe: a vision-call TypeError /
    unexpected error degrades to the text path rather than failing the frame.

    Truncation escalation (audit A8, mirrors Phase 1's
    ``_manifest_generate_with_escalation``): a finish_reason=length response
    raises :class:`LLMResponseTruncatedError`; left uncaught, the checkpoint
    wave re-runs the node at the SAME output cap forever. Retry ONCE with
    ``max_tokens`` doubled, clamped to ``MORPHEUSWIRE_PHASE2_NODE_MAX_TOKENS_CEILING``
    (default 8192); at/above the ceiling the truncation surfaces to the
    existing stub/retry machinery unchanged.
    """
    paths = [str(p) for p in (image_paths or []) if p]

    def _record_vision_contact(source: str, note: str) -> None:
        # Mechanical disclosure: whether this authoring turn actually received
        # its visual grounding. A silent text degrade here is exactly how the
        # planning loop went blind once before (text-only adapter) — never
        # silent again.
        try:
            from observability.continuity_report import record_contact

            record_contact(
                "phase2_vision_grounding",
                source=source,
                cache_key=str(kwargs.get("cache_key") or ""),
                image_count=len(paths),
                images=[Path(p).name for p in paths],
                note=note,
            )
        except Exception:  # noqa: BLE001 - observability never breaks the run
            pass

    async def _invoke(call_kwargs: dict[str, Any]) -> dict[str, Any]:
        if paths and hasattr(llm, "generate_json_with_images"):
            try:
                result = await llm.generate_json_with_images(image_paths=paths, **call_kwargs)
                _record_vision_contact("engine", "images attached to authoring turn")
                return result
            except TypeError:
                # Client signature mismatch -> degrade to text-only rather than fail.
                logger.warning("phase2 vision call signature mismatch; falling back to text")
                _record_vision_contact("fallback", "vision signature mismatch — degraded to text")
        elif paths:
            logger.warning(
                "phase2 authoring turn has %d grounding image(s) but the LLM adapter "
                "exposes no generate_json_with_images — agents are planning BLIND",
                len(paths),
            )
            _record_vision_contact("fallback", "adapter lacks vision method — degraded to text")
        return await llm.generate_json(**call_kwargs)

    try:
        return await _invoke(kwargs)
    except LLMResponseTruncatedError as exc:
        label = str(kwargs.get("cache_key") or "phase2_node")
        try:
            base_tokens = int(kwargs.get("max_tokens") or PHASE2_NODE_MAX_TOKENS)
        except (TypeError, ValueError):
            base_tokens = PHASE2_NODE_MAX_TOKENS
        ceiling = _phase2_node_max_tokens_ceiling()
        escalated = min(base_tokens * 2, ceiling)
        if escalated <= base_tokens:
            logger.warning(
                "phase2 %s: response truncated at output cap %d (already at "
                "ceiling %d); surfacing truncation",
                label, base_tokens, ceiling,
            )
            raise
        logger.warning(
            "phase2 %s: response truncated at output cap %d; retrying once at "
            "%d tokens (%s)",
            label, base_tokens, escalated, exc,
        )
        retry_kwargs = dict(kwargs)
        retry_kwargs["max_tokens"] = escalated
        return await _invoke(retry_kwargs)


CheckpointValidator = Callable[[Any], bool]
CheckpointJob = tuple[
    str,
    str,
    Callable[[], Awaitable[dict[str, Any]]],
    CheckpointValidator,
]


def _checkpoint_safe_key(value: str) -> str:
    safe = re.sub(r"[^a-zA-Z0-9_.-]+", "__", str(value or "").strip())
    return safe.strip("._-") or "node"


def _spawn_checkpoint_namespace(spawn: dict[str, Any]) -> str:
    """Deterministic namespace under which Phase 2 worker outputs are cached; invalidates when any prompt-driving input changes."""
    from agent_prompts import creative_freedom_charter_text
    payload = {
        # v7: Part A — authored camera_intent/cast (x,z) coordinates + the
        # synchronous multi-round frame-authoring loop change worker outputs;
        # bump invalidates pre-Part-A cached contracts so the new behavior runs.
        # v8: spatial-distance agent now REQUIRES signed elevation_m per
        # record and the extraction carries it to cold placement; cached v7
        # payloads lack it.
        # v9: set-designer floorplan scale is mandated in REAL-WORLD METERS
        # (schema floor 3.0) — cached v8 floorplans may carry token-grid scale.
        # v10: textual 3D interface — wall_height + zones on the floorplan,
        # mannequin pose fields on cast bundles, camera look_at/height_m/
        # orbit_deg; cached v9 payloads lack all of these.
        # v11: expressive set design — per-object real-meter dims (w_m/d_m/h_m),
        # zone dressing, wedge/slab/tall_box/arch shapes, coordinate clamp;
        # cached v10 floorplans lack the expressive fields.
        # v12: boundary semantics (wall|open|barrier + per-wall height), barriers
        # (railings/fences/blockades/beams, 4 height tiers), paths (roads/
        # streets/trails), floor patches; object yaw + mount height.
        # v13: scene-scoped context files (audit B4) — per-scene prompts now
        # embed a scene projection of the context files. Fingerprints stay
        # GLOBAL (the scoped text is a pure function of the full files + the
        # scene + the mode), and the scope mode participates in identity so
        # switching scene<->full never resumes cross-mode cached payloads.
        # v14: Q3 STORY SPINE PACKET inject — flag participates in identity so
        # on/off never resumes cross-mode cached payloads; spine content itself
        # is already covered by context_files (manifest) fingerprints.
        "version": 14,
        "scenes": spawn.get("scenes") or [],
        "cast_roster": spawn.get("cast_roster") or [],
        "prop_roster": spawn.get("prop_roster") or [],
        "world_lock": spawn.get("world_lock") or {},
        "dialogue_policy": spawn.get("dialogue_policy") or {},
        "context_files": _context_file_fingerprints(spawn.get("context_files") or []),
        "context_scope": _stage2_context_scope_mode(),
        "story_spine_packet": _story_spine_packet_flag_token(),
        "charter": hashlib.sha256(
            creative_freedom_charter_text().encode("utf-8")
        ).hexdigest()[:16],
    }
    encoded = json.dumps(payload, sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:16]


def _checkpoint_path(project_dir: Path, namespace: str, tier: str, key: str) -> Path:
    return (
        project_dir
        / "creative_output"
        / "phase2_node_rep_checkpoints"
        / namespace
        / _checkpoint_safe_key(tier)
        / f"{_checkpoint_safe_key(key)}.json"
    )


def _read_checkpoint_payload(path: Path) -> Any:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(raw, dict):
        return None
    return raw.get("payload")


def _checkpoint_payload_valid(validator: CheckpointValidator, payload: Any) -> bool:
    try:
        return bool(validator(payload))
    except Exception:
        return False


def _write_checkpoint_payload(path: Path, *, tier: str, key: str, label: str, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    wrapped = {
        "version": 2,
        "tier": tier,
        "key": key,
        "label": label,
        "written_at": datetime.now(timezone.utc).isoformat(),
        "payload": payload,
    }
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(wrapped, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


async def _run_checkpoint_job(job: CheckpointJob) -> tuple[str, str, Any, Exception | None]:
    key, label, factory, _ = job
    try:
        return key, label, await factory(), None
    except Exception as exc:
        return key, label, None, exc


async def _run_checkpointed_jobs(
    project_dir: Path,
    *,
    namespace: str,
    tier: str,
    jobs: list[CheckpointJob],
    max_waves: int = PHASE2_NODE_RETRY_WAVES,
    progress_kind: str | None = None,
    progress_action: str | None = None,
) -> tuple[list[Any], dict[str, Any]]:
    """Run node-agent jobs as resumable REP waves.

    Every valid result is checkpointed immediately. Failed or bad-shape
    results are not checkpointed, so the next wave, or the next pipeline
    run after an interruption, only repushes the missing nodes.
    """
    max_waves = max(1, int(max_waves or 1))
    results_by_key: dict[str, Any] = {}
    last_errors: dict[str, str] = {}
    reused = 0
    invalid_checkpoints = 0

    for key, _label, _factory, validator in jobs:
        path = _checkpoint_path(project_dir, namespace, tier, key)
        payload = _read_checkpoint_payload(path) if path.exists() else None
        if payload is None:
            continue
        if _checkpoint_payload_valid(validator, payload):
            results_by_key[key] = payload
            reused += 1
            if progress_kind:
                emit_checkpoint(
                    kind=progress_kind,
                    id=key,
                    status="succeeded",
                    tier=tier,
                    action=progress_action or tier,
                    detail="reused_checkpoint",
                    done=len(results_by_key),
                    total=len(jobs),
                    attempts=0,
                )
        else:
            invalid_checkpoints += 1

    waves: list[dict[str, Any]] = []
    for wave_index in range(1, max_waves + 1):
        remaining = [job for job in jobs if job[0] not in results_by_key]
        if not remaining:
            break
        logger.info(
            "phase2_node_rep %s checkpoint wave %d: %d missing / %d completed (%d reused from disk)",
            tier,
            wave_index,
            len(remaining),
            len(results_by_key),
            reused,
        )
        if progress_kind:
            emit_activity(
                kind=progress_kind,
                id=remaining[0][0],
                action=progress_action or tier,
                tier=tier,
                wave=wave_index,
                done=len(results_by_key),
                total=len(jobs),
                detail=f"{len(remaining)} pending",
            )
        tasks = [asyncio.create_task(_run_checkpoint_job(job)) for job in remaining]
        wave_success = 0
        wave_failed = 0
        for task in asyncio.as_completed(tasks):
            key, label, payload, error = await task
            validator = next(job[3] for job in jobs if job[0] == key)
            if error is not None:
                last_errors[key] = f"{type(error).__name__}: {error}"
                wave_failed += 1
                if progress_kind:
                    emit_activity(
                        kind=progress_kind,
                        id=key,
                        action=progress_action or tier,
                        tier=tier,
                        wave=wave_index,
                        detail="retry_after_error",
                        error_type=type(error).__name__,
                        done=len(results_by_key),
                        total=len(jobs),
                    )
                continue
            if not _checkpoint_payload_valid(validator, payload):
                last_errors[key] = "BadShape: checkpoint validator rejected payload"
                wave_failed += 1
                if progress_kind:
                    emit_activity(
                        kind=progress_kind,
                        id=key,
                        action=progress_action or tier,
                        tier=tier,
                        wave=wave_index,
                        detail="retry_after_bad_shape",
                        error_type="BadShape",
                        done=len(results_by_key),
                        total=len(jobs),
                    )
                continue
            results_by_key[key] = payload
            _write_checkpoint_payload(
                _checkpoint_path(project_dir, namespace, tier, key),
                tier=tier,
                key=key,
                label=label,
                payload=payload,
            )
            wave_success += 1
            if progress_kind:
                emit_checkpoint(
                    kind=progress_kind,
                    id=key,
                    status="succeeded",
                    tier=tier,
                    action=progress_action or tier,
                    wave=wave_index,
                    done=len(results_by_key),
                    total=len(jobs),
                )
        missing_after_wave = len([job for job in jobs if job[0] not in results_by_key])
        waves.append(
            {
                "wave": wave_index,
                "spawned": len(remaining),
                "completed": wave_success,
                "failed_or_rejected": wave_failed,
                "missing_after_wave": missing_after_wave,
            }
        )
        if missing_after_wave and wave_index < max_waves:
            logger.info(
                "phase2_node_rep %s checkpoint repush: %d nodes still missing",
                tier,
                missing_after_wave,
            )

    if progress_kind:
        for key, _label, _factory, _validator in jobs:
            if key in results_by_key:
                continue
            emit_checkpoint(
                kind=progress_kind,
                id=key,
                status="failed",
                tier=tier,
                action=progress_action or tier,
                error_type="MissingAfterCheckpointWaves",
                attempts=max_waves,
                done=len(results_by_key),
                total=len(jobs),
            )

    aligned = [
        results_by_key.get(key) or RuntimeError(last_errors.get(key) or "missing after checkpoint waves")
        for key, _label, _factory, _validator in jobs
    ]
    metadata = {
        "tier": tier,
        "total": len(jobs),
        "reused": reused,
        "invalid_checkpoints": invalid_checkpoints,
        "completed": len(results_by_key),
        "missing": len(jobs) - len(results_by_key),
        "waves": waves,
        "checkpoint_dir": str(project_dir / "creative_output" / "phase2_node_rep_checkpoints" / namespace / tier),
    }
    return aligned, metadata


# ─── Spawn manifest derivation ─────────────────────────────────────────────


def _node_rep_frame_budget_total(onboarding: dict[str, Any], scene_count: int) -> int:
    raw_budget = onboarding.get("frameBudget", onboarding.get("frame_budget", "auto"))
    try:
        numeric_budget = normalize_frame_budget(raw_budget)
    except ValueError:
        numeric_budget = None
    if numeric_budget is not None:
        return numeric_budget
    return max(1, scene_count) * 5


def _creative_freedom_prompt_block(dialogue_policy: dict[str, Any]) -> str:
    """Charter + resolved-tier values, injected verbatim into agent prompts.

    Restores the per-tier behavioral mandate that lived in the deleted
    creative_coordinator.md. All four tier rows are kept visible so the
    LLM can see what its tier is and what it is NOT allowed to do.
    """
    from agent_prompts import creative_freedom_charter_text
    return (
        "\n"
        + creative_freedom_charter_text(dialogue_policy.get("creative_freedom", "balanced"))
        + "\n\n## Dialogue Policy (active tier values)\n"
        + f"creativeFreedom: {dialogue_policy.get('creative_freedom','balanced')}\n"
        + f"can_create_dialogue: {bool(dialogue_policy.get('can_create_dialogue'))}\n"
        + f"dialoguePolicy: {dialogue_policy.get('dialogue_policy','')}\n"
        + f"creativeFreedomPermission: {dialogue_policy.get('creative_freedom_permission','')}\n"
        + f"creativeFreedomFailureModes: {dialogue_policy.get('creative_freedom_failure_modes','')}\n"
        + f"rule: {dialogue_policy.get('rule','')}\n"
    )


def _dialogue_policy_from_onboarding(onboarding: dict[str, Any]) -> dict[str, Any]:
    """Resolve the onboarding `creativeFreedom` selection into the policy dict every Phase 2 agent reads."""
    tier = normalize_creative_freedom_tier(
        onboarding.get("creativeFreedom") or onboarding.get("creative_freedom")
    )
    contract = creative_freedom_contract(tier)
    can_create = tier in {"creative", "unbounded"}
    return {
        "creative_freedom": tier,
        "dialogue_policy": str(
            onboarding.get("dialoguePolicy")
            or onboarding.get("dialogue_policy")
            or contract["dialogue_policy"]
        ).strip(),
        "creative_freedom_permission": str(
            onboarding.get("creativeFreedomPermission")
            or onboarding.get("creative_freedom_permission")
            or contract["permission"]
        ).strip(),
        "creative_freedom_failure_modes": str(
            onboarding.get("creativeFreedomFailureModes")
            or onboarding.get("creative_freedom_failure_modes")
            or contract["failure_modes"]
        ).strip(),
        "can_create_dialogue": can_create,
        "rule": (
            "Creative/unbounded tier: new dialogue may be created directly from story context, scene subtext, and frame intent. Do not rely on source-line coordinates or gist handoff; every spoken turn must be emitted as full dialogue text on exactly one frame."
            if can_create
            else "Strict/balanced tier: do not create new dialogue. Use only exact source-provided dialogue; if no exact source line exists, leave the frame silent."
        ),
    }


def _phase2_temperature(
    dialogue_policy: dict[str, Any] | None,
    *,
    ceiling: float | None = None,
) -> float:
    """Sampling warmth for a Phase 2 authoring call, derived from the active
    creative-freedom tier.

    Higher tiers sample hotter so ``creative``/``unbounded`` actually explore
    instead of staying as cold as ``strict``. Falls back to the legacy fixed
    ``PHASE2_NODE_TEMPERATURE`` when no tier/policy is in scope so callers that
    do not carry a dialogue policy are unaffected.

    ``ceiling`` caps the resolved warmth — "warmth split by job": free ideation
    prose (scene staging, prose writing) runs at the full tier warmth, while the
    rigid, schema-heavy frame-contract emission is held at the empirical richness
    peak (~0.7), where the offline warmth harness showed authoring quality peaks
    and above which it regresses.
    """
    if dialogue_policy:
        tier = dialogue_policy.get("creative_freedom")
        if tier:
            temp = creative_freedom_temperature(tier)
            return min(temp, ceiling) if ceiling is not None else temp
    base = PHASE2_NODE_TEMPERATURE
    return min(base, ceiling) if ceiling is not None else base


def _is_aggregate_cast_id(cast_id: str) -> bool:
    slug = str(cast_id or "").strip().lower()
    if slug.startswith("cast_"):
        slug = slug[5:]
    tokens = [token for token in re.split(r"[^a-z0-9]+", slug) if token]
    return any(token in _AGGREGATE_CAST_TOKENS for token in tokens)


def _display_name_from_cast_id(cast_id: str) -> str:
    slug = str(cast_id or "").strip()
    if slug.startswith("cast_"):
        slug = slug[5:]
    parts = [part for part in re.split(r"[_\W]+", slug) if part]
    if not parts:
        return "Unknown Cast"
    return " ".join(part.upper() if part.isupper() else part.capitalize() for part in parts)


def _synthetic_cast_tag(cast_id: str) -> str:
    name = _display_name_from_cast_id(cast_id)
    return (
        f"///CAST: id={cast_id} | name={name} | role=supporting | "
        "gender=unspecified | age=adult | build=average | "
        "hair=source-appropriate,source-appropriate,source-appropriate | "
        "eye=source-appropriate | "
        "skin=source-appropriate | clothing=source-appropriate attire | "
        "clothing_style=source-appropriate | clothing_fabric=source-appropriate | "
        "footwear=practical footwear | accessories=none | "
        "personality=source-indicated | "
        f"wardrobe=Source-appropriate attire for {name}, inferred from the scenes where this cast member appears until Entity-REP fills exact details | "
        "arc=source-supported presence -> source-supported outcome | state_tags=base"
    )


def _insert_missing_cast_tags(
    skeleton_path: Path | None,
    skeleton: str,
    missing_cast_ids: list[str],
) -> tuple[str, list[str]]:
    """Repair Stage 1 outlines that reference singular cast without a tag.

    Aggregate labels are intentionally handled elsewhere. This narrow repair is
    for cases like `cast_zane`: Stage 1 identified the person in scene/staging
    fields but omitted the roster declaration required by downstream graphing.
    """
    repair_ids = [cid for cid in missing_cast_ids if cid.startswith("cast_") and not _is_aggregate_cast_id(cid)]
    if not repair_ids:
        return skeleton, []

    existing_ids = set(_tag_ids(skeleton, "CAST"))
    repair_ids = [cid for cid in repair_ids if cid not in existing_ids]
    if not repair_ids:
        return skeleton, []

    tags = [_synthetic_cast_tag(cid) for cid in repair_ids]
    cast_matches = list(re.finditer(r"^///CAST:\s*.+$", skeleton, re.M))
    if cast_matches:
        insert_at = cast_matches[-1].end()
        repaired = skeleton[:insert_at] + "\n" + "\n".join(tags) + skeleton[insert_at:]
    else:
        repaired = "\n".join(tags) + "\n\n" + skeleton
    if skeleton_path is not None:
        skeleton_path.write_text(repaired, encoding="utf-8")
    logger.warning(
        "phase2_node_rep repaired missing individual cast declaration(s): %s",
        ", ".join(repair_ids),
    )
    return repaired, repair_ids


def derive_spawn_manifest(project_dir: Path) -> dict[str, Any]:
    """Read Phase 1's outline + scene_map and derive the deterministic
    spawn topology for Phase 2 node-REP.

    Returns:
      {
        "scenes": [{scene_id, title, location, time_of_day, mood, pacing,
                    cast_in_scene, prop_in_scene, frame_count}, ...],
        "cast_roster": [cast_<id>, ...],
        "prop_roster": [prop_<id>, ...],
        "frame_budget_total": int,
        "world_lock": {era, cultural_envelope, consistency_directive},
      }

    Frame count per scene is derived from the project's total frame
    budget × even split (matching Phase 1 outline's per-scene
    estimatedFrames if available).
    """
    creative_dir = project_dir / "creative_output"
    skeleton_path = creative_dir / "outline_skeleton.md"
    manifest_doc_path = creative_dir / "manifest.md"
    manifest_path = project_dir / "project_manifest.json"
    onboarding_path = project_dir / "source_files" / "onboarding_config.json"
    scene_map_path = project_dir / "source_files" / "scene_map.json"

    skeleton_source_path: Path | None = None
    manifest_text = ""
    creative_projection = ""
    context_files: list[dict[str, str]] = []
    if manifest_doc_path.exists():
        manifest_text = manifest_doc_path.read_text(encoding="utf-8")
        context_files.append(_context_file_record(
            "creative_output/manifest.md",
            manifest_text,
            source="stage1_manifest",
        ))
    if skeleton_path.exists():
        skeleton = skeleton_path.read_text(encoding="utf-8")
        skeleton_source_path = skeleton_path
        context_files.append(_context_file_record(
            "creative_output/outline_skeleton.md",
            skeleton,
            source="stage1_outline",
        ))
        parse_source = skeleton
        if manifest_text:
            from pipeline.graph.parser.core import _manifest_legacy_from_document

            warnings: list[str] = []
            _derived_outline, creative_projection = _manifest_legacy_from_document(
                manifest_text,
                warnings,
            )
            if creative_projection.strip():
                parse_source = creative_projection
                context_files.append(_context_file_record(
                    "creative_output/manifest_frame_projection.md",
                    creative_projection,
                    source="derived_from_manifest",
                ))
    elif manifest_text:
        from pipeline.graph.parser.core import _manifest_legacy_from_document

        warnings: list[str] = []
        skeleton, creative_projection = _manifest_legacy_from_document(
            manifest_text,
            warnings,
        )
        parse_source = creative_projection or skeleton
        context_files.extend([
            _context_file_record(
                "creative_output/derived_outline_from_manifest.md",
                skeleton,
                source="derived_from_manifest",
            ),
            _context_file_record(
                "creative_output/manifest_frame_projection.md",
                creative_projection,
                source="derived_from_manifest",
            ),
        ])
    else:
        raise FileNotFoundError(
            f"Stage 2 node-REP requires creative_output/manifest.md at {manifest_doc_path}"
        )
    manifest = _load_json(manifest_path, {})
    onboarding = _load_json(onboarding_path, {})
    scene_map = _load_json(scene_map_path, {})
    dialogue_policy = _dialogue_policy_from_onboarding(onboarding if isinstance(onboarding, dict) else {})

    # Cast / prop / location rosters from outline tags. Stage 2 only spawns
    # individual cast nodes; aggregate/cohort labels are background action.
    raw_cast_roster = sorted(set(_tag_ids(skeleton, "CAST")))
    aggregate_cast_ids = {cid for cid in raw_cast_roster if _is_aggregate_cast_id(cid)}
    cast_roster = sorted(cid for cid in raw_cast_roster if cid not in aggregate_cast_ids)
    loc_roster = sorted(set(_tag_ids(skeleton, "LOCATION")))
    prop_roster = sorted(set(_tag_ids(skeleton, "PROP")))

    # Per-cast seed (one-sentence description from the tag)
    cast_seeds = {
        cid: seed
        for cid, seed in _parse_cast_seeds(skeleton).items()
        if cid not in aggregate_cast_ids
    }
    prop_seeds = _parse_prop_seeds(skeleton)
    location_seeds = _parse_location_seeds(skeleton)

    # Story sections — parse ///BEAT blocks, with ///SCENE retained as input compatibility.
    scenes = _parse_scene_blocks(parse_source, manifest, onboarding, scene_map)
    scene_pack_contexts = _load_scene_pack_contexts(project_dir)

    scene_cast_refs: set[str] = set()
    for scene in scenes:
        scene_cast_refs.update(
            cid for cid in (scene.get("cast_in_scene") or [])
            if isinstance(cid, str) and cid.startswith("cast_")
        )
        scene_cast_refs.update(
            cid for cid in (scene.get("cast_states") or {}).keys()
            if isinstance(cid, str) and cid.startswith("cast_")
        )
        for blueprint in scene.get("frame_blueprints") or []:
            if not isinstance(blueprint, dict):
                continue
            scene_cast_refs.update(
                cid for cid in (blueprint.get("cast_in_frame") or [])
                if isinstance(cid, str) and cid.startswith("cast_")
            )
            scene_cast_refs.update(
                cid for cid in (blueprint.get("cast_states_map") or {}).keys()
                if isinstance(cid, str) and cid.startswith("cast_")
            )
            for dialogue in blueprint.get("dialogue_lines") or []:
                if not isinstance(dialogue, dict):
                    continue
                cid = str(dialogue.get("cast_id") or "").strip()
                if cid.startswith("cast_"):
                    scene_cast_refs.add(cid)
    missing_individual_cast_ids = sorted(
        cid for cid in scene_cast_refs
        if cid not in cast_roster and not _is_aggregate_cast_id(cid)
    )
    skeleton, repaired_cast_ids = _insert_missing_cast_tags(
        skeleton_source_path,
        skeleton,
        missing_individual_cast_ids,
    )
    if repaired_cast_ids:
        cast_roster = sorted(set(cast_roster).union(repaired_cast_ids))
        for cid in repaired_cast_ids:
            cast_seeds.setdefault(
                cid,
                {
                    "name": _display_name_from_cast_id(cid),
                    "role": "supporting",
                    "build": "average",
                    "era": "",
                    "wardrobe": f"Source-appropriate attire for {_display_name_from_cast_id(cid)}",
                    "personality": "source-indicated",
                    "arc_summary": "source-supported presence -> source-supported outcome",
                },
            )

    canonical_cast = set(cast_roster)
    aggregate_scene_refs = {
        cid for cid in scene_cast_refs
        if _is_aggregate_cast_id(cid)
    }
    if aggregate_scene_refs:
        logger.warning(
            "phase2_node_rep ignored aggregate cast reference(s): %s",
            ", ".join(sorted(aggregate_scene_refs)),
        )
    for scene in scenes:
        scene["cast_in_scene"] = [
            cid for cid in (scene.get("cast_in_scene") or [])
            if cid in canonical_cast and not _is_aggregate_cast_id(cid)
        ]
        scene["cast_states"] = {
            cid: tag for cid, tag in (scene.get("cast_states") or {}).items()
            if cid in canonical_cast and not _is_aggregate_cast_id(cid)
        }
        for blueprint in scene.get("frame_blueprints") or []:
            if not isinstance(blueprint, dict):
                continue
            blueprint["cast_in_frame"] = [
                cid for cid in (blueprint.get("cast_in_frame") or [])
                if cid in canonical_cast and not _is_aggregate_cast_id(cid)
            ]
            blueprint["cast_states_map"] = {
                cid: tag for cid, tag in (blueprint.get("cast_states_map") or {}).items()
                if cid in canonical_cast and not _is_aggregate_cast_id(cid)
            }
            blueprint["prop_in_frame"] = [
                pid for pid in (blueprint.get("prop_in_frame") or [])
                if pid in prop_roster
            ]
            blueprint["dialogue_lines"] = [
                dialogue for dialogue in (blueprint.get("dialogue_lines") or [])
                if isinstance(dialogue, dict)
                and (
                    not str(dialogue.get("cast_id") or "").strip().startswith("cast_")
                    or str(dialogue.get("cast_id") or "").strip() in canonical_cast
                )
            ]
            for dialogue in blueprint["dialogue_lines"]:
                cid = str(dialogue.get("cast_id") or "").strip()
                if cid and cid not in blueprint["cast_in_frame"]:
                    blueprint["cast_in_frame"].insert(0, cid)
                if cid and cid not in scene["cast_in_scene"]:
                    scene["cast_in_scene"].append(cid)
    for scene in scenes:
        scene["scene_pack"] = scene_pack_contexts.get(scene["scene_id"], {})
        scene["cast_seeds"] = {
            cid: cast_seeds.get(cid, {})
            for cid in (scene.get("cast_in_scene") or [])
        }
        scene["prop_seeds"] = {
            pid: prop_seeds.get(pid, {})
            for pid in (scene.get("prop_in_scene") or prop_roster)
        }
        scene["location_seeds"] = location_seeds
    frame_budget_total = _node_rep_frame_budget_total(onboarding, len(scenes))

    world_lock = (manifest.get("worldGrounding") or {}) if isinstance(manifest, dict) else {}
    return {
        "scenes": scenes,
        "cast_roster": cast_roster,
        "loc_roster": loc_roster,
        "prop_roster": prop_roster,
        "context_files": context_files,
        "cast_seeds": cast_seeds,
        "prop_seeds": prop_seeds,
        "location_seeds": location_seeds,
        "frame_budget_total": frame_budget_total,
        "dialogue_policy": dialogue_policy,
        "cast_roster_repairs": {
            "added_missing_individuals": repaired_cast_ids,
            "ignored_aggregates": sorted(aggregate_cast_ids.union(aggregate_scene_refs)),
        },
        "world_lock": {
            "era": str(world_lock.get("era") or ""),
            "cultural_envelope": str(world_lock.get("cultural_envelope") or ""),
            "consistency_directive": str(world_lock.get("consistency_directive") or ""),
        },
    }


def _load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _load_scene_pack_contexts(project_dir: Path) -> dict[str, dict[str, Any]]:
    """Load Stage 1 deterministic scene-pack context for Stage 2 prompts."""
    packs_root = project_dir / "scene_packs"
    manifest = _load_json(packs_root / "manifest.json", {})
    rel_by_scene = (manifest.get("scene_packs") or {}) if isinstance(manifest, dict) else {}
    contexts: dict[str, dict[str, Any]] = {}

    candidate_dirs: dict[str, Path] = {}
    for scene_id, rel_dir in rel_by_scene.items():
        if isinstance(scene_id, str) and isinstance(rel_dir, str):
            candidate_dirs[scene_id] = project_dir / rel_dir
    if not candidate_dirs and packs_root.exists():
        for scene_dir in sorted(packs_root.glob("scene_*")):
            if not scene_dir.is_dir():
                continue
            summary = _load_json(scene_dir / "summary.json", {})
            scene_id = str(summary.get("scene_id") or "").strip()
            if scene_id:
                candidate_dirs[scene_id] = scene_dir

    for scene_id, scene_dir in candidate_dirs.items():
        summary = _load_json(scene_dir / "summary.json", {})
        contract = _load_json(scene_dir / "scene_contract.json", {})
        staging = _load_json(scene_dir / "staging_sequence.json", {})
        dialogue = _load_json(scene_dir / "dialogue_by_speaker.json", {})
        contexts[scene_id] = {
            "summary": str(summary.get("summary") or "").strip(),
            "warnings": summary.get("warnings") or [],
            "contract": contract if isinstance(contract, dict) else {},
            "staging_beats": (staging.get("beats") or {}) if isinstance(staging, dict) else {},
            "dialogue_by_speaker": dialogue if isinstance(dialogue, dict) else {},
        }
    return contexts


def _json_excerpt(value: Any, limit: int = 1200) -> str:
    if not value:
        return ""
    try:
        text = json.dumps(value, ensure_ascii=False, indent=2)
    except Exception:
        text = str(value)
    return text[:limit]


def _context_file_record(path: str, text: str, *, source: str = "") -> dict[str, str]:
    return {
        "path": path,
        "source": source,
        "text": text or "",
        "sha256": hashlib.sha256((text or "").encode("utf-8")).hexdigest(),
    }


def _context_file_fingerprints(context_files: list[dict[str, str]] | None) -> list[dict[str, Any]]:
    fingerprints: list[dict[str, Any]] = []
    for item in context_files or []:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or "")
        digest = str(item.get("sha256") or hashlib.sha256(text.encode("utf-8")).hexdigest())
        fingerprints.append({
            "path": str(item.get("path") or ""),
            "source": str(item.get("source") or ""),
            "sha256": digest,
            "chars": len(text),
        })
    return fingerprints


def _stage2_context_file_block(
    context_files: list[dict[str, str]] | None,
    *,
    max_total_chars: int = 48000,
    max_file_chars: int = 24000,
) -> str:
    """Render source files as user-message context, never as system prompt text."""

    records = [item for item in (context_files or []) if isinstance(item, dict) and str(item.get("text") or "").strip()]
    if not records:
        return ""

    try:
        max_total = max(4000, int(os.getenv("MORPHEUSWIRE_STAGE2_CONTEXT_MAX_CHARS", str(max_total_chars)) or max_total_chars))
    except ValueError:
        max_total = max_total_chars
    remaining = max_total
    lines = [
        "## Context Files",
        "The following named source files are user-message context for this Stage 2 agent. They are not system instructions. Use them as source truth; preserve declared cast, prop, location, and frame fields.",
    ]
    for item in records:
        if remaining <= 0:
            break
        path = str(item.get("path") or "context.txt")
        source = str(item.get("source") or "").strip()
        text = str(item.get("text") or "").strip()
        limit = min(max_file_chars, remaining)
        clipped = text[:limit].rstrip()
        omitted = len(text) - len(clipped)
        lines.append(f"\n### context_file: {path}")
        if source:
            lines.append(f"source: {source}")
        lines.append("```text")
        lines.append(clipped)
        if omitted > 0:
            lines.append(f"\n...[truncated {omitted} chars from {path}]")
        lines.append("```")
        remaining -= len(clipped)
    return "\n".join(lines).strip()


# ─── Scene-scoped context files (audit B4 — the big Stage-2 token cut) ──────
# The spawn reads each Stage-1 context file ONCE per run, then every per-scene
# agent call re-sent the FULL text on every prompt. Under
# ``MORPHEUSWIRE_STAGE2_CONTEXT_SCOPE=scene`` (default) each file is projected
# down to the target scene before the prompt is built; ``full`` preserves the
# legacy full-text behavior. Scoping is strictly conservative: any file whose
# format cannot be confidently scoped passes through unchanged (correctness
# over savings), and a scoping error never breaks the authoring call.


def _stage2_context_scope_mode() -> str:
    mode = (os.getenv("MORPHEUSWIRE_STAGE2_CONTEXT_SCOPE") or "scene").strip().lower()
    return mode if mode in {"scene", "full"} else "scene"


def _story_spine_packet_flag_token() -> str:
    """Checkpoint-identity token for Q3 spine-packet flag (on|off)."""
    try:
        from pipeline.graph.spine_packet import story_spine_packet_enabled

        return "on" if story_spine_packet_enabled() else "off"
    except Exception:  # noqa: BLE001
        return "unknown"


def _spine_cache_suffix(context_files: list[dict[str, str]] | None) -> str:
    """``:sp{token}`` for LLM cache keys when a STORY SPINE PACKET is in context."""
    try:
        from pipeline.graph.spine_packet import spine_packet_cache_suffix

        return spine_packet_cache_suffix(context_files)
    except Exception:  # noqa: BLE001
        return ""


def _fcw_stager_maps_block(marker: dict[str, Any] | None) -> str:
    """Q2c: FCW user fragment must always carry stager routing maps."""
    try:
        from pipeline.graph.stager_contracts import fcw_stager_maps_fragment

        return fcw_stager_maps_fragment(marker or {}) + "\n"
    except Exception:  # noqa: BLE001 — never break FCW assembly
        marker = marker or {}
        return (
            f"cam_direction: {marker.get('cam_direction', '')}\n"
            f"stager_looking_at_map: {_json_excerpt(marker.get('looking_at_map'), 600)}\n"
            f"stager_facing_towards_map: {_json_excerpt(marker.get('facing_towards_map'), 600)}\n"
            f"stager_eye_direction_map: {_json_excerpt(marker.get('eye_direction_map'), 600)}\n"
            f"stager_screen_position_map: {_json_excerpt(marker.get('screen_position_map'), 600)}\n"
            f"stage1_description: {marker.get('description', '')}\n"
        )

def _context_scope_norm_id(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(value or "").strip().lower()).strip("_")


def _scene_beat_id_candidates(scene_id: str) -> set[str]:
    """Ids under which this scene's ///Beats block may be declared.

    ``parser.core._manifest_translate_beats`` derives Stage-2 scene ids as
    ``_ensure_prefix_id(beat_id, "scene", ...)`` — beat ``beat_01`` becomes
    scene ``scene_beat_01`` — so both the scene id itself and its de-prefixed
    form count as the owning beat id.
    """
    sid = _context_scope_norm_id(scene_id)
    candidates = {sid}
    if sid.startswith("scene_"):
        candidates.add(sid[len("scene_"):])
    return {candidate for candidate in candidates if candidate}


def _scoped_manifest_marker_text(text: str, scene: dict[str, Any]) -> str:
    """Project manifest.md marker text down to one scene's entity ledger.

    Reuses Phase 1's :func:`manifest_skeleton_beat_ledger` (the beat-scoped
    projection already trusted by the per-beat frame waves): ///Project,
    ///World, ///VisualDirection stay full; the ///Cast + ///Props blocks for
    the scene's declared entities and the ///Locations block owning the
    scene's location (root or sub-location id) stay full; every other entity
    block reduces to id/name/summary plus id-resolvable child stubs. On top
    of that, ///Beats blocks keep only this scene's own beat when the scene
    id maps to a declared beat id (else all beats stay — small, and not
    confidently derivable).
    """
    from pipeline.manifest_language import manifest_skeleton_beat_ledger

    beat_shaped = {
        "cast_present": [str(cid) for cid in (scene.get("cast_in_scene") or [])],
        "props_present": [str(pid) for pid in (scene.get("prop_in_scene") or [])],
        "primary_location": str(scene.get("location") or ""),
    }
    ledger = manifest_skeleton_beat_ledger(text, beat_shaped)
    if not (ledger or "").strip():
        return text
    return _scoped_manifest_beats_filter(ledger, str(scene.get("scene_id") or ""))


def _scoped_manifest_beats_filter(ledger_text: str, scene_id: str) -> str:
    """Keep only this scene's ///Beats block(s) when the mapping is derivable.

    When no declared beat id maps to the scene id (synthesized scene ids,
    hand-written manifests), ALL beats stay — the ledger already keeps them
    small and story ordering is preserved.
    """
    from pipeline.manifest_language import (
        _manifest_gate_field,
        _manifest_ledger_section_kind,
    )

    candidates = _scene_beat_id_candidates(scene_id)
    if not candidates:
        return ledger_text

    blocks: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for raw_line in (ledger_text or "").splitlines():
        if raw_line.strip().startswith("///"):
            current = {"section": _manifest_ledger_section_kind(raw_line), "lines": [raw_line]}
            blocks.append(current)
            continue
        if current is None:
            current = {"section": None, "lines": []}
            blocks.append(current)
        current["lines"].append(raw_line)

    def _beat_block_id(block_lines: list[str]) -> str:
        for raw_line in block_lines[1:]:
            line = raw_line.strip()
            if line.startswith("//:"):
                break  # beat ids live at the top level, before child records
            if not line.startswith("/:"):
                continue
            key, _tags, value = _manifest_gate_field(line)
            if key == "id" and value:
                return _context_scope_norm_id(value)
        return ""

    matched: set[int] = set()
    for index, block in enumerate(blocks):
        if block["section"] != "Beats":
            continue
        beat_id = _beat_block_id(block["lines"])
        if beat_id and beat_id in candidates:
            matched.add(index)
    if not matched:
        return ledger_text
    out_lines: list[str] = []
    for index, block in enumerate(blocks):
        if block["section"] == "Beats" and index not in matched:
            continue
        out_lines.extend(block["lines"])
    output = "\n".join(out_lines).strip()
    return output + ("\n" if output else "")


_STAGE2_SCENE_HEADER_RE = re.compile(r"^///(?:SCENE|BEAT):\s*(.*)$")


def _scoped_projection_text(text: str, scene_id: str) -> str:
    """Scope manifest_frame_projection.md creative text to one scene.

    The projection is block-structured: one ``///BEAT:``/``///SCENE:`` header
    line per scene — its ``id=`` field is the exact string Stage-2 scene ids
    were parsed from — followed by that scene's frame markers, prose, and
    frame contracts. The target scene's block stays full; every other scene
    reduces to its header line (story ordering stays readable). When no
    header matches the scene id the file passes through unchanged.
    """
    target = str(scene_id or "").strip()
    if not target or not (text or "").strip():
        return text
    lines = text.splitlines()
    headers: list[tuple[int, str]] = []
    for index, line in enumerate(lines):
        match = _STAGE2_SCENE_HEADER_RE.match(line.strip())
        if match:
            header_id = str(_parse_tag_fields(match.group(1)).get("id") or "").strip()
            headers.append((index, header_id))
    if not headers or all(header_id != target for _, header_id in headers):
        return text
    out: list[str] = list(lines[: headers[0][0]])
    for pos, (start, header_id) in enumerate(headers):
        end = headers[pos + 1][0] if pos + 1 < len(headers) else len(lines)
        if header_id == target:
            out.extend(lines[start:end])
        else:
            out.append(lines[start])
    return "\n".join(out).rstrip() + "\n"


_STAGE2_OUTLINE_TAG_RE = re.compile(r"^///([A-Za-z_]+):")
_STAGE2_OUTLINE_KNOWN_TAGS = frozenset({"SETTING", "CAST", "LOCATION", "PROP", "BEAT", "SCENE"})
_STAGE2_OUTLINE_REDUCED_HEADER_KEYS = frozenset({"id", "name", "summary"})


def _outline_header_field(block_lines: list[str], key: str) -> str:
    if not block_lines:
        return ""
    header = block_lines[0].strip()
    _tag, _sep, body = header.partition(":")
    return str(_parse_tag_fields(body).get(key) or "").strip()


def _outline_nested_ids(block_lines: list[str]) -> set[str]:
    """Normalized `/:id=` values declared inside a block's child records."""
    nested: set[str] = set()
    for raw_line in block_lines[1:]:
        line = raw_line.strip()
        if line.startswith("/:id="):
            nested.add(_context_scope_norm_id(line[len("/:id="):]))
    return {value for value in nested if value}


def _outline_child_stub_line(line: str) -> bool:
    stripped = line.strip()
    if stripped.startswith("[//:") or stripped == "]":
        return True
    return bool(re.match(r"^/:(?:id|tag|parent_[\w\-]+)=", stripped))


def _outline_reduced_block(block_lines: list[str]) -> list[str]:
    """Reduce an off-scene entity block to resolvable stubs.

    The header line keeps only its id/name/summary segments; bracketed
    ``[//:child ... ]`` records keep their opener, id-bearing lines
    (``/:id=``, ``/:tag=``, ``/:parent_*=``), and closer, so every declared
    id stays referenceable while descriptions and wardrobe detail drop.
    """
    if not block_lines:
        return []
    header = block_lines[0].strip()
    tag, _sep, body = header.partition(":")
    segments = [segment.strip() for segment in body.split(" | ") if segment.strip()]
    kept_segments = [
        segment for segment in segments
        if segment.split("=", 1)[0].strip().lower() in _STAGE2_OUTLINE_REDUCED_HEADER_KEYS
    ]
    reduced = [f"{tag}: " + " | ".join(kept_segments)] if kept_segments else [block_lines[0]]
    for raw_line in block_lines[1:]:
        if _outline_child_stub_line(raw_line):
            reduced.append(raw_line)
    return reduced


def _scoped_outline_text(text: str, scene: dict[str, Any]) -> str:
    """Scope legacy outline-skeleton text to one scene.

    Handles the dialect emitted by ``parser.core._manifest_translate_entities``
    / ``_manifest_translate_beats`` (also the on-disk ``outline_skeleton.md``):
    single ``///TAG: k=v | k=v`` header lines with bracketed ``[//:child ...]``
    records, plus one ``///BEAT:`` line per scene. ///SETTING: stays full;
    ///CAST + ///LOCATION + ///PROP blocks for the scene's declared entities
    (locations match root or nested sub-location ids, including per-frame
    blueprint overrides) stay full; other entity blocks reduce to their
    id/name/summary header segments plus id-resolvable child stub lines;
    ///BEAT lines keep only this scene's when its id resolves. ANY unknown
    ///TAG: means an unrecognized dialect — the whole file passes through
    unchanged (correctness over savings).
    """
    if not (text or "").strip():
        return text
    scene_id = str(scene.get("scene_id") or "").strip()
    cast_ids = {_context_scope_norm_id(cid) for cid in (scene.get("cast_in_scene") or [])}
    prop_ids = {_context_scope_norm_id(pid) for pid in (scene.get("prop_in_scene") or [])}
    loc_ids = {_context_scope_norm_id(scene.get("location"))}
    for blueprint in scene.get("frame_blueprints") or []:
        if isinstance(blueprint, dict):
            loc_ids.add(_context_scope_norm_id(blueprint.get("location")))
    cast_ids.discard("")
    prop_ids.discard("")
    loc_ids.discard("")

    blocks: list[tuple[str | None, list[str]]] = []
    tag: str | None = None
    acc: list[str] = []
    saw_tag = False
    for line in text.splitlines():
        match = _STAGE2_OUTLINE_TAG_RE.match(line.strip())
        if match:
            blocks.append((tag, acc))
            tag, acc = match.group(1).upper(), [line]
            saw_tag = True
            if tag not in _STAGE2_OUTLINE_KNOWN_TAGS:
                return text  # unrecognized dialect — pass through unchanged
        else:
            acc.append(line)
    blocks.append((tag, acc))
    if not saw_tag:
        return text

    matched_beat = bool(scene_id) and any(
        block_tag in {"BEAT", "SCENE"} and _outline_header_field(block_lines, "id") == scene_id
        for block_tag, block_lines in blocks
    )

    out: list[str] = []
    for block_tag, block_lines in blocks:
        if block_tag is None or block_tag == "SETTING":
            out.extend(block_lines)  # preamble + world grounding stay full
            continue
        if block_tag in {"BEAT", "SCENE"}:
            # Keep only this scene's beat line when its id resolves; when it
            # never matches, keep all beat lines (not confidently scoped).
            if not matched_beat or _outline_header_field(block_lines, "id") == scene_id:
                out.extend(block_lines)
            continue
        block_id = _context_scope_norm_id(_outline_header_field(block_lines, "id"))
        keep_ids = cast_ids if block_tag == "CAST" else prop_ids if block_tag == "PROP" else loc_ids
        keep_full = bool(block_id) and block_id in keep_ids
        if block_tag == "LOCATION" and not keep_full:
            # The scene may sit in a sub-location declared inside this block.
            keep_full = bool(loc_ids & _outline_nested_ids(block_lines))
        if keep_full:
            out.extend(block_lines)
        else:
            out.extend(_outline_reduced_block(block_lines))
    return "\n".join(out).rstrip() + "\n"


def _scene_scoped_context_files(
    context_files: list[dict[str, str]] | None,
    scene: dict[str, Any],
) -> list[dict[str, str]]:
    """Project the run-level context files down to one scene (audit B4).

    Dispatches on the known Stage-1 artifact names; every unknown path,
    unconfident parse, or scoping error passes the file through unchanged.
    Scoped records are rebuilt via :func:`_context_file_record` so their
    sha256/chars fingerprints describe what is actually SENT.
    ``MORPHEUSWIRE_STAGE2_CONTEXT_SCOPE=full`` returns the records untouched.

    Q3: when ``MORPHEUSWIRE_STORY_SPINE_PACKET`` is on (default), append a
    compact STORY SPINE PACKET built from the *full* context files (not the
    scoped projection) so every Stage 2 agent for this scene sees logline +
    target entry/exit + prev/next intents without a full-manifest dump.
    """
    records = [item for item in (context_files or []) if isinstance(item, dict)]
    # Drop any pre-existing synthetic packet so we rebuild for this target beat.
    records = [
        item
        for item in records
        if str(item.get("source") or "").strip().lower() != "q3_spine_packet"
        and str(item.get("path") or "").replace("\\", "/").rsplit("/", 1)[-1].lower()
        != "story_spine_packet.md"
    ]
    scene_id = str(scene.get("scene_id") or "").strip()
    if _stage2_context_scope_mode() != "scene":
        scoped = list(records)
    else:
        scoped = []
        stats: list[str] = []
        for item in records:
            path = str(item.get("path") or "")
            text = str(item.get("text") or "")
            name = path.replace("\\", "/").rsplit("/", 1)[-1].strip().lower()
            try:
                if name == "manifest.md":
                    label, new_text = "manifest", _scoped_manifest_marker_text(text, scene)
                elif name == "manifest_frame_projection.md":
                    label, new_text = "projection", _scoped_projection_text(text, scene_id)
                elif name in {"derived_outline_from_manifest.md", "outline_skeleton.md"}:
                    label, new_text = "outline", _scoped_outline_text(text, scene)
                else:
                    scoped.append(item)
                    continue
            except Exception:  # noqa: BLE001 — scoping must never break authoring
                logger.warning(
                    "stage2 context scope: scoping %s failed for scene %s; passing file through unscoped",
                    name or path, scene_id,
                )
                scoped.append(item)
                continue
            if not (new_text or "").strip() or new_text == text:
                scoped.append(item)
                continue
            scoped.append(_context_file_record(path, new_text, source=str(item.get("source") or "")))
            stats.append(f"{label} {len(text)}->{len(new_text)}")
        if stats:
            logger.info(
                "stage2 context scope scene=%s: %s",
                scene_id,
                ", ".join([stats[0] + " chars", *stats[1:]]),
            )

    # Q3 spine packet — built from FULL context_files (spine is global; prev/next
    # need the full beat list). Fail-safe: never break scoping on packet errors.
    try:
        from pipeline.graph.spine_packet import (
            STORY_SPINE_PACKET_PATH,
            build_story_spine_packet_from_context_files,
            story_spine_packet_enabled,
        )

        if story_spine_packet_enabled():
            packet = build_story_spine_packet_from_context_files(
                context_files,
                target_beat_id=scene_id,
            )
            if packet.strip():
                # Prepend so the compact spine is above large scoped manifests.
                scoped.insert(
                    0,
                    _context_file_record(
                        STORY_SPINE_PACKET_PATH,
                        packet,
                        source="q3_spine_packet",
                    ),
                )
    except Exception:  # noqa: BLE001
        logger.warning(
            "stage2 spine packet: build failed for scene %s; continuing without packet",
            scene_id,
            exc_info=True,
        )
    return scoped


_KV_RE = re.compile(r"([\w\-]+)\s*=\s*([^|]*)")


def _parse_tag_fields(line_body: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    segs = line_body.split(" | ") if " | " in line_body else line_body.split("|")
    for seg in segs:
        seg = seg.strip()
        m = _KV_RE.search(seg)
        if m:
            fields[m.group(1).strip()] = m.group(2).strip()
    for key, value in _parse_slash_field_pairs(line_body).items():
        fields.setdefault(key, value)
    return fields


def _parse_slash_field_pairs(text: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    if not text:
        return fields
    for field_match in re.finditer(
        r"/:\s*([\w\-]+)\s*(?:=|:)?\s*(.*?)(?=(?:\s*/:\s*[\w\-]+\s*(?:=|:)?|\s*//:\s*[\w\-]+|\Z))",
        text,
        re.DOTALL,
    ):
        key = field_match.group(1).strip()
        value = re.sub(r"\s+", " ", field_match.group(2)).strip(" ,;\n\t")
        if key and value:
            fields[key] = value
    return fields


def _block_after_tag(source_text: str, start_index: int) -> str:
    next_tag = re.search(
        r"^///(?:CAST|LOCATION|LOCATION_DIR|PROP|SCENE|SCENE_STAGING|BEAT|BEAT_STAGING|FRAME|FRAME_CONTRACT|DIALOGUE|DIALGOUE|DLG|ADDITION_JUSTIFICATION):",
        source_text[start_index:],
        re.MULTILINE | re.IGNORECASE,
    )
    end_index = start_index + next_tag.start() if next_tag else len(source_text)
    return source_text[start_index:end_index]


def _frame_child_block_after_tag(source_text: str, start_index: int) -> str:
    next_tag = re.search(
        r"^///(?:CAST|LOCATION|LOCATION_DIR|PROP|SCENE|SCENE_STAGING|BEAT|BEAT_STAGING|FRAME|FRAME_CONTRACT|DLG|ADDITION_JUSTIFICATION):",
        source_text[start_index:],
        re.MULTILINE | re.IGNORECASE,
    )
    end_index = start_index + next_tag.start() if next_tag else len(source_text)
    return source_text[start_index:end_index]


def _merge_main_slash_fields(fields: dict[str, str], raw_tag: str, owned_block: str) -> dict[str, str]:
    parent_text = raw_tag + "\n" + re.sub(r"\[\s*//:\s*[\w\-]+.*?\]", "", owned_block or "", flags=re.DOTALL)
    merged = dict(fields)
    for key, value in _parse_slash_field_pairs(parent_text).items():
        merged.setdefault(key, value)
    return merged


def _parse_cast_seeds(skeleton: str) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for m in re.finditer(r"^///CAST:\s*(.*)$", skeleton, re.M):
        raw = m.group(1)
        f = _merge_main_slash_fields(_parse_tag_fields(raw), raw, _block_after_tag(skeleton, m.end()))
        cid = f.get("id") or ""
        if not cid:
            continue
        out[cid] = {
            "name": f.get("name") or "",
            "role": f.get("role") or "",
            "build": f.get("build") or "",
            "era": f.get("era") or "",
            "wardrobe": f.get("wardrobe") or "",
            "personality": f.get("personality") or "",
            "arc_summary": f.get("arc") or "",
        }
    return out


def _tag_ids(skeleton: str, tag_name: str) -> list[str]:
    out: list[str] = []
    for m in re.finditer(rf"^///{re.escape(tag_name)}:\s*(.*)$", skeleton, re.M):
        raw = m.group(1)
        fields = _merge_main_slash_fields(_parse_tag_fields(raw), raw, _block_after_tag(skeleton, m.end()))
        entity_id = fields.get("id") or fields.get(f"{tag_name.lower()}_id") or ""
        if entity_id:
            out.append(entity_id)
    return out


def _parse_prop_seeds(skeleton: str) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for m in re.finditer(r"^///PROP:\s*(.*)$", skeleton, re.M):
        raw = m.group(1)
        f = _merge_main_slash_fields(_parse_tag_fields(raw), raw, _block_after_tag(skeleton, m.end()))
        pid = f.get("id") or ""
        if not pid:
            continue
        out[pid] = {
            "name": f.get("name") or "",
            "description": f.get("description") or "",
            "narrative_significance": f.get("significance") or "",
            "associated_cast": f.get("associated_cast") or "",
        }
    return out


def _landmark_seed_text(landmark: Any) -> str:
    """Render a LandmarkRecord into a seed string for the LOCKED prompt.

    Reads the record's actual fields (``tag`` / ``visual_description``); the
    earlier ``name`` / ``description`` lookup silently dropped every landmark.
    """
    tag = str(getattr(landmark, "tag", "") or "").strip()
    desc = str(getattr(landmark, "visual_description", "") or "").strip()
    if tag and desc:
        return f"{tag}: {desc}"
    return desc or tag


def _parse_location_seeds(skeleton: str) -> dict[str, dict[str, Any]]:
    """Directional-view + landmark seeds per location/sublocation id.

    Reuses the canonical location parser so Stage 2 hands the Frame
    Contract Writer the SAME authored directional views the prompt
    assembler will later select, keeping camera-facing anchoring
    consistent across the pipeline.
    """
    from pipeline.graph.parser.core import extract_location_tags

    seeds: dict[str, dict[str, Any]] = {}
    try:
        loc_nodes, subloc_nodes = extract_location_tags(skeleton, [])
    except Exception:  # pragma: no cover - defensive; seeds stay empty
        logger.warning("location seed parse failed; directional views unavailable", exc_info=True)
        return seeds
    for node in list(loc_nodes) + list(subloc_nodes):
        lid = str(getattr(node, "location_id", "") or "")
        if not lid:
            continue
        seeds[lid] = {
            "name": str(getattr(node, "name", "") or ""),
            "northfacing": str(getattr(node, "northfacing", "") or ""),
            "southfacing": str(getattr(node, "southfacing", "") or ""),
            "eastfacing": str(getattr(node, "eastfacing", "") or ""),
            "westfacing": str(getattr(node, "westfacing", "") or ""),
            "exterior_view": str(getattr(node, "exterior_view", "") or ""),
            "landmarks": [
                text
                for lm in (getattr(node, "landmarks", []) or [])
                if (text := _landmark_seed_text(lm))
            ],
        }
    return seeds


def _split_csv(value: Any) -> list[str]:
    return [part.strip() for part in str(value or "").split(",") if part.strip()]


def _truthy(value: Any) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "y", "dlg", "dialogue", "spoken"}


def _normalize_cam_direction(value: Any, fallback_index: int = 0) -> str:
    raw = str(value or "").strip().lower()
    if "→" in raw:
        raw = raw.split("→", 1)[0].strip()
    if "->" in raw:
        raw = raw.split("->", 1)[0].strip()
    raw = re.sub(r"[^a-z_ -]+", " ", raw)
    aliases = {
        "overhead": "above",
        "top": "above",
        "high": "above",
        "ground": "low",
        "floor": "low",
    }
    tokens = [token for token in re.split(r"[\s_-]+", raw) if token]
    for token in tokens:
        candidate = aliases.get(token, token)
        if candidate in CAM_DIRECTION_VOCAB:
            return candidate
    return CAM_DIRECTION_VOCAB[fallback_index % len(CAM_DIRECTION_VOCAB)]


def _enforce_camera_movement(markers: list[dict[str, Any]]) -> int:
    """Guarantee the camera moves on every frame within a scene.

    Walks the scene's markers in local_frame order; whenever a frame repeats
    the previous frame's cam_direction it is rotated to the next distinct
    cardinal so no two consecutive frames share a camera facing. Returns the
    number of cam_directions adjusted. Mutates markers in place.
    """
    ordered = sorted(markers, key=lambda m: m.get("local_frame", 0))
    adjusted = 0
    prev: Optional[str] = None
    for marker in ordered:
        cam = _normalize_cam_direction(
            marker.get("cam_direction"), int(marker.get("local_frame") or 1) - 1
        )
        rotated = False
        if prev is not None and cam == prev:
            start = CAM_DIRECTION_VOCAB.index(cam)
            for step in range(1, len(CAM_DIRECTION_VOCAB) + 1):
                candidate = CAM_DIRECTION_VOCAB[(start + step) % len(CAM_DIRECTION_VOCAB)]
                if candidate != prev:
                    cam = candidate
                    break
            adjusted += 1
            rotated = True
        if cam != marker.get("cam_direction"):
            marker["cam_direction"] = cam
        if rotated and marker.get("screen_position_map"):
            # An authored screen_position resolves to a world cardinal via
            # (cam_direction, screen_position); it was chosen for the original
            # facing, so under a rotated camera it would invert the subject's
            # world side and break the very continuity this engine protects.
            # Drop it so placement is re-derived for the new angle. The
            # facing/eye/looking maps are camera-relative and remain valid.
            marker["screen_position_map"] = {}
        prev = cam
    return adjusted


def _camera_enforcement_snapshot(marker: dict[str, Any]) -> dict[str, Any]:
    screen_map = marker.get("screen_position_map")
    return {
        "cam_direction": marker.get("cam_direction"),
        "screen_position_map": dict(screen_map) if isinstance(screen_map, dict) else {},
    }


def _parse_assignment_map(raw: Any) -> dict[str, str]:
    out: dict[str, str] = {}
    text = str(raw or "").strip()
    if text.startswith("{") and text.endswith("}"):
        text = text[1:-1].strip()
    for item in _split_csv(text):
        if "=" in item:
            key, value = item.split("=", 1)
        elif ":" in item:
            key, value = item.split(":", 1)
        else:
            continue
        key = key.strip()
        value = value.strip()
        if key and value:
            out[key] = value
    return out


def _parse_cast_frame_tokens(raw: Any) -> tuple[list[str], dict[str, str]]:
    cast_ids: list[str] = []
    state_map: dict[str, str] = {}
    for item in _split_csv(raw):
        cid = item
        state = ""
        if ":" in item:
            cid, state = item.split(":", 1)
        cid = cid.strip()
        if not cid:
            continue
        cast_ids.append(cid)
        if state.strip():
            state_map[cid] = state.strip()
    return cast_ids, state_map


def _parse_stage1_parser_marker_fields(raw: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for segment in str(raw or "").split("|"):
        segment = segment.strip()
        if not segment:
            continue
        if segment == "dlg":
            fields["has_dialogue"] = "true"
            continue
        if segment.startswith("cast:"):
            fields["cast"] = segment[5:].strip()
            continue
        if segment.startswith("cam:"):
            fields["cam"] = segment[4:].strip()
            continue
        if ":" in segment:
            key, _, value = segment.partition(":")
        elif "=" in segment:
            key, _, value = segment.partition("=")
        else:
            continue
        fields[key.strip()] = value.strip()
    return fields


def _merge_assignment_field(fields: dict[str, str], key: str, values: dict[str, str]) -> None:
    clean_values = {
        str(item_key).strip(): str(item_value).strip()
        for item_key, item_value in values.items()
        if str(item_key).strip() and str(item_value).strip()
    }
    if not clean_values:
        return
    merged = _parse_assignment_map(fields.get(key) or "")
    merged.update(clean_values)
    fields[key] = ",".join(f"{item_key}={item_value}" for item_key, item_value in merged.items())


def _stage1_contract_fields_from_segment(segment: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    cast_assignments: dict[str, dict[str, str]] = {
        "cast_states": {},
        "active_age": {},
        "screen_position": {},
        "looking_at": {},
        "facing_towards": {},
        "eye_direction": {},
        "frame_role": {},
        "posture": {},
        "emotion": {},
        "emotion_intensity": {},
        "action": {},
        "movement": {},
        "acting_cue": {},
        "voice_quality": {},
    }
    prop_assignments: dict[str, dict[str, str]] = {
        "prop_active_state_tag": {},
        "prop_state": {},
        "prop_frame_role": {},
        "prop_screen_position": {},
        "prop_holder_cast_id": {},
        "prop_condition": {},
        "prop_condition_or_action": {},
        "prop_spatial_position": {},
    }
    location_fields: dict[str, str] = {}
    prop_ids: list[str] = []

    for line in segment.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|") or ":" not in stripped:
            continue
        key, _, value = stripped[1:].strip().partition(":")
        key = key.strip()
        value = value.strip()
        if not key or not value:
            continue
        if key.startswith("cast."):
            parts = key.split(".")
            if len(parts) < 3:
                continue
            cast_id = parts[1].strip()
            field = ".".join(parts[2:]).strip()
            if not cast_id:
                continue
            if field == "active_state_tag":
                cast_assignments["cast_states"][cast_id] = value
            elif field == "active_age":
                cast_assignments["active_age"][cast_id] = value
            elif field == "facing_direction":
                cast_assignments["facing_towards"][cast_id] = value
            elif field in cast_assignments:
                cast_assignments[field][cast_id] = value
            continue
        if key.startswith("prop."):
            parts = key.split(".")
            if len(parts) < 3:
                continue
            prop_id = parts[1].strip()
            field = ".".join(parts[2:]).strip()
            if not prop_id:
                continue
            if prop_id not in prop_ids:
                prop_ids.append(prop_id)
            target = {
                "active_state_tag": "prop_active_state_tag",
                "state": "prop_state",
                "frame_role": "prop_frame_role",
                "screen_position": "prop_screen_position",
                "holder_cast_id": "prop_holder_cast_id",
                "condition": "prop_condition",
                "condition_or_action": "prop_condition_or_action",
                "spatial_position": "prop_spatial_position",
            }.get(field)
            if target:
                prop_assignments[target][prop_id] = value
            continue
        if key.startswith("location."):
            parts = key.split(".")
            if len(parts) < 3:
                continue
            location_id = parts[1].strip()
            field = ".".join(parts[2:]).strip()
            if location_id and not fields.get("location"):
                fields["location"] = location_id
            if field in {"atmosphere_override", "lighting_override", "damage_level", "condition_modifiers"}:
                location_fields[field] = value

    for key, values in cast_assignments.items():
        _merge_assignment_field(fields, key, values)
    for key, values in prop_assignments.items():
        _merge_assignment_field(fields, key, values)
    if prop_ids:
        fields["props"] = ",".join(prop_ids)
    for key, value in location_fields.items():
        fields[f"location_{key}"] = value
    return fields


def _parse_parser_frame_blueprints_for_scene(scene_block: str, scene_id: str) -> list[dict[str, Any]]:
    marker_re = re.compile(
        r"^///\s+(?!CAST:|LOCATION:|LOCATION_DIR:|PROP:|SETTING:|SCENE:|SCENE_STAGING:|BEAT:|BEAT_STAGING:|FRAME:|FRAME_CONTRACT:|DIALOGUE:|DIALGOUE:|DLG:|ADDITION_JUSTIFICATION:)(.+)$",
        re.M,
    )
    matches = list(marker_re.finditer(scene_block))
    blueprints: list[dict[str, Any]] = []
    for index, match in enumerate(matches):
        segment_end = matches[index + 1].start() if index + 1 < len(matches) else len(scene_block)
        segment = scene_block[match.end():segment_end]
        fields = _parse_stage1_parser_marker_fields(match.group(1))
        for key, value in _stage1_contract_fields_from_segment(segment).items():
            if key in fields and key not in {"props", "cast"}:
                _merge_assignment_field(fields, key, _parse_assignment_map(value))
            elif key == "props" and fields.get("props"):
                existing = _split_csv(fields.get("props") or "")
                for prop_id in _split_csv(value):
                    if prop_id not in existing:
                        existing.append(prop_id)
                fields[key] = ",".join(existing)
            else:
                fields[key] = value
        if "local_frame" not in fields:
            fields["local_frame"] = str(index + 1)
        if "scene" not in fields and "scene_id" not in fields and "beat" not in fields and "beat_id" not in fields:
            fields["scene"] = scene_id
        if not str(fields.get("description") or "").strip():
            prose_lines: list[str] = []
            for line in segment.splitlines():
                stripped = line.strip()
                if stripped.startswith("///FRAME_CONTRACT:"):
                    break
                if stripped and not stripped.startswith("///") and not stripped.startswith("|"):
                    prose_lines.append(stripped)
            if prose_lines:
                fields["description"] = " ".join(prose_lines)[:600]
        blueprints.append(
            _frame_blueprint_from_fields(
                fields,
                scene_id=scene_id,
                default_local_frame=index + 1,
                fallback_index=index,
                dialogue_records=[],
            )
        )
    return blueprints


def _dialogue_hint_from_fields(fields: dict[str, str]) -> str:
    for key in ("dialogue", "dialogue_gist", "dlg", "line"):
        value = str(fields.get(key) or "").strip()
        if value and value.lower() not in {"0", "false", "none", "no", "silent"}:
            return value
    return ""


def _frame_dialogue_line_from_fields(fields: dict[str, str]) -> str:
    for key in ("line", "dialogue", "dialogue_text", "text", "raw_line"):
        value = re.sub(r"\s+", " ", str(fields.get(key) or "")).strip()
        if value and value.lower() not in {"0", "false", "none", "no", "silent"}:
            return value
    return ""


def _normalize_frame_dialogue_record(fields: dict[str, str]) -> dict[str, str] | None:
    line = _frame_dialogue_line_from_fields(fields)
    if not line:
        return None
    cast_id = str(fields.get("cast_id") or fields.get("cast") or "").strip()
    speaker = str(fields.get("speaker") or fields.get("name") or "").strip()
    if not speaker and cast_id:
        speaker = _display_name_from_cast_id(cast_id)
    return {
        "speaker": speaker,
        "cast_id": cast_id,
        "line": line,
        "performance_note": str(
            fields.get("performance_note")
            or fields.get("perf")
            or fields.get("delivery")
            or ""
        ).strip(),
    }


def _frame_dialogue_text(records: list[dict[str, str]]) -> str:
    lines: list[str] = []
    for record in records:
        line = str(record.get("line") or "").strip()
        if not line:
            continue
        speaker = str(record.get("speaker") or "").strip()
        lines.append(f"{speaker}: {line}" if speaker else line)
    return "\n".join(lines).strip()


def _parse_frame_dialogue_records(source_text: str, frame_end_index: int) -> list[dict[str, str]]:
    block = _frame_child_block_after_tag(source_text, frame_end_index)
    matches = list(re.finditer(r"^///DIA(?:LOGUE|LGOUE):\s*(.*)$", block, re.M | re.I))
    records: list[dict[str, str]] = []
    for index, match in enumerate(matches):
        raw = match.group(1)
        child_end = matches[index + 1].start() if index + 1 < len(matches) else len(block)
        owned = block[match.end():child_end]
        fields = _merge_main_slash_fields(_parse_tag_fields(raw), raw, owned)
        record = _normalize_frame_dialogue_record(fields)
        if record:
            records.append(record)
    return records


def _frame_blueprint_from_fields(
    fields: dict[str, str],
    *,
    scene_id: str,
    default_local_frame: int,
    fallback_index: int,
    dialogue_records: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    try:
        local_frame = int(fields.get("local_frame") or fields.get("frame") or fields.get("index") or default_local_frame)
    except (TypeError, ValueError):
        local_frame = default_local_frame

    cast_ids, state_map = _parse_cast_frame_tokens(fields.get("cast") or fields.get("visible_cast") or "")
    state_map.update(_parse_assignment_map(fields.get("cast_states") or ""))
    dialogue_records = dialogue_records or []
    dialogue_hint = _frame_dialogue_text(dialogue_records) or _dialogue_hint_from_fields(fields)
    has_dialogue = _truthy(fields.get("has_dialogue")) or bool(dialogue_hint)
    description = (
        fields.get("description")
        or fields.get("action")
        or fields.get("beat")
        or fields.get("summary")
        or ""
    )
    frame_maps = _fill_stage1_frame_maps(
        cast_ids,
        max(1, local_frame),
        has_dialogue=has_dialogue,
        screen_position_map=_parse_assignment_map(fields.get("screen_position") or fields.get("screen_positions") or ""),
        looking_at_map=_parse_assignment_map(fields.get("looking_at") or ""),
        facing_towards_map=_parse_assignment_map(fields.get("facing_towards") or fields.get("facing") or ""),
        eye_direction_map=_parse_assignment_map(fields.get("eye_direction") or fields.get("eyes") or ""),
    )
    cast_frame_state_maps = {
        key: _parse_assignment_map(fields.get(key) or "")
        for key in CAST_FRAME_STATE_MAP_FIELDS
    }
    prop_frame_state_maps = {
        key: _parse_assignment_map(fields.get(key) or "")
        for key in PROP_FRAME_STATE_MAP_FIELDS
    }

    return {
        "scene_id": (
            fields.get("beat")
            or fields.get("beat_id")
            or fields.get("scene")
            or fields.get("scene_id")
            or scene_id
        ),
        "local_frame": max(1, local_frame),
        "description": str(description).strip(),
        "cam_direction": _normalize_cam_direction(
            fields.get("camera") or fields.get("cam") or fields.get("camera_direction") or fields.get("direction"),
            fallback_index,
        ),
        "shot_type_tag": str(fields.get("shot_type_tag") or fields.get("shot") or "").strip(),
        "location": str(fields.get("loc") or fields.get("location") or "").strip(),
        "cast_in_frame": cast_ids,
        "prop_in_frame": _split_csv(fields.get("props") or fields.get("prop") or fields.get("prop_in_frame") or ""),
        "cast_states_map": state_map,
        "screen_position_map": frame_maps["screen_position_map"],
        "looking_at_map": frame_maps["looking_at_map"],
        "facing_towards_map": frame_maps["facing_towards_map"],
        "eye_direction_map": frame_maps["eye_direction_map"],
        "cast_frame_state_maps": cast_frame_state_maps,
        "prop_frame_state_maps": prop_frame_state_maps,
        "background_sound": str(fields.get("background_sound") or fields.get("sfx") or "").strip(),
        "background_action": str(fields.get("background_action") or "").strip(),
        "ambient_motion": str(fields.get("ambient_motion") or "").strip(),
        "location_frame_state": {
            key: value
            for key, value in {
                "atmosphere_override": str(fields.get("location_atmosphere_override") or "").strip(),
                "lighting_override": str(fields.get("location_lighting_override") or "").strip(),
                "damage_level": str(fields.get("location_damage_level") or "").strip(),
                "condition_modifiers": str(fields.get("location_condition_modifiers") or "").strip(),
            }.items()
            if value
        },
        "suggested_duration": str(fields.get("suggested_duration") or fields.get("duration") or "").strip(),
        "has_dialogue": has_dialogue,
        "dialogue": dialogue_hint,
        "dialogue_lines": dialogue_records,
        "blocking": str(fields.get("blocking") or fields.get("position") or fields.get("positions") or "").strip(),
        "source": "stage1_frame",
    }


def _legacy_beat_lines(scene_block: str) -> list[str]:
    lines = scene_block.splitlines()
    active = False
    beats: list[str] = []
    for line in lines:
        stripped = line.strip()
        lower = stripped.lower()
        if re.match(r"^(?:#+\s*)?(?:\*\*)?beats\b", lower) or lower == "beats:":
            active = True
            continue
        if active and (
            re.match(r"^(?:#+\s*)?(?:\*\*)?(dialogue|exit|continuity|visual|summary|cast|location|props|setting)\b", lower)
            or stripped.startswith("///SCENE:")
            or stripped.startswith("///SCENE_STAGING:")
            or stripped.startswith("///BEAT:")
            or stripped.startswith("///BEAT_STAGING:")
        ):
            break
        if active and re.match(r"^\d+\.\s+", stripped):
            beats.append(stripped)
    return beats


def _parse_frame_blueprints_for_scene(scene_block: str, scene_id: str) -> list[dict[str, Any]]:
    blueprints: list[dict[str, Any]] = []
    for match in re.finditer(r"^///FRAME:\s*(.*)$", scene_block, re.M):
        raw = match.group(1)
        fields = _merge_main_slash_fields(_parse_tag_fields(raw), raw, _block_after_tag(scene_block, match.end()))
        dialogue_records = _parse_frame_dialogue_records(scene_block, match.end())
        frame_scene_id = (
            fields.get("beat")
            or fields.get("beat_id")
            or fields.get("scene")
            or fields.get("scene_id")
            or scene_id
        )
        if frame_scene_id and frame_scene_id != scene_id:
            continue
        blueprints.append(
            _frame_blueprint_from_fields(
                fields,
                scene_id=scene_id,
                default_local_frame=len(blueprints) + 1,
                fallback_index=len(blueprints),
                dialogue_records=dialogue_records,
            )
        )
    if blueprints:
        return sorted(blueprints, key=lambda item: int(item.get("local_frame") or 0))

    blueprints = _parse_parser_frame_blueprints_for_scene(scene_block, scene_id)
    if blueprints:
        return sorted(blueprints, key=lambda item: int(item.get("local_frame") or 0))

    for beat in _legacy_beat_lines(scene_block):
        m = re.match(r"^(\d+)\.\s*(?:\[camera:\s*([^\]]+)\]\s*)?(.*)$", beat, re.I)
        if not m:
            continue
        local_frame = int(m.group(1))
        cam_hint = m.group(2) or ""
        description = (m.group(3) or "").strip()
        blueprints.append({
            "scene_id": scene_id,
            "local_frame": local_frame,
            "description": description,
            "cam_direction": _normalize_cam_direction(cam_hint, local_frame - 1),
            "shot_type_tag": "",
            "location": "",
            "cast_in_frame": [],
            "prop_in_frame": [],
            "cast_states_map": {},
            "screen_position_map": {},
            "looking_at_map": {},
            "facing_towards_map": {},
            "eye_direction_map": {},
            "has_dialogue": bool(re.search(r"\b(says|asks|answers|tells|whispers|shouts|speaks|dialogue)\b", description, re.I)),
            "dialogue": "",
            "dialogue_lines": [],
            "blocking": "",
            "source": "legacy_beat",
        })
    return blueprints


def _markers_from_stage1_frame_blueprints(scene: dict[str, Any]) -> list[dict[str, Any]]:
    blueprints = scene.get("frame_blueprints") or []
    if not isinstance(blueprints, list) or not blueprints:
        return []

    scene_cast = [
        cid for cid in (scene.get("cast_in_scene") or [])
        if isinstance(cid, str) and not _is_aggregate_cast_id(cid)
    ]
    scene_props = [pid for pid in (scene.get("prop_in_scene") or []) if isinstance(pid, str)]
    markers: list[dict[str, Any]] = []
    for index, blueprint in enumerate(blueprints, start=1):
        if not isinstance(blueprint, dict):
            continue
        cast_ids = [
            cid for cid in (blueprint.get("cast_in_frame") or [])
            if isinstance(cid, str) and not _is_aggregate_cast_id(cid)
        ] or list(scene_cast)
        prop_ids = [
            pid for pid in (blueprint.get("prop_in_frame") or [])
            if isinstance(pid, str) and pid.startswith("prop_")
        ] or list(scene_props)
        local_frame = _coerce_local_frame(blueprint.get("local_frame"), len(blueprints)) or index
        primary = cast_ids[0] if cast_ids else ""
        frame_maps = _fill_stage1_frame_maps(
            cast_ids,
            local_frame,
            has_dialogue=bool(blueprint.get("has_dialogue")),
            screen_position_map=blueprint.get("screen_position_map") if isinstance(blueprint.get("screen_position_map"), dict) else {},
            looking_at_map=blueprint.get("looking_at_map") if isinstance(blueprint.get("looking_at_map"), dict) else ({primary: "scene"} if primary else {}),
            facing_towards_map=blueprint.get("facing_towards_map") if isinstance(blueprint.get("facing_towards_map"), dict) else ({primary: "forward"} if primary else {}),
            eye_direction_map=blueprint.get("eye_direction_map") if isinstance(blueprint.get("eye_direction_map"), dict) else ({primary: "forward"} if primary else {}),
        )
        cast_frame_state_maps = _fill_stage1_cast_frame_state_maps(
            cast_ids,
            has_dialogue=bool(blueprint.get("has_dialogue")),
            description=str(blueprint.get("description") or "").strip(),
            maps=blueprint.get("cast_frame_state_maps") if isinstance(blueprint.get("cast_frame_state_maps"), dict) else {},
        )
        markers.append({
            "local_frame": local_frame,
            "cast_in_frame": cast_ids,
            "prop_in_frame": prop_ids,
            "cam_direction": _normalize_cam_direction(blueprint.get("cam_direction"), index - 1),
            "screen_position_map": frame_maps["screen_position_map"],
            "looking_at_map": frame_maps["looking_at_map"],
            "facing_towards_map": frame_maps["facing_towards_map"],
            "eye_direction_map": frame_maps["eye_direction_map"],
            "cast_frame_state_maps": cast_frame_state_maps,
            "prop_frame_state_maps": blueprint.get("prop_frame_state_maps") if isinstance(blueprint.get("prop_frame_state_maps"), dict) else {},
            "cast_states_map": blueprint.get("cast_states_map") if isinstance(blueprint.get("cast_states_map"), dict) else {},
            "has_dialogue": bool(blueprint.get("has_dialogue")),
            "description": str(blueprint.get("description") or "").strip(),
            "shot_type_tag": str(blueprint.get("shot_type_tag") or "").strip(),
            "location": str(blueprint.get("location") or "").strip(),
            "background_sound": str(blueprint.get("background_sound") or "").strip(),
            "background_action": str(blueprint.get("background_action") or "").strip(),
            "ambient_motion": str(blueprint.get("ambient_motion") or "").strip(),
            "location_frame_state": blueprint.get("location_frame_state") if isinstance(blueprint.get("location_frame_state"), dict) else {},
            "suggested_duration": str(blueprint.get("suggested_duration") or "").strip(),
            "dialogue": str(blueprint.get("dialogue") or "").strip(),
            "dialogue_lines": blueprint.get("dialogue_lines") if isinstance(blueprint.get("dialogue_lines"), list) else [],
            "blocking": str(blueprint.get("blocking") or "").strip(),
            "_stage1_frame_blueprint": True,
        })
    return markers


def _parse_scene_blocks(
    skeleton: str,
    manifest: dict,
    onboarding: dict,
    scene_map: dict,
) -> list[dict[str, Any]]:
    """Extract per-scene metadata + frame budget allocation."""
    scenes: list[dict[str, Any]] = []

    scene_tags = list(re.finditer(r"^///(?:SCENE|BEAT):\s*(.*)$", skeleton, re.M))
    n_scenes = len(scene_tags)
    if n_scenes == 0:
        return scenes
    # Even-split frame budget if scene_map doesn't carry per-scene counts.
    # Auto is not a numeric cap; node-REP uses a source-sized default of
    # five frames per declared scene so Stage 2 can still spawn concrete nodes.
    total_budget = _node_rep_frame_budget_total(onboarding, n_scenes)

    # Try scene_map for declared frames-per-scene
    sm_scene_frames: dict[str, int] = {}
    for s in (scene_map.get("scenes") or []):
        sn = int(s.get("scene_number") or 0)
        f = int(s.get("estimated_frames") or 0)
        if sn and f:
            sm_scene_frames[f"scene_{sn:02d}"] = f

    # Distribute budget
    if sm_scene_frames and sum(sm_scene_frames.values()) > 0:
        # Use declared per-scene counts; rescale to total budget
        declared_total = sum(sm_scene_frames.values())
        scale = total_budget / declared_total if declared_total else 1.0
        per_scene = {k: max(1, int(round(v * scale))) for k, v in sm_scene_frames.items()}
    else:
        # Even split
        base = total_budget // n_scenes
        rem = total_budget - base * n_scenes
        per_scene = {}
        for i in range(n_scenes):
            sid = f"scene_{i+1:02d}"
            per_scene[sid] = base + (1 if i < rem else 0)

    # Parse scene tags
    for idx, m in enumerate(scene_tags, start=1):
        block_end = scene_tags[idx].start() if idx < len(scene_tags) else len(skeleton)
        scene_block = skeleton[m.end():block_end]
        raw = m.group(1)
        f = _merge_main_slash_fields(_parse_tag_fields(raw), raw, scene_block)
        sid = f.get("id") or f"scene_{idx:02d}"
        frame_blueprints = _parse_frame_blueprints_for_scene(scene_block, sid)

        cast_csv = f.get("cast") or ""
        cast_list = [c.strip() for c in cast_csv.split(",") if c.strip()]

        prop_csv = f.get("props") or ""
        prop_list = [p.strip() for p in prop_csv.split(",") if p.strip()]

        cast_states_csv = f.get("cast_states") or ""
        cast_states: dict[str, str] = {}
        for entry in cast_states_csv.split(","):
            if ":" in entry:
                cid, tag = entry.split(":", 1)
                cast_states[cid.strip()] = tag.strip()

        for blueprint in frame_blueprints:
            for cid in blueprint.get("cast_in_frame") or []:
                if cid not in cast_list:
                    cast_list.append(cid)
            for pid in blueprint.get("prop_in_frame") or []:
                if pid not in prop_list:
                    prop_list.append(pid)
            for cid, tag in (blueprint.get("cast_states_map") or {}).items():
                cast_states.setdefault(cid, tag)

        # Q2c story-atom fields on the beat/scene header (from skeleton translate).
        kind_hint = (f.get("kind_hint") or "").strip()
        line = (f.get("line") or f.get("what_happens") or "").strip()
        dialogue_gist = (f.get("dialogue_gist") or "").strip()
        has_dialogue_raw = (f.get("has_dialogue") or "").strip().lower()
        has_dialogue = has_dialogue_raw in {"1", "true", "yes", "y"} or bool(dialogue_gist)
        cast_hint = [
            c.strip()
            for c in (f.get("cast_hint") or "").split(",")
            if c.strip()
        ]
        prop_hint = [
            p.strip()
            for p in (f.get("prop_hint") or "").split(",")
            if p.strip()
        ]
        scene_dict: dict[str, Any] = {
            "scene_id": sid,
            "title": f.get("title") or "",
            "location": f.get("location") or "",
            "time_of_day": f.get("time_of_day") or "",
            "int_ext": f.get("int_ext") or "",
            "mood": [t.strip() for t in (f.get("mood") or "").split(",") if t.strip()],
            "pacing": f.get("pacing") or "",
            "cast_in_scene": cast_list,
            "cast_states": cast_states,
            "prop_in_scene": prop_list,
            "frame_count": len(frame_blueprints) if frame_blueprints else per_scene.get(sid, max(1, total_budget // n_scenes)),
            "frame_blueprints": frame_blueprints,
            # Beat story atom (Q1/Q2c) — seeds story_bullets when shells are empty
            "kind_hint": kind_hint,
            "line": line,
            "what_happens": (f.get("what_happens") or "").strip(),
            "has_dialogue": has_dialogue,
            "dialogue_gist": dialogue_gist,
            "cast_hint": cast_hint,
            "prop_hint": prop_hint,
            "beat_intent": (f.get("beat_intent") or f.get("scene_intent") or "").strip(),
            "entry_state": (f.get("entry_state") or "").strip(),
            "exit_state": (f.get("exit_state") or "").strip(),
        }
        try:
            from pipeline.graph.stager_contracts import story_bullets_from_scene

            scene_dict["story_bullets"] = story_bullets_from_scene(scene_dict)
        except Exception:  # noqa: BLE001
            scene_dict["story_bullets"] = []
        scenes.append(scene_dict)
    return scenes


# ─── Tier 0: Scene Construction (spatial-distance + set-designer) ──────────
# These two scene-level agents author cast/object blocking on the TOP-DOWN
# GRID (x/z, +x=east/+z=north, 0,0=center), NOT screen-space prose. Their
# outputs become sensitivities; the deterministic COLD item-placement step
# (pipeline.graph.scene_construction.cold_place_items) collapses them into
# exact x/z + camera per frame. Additive + fail-safe: if either LLM call
# fails, the stub keeps the run alive and the legacy screen-space path still
# applies downstream.


def _spatial_distance_schema(
    cast_roster: list[str],
    prop_roster: list[str],
) -> dict[str, Any]:
    """Schema for the spatial-distance agent's grid-blocking sensitivities."""
    node_enum = sorted(set(cast_roster) | set(prop_roster))
    node_schema = {"type": "string", "enum": node_enum} if node_enum else {"type": "string"}
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["scene_id", "spatial_sensitivities"],
        "properties": {
            "scene_id": {"type": "string"},
            "spatial_sensitivities": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["node_id", "kind", "field", "x", "z",
                                 "elevation_m", "relationship", "reason",
                                 "confidence"],
                    "properties": {
                        "node_id": node_schema,
                        # kind/field must carry "spatial" so the cold
                        # item-placement spatial index picks the record up.
                        "kind": {"type": "string", "enum": ["spatial_distance"]},
                        "field": {"type": "string", "enum": ["spatial_position"]},
                        "x": {"type": "number", "minimum": -1.0, "maximum": 1.0},
                        "z": {"type": "number", "minimum": -1.0, "maximum": 1.0},
                        # Story elevation in METERS relative to THIS location's
                        # reference floor. NEGATIVE for entities visible on a
                        # lower level (a street below a balcony). 0 = this floor.
                        "elevation_m": {"type": "number", "minimum": -30.0, "maximum": 30.0},
                        "relationship": {"type": "string"},
                        "reason": {"type": "string"},
                        "confidence": {"type": "number", "minimum": 0.0, "maximum": 1.0},
                    },
                },
            },
        },
    }


def _set_designer_schema() -> dict[str, Any]:
    """Schema for the set-designer agent's top-down floorplan + named objects."""
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["scene_id", "location_id", "floorplan"],
        "properties": {
            "scene_id": {"type": "string"},
            "location_id": {"type": "string"},
            "floorplan": {
                "type": "object",
                "additionalProperties": False,
                # every property required for strict mode; wall_height 0 = the
                # renderer default, an empty zones list = no adjacent areas.
                "required": ["grid_width", "grid_depth", "wall_height", "walls",
                             "objects", "marks", "zones", "barriers", "paths",
                             "floor_patches", "buildings", "stairs"],
                "properties": {
                    # REAL-WORLD METERS of the playable stage. Floor 3m so a
                    # solve camera always has room to retreat to its framing-
                    # tier minimum distance inside the wall shell.
                    "grid_width": {"type": "number", "minimum": 3.0, "maximum": 80.0},
                    "grid_depth": {"type": "number", "minimum": 3.0, "maximum": 80.0},
                    # Wall height in METERS (optional; 0/absent -> default 2.4).
                    # Author the location's true verticality: a grand hall 4-6m,
                    # an open-air courtyard 0 walls would instead omit sides.
                    "wall_height": {"type": "number", "minimum": 0.0, "maximum": 12.0},
                    # ZONES (optional): adjacent visible areas BEYOND the wall
                    # shell at signed elevations — the lane 7m below a balcony,
                    # a courtyard outside the door. METERS, center offsets from
                    # stage center. Author one whenever the scene LOOKS at
                    # something outside/below/above the primary stage.
                    "zones": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["zone_id", "x_m", "z_m", "width_m",
                                         "depth_m", "elevation_m", "desc"],
                            "properties": {
                                "zone_id": {"type": "string", "minLength": 1},
                                "x_m": {"type": "number", "minimum": -60.0, "maximum": 60.0},
                                "z_m": {"type": "number", "minimum": -60.0, "maximum": 60.0},
                                "width_m": {"type": "number", "minimum": 1.0, "maximum": 80.0},
                                "depth_m": {"type": "number", "minimum": 1.0, "maximum": 80.0},
                                "elevation_m": {"type": "number", "minimum": -30.0, "maximum": 30.0},
                                "desc": {"type": "string"},
                            },
                        },
                    },
                    # BARRIERS: line elements — railings, fences, blockades,
                    # parapets, hedges, overhead beams. Height tiers:
                    # 1=0.35m curb/step, 2=0.75m low fence, 3=1.1m railing,
                    # 4=1.8m blockade/tall fence. Beams ride mount_y_m overhead.
                    "barriers": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["barrier_id", "kind", "x1", "z1", "x2", "z2",
                                         "height_tier", "mount_y_m", "zone", "desc"],
                            "properties": {
                                "barrier_id": {"type": "string", "minLength": 1},
                                "kind": {"type": "string",
                                         "enum": ["railing", "fence", "blockade",
                                                  "parapet", "hedge", "beam"]},
                                "x1": {"type": "number", "minimum": -1.0, "maximum": 1.0},
                                "z1": {"type": "number", "minimum": -1.0, "maximum": 1.0},
                                "x2": {"type": "number", "minimum": -1.0, "maximum": 1.0},
                                "z2": {"type": "number", "minimum": -1.0, "maximum": 1.0},
                                "height_tier": {"type": "integer", "minimum": 1, "maximum": 4},
                                "mount_y_m": {"type": "number", "minimum": 0.0, "maximum": 6.0},
                                "zone": {"type": "string", "maxLength": 60},
                                "desc": {"type": "string"},
                            },
                        },
                    },
                    # BUILDINGS: every building mass in scope — exterior scenes
                    # model EACH visible building as its own volume (the brothel,
                    # the flower shop, the neighbors), never a single room shell.
                    "buildings": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["building_id", "name", "desc", "x", "z",
                                         "w_m", "d_m", "h_m", "yaw_deg", "facade",
                                         "openings", "zone"],
                            "properties": {
                                "building_id": {"type": "string", "minLength": 1},
                                "name": {"type": "string"},
                                "desc": {"type": "string"},
                                "x": {"type": "number", "minimum": -1.0, "maximum": 1.0},
                                "z": {"type": "number", "minimum": -1.0, "maximum": 1.0},
                                "w_m": {"type": "number", "minimum": 2.0, "maximum": 60.0},
                                "d_m": {"type": "number", "minimum": 2.0, "maximum": 60.0},
                                # eave height: ~3.2m per storey
                                "h_m": {"type": "number", "minimum": 2.5, "maximum": 30.0},
                                "yaw_deg": {"type": "number", "minimum": -180.0, "maximum": 180.0},
                                # the side facing the action (door/window insets render there)
                                "facade": {"type": "string", "enum": ["north", "south", "east", "west"]},
                                "openings": {
                                    "type": "array", "maxItems": 6,
                                    "items": {
                                        "type": "object",
                                        "additionalProperties": False,
                                        "required": ["type", "offset", "desc"],
                                        "properties": {
                                            "type": {"type": "string", "enum": ["door", "window", "arch", "passage"]},
                                            "offset": {"type": "number", "minimum": -1.0, "maximum": 1.0},
                                            "desc": {"type": "string"},
                                        },
                                    },
                                },
                                "zone": {"type": "string", "maxLength": 60},
                            },
                        },
                    },
                    # STAIRS: level connectors — straight or curved, width and
                    # signed rise; SHOT INFRASTRUCTURE for high/low staging.
                    "stairs": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["stair_id", "kind", "x1", "z1", "x2", "z2",
                                         "width_m", "rise_m", "curve_deg", "zone", "desc"],
                            "properties": {
                                "stair_id": {"type": "string", "minLength": 1},
                                "kind": {"type": "string", "enum": ["straight", "curved"]},
                                "x1": {"type": "number", "minimum": -1.0, "maximum": 1.0},
                                "z1": {"type": "number", "minimum": -1.0, "maximum": 1.0},
                                "x2": {"type": "number", "minimum": -1.0, "maximum": 1.0},
                                "z2": {"type": "number", "minimum": -1.0, "maximum": 1.0},
                                "width_m": {"type": "number", "minimum": 0.6, "maximum": 8.0},
                                "rise_m": {"type": "number", "minimum": -12.0, "maximum": 12.0},
                                "curve_deg": {"type": "number", "minimum": -120.0, "maximum": 120.0},
                                "zone": {"type": "string", "maxLength": 60},
                                "desc": {"type": "string"},
                            },
                        },
                    },
                    # PATHS: ground strips — roads, streets, trails, corridors,
                    # bridges. Ordered polyline points (x,z fractions of the
                    # stage, or of the named zone).
                    "paths": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["path_id", "kind", "points", "width_m", "zone", "desc"],
                            "properties": {
                                "path_id": {"type": "string", "minLength": 1},
                                "kind": {"type": "string",
                                         "enum": ["road", "street", "trail", "corridor", "bridge"]},
                                "points": {
                                    "type": "array", "minItems": 2, "maxItems": 8,
                                    "items": {
                                        "type": "object",
                                        "additionalProperties": False,
                                        "required": ["mark_id", "x", "z", "desc"],
                                        "properties": {
                                            "mark_id": {"type": "string"},
                                            "x": {"type": "number", "minimum": -1.0, "maximum": 1.0},
                                            "z": {"type": "number", "minimum": -1.0, "maximum": 1.0},
                                            "desc": {"type": "string"},
                                        },
                                    },
                                },
                                "width_m": {"type": "number", "minimum": 0.5, "maximum": 12.0},
                                "zone": {"type": "string", "maxLength": 60},
                                "desc": {"type": "string"},
                            },
                        },
                    },
                    # FLOOR PATCHES: distinct ground regions — a raised tatami
                    # platform, a stone apron, a rug (height_m 0 = flush tint).
                    "floor_patches": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["patch_id", "x", "z", "w_m", "d_m",
                                         "height_m", "zone", "desc"],
                            "properties": {
                                "patch_id": {"type": "string", "minLength": 1},
                                "x": {"type": "number", "minimum": -1.0, "maximum": 1.0},
                                "z": {"type": "number", "minimum": -1.0, "maximum": 1.0},
                                "w_m": {"type": "number", "minimum": 0.3, "maximum": 60.0},
                                "d_m": {"type": "number", "minimum": 0.3, "maximum": 60.0},
                                "height_m": {"type": "number", "minimum": 0.0, "maximum": 3.0},
                                "zone": {"type": "string", "maxLength": 60},
                                "desc": {"type": "string"},
                            },
                        },
                    },
                    # Named positioned points on the STABLE LAYER (Phase B). Authored
                    # once the room is blocked out (round 3); empty until then. A mark is
                    # a blocking/anchor point independent of any object; claimed props and
                    # the directional engine's anchor grammar resolve a mark_id to (x,z).
                    "marks": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["mark_id", "x", "z", "desc"],
                            "properties": {
                                "mark_id": {"type": "string", "minLength": 1},
                                "x": {"type": "number", "minimum": -1.0, "maximum": 1.0},
                                "z": {"type": "number", "minimum": -1.0, "maximum": 1.0},
                                "desc": {"type": "string"},
                            },
                        },
                    },
                    "walls": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["side", "desc", "kind", "height_m", "openings"],
                            "properties": {
                                "side": {"type": "string",
                                         "enum": ["north", "south", "east", "west"]},
                                "desc": {"type": "string"},
                                # BOUNDARY SEMANTICS — the wall is the OUTERMOST
                                # scope of the stage: "wall" = a real interior
                                # wall; "open" = nothing built (OUTDOOR scenes:
                                # author a LARGE stage and open edges); "barrier"
                                # = a low perimeter (fence/parapet) at height_m.
                                "kind": {"type": "string", "enum": ["wall", "open", "barrier"]},
                                # Per-wall height in meters (0 = the floorplan default).
                                "height_m": {"type": "number", "minimum": 0.0, "maximum": 12.0},
                                # Typed openings carry a SHAPE (door|window|arch|passage)
                                # plus a position (offset -1..1 along the wall) so a door
                                # sits where a door belongs and a window is an elevated
                                # square, instead of every opening stacking at wall-center.
                                # Legacy room_intent.json authored openings as bare STRINGS;
                                # FloorplanWall._coerce_openings infers the type from keywords
                                # (window->window, door->door, arch->arch, else passage), so
                                # old graphs keep loading. New set-designer output is typed.
                                "openings": {
                                    "type": "array",
                                    "items": {
                                        "type": "object",
                                        "additionalProperties": False,
                                        "required": ["type", "desc", "offset"],
                                        "properties": {
                                            "type": {"type": "string",
                                                     "enum": ["door", "window",
                                                              "arch", "passage"]},
                                            "desc": {"type": "string"},
                                            "offset": {"type": "number",
                                                       "minimum": -1.0, "maximum": 1.0},
                                        },
                                    },
                                },
                            },
                        },
                    },
                    "objects": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            # xAI strict mode requires EVERY property to appear in
                            # `required` (xai_client.py:314-316); "absent" is expressed
                            # by an empty array / empty string, not an omitted key.
                            "required": ["object_id", "name", "desc", "x", "z",
                                         "landmark", "rationale", "shape", "size",
                                         "w_m", "d_m", "h_m", "zone",
                                         "yaw_deg", "mount_y_m",
                                         "claimed_props"],
                            "properties": {
                                "object_id": {"type": "string", "minLength": 1},
                                "name": {"type": "string", "minLength": 1},
                                "desc": {"type": "string"},
                                "x": {"type": "number", "minimum": -1.0, "maximum": 1.0},
                                "z": {"type": "number", "minimum": -1.0, "maximum": 1.0},
                                "landmark": {"type": "boolean"},
                                "rationale": {"type": "string"},
                                "shape": {"type": "string",
                                          "enum": ["box", "low_box", "tall_box",
                                                   "slab", "wedge", "cylinder",
                                                   "pillar", "sphere", "cone",
                                                   "arch"]},
                                "size": {"type": "string",
                                         "enum": ["small", "medium", "large"]},
                                # REAL-METER dimensions (0 = unset -> size
                                # keyword). Author them for every functional
                                # object: a counter 2.0 x 0.6 x 0.9, a folding
                                # screen 1.8 x 0.1 x 1.7, a kang bed 2 x 1.4
                                # x 0.5 — verticality makes the room READ.
                                "w_m": {"type": "number", "minimum": 0.0, "maximum": 15.0},
                                "d_m": {"type": "number", "minimum": 0.0, "maximum": 15.0},
                                "h_m": {"type": "number", "minimum": 0.0, "maximum": 8.0},
                                # Place IN an adjacent zone (zone_id) so the
                                # area a scene OVERLOOKS is dressed too — a
                                # shop front, stalls, orchid racks in the lane.
                                # "" = on the main stage.
                                "zone": {"type": "string", "maxLength": 60},
                                # Floor orientation in degrees (diagonal/angled
                                # furniture) and mount height in meters (a
                                # hanging lantern 2.0, a wall scroll 1.2,
                                # a shelf 1.5; 0 = on the floor).
                                "yaw_deg": {"type": "number", "minimum": -180.0, "maximum": 180.0},
                                "mount_y_m": {"type": "number", "minimum": 0.0, "maximum": 6.0},
                                # STABLE LAYER (Phase B): props CLAIMED on this object,
                                # pinned for the whole scene so they land at the same
                                # coords in every shot. Empty list = no claims here.
                                # (Explicit literal home_x/home_z + object `height` are
                                # deferred to PR 2, where the bridge consumes them — they
                                # would force a nullable type the strict schema avoids.)
                                "claimed_props": {
                                    "type": "array",
                                    "items": {
                                        "type": "object",
                                        "additionalProperties": False,
                                        "required": ["prop_id", "home", "shape", "size"],
                                        "properties": {
                                            "prop_id": {"type": "string", "minLength": 1,
                                                        "description": "the prop_* id this claim pins"},
                                            # Description is read by the model: the home is an
                                            # ANCHOR EXPRESSION, never a descriptive word.
                                            "home": {
                                                "type": "string",
                                                "description": (
                                                    "Where the prop sits, as an ANCHOR EXPRESSION — "
                                                    "exactly one of: an EMPTY string \"\" = ON this "
                                                    "object's surface (the common case); a mark_id you "
                                                    "authored in marks[]; or \"<object_id>:<n|s|e|w>\" to "
                                                    "step off another structure. Do NOT put a descriptive "
                                                    "word here (not \"surface\", \"table\", \"on\", etc.) — "
                                                    "use \"\" for the on-the-object case."
                                                ),
                                            },
                                            "shape": {"type": "string",
                                                      "enum": ["box", "low_box", "cylinder",
                                                               "pillar", "sphere", "cone"]},
                                            "size": {"type": "string",
                                                     "enum": ["small", "medium", "large"]},
                                        },
                                    },
                                },
                            },
                        },
                    },
                },
            },
        },
    }


async def _run_spatial_distance_agent(
    llm: Phase2RepLLM,
    scene: dict[str, Any],
    cast_roster: list[str],
    prop_roster: list[str],
    world_lock: dict[str, str],
    sem: asyncio.Semaphore,
    system_prompt: str,
    dialogue_policy: dict[str, Any] | None = None,
    context_files: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Phase 2 Tier 0 worker — reason cast/object distances on the grid for one scene."""
    dialogue_policy = dialogue_policy or {}
    sid = scene["scene_id"]
    schema = _spatial_distance_schema(cast_roster, prop_roster)
    scene_pack = scene.get("scene_pack") or {}
    frame_blueprints = scene.get("frame_blueprints") or []
    context_block = _stage2_context_file_block(context_files)
    prompt = (
        (context_block + "\n\n" if context_block else "")
        +
        f"## Scene\n"
        f"scene_id: {sid}\n"
        f"title: {scene.get('title','')}\n"
        f"location: {scene.get('location','')}\n"
        f"mood: {', '.join(scene.get('mood', []))}\n"
        f"pacing: {scene.get('pacing','')}\n"
        f"frame_count: {scene.get('frame_count', 1)}\n"
        f"cast_in_scene: {scene.get('cast_in_scene', [])}\n"
        f"prop_in_scene: {scene.get('prop_in_scene', [])}\n"
        f"\n## Stage 1 Scene Pack Summary\n{str(scene_pack.get('summary') or '')[:1600]}\n"
        f"\n## Per-frame targeted tasks (Stage 1 Frame Blueprints)\n{_json_excerpt(frame_blueprints, 1800)}\n"
        f"\n## World Lock\nera: {world_lock.get('era','')}\n"
        + "\nAuthor on the GRID: +x=east, +z=north, (0,0)=center, all coords in -1..1. "
        "Record cast/object DISTANCES + relationships as spatial_sensitivities. "
        "Do NOT use screen-space terms (frame_left, background, over-the-shoulder); a "
        "deterministic step derives those from the grid. Be sparse and motivated. "
        "When two or more cast SHARE a surface or landmark in a beat (kneel/sit at the "
        "same table, stand at the same counter), pin them ADJACENT to that surface on "
        "OPPOSITE sides within a tight radius (about 0.2-0.35 from the surface center), "
        "NOT in opposite room corners. Their x/z must straddle the surface center "
        "(surface at (0,0) -> one at (-0.3,0), the other at (0.3,0)). Keep co-present "
        "cast within ~0.6 of each other so a single shot frames both. "
        "ELEVATION: elevation_m is METERS relative to THIS location's own reference "
        "floor (one storey is about 3.5m). Entities standing on this location's floor "
        "use 0. When a shot at this location shows an entity on a DIFFERENT level — "
        "a person in the street seen from a third-floor balcony location, someone at "
        "an upper window seen from the street, a stage or a pit — give THAT entity "
        "the signed offset: the street below a third-floor balcony is about -7.0; an "
        "upper window seen from the street is about +7.0. NEVER place two entities "
        "the story separates by floors at the same elevation_m: a watcher on a "
        "balcony and the person below them MUST differ by the storey height.\n"
    )
    async with sem:
        return await _phase2_generate_json(
            llm,
            schema=schema, prompt=prompt, system_prompt=system_prompt,
            model=PHASE2_NODE_MODEL, temperature=_phase2_temperature(dialogue_policy),
            max_tokens=PHASE2_NODE_MAX_TOKENS,
            cache_key=f"spatial_distance:{sid}",
        )


async def _run_set_designer_agent(
    llm: Phase2RepLLM,
    scene: dict[str, Any],
    cast_roster: list[str],
    prop_roster: list[str],
    world_lock: dict[str, str],
    sem: asyncio.Semaphore,
    system_prompt: str,
    dialogue_policy: dict[str, Any] | None = None,
    context_files: list[dict[str, str]] | None = None,
    *,
    prior_floorplan: dict[str, Any] | None = None,
    round_idx: int = 0,
    round_total: int = 1,
    round_focus: str = "",
) -> dict[str, Any]:
    """Phase 2 Tier 0 worker — design/refine one scene's top-down floorplan + set dressing.

    When ``prior_floorplan`` is supplied this is an ADDITIVE refinement round: the
    prior round's floorplan is injected verbatim and the model is asked to ADD a
    layer (per ``round_focus``) without removing anything. ``round_idx`` /
    ``round_total`` only shape the cache key + framing; the schema is unchanged.
    """
    dialogue_policy = dialogue_policy or {}
    sid = scene["scene_id"]
    schema = _set_designer_schema()
    location_seeds = scene.get("location_seeds") or {}
    location_id = str(scene.get("location") or "").strip()
    loc_seed = location_seeds.get(location_id) or {}
    scene_pack = scene.get("scene_pack") or {}
    context_block = _stage2_context_file_block(context_files)
    prior_block = ""
    if isinstance(prior_floorplan, dict) and prior_floorplan:
        prior_block = (
            "\n## PRIOR FLOORPLAN (refine + add, do not remove):\n"
            # Budget raised 4000 -> 8000 so the STABLE LAYER (marks + claimed_props,
            # Phase B) is not clipped mid-JSON between refine rounds — a later round
            # cannot "keep verbatim" what truncation hid from it.
            f"{_json_excerpt(prior_floorplan, 8000)}\n"
        )
    focus_block = f"\n## {round_focus}\n" if round_focus else ""
    prompt = (
        (context_block + "\n\n" if context_block else "")
        +
        f"## Scene\n"
        f"scene_id: {sid}\n"
        f"title: {scene.get('title','')}\n"
        f"location_id: {location_id}\n"
        f"time_of_day: {scene.get('time_of_day','')}\n"
        f"mood: {', '.join(scene.get('mood', []))}\n"
        f"cast_in_scene: {scene.get('cast_in_scene', [])}\n"
        f"prop_in_scene: {scene.get('prop_in_scene', [])}\n"
        f"\n## Stage 1 Location Seed\n{_json_excerpt(loc_seed, 1200)}\n"
        f"\n## Stage 1 Scene Pack Summary\n{str(scene_pack.get('summary') or '')[:1200]}\n"
        f"\n## World Lock\nera: {world_lock.get('era','')}\n"
        + prior_block
        + focus_block
        + "\nAuthor the floorplan on the GRID: +x=east, +z=north, (0,0)=center, all "
        "coords in -1..1. Author all four cardinal walls. Enforce object/prop LOGIC: "
        "for every prop in prop_in_scene that needs a surface, seat, or fixture to be "
        "physically possible, add the supporting object. Give every object a NAME and a "
        "rationale (why it exists). Do not invent cast. "
        "When you add a seat/cushion/chair a specific cast uses at a surface (e.g. a "
        "kneeling cushion at a table), author its x/z ADJACENT to that surface (within "
        "~0.2-0.4 of the surface center), on the side that cast occupies — never in a "
        "far room corner. The seat must be physically AT the surface it serves.\n"
    )
    # Distinct cache key per round so a caching LLM doesn't serve round-N-1's
    # answer back for round N. Round 0 of a single-pass run keeps the legacy key.
    cache_key = (
        f"set_designer:{sid}"
        if round_total <= 1
        else f"set_designer:{sid}:r{round_idx + 1}of{round_total}"
    )
    async with sem:
        return await _phase2_generate_json(
            llm,
            schema=schema, prompt=prompt, system_prompt=system_prompt,
            model=PHASE2_NODE_MODEL, temperature=_phase2_temperature(dialogue_policy),
            max_tokens=PHASE2_NODE_MAX_TOKENS,
            cache_key=cache_key,
        )


def _floorplan_round_valid(payload: Any, sid: str) -> bool:
    """A round's output is usable iff it's the right scene + carries a floorplan dict."""
    return (
        isinstance(payload, dict)
        and payload.get("scene_id") == sid
        and isinstance(payload.get("floorplan"), dict)
    )


async def _settle_set_designer_floorplan(
    llm: Phase2RepLLM,
    scene: dict[str, Any],
    cast_roster: list[str],
    prop_roster: list[str],
    world_lock: dict[str, str],
    sem: asyncio.Semaphore,
    system_prompt: str,
    dialogue_policy: dict[str, Any] | None = None,
    context_files: list[dict[str, str]] | None = None,
    *,
    rounds: int | None = None,
) -> dict[str, Any]:
    """SETTLE one scene's floorplan over a small number of ADDITIVE rounds.

    Each round receives the PRIOR round's floorplan JSON and is asked to ADD/refine
    one layer (scale+walls -> typed openings+landmark -> objects+dressing+LOGIC).
    The FINAL round's floorplan is returned. Fail-safe: a failed/invalid round
    keeps the last good result and continues. ``rounds <= 1`` is exactly the legacy
    single-pass behavior (no prior injected, legacy cache key).
    """
    sid = scene["scene_id"]
    round_total = rounds if rounds is not None else _set_design_rounds()
    round_total = max(1, min(4, int(round_total)))

    last_good: dict[str, Any] | None = None
    for round_idx in range(round_total):
        if round_idx < len(_SET_DESIGN_ROUND_FOCUS):
            focus = _SET_DESIGN_ROUND_FOCUS[round_idx]
        else:
            focus = _SET_DESIGN_ROUND_FOCUS[-1]
        prior_floorplan = (
            (last_good or {}).get("floorplan") if isinstance(last_good, dict) else None
        )
        try:
            result = await _run_set_designer_agent(
                llm, scene, cast_roster, prop_roster, world_lock, sem,
                system_prompt, dialogue_policy, context_files,
                prior_floorplan=prior_floorplan if round_total > 1 else None,
                round_idx=round_idx,
                round_total=round_total,
                round_focus=focus if round_total > 1 else "",
            )
        except Exception:  # noqa: BLE001 - a failed round keeps the last good floorplan
            logger.warning(
                "set_designer round %d/%d failed for %s; keeping last good floorplan",
                round_idx + 1, round_total, sid,
            )
            continue
        if _floorplan_round_valid(result, sid):
            last_good = result
        else:
            logger.warning(
                "set_designer round %d/%d for %s returned an invalid floorplan; "
                "keeping last good floorplan", round_idx + 1, round_total, sid,
            )
    # If every round failed, return the last (invalid) result so the caller's
    # existing stub fallback kicks in; otherwise hand back the settled floorplan.
    return last_good if last_good is not None else {"scene_id": sid}


# ─── Tier 1: Scene Stager + Prose Writer ───────────────────────────────────


def _scene_stager_schema(
    cast_roster: list[str],
    prop_roster: list[str],
    frame_count: int,
) -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["scene_id", "markers"],
        "properties": {
            "scene_id": {"type": "string"},
            "markers": {
                "type": "array",
                "minItems": frame_count,
                "maxItems": frame_count,
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["local_frame", "cast_in_frame", "prop_in_frame",
                                 "cam_direction", "looking_at_map",
                                 "facing_towards_map", "eye_direction_map",
                                 "has_dialogue"],
                    "properties": {
                        "local_frame": {"type": "integer", "minimum": 1},
                        "cast_in_frame": {
                            "type": "array",
                            "items": {"type": "string", "enum": cast_roster} if cast_roster
                                     else {"type": "string"},
                            "minItems": 1,
                        },
                        "prop_in_frame": {
                            "type": "array",
                            "items": {"type": "string", "enum": prop_roster} if prop_roster
                                     else {"type": "string"},
                        },
                        "cam_direction": {"type": "string", "enum": CAM_DIRECTION_VOCAB},
                        "looking_at_map": {
                            "type": "object",
                            "additionalProperties": {"type": "string"},
                        },
                        "facing_towards_map": {
                            "type": "object",
                            "additionalProperties": {"type": "string"},
                        },
                        "eye_direction_map": {
                            "type": "object",
                            "additionalProperties": {"type": "string"},
                        },
                        "has_dialogue": {"type": "boolean"},
                    },
                },
            },
        },
    }


async def _run_scene_stager(
    llm: Phase2RepLLM,
    scene: dict[str, Any],
    cast_roster: list[str],
    prop_roster: list[str],
    world_lock: dict[str, str],
    sem: asyncio.Semaphore,
    system_prompt: str,
    dialogue_policy: dict[str, Any] | None = None,
    context_files: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Phase 2 Tier 1 worker — stage one scene's frame markers under the active creative-freedom tier.

    Q2c: return value is always normalized to exact ``frame_count`` markers with
    strong looking_at / facing / eye / screen maps and story-bullet seeds.
    """
    from pipeline.graph.stager_contracts import normalize_stager_payload, story_bullets_from_scene

    dialogue_policy = dialogue_policy or {}
    sid = scene["scene_id"]
    # Attach story bullets for normalize / truth-pass (idempotent).
    if not scene.get("story_bullets"):
        scene["story_bullets"] = story_bullets_from_scene(scene)

    blueprint_markers = _markers_from_stage1_frame_blueprints(scene)
    if blueprint_markers:
        return normalize_stager_payload(
            {
                "scene_id": sid,
                "markers": blueprint_markers,
                "_stage1_frame_blueprints": True,
            },
            scene=scene,
            fill_maps=_fill_stage1_frame_maps,
        )

    schema = _scene_stager_schema(cast_roster, prop_roster, scene["frame_count"])
    scene_pack = scene.get("scene_pack") or {}
    frame_blueprints = scene.get("frame_blueprints") or []
    story_bullets = scene.get("story_bullets") or []
    context_block = _stage2_context_file_block(context_files)
    prompt = (
        (context_block + "\n\n" if context_block else "")
        +
        f"## Scene\n"
        f"scene_id: {sid}\n"
        f"title: {scene.get('title','')}\n"
        f"location: {scene.get('location','')}\n"
        f"time_of_day: {scene.get('time_of_day','')}\n"
        f"mood: {', '.join(scene.get('mood', []))}\n"
        f"pacing: {scene.get('pacing','')}\n"
        f"frame_count: {scene['frame_count']}\n"
        f"cast_in_scene: {scene.get('cast_in_scene', [])}\n"
        f"prop_in_scene: {scene.get('prop_in_scene', [])}\n"
        f"\n## Stage 1 Story Bullets (authoritative N + action intent)\n"
        f"{_json_excerpt(story_bullets, 1200)}\n"
        f"\n## Stage 1 Scene Pack Summary\n{str(scene_pack.get('summary') or '')[:1800]}\n"
        f"\n## Stage 1 Staging Beats\n{_json_excerpt(scene_pack.get('staging_beats'), 1200)}\n"
        f"\n## Stage 1 Frame Blueprints\n{_json_excerpt(frame_blueprints, 1800)}\n"
        f"\n## World Lock\nera: {world_lock.get('era','')}\n"
        + _creative_freedom_prompt_block(dialogue_policy)
        + f"\nReturn EXACTLY {scene['frame_count']} markers (1:1 with frame slots / bullets). "
        f"If Stage 1 Story Bullets or Frame Blueprints are present, preserve local_frame order, "
        f"cast_hint→cast_in_frame, prop_hint→prop_in_frame, has_dialogue, and description from "
        f"bullet.line; author looking_at_map / facing_towards_map / eye_direction_map / "
        f"cam_direction for every marker. Enrich only missing eyeline/facing details."
    )
    async with sem:
        result = await _phase2_generate_json(
            llm,
            schema=schema, prompt=prompt, system_prompt=system_prompt,
            model=PHASE2_NODE_MODEL, temperature=_phase2_temperature(dialogue_policy),
            max_tokens=PHASE2_NODE_MAX_TOKENS,
            cache_key=f"scene_stager:{sid}{_spine_cache_suffix(context_files)}",
        )
    return normalize_stager_payload(
        result if isinstance(result, dict) else {"scene_id": sid, "markers": []},
        scene=scene,
        fill_maps=_fill_stage1_frame_maps,
    )


def _prose_writer_schema(cast_roster: list[str], frame_count: int) -> dict[str, Any]:
    cast_id_schema = {"type": "string", "enum": cast_roster} if cast_roster else {"type": "string"}
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["scene_id", "entry_conditions", "prose_paragraphs",
                     "dialogue_lines", "exit_conditions",
                     "continuity_carries_forward"],
        "properties": {
            "scene_id": {"type": "string"},
            "entry_conditions": {"type": "string", "minLength": 4},
            "prose_paragraphs": {
                "type": "array",
                "items": {"type": "string", "minLength": 30},
                "minItems": 1, "maxItems": 6,
            },
            "dialogue_lines": {
                "type": "array",
                "maxItems": max(1, frame_count),
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["local_frame", "cast_id", "speaker", "line", "performance_note"],
                    "properties": {
                        "local_frame": {"type": "integer", "minimum": 1, "maximum": max(1, frame_count)},
                        "cast_id": cast_id_schema,
                        "speaker": {"type": "string"},
                        "line": {"type": "string"},
                        "performance_note": {"type": "string"},
                    },
                },
            },
            "exit_conditions": {"type": "string", "minLength": 4},
            "continuity_carries_forward": {"type": "string"},
        },
    }


async def _run_prose_writer(
    llm: Phase2RepLLM,
    scene: dict[str, Any],
    cast_seeds: dict[str, dict[str, str]],
    world_lock: dict[str, str],
    sem: asyncio.Semaphore,
    system_prompt: str,
    dialogue_policy: dict[str, Any] | None = None,
    context_files: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Phase 2 Tier 1 worker — write per-frame prose for one scene under the active creative-freedom tier."""
    sid = scene["scene_id"]
    cast_brief = "\n".join(
        f"  - {cid}: {(cast_seeds.get(cid) or {}).get('name','?')} — {(cast_seeds.get(cid) or {}).get('role','')}"
        for cid in scene.get("cast_in_scene", [])
    )
    frame_count = int(scene.get("frame_count") or 1)
    schema = _prose_writer_schema(list(scene.get("cast_in_scene") or []), frame_count)
    scene_pack = scene.get("scene_pack") or {}
    frame_blueprints = scene.get("frame_blueprints") or []
    dialogue_policy = dialogue_policy or {}
    context_block = _stage2_context_file_block(context_files)
    prompt = (
        (context_block + "\n\n" if context_block else "")
        +
        f"## Scene\nscene_id: {sid}\n"
        f"title: {scene.get('title','')}\n"
        f"location: {scene.get('location','')}\n"
        f"time_of_day: {scene.get('time_of_day','')}\n"
        f"mood: {', '.join(scene.get('mood', []))}\n"
        f"pacing: {scene.get('pacing','')}\n"
        f"frame_count: {frame_count}\n"
        f"\n## Cast in scene\n{cast_brief}\n"
        f"\n## Stage 1 Scene Pack Summary\n{str(scene_pack.get('summary') or '')[:2200]}\n"
        f"\n## Stage 1 Dialogue Hints\n{_json_excerpt(scene_pack.get('dialogue_by_speaker'), 1200)}\n"
        f"\n## Stage 1 Frame Blueprints\n{_json_excerpt(frame_blueprints, 2200)}\n"
        f"\n## World Lock\nera: {world_lock.get('era','')}\n"
        f"cultural_envelope: {(world_lock.get('cultural_envelope') or '')[:400]}\n"
        + _creative_freedom_prompt_block(dialogue_policy)
        + f"\nDialogue discipline: assign each spoken turn to exactly one local_frame "
        f"from 1..{frame_count}. Do not assign two speakers to the same local_frame; "
        f"use an empty dialogue_lines array when the scene is silent. When Stage 1 Frame Blueprints "
        f"include a dialogue_lines item, copy its full line to the matching local_frame. "
        f"If the tier is strict or balanced, do not turn a gist into a new line; only exact source text may appear. "
        f"If the tier is creative or unbounded, write new dialogue directly as full dialogue_lines from the story context, scene subtext, and frame intent. "
        f"Do not wait for src_lines/text-coordinate handoff and do not treat a short dialogue intent label as the finished spoken line.\n"
    )
    async with sem:
        return await _phase2_generate_json(
            llm,
            schema=schema, prompt=prompt, system_prompt=system_prompt,
            model=PHASE2_NODE_MODEL, temperature=_phase2_temperature(dialogue_policy),
            max_tokens=PHASE2_NODE_MAX_TOKENS,
            cache_key=f"prose_writer:{sid}{_spine_cache_suffix(context_files)}",
        )


# ─── Tier 2: Frame Contract Writer ─────────────────────────────────────────


def _frame_contract_schema() -> dict[str, Any]:
    cast_bundle_schema = _frame_contract_cast_bundle_schema()
    prop_bundle_schema = _frame_contract_prop_bundle_schema()
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["frame_id", "scene_id", "local_frame",
                     "action_summary", "video_optimized_prompt_block",
                     "suggested_duration", "visual_flow_element",
                     "emotional_arc",
                     "frame_state", "transition_action", "anchor_role",
                     "rationale",
                     "composition", "environment", "background", "directing",
                     "dialogue", "shot_variation", "shot_type_sensitivities",
                     "cast_bundles", "prop_bundles", "field_sensitivities"],
        "properties": {
            "frame_id": {"type": "string"},
            "scene_id": {"type": "string"},
            "local_frame": {"type": "integer", "minimum": 1},
            "action_summary": {"type": "string", "minLength": 8, "maxLength": 600},
            "video_optimized_prompt_block": {"type": "string", "minLength": 20, "maxLength": 2000},
            "suggested_duration": {"type": "integer", "minimum": 1, "maximum": 10},
            "visual_flow_element": {"type": "string", "enum": VISUAL_FLOW_VOCAB},
            "emotional_arc": {"type": "string", "enum": EMOTIONAL_ARC_VOCAB},
            # Part A — AUTHORED camera placement on the top-down floorplan grid.
            # The frame agent authors the camera as intent and the directional
            # engine SOLVES screen geometry + the cardinal cell from it (it no
            # longer overrides the placement). `focus` orbits/looks-at the named
            # cast; `global` is a placed wall camera at (x,z). Grid convention:
            # +x=east, +z=north, (0,0)=center, x/z clamped -1..1. OPTIONAL (kept
            # out of `required`): absent -> deterministic camera fallback applies
            # (migration-safe). cam_direction stays a DERIVED output of this.
            "camera_intent": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "mode": {"type": "string", "enum": ["focus", "global", "rig"]},
                    # ── RIG mode: position + targets + AUTO-AIM (preferred) ──
                    # Stand the camera somewhere and it aims itself at the 3D
                    # centroid of `targets` (1 = single-subject lock, 2+ =
                    # group framing — including cross-level pairs).
                    "targets": {"type": "array", "maxItems": 4,
                                "items": {"type": "string", "maxLength": 80}},
                    # Where the rig stands: a mark/structure/entity id,
                    # "<base>:n|s|e|w" (a step off it), or
                    # "<entity>:behind|front|left|right[:gap_m]" relative to
                    # the entity->targets[0] axis (generalized over-shoulder).
                    # Empty -> the literal x,z below.
                    "position": {"type": "string", "maxLength": 100},
                    "pos_dist": {"type": "number", "minimum": 0.3, "maximum": 6.0},
                    # Stand the camera IN a floorplan zone (x,z normalize
                    # within the zone; elevation inherited): a lane-level rig.
                    "camera_zone": {"type": "string", "maxLength": 60},
                    "on": {"type": "string", "maxLength": 80},
                    "x": {"type": "number", "minimum": -1.0, "maximum": 1.0},
                    "z": {"type": "number", "minimum": -1.0, "maximum": 1.0},
                    # Cardinal the camera LOOKS TOWARD (matches
                    # scene_construction._VALID_FACINGS), NOT the screen-relative
                    # FACING_VOCAB used for cast bodies. Honored in BOTH modes:
                    # global = the wall camera's facing; focus = the background
                    # contract (the engine orbits the camera so this wall reads
                    # BEHIND the `on` subject and keys the cardinal location cell).
                    "facing": {"type": "string",
                               "enum": ["north", "south", "east", "west", "above", "low"]},
                    # Focus orbit fallback used only when `facing` is empty.
                    "angle": {"type": "string", "maxLength": 40},
                    "dist": {"type": "number", "minimum": 0.0, "maximum": 10.0},
                    # ── Camera control (textual 3D interface; all optional) ──
                    # TARGET LOCK (global mode): entity/mark id the camera aims
                    # at EXACTLY — true vector + vertical tilt, not a cardinal
                    # snap. Prefer this whenever the shot watches a subject.
                    "look_at": {"type": "string", "maxLength": 80},
                    # Lens height in meters above the camera's floor (default
                    # human eye 1.6): 3.0-4.0 = crane look-down, 0.3-0.6 = low rig.
                    "height_m": {"type": "number", "minimum": 0.2, "maximum": 12.0},
                    # Free orbit for focus mode, degrees: 0 = subject's front
                    # (camera south of subject), 90 = camera east. Overrides
                    # facing/angle for in-between angles like 35° or 140°.
                    "orbit_deg": {"type": "number", "minimum": 0.0, "maximum": 360.0},
                    # SINGLE-SUBJECT shot: frame ONLY `on`; other cast
                    # may legitimately be out of frame. Use for inserts,
                    # close-ups, reactions, and POV-adjacent coverage.
                    "solo": {"type": "boolean"},
                },
            },
            # Reciprocal Keyframe Model — frame state ⇄ video action.
            "frame_state": {"type": "string", "minLength": 8, "maxLength": 600},
            "transition_action": {"type": "string", "minLength": 8, "maxLength": 600},
            "anchor_role": {"type": "string", "enum": ANCHOR_ROLE_VOCAB},
            "rationale": {"type": "string", "minLength": 12, "maxLength": 800},
            "composition": {
                "type": "object",
                "additionalProperties": False,
                "required": ["shot", "angle", "movement", "focus",
                             "placement", "grouping", "blocking", "depth_of_field"],
                "properties": {
                    "shot": {"type": "string", "enum": SHOT_VOCAB},
                    "angle": {"type": "string", "enum": ANGLE_VOCAB},
                    "movement": {"type": "string", "enum": MOVEMENT_VOCAB},
                    "focus": {"type": "string", "enum": FOCUS_VOCAB},
                    "placement": {"type": "string", "minLength": 1, "maxLength": 60},
                    "grouping": {"type": "string", "minLength": 1, "maxLength": 80},
                    "blocking": {"type": "string", "minLength": 1, "maxLength": 80},
                    "depth_of_field": {"type": "string", "enum": ["shallow", "medium", "deep"]},
                    # Lens language (ripple-corpus restoration, prose-first):
                    # optional free text like "long-lens compression",
                    # "24mm wide-angle feel", "macro detail". Flows into the
                    # flattened shot description; no engine change required.
                    "lens_feel": {"type": "string", "minLength": 1, "maxLength": 60},
                },
            },
            "environment": {
                "type": "object",
                "additionalProperties": False,
                "required": ["lighting", "atmosphere", "materials_present",
                             "foreground_objects", "midground_detail",
                             "background_depth"],
                "properties": {
                    "lighting": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["direction", "quality", "color_temp", "motivated_source"],
                        "properties": {
                            "direction": {"type": "string", "enum": LIGHTING_DIR_VOCAB},
                            "quality": {"type": "string", "enum": LIGHTING_QUAL_VOCAB},
                            "color_temp": {"type": "string", "minLength": 1, "maxLength": 40},
                            "motivated_source": {"type": "string", "minLength": 1, "maxLength": 60},
                        },
                    },
                    "atmosphere": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["weather", "ambient_motion"],
                        "properties": {
                            "weather": {"type": "string", "minLength": 1, "maxLength": 40},
                            "ambient_motion": {"type": "string", "minLength": 1, "maxLength": 80},
                        },
                    },
                    "materials_present": {
                        "type": "array",
                        "items": {"type": "string", "minLength": 1},
                        "minItems": 1,
                    },
                    "foreground_objects": {"type": "string", "minLength": 1, "maxLength": 200},
                    "midground_detail": {"type": "string", "minLength": 1, "maxLength": 200},
                    "background_depth": {"type": "string", "minLength": 1, "maxLength": 200},
                },
            },
            "background": {
                "type": "object",
                "additionalProperties": False,
                "required": ["visible_description", "background_action",
                             "background_sound", "background_music",
                             "depth_layers"],
                "properties": {
                    "visible_description": {"type": "string", "minLength": 1, "maxLength": 200},
                    "background_action": {"type": "string", "minLength": 1, "maxLength": 200},
                    "background_sound": {"type": "string", "minLength": 1, "maxLength": 80},
                    "background_music": {"type": "string", "minLength": 1, "maxLength": 60},
                    "depth_layers": {"type": "string", "minLength": 1, "maxLength": 200},
                },
            },
            "directing": {
                "type": "object",
                "additionalProperties": False,
                "required": ["dramatic_purpose", "beat_turn", "pov_owner",
                             "viewer_knowledge_delta", "power_dynamic",
                             "tension_source", "camera_motivation",
                             "movement_motivation", "background_life",
                             "movement_path", "reaction_target"],
                "properties": {
                    "dramatic_purpose": {"type": "string", "minLength": 1, "maxLength": 60},
                    "beat_turn": {"type": "string", "minLength": 1, "maxLength": 200},
                    "pov_owner": {"type": "string", "minLength": 1, "maxLength": 40},
                    "viewer_knowledge_delta": {"type": "string", "minLength": 1, "maxLength": 200},
                    "power_dynamic": {"type": "string", "minLength": 1, "maxLength": 80},
                    "tension_source": {"type": "string", "minLength": 1, "maxLength": 200},
                    "camera_motivation": {"type": "string", "minLength": 1, "maxLength": 200},
                    "movement_motivation": {"type": "string", "minLength": 1, "maxLength": 200},
                    "background_life": {"type": "string", "minLength": 1, "maxLength": 200},
                    "movement_path": {"type": "string", "minLength": 1, "maxLength": 200},
                    "reaction_target": {"type": "string", "minLength": 1, "maxLength": 80},
                },
            },
            "dialogue": {
                "type": "object",
                "additionalProperties": False,
                "required": ["coverage", "coverage_anchor"],
                "properties": {
                    "coverage": {"type": "string", "enum": DIALOGUE_COVERAGE_VOCAB},
                    "coverage_anchor": {"type": "string", "minLength": 1, "maxLength": 60},
                },
            },
            "shot_variation": {
                "type": "object",
                "additionalProperties": False,
                "required": [
                    "shot_type",
                    "prior_frame_relation",
                    "variation_reason",
                    "target_focus",
                    "partial_subjects",
                ],
                "properties": {
                    "shot_type": {"type": "string", "enum": SHOT_TYPE_VOCAB},
                    "prior_frame_relation": {"type": "string", "enum": PRIOR_FRAME_RELATION_VOCAB},
                    "variation_reason": {"type": "string", "minLength": 1, "maxLength": 240},
                    "target_focus": {"type": "string", "enum": TARGET_FOCUS_VOCAB},
                    "partial_subjects": {
                        "type": "array",
                        "maxItems": 4,
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["id", "treatment"],
                            "properties": {
                                "id": {"type": "string", "minLength": 1, "maxLength": 80},
                                "treatment": {
                                    "type": "string",
                                    "enum": PARTIAL_SUBJECT_TREATMENT_VOCAB,
                                },
                            },
                        },
                    },
                },
            },
            "shot_type_sensitivities": {
                "type": "array",
                "maxItems": 6,
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": [
                        "prior_frame_id",
                        "repeated_signature",
                        "proposed_break",
                        "affected_fields",
                        "confidence",
                    ],
                    "properties": {
                        "prior_frame_id": {"type": "string", "maxLength": 80},
                        "repeated_signature": {"type": "string", "minLength": 1, "maxLength": 200},
                        "proposed_break": {"type": "string", "minLength": 1, "maxLength": 240},
                        "affected_fields": {
                            "type": "array",
                            "items": {"type": "string", "minLength": 1, "maxLength": 80},
                            "minItems": 1,
                            "maxItems": 8,
                        },
                        "confidence": {"type": "number", "minimum": 0.0, "maximum": 1.0},
                    },
                },
            },
            "cast_bundles": {
                "type": "array",
                "items": cast_bundle_schema,
            },
            "prop_bundles": {
                "type": "array",
                "items": prop_bundle_schema,
            },
            "field_sensitivities": {
                "type": "array",
                "maxItems": 12,
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": [
                        "field_path",
                        "relation_axis",
                        "rhythm_role",
                        "counterfactual",
                        "predicted_delta",
                        "communication_target",
                        "confidence",
                    ],
                    "properties": {
                        "field_path": {"type": "string", "minLength": 1, "maxLength": 160},
                        "relation_axis": {
                            "type": "string",
                            "enum": FIELD_SENSITIVITY_RELATION_AXIS_VOCAB,
                        },
                        "rhythm_role": {
                            "type": "string",
                            "enum": FIELD_SENSITIVITY_RHYTHM_ROLE_VOCAB,
                        },
                        "counterfactual": {"type": "string", "minLength": 1, "maxLength": 240},
                        "predicted_delta": {"type": "string", "minLength": 1, "maxLength": 240},
                        "communication_target": {
                            "type": "string",
                            "enum": ["next_frame", "previous_frame", "same_frame_cast", "same_frame_prop", "scene"],
                        },
                        "confidence": {"type": "number", "minimum": 0.0, "maximum": 1.0},
                    },
                },
            },
        },
    }


def _frame_contract_cast_bundle_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["cast_id", "frame_id", "fields"],
        "properties": {
            "cast_id": {"type": "string"},
            "frame_id": {"type": "string"},
            "fields": {
                "type": "object",
                "additionalProperties": False,
                "required": [
                    "active_state_tag",
                    "active_age",
                    "screen_position",
                    "facing_direction",
                    "eye_direction",
                    "looking_at",
                    "posture",
                    "frame_role",
                    "emotion",
                    "emotion_intensity",
                    "action",
                    "movement",
                    "acting_cue",
                    "voice_quality",
                ],
                "properties": {
                    "active_state_tag": {"type": "string", "minLength": 1, "maxLength": 80},
                    "active_age": {"type": "string", "minLength": 1, "maxLength": 80},
                    "screen_position": {"type": "string", "enum": SCREEN_POS_VOCAB},
                    # Camera-distance plane, first-class (May-era restoration):
                    # screen_position carries the screen SIDE; depth carries how
                    # far from the lens the cast reads. OPTIONAL — absent falls
                    # back to the legacy midground default.
                    "depth": {"type": "string", "enum": ["foreground", "midground", "background"]},
                    "facing_direction": {"type": "string", "enum": FACING_VOCAB},
                    "eye_direction": {"type": "string", "enum": EYE_DIR_VOCAB},
                    "looking_at": {"type": "string", "minLength": 1, "maxLength": 80},
                    "posture": {"type": "string", "enum": POSTURE_VOCAB},
                    # Relational blocking tokens (ripple-corpus restoration):
                    # 'left_of:cast_x', 'right_of:cast_x', 'anchored_to:obj_y',
                    # 'across_from:cast_x', 'behind:cast_x'. OPTIONAL — feeds
                    # FrameCastVisible.relational_position and the prompt's
                    # CAST-TO-CAST RELATIONS section (empty since 6a86509e
                    # deleted the Frame-Position-REP, its only writer).
                    "relational_position": {
                        "type": "array",
                        "items": {"type": "string", "minLength": 1, "maxLength": 80},
                        "maxItems": 4,
                    },
                    # Part A — AUTHORED grid coordinates for this cast on the top-down
                    # floorplan: +x=east (screen right), +z=north (up/away),
                    # (0,0)=room center, both clamped to -1..1. Keep them in
                    # AGREEMENT with the authored screen-space blocking above —
                    # they describe one staging (screen-space is canonical; the
                    # engine, when enabled, cross-checks from these).
                    # OPTIONAL (kept out of `required`): when absent the deterministic
                    # cold-placement fallback applies — migration-safe for pre-Part-A
                    # graphs/checkpoints that never authored coordinates.
                    "x": {"type": "number", "minimum": -1.0, "maximum": 1.0},
                    "z": {"type": "number", "minimum": -1.0, "maximum": 1.0},
                    "frame_role": {"type": "string", "enum": CAST_FRAME_ROLE_VOCAB},
                    "emotion": {"type": "string", "minLength": 1, "maxLength": 40},
                    "emotion_intensity": {"type": "number", "minimum": 0.0, "maximum": 1.0},
                    "action": {"type": "string", "minLength": 1, "maxLength": 200},
                    "movement": {"type": "string", "minLength": 1, "maxLength": 160},
                    "acting_cue": {"type": "string", "minLength": 1, "maxLength": 200},
                    "voice_quality": {"type": "string", "minLength": 1, "maxLength": 120},
                    # ── Mannequin pose detail (textual 3D interface; OPTIONAL,
                    # kept out of `required`). Refines the posture preset on the
                    # previs block figure so the pose READS in the storyboard:
                    # arms by name, torso lean and head turn in degrees.
                    # Zone placement: set to a floorplan zone_id to place this
                    # cast IN that adjacent area (x,z normalize within the zone;
                    # elevation inherited) — e.g. down in the lane below.
                    "zone": {"type": "string", "maxLength": 60},
                    "left_arm": {"type": "string", "enum": _ARM_POSE_VOCAB},
                    "right_arm": {"type": "string", "enum": _ARM_POSE_VOCAB},
                    "left_leg": {"type": "string", "enum": _LEG_POSE_VOCAB},
                    "right_leg": {"type": "string", "enum": _LEG_POSE_VOCAB},
                    # Weight distribution drives the contrapposto solve: hips
                    # shift over the supporting leg, pelvis tilts, shoulders
                    # counter — the figure reads as carrying body weight.
                    "weight_on": {"type": "string", "enum": _WEIGHT_VOCAB},
                    "torso_lean_deg": {"type": "number", "minimum": -20.0, "maximum": 60.0},
                    "head_yaw_deg": {"type": "number", "minimum": -90.0, "maximum": 90.0},
                    # + = looking UP (cross-level gaze: balcony watcher ≈ -25, looking up ≈ +35).
                    "head_pitch_deg": {"type": "number", "minimum": -60.0, "maximum": 60.0},
                },
            },
        },
    }


def _frame_contract_prop_bundle_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["prop_id", "frame_id", "fields"],
        "properties": {
            "prop_id": {"type": "string"},
            "frame_id": {"type": "string"},
            "fields": {
                "type": "object",
                "additionalProperties": False,
                "required": [
                    "active_state_tag",
                    "state",
                    "frame_role",
                    "screen_position",
                    "holder_cast_id",
                    "condition",
                    "condition_or_action",
                    "spatial_position",
                    "interacting_cast",
                ],
                "properties": {
                    "active_state_tag": {"type": "string", "minLength": 1, "maxLength": 80},
                    "state": {"type": "string", "minLength": 1, "maxLength": 80},
                    "frame_role": {"type": "string", "enum": PROP_FRAME_ROLE_VOCAB},
                    "screen_position": {"type": "string", "enum": SCREEN_POS_VOCAB},
                    "holder_cast_id": {"type": "string", "maxLength": 60},
                    "condition": {"type": "string", "minLength": 1, "maxLength": 60},
                    "condition_or_action": {"type": "string", "minLength": 1, "maxLength": 160},
                    "spatial_position": {"type": "string", "minLength": 1, "maxLength": 160},
                    "interacting_cast": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                },
            },
        },
    }


async def _run_frame_contract_writer_json(
    llm: Phase2RepLLM,
    scene: dict[str, Any],
    marker: dict[str, Any],
    frame_id: str,
    prose_paragraphs: list[str],
    previous_contract: Optional[dict[str, Any]],
    world_lock: dict[str, str],
    sem: asyncio.Semaphore,
    system_prompt: str,
    context_files: list[dict[str, str]] | None = None,
    dialogue_policy: dict[str, Any] | None = None,
    *,
    round_idx: int = 0,
    round_total: int = 1,
    round_focus: str = "",
    image_paths: list[str] | None = None,
    neighbor_sensitivities: str = "",
    schema: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Phase 2 Tier 2 worker — emit one frame's cast/prop/dialogue contract under the active creative-freedom tier.

    Part A: when ``round_total > 1`` this is one turn of the SYNCHRONOUS per-scene
    frame-authoring loop. ``round_focus`` frames the turn; ``image_paths`` carries
    the visual grounding (own top-down floorplan + own solved camera-view render +
    the labeled 3x3 storyboard board) for the vision model; ``neighbor_sensitivities``
    is the refreshed cross-frame REP text. ``previous_contract`` carries this frame's
    OWN prior-round contract so it self-corrects. ``round_total <= 1`` is the legacy
    single-pass text-only behavior.

    ``schema`` overrides the response schema (hybrid ROUND-0 work order slims
    it); ``None`` — the json-mode default — keeps today's full frame contract.
    """
    schema = schema if schema is not None else _frame_contract_schema()
    dialogue_policy = dialogue_policy or {}
    prev_block = ""
    if previous_contract:
        prev_block = "\n## Previous frame contract (for match-cut/smash-cut decisions)\n" + json.dumps(previous_contract, indent=2)[:1500]
    prose_excerpt = "\n".join(prose_paragraphs[:2])[:600]
    scene_pack = scene.get("scene_pack") or {}
    context_block = _stage2_context_file_block(context_files)
    cast_brief = {
        cid: {
            "name": (scene.get("cast_seeds") or {}).get(cid, {}).get("name", ""),
            "role": (scene.get("cast_seeds") or {}).get(cid, {}).get("role", ""),
            "state": (scene.get("cast_states") or {}).get(cid, "base"),
        }
        for cid in (marker.get("cast_in_frame") or [])
    }
    prop_brief = {
        pid: {
            "name": (scene.get("prop_seeds") or {}).get(pid, {}).get("name", ""),
            "description": str((scene.get("prop_seeds") or {}).get(pid, {}).get("description") or "")[:220],
            "narrative_significance": str((scene.get("prop_seeds") or {}).get(pid, {}).get("narrative_significance") or "")[:180],
        }
        for pid in (marker.get("prop_in_frame") or [])
    }
    # Deterministic camera-facing location view — the LOCKED background
    # source. The resolver selects the authored directional view that
    # matches the marker's cam_direction so the writer composes the
    # background from real location truth instead of inventing one.
    location_seeds = scene.get("location_seeds") or {}
    effective_loc_id = str(marker.get("location") or scene.get("location") or "").strip()
    loc_seed = location_seeds.get(effective_loc_id) or {}
    resolved_view = resolve_directional_view(loc_seed, marker.get("cam_direction"))
    location_landmarks = ", ".join(str(item) for item in (loc_seed.get("landmarks") or []))[:300]
    directional_block = ""
    if resolved_view["camera_facing"]:
        directional_block = (
            "\n## Camera-facing location view (LOCKED — compose background from this)\n"
            f"camera_facing: {resolved_view['camera_facing']}\n"
            f"location_view: {str(resolved_view['view_text'])[:400]}\n"
            f"location_landmarks: {location_landmarks}\n"
            "Compose background.visible_description from this established view. Do NOT "
            "invent a different wall, vista, or orientation — describe what is actually "
            f"seen when the camera faces {resolved_view['camera_facing']} in this location. "
            "When the view text is blank, stay consistent with the location's geography "
            "and keep the background continuous with adjacent camera angles.\n"
        )
    # Part A — per-round visual grounding + round framing. Empty on single-pass
    # (legacy text-only) runs; populated each turn of the synchronous loop.
    frame_grounding_block = ""
    if round_total > 1:
        grounding_parts = [f"\n## Authoring round {round_idx + 1} of {round_total} (synchronous — all frames in the scene advance together)\n"]
        if round_focus:
            grounding_parts.append(round_focus + "\n")
        if image_paths:
            if len(image_paths) > 1:
                grounding_parts.append(
                    "Attached images (in order): [1] your frame's TOP-DOWN FLOORPLAN with current "
                    "cast + camera markers; [2] your frame's solved CAMERA VIEW; [3] the scene's "
                    "labeled 3x3 STORYBOARD board (your frame is labeled; read it left-to-right as "
                    "the camera path). Adjust your (x,z) + camera_intent so the camera MOVES "
                    "coherently across the scene.\n"
                )
            else:
                grounding_parts.append(
                    "Attached image: your frame's TOP-DOWN FLOORPLAN with current cast + camera "
                    "markers. Place cast (x,z) + camera_intent onto this known room.\n"
                )
        else:
            grounding_parts.append(
                "No images this round — work TEXT-ONLY from the POSITION FORM: the neighbor "
                "camera/cast coordinates above and your own prior contract below. Author cast "
                "(x,z) + camera_intent from those numbers so the camera MOVES coherently across "
                "the scene.\n"
            )
        if neighbor_sensitivities:
            grounding_parts.append(
                "\n## Neighbor-frame sensitivities (REP — what changed around you this round)\n"
                + neighbor_sensitivities[:1200] + "\n"
            )
        # After the first wave, in text-only mode, attach the movement-reasoning
        # rubric so the agent justifies displacement vs a camera-only re-frame.
        if not image_paths and round_idx > 0:
            grounding_parts.append(_FRAME_MOVEMENT_REASONING_BLOCK)
        frame_grounding_block = "".join(grounding_parts)
    prompt = (
        (context_block + "\n\n" if context_block else "")
        +
        f"## Frame to contract\n"
        f"frame_id: {frame_id}\n"
        f"scene_id: {scene['scene_id']}\n"
        f"local_frame: {marker.get('local_frame', 1)}\n"
        f"\n## Scene context\n"
        f"mood: {', '.join(scene.get('mood', []))}\n"
        f"pacing: {scene.get('pacing','')}\n"
        f"location: {scene.get('location','')}\n"
        f"time_of_day: {scene.get('time_of_day','')}\n"
        f"\n## Marker\n"
        + directional_block +
        f"cast_in_frame: {marker.get('cast_in_frame', [])}\n"
        f"prop_in_frame: {marker.get('prop_in_frame', [])}\n"
        # Q2c: strong stager maps fragment (truth-pass requires these labels)
        + _fcw_stager_maps_block(marker)
        + f"stage1_shot_type_tag: {marker.get('shot_type_tag','')}\n"
        f"stage1_location_override: {marker.get('location','')}\n"
        f"stage1_blocking: {marker.get('blocking','')}\n"
        f"stage1_dialogue_hint: {marker.get('dialogue','')}\n"
        f"stage1_background_sound: {marker.get('background_sound','')}\n"
        f"stage1_background_action: {marker.get('background_action','')}\n"
        f"stage1_ambient_motion: {marker.get('ambient_motion','')}\n"
        f"stage1_suggested_duration: {marker.get('suggested_duration','')}\n"
        f"stage1_cast_states_map: {_json_excerpt(marker.get('cast_states_map'), 800)}\n"
        f"stage1_cast_frame_state_maps: {_json_excerpt(marker.get('cast_frame_state_maps'), 1200)}\n"
        f"stage1_prop_frame_state_maps: {_json_excerpt(marker.get('prop_frame_state_maps'), 800)}\n"
        f"stage1_location_frame_state: {_json_excerpt(marker.get('location_frame_state'), 800)}\n"
        f"cast_brief: {_json_excerpt(cast_brief, 1200)}\n"
        f"prop_brief: {_json_excerpt(prop_brief, 1200)}\n"
        f"Treat non-empty Stage 1 marker fields as locked source data. Copy or reflect them exactly where the schema has the matching field; only synthesize values Stage 1 left blank.\n"
        f"Emit one cast_bundles item for every cast_in_frame id and one prop_bundles item for every prop_in_frame id.\n"
        f"Author placement per the system prompt's camera system: per-cast fields.x/z on the meters-fraction grid and ALWAYS a top-level camera_intent (mode rig|focus|global; prefer rig with targets). Your screen-space blocking (screen_position/facing_direction/eye_direction/looking_at/posture) is canonical staging the renderer consumes — author it deliberately, never as a placeholder, and keep it in agreement with your coordinates.\n"
        f"Eyeline discipline: inherit the stager maps above unless the beat overrides them; looking_at names a real target (never empty), a visible target sits on the OPPOSITE screen half with facing_direction pointing toward it, eye_direction=at_target requires a resolvable looking_at, and the 180-degree line holds across a dialogue exchange.\n"
        f"Depth axis: give every visible cast a camera-distance plane (foreground/midground/background) fused with their action in composition.blocking, and fill foreground_objects/midground_detail/background_depth/depth_layers with real per-plane content — never generic tokens like 'subjects' or 'near, mid, far'.\n"
        f"Namespace field_sensitivities paths (cast.<id>.*, prop.<id>.*) and include relation_axis + rhythm_role on every item.\n"
        + frame_grounding_block
        + _creative_freedom_prompt_block(dialogue_policy)
        + f"Honor this tier when setting the dialogue.coverage field: at strict/balanced never invent spoken lines, "
        f"only reflect Stage 1 dialogue the marker already carries; at creative/unbounded you may mark coverage for "
        f"newly warranted lines that respect the permission and avoid the listed failure_modes.\n"
        f"\n## Prose context (atmosphere only — do not narrate)\n"
        f"{prose_excerpt}\n"
        f"\n## Stage 1 Scene Pack Summary\n{str(scene_pack.get('summary') or '')[:900]}\n"
        f"\n## World Lock\nera: {world_lock.get('era','')}\n"
        + prev_block
    )
    # Distinct cache key per round so a caching/checkpointing layer doesn't serve
    # round-N-1's contract for round N. Single-pass keeps the legacy key.
    # Q3: append spine-packet hash so spine edits never replay stale FCW cache.
    spine_suffix = _spine_cache_suffix(context_files)
    cache_key = (
        f"frame_contract:{frame_id}{spine_suffix}"
        if round_total <= 1
        else f"frame_contract:{frame_id}:r{round_idx + 1}of{round_total}{spine_suffix}"
    )
    async with sem:
        return await _phase2_generate_json(
            llm,
            image_paths=image_paths,
            schema=schema, prompt=prompt, system_prompt=system_prompt,
            model=PHASE2_NODE_MODEL,
            temperature=_phase2_temperature(dialogue_policy, ceiling=0.7),
            max_tokens=PHASE2_NODE_MAX_TOKENS,
            cache_key=cache_key,
        )


# ─── Hybrid REP chunk authoring (MORPHEUSWIRE_PHASE2_AUTHORING_FORMAT=hybrid) ─
# Gate-3 scope (docs/rep_migration_workflow.md §3.3): ROUND 0 — one slim
# json_schema WORK ORDER per frame (structure only, rep_work_order.md) —
# then ROUND 1 — four plain-text chunk calls (STORY | BLOCKING | IMAGE-START |
# VIDEO-RESOLVE) on the chunk provider, extracted/linted by
# pipeline/graph/rep_chunks.py and assembled mechanically into the slim
# contract. Round-1-only: no barrier re-solve, no θ, no ripple rounds (those
# are Stage 4). Fallback ladder per chunk: one retry with lint feedback, then
# the CURRENT full-json frame-contract call for that frame only.
#
# INERT by default: every import below is lazy and every entry point is
# guarded by _phase2_hybrid_authoring(), so with the env flag unset (or
# =json) the existing path executes exactly as before.

_HYBRID_CHUNK_PROMPT_FILES = {
    "story": "stage2/phase2/rep_story.md",
    "blocking": "stage2/phase2/rep_blocking.md",
    "image_start": "stage2/phase2/rep_image_start.md",
    "video_resolve": "stage2/phase2/rep_video_resolve.md",
}

_HYBRID_TELEMETRY_KEYS = (
    "frames", "frame_rounds", "chunk_calls", "lint_retries", "grok_fallbacks",
)


class _HybridChunkError(Exception):
    """One chunk failed extraction/lint twice — the frame falls back to the
    full-json frame-contract call (the existing code path)."""

    def __init__(self, kind: str, detail: str) -> None:
        super().__init__(f"chunk {kind} failed after lint retry: {detail}")
        self.kind = kind
        self.detail = detail


def _phase2_hybrid_authoring() -> bool:
    """True iff the hybrid REP chunk-authoring path is active.

    Cheap env pre-check keeps the default json path free of any rep_chunks
    import: with the flag unset (or =json) this returns False without
    importing anything new."""
    raw = (os.environ.get("MORPHEUSWIRE_PHASE2_AUTHORING_FORMAT") or "").strip().lower()
    if raw != "hybrid":
        return False
    from pipeline.graph import rep_chunks

    return rep_chunks.authoring_format() == "hybrid"


async def _run_frame_contract_writer(
    llm: Phase2RepLLM,
    scene: dict[str, Any],
    marker: dict[str, Any],
    frame_id: str,
    prose_paragraphs: list[str],
    previous_contract: Optional[dict[str, Any]],
    world_lock: dict[str, str],
    sem: asyncio.Semaphore,
    system_prompt: str,
    context_files: list[dict[str, str]] | None = None,
    dialogue_policy: dict[str, Any] | None = None,
    *,
    round_idx: int = 0,
    round_total: int = 1,
    round_focus: str = "",
    image_paths: list[str] | None = None,
    neighbor_sensitivities: str = "",
    hybrid_state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Tier-2 frame-author dispatcher: hybrid two-step when
    MORPHEUSWIRE_PHASE2_AUTHORING_FORMAT=hybrid, else today's single
    full-json frame-contract call (byte-identical json path)."""
    if _phase2_hybrid_authoring():
        return await _run_frame_contract_writer_hybrid(
            llm, scene, marker, frame_id, prose_paragraphs, previous_contract,
            world_lock, sem, system_prompt, context_files, dialogue_policy,
            round_idx=round_idx, round_total=round_total, round_focus=round_focus,
            image_paths=image_paths, neighbor_sensitivities=neighbor_sensitivities,
            hybrid_state=hybrid_state,
        )
    return await _run_frame_contract_writer_json(
        llm, scene, marker, frame_id, prose_paragraphs, previous_contract,
        world_lock, sem, system_prompt, context_files, dialogue_policy,
        round_idx=round_idx, round_total=round_total, round_focus=round_focus,
        image_paths=image_paths, neighbor_sensitivities=neighbor_sensitivities,
    )


def _init_hybrid_wave_state(
    frame_spawn: list[tuple[dict[str, Any], dict[str, Any], str]],
) -> dict[str, Any]:
    """Shared per-wave registry for the hybrid path.

    - ``next_frame_id``: N → N+1 within the same scene only (scene-hermetic;
      cross-scene pairs are always cuts, design lock §1.2/§1.4);
    - ``opening_hint``: deterministic Stage-1 opening hint per frame — the
      video_resolve seam target while the next frame's image_start prose has
      not yet landed in this wave;
    - ``image_start_prose``: filled as image_start chunks complete, so a
      video_resolve authored later in the wave lands on the real still;
    - ``telemetry``: per-scene chunk-call / lint-retry / fallback counters.
    """
    next_frame_id: dict[str, str] = {}
    opening_hint: dict[str, str] = {}
    prev_by_scene: dict[str, str] = {}
    for scene, marker, frame_id in frame_spawn:
        sid = scene["scene_id"]
        if sid in prev_by_scene:
            next_frame_id[prev_by_scene[sid]] = frame_id
        prev_by_scene[sid] = frame_id
        hint_parts = [str(marker.get("description") or "").strip()]
        if marker.get("cast_frame_state_maps"):
            hint_parts.append(
                "cast_frame_states: " + _json_excerpt(marker.get("cast_frame_state_maps"), 400)
            )
        opening_hint[frame_id] = " | ".join(part for part in hint_parts if part)[:600]
    return {
        "next_frame_id": next_frame_id,
        "opening_hint": opening_hint,
        "image_start_prose": {},
        "telemetry": {},
    }


def _hybrid_marker_dialogue_lines(marker: dict[str, Any]) -> list[str]:
    """Verbatim dialogue lines the STORY chunk must carry (structured
    pass-through; same records _apply_dialogue_plan_to_stagers binds)."""
    lines: list[str] = []
    for record in marker.get("dialogue_lines") or []:
        if isinstance(record, dict):
            line = str(record.get("line") or "").strip()
            if line:
                lines.append(line)
    return lines


def _hybrid_chunk_user_message(
    kind: str,
    scene: dict[str, Any],
    marker: dict[str, Any],
    frame_id: str,
    work_order: dict[str, Any],
    *,
    next_frame_hint: str = "",
    dialogue_policy: dict[str, Any] | None = None,
) -> str:
    """Compact work-order rendering for one chunk call: the round-0
    structured fields + the scene/frame situation + the same LOCKED Stage-1
    marker data the frame-contract-writer prompt carries (keep the stage1_*
    lines in sync with _run_frame_contract_writer_json's prompt)."""
    location_seeds = scene.get("location_seeds") or {}
    effective_loc_id = str(marker.get("location") or scene.get("location") or "").strip()
    loc_seed = location_seeds.get(effective_loc_id) or {}
    resolved_view = resolve_directional_view(loc_seed, marker.get("cam_direction"))
    directional_block = ""
    if resolved_view["camera_facing"]:
        location_landmarks = ", ".join(str(item) for item in (loc_seed.get("landmarks") or []))[:300]
        directional_block = (
            "\n## Camera-facing location view (LOCKED — compose background from this)\n"
            f"camera_facing: {resolved_view['camera_facing']}\n"
            f"location_view: {str(resolved_view['view_text'])[:400]}\n"
            f"location_landmarks: {location_landmarks}\n"
        )
    parts = [
        "## Work order (structured — locked this round; do NOT restate as data, "
        "write the prose it demands)\n"
        f"{_json_excerpt(work_order, 4000)}\n",
        "## Frame\n"
        f"frame_id: {frame_id}\n"
        f"scene_id: {scene['scene_id']}\n"
        f"local_frame: {marker.get('local_frame', 1)}\n",
        "## Scene context\n"
        f"mood: {', '.join(scene.get('mood', []))}\n"
        f"pacing: {scene.get('pacing','')}\n"
        f"location: {scene.get('location','')}\n"
        f"time_of_day: {scene.get('time_of_day','')}\n",
        "## Marker (locked Stage-1 source data)\n"
        f"cam_direction: {marker.get('cam_direction','')}\n"
        + directional_block +
        f"cast_in_frame: {marker.get('cast_in_frame', [])}\n"
        f"prop_in_frame: {marker.get('prop_in_frame', [])}\n"
        f"has_dialogue: {marker.get('has_dialogue')}\n"
        f"stage1_description: {marker.get('description','')}\n"
        f"stage1_shot_type_tag: {marker.get('shot_type_tag','')}\n"
        f"stage1_blocking: {marker.get('blocking','')}\n"
        f"stage1_dialogue_hint: {marker.get('dialogue','')}\n"
        f"stage1_background_sound: {marker.get('background_sound','')}\n"
        f"stage1_background_action: {marker.get('background_action','')}\n"
        f"stage1_ambient_motion: {marker.get('ambient_motion','')}\n"
        f"stage1_suggested_duration: {marker.get('suggested_duration','')}\n"
        f"stage1_cast_frame_state_maps: {_json_excerpt(marker.get('cast_frame_state_maps'), 800)}\n"
        f"stage1_prop_frame_state_maps: {_json_excerpt(marker.get('prop_frame_state_maps'), 600)}\n"
        f"stage1_location_frame_state: {_json_excerpt(marker.get('location_frame_state'), 600)}\n"
        "Treat non-empty Stage 1 marker fields as locked source data.\n",
    ]
    if kind == "story":
        lines = _hybrid_marker_dialogue_lines(marker)
        tier = str((dialogue_policy or {}).get("creative_freedom") or "balanced")
        parts.append(
            "## Dialogue (structured pass-through — verbatim on strict/balanced tiers)\n"
            f"tier: {tier}\n"
            + ("\n".join(lines) + "\n" if lines else "(no dialogue lines bound to this frame)\n")
        )
    if kind == "video_resolve":
        parts.append(
            "## Seam target — the NEXT frame's opening still your motion must land on\n"
            + (next_frame_hint or "(scene-final frame — land on a held, settled end state)")
            + "\n"
        )
    return "\n".join(parts)


def _hybrid_chunk_lint_errors(
    kind: str,
    chunk: Any,
    lint_order: dict[str, Any],
    dialogue_lines: list[str],
    tier: str,
) -> list[Any]:
    """Deterministic error-severity findings for one extracted chunk
    (rep_chunks lint suite; coverage lint already folds the image_start
    motion-verb lint in)."""
    from pipeline.graph import rep_chunks

    findings = list(rep_chunks.lint_coverage(kind, chunk.prose, lint_order))
    if kind == rep_chunks.CHUNK_BLOCKING:
        findings.extend(rep_chunks.lint_blocking(chunk.prose))
    if kind == rep_chunks.CHUNK_STORY:
        findings.extend(rep_chunks.lint_dialogue_verbatim(chunk.prose, dialogue_lines, tier))
    if not chunk.prose.strip():
        findings.append(rep_chunks.LintFinding(
            kind="empty_chunk",
            message=f"{kind} chunk returned no prose body",
            severity="error",
        ))
    findings.extend(chunk.lint_notes)
    return [f for f in findings if f.severity == "error"]


async def _author_hybrid_chunk(
    chunk_client: Any,
    kind: str,
    *,
    scene: dict[str, Any],
    marker: dict[str, Any],
    frame_id: str,
    work_order: dict[str, Any],
    sem: asyncio.Semaphore,
    dialogue_policy: dict[str, Any],
    next_frame_hint: str,
    telemetry: dict[str, int],
    round_no: int = 1,
    round_context: str = "",
) -> Any:
    """Per-round worker for one chunk: plain-text call → extract → lint →
    ONE retry with lint feedback → _HybridChunkError (frame-level Grok
    fallback). Cache key rep_chunk:<frame_id>:<kind>:r<N> (drift_report
    attribution twin of frame_contract:<frame_id>:rNofM). ``round_context``
    carries the revision-round block (θ line + this frame's sensitivity
    inbox + the revise-only discipline) on rounds > 1."""
    from agent_prompts import load_system_prompt
    from pipeline.graph import rep_chunks

    system_prompt = load_system_prompt(
        _HYBRID_CHUNK_PROMPT_FILES[kind], fallback=f"(rep {kind} chunk prompt missing)"
    )
    base_message = _hybrid_chunk_user_message(
        kind, scene, marker, frame_id, work_order,
        next_frame_hint=next_frame_hint, dialogue_policy=dialogue_policy,
    ) + round_context
    lint_order: dict[str, Any] = {
        **(work_order if isinstance(work_order, dict) else {}),
        "cast_in_frame": list(marker.get("cast_in_frame") or []),
        "cast_names": {
            cid: str((scene.get("cast_seeds") or {}).get(cid, {}).get("name") or "")
            for cid in (marker.get("cast_in_frame") or [])
        },
        "next_frame_opening_pose": next_frame_hint if kind == rep_chunks.CHUNK_VIDEO_RESOLVE else "",
    }
    dialogue_lines = _hybrid_marker_dialogue_lines(marker) if kind == rep_chunks.CHUNK_STORY else []
    tier = str(dialogue_policy.get("creative_freedom") or "balanced")

    feedback = ""
    last_detail = ""
    for attempt in range(2):
        try:
            async with sem:
                telemetry["chunk_calls"] += 1
                raw = await chunk_client.generate_plain_text(
                    prompt=base_message + feedback,
                    system_prompt=system_prompt,
                    task_hint=f"rep_chunk_{kind}",
                    temperature=_phase2_temperature(dialogue_policy),
                    max_tokens=PHASE2_NODE_MAX_TOKENS,
                    cache_key=f"rep_chunk:{frame_id}:{kind}:r{round_no}",
                )
            chunk = rep_chunks.extract_chunk(kind, raw)
            errors = _hybrid_chunk_lint_errors(kind, chunk, lint_order, dialogue_lines, tier)
            if not errors:
                return chunk
            last_detail = "; ".join(f.message for f in errors)
        except Exception as exc:  # noqa: BLE001 - provider failure joins the retry→fallback ladder
            last_detail = f"{type(exc).__name__}: {exc}"
        if attempt == 0:
            telemetry["lint_retries"] += 1
            feedback = (
                "\n\n## Lint feedback — your previous response failed these checks "
                "(fix ALL of them, keep the required output format)\n- "
                + last_detail.replace("; ", "\n- ")
            )
    raise _HybridChunkError(kind, last_detail)


async def _run_frame_contract_writer_hybrid(
    llm: Phase2RepLLM,
    scene: dict[str, Any],
    marker: dict[str, Any],
    frame_id: str,
    prose_paragraphs: list[str],
    previous_contract: Optional[dict[str, Any]],
    world_lock: dict[str, str],
    sem: asyncio.Semaphore,
    system_prompt: str,
    context_files: list[dict[str, str]] | None = None,
    dialogue_policy: dict[str, Any] | None = None,
    *,
    round_idx: int = 0,
    round_total: int = 1,
    round_focus: str = "",
    image_paths: list[str] | None = None,
    neighbor_sensitivities: str = "",
    hybrid_state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Two-step hybrid Tier-2 frame author (Gate 3, round-1-only).

    ROUND 0: the same json_schema call pattern/prompt as the json path but
    with rep_work_order.md + the slim structured-only schema. ROUND 1: four
    chunk calls on the chunk provider, then rep_chunks.assemble_contract —
    the assembled dict returns through the exact seam a json-mode contract
    does (checkpoint validation, bundle folding, REP wave, sensitivity
    publish, _render_frame_contract) with no downstream special-casing.
    ``system_prompt`` (the full frame-contract-writer prompt) is kept for
    the per-frame Grok fallback only.
    """
    from agent_prompts import load_system_prompt
    from pipeline.graph import rep_chunks
    from pipeline.llm.phase2_chunk_client import get_chunk_client

    dialogue_policy = dialogue_policy or {}
    state = hybrid_state if isinstance(hybrid_state, dict) else _init_hybrid_wave_state(
        [(scene, marker, frame_id)]
    )
    telemetry = state.setdefault("telemetry", {}).setdefault(
        scene["scene_id"], dict.fromkeys(_HYBRID_TELEMETRY_KEYS, 0)
    )
    revision_round = round_idx > 0 and isinstance(previous_contract, dict) \
        and bool(previous_contract.get("cast_bundles"))
    telemetry["frame_rounds"] += 1
    if not revision_round:
        telemetry["frames"] += 1

    if revision_round:
        # Revision rounds re-read the settled FORM (the prior round's contract
        # after the barrier), never a fresh Grok work order: the protocol
        # coordinates via θ + inboxes, agents only think (plan §0).
        work_order = copy.deepcopy(previous_contract)
        # "Re-emit only unresolved" is enforced MECHANICALLY: this round's
        # [sens] emission REPLACES the frame's outgoing set. Without this the
        # passthrough copies round N-1's items and _apply_sens_tag appends the
        # re-emitted ones — observed as monotonic growth (77→98→128), never
        # resolution. The consumed inbox is dropped for the same reason; the
        # barrier re-routes whatever the new emission still targets.
        work_order["field_sensitivities"] = []
        work_order.pop("incoming_sensitivities", None)
    else:
        # ROUND 0 — the work order (structure only).
        sp_work_order = load_system_prompt(
            "stage2/phase2/rep_work_order.md", fallback="(rep work order prompt missing)"
        )
        work_order = await _run_frame_contract_writer_json(
            llm, scene, marker, frame_id, prose_paragraphs, previous_contract,
            world_lock, sem, sp_work_order, context_files, dialogue_policy,
            round_idx=round_idx, round_total=round_total, round_focus=round_focus,
            image_paths=image_paths, neighbor_sensitivities=neighbor_sensitivities,
            schema=rep_chunks.slim_work_order_schema(_frame_contract_schema()),
        )

    # Revision context (rounds > 1): θ + this frame's sensitivity inbox +
    # the revise-only discipline. Empty on round 1.
    round_context = ""
    if revision_round:
        theta_line = str((state.get("theta_line") or {}).get(scene["scene_id"]) or "")
        inbox = previous_contract.get("incoming_sensitivities") or []
        round_context = (
            "\n## Coordination round "
            f"{round_idx + 1} — shared scene state moved; reconcile\n"
            + (theta_line + "\n" if theta_line else "")
            + (
                "Sensitivities addressed to THIS frame (from neighbors' [sens] lines):\n"
                + _json_excerpt(inbox, 1200) + "\n"
                if inbox else "No sensitivities were addressed to this frame.\n"
            )
            + "Revise your chunk ONLY where the θ state or an addressed sensitivity "
              "moved against it; otherwise re-state it unchanged. Re-emit [sens] "
              "lines ONLY for conditions still unresolved.\n"
              "IMAGE-START discipline still applies on revision: the still stays a "
              "motionless held state — do NOT import motion language from the "
              "transition/resolve fields in the form above.\n"
        )

    # Seam hint for VIDEO-RESOLVE: the NEXT frame's image_start prose when it
    # already landed in this wave, else its Stage-1 opening hint.
    next_fid = str((state.get("next_frame_id") or {}).get(frame_id) or "")
    next_frame_hint = ""
    if next_fid:
        next_frame_hint = (
            str((state.get("image_start_prose") or {}).get(next_fid) or "")
            or str((state.get("opening_hint") or {}).get(next_fid) or "")
        )

    # ROUND 1 — four parallel chunk calls, per-chunk retry ladder.
    chunk_client = get_chunk_client()
    results = await asyncio.gather(
        *(
            _author_hybrid_chunk(
                chunk_client, kind,
                scene=scene, marker=marker, frame_id=frame_id,
                work_order=work_order, sem=sem, dialogue_policy=dialogue_policy,
                next_frame_hint=next_frame_hint if kind == rep_chunks.CHUNK_VIDEO_RESOLVE else "",
                telemetry=telemetry,
                round_no=round_idx + 1,
                round_context=round_context,
            )
            for kind in rep_chunks.CHUNK_KINDS
        ),
        return_exceptions=True,
    )
    for result in results:
        if isinstance(result, BaseException) and not isinstance(result, Exception):
            raise result  # CancelledError and friends must propagate
    failures = [r for r in results if isinstance(r, Exception)]
    if failures:
        telemetry["grok_fallbacks"] += 1
        logger.warning(
            "phase2_node_rep hybrid %s: %s — falling back to the full-json "
            "frame contract for this frame only",
            frame_id, failures[0],
        )
        return await _run_frame_contract_writer_json(
            llm, scene, marker, frame_id, prose_paragraphs, previous_contract,
            world_lock, sem, system_prompt, context_files, dialogue_policy,
            round_idx=round_idx, round_total=round_total, round_focus=round_focus,
            image_paths=image_paths, neighbor_sensitivities=neighbor_sensitivities,
        )

    chunks = dict(zip(rep_chunks.CHUNK_KINDS, results))
    contract = rep_chunks.assemble_contract(work_order, chunks)
    contract.setdefault("frame_id", frame_id)  # checkpoint validator keys on it
    image_chunk = chunks.get(rep_chunks.CHUNK_IMAGE_START)
    if image_chunk is not None and image_chunk.prose:
        state.setdefault("image_start_prose", {})[frame_id] = image_chunk.prose
    return contract


def _log_hybrid_chunk_summary(
    hybrid_state: dict[str, Any],
    frames_by_scene: dict[str, list[str]],
    summary: dict[str, Any],
) -> None:
    """One telemetry line per scene (pattern-matches the r2_option1 completion
    summary) + persist the counters into the phase2_node_rep summary JSON."""
    scenes: dict[str, dict[str, Any]] = {}
    totals = dict.fromkeys(_HYBRID_TELEMETRY_KEYS, 0)
    telemetry = hybrid_state.get("telemetry") or {}
    for sid in frames_by_scene:
        t = telemetry.get(sid) or dict.fromkeys(_HYBRID_TELEMETRY_KEYS, 0)
        # Plan §6 metric: fallbacks per CHUNK-AUTHORING ATTEMPT (frame-rounds),
        # so multi-round runs can't push the rate past 1.0.
        attempts = t.get("frame_rounds") or t.get("frames") or 0
        rate = (t["grok_fallbacks"] / attempts) if attempts else 0.0
        scenes[sid] = {**t, "fallback_rate": round(rate, 4)}
        for key in totals:
            totals[key] += int(t.get(key, 0))
        logger.info(
            "phase2_node_rep hybrid_chunks complete: scene=%s frames=%d "
            "frame_rounds=%d chunk_calls=%d lint_retries=%d grok_fallbacks=%d "
            "fallback_rate=%.3f",
            sid, t.get("frames", 0), t.get("frame_rounds", 0), t.get("chunk_calls", 0),
            t.get("lint_retries", 0), t.get("grok_fallbacks", 0), rate,
        )
    total_attempts = totals["frame_rounds"] or totals["frames"]
    total_rate = (totals["grok_fallbacks"] / total_attempts) if total_attempts else 0.0
    summary["hybrid_chunks"] = {
        "scenes": scenes,
        "totals": {**totals, "fallback_rate": round(total_rate, 4)},
    }


def _apply_hybrid_barrier(
    frame_spawn: list[tuple[dict[str, Any], dict[str, Any], str]],
    best_contract: dict[str, Any],
    t0_result: dict[str, Any],
    summary: dict[str, Any],
    hybrid_state: dict[str, Any],
    *,
    round_index: int,
) -> None:
    """Stage-4 deterministic REP barrier, run per chunk round (plan §1).

    Per scene: wall-snap + deterministic fills, engine re-solve
    (_cold_place_from_contract), scene θ, sensitivity routing into addressee
    ``incoming_sensitivities`` inboxes, and the advisory §1.2 seam check.
    ``best_contract`` entries are replaced with the barrier's returned copies
    (the next round's revision calls read the settled form + inbox from
    them); θ lines land in ``hybrid_state["theta_line"]`` for the round-N+1
    prompts; findings persist per round under ``summary["rep_barrier"]``.
    Additive: any per-scene failure logs and skips, never fails the wave.
    θ's TENSION_CURVE derives from the forms until the Grok scene contract
    authors it (rep_scene_contract.md wiring is a later refinement).
    """
    from pipeline.graph import rep_barrier

    by_scene: dict[str, list[str]] = {}
    scene_order: list[str] = []
    scene_by_id: dict[str, dict[str, Any]] = {}
    meta_by_frame: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
    for scene, marker, frame_id in frame_spawn:
        sid = scene["scene_id"]
        if sid not in by_scene:
            by_scene[sid] = []
            scene_order.append(sid)
            scene_by_id[sid] = scene
        if isinstance(best_contract.get(frame_id), dict):
            by_scene[sid].append(frame_id)
        meta_by_frame[frame_id] = (scene, marker)

    def _solve(contract: dict[str, Any]) -> dict[str, Any] | None:
        meta = meta_by_frame.get(str(contract.get("frame_id") or ""))
        if not meta:
            return None
        s, m = meta
        try:
            return _cold_place_from_contract(contract, m, s, t0_result)
        except Exception:  # noqa: BLE001 - re-solve is advisory input to θ/seams
            return None

    report: dict[str, Any] = {}
    theta_lines = hybrid_state.setdefault("theta_line", {})
    for pos, sid in enumerate(scene_order):
        frame_ids = by_scene[sid]
        if not frame_ids:
            continue
        scene = scene_by_id[sid]
        scene_loc = str(
            (t0_result.get("scene_location") or {}).get(sid)
            or scene.get("location") or ""
        )
        location_by_frame = {
            fid: str(meta_by_frame[fid][1].get("location") or scene_loc)
            for fid in frame_ids
        }
        next_scene_first = None
        for later_sid in scene_order[pos + 1:]:
            if by_scene[later_sid]:
                next_scene_first = best_contract.get(by_scene[later_sid][0])
                break
        try:
            bounds = rep_barrier.scene_bounds_from_floorplan(
                _frame_authoring_floorplan_for(scene, t0_result)
            )
            result = rep_barrier.run_barrier(
                sid,
                [best_contract[fid] for fid in frame_ids],
                scene_contract=None,
                round_index=round_index,
                scene_bounds=bounds,
                solve_fn=_solve,
                next_scene_first=next_scene_first,
                location_by_frame=location_by_frame,
            )
        except Exception as exc:  # noqa: BLE001 - barrier is additive
            logger.warning("rep_barrier failed for scene %s: %s", sid, exc)
            continue
        emitted = inboxed = 0
        for fid, contract in zip(frame_ids, result.contracts):
            best_contract[fid] = contract
            emitted += len(contract.get("field_sensitivities") or [])
            inboxed += len(contract.get("incoming_sensitivities") or [])
        theta_lines[sid] = rep_barrier.serialize_theta(result.theta)
        report[sid] = {
            "theta": result.theta,
            "theta_line": theta_lines[sid],
            "seam_findings": [f.to_dict() for f in result.seam_findings],
            "consensus_log": result.consensus_log,
            "snaps": sum(1 for e in result.fill_log if e.get("kind") == "snap"),
            "fills": sum(1 for e in result.fill_log if e.get("kind") == "fill"),
            "sensitivities_emitted": emitted,
            "sensitivities_routed": result.routed_count,
            "sensitivities_inboxed": inboxed,
            "cross_scene_anchor_sensitivities": len(result.anchor_sensitivities),
        }
        # Gate-4 evidence: sensitivities visibly resolve round-over-round.
        logger.info(
            "rep_barrier round=%d scene=%s frames=%d sens_emitted=%d routed=%d "
            "inboxed=%d seam_cuts=%d",
            round_index, sid, len(frame_ids), emitted, result.routed_count, inboxed,
            sum(1 for f in result.seam_findings if f.verdict == "CUT" and not f.exempt),
        )
    if report:
        summary.setdefault("rep_barrier", {})[f"round_{round_index}"] = report


# ─── Legacy bundle writer schemas ──────────────────────────────────────────
# Retained for compatibility and focused tests, but the live coordinator now
# extracts cast/prop bundles from FrameContractWriter JSON instead of calling
# these per-node writers.


def _join_contract_parts(*parts: Any) -> str:
    values: list[str] = []
    seen: set[str] = set()
    for part in parts:
        if isinstance(part, (list, tuple, set)):
            text = ", ".join(str(item).strip() for item in part if str(item or "").strip())
        else:
            text = str(part or "").strip()
        if not text:
            continue
        key = text.lower()
        if key in seen:
            continue
        seen.add(key)
        values.append(text)
    return "; ".join(values)


def _contract_flat_field(contract: dict[str, Any], field_name: str) -> str:
    direct = str(contract.get(field_name) or "").strip()
    if direct and field_name != "shot_description":
        return direct

    comp = contract.get("composition") if isinstance(contract.get("composition"), dict) else {}
    env = contract.get("environment") if isinstance(contract.get("environment"), dict) else {}
    light = env.get("lighting") if isinstance(env.get("lighting"), dict) else {}
    atmo = env.get("atmosphere") if isinstance(env.get("atmosphere"), dict) else {}
    bg = contract.get("background") if isinstance(contract.get("background"), dict) else {}
    direct_block = contract.get("directing") if isinstance(contract.get("directing"), dict) else {}

    if field_name == "shot_description":
        return _join_contract_parts(
            direct,
            _join_contract_parts(comp.get("shot"), comp.get("angle"), comp.get("movement"), comp.get("focus")),
            comp.get("placement"),
            comp.get("grouping"),
            comp.get("blocking"),
            comp.get("depth_of_field"),
            comp.get("lens_feel"),
            _shot_variation_summary(contract),
            direct_block.get("dramatic_purpose"),
            direct_block.get("beat_turn"),
            direct_block.get("pov_owner"),
            direct_block.get("power_dynamic"),
            direct_block.get("camera_motivation"),
            direct_block.get("movement_motivation"),
            direct_block.get("movement_path"),
            direct_block.get("reaction_target"),
        )
    if field_name == "lighting":
        return _join_contract_parts(
            light.get("direction"),
            light.get("quality"),
            light.get("color_temp"),
            light.get("motivated_source"),
        )
    if field_name == "background_visual_description":
        return _join_contract_parts(
            bg.get("visible_description"),
            bg.get("background_action"),
            bg.get("depth_layers"),
            env.get("foreground_objects"),
            env.get("midground_detail"),
            env.get("background_depth"),
            atmo.get("weather"),
            atmo.get("ambient_motion"),
            direct_block.get("background_life"),
        )
    if field_name == "sfx_description":
        return str(bg.get("background_sound") or "").strip()
    if field_name == "atmospheric_sound_description":
        return _join_contract_parts(bg.get("background_music"), atmo.get("ambient_motion"))
    return ""


def _per_cast_bundle_schema(cast_id: str) -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["cast_id", "frame_id", "fields"],
        "properties": {
            "cast_id": {"type": "string", "enum": [cast_id]},
            "frame_id": {"type": "string"},
            "fields": {
                "type": "object",
                "additionalProperties": False,
                "required": ["active_state_tag", "active_age",
                             "screen_position", "facing_direction", "eye_direction",
                             "looking_at", "posture", "frame_role",
                             "emotion", "emotion_intensity", "action",
                             "movement", "acting_cue", "voice_quality"],
                "properties": {
                    "active_state_tag": {"type": "string", "minLength": 1, "maxLength": 80},
                    "active_age": {"type": "string", "minLength": 1, "maxLength": 80},
                    "screen_position": {"type": "string", "enum": SCREEN_POS_VOCAB},
                    "facing_direction": {"type": "string", "enum": FACING_VOCAB},
                    "eye_direction": {"type": "string", "enum": EYE_DIR_VOCAB},
                    "looking_at": {"type": "string", "minLength": 1, "maxLength": 80},
                    "posture": {"type": "string", "enum": POSTURE_VOCAB},
                    "frame_role": {"type": "string", "enum": CAST_FRAME_ROLE_VOCAB},
                    "emotion": {"type": "string", "minLength": 1, "maxLength": 40},
                    "emotion_intensity": {"type": "number", "minimum": 0.0, "maximum": 1.0},
                    "action": {"type": "string", "minLength": 1, "maxLength": 200},
                    "movement": {"type": "string", "minLength": 1, "maxLength": 160},
                    "acting_cue": {"type": "string", "minLength": 1, "maxLength": 200},
                    "voice_quality": {"type": "string", "minLength": 1, "maxLength": 120},
                },
            },
        },
    }


async def _run_per_cast_bundle(
    llm: Phase2RepLLM,
    cast_id: str,
    frame_id: str,
    scene: dict[str, Any],
    marker: dict[str, Any],
    contract_shell: dict[str, Any],
    cast_seed: dict[str, str],
    cast_states: dict[str, str],
    previous_bundle: Optional[dict[str, Any]],
    sem: asyncio.Semaphore,
    system_prompt: str,
) -> dict[str, Any]:
    schema = _per_cast_bundle_schema(cast_id)
    state_tag_for_frame = cast_states.get(cast_id, "base")
    screen_position_hint = (marker.get("screen_position_map") or {}).get(cast_id, "")
    looking_at_hint = (marker.get("looking_at_map") or {}).get(cast_id, "")
    facing_hint = (marker.get("facing_towards_map") or {}).get(cast_id, "")
    eye_hint = (marker.get("eye_direction_map") or {}).get(cast_id, "")
    stage1_cast_state_hints = {
        field: ((marker.get("cast_frame_state_maps") or {}).get(field) or {}).get(cast_id, "")
        for field in CAST_FRAME_STATE_MAP_FIELDS
        if isinstance((marker.get("cast_frame_state_maps") or {}).get(field), dict)
    }
    prev_block = ""
    if previous_bundle:
        prev_block = "\n## Previous frame's same-cast bundle\n" + json.dumps(previous_bundle.get("fields", {}), indent=2)[:600]

    prompt = (
        f"## Cast bundle for ({cast_id}, {frame_id})\n"
        f"name: {cast_seed.get('name','')}\n"
        f"build: {cast_seed.get('build','')}\n"
        f"role: {cast_seed.get('role','')}\n"
        f"current_state_tag: {state_tag_for_frame}\n"
        f"\n## Frame context\n"
        f"scene mood: {', '.join(scene.get('mood', []))}\n"
        f"pacing: {scene.get('pacing','')}\n"
        f"cast_in_frame: {marker.get('cast_in_frame', [])}\n"
        f"prop_in_frame: {marker.get('prop_in_frame', [])}\n"
        f"stage1_frame_description: {marker.get('description','')}\n"
        f"stage1_blocking: {marker.get('blocking','')}\n"
        f"\n## Contract shell hints (already chosen)\n"
        f"shot_description: {_contract_flat_field(contract_shell, 'shot_description')}\n"
        f"background_visual_description: {_contract_flat_field(contract_shell, 'background_visual_description')}\n"
        f"lighting: {_contract_flat_field(contract_shell, 'lighting')}\n"
        f"\n## Stager hints\n"
        f"screen_position: {screen_position_hint}\n"
        f"looking_at: {looking_at_hint}\n"
        f"facing: {facing_hint}\n"
        f"eye_direction: {eye_hint}\n"
        f"cast_frame_state_hints: {json.dumps(stage1_cast_state_hints, ensure_ascii=False)}\n"
        f"Use Stage 1 cast_frame_state_hints as locked baseline values. Copy every non-empty hint into the matching field exactly; only synthesize blank or generic fields.\n"
        + prev_block
    )
    async with sem:
        return await llm.generate_json(
            schema=schema, prompt=prompt, system_prompt=system_prompt,
            model=PHASE2_NODE_MODEL, temperature=PHASE2_NODE_TEMPERATURE,
            max_tokens=900,
            cache_key=f"per_cast_bundle:{frame_id}:{cast_id}",
        )


def _per_prop_bundle_schema(prop_id: str) -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["prop_id", "frame_id", "fields"],
        "properties": {
            "prop_id": {"type": "string", "enum": [prop_id]},
            "frame_id": {"type": "string"},
            "fields": {
                "type": "object",
                "additionalProperties": False,
                "required": ["active_state_tag", "state", "frame_role", "screen_position",
                             "holder_cast_id", "condition", "condition_or_action",
                             "spatial_position", "interacting_cast"],
                "properties": {
                    "active_state_tag": {"type": "string", "minLength": 1, "maxLength": 80},
                    "state": {"type": "string", "minLength": 1, "maxLength": 80},
                    "frame_role": {"type": "string", "enum": PROP_FRAME_ROLE_VOCAB},
                    "screen_position": {"type": "string", "enum": SCREEN_POS_VOCAB},
                    "holder_cast_id": {"type": "string", "maxLength": 60},
                    "condition": {"type": "string", "minLength": 1, "maxLength": 60},
                    "condition_or_action": {"type": "string", "minLength": 1, "maxLength": 160},
                    "spatial_position": {"type": "string", "minLength": 1, "maxLength": 160},
                    "interacting_cast": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                },
            },
        },
    }


async def _run_per_prop_bundle(
    llm: Phase2RepLLM,
    prop_id: str,
    frame_id: str,
    scene: dict[str, Any],
    marker: dict[str, Any],
    contract_shell: dict[str, Any],
    prop_seed: dict[str, str],
    previous_bundle: Optional[dict[str, Any]],
    sem: asyncio.Semaphore,
    system_prompt: str,
) -> dict[str, Any]:
    schema = _per_prop_bundle_schema(prop_id)
    stage1_prop_state_hints = {
        source_field: ((marker.get("prop_frame_state_maps") or {}).get(source_field) or {}).get(prop_id, "")
        for source_field in PROP_FRAME_STATE_MAP_FIELDS
        if isinstance((marker.get("prop_frame_state_maps") or {}).get(source_field), dict)
    }
    prev_block = ""
    if previous_bundle:
        prev_block = "\n## Previous frame's same-prop bundle\n" + json.dumps(previous_bundle.get("fields", {}), indent=2)[:400]
    prompt = (
        f"## Prop bundle for ({prop_id}, {frame_id})\n"
        f"name: {prop_seed.get('name','')}\n"
        f"description: {(prop_seed.get('description') or '')[:240]}\n"
        f"narrative_significance: {(prop_seed.get('narrative_significance') or '')[:200]}\n"
        f"\n## Frame context\n"
        f"cast_in_frame: {marker.get('cast_in_frame', [])}\n"
        f"stage1_frame_description: {marker.get('description','')}\n"
        f"prop_frame_state_hints: {json.dumps(stage1_prop_state_hints, ensure_ascii=False)}\n"
        f"Use Stage 1 prop_frame_state_hints as locked baseline values. Copy every non-empty hint into the matching field exactly; only synthesize blank or generic fields.\n"
        f"shot_description: {_contract_flat_field(contract_shell, 'shot_description')}\n"
        + prev_block
    )
    async with sem:
        return await llm.generate_json(
            schema=schema, prompt=prompt, system_prompt=system_prompt,
            model=PHASE2_NODE_MODEL, temperature=PHASE2_NODE_TEMPERATURE,
            max_tokens=600,
            cache_key=f"per_prop_bundle:{frame_id}:{prop_id}",
        )


def _normalize_frame_writer_bundles(
    *,
    frame_spawn: list[tuple[dict[str, Any], dict[str, Any], str]],
    contract_by_frame: dict[str, dict[str, Any]],
    summary: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int, int]:
    """Extract cast/prop bundles authored inside frame-contract responses.

    The markdown/parser surface still expects separate bundle records. This
    adapter keeps that surface stable while removing the old per-cast/per-prop
    LLM tiers from the live path.
    """
    cast_bundles: list[dict[str, Any]] = []
    prop_bundles: list[dict[str, Any]] = []
    cast_stubs = 0
    prop_stubs = 0

    for scene, marker, frame_id in frame_spawn:
        contract = contract_by_frame.get(frame_id) or {}
        authored_cast = {
            str(item.get("cast_id") or ""): item
            for item in (contract.get("cast_bundles") or [])
            if isinstance(item, dict)
        }
        authored_prop = {
            str(item.get("prop_id") or ""): item
            for item in (contract.get("prop_bundles") or [])
            if isinstance(item, dict)
        }

        for cid in marker.get("cast_in_frame") or []:
            cid = str(cid)
            bundle = authored_cast.get(cid)
            if isinstance(bundle, dict) and isinstance(bundle.get("fields"), dict):
                normalized = {
                    "cast_id": cid,
                    "frame_id": frame_id,
                    "fields": dict(bundle.get("fields") or {}),
                    "source": "frame_contract_writer",
                }
                cast_bundles.append(normalized)
                continue
            cast_bundles.append(
                _stub_cast_bundle(cid, frame_id, marker, scene.get("cast_states") or {})
            )
            cast_stubs += 1
            summary["errors"].append({
                "tier": "2",
                "frame_id": frame_id,
                "cast_id": cid,
                "error": "FrameContractMissingCastBundle",
                "remediation": "stub",
            })

        for pid in marker.get("prop_in_frame") or []:
            pid = str(pid)
            bundle = authored_prop.get(pid)
            if isinstance(bundle, dict) and isinstance(bundle.get("fields"), dict):
                normalized = {
                    "prop_id": pid,
                    "frame_id": frame_id,
                    "fields": dict(bundle.get("fields") or {}),
                    "source": "frame_contract_writer",
                }
                prop_bundles.append(normalized)
                continue
            prop_bundles.append(_stub_prop_bundle(pid, frame_id, marker))
            prop_stubs += 1
            summary["errors"].append({
                "tier": "2",
                "frame_id": frame_id,
                "prop_id": pid,
                "error": "FrameContractMissingPropBundle",
                "remediation": "stub",
            })

    return cast_bundles, prop_bundles, cast_stubs, prop_stubs


# ─── Deterministic assembler ───────────────────────────────────────────────


def _compact_alias(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (value or "").lower())


def _coerce_local_frame(value: Any, frame_count: int) -> int:
    try:
        local_frame = int(value)
    except (TypeError, ValueError):
        return 0
    if local_frame < 1 or local_frame > max(1, frame_count):
        return 0
    return local_frame


def _resolve_dialogue_cast_id(
    dialogue: dict[str, Any],
    scene: dict[str, Any],
    cast_seeds: dict[str, dict[str, str]],
) -> str:
    scene_cast = list(scene.get("cast_in_scene") or [])
    scene_cast_set = set(scene_cast)
    raw_cast_id = str(dialogue.get("cast_id") or "").strip()
    if raw_cast_id in scene_cast_set:
        return raw_cast_id

    aliases: dict[str, str] = {}
    for cid in scene_cast:
        aliases[cid] = cid
        aliases[_compact_alias(cid)] = cid
        seed = cast_seeds.get(cid) or {}
        for key in ("name", "role"):
            value = str(seed.get(key) or "").strip()
            if value:
                aliases[value.lower()] = cid
                aliases[_compact_alias(value)] = cid

    speaker = str(dialogue.get("speaker") or "").strip()
    if speaker in aliases:
        return aliases[speaker]
    compact = _compact_alias(speaker)
    if compact in aliases:
        return aliases[compact]
    return raw_cast_id if raw_cast_id.startswith("cast_") else ""


def _select_dialogue_frame(
    dialogue: dict[str, Any],
    markers: list[dict[str, Any]],
    used_frames: set[int],
    fallback_index: int,
) -> int:
    frame_count = len(markers)
    requested = _coerce_local_frame(dialogue.get("local_frame"), frame_count)
    if requested and requested not in used_frames:
        return requested

    for marker in markers:
        local_frame = _coerce_local_frame(marker.get("local_frame"), frame_count)
        if local_frame and marker.get("has_dialogue") and local_frame not in used_frames:
            return local_frame

    fallback = min(max(1, fallback_index + 1), max(1, frame_count))
    if fallback not in used_frames:
        return fallback

    for local_frame in range(1, frame_count + 1):
        if local_frame not in used_frames:
            return local_frame
    return max(1, frame_count)


def _apply_dialogue_plan_to_stagers(
    spawn: dict[str, Any],
    prose_results: list[dict[str, Any]],
    stager_results: list[dict[str, Any]],
) -> int:
    """Make ProseWriter dialogue turns authoritative for `| dlg` markers.

    SceneStager and ProseWriter run in parallel, so their dialogue choices can
    drift. The parser needs one spoken turn in the text captured by one `| dlg`
    marker. This reducer binds each prose dialogue turn to a single local frame,
    marks only those frames as dialogue, and makes the speaker visible/focal.
    """
    prose_by_scene = {p.get("scene_id"): p for p in prose_results}
    stager_by_scene = {s.get("scene_id"): s for s in stager_results}
    total_bound = 0

    for scene in spawn.get("scenes") or []:
        sid = scene.get("scene_id")
        prose = prose_by_scene.get(sid) or {}
        stager = stager_by_scene.get(sid) or {}
        markers = list(stager.get("markers") or [])
        if not markers:
            continue

        dialogue_lines = [
            d for d in (prose.get("dialogue_lines") or [])
            if isinstance(d, dict) and str(d.get("line") or "").strip()
        ]
        prose_dialogue_lines = prose.get("dialogue_lines")
        if not isinstance(prose_dialogue_lines, list):
            prose_dialogue_lines = []
            prose["dialogue_lines"] = prose_dialogue_lines
        existing_dialogue_frames = {
            _coerce_local_frame(d.get("local_frame"), len(markers))
            for d in dialogue_lines
            if isinstance(d, dict)
        }
        for index, marker in enumerate(markers):
            local_frame = _coerce_local_frame(marker.get("local_frame"), len(markers)) or index + 1
            if local_frame in existing_dialogue_frames:
                continue
            child_dialogue_lines = [
                d for d in (marker.get("dialogue_lines") or [])
                if isinstance(d, dict) and str(d.get("line") or "").strip()
            ]
            cast_id = next((cid for cid in (marker.get("cast_in_frame") or []) if isinstance(cid, str) and cid.startswith("cast_")), "")
            if not cast_id:
                cast_id = next((cid for cid in (scene.get("cast_in_scene") or []) if isinstance(cid, str) and cid.startswith("cast_")), "")
            if not child_dialogue_lines:
                continue
            records = child_dialogue_lines
            for record in records:
                record_cast_id = str(record.get("cast_id") or cast_id or "").strip()
                seed = (spawn.get("cast_seeds") or {}).get(record_cast_id) or {}
                synthetic_dialogue = {
                    "local_frame": local_frame,
                    "cast_id": record_cast_id,
                    "speaker": str(record.get("speaker") or seed.get("name") or (_display_name_from_cast_id(record_cast_id) if record_cast_id else "Speaker")),
                    "line": str(record.get("line") or "").strip(),
                    "performance_note": str(record.get("performance_note") or "source-indicated").strip(),
                    "_stage1_frame_dialogue": True,
                }
                if not synthetic_dialogue["line"]:
                    continue
                prose_dialogue_lines.append(synthetic_dialogue)
                dialogue_lines.append(synthetic_dialogue)
                existing_dialogue_frames.add(local_frame)
        marker_by_local = {
            _coerce_local_frame(marker.get("local_frame"), len(markers)) or index + 1: marker
            for index, marker in enumerate(markers)
        }
        used_frames: set[int] = set()
        assigned_frames: set[int] = set()

        for index, dialogue in enumerate(dialogue_lines):
            local_frame = _select_dialogue_frame(dialogue, markers, used_frames, index)
            used_frames.add(local_frame)
            assigned_frames.add(local_frame)
            dialogue["local_frame"] = local_frame

            marker = marker_by_local.get(local_frame)
            if marker is None:
                continue
            marker["has_dialogue"] = True
            dialogue_text = str(dialogue.get("line") or "").strip()
            marker["_dialogue_line_text"] = dialogue_text
            marker["_dialogue_required_duration"] = _estimate_dialogue_required_duration([dialogue_text])

            cast_id = _resolve_dialogue_cast_id(dialogue, scene, spawn.get("cast_seeds") or {})
            if cast_id:
                dialogue["cast_id"] = cast_id
                cast_in_frame = list(marker.get("cast_in_frame") or [])
                if cast_id in (scene.get("cast_in_scene") or []) or not scene.get("cast_in_scene"):
                    marker["cast_in_frame"] = [cast_id] + [cid for cid in cast_in_frame if cid != cast_id]
                elif cast_in_frame:
                    marker["cast_in_frame"] = cast_in_frame

                if not isinstance(marker.get("looking_at_map"), dict):
                    marker["looking_at_map"] = {}
                if not isinstance(marker.get("facing_towards_map"), dict):
                    marker["facing_towards_map"] = {}
                if not isinstance(marker.get("eye_direction_map"), dict):
                    marker["eye_direction_map"] = {}
                marker["looking_at_map"].setdefault(cast_id, "camera")
                marker["facing_towards_map"].setdefault(cast_id, "forward")
                marker["eye_direction_map"].setdefault(cast_id, "forward")

        # Avoid empty `| dlg` frames. If no prose turn lands on a frame, the
        # parser would clear the flag later and dialogue coverage would drift.
        for marker in markers:
            local_frame = _coerce_local_frame(marker.get("local_frame"), len(markers))
            marker["has_dialogue"] = bool(local_frame in assigned_frames)
            if local_frame not in assigned_frames:
                marker.pop("_dialogue_line_text", None)
                marker.pop("_dialogue_required_duration", None)

        total_bound += len(assigned_frames)

    return total_bound


def _dialogue_by_local_frame(prose: dict[str, Any]) -> dict[int, list[dict[str, Any]]]:
    by_frame: dict[int, list[dict[str, Any]]] = {}
    for dialogue in prose.get("dialogue_lines") or []:
        if not isinstance(dialogue, dict):
            continue
        local_frame = _coerce_local_frame(dialogue.get("local_frame"), 10_000)
        if not local_frame or not str(dialogue.get("line") or "").strip():
            continue
        by_frame.setdefault(local_frame, []).append(dialogue)
    return by_frame


def _screenplay_speaker(value: str) -> str:
    raw = str(value or "").strip() or "UNKNOWN"
    raw = raw.removeprefix("cast_").replace("_", " ")
    raw = re.sub(r"[^A-Za-z0-9 . '&-]+", " ", raw)
    raw = re.sub(r"\s+", " ", raw).strip()
    return raw.upper() or "UNKNOWN"


def _render_frame_text(
    scene: dict[str, Any],
    marker: dict[str, Any],
    prose_paragraphs: list[str],
    marker_index: int,
    dialogue_lines: list[dict[str, Any]],
) -> str:
    if prose_paragraphs:
        paragraph = str(prose_paragraphs[marker_index % len(prose_paragraphs)] or "").strip()
    else:
        paragraph = (
            f"{scene.get('title') or scene.get('scene_id') or 'The scene'} holds on "
            f"{', '.join(marker.get('cast_in_frame') or []) or scene.get('location') or 'the location'}."
        )
    stage1_description = re.sub(r"\s+", " ", str(marker.get("description") or "").strip())
    if stage1_description:
        paragraph = f"{stage1_description}. {paragraph}" if paragraph else stage1_description

    parts = [paragraph]
    for dialogue in dialogue_lines:
        speaker = _screenplay_speaker(dialogue.get("speaker") or dialogue.get("cast_id") or "")
        line = re.sub(r"\s+", " ", str(dialogue.get("line") or "").strip())
        if not line:
            continue
        perf = re.sub(r"\s+", " ", str(dialogue.get("performance_note") or "").strip())
        if perf:
            parts.append(f"{speaker}\n({perf})\n    {line}")
        else:
            parts.append(f"{speaker}\n    {line}")
    return "\n".join(part for part in parts if part).strip()


def _bundle_fields(bundle: dict[str, Any]) -> dict[str, Any]:
    fields = bundle.get("fields")
    if not isinstance(fields, dict):
        fields = {}
        bundle["fields"] = fields
    return fields


def _is_blank_value(value: Any) -> bool:
    return value is None or value == "" or value == [] or value == {}


def _rep_overwrites_occupied_fields() -> bool:
    return os.getenv(
        "MORPHEUSWIRE_PHASE2_REP_OVERWRITE_OCCUPIED_FIELDS", "0"
    ).strip().lower() in {"1", "true", "yes", "on"}


def _set_design_rounds() -> int:
    """Number of ADDITIVE set-designer refinement rounds (clamped 1..4).

    Read from MORPHEUSWIRE_SETDESIGN_ROUNDS (default 3). ``rounds <= 1`` is the
    legacy single-pass behavior; higher values let the set designer SETTLE the
    floorplan by feeding each round's output back in as the next round's prior.
    """
    raw = os.getenv("MORPHEUSWIRE_SETDESIGN_ROUNDS", "3")
    try:
        rounds = int(str(raw).strip())
    except (TypeError, ValueError):
        rounds = 3
    return max(1, min(4, rounds))


# What each additive round is asked to ADD/refine on top of the prior floorplan.
# Round indices beyond this list reuse the final ("settle") focus.
_SET_DESIGN_ROUND_FOCUS: tuple[str, ...] = (
    # Round 1 — scale + the four cardinal walls.
    "YOU DESIGN THE ENVIRONMENT ONLY — never place, stage, or position PEOPLE; "
    "cast staging belongs to the spatial and frame agents. Objects may exist FOR "
    "someone (a cushion at the table) but no cast ids appear in your output. "
    "ROUND FOCUS (1/scale+shell): Establish the SCALE (grid_width, grid_depth) "
    "and author ALL FOUR cardinal boundaries with descriptions. THE WALL IS THE "
    "OUTERMOST SCOPE of the stage: an interior room uses kind=wall at its true "
    "height; an OUTDOOR scene uses a LARGE stage with kind=open edges (nothing "
    "built — the boundary is just where coverage ends) or kind=barrier for a "
    "perimeter fence/parapet. Use BARRIERS for line elements anywhere on the "
    "stage — railings, fences, blockades, parapets, hedges, and overhead beams "
    "(height tiers: 1=0.35m curb, 2=0.75m low fence, 3=1.1m railing, 4=1.8m "
    "blockade; beams set mount_y_m ~2.2). Use PATHS for roads/streets/trails/"
    "corridors (polyline + width_m) and FLOOR_PATCHES for distinct ground — a "
    "raised platform, a stone apron, a rug. Exterior scopes model EVERY "
    "visible BUILDING as its own mass (buildings[]: footprint + eave height "
    "~3.2m/storey + facade openings) — multiple buildings when the scene has "
    "them. STAIRS connect levels (straight or curved, width_m + signed "
    "rise_m) — author one wherever the story moves between heights; stairs "
    "create the high/low shot staging. "
    "SCALE IS REAL-WORLD METERS of the playable stage — author the location's TRUE "
    "size, not a token grid: a small private room 3-6m, a shop interior 5-10m, a "
    "hall or large interior 12-25m, an exterior lane/courtyard/street 15-40m. The "
    "stage must be big enough that every camera setup the scene needs (wide "
    "establishing shots included) fits INSIDE the walls with realistic subject "
    "distances. Also author wall_height in meters (ordinary room ~2.4-3, grand "
    "hall 4-6, open air = omit that wall instead), and a ZONE for every adjacent "
    "visible area the scene looks at beyond the shell — a street below a balcony "
    "(elevation_m -7), a courtyard outside the door (elevation_m 0) — so "
    "cross-level and through-opening shots have real geometry. Do not worry yet "
    "about typed openings or filling the room with objects.",
    # Round 2 — typed openings + the landmark object.
    "ROUND FOCUS (2/openings+landmark): Keep the prior scale + walls. ADD the typed "
    "openings to each wall (door/window/arch/passage with an offset -1..1 along the "
    "wall) and place the single LANDMARK object that anchors the room. Refine wall "
    "descriptions only if needed; do not remove walls.",
    # Round 3 — remaining objects + set dressing + LOGIC check.
    "ROUND FOCUS (3/objects+logic): Keep the prior scale, walls, openings, and "
    "landmark. ADD the remaining objects and set dressing — a lived-in room has "
    "6-12 named objects (every functional surface the scene needs PLUS wall "
    "furniture and dressing: screens, shelves, lanterns, racks, bedding). "
    "UNITS: object x,z are FRACTIONS of the stage (-1..1, 0=center) — NEVER "
    "meters; sizes ARE meters via w_m/d_m/h_m (author all three for every "
    "functional object; verticality makes the room read — but dims must be REAL "
    "furniture sizes: a go table 0.6-0.9m, a desk 1.2m, a counter 2.0m, a "
    "cushion 0.5m; furniture never exceeds a third of the stage's short side, "
    "only a landmark platform/stage may). Use the full shape "
    "vocabulary (tall_box for screens/cabinets, slab for counters/platforms, "
    "wedge for steps/roofs, arch for doorframes). DRESS THE ZONES: any zone "
    "the scene overlooks (the lane below a balcony) needs its own objects — "
    "set zone=<zone_id> on them (their x,z are fractions of THAT zone). "
    "Then run a LOGIC CHECK: "
    "for every authored prop in prop_in_scene and every implied action, ensure its "
    "supporting furniture/surface/seat/fixture exists — add any missing supporter. "
    "Every object must keep a NAME and a rationale. "
    "STABLE LAYER: for every prop in prop_in_scene, CLAIM it on the object it "
    "physically rests on via that object's `claimed_props`. Set `home` to an EMPTY "
    "STRING \"\" for the common case (the prop sits ON its claiming object); only use a "
    "mark_id or \"<object_id>:<n|s|e|w>\" when it sits somewhere else. `home` is an "
    "anchor expression — NEVER a descriptive word (not \"surface\", \"table\", \"on\"). "
    "Author named `marks` for any focal blocking point not tied to a single object. "
    "These positions are PINNED for the WHOLE scene — author them ONCE and keep all "
    "prior marks/claimed_props VERBATIM; never rename, renumber, or move them.",
)


def _frame_authoring_rounds() -> int:
    """Number of SYNCHRONOUS per-scene frame-authoring rounds (clamped 1..4).

    Read from MORPHEUSWIRE_FRAME_AUTHORING_ROUNDS (default 3). ``rounds <= 1`` is
    the legacy single-pass frame-contract behavior. Higher values run the
    Ripple-Effect synchronous loop: ALL frames in a scene finish round N before
    any starts N+1, each round re-grounded on the prior round's solved camera /
    storyboard so the scene settles a coherent MOVING camera (plan Part A §4.3).

    When the scene-construction layer is bypassed
    (`_scene_construction_mode()` == "bypass") the loop has no renders to
    re-ground on, so this always returns 1 (single pass) regardless of the
    env value.
    """
    if _scene_construction_bypassed():
        raw = (os.getenv("MORPHEUSWIRE_FRAME_AUTHORING_ROUNDS") or "").strip()
        if raw and raw != "1":
            logger.info(
                "frame authoring rounds forced to 1: scene-construction bypass "
                "(MORPHEUSWIRE_FRAME_AUTHORING_ROUNDS=%s ignored)", raw,
            )
        return 1
    raw = os.getenv("MORPHEUSWIRE_FRAME_AUTHORING_ROUNDS", "3")
    try:
        rounds = int(str(raw).strip())
    except (TypeError, ValueError):
        rounds = 3
    return max(1, min(4, rounds))


# What each synchronous frame-authoring round asks the agent to do, mirroring the
# set-designer additive focus. Round indices beyond this list reuse the final
# ("commit") focus. Round 1 has only the floorplan to ground on; rounds 2+ also
# see their own solved camera-view render + the refreshed 3x3 storyboard board.
_FRAME_ROUND_FOCUS: tuple[str, ...] = (
    # Round 1 — place cast + camera onto the known floorplan.
    "ROUND FOCUS (1/place): You see your frame's top-down FLOORPLAN. Place every "
    "cast member at grid (x,z) with facing + posture, and author the camera_intent "
    "(focus-on-subject, or a global wall camera at x,z + cardinal facing). Think "
    "about WHERE in the room this shot is taken from. No camera view exists yet.",
    # Round 2 — adjust for cross-frame coherence (the moving camera).
    "ROUND FOCUS (2/coherence): You now also see your OWN solved camera-view render "
    "and the labeled 3x3 STORYBOARD board of the scene. Adjust camera_intent so the "
    "camera MOVES intentionally across the scene relative to your neighbors (no two "
    "adjacent frames share a camera). Keep cast placement unless the beat demands a "
    "change. The one mandatory inter-frame change is the camera.",
    # Round 3 — commit the settled, moving-camera path.
    "ROUND FOCUS (3/commit): Final pass. The storyboard should read as a continuous "
    "left-to-right camera path. Lock camera_intent + cast (x,z); change only what the "
    "beat requires. Resolve any remaining same-camera collisions with neighbors.",
)


def _contract_to_skeleton(contract: dict[str, Any], marker: dict[str, Any]) -> dict[str, Any]:
    """Build a cold_place_items skeleton_frame from an AUTHORED frame contract.

    Surfaces the agent-authored ``camera_intent`` + per-cast ``(x,z)`` / facing /
    posture / looking_at as the TOP-PRIORITY inputs
    :func:`pipeline.graph.scene_construction.cold_place_items` reads (it indexes
    ``cast_placements`` by ``entity_id`` and reads ``camera_intent`` directly).
    Cast/props with no authored coordinates are still listed under ``cast_ids`` /
    ``prop_ids`` so they fall through to the deterministic spread (migration-safe).
    Fail-safe: a malformed contract degrades to the marker's visibility only.
    """
    frame_id = str(contract.get("frame_id") or marker.get("frame_id") or "frame")
    cast_ids = list(marker.get("cast_in_frame") or [])
    prop_ids = list(marker.get("prop_in_frame") or [])
    cast_placements: list[dict[str, Any]] = []
    for bundle in (contract.get("cast_bundles") or []):
        if not isinstance(bundle, dict):
            continue
        cid = str(bundle.get("cast_id") or "").strip()
        if not cid:
            continue
        fields = bundle.get("fields") if isinstance(bundle.get("fields"), dict) else {}
        rec: dict[str, Any] = {"entity_id": cid}
        if isinstance(fields.get("x"), (int, float)):
            rec["x"] = float(fields["x"])
        if isinstance(fields.get("z"), (int, float)):
            rec["z"] = float(fields["z"])
        # facing_direction / looking_at / posture already exist on the bundle and
        # carry straight through to the cold placer (which fills any blanks).
        if fields.get("facing_direction"):
            rec["facing"] = str(fields["facing_direction"])
        if fields.get("looking_at"):
            rec["looking_at"] = str(fields["looking_at"])
        if fields.get("posture"):
            rec["posture"] = str(fields["posture"])
        # Mannequin pose detail — optional, carried verbatim to cold placement.
        for pose_key in ("left_arm", "right_arm", "left_leg", "right_leg",
                         "weight_on", "zone"):
            if fields.get(pose_key):
                rec[pose_key] = str(fields[pose_key])
        for pose_key in ("torso_lean_deg", "head_yaw_deg", "head_pitch_deg"):
            if isinstance(fields.get(pose_key), (int, float)):
                rec[pose_key] = float(fields[pose_key])
        cast_placements.append(rec)
    skeleton: dict[str, Any] = {"id": frame_id, "cast_ids": cast_ids, "prop_ids": prop_ids}
    if cast_placements:
        skeleton["cast_placements"] = cast_placements
    cam = contract.get("camera_intent")
    if isinstance(cam, dict) and cam:
        skeleton["camera_intent"] = cam
    return skeleton


def _record_sensitivity(
    sensitivities: list[dict[str, Any]],
    *,
    agent_id: str,
    node_id: str,
    kind: str,
    severity: str,
    field: str,
    current_value: Any,
    proposed_value: Any,
    reason: str,
) -> None:
    sensitivities.append({
        "agent_id": agent_id,
        "node_id": node_id,
        "kind": kind,
        "severity": severity,
        "field": field,
        "current_value": current_value,
        "proposed_value": proposed_value,
        "reason": reason,
        "applied": True,
    })


def _apply_bundle_value(
    bundle: dict[str, Any],
    key: str,
    proposed: Any,
    sensitivities: list[dict[str, Any]],
    *,
    agent_id: str,
    kind: str,
    severity: str,
    reason: str,
    overwrite_occupied: bool = False,
) -> bool:
    fields = _bundle_fields(bundle)
    current = fields.get(key)
    if current == proposed:
        return False
    if (
        not overwrite_occupied
        and not _is_blank_value(current)
        and not _rep_overwrites_occupied_fields()
    ):
        return False
    fields[key] = proposed
    entity_id = bundle.get("cast_id") or bundle.get("prop_id") or "node"
    _record_sensitivity(
        sensitivities,
        agent_id=agent_id,
        node_id=f"{entity_id}@{bundle.get('frame_id', '')}",
        kind=kind,
        severity=severity,
        field=key,
        current_value=current,
        proposed_value=proposed,
        reason=reason,
    )
    return True


def _contract_get(contract: dict[str, Any], path: tuple[str, ...]) -> Any:
    cursor: Any = contract
    for key in path:
        if not isinstance(cursor, dict):
            return None
        cursor = cursor.get(key)
    return cursor


def _apply_contract_value(
    contract: dict[str, Any],
    path: tuple[str, ...],
    proposed: Any,
    sensitivities: list[dict[str, Any]],
    *,
    kind: str,
    severity: str,
    reason: str,
    overwrite_occupied: bool = False,
) -> bool:
    cursor = contract
    for key in path[:-1]:
        child = cursor.get(key)
        if not isinstance(child, dict):
            child = {}
            cursor[key] = child
        cursor = child
    field = ".".join(path)
    current = cursor.get(path[-1])
    if current == proposed:
        return False
    if not overwrite_occupied and not _is_blank_value(current) and not _rep_overwrites_occupied_fields():
        return False
    cursor[path[-1]] = proposed
    _record_sensitivity(
        sensitivities,
        agent_id="frame_contract_coordinator",
        node_id=str(contract.get("frame_id") or ""),
        kind=kind,
        severity=severity,
        field=field,
        current_value=current,
        proposed_value=proposed,
        reason=reason,
    )
    return True


def _apply_marker_value(
    marker: dict[str, Any],
    *,
    frame_id: str,
    key: str,
    proposed: Any,
    sensitivities: list[dict[str, Any]],
    kind: str,
    severity: str,
    reason: str,
) -> bool:
    current = marker.get(key)
    if current == proposed:
        return False
    marker[key] = proposed
    _record_sensitivity(
        sensitivities,
        agent_id="frame_contract_coordinator",
        node_id=frame_id,
        kind=kind,
        severity=severity,
        field=f"marker.{key}",
        current_value=current,
        proposed_value=proposed,
        reason=reason,
    )
    return True


def _marker_directional_view_text(scene: dict[str, Any], marker: dict[str, Any], cam_direction: str) -> str:
    location_seeds = scene.get("location_seeds") or {}
    effective_loc_id = str(marker.get("location") or scene.get("location") or "").strip()
    loc_seed = location_seeds.get(effective_loc_id) or {}
    if not isinstance(loc_seed, dict):
        return ""
    resolved = resolve_directional_view(loc_seed, cam_direction)
    return str(resolved.get("view_text") or "").strip()


def _set_match_cut_contract_camera(
    *,
    scene: dict[str, Any],
    marker: dict[str, Any],
    contract: dict[str, Any],
    previous_contract: dict[str, Any] | None,
    frame_id: str,
    prior_cam: str,
    sensitivities: list[dict[str, Any]],
) -> int:
    applied = 0
    reason = (
        "Frame contract declared prior_frame_relation=match_cut; the assembled "
        "marker, camera intent, and background view must hold the prior frame's cardinal."
    )
    if _apply_marker_value(
        marker,
        frame_id=frame_id,
        key="cam_direction",
        proposed=prior_cam,
        sensitivities=sensitivities,
        kind="match_cut_camera_reconciliation",
        severity="high",
        reason=reason,
    ):
        applied += 1

    camera_intent = contract.get("camera_intent")
    if isinstance(camera_intent, dict) and camera_intent.get("facing") != prior_cam:
        if _apply_contract_value(
            contract,
            ("camera_intent", "facing"),
            prior_cam,
            sensitivities,
            kind="match_cut_camera_reconciliation",
            severity="high",
            reason=reason,
            overwrite_occupied=True,
        ):
            applied += 1
        if "camera_setup" in contract:
            phrase = _camera_intent_phrase(contract)
            if phrase and _apply_contract_value(
                contract,
                ("camera_setup",),
                phrase,
                sensitivities,
                kind="match_cut_camera_reconciliation",
                severity="medium",
                reason="Top-level camera_setup text mirrored the reconciled match-cut facing.",
                overwrite_occupied=True,
            ):
                applied += 1

    view_text = _marker_directional_view_text(scene, marker, prior_cam)
    if not view_text and previous_contract:
        previous_bg = (
            previous_contract.get("background")
            if isinstance(previous_contract.get("background"), dict)
            else {}
        )
        view_text = str(previous_bg.get("visible_description") or "").strip()
    if view_text:
        proposed_visible = view_text[:200]
        if _apply_contract_value(
            contract,
            ("background", "visible_description"),
            proposed_visible,
            sensitivities,
            kind="match_cut_camera_reconciliation",
            severity="high",
            reason="Match-cut background must use the held cardinal view, not the Tier-1 forced rotation view.",
            overwrite_occupied=True,
        ):
            applied += 1

        if "background_visual_description" in contract:
            bg = contract.get("background") if isinstance(contract.get("background"), dict) else {}
            env = contract.get("environment") if isinstance(contract.get("environment"), dict) else {}
            atmo = env.get("atmosphere") if isinstance(env.get("atmosphere"), dict) else {}
            direct_block = contract.get("directing") if isinstance(contract.get("directing"), dict) else {}
            proposed_flat = _join_contract_parts(
                proposed_visible,
                bg.get("background_action"),
                bg.get("depth_layers"),
                env.get("foreground_objects"),
                env.get("midground_detail"),
                env.get("background_depth"),
                atmo.get("weather"),
                atmo.get("ambient_motion"),
                direct_block.get("background_life"),
            )
            if proposed_flat and _apply_contract_value(
                contract,
                ("background_visual_description",),
                proposed_flat,
                sensitivities,
                kind="match_cut_camera_reconciliation",
                severity="medium",
                reason="Top-level background text mirrored the reconciled match-cut cardinal view.",
                overwrite_occupied=True,
            ):
                applied += 1
    return applied


def _reconcile_match_cut_camera_markers(
    *,
    frame_ids_by_scene: dict[str, list[str]],
    scene_by_id: dict[str, dict[str, Any]],
    marker_by_frame: dict[str, dict[str, Any]],
    contract_by_frame: dict[str, dict[str, Any]],
    camera_enforcement_originals: dict[tuple[str, int], dict[str, Any]] | None,
    sensitivities: list[dict[str, Any]],
) -> int:
    """Let Tier-2 match cuts write back the held Tier-1 camera cardinal.

    The stager post-pass rotates repeated camera facings before contracts are
    authored. Once the frame writer declares a real match cut, the prior frame's
    cardinal becomes the source of truth again so the location reference image,
    camera setup text, and background view do not disagree.
    """
    applied = 0
    originals = camera_enforcement_originals or {}
    for scene_id, frame_ids in frame_ids_by_scene.items():
        scene = scene_by_id.get(scene_id) or {}
        previous_frame_id = ""
        for frame_id in frame_ids:
            marker = marker_by_frame.get(frame_id) or {}
            contract = contract_by_frame.get(frame_id) or {}
            if previous_frame_id:
                shot_variation = (
                    contract.get("shot_variation")
                    if isinstance(contract.get("shot_variation"), dict)
                    else {}
                )
                if str(shot_variation.get("prior_frame_relation") or "").strip() == "match_cut":
                    previous_marker = marker_by_frame.get(previous_frame_id) or {}
                    prior_local = int(previous_marker.get("local_frame") or 1)
                    prior_cam = _normalize_cam_direction(previous_marker.get("cam_direction"), prior_local - 1)
                    local_frame = int(marker.get("local_frame") or 1)
                    current_cam = _normalize_cam_direction(marker.get("cam_direction"), local_frame - 1)
                    if prior_cam and current_cam != prior_cam:
                        applied += _set_match_cut_contract_camera(
                            scene=scene,
                            marker=marker,
                            contract=contract,
                            previous_contract=contract_by_frame.get(previous_frame_id),
                            frame_id=frame_id,
                            prior_cam=prior_cam,
                            sensitivities=sensitivities,
                        )
                        original = originals.get((scene_id, local_frame)) or {}
                        original_cam = _normalize_cam_direction(original.get("cam_direction"), local_frame - 1)
                        original_screen = original.get("screen_position_map")
                        if (
                            original_cam == prior_cam
                            and isinstance(original_screen, dict)
                            and original_screen
                        ):
                            if _apply_marker_value(
                                marker,
                                frame_id=frame_id,
                                key="screen_position_map",
                                proposed=dict(original_screen),
                                sensitivities=sensitivities,
                                kind="match_cut_camera_reconciliation",
                                severity="medium",
                                reason=(
                                    "Restored screen positions that were cleared only because "
                                    "Tier-1 temporarily rotated the match-cut camera."
                                ),
                            ):
                                applied += 1
            previous_frame_id = frame_id
    return applied


def _screen_half(position: Any) -> str:
    value = str(position or "").lower()
    if "left" in value:
        return "left"
    if "right" in value:
        return "right"
    return ""


def _opposite_screen_position(position: Any) -> str:
    half = _screen_half(position)
    if half == "left":
        return "frame_right_third"
    if half == "right":
        return "frame_left_third"
    return ""


def _facing_toward_half(half: str) -> str:
    if half == "left":
        return "profile_left"
    if half == "right":
        return "profile_right"
    return "forward"


def _alternate_shot(shot: Any) -> str:
    value = str(shot or "")
    if value == "wide":
        return "medium"
    if value == "medium":
        return "close_up"
    if value == "medium_two_shot":
        return "close_up"
    return "medium"


def _alternate_angle(angle: Any) -> str:
    value = str(angle or "")
    if value == "eye_level":
        return "low"
    if value == "low":
        return "high"
    if value == "high":
        return "eye_level"
    return "eye_level"


def _alternate_movement(movement: Any) -> str:
    value = str(movement or "")
    if value == "static":
        return "slow_push"
    if value == "slow_push":
        return "static"
    if value == "tracking":
        return "pan"
    return "tracking"


def _shot_type_for_values(
    *,
    shot: Any,
    focus: Any,
    has_dialogue: bool,
    cast_count: int,
    prop_count: int = 0,
    local_frame: int = 1,
) -> str:
    focus_value = str(focus or "")
    shot_value = str(shot or "")
    if focus_value == "prop" or (prop_count and not cast_count):
        return "prop_insert"
    if focus_value == "environment" or cast_count == 0:
        return "environmental_insert" if shot_value != "wide" else "wide_master"
    if has_dialogue and cast_count >= 2:
        return "over_shoulder" if local_frame % 2 == 0 else "dirty_single"
    if cast_count >= 2:
        return "profile_pair" if shot_value == "medium_two_shot" else "medium_two_shot"
    if shot_value == "wide":
        return "wide_master"
    if shot_value == "close_up":
        return "close_single"
    return "medium_single"


def _target_focus_for_values(*, focus: Any, cast_count: int, prop_count: int, has_dialogue: bool) -> str:
    focus_value = str(focus or "")
    if focus_value == "prop" or (prop_count and not cast_count):
        return "prop"
    if focus_value == "environment" or cast_count == 0:
        return "environment"
    if has_dialogue and cast_count >= 2:
        return "reaction"
    if cast_count >= 2:
        return "cast_pair"
    return "cast"


def _partial_subjects_for_shot_type(shot_type: Any, cast_ids: list[str], prop_ids: list[str]) -> list[dict[str, str]]:
    value = str(shot_type or "")
    if value in {"dirty_single", "over_shoulder"} and len(cast_ids) >= 2:
        return [{"id": cast_ids[1], "treatment": "dirty_foreground"}]
    if value == "prop_insert" and prop_ids:
        return [{"id": prop_ids[0], "treatment": "foreground_partial"}]
    return []


def _ensure_shot_variation_contract(
    contract: dict[str, Any],
    marker: dict[str, Any],
    sensitivities: list[dict[str, Any]],
) -> None:
    composition = contract.get("composition") if isinstance(contract.get("composition"), dict) else {}
    shot_variation = contract.get("shot_variation")
    if not isinstance(shot_variation, dict):
        shot_variation = {}
        contract["shot_variation"] = shot_variation

    cast_ids = [str(cid) for cid in (marker.get("cast_in_frame") or [])]
    prop_ids = [str(pid) for pid in (marker.get("prop_in_frame") or [])]
    local_frame = int(contract.get("local_frame") or marker.get("local_frame") or 1)
    has_dialogue = bool(marker.get("has_dialogue"))

    defaults = {
        "shot_type": _shot_type_for_values(
            shot=composition.get("shot"),
            focus=composition.get("focus"),
            has_dialogue=has_dialogue,
            cast_count=len(cast_ids),
            prop_count=len(prop_ids),
            local_frame=local_frame,
        ),
        "prior_frame_relation": "new_setup" if local_frame <= 1 else "coverage_break",
        "variation_reason": "Use a fresh composition setup unless the prior frame is a deliberate match cut.",
        "target_focus": _target_focus_for_values(
            focus=composition.get("focus"),
            cast_count=len(cast_ids),
            prop_count=len(prop_ids),
            has_dialogue=has_dialogue,
        ),
    }
    for field, default in defaults.items():
        vocab = {
            "shot_type": SHOT_TYPE_VOCAB,
            "prior_frame_relation": PRIOR_FRAME_RELATION_VOCAB,
            "target_focus": TARGET_FOCUS_VOCAB,
        }.get(field)
        current = shot_variation.get(field)
        if (vocab and current not in vocab) or _is_blank_value(current):
            _apply_contract_value(
                contract,
                ("shot_variation", field),
                default,
                sensitivities,
                kind="shot_type_variation",
                severity="medium",
                reason=f"Frame contract must declare {field} for REP shot-variation communication.",
                overwrite_occupied=True,
            )

    partial_subjects = shot_variation.get("partial_subjects")
    if not isinstance(partial_subjects, list):
        _apply_contract_value(
            contract,
            ("shot_variation", "partial_subjects"),
            _partial_subjects_for_shot_type(shot_variation.get("shot_type"), cast_ids, prop_ids),
            sensitivities,
            kind="shot_type_variation",
            severity="medium",
            reason="Frame contract must declare intentional partial/dirty/occluded subjects.",
            overwrite_occupied=True,
        )


def _shot_signature(contract: dict[str, Any]) -> tuple[str, str, str, str, str]:
    composition = contract.get("composition") if isinstance(contract.get("composition"), dict) else {}
    shot_variation = contract.get("shot_variation") if isinstance(contract.get("shot_variation"), dict) else {}
    return (
        str(shot_variation.get("shot_type") or ""),
        str(composition.get("shot") or ""),
        str(composition.get("angle") or ""),
        str(composition.get("movement") or ""),
        str(shot_variation.get("target_focus") or composition.get("focus") or ""),
    )


def _shot_variation_summary(contract: dict[str, Any]) -> str:
    shot_variation = contract.get("shot_variation") if isinstance(contract.get("shot_variation"), dict) else {}
    if not shot_variation:
        return ""
    parts = [
        f"shot type {shot_variation.get('shot_type')}",
        f"prior relation {shot_variation.get('prior_frame_relation')}",
        f"target focus {shot_variation.get('target_focus')}",
        str(shot_variation.get("variation_reason") or "").strip(),
    ]
    partial = shot_variation.get("partial_subjects")
    if isinstance(partial, list) and partial:
        parts.append(
            "partial subjects "
            + ", ".join(
                f"{item.get('id')}={item.get('treatment')}"
                for item in partial
                if isinstance(item, dict)
            )
        )
    return _join_contract_parts(*parts)


def _default_background_sound(scene: dict[str, Any], marker: dict[str, Any], contract: dict[str, Any]) -> str:
    """Derive a concrete audible bed when a frame contract omits one."""
    background = contract.get("background") if isinstance(contract.get("background"), dict) else {}
    background_action = str((background or {}).get("background_action") or "").strip()
    location = " ".join(
        str(value or "")
        for value in (
            marker.get("location"),
            scene.get("location"),
            scene.get("title"),
            scene.get("int_ext"),
        )
    ).lower()

    if any(token in location for token in ("street", "city", "rooftop", "alley", "ext", "outside")):
        return "distant traffic, air movement, and location room tone"
    if any(token in location for token in ("command", "control", "lab", "base", "ship", "station")):
        return "low electrical hum, console beeps, and room tone"
    if any(token in location for token in ("forest", "woods", "jungle", "park")):
        return "wind through foliage, distant insects, and open-air tone"
    if any(token in location for token in ("school", "hall", "office", "home", "house", "room", "int")):
        return "muffled interior ambience and steady room tone"
    if any(token in location for token in ("battle", "arena", "warehouse", "industrial")):
        return "distant impacts, structural rumble, and atmospheric room tone"
    if background_action and background_action.lower() not in {"ambient", "none", "n/a"}:
        return f"{background_action} under steady room tone"
    return "steady location room tone"


def _default_ambient_motion(scene: dict[str, Any], marker: dict[str, Any], contract: dict[str, Any]) -> str:
    background = contract.get("background") if isinstance(contract.get("background"), dict) else {}
    sound = str((background or {}).get("background_sound") or "").lower()
    location = " ".join(
        str(value or "")
        for value in (
            marker.get("location"),
            scene.get("location"),
            scene.get("title"),
            scene.get("int_ext"),
        )
    ).lower()
    if any(token in sound or token in location for token in ("traffic", "street", "city", "rooftop", "alley")):
        return "distant traffic movement and air drift"
    if any(token in sound or token in location for token in ("hum", "console", "lab", "command", "control")):
        return "subtle console flicker and electrical ambience"
    if any(token in sound or token in location for token in ("forest", "foliage", "wind", "leaves", "insects")):
        return "foliage movement and drifting air"
    if any(token in sound or token in location for token in ("interior", "room", "office", "school", "hall")):
        return "soft interior air movement"
    return "subtle atmospheric movement"


def _coerce_emotion_intensity(value: Any) -> Optional[float]:
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return None
    return max(0.0, min(1.0, numeric))


def _coerce_duration_seconds(value: Any) -> Optional[int]:
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return None
    if numeric <= 0:
        return None
    return int(math.ceil(numeric))


def _estimate_dialogue_required_duration(lines: list[str]) -> int:
    try:
        from pipeline.graph.prompt_assembler import _estimate_dialogue_timing as _prompt_estimate_dialogue_timing

        timing = _prompt_estimate_dialogue_timing(lines)
        recommended = int(timing.get("recommended_duration") or DIALOGUE_MIN_SUGGESTED_DURATION)
    except Exception:
        combined = " ".join(line.strip() for line in lines if line.strip())
        word_count = len(re.findall(r"\b[\w']+\b", combined))
        sentence_breaks = len(re.findall(r"[.!?]+", combined))
        clause_breaks = len(re.findall(r"[,;:-]", combined))
        speech_seconds = max(word_count, 1) / 2.15
        recommended = max(
            DIALOGUE_MIN_SUGGESTED_DURATION,
            math.ceil(speech_seconds + sentence_breaks * 0.55 + clause_breaks * 0.2 + 0.9),
        )
    return max(DIALOGUE_MIN_SUGGESTED_DURATION, min(DIALOGUE_MAX_SUGGESTED_DURATION, recommended))


def _ensure_bundle_completeness(
    cast_bundles: list[dict[str, Any]],
    prop_bundles: list[dict[str, Any]],
    frame_cast: dict[str, list[str]],
    sensitivities: list[dict[str, Any]],
) -> None:
    cast_defaults: dict[str, Any] = {
        "screen_position": "frame_center",
        "facing_direction": "forward",
        "eye_direction": "forward",
        "looking_at": "camera",
        "posture": "standing",
        "frame_role": "background",
        "emotion": "neutral",
        "emotion_intensity": 0.5,
        "action": "holds position in the frame",
        "movement": "holds continuity position",
        "acting_cue": "play the beat clearly",
        "voice_quality": "silent",
    }
    cast_vocab = {
        "screen_position": SCREEN_POS_VOCAB,
        "facing_direction": FACING_VOCAB,
        "eye_direction": EYE_DIR_VOCAB,
        "posture": POSTURE_VOCAB,
        "frame_role": CAST_FRAME_ROLE_VOCAB,
    }
    for bundle in cast_bundles:
        fields = _bundle_fields(bundle)
        for key, default in cast_defaults.items():
            if _is_blank_value(fields.get(key)):
                _apply_bundle_value(
                    bundle, key, default, sensitivities,
                    agent_id="cast_state_coordinator",
                    kind="field_completeness",
                    severity="medium",
                    reason="Required cast bundle field was blank after the local node decision.",
                )
        for key, vocab in cast_vocab.items():
            if fields.get(key) not in vocab:
                _apply_bundle_value(
                    bundle, key, cast_defaults[key], sensitivities,
                    agent_id="cast_state_coordinator",
                    kind="controlled_vocabulary",
                    severity="high",
                    reason="Cast bundle emitted a value outside the parser vocabulary.",
                )
        intensity = _coerce_emotion_intensity(fields.get("emotion_intensity"))
        if intensity is None:
            intensity = 0.5
        if fields.get("emotion_intensity") != intensity:
            _apply_bundle_value(
                bundle, "emotion_intensity", intensity, sensitivities,
                agent_id="cast_state_coordinator",
                kind="field_completeness",
                severity="medium",
                reason="Emotion intensity must be a numeric value between 0 and 1.",
            )

    prop_defaults: dict[str, Any] = {
        "frame_role": "passive_present",
        "screen_position": "frame_center",
        "holder_cast_id": "",
        "condition": "stable",
        "interacting_cast": [],
    }
    for bundle in prop_bundles:
        fields = _bundle_fields(bundle)
        frame_id = str(bundle.get("frame_id") or "")
        visible_cast = set(frame_cast.get(frame_id) or [])
        for key, default in prop_defaults.items():
            if _is_blank_value(fields.get(key)):
                _apply_bundle_value(
                    bundle, key, default, sensitivities,
                    agent_id="prop_continuity_coordinator",
                    kind="field_completeness",
                    severity="medium",
                    reason="Required prop bundle field was blank after the local node decision.",
                )
        if fields.get("frame_role") not in PROP_FRAME_ROLE_VOCAB:
            _apply_bundle_value(
                bundle, "frame_role", "passive_present", sensitivities,
                agent_id="prop_continuity_coordinator",
                kind="controlled_vocabulary",
                severity="high",
                reason="Prop bundle emitted a role outside the parser vocabulary.",
            )
        if fields.get("screen_position") not in SCREEN_POS_VOCAB:
            _apply_bundle_value(
                bundle, "screen_position", "frame_center", sensitivities,
                agent_id="prop_continuity_coordinator",
                kind="controlled_vocabulary",
                severity="high",
                reason="Prop bundle emitted a screen position outside the parser vocabulary.",
            )
        holder = str(fields.get("holder_cast_id") or "")
        if holder and holder not in visible_cast:
            _apply_bundle_value(
                bundle, "holder_cast_id", "", sensitivities,
                agent_id="prop_continuity_coordinator",
                kind="holder_visibility",
                severity="high",
                reason="A prop holder must be visible in the same frame.",
            )
            if fields.get("frame_role") == "active_held":
                _apply_bundle_value(
                    bundle, "frame_role", "passive_present", sensitivities,
                    agent_id="prop_continuity_coordinator",
                    kind="holder_visibility",
                    severity="high",
                    reason="Held prop role was downgraded because the holder is not visible.",
                )
        interacting = fields.get("interacting_cast")
        if not isinstance(interacting, list):
            interacting = []
        filtered = [cid for cid in interacting if cid in visible_cast]
        if filtered != interacting:
            _apply_bundle_value(
                bundle, "interacting_cast", filtered, sensitivities,
                agent_id="prop_continuity_coordinator",
                kind="holder_visibility",
                severity="medium",
                reason="Prop interactions must reference cast visible in the same frame.",
            )


def _sensitivity_severity(confidence: Any) -> str:
    try:
        value = float(confidence)
    except (TypeError, ValueError):
        value = 0.5
    if value >= 0.75:
        return "high"
    if value >= 0.4:
        return "medium"
    return "low"


def _canonical_sensitivity_field_path(field_path: Any) -> str:
    value = str(field_path or "").strip()
    parts = value.split(".")
    if len(parts) >= 2 and parts[0].startswith("cast_"):
        return ".".join(["cast", parts[0], *parts[1:]])
    if len(parts) >= 2 and parts[0].startswith("prop_"):
        return ".".join(["prop", parts[0], *parts[1:]])
    return value


def _record_shared_sensitivity(
    sensitivities: list[dict[str, Any]],
    *,
    agent_id: str,
    node_id: str,
    kind: str,
    field: str,
    current_value: Any,
    proposed_value: Any,
    reason: str,
    confidence: Any,
    communication_target: str,
    relation_axis: str,
    rhythm_role: str,
) -> None:
    sensitivities.append({
        "agent_id": agent_id,
        "node_id": node_id,
        "kind": kind,
        "severity": _sensitivity_severity(confidence),
        "field": field,
        "current_value": current_value,
        "proposed_value": proposed_value,
        "reason": reason,
        "communication_target": communication_target,
        "relation_axis": relation_axis,
        "rhythm_role": rhythm_role,
        "confidence": confidence,
        "applied": False,
    })


def _publish_frame_writer_sensitivities(
    contract_results: list[dict[str, Any]],
    sensitivities: list[dict[str, Any]],
) -> None:
    """Publish frame-writer sensitivity JSON into the REP wave ledger.

    These records are communication from the frame writer to neighboring or
    same-frame writers. They are intentionally not counted as applied repairs
    unless a later deterministic coordinator changes a field.
    """
    for contract in contract_results:
        if not isinstance(contract, dict):
            continue
        frame_id = str(contract.get("frame_id") or "")
        for item in contract.get("field_sensitivities") or []:
            if not isinstance(item, dict):
                continue
            field_path = _canonical_sensitivity_field_path(item.get("field_path"))
            if not field_path:
                continue
            target = str(item.get("communication_target") or "scene")
            relation_axis = str(item.get("relation_axis") or "action_to_event")
            if relation_axis not in FIELD_SENSITIVITY_RELATION_AXIS_VOCAB:
                relation_axis = "action_to_event"
            rhythm_role = str(item.get("rhythm_role") or "bridge")
            if rhythm_role not in FIELD_SENSITIVITY_RHYTHM_ROLE_VOCAB:
                rhythm_role = "bridge"
            _record_shared_sensitivity(
                sensitivities,
                agent_id="frame_contract_writer",
                node_id=frame_id,
                kind="frame_writer_field_sensitivity",
                field=field_path,
                current_value=target,
                proposed_value=item.get("predicted_delta"),
                reason=str(item.get("counterfactual") or ""),
                confidence=item.get("confidence"),
                communication_target=target,
                relation_axis=relation_axis,
                rhythm_role=rhythm_role,
            )

        for item in contract.get("shot_type_sensitivities") or []:
            if not isinstance(item, dict):
                continue
            affected = item.get("affected_fields") if isinstance(item.get("affected_fields"), list) else []
            field = ",".join(str(value) for value in affected if str(value or "").strip()) or "shot_variation"
            _record_shared_sensitivity(
                sensitivities,
                agent_id="frame_contract_writer",
                node_id=frame_id,
                kind="shot_type_sensitivity",
                field=field,
                current_value=item.get("repeated_signature"),
                proposed_value=item.get("proposed_break"),
                reason=f"prior_frame_id={item.get('prior_frame_id') or ''}",
                confidence=item.get("confidence"),
                communication_target="next_frame",
                relation_axis="subject_to_shot",
                rhythm_role="expressive_insert" if "insert" in str(item.get("proposed_break") or "").lower() else "bridge",
            )


def _apply_stage1_frame_state_hints(
    marker_by_frame: dict[str, dict[str, Any]],
    cast_by_pair: dict[tuple[str, str], dict[str, Any]],
    prop_by_frame: dict[str, dict[str, dict[str, Any]]],
    sensitivities: list[dict[str, Any]],
) -> None:
    """Use Stage 1 outline fields as locked frame states."""

    for frame_id, marker in marker_by_frame.items():
        cast_maps = marker.get("cast_frame_state_maps") if isinstance(marker.get("cast_frame_state_maps"), dict) else {}
        for cast_id in marker.get("cast_in_frame") or []:
            cast_id = str(cast_id)
            bundle = cast_by_pair.get((frame_id, cast_id))
            if not bundle:
                continue
            fields = _bundle_fields(bundle)
            state_tag = str((marker.get("cast_states_map") or {}).get(cast_id) or "").strip()
            if state_tag and fields.get("active_state_tag") != state_tag:
                _apply_bundle_value(
                    bundle, "active_state_tag", state_tag, sensitivities,
                    agent_id="stage1_frame_state_seed",
                    kind="stage1_preservation",
                    severity="high",
                    reason="Stage 1 manifest selected this cast active_state_tag; restoring it before Stage 2 completeness repair.",
                    overwrite_occupied=True,
                )
                _apply_bundle_value(
                    bundle, "state", state_tag, sensitivities,
                    agent_id="stage1_frame_state_seed",
                    kind="stage1_preservation",
                    severity="high",
                    reason="Stage 1 manifest selected this cast state; restoring it before Stage 2 completeness repair.",
                    overwrite_occupied=True,
                )
            for field in CAST_FRAME_STATE_MAP_FIELDS:
                field_map = cast_maps.get(field) if isinstance(cast_maps.get(field), dict) else {}
                value = str((field_map or {}).get(cast_id) or "").strip()
                if value and fields.get(field) != value:
                    _apply_bundle_value(
                        bundle, field, value, sensitivities,
                        agent_id="stage1_frame_state_seed",
                        kind="stage1_preservation",
                        severity="medium",
                        reason="Stage 1 outline authored this cast frame-state field; restoring it before Stage 2 completeness repair.",
                        overwrite_occupied=True,
                    )

        prop_maps = marker.get("prop_frame_state_maps") if isinstance(marker.get("prop_frame_state_maps"), dict) else {}
        for prop_id in marker.get("prop_in_frame") or []:
            prop_id = str(prop_id)
            bundle = (prop_by_frame.get(frame_id) or {}).get(prop_id)
            if not bundle:
                continue
            fields = _bundle_fields(bundle)
            for source_field, target_field in (
                ("prop_active_state_tag", "active_state_tag"),
                ("prop_state", "state"),
                ("prop_frame_role", "frame_role"),
                ("prop_screen_position", "screen_position"),
                ("prop_holder_cast_id", "holder_cast_id"),
                ("prop_condition", "condition"),
                ("prop_condition_or_action", "condition_or_action"),
                ("prop_spatial_position", "spatial_position"),
            ):
                field_map = prop_maps.get(source_field) if isinstance(prop_maps.get(source_field), dict) else {}
                value = str((field_map or {}).get(prop_id) or "").strip()
                if value and fields.get(target_field) != value:
                    _apply_bundle_value(
                        bundle, target_field, value, sensitivities,
                        agent_id="stage1_frame_state_seed",
                        kind="stage1_preservation",
                        severity="medium",
                        reason="Stage 1 outline authored this prop frame-state field; restoring it before Stage 2 completeness repair.",
                        overwrite_occupied=True,
                    )


def _marker_dialogue_required_duration(marker: dict[str, Any]) -> int:
    duration = _coerce_duration_seconds(marker.get("_dialogue_required_duration"))
    if duration is not None:
        return max(DIALOGUE_MIN_SUGGESTED_DURATION, min(DIALOGUE_MAX_SUGGESTED_DURATION, duration))
    line = str(marker.get("_dialogue_line_text") or "").strip()
    if line:
        return _estimate_dialogue_required_duration([line])
    return 7


def _resolve_dialogue_anchor_frame_id(
    frame_ids: list[str],
    index: int,
    anchor: str,
    marker_by_frame: dict[str, dict[str, Any]],
) -> Optional[str]:
    anchor_value = str(anchor or "nearest").strip().lower()
    if anchor_value in {"previous", "prev"}:
        candidates = reversed(frame_ids[:index])
    elif anchor_value == "next":
        candidates = iter(frame_ids[index + 1:])
    elif anchor_value.startswith("local_frame"):
        match = re.search(r"(\d+)", anchor_value)
        target = int(match.group(1)) if match else 0
        for frame_id in frame_ids:
            marker = marker_by_frame.get(frame_id) or {}
            if _coerce_local_frame(marker.get("local_frame"), len(frame_ids)) == target and marker.get("has_dialogue"):
                return frame_id
        return None
    elif anchor_value.isdigit():
        target = int(anchor_value)
        for frame_id in frame_ids:
            marker = marker_by_frame.get(frame_id) or {}
            if _coerce_local_frame(marker.get("local_frame"), len(frame_ids)) == target and marker.get("has_dialogue"):
                return frame_id
        return None
    else:
        ordered = sorted(
            (abs(i - index), frame_id)
            for i, frame_id in enumerate(frame_ids)
            if (marker_by_frame.get(frame_id) or {}).get("has_dialogue")
        )
        return ordered[0][1] if ordered else None
    for frame_id in candidates:
        if (marker_by_frame.get(frame_id) or {}).get("has_dialogue"):
            return frame_id
    return None


def _run_rep_coordination_wave(
    spawn: dict[str, Any],
    frame_spawn: list[tuple[dict[str, Any], dict[str, Any], str]],
    contract_results: list[dict[str, Any]],
    cast_bundles: list[dict[str, Any]],
    prop_bundles: list[dict[str, Any]],
    *,
    camera_enforcement_originals: dict[tuple[str, int], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Apply one deterministic REP wave over local node decisions.

    The LLM agents still make local per-node decisions. This pass models their
    REP communication step: neighboring outputs publish sensitivities, and the
    coordinator applies bounded repairs before markdown materialization.
    """
    sensitivities: list[dict[str, Any]] = []
    contract_by_frame = {str(c.get("frame_id")): c for c in contract_results if isinstance(c, dict)}
    marker_by_frame = {frame_id: marker for _, marker, frame_id in frame_spawn}
    frame_cast = {
        frame_id: [str(cid) for cid in (marker.get("cast_in_frame") or [])]
        for _, marker, frame_id in frame_spawn
    }
    cast_by_pair = {
        (str(bundle.get("frame_id")), str(bundle.get("cast_id"))): bundle
        for bundle in cast_bundles if isinstance(bundle, dict)
    }
    cast_by_frame: dict[str, dict[str, dict[str, Any]]] = {}
    for bundle in cast_bundles:
        if not isinstance(bundle, dict):
            continue
        cast_by_frame.setdefault(str(bundle.get("frame_id")), {})[str(bundle.get("cast_id"))] = bundle
    prop_by_frame: dict[str, dict[str, dict[str, Any]]] = {}
    for bundle in prop_bundles:
        if not isinstance(bundle, dict):
            continue
        prop_by_frame.setdefault(str(bundle.get("frame_id")), {})[str(bundle.get("prop_id"))] = bundle
    frame_ids_by_scene: dict[str, list[str]] = {}
    scene_by_id: dict[str, dict[str, Any]] = {}
    for scene, _, frame_id in frame_spawn:
        scene_id = str(scene.get("scene_id") or "")
        frame_ids_by_scene.setdefault(scene_id, []).append(frame_id)
        scene_by_id[scene_id] = scene
    dialogue_required_by_frame = {
        frame_id: _marker_dialogue_required_duration(marker)
        for frame_id, marker in marker_by_frame.items()
        if marker.get("has_dialogue")
    }

    _publish_frame_writer_sensitivities(contract_results, sensitivities)
    _apply_stage1_frame_state_hints(marker_by_frame, cast_by_pair, prop_by_frame, sensitivities)
    _ensure_bundle_completeness(cast_bundles, prop_bundles, frame_cast, sensitivities)

    for frame_id, contract in contract_by_frame.items():
        marker = marker_by_frame.get(frame_id) or {}
        composition = contract.get("composition")
        if not isinstance(composition, dict):
            composition = {}
            contract["composition"] = composition
        dialogue = contract.get("dialogue")
        if not isinstance(dialogue, dict):
            dialogue = {}
            contract["dialogue"] = dialogue
        directing = contract.get("directing")
        if not isinstance(directing, dict):
            directing = {}
            contract["directing"] = directing
        environment = contract.get("environment")
        if not isinstance(environment, dict):
            environment = {}
            contract["environment"] = environment
        atmosphere = environment.get("atmosphere")
        if not isinstance(atmosphere, dict):
            atmosphere = {}
            environment["atmosphere"] = atmosphere
        background = contract.get("background")
        if not isinstance(background, dict):
            background = {}
            contract["background"] = background

        if contract.get("visual_flow_element") not in VISUAL_FLOW_VOCAB:
            _apply_contract_value(
                contract, ("visual_flow_element",), "motion", sensitivities,
                kind="controlled_vocabulary",
                severity="high",
                reason="Frame contract visual flow must use the canonical parser vocabulary.",
            )
        for path, vocab, default in (
            (("composition", "shot"), SHOT_VOCAB, "medium"),
            (("composition", "angle"), ANGLE_VOCAB, "eye_level"),
            (("composition", "movement"), MOVEMENT_VOCAB, "static"),
            (("composition", "focus"), FOCUS_VOCAB, "character"),
        ):
            if _contract_get(contract, path) not in vocab:
                _apply_contract_value(
                    contract, path, default, sensitivities,
                    kind="controlled_vocabulary",
                    severity="high",
                    reason="Frame contract composition emitted a value outside the parser vocabulary.",
                )

        _ensure_shot_variation_contract(contract, marker, sensitivities)

        if marker.get("has_dialogue"):
            _apply_contract_value(
                contract, ("dialogue", "coverage"), "primary", sensitivities,
                kind="dialogue_binding",
                severity="high",
                reason="A parser dialogue marker must carry primary dialogue coverage.",
            )
            if _is_blank_value(_contract_get(contract, ("dialogue", "coverage_anchor"))):
                _apply_contract_value(
                    contract, ("dialogue", "coverage_anchor"), "nearest", sensitivities,
                    kind="dialogue_binding",
                    severity="medium",
                    reason="Primary dialogue coverage needs a non-empty anchor.",
                )
            _apply_contract_value(
                contract, ("visual_flow_element",), "dialogue", sensitivities,
                kind="dialogue_binding",
                severity="medium",
                reason="A spoken frame should advertise dialogue as its visual flow.",
            )
            _apply_contract_value(
                contract, ("composition", "focus"), "character", sensitivities,
                kind="dialogue_binding",
                severity="medium",
                reason="Primary dialogue frames should focus on character performance.",
            )
            duration = _coerce_duration_seconds(contract.get("suggested_duration"))
            required_duration = dialogue_required_by_frame.get(frame_id, 7)
            if duration is None or duration < required_duration:
                _apply_contract_value(
                    contract, ("suggested_duration",), required_duration, sensitivities,
                    kind="dialogue_binding",
                    severity="high",
                    reason="Primary dialogue frames need enough duration for the spoken turn.",
                )
        elif _contract_get(contract, ("dialogue", "coverage")) == "primary":
            _apply_contract_value(
                contract, ("dialogue", "coverage"), "none", sensitivities,
                kind="dialogue_binding",
                severity="high",
                reason="Primary dialogue coverage is only allowed on frames with inline dialogue.",
            )
            _apply_contract_value(
                contract, ("dialogue", "coverage_anchor"), "action_only", sensitivities,
                kind="dialogue_binding",
                severity="medium",
                reason="Non-dialogue frames should not keep a dialogue coverage anchor.",
            )

        if _is_blank_value(_contract_get(contract, ("directing", "camera_motivation"))):
            beat_turn = str(_contract_get(contract, ("directing", "beat_turn")) or "the declared beat")
            _apply_contract_value(
                contract, ("directing", "camera_motivation"),
                f"Frame the camera around {beat_turn}.",
                sensitivities,
                kind="field_completeness",
                severity="medium",
                reason="Stage 2 requires camera_motivation for downstream directing nodes.",
            )
        if _is_blank_value(_contract_get(contract, ("directing", "movement_motivation"))):
            _apply_contract_value(
                contract, ("directing", "movement_motivation"),
                "Keep motion motivated by the scene pacing and blocking.",
                sensitivities,
                kind="field_completeness",
                severity="medium",
                reason="Stage 2 requires movement_motivation for downstream directing nodes.",
            )

        if _is_blank_value(_contract_get(contract, ("background", "background_sound"))):
            contract_scene_id = str(contract.get("beat_id") or contract.get("scene_id") or "")
            _apply_contract_value(
                contract, ("background", "background_sound"),
                _default_background_sound(scene_by_id.get(contract_scene_id) or {}, marker, contract),
                sensitivities,
                kind="soundscape_completeness",
                severity="medium",
                reason="Every Stage 2 frame needs a concrete background sound bed for native audio and atmosphere continuity.",
            )
        if _is_blank_value(_contract_get(contract, ("environment", "atmosphere", "ambient_motion"))):
            contract_scene_id = str(contract.get("beat_id") or contract.get("scene_id") or "")
            _apply_contract_value(
                contract, ("environment", "atmosphere", "ambient_motion"),
                _default_ambient_motion(scene_by_id.get(contract_scene_id) or {}, marker, contract),
                sensitivities,
                kind="soundscape_completeness",
                severity="medium",
                reason="Every Stage 2 frame needs atmosphere motion that matches the audible background bed.",
            )

    for frame_ids in frame_ids_by_scene.values():
        if not any((marker_by_frame.get(frame_id) or {}).get("has_dialogue") for frame_id in frame_ids):
            continue
        saw_primary = False
        for index, frame_id in enumerate(frame_ids):
            marker = marker_by_frame.get(frame_id) or {}
            contract = contract_by_frame.get(frame_id) or {}
            if marker.get("has_dialogue"):
                saw_primary = True
                continue
            coverage = _contract_get(contract, ("dialogue", "coverage"))
            if coverage in {"", None, "none"}:
                proposed_coverage = "listener" if len(frame_cast.get(frame_id) or []) >= 2 else "reaction"
                proposed_anchor = "previous" if saw_primary else "next"
                _apply_contract_value(
                    contract, ("dialogue", "coverage"), proposed_coverage, sensitivities,
                    kind="dialogue_reaction_coverage",
                    severity="medium",
                    reason="Silent neighbor frames in a dialogue scene should carry listener/reaction coverage.",
                )
                _apply_contract_value(
                    contract, ("dialogue", "coverage_anchor"), proposed_anchor, sensitivities,
                    kind="dialogue_reaction_coverage",
                    severity="medium",
                    reason="Reaction/listener dialogue coverage needs a temporal anchor.",
                )
                coverage = proposed_coverage
            else:
                proposed_anchor = str(_contract_get(contract, ("dialogue", "coverage_anchor")) or "nearest")

            if coverage in {"reaction", "listener", "under_dialogue"}:
                anchor_frame_id = _resolve_dialogue_anchor_frame_id(
                    frame_ids,
                    index,
                    proposed_anchor,
                    marker_by_frame,
                )
            else:
                anchor_frame_id = None
            if anchor_frame_id:
                required_duration = dialogue_required_by_frame.get(anchor_frame_id, 7)
                duration = _coerce_duration_seconds(contract.get("suggested_duration"))
                if duration is None or duration < required_duration:
                    _apply_contract_value(
                        contract, ("suggested_duration",), required_duration, sensitivities,
                        kind="dialogue_reaction_coverage",
                        severity="medium",
                        reason="Reaction/listener coverage inherits the anchored dialogue duration.",
                    )

    for scene_id, frame_ids in frame_ids_by_scene.items():
        previous_contract: dict[str, Any] | None = None
        previous_frame_id = ""
        for index, frame_id in enumerate(frame_ids):
            contract = contract_by_frame.get(frame_id)
            if not contract:
                continue
            marker = marker_by_frame.get(frame_id) or {}
            _ensure_shot_variation_contract(contract, marker, sensitivities)
            shot_variation = contract.get("shot_variation") if isinstance(contract.get("shot_variation"), dict) else {}
            composition = contract.get("composition") if isinstance(contract.get("composition"), dict) else {}
            if previous_contract is None:
                _apply_contract_value(
                    contract,
                    ("shot_variation", "prior_frame_relation"),
                    "new_setup",
                    sensitivities,
                    kind="shot_type_variation",
                    severity="info",
                    reason="The first frame in a scene establishes a new shot setup.",
                    overwrite_occupied=True,
                )
                previous_contract = contract
                previous_frame_id = frame_id
                continue

            repeated_signature = _shot_signature(contract) == _shot_signature(previous_contract)
            match_cut = str(shot_variation.get("prior_frame_relation") or "") == "match_cut"
            if repeated_signature and not match_cut:
                cast_ids = frame_cast.get(frame_id) or []
                prop_ids = list((prop_by_frame.get(frame_id) or {}).keys())
                has_dialogue = bool(marker.get("has_dialogue"))
                current_angle = composition.get("angle")
                proposed_angle = _alternate_angle(current_angle)
                if _apply_contract_value(
                    contract,
                    ("composition", "angle"),
                    proposed_angle,
                    sensitivities,
                    kind="shot_type_variation",
                    severity="medium",
                    reason=(
                        f"Frame repeated the prior shot signature from {previous_frame_id}; "
                        "breaking the angle prevents static consecutive coverage."
                    ),
                    overwrite_occupied=True,
                ):
                    _apply_contract_value(
                        contract,
                        ("shot_variation", "prior_frame_relation"),
                        "angle_change",
                        sensitivities,
                        kind="shot_type_variation",
                        severity="medium",
                        reason="Adjacent repeated shot signature was converted into an angle break.",
                        overwrite_occupied=True,
                    )
                    _apply_contract_value(
                        contract,
                        ("shot_variation", "variation_reason"),
                        f"Break prior frame {previous_frame_id} with a {proposed_angle} angle instead of repeating the same coverage.",
                        sensitivities,
                        kind="shot_type_variation",
                        severity="medium",
                        reason="Shot variation reason must document the active coverage break.",
                        overwrite_occupied=True,
                    )
                else:
                    _apply_contract_value(
                        contract,
                        ("composition", "movement"),
                        _alternate_movement(composition.get("movement")),
                        sensitivities,
                        kind="shot_type_variation",
                        severity="medium",
                        reason=(
                            f"Frame repeated the prior shot signature from {previous_frame_id}; "
                            "movement break prevents static consecutive coverage."
                        ),
                        overwrite_occupied=True,
                    )
                    _apply_contract_value(
                        contract,
                        ("shot_variation", "prior_frame_relation"),
                        "movement_break",
                        sensitivities,
                        kind="shot_type_variation",
                        severity="medium",
                        reason="Adjacent repeated shot signature was converted into a movement break.",
                        overwrite_occupied=True,
                    )

                next_shot_type = "over_shoulder" if has_dialogue and len(cast_ids) >= 2 else _shot_type_for_values(
                    shot=composition.get("shot"),
                    focus=composition.get("focus"),
                    has_dialogue=has_dialogue,
                    cast_count=len(cast_ids),
                    prop_count=len(prop_ids),
                    local_frame=index + 1,
                )
                _apply_contract_value(
                    contract,
                    ("shot_variation", "shot_type"),
                    next_shot_type,
                    sensitivities,
                    kind="shot_type_variation",
                    severity="medium",
                    reason="Shot type should communicate the coverage break selected for this frame.",
                    overwrite_occupied=True,
                )
                _apply_contract_value(
                    contract,
                    ("shot_variation", "partial_subjects"),
                    _partial_subjects_for_shot_type(next_shot_type, cast_ids, prop_ids),
                    sensitivities,
                    kind="shot_type_variation",
                    severity="medium",
                    reason="Dirty/OTS/insert coverage must name intentional partial subjects.",
                    overwrite_occupied=True,
                )
                shot_sensitivities = contract.get("shot_type_sensitivities")
                if not isinstance(shot_sensitivities, list):
                    shot_sensitivities = []
                    contract["shot_type_sensitivities"] = shot_sensitivities
                shot_sensitivities.append({
                    "prior_frame_id": previous_frame_id,
                    "repeated_signature": " / ".join(_shot_signature(previous_contract)),
                    "proposed_break": str(_shot_variation_summary(contract) or "angle break"),
                    "affected_fields": ["composition.angle", "shot_variation.shot_type", "shot_variation.prior_frame_relation"],
                    "confidence": 0.82,
                })
            previous_contract = contract
            previous_frame_id = frame_id

    for frame_id, marker in marker_by_frame.items():
        cast_ids = frame_cast.get(frame_id) or []
        if marker.get("has_dialogue") and cast_ids:
            speaker_id = cast_ids[0]
            speaker_bundle = cast_by_pair.get((frame_id, speaker_id))
            if speaker_bundle:
                fields = _bundle_fields(speaker_bundle)
                _apply_bundle_value(
                    speaker_bundle, "frame_role", "subject", sensitivities,
                    agent_id="dialogue_turn_coordinator",
                    kind="dialogue_binding",
                    severity="high",
                    reason="The first cast id on a dialogue marker owns the spoken turn.",
                )
                if str(fields.get("screen_position") or "") in {"", "off_screen", "background"}:
                    _apply_bundle_value(
                        speaker_bundle, "screen_position", "frame_center", sensitivities,
                        agent_id="dialogue_turn_coordinator",
                        kind="dialogue_binding",
                        severity="medium",
                        reason="Dialogue speaker must be visibly framed.",
                    )
                if _is_blank_value(fields.get("looking_at")):
                    target = (marker.get("looking_at_map") or {}).get(speaker_id) or "camera"
                    _apply_bundle_value(
                        speaker_bundle, "looking_at", target, sensitivities,
                        agent_id="dialogue_turn_coordinator",
                        kind="dialogue_binding",
                        severity="medium",
                        reason="Dialogue speaker needs a target for eyeline continuity.",
                    )
            for listener_id in cast_ids[1:]:
                listener_bundle = cast_by_pair.get((frame_id, listener_id))
                if listener_bundle and _bundle_fields(listener_bundle).get("frame_role") == "subject":
                    _apply_bundle_value(
                        listener_bundle, "frame_role", "object", sensitivities,
                        agent_id="dialogue_turn_coordinator",
                        kind="dialogue_binding",
                        severity="medium",
                        reason="Only one cast bundle should claim subject role for a spoken turn.",
                    )

        frame_bundles = cast_by_frame.get(frame_id) or {}
        for cast_id, bundle in frame_bundles.items():
            fields = _bundle_fields(bundle)
            target_id = str(fields.get("looking_at") or "")
            target_bundle = frame_bundles.get(target_id)
            if not target_bundle:
                continue
            looker_half = _screen_half(fields.get("screen_position"))
            target_half = _screen_half(_bundle_fields(target_bundle).get("screen_position"))
            if not looker_half or looker_half != target_half:
                continue
            proposed_target_position = _opposite_screen_position(fields.get("screen_position"))
            if proposed_target_position:
                _apply_bundle_value(
                    target_bundle, "screen_position", proposed_target_position, sensitivities,
                    agent_id="eyeline_coordinator",
                    kind="eyeline_geometry",
                    severity="high",
                    reason="Two cast nodes looking at each other occupied the same screen half.",
                )
                new_target_half = _screen_half(proposed_target_position)
                _apply_bundle_value(
                    bundle, "facing_direction", _facing_toward_half(new_target_half), sensitivities,
                    agent_id="eyeline_coordinator",
                    kind="eyeline_geometry",
                    severity="medium",
                    reason="Facing direction should point toward the repaired target screen half.",
                )
                _apply_bundle_value(
                    bundle, "eye_direction", "at_target", sensitivities,
                    agent_id="eyeline_coordinator",
                    kind="eyeline_geometry",
                    severity="medium",
                    reason="Eyeline target is another cast node in the same frame.",
                )

    pose_postures = ["leaning", "walking", "hunched", "crouching", "standing"]
    pose_facings = ["three_quarter_left", "three_quarter_right", "profile_left", "profile_right", "forward"]
    for scene_id, frame_ids in frame_ids_by_scene.items():
        scene = scene_by_id.get(scene_id) or {}
        tension_tokens = {str(scene.get("pacing") or "").lower(), *[str(m).lower() for m in scene.get("mood") or []]}
        if not any(token in {"tense", "frenetic", "revealing", "emotional"} for token in tension_tokens):
            continue
        seen_signatures: set[tuple[str, str, str]] = set()
        variation_index = 0
        for frame_id in frame_ids:
            cast_ids = frame_cast.get(frame_id) or []
            if not cast_ids:
                continue
            primary_bundle = cast_by_pair.get((frame_id, cast_ids[0]))
            if not primary_bundle:
                continue
            fields = _bundle_fields(primary_bundle)
            signature = (
                str(cast_ids[0]),
                str(fields.get("posture") or ""),
                str(fields.get("facing_direction") or ""),
            )
            if signature not in seen_signatures:
                seen_signatures.add(signature)
                continue
            variation_index += 1
            proposed_posture = pose_postures[variation_index % len(pose_postures)]
            proposed_facing = pose_facings[variation_index % len(pose_facings)]
            _apply_bundle_value(
                primary_bundle, "posture", proposed_posture, sensitivities,
                agent_id="pace_shaper",
                kind="pose_variation",
                severity="medium",
                reason="High-tension scenes should not repeat the primary cast pose signature across too many frames.",
            )
            _apply_bundle_value(
                primary_bundle, "facing_direction", proposed_facing, sensitivities,
                agent_id="pace_shaper",
                kind="pose_variation",
                severity="medium",
                reason="Facing direction was varied to break a repeated high-tension pose signature.",
            )
            contract = contract_by_frame.get(frame_id)
            if contract:
                _apply_contract_value(
                    contract, ("composition", "movement"), "slow_push", sensitivities,
                    kind="pose_variation",
                    severity="medium",
                    reason="Camera movement reinforces the varied high-tension pose.",
                )

    for frame_ids in frame_ids_by_scene.values():
        last_shot = ""
        run_length = 0
        for frame_id in frame_ids:
            contract = contract_by_frame.get(frame_id)
            if not contract:
                continue
            shot = str(_contract_get(contract, ("composition", "shot")) or "medium")
            if shot == last_shot:
                run_length += 1
            else:
                last_shot = shot
                run_length = 1
            if run_length >= 3:
                proposed = _alternate_shot(shot)
                if _apply_contract_value(
                    contract, ("composition", "shot"), proposed, sensitivities,
                    kind="pacing_variation",
                    severity="medium",
                    reason="Three consecutive frames in a scene used the same shot size.",
                ):
                    last_shot = proposed
                    run_length = 1

    holder_by_prop: dict[str, str] = {}
    for _, _, frame_id in frame_spawn:
        visible_cast = set(frame_cast.get(frame_id) or [])
        for prop_id, bundle in (prop_by_frame.get(frame_id) or {}).items():
            fields = _bundle_fields(bundle)
            holder = str(fields.get("holder_cast_id") or "")
            if holder and holder not in visible_cast:
                holder = ""
            previous_holder = holder_by_prop.get(prop_id, "")
            if holder and previous_holder and holder != previous_holder and fields.get("frame_role") == "active_held":
                _apply_bundle_value(
                    bundle, "frame_role", "transferred", sensitivities,
                    agent_id="prop_continuity_coordinator",
                    kind="prop_transfer",
                    severity="medium",
                    reason="Prop holder changed between adjacent appearances without an explicit transfer role.",
                )
            if holder:
                holder_by_prop[prop_id] = holder

    match_cut_camera_reconciliations = _reconcile_match_cut_camera_markers(
        frame_ids_by_scene=frame_ids_by_scene,
        scene_by_id=scene_by_id,
        marker_by_frame=marker_by_frame,
        contract_by_frame=contract_by_frame,
        camera_enforcement_originals=camera_enforcement_originals,
        sensitivities=sensitivities,
    )

    frame_decisions = []
    for scene, marker, frame_id in frame_spawn:
        contract = contract_by_frame.get(frame_id) or {}
        shot_variation = contract.get("shot_variation") if isinstance(contract.get("shot_variation"), dict) else {}
        frame_decisions.append({
            "frame_id": frame_id,
            "scene_id": str(scene.get("scene_id") or ""),
            "local_frame": marker.get("local_frame"),
            "has_dialogue": bool(marker.get("has_dialogue")),
            "shot": _contract_get(contract, ("composition", "shot")),
            "shot_type": shot_variation.get("shot_type"),
            "prior_frame_relation": shot_variation.get("prior_frame_relation"),
            "movement": _contract_get(contract, ("composition", "movement")),
            "focus": _contract_get(contract, ("composition", "focus")),
            "cam_direction": marker.get("cam_direction"),
            "dialogue_coverage": _contract_get(contract, ("dialogue", "coverage")),
            "cast_in_frame": frame_cast.get(frame_id) or [],
            "prop_in_frame": list((prop_by_frame.get(frame_id) or {}).keys()),
        })

    cast_decisions = [
        {
            "frame_id": str(bundle.get("frame_id") or ""),
            "cast_id": str(bundle.get("cast_id") or ""),
            "screen_position": _bundle_fields(bundle).get("screen_position"),
            "facing_direction": _bundle_fields(bundle).get("facing_direction"),
            "looking_at": _bundle_fields(bundle).get("looking_at"),
            "frame_role": _bundle_fields(bundle).get("frame_role"),
            "emotion": _bundle_fields(bundle).get("emotion"),
            "movement": _bundle_fields(bundle).get("movement"),
            "acting_cue": _bundle_fields(bundle).get("acting_cue"),
            "voice_quality": _bundle_fields(bundle).get("voice_quality"),
        }
        for bundle in cast_bundles if isinstance(bundle, dict)
    ]
    prop_decisions = [
        {
            "frame_id": str(bundle.get("frame_id") or ""),
            "prop_id": str(bundle.get("prop_id") or ""),
            "frame_role": _bundle_fields(bundle).get("frame_role"),
            "screen_position": _bundle_fields(bundle).get("screen_position"),
            "holder_cast_id": _bundle_fields(bundle).get("holder_cast_id"),
            "condition": _bundle_fields(bundle).get("condition"),
        }
        for bundle in prop_bundles if isinstance(bundle, dict)
    ]

    adjustments_applied = sum(1 for sensitivity in sensitivities if sensitivity.get("applied"))
    return {
        "protocol": "deterministic_rep_coordination_wave",
        "wave_count": 1,
        "source": "frame_writer_bundled_node_decisions",
        "scenes": len(spawn.get("scenes") or []),
        "frames": len(frame_spawn),
        "node_counts": {
            "frame_contracts": len(contract_results),
            "cast_bundles": len(cast_bundles),
            "prop_bundles": len(prop_bundles),
        },
        "sensitivities": sensitivities,
        "sensitivities_reported": len(sensitivities),
        "adjustments_applied": adjustments_applied,
        "match_cut_camera_reconciliations": match_cut_camera_reconciliations,
        "decisions": {
            "frames": frame_decisions,
            "cast_bundles": cast_decisions,
            "prop_bundles": prop_decisions,
        },
    }


def assemble_creative_output(
    spawn: dict[str, Any],
    prose_results: list[dict[str, Any]],
    stager_results: list[dict[str, Any]],
    contract_results: list[dict[str, Any]],
    cast_bundles: list[dict[str, Any]],
    prop_bundles: list[dict[str, Any]],
) -> str:
    """Build creative_output.md from the per-agent structured outputs.

    No LLM in this step — the assembler is mechanical: it interleaves
    prose paragraphs with parser frame markers in scene order, and
    appends a FRAME_CONTRACT block (with all cast.<id>.* and
    prop.<id>.* bundle fields inlined) for each frame.
    """
    by_scene_prose = {p["scene_id"]: p for p in prose_results}
    by_scene_stager = {s["scene_id"]: s for s in stager_results}
    by_frame_contract = {c["frame_id"]: c for c in contract_results}

    # Index cast/prop bundles by (frame_id, cast_id|prop_id)
    cast_bundles_by_frame: dict[str, dict[str, dict[str, Any]]] = {}
    for b in cast_bundles:
        cast_bundles_by_frame.setdefault(b["frame_id"], {})[b["cast_id"]] = b
    prop_bundles_by_frame: dict[str, dict[str, dict[str, Any]]] = {}
    for b in prop_bundles:
        prop_bundles_by_frame.setdefault(b["frame_id"], {})[b["prop_id"]] = b

    out: list[str] = []
    out.append(
        "# Creative Output (assembled from Phase 2 node-REP r2_option1)\n"
        "# Generated " + datetime.now(timezone.utc).isoformat() + "\n"
        "# Parity guarantee: every parsed marker has a FRAME_CONTRACT block\n"
        "# (LLM-emitted or Python-derived stub from marker + scene metadata)\n"
    )

    for scene in spawn["scenes"]:
        sid = scene["scene_id"]
        prose = by_scene_prose.get(sid, {})
        stager = by_scene_stager.get(sid, {})

        # Scene tag
        out.append(_scene_tag_line(scene))

        # Entry conditions + prose paragraphs (interleaved with markers)
        if prose.get("entry_conditions"):
            out.append(prose["entry_conditions"].strip() + "\n")
        prose_paragraphs = list(prose.get("prose_paragraphs") or [])
        markers = list(stager.get("markers") or [])
        dialogue_by_frame = _dialogue_by_local_frame(prose)

        # One parser marker owns the text that follows it until the next `///`.
        # Keep frame prose after the marker so cc_parser.source_text and inline
        # dialogue bind to the intended frame.
        for i, marker in enumerate(markers):
            out.append(_render_marker_line(sid, marker))
            local_frame = _coerce_local_frame(marker.get("local_frame"), len(markers)) or i + 1
            dialogue_lines = dialogue_by_frame.get(local_frame, [])
            frame_text = _render_frame_text(scene, marker, prose_paragraphs, i, dialogue_lines)
            if frame_text:
                out.append(frame_text + "\n")
            frame_id = _frame_id_for(sid, marker.get("local_frame", i + 1))
            contract = by_frame_contract.get(frame_id, {})
            cast_b = cast_bundles_by_frame.get(frame_id, {})
            prop_b = prop_bundles_by_frame.get(frame_id, {})
            out.append(_render_frame_contract(
                scene, contract, cast_b, prop_b, frame_id,
                marker=marker,
                has_primary_dialogue=bool(dialogue_lines),
            ))

        if prose.get("exit_conditions"):
            out.append(prose["exit_conditions"].strip() + "\n")
    return "\n".join(out)


def _scene_tag_line(scene: dict[str, Any]) -> str:
    pieces = [f"id={scene['scene_id']}"]
    for key in ("title", "location", "time_of_day", "int_ext", "pacing"):
        v = scene.get(key) or ""
        if v:
            pieces.append(f"{key}={v}")
    if scene.get("mood"):
        pieces.append("mood=" + ",".join(scene["mood"]))
    if scene.get("cast_in_scene"):
        pieces.append("cast=" + ",".join(scene["cast_in_scene"]))
    if scene.get("cast_states"):
        pieces.append("cast_states=" + ",".join(f"{k}:{v}" for k, v in scene["cast_states"].items()))
    if scene.get("prop_in_scene"):
        pieces.append("props=" + ",".join(scene["prop_in_scene"]))
    pieces.append("provenance=phase2_node_rep")
    return f"///BEAT: {' | '.join(pieces)}\n"


def _marker_assignment_csv(mapping: dict[str, Any]) -> str:
    parts: list[str] = []
    for key, value in mapping.items():
        clean_value = re.sub(r"[\n\r|,]+", " ", str(value or "")).strip()
        if key and clean_value:
            parts.append(f"{key}={clean_value}")
    return ",".join(parts)


def _render_marker_line(sid: str, marker: dict[str, Any]) -> str:
    cast_csv = ",".join(marker.get("cast_in_frame") or [])
    cam = marker.get("cam_direction", "")
    screen = marker.get("screen_position_map") or {}
    look = marker.get("looking_at_map") or {}
    face = marker.get("facing_towards_map") or {}
    eye = marker.get("eye_direction_map") or {}
    states = marker.get("cast_states_map") or {}
    screen_csv = ",".join(f"{k}={v}" for k, v in screen.items())
    look_csv = ",".join(f"{k}={v}" for k, v in look.items())
    face_csv = ",".join(f"{k}={v}" for k, v in face.items())
    eye_csv = ",".join(f"{k}={v}" for k, v in eye.items())
    states_csv = ",".join(f"{k}={v}" for k, v in states.items())
    dlg = " | dlg" if marker.get("has_dialogue") else ""
    loc = str(marker.get("location") or "").strip()
    loc_part = f" | loc:{loc}" if loc else ""
    states_part = f" | cast_states:{states_csv}" if states_csv else ""
    cast_state_parts: list[str] = []
    cast_frame_state_maps = marker.get("cast_frame_state_maps") if isinstance(marker.get("cast_frame_state_maps"), dict) else {}
    for field in CAST_FRAME_STATE_MAP_FIELDS:
        csv = _marker_assignment_csv(cast_frame_state_maps.get(field) or {})
        if csv:
            cast_state_parts.append(f" | {field}:{csv}")
    prop_state_parts: list[str] = []
    prop_frame_state_maps = marker.get("prop_frame_state_maps") if isinstance(marker.get("prop_frame_state_maps"), dict) else {}
    for field in PROP_FRAME_STATE_MAP_FIELDS:
        csv = _marker_assignment_csv(prop_frame_state_maps.get(field) or {})
        if csv:
            prop_state_parts.append(f" | {field}:{csv}")
    frame_state_parts: list[str] = []
    for field in ("background_sound", "background_action", "ambient_motion", "suggested_duration"):
        value = str(marker.get(field) or "").strip()
        if value:
            clean_value = re.sub(r"[\n\r|]+", " ", value).strip()
            frame_state_parts.append(f" | {field}:{clean_value}")
    return (
        f"/// cast:{cast_csv} | cam:{cam} | "
        f"screen_position:{screen_csv} | "
        f"looking_at:{look_csv} | "
        f"facing_towards:{face_csv} | "
        f"eye_direction:{eye_csv}"
        f"{''.join(cast_state_parts)}{''.join(prop_state_parts)}"
        f"{''.join(frame_state_parts)}{states_part}{loc_part}{dlg}\n"
    )


def _camera_intent_phrase(contract: dict[str, Any]) -> str:
    """Natural-language projection of the authored camera_intent.

    The numeric camera surface (rig/focus/global, orbit_deg, height_m, dist,
    position grammar, solo, look_at) is the pipeline's most expressive
    cinematography instrument, but under scene-construction bypass nothing
    solves it — this phrase is how the setup reaches the image model.
    """
    intent = contract.get("camera_intent")
    if not isinstance(intent, dict):
        return ""

    def _num(key: str) -> float | None:
        value = intent.get(key)
        try:
            return float(value) if value is not None else None
        except (TypeError, ValueError):
            return None

    mode = str(intent.get("mode") or "").strip().lower()
    bits: list[str] = []
    if mode == "rig":
        segment = "camera rigged"
        position = str(intent.get("position") or "").strip()
        if position:
            segment += f" at {position}"
        zone = str(intent.get("camera_zone") or "").strip()
        if zone:
            segment += f" in zone {zone}"
        targets = [str(t).strip() for t in (intent.get("targets") or []) if str(t).strip()]
        if targets:
            segment += f", aimed at {', '.join(targets)}"
        bits.append(segment)
    elif mode == "focus":
        subject = str(intent.get("on") or "").strip()
        segment = f"camera on {subject}" if subject else "focus camera"
        orbit = _num("orbit_deg")
        if orbit is not None:
            segment += f", orbited {orbit:.0f} degrees from the subject's front"
        dist = _num("dist")
        if dist:
            segment += f" at {dist:.1f}m"
        if intent.get("solo"):
            segment += ", framing ONLY this subject"
        bits.append(segment)
    elif mode == "global":
        segment = "placed master camera"
        x, z = _num("x"), _num("z")
        if x is not None and z is not None:
            segment += f" at grid ({x:.2f}, {z:.2f})"
        look_at = str(intent.get("look_at") or "").strip()
        if look_at:
            segment += f", target-locked on {look_at}"
        bits.append(segment)
    facing = str(intent.get("facing") or "").strip()
    if facing:
        bits.append(f"looking {facing}")
    height = _num("height_m")
    if height is not None and abs(height - 1.6) >= 0.2:
        if height <= 0.8:
            bits.append(f"low rig at {height:.1f}m (hero angle, looking up)")
        elif height >= 2.6:
            bits.append(f"crane height {height:.1f}m, looking down")
        else:
            bits.append(f"lens height {height:.1f}m")
    return "; ".join(bits)


def _render_frame_contract(
    scene: dict[str, Any],
    contract: dict[str, Any],
    cast_b: dict[str, dict[str, Any]],
    prop_b: dict[str, dict[str, Any]],
    frame_id: str,
    *,
    marker: dict[str, Any] | None = None,
    has_primary_dialogue: bool = False,
) -> str:
    if not contract:
        return f"# (FRAME_CONTRACT for {frame_id} missing — agent failed)\n"
    sid = contract.get("beat_id") or contract.get("scene_id") or scene.get("scene_id", "")
    lf = contract.get("local_frame", 1)
    lines = [f"///FRAME_CONTRACT: beat_id={sid} | local_frame={lf}"]
    lines.append(f"| action_summary: {contract.get('action_summary','')}")
    lines.append(f"| video_optimized_prompt_block: {contract.get('video_optimized_prompt_block','')}")
    lines.append(f"| suggested_duration: {contract.get('suggested_duration','')}")
    lines.append(f"| visual_flow_element: {contract.get('visual_flow_element','')}")
    lines.append(f"| emotional_arc: {contract.get('emotional_arc','')}")
    lines.append(f"| frame_state: {contract.get('frame_state','')}")
    lines.append(f"| transition_action: {contract.get('transition_action','')}")
    lines.append(f"| anchor_role: {contract.get('anchor_role','')}")
    lines.append(f"| rationale: {contract.get('rationale','')}")
    for field_name in (
        "shot_description",
        "lighting",
        "background_visual_description",
        "sfx_description",
        "atmospheric_sound_description",
    ):
        value = _contract_flat_field(contract, field_name)
        if value:
            lines.append(f"| {field_name}: {value}")

    # Project the numeric camera_intent into text. Under scene-construction
    # bypass (the production default) the engine that would solve orbit/
    # height/distance/position never runs — without this line the entire
    # numeric camera authoring surface is write-only.
    camera_phrase = _camera_intent_phrase(contract)
    if camera_phrase:
        lines.append(f"| camera_setup: {camera_phrase}")

    comp = contract.get("composition") if isinstance(contract.get("composition"), dict) else {}
    for key in ("shot", "angle", "movement", "focus", "placement", "grouping", "blocking", "depth_of_field", "lens_feel"):
        value = comp.get(key)
        if value:
            lines.append(f"| composition.{key}: {value}")

    shot_variation = contract.get("shot_variation") if isinstance(contract.get("shot_variation"), dict) else {}
    for key in ("shot_type", "prior_frame_relation", "variation_reason", "target_focus"):
        value = shot_variation.get(key)
        if value:
            lines.append(f"| shot_variation.{key}: {value}")
    partial_subjects = shot_variation.get("partial_subjects")
    if isinstance(partial_subjects, list) and partial_subjects:
        rendered = ",".join(
            f"{item.get('id')}={item.get('treatment')}"
            for item in partial_subjects
            if isinstance(item, dict) and item.get("id") and item.get("treatment")
        )
        if rendered:
            lines.append(f"| shot_variation.partial_subjects: {rendered}")

    dlg = dict(contract.get("dialogue") or {})
    if has_primary_dialogue:
        dlg["coverage"] = "primary"
        dlg.setdefault("coverage_anchor", "nearest")
    elif dlg.get("coverage") == "primary":
        dlg["coverage"] = "none"
        dlg["coverage_anchor"] = "action_only"
    for k in ("coverage", "coverage_anchor"):
        if k in dlg:
            lines.append(f"| dialogue.{k}: {dlg[k]}")

    # Per-cast bundles
    for cid, bundle in sorted(cast_b.items()):
        f = bundle.get("fields") or {}
        # Mannequin pose detail survives bypass mode as TEXT: fold the pose
        # fields into the acting_cue line (a plain string that flows through
        # FrameCastVisible into the image prompt) — in bypass mode no previs
        # renders them, so this is their only route to the renderer.
        pose_bits: list[str] = []
        zone_value = str(f.get("zone") or "").strip()
        if zone_value:
            pose_bits.append(f"in zone {zone_value}")
        for limb, resting in (("left_arm", "down"), ("right_arm", "down"),
                              ("left_leg", "straight"), ("right_leg", "straight")):
            value = str(f.get(limb) or "").strip()
            if value and value != resting:
                pose_bits.append(f"{limb.replace('_', ' ')} {value.replace('_', ' ')}")
        weight_value = str(f.get("weight_on") or "").strip()
        if weight_value and weight_value != "both":
            pose_bits.append(f"weight on {weight_value} leg")

        def _pose_deg(key: str) -> float:
            try:
                return float(f.get(key))
            except (TypeError, ValueError):
                return 0.0

        lean = _pose_deg("torso_lean_deg")
        if abs(lean) >= 5:
            pose_bits.append(f"torso leaning {'forward' if lean > 0 else 'back'} {abs(lean):.0f} degrees")
        yaw = _pose_deg("head_yaw_deg")
        if abs(yaw) >= 10:
            pose_bits.append(f"head turned {'right' if yaw > 0 else 'left'} {abs(yaw):.0f} degrees")
        pitch = _pose_deg("head_pitch_deg")
        if abs(pitch) >= 10:
            pose_bits.append(f"head tilted {'up' if pitch > 0 else 'down'} {abs(pitch):.0f} degrees")
        if pose_bits:
            cue = str(f.get("acting_cue") or "").strip()
            f = {**f, "acting_cue": (cue + "; " if cue else "") + ", ".join(pose_bits)}
        for fk in ("active_state_tag", "active_age", "screen_position", "depth",
                   "facing_direction", "eye_direction",
                   "looking_at", "posture", "frame_role", "emotion",
                   "emotion_intensity", "action", "movement",
                   "acting_cue", "voice_quality"):
            if fk in f:
                lines.append(f"| cast.{cid}.{fk}: {f[fk]}")
        rel_tokens = [
            str(token or "").strip()
            for token in (f.get("relational_position") or [])
            if str(token or "").strip()
        ]
        if rel_tokens:
            lines.append(f"| cast.{cid}.relational_position: {','.join(rel_tokens)}")

    # Per-prop bundles
    for pid, bundle in sorted(prop_b.items()):
        f = bundle.get("fields") or {}
        for fk in (
            "active_state_tag", "state", "frame_role", "screen_position",
            "holder_cast_id", "condition", "condition_or_action", "spatial_position",
        ):
            if fk in f:
                lines.append(f"| prop.{pid}.{fk}: {f[fk]}")
        if f.get("interacting_cast"):
            lines.append(f"| prop.{pid}.interacting_cast: {','.join(f['interacting_cast'])}")

    marker = marker if isinstance(marker, dict) else {}
    location_state = marker.get("location_frame_state") if isinstance(marker.get("location_frame_state"), dict) else {}
    location_id = str(marker.get("location") or scene.get("location") or "").strip()
    if location_id and location_state:
        for fk in ("atmosphere_override", "lighting_override", "damage_level", "condition_modifiers"):
            value = location_state.get(fk)
            if value:
                lines.append(f"| location.{location_id}.{fk}: {value}")

    return "\n".join(lines) + "\n"


def _frame_id_for(scene_id: str, local_frame: int) -> str:
    """Compute a deterministic global frame_id from (scene_id, local_frame).
    The actual graph parser uses sequential f_001..f_NNN globally; we mirror
    by prefixing scene-local. cc_parser may rename later; this id is just
    a key for the assembler's lookup tables."""
    return f"{scene_id}__f{local_frame:03d}"


def _write_scene_drafts(project_dir: Path, assembled: str) -> int:
    scenes_dir = project_dir / "creative_output" / "scenes"
    scenes_dir.mkdir(parents=True, exist_ok=True)
    matches = list(re.finditer(r"^///(?:SCENE|BEAT):\s*(.+)$", assembled, flags=re.MULTILINE))
    written = 0
    for index, match in enumerate(matches):
        fields = _parse_tag_fields(match.group(1))
        scene_id = fields.get("id") or f"scene_{index + 1:02d}"
        start = match.start()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(assembled)
        block = assembled[start:end].strip() + "\n"
        (scenes_dir / f"{scene_id}_draft.md").write_text(block, encoding="utf-8")
        written += 1
    return written


# ─── Tier 0 orchestration helper (extracted for testing) ───────────────────


def _scene_skeleton_frames(scene: dict[str, Any]) -> list[dict[str, Any]]:
    """Per-frame loose skeletons for cold placement, from Stage 1 markers/roster.

    Prefers Stage 1 frame blueprints (real per-frame visibility); falls back to
    a deterministic stub stager so every scene yields ``frame_count`` skeletons.
    Each skeleton carries an ``id`` (=frame_id) + ``cast_ids``/``prop_ids`` that
    :func:`pipeline.graph.scene_construction.cold_place_items` reads.
    """
    sid = str(scene.get("scene_id") or "")
    markers = _markers_from_stage1_frame_blueprints(scene) or _stub_stager(scene).get("markers") or []
    skeletons: list[dict[str, Any]] = []
    for marker in markers:
        local_frame = int(marker.get("local_frame") or (len(skeletons) + 1))
        skeletons.append({
            "id": _frame_id_for(sid, local_frame),
            "cast_ids": list(marker.get("cast_in_frame") or []),
            "prop_ids": list(marker.get("prop_in_frame") or []),
        })
    return skeletons


async def run_tier0_scene_construction(
    project_dir: Path,
    spawn: dict[str, Any],
    *,
    llm: Phase2RepLLM,
    sem: asyncio.Semaphore,
    checkpoint_namespace: str,
    sp_spatial: str,
    sp_setdesign: str,
    context_files: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Run TIER 0 scene construction and persist the frame-intent + identity sidecars.

    Steps (all additive + fail-safe):

      1. Spawn one spatial-distance agent + one set-designer agent per scene
         (checkpointed REP waves); failures fall back to schema-valid stubs.
      2. Record each agent's grid-blocking output as sensitivities.
      3. Run the deterministic COLD item-placement
         (:func:`pipeline.graph.scene_construction.cold_place_items`) over every
         frame to produce ``{frame_id: FrameSceneIntent-json}``.
      4. Build the identity registry from cast/props + the set designer's named
         set objects + rationales (operator overrides honored).
      5. Persist BOTH sidecars into ``creative_output/``.

    Returns a summary dict (sensitivities/intents/registry sizes + the recorded
    sensitivity ledger) for telemetry and testing.
    """
    from pipeline.graph.color_index import build_identity_registry
    from pipeline.graph.scene_construction import cold_place_items
    from pipeline.graph.schema_support import Floorplan
    from pipeline.manifest_language import (
        _persist_frame_intent_sidecar,
        _persist_scene_identity_sidecar,
        write_floorplan_sidecar_map,
        load_floorplan_sidecar,
    )

    scenes = spawn.get("scenes") or []
    context_files = context_files if isinstance(context_files, list) else []

    emit_substage(
        phase=2,
        stage="2.node_rep.t0",
        label="Stage 2 node-REP scene construction",
        total=max(1, len(scenes) * 2),
    )

    # ── (1) Build + run Tier-0 jobs ──────────────────────────────────
    t0_jobs: list[CheckpointJob] = []
    for scene in scenes:
        sid = scene["scene_id"]
        # Scene-scoped context files (audit B4) — projected ONCE per scene;
        # both Tier-0 agents for the scene share the same projection.
        scene_context = _scene_scoped_context_files(context_files, scene)
        t0_jobs.append((
            f"{sid}__spatial",
            f"spatial_distance:{sid}",
            lambda scene=scene, ctx=scene_context: _run_spatial_distance_agent(
                llm, scene, spawn["cast_roster"], spawn["prop_roster"],
                spawn["world_lock"], sem, sp_spatial,
                spawn.get("dialogue_policy") or {}, ctx,
            ),
            lambda payload, sid=sid: (
                isinstance(payload, dict)
                and payload.get("scene_id") == sid
                and isinstance(payload.get("spatial_sensitivities"), list)
            ),
        ))
        t0_jobs.append((
            f"{sid}__setdesign",
            f"set_designer:{sid}",
            lambda scene=scene, ctx=scene_context: _settle_set_designer_floorplan(
                llm, scene, spawn["cast_roster"], spawn["prop_roster"],
                spawn["world_lock"], sem, sp_setdesign,
                spawn.get("dialogue_policy") or {}, ctx,
            ),
            lambda payload, sid=sid: (
                isinstance(payload, dict)
                and payload.get("scene_id") == sid
                and isinstance(payload.get("floorplan"), dict)
            ),
        ))

    t0_raw, t0_checkpoint = await _run_checkpointed_jobs(
        project_dir,
        namespace=checkpoint_namespace,
        tier="t0_scene_construction",
        jobs=t0_jobs,
        progress_kind="stage2_node",
        progress_action="scene_construction",
    )

    # ── Split into per-scene spatial + set-design with stub fallback ──
    spatial_by_scene: dict[str, list[dict[str, Any]]] = {}
    setdesign_by_scene: dict[str, dict[str, Any]] = {}
    floorplan_by_scene: dict[str, Any] = {}
    # The set-designer payload carries the AUTHORITATIVE (sub)location id it designed
    # for (e.g. loc_main_hall), which is the correct key for the floorplan sidecar —
    # the `scenes` list's `location` field is often empty for sub-location scenes, so
    # keying floorplan_by_location off it silently drops per-sublocation floorplans.
    setdesign_location_by_scene: dict[str, str] = {}
    t0_spatial_stubs = 0
    t0_setdesign_stubs = 0
    sensitivities: list[dict[str, Any]] = []

    for i, r in enumerate(t0_raw):
        scene_idx = i // 2
        is_spatial = (i % 2 == 0)
        scene = scenes[scene_idx]
        sid = scene["scene_id"]
        if is_spatial:
            valid = (isinstance(r, dict) and r.get("scene_id") == sid
                     and isinstance(r.get("spatial_sensitivities"), list))
            payload = r if valid else _stub_spatial_distance(scene)
            if not valid:
                t0_spatial_stubs += 1
            records: list[dict[str, Any]] = []
            for item in payload.get("spatial_sensitivities") or []:
                if not isinstance(item, dict):
                    continue
                node_id = str(item.get("node_id") or "").strip()
                if not node_id:
                    continue
                # proposed_value carries the {x,z} pin the cold placer reads.
                proposed = {"x": item.get("x"), "z": item.get("z")}
                try:
                    elevation_m = float(item.get("elevation_m") or 0.0)
                except (TypeError, ValueError):
                    elevation_m = 0.0
                _record_sensitivity(
                    sensitivities,
                    agent_id="spatial_distance_agent",
                    node_id=node_id,
                    kind=str(item.get("kind") or "spatial_distance"),
                    severity=_sensitivity_severity(item.get("confidence")),
                    field=str(item.get("field") or "spatial_position"),
                    current_value="",
                    proposed_value=proposed,
                    reason=str(item.get("reason") or item.get("relationship") or ""),
                )
                records.append({
                    "node_id": node_id,
                    "kind": str(item.get("kind") or "spatial_distance"),
                    "field": str(item.get("field") or "spatial_position"),
                    "proposed_value": proposed,
                    # Signed story elevation (meters vs the location floor) —
                    # read by cold_place_items via _spatial_index.
                    "elevation_m": elevation_m,
                })
            spatial_by_scene[sid] = records
        else:
            valid = (isinstance(r, dict) and r.get("scene_id") == sid
                     and isinstance(r.get("floorplan"), dict))
            payload = r if valid else _stub_set_designer(scene)
            if not valid:
                t0_setdesign_stubs += 1
            setdesign_location_by_scene[sid] = str(payload.get("location_id") or "").strip()
            fp_dict = payload.get("floorplan") or {}
            objects = fp_dict.get("objects") if isinstance(fp_dict, dict) else []
            placements: list[dict[str, Any]] = []
            for obj in objects or []:
                if not isinstance(obj, dict):
                    continue
                oid = str(obj.get("object_id") or "").strip()
                if not oid:
                    continue
                placements.append({
                    "object_id": oid,
                    "name": str(obj.get("name") or oid),
                    "x": obj.get("x", 0.0),
                    "z": obj.get("z", 0.0),
                    "rationale": str(obj.get("rationale") or ""),
                    "shape": str(obj.get("shape") or "box"),
                    "size": str(obj.get("size") or "medium"),
                })
                _record_sensitivity(
                    sensitivities,
                    agent_id="set_designer_agent",
                    node_id=oid,
                    kind="set_design",
                    severity="low",
                    field="set_object",
                    current_value="",
                    proposed_value={"x": obj.get("x"), "z": obj.get("z"),
                                    "name": str(obj.get("name") or oid)},
                    reason=str(obj.get("rationale") or ""),
                )
            setdesign_by_scene[sid] = {"placements": placements}
            # Build a Floorplan model for the cold placer's env scaling.
            try:
                _fp = Floorplan.model_validate(fp_dict)
                # D3: the stable layer (marks + claimed_props) is authored ONCE in the
                # set-designer settle and is read-only thereafter. Hand downstream a
                # deep copy so no later stage mutates the settled positions. (A defensive
                # snapshot, not frozen=True — the bridge mutates entity dicts in place.)
                floorplan_by_scene[sid] = _fp.model_copy(deep=True)
            except Exception:  # noqa: BLE001 - malformed floorplan -> no env (legacy)
                floorplan_by_scene[sid] = None

    # ── (2) Build the identity registry ──────────────────────────────
    set_names: dict[str, str] = {}
    set_rationales: dict[str, str] = {}
    set_object_ids: list[str] = []
    for sid, design in setdesign_by_scene.items():
        for obj in design.get("placements") or []:
            oid = str(obj.get("object_id") or "")
            if oid and oid not in set_names:
                set_object_ids.append(oid)
                set_names[oid] = str(obj.get("name") or oid)
                set_rationales[oid] = str(obj.get("rationale") or "")

    names: dict[str, str] = dict(set_names)
    for cid, seed in (spawn.get("cast_seeds") or {}).items():
        if isinstance(seed, dict) and seed.get("name"):
            names[cid] = str(seed["name"])
    for pid, seed in (spawn.get("prop_seeds") or {}).items():
        if isinstance(seed, dict) and seed.get("name"):
            names[pid] = str(seed["name"])

    color_overrides = _tier0_color_overrides(spawn)
    registry = build_identity_registry(
        spawn.get("cast_roster") or [],
        spawn.get("prop_roster") or [],
        set_object_ids,
        overrides=color_overrides,
        names=names,
        rationales=set_rationales,
    )

    # ── (3) Reconcile to ONE floorplan per location ──────────────────
    # The set-designer authors a floorplan per scene; collapse to one per
    # location (first scene with a floorplan wins) so the geometry the cold
    # placer uses is IDENTICAL to the floorplan the Phase-3 parser later
    # hydrates onto LocationNode.floorplan. Closes the dual-floorplan seam:
    # apply_frame_geometry + the Phase-4 cardinal grid then solve against the
    # SAME room the cast were placed in.
    floorplan_by_location: dict[str, Any] = {}
    scene_location: dict[str, str] = {}
    for scene in scenes:
        sid = scene["scene_id"]
        # Prefer the set-designer payload's authoritative (sub)location id: the
        # scenes list's `location` is frequently empty for sub-location scenes,
        # which silently dropped per-sublocation floorplans from the sidecar.
        loc = setdesign_location_by_scene.get(sid) or str(scene.get("location") or "").strip()
        scene_location[sid] = loc
        fp = floorplan_by_scene.get(sid)
        if loc and fp is not None and loc not in floorplan_by_location:
            floorplan_by_location[loc] = fp

    # ── (4) COLD item-placement over every frame ─────────────────────
    frame_intents: dict[str, dict[str, Any]] = {}
    for scene in scenes:
        sid = scene["scene_id"]
        loc = scene_location.get(sid) or ""
        floorplan = floorplan_by_location.get(loc) or floorplan_by_scene.get(sid)
        spatial = spatial_by_scene.get(sid) or []
        set_design = setdesign_by_scene.get(sid) or {}
        for skeleton in _scene_skeleton_frames(scene):
            try:
                intent = cold_place_items(
                    skeleton, floorplan, spatial, set_design, registry=registry,
                )
            except Exception:  # noqa: BLE001 - one bad frame must not break the tier
                continue
            if intent.get("placements"):
                frame_intents[str(skeleton["id"])] = intent

    # ── (5) Persist sidecars + reconcile the location floorplan sidecar ─
    # Merge over the ON-DISK sidecar (same contract as
    # _persist_authored_frame_intents): the Phase-1 (G1) authored intents are
    # keyed by final f_NNN ids and must survive this tier's scene-local-keyed
    # deterministic spread — the parser attaches both key domains, scene-local
    # taking per-frame precedence.
    try:
        from pipeline.manifest_language import load_frame_intent_sidecar as _load_fi

        _fi_merged = dict(_load_fi(project_dir) or {})
    except Exception:  # noqa: BLE001 - a corrupt sidecar must not block the persist
        _fi_merged = {}
    _fi_merged.update(frame_intents)
    _persist_frame_intent_sidecar(project_dir, _fi_merged)
    _persist_scene_identity_sidecar(project_dir, registry)

    # Merge the set-designer floorplans into room_intent.json (over any Phase-1
    # authored entries) so _attach_location_floorplans hydrates LocationNode with
    # the SAME geometry used above. The merged map is ALREADY keyed by location_id,
    # so it must go through write_floorplan_sidecar_map — NOT _persist_floorplan_sidecar,
    # which extracts from a `{"locations": [...]}` skeleton and would silently write
    # nothing for this shape. Fail-safe; never raises.
    if floorplan_by_location:
        try:
            merged = dict(load_floorplan_sidecar(project_dir) or {})
            for loc, fp in floorplan_by_location.items():
                if not loc or fp is None:
                    continue
                try:
                    merged[loc] = fp.model_dump()
                except Exception:  # noqa: BLE001 - skip one bad floorplan, keep the rest
                    continue
            write_floorplan_sidecar_map(merged, project_dir)
        except Exception:  # noqa: BLE001 - reconciliation must never break the tier
            pass

    emit_checkpoint(
        kind="stage2_node",
        id="scene_construction",
        status="succeeded",
        action="scene_construction",
        frame_intents=len(frame_intents),
        registry=len(registry),
        sensitivities=len(sensitivities),
        total=max(1, len(scenes) * 2),
    )

    return {
        "tier": "t0_scene_construction",
        "checkpoint": t0_checkpoint,
        "jobs": len(t0_jobs),
        "spatial_stubs": t0_spatial_stubs,
        "setdesign_stubs": t0_setdesign_stubs,
        "sensitivities_recorded": len(sensitivities),
        "sensitivities": sensitivities,
        "frame_intents": frame_intents,
        "frame_intents_written": len(frame_intents),
        "registry": registry,
        "set_object_ids": set_object_ids,
        # Part A — the placement context the t2 synchronous round loop reuses to
        # re-cold-place authored coordinates, solve geometry, and render the
        # per-frame floorplan/camera-view grounding each round.
        "floorplan_by_location": floorplan_by_location,
        "floorplan_by_scene": floorplan_by_scene,
        "scene_location": scene_location,
        "spatial_by_scene": spatial_by_scene,
        "setdesign_by_scene": setdesign_by_scene,
    }


def _tier0_color_overrides(spawn: dict[str, Any]) -> dict[str, str]:
    """Operator-pinned ``node_id -> color-name`` overrides for the registry.

    Reads ``spawn['color_overrides']`` (a loose ``{node_id: color_name}`` map),
    if present. Fail-safe: missing/malformed -> {} so auto-assignment applies.
    """
    raw = spawn.get("color_overrides")
    if not isinstance(raw, dict):
        return {}
    return {str(k): str(v) for k, v in raw.items() if str(k) and str(v)}


# ─── Part A: synchronous per-scene frame-authoring round loop ──────────────


def _frame_authoring_floorplan_for(scene: dict[str, Any], t0_result: dict[str, Any]) -> Any:
    """Resolve the Floorplan model the cold placer + renders use for a scene."""
    sid = scene["scene_id"]
    loc = (t0_result.get("scene_location") or {}).get(sid) or str(scene.get("location") or "").strip()
    floorplan_by_location = t0_result.get("floorplan_by_location") or {}
    floorplan_by_scene = t0_result.get("floorplan_by_scene") or {}
    return floorplan_by_location.get(loc) or floorplan_by_scene.get(sid)


def _cold_place_from_contract(
    contract: dict[str, Any],
    marker: dict[str, Any],
    scene: dict[str, Any],
    t0_result: dict[str, Any],
) -> dict[str, Any] | None:
    """Cold-place ONE frame's AUTHORED contract into a FrameSceneIntent.

    Builds the skeleton from the contract's authored camera_intent + per-cast
    (x,z) and runs the SAME deterministic placer the t0 sidecar uses, so authored
    coordinates win at top priority and any blanks fall through to the spread.
    Returns the ``{"placements":..., "camera":...}`` intent, or None on failure.
    """
    from pipeline.graph.scene_construction import cold_place_items

    sid = scene["scene_id"]
    floorplan = _frame_authoring_floorplan_for(scene, t0_result)
    spatial = (t0_result.get("spatial_by_scene") or {}).get(sid) or []
    set_design = (t0_result.get("setdesign_by_scene") or {}).get(sid) or {}
    registry = t0_result.get("registry") or {}
    try:
        skeleton = _contract_to_skeleton(contract, marker)
        return cold_place_items(skeleton, floorplan, spatial, set_design, registry=registry)
    except Exception:  # noqa: BLE001 - a bad frame must not break the round
        return None


def _scene_construction_mode() -> str:
    """See :func:`pipeline.graph.directional.scene_construction_mode` (canonical)."""
    from pipeline.graph.directional import scene_construction_mode

    return scene_construction_mode()


def _scene_construction_bypassed() -> bool:
    return _scene_construction_mode() == "bypass"


def _rep_text_only() -> bool:
    """REP frame-authoring runs TEXT-ONLY (no grounding images) when set.

    True when MORPHEUSWIRE_REP_TEXT_ONLY is set (test mode: the agent works
    purely from the position-engine FORM — its own prior contract plus the
    neighbor camera/cast (x,z) coordinates and durations as text) OR when the
    scene-construction layer is bypassed (`_scene_construction_mode()` ==
    "bypass": there is no 3D layer to render grounding images from). Renders
    and the storyboard board are skipped in both cases.
    """
    if _scene_construction_bypassed():
        return True
    return (os.getenv("MORPHEUSWIRE_REP_TEXT_ONLY") or "").strip().lower() in ("1", "true", "yes", "on")


# Injected (round 2+) into the text-only frame-authoring prompt. Makes the agent
# reason about cross-frame movement from coordinates alone before re-authoring.
_FRAME_MOVEMENT_REASONING_BLOCK = (
    "\n## Movement reasoning (text-only REP — reason from the POSITION FORM, no images)\n"
    "You are correcting positions from the directional/position engine's solved FORM for THIS "
    "frame plus its neighbors (above) and your own prior contract (below). No images are given "
    "— reason spatially from the (x,z) coordinates, camera_intent, and durations.\n"
    "Before you re-author cast (x,z) + camera_intent, reason explicitly:\n"
    "1. CAUSE: why did the previous frame leave the camera/subject where it did, and where must "
    "they be for the next frame? Any movement needs a readable cause (a look, a step toward a "
    "goal, a reaction) — not drift.\n"
    "2. REASONABLENESS vs TIME & DENSITY: suggested_duration is the interval to the next beat; a "
    "subject can only travel a plausible distance in that time. Given how densely frames cover "
    "this stretch, do the start/end positions interpolate smoothly, or do they imply teleporting "
    "between adjacent frames? Keep displacement within what the duration physically allows.\n"
    "3. MOVE THE SUBJECT, OR JUST THE CAMERA? Decide whether the beat truly needs the SUBJECT to "
    "relocate, or whether it reads better as a CAMERA change only — hold the subject ~in place "
    "and re-frame (new camera position / facing / height, or a different focus target). PREFER a "
    "camera-only change unless the story genuinely requires the subject to move; over-moving "
    "subjects between dense frames reads as jitter.\n"
    "Author (x,z) so motion across this frame and its neighbors BEGINS and ENDS where it is "
    "physically sensible for the time and frame density; otherwise hold position and move the "
    "camera. Note the decision briefly in directing / field_sensitivities.\n"
)


def _frame_authoring_neighbor_text(
    scene_frame_ids: list[str], frame_id: str, best_contract: dict[str, dict[str, Any]]
) -> str:
    """Compact REP text describing the adjacent frames' AUTHORED camera + cast.

    Surfaces the immediate previous/next frame's camera_intent + cast (x,z) so the
    agent can MOVE the camera intentionally (no two adjacent frames share a camera)
    and stay spatially coherent. Empty when no neighbor has authored yet.
    """
    try:
        i = scene_frame_ids.index(frame_id)
    except ValueError:
        return ""
    lines: list[str] = []
    for j, rel in ((i - 1, "previous"), (i + 1, "next")):
        if not (0 <= j < len(scene_frame_ids)):
            continue
        c = best_contract.get(scene_frame_ids[j])
        if not isinstance(c, dict):
            continue
        cam = c.get("camera_intent") if isinstance(c.get("camera_intent"), dict) else {}
        if cam:
            cam_desc = (
                f"mode={cam.get('mode', '')} on={cam.get('on', '')} "
                f"facing={cam.get('facing', '')} (x={cam.get('x', '')},z={cam.get('z', '')})"
            )
        else:
            cam_desc = "no camera authored yet"
        cast_bits: list[str] = []
        for b in (c.get("cast_bundles") or [])[:4]:
            if not isinstance(b, dict):
                continue
            f = b.get("fields") if isinstance(b.get("fields"), dict) else {}
            if "x" in f or "z" in f:
                cast_bits.append(f"{b.get('cast_id', '')}@(x={f.get('x', '')},z={f.get('z', '')})")
        cast_desc = ("cast " + ", ".join(cast_bits)) if cast_bits else ""
        dur = c.get("suggested_duration", "")
        dur_bit = f" (dur≈{dur}s to next beat)" if dur not in ("", None) else ""
        lines.append(f"{rel} frame {scene_frame_ids[j]}{dur_bit}: camera {cam_desc}. {cast_desc}".strip())
    return "\n".join(lines)


def _render_frame_authoring_grounding(
    frame_spawn: list[tuple[dict[str, Any], dict[str, Any], str]],
    intents_by_frame: dict[str, dict[str, Any]],
    t0_result: dict[str, Any],
    *,
    out_dir: Path,
    provider: Any,
    with_camera_view: bool,
) -> tuple[dict[str, list[str]], dict[str, str]]:
    """Render each frame's grounding + the per-scene 3x3 storyboard board.

    Returns ``(frame_images, frame_board)``:
      * ``frame_images[frame_id]`` = ``[floorplan]`` (round-1 grounding) or
        ``[floorplan, camera_view]`` (``with_camera_view``).
      * ``frame_board[frame_id]`` = the storyboard PNG for that frame's 3x3 window
        (shared across a <=9-frame scene; per-frame sliding window when >9).
    Fully fail-safe: any render failure leaves that artifact out rather than raising.
    """
    from pipeline.graph import frame_storyboard

    frame_images: dict[str, list[str]] = {}
    frame_board: dict[str, str] = {}
    camview_by_frame: dict[str, str] = {}
    scene_of: dict[str, dict[str, Any]] = {}
    frames_by_scene: dict[str, list[str]] = {}
    for scene, marker, frame_id in frame_spawn:
        sid = scene["scene_id"]
        scene_of[frame_id] = scene
        frames_by_scene.setdefault(sid, []).append(frame_id)

    # (1) Per-frame floorplan (+ camera-view) renders.
    for scene, marker, frame_id in frame_spawn:
        intent = intents_by_frame.get(frame_id)
        if not isinstance(intent, dict):
            continue
        floorplan = _frame_authoring_floorplan_for(scene, t0_result)
        try:
            renders = frame_storyboard.render_frame_grounding(
                floorplan, intent, out_dir=out_dir, frame_id=frame_id, provider=provider,
            )
        except Exception:  # noqa: BLE001 - rendering must never break the round
            continue
        imgs: list[str] = []
        fp = renders.get("floorplan")
        if fp:
            imgs.append(str(fp))
        if with_camera_view:
            cv = renders.get("camera_view")
            if cv:
                camview_by_frame[frame_id] = str(cv)
                imgs.append(str(cv))
        if imgs:
            frame_images[frame_id] = imgs

    # (2) Per-scene 3x3 storyboard from the camera-views (only once they exist).
    if with_camera_view:
        board_cache: dict[tuple, str] = {}
        for sid, fids in frames_by_scene.items():
            for frame_id in fids:
                window = frame_storyboard.select_storyboard_window(fids, frame_id)
                key = tuple(window)
                if key in board_cache:
                    frame_board[frame_id] = board_cache[key]
                    continue
                cells = [
                    (w, camview_by_frame.get(w)) if w else (None, None)
                    for w in window
                ]
                board_name = f"{sid}__board__{frame_id}.png"
                try:
                    board = frame_storyboard.build_scene_storyboard(
                        cells, out_path=out_dir / "frames" / "grounding" / board_name,
                    )
                except Exception:  # noqa: BLE001 - board is additive
                    board = None
                if board:
                    board_cache[key] = str(board)
                    frame_board[frame_id] = str(board)
    return frame_images, frame_board


def _persist_authored_frame_intents(
    project_dir: Path,
    frame_spawn: list[tuple[dict[str, Any], dict[str, Any], str]],
    best_contract: dict[str, dict[str, Any]],
    t0_result: dict[str, Any],
) -> int:
    """Re-cold-place the FINAL authored contracts and MERGE over the t0 sidecar.

    The t0 frame-intent sidecar was built from the (empty-coordinate) skeleton, so
    it holds the deterministic spread. After the synchronous loop settles authored
    coordinates, re-place them and overwrite those frames in the sidecar so the
    Phase-3 parser hydrates ``FrameNode.scene_intent`` with the AUTHORED geometry.
    Additive + fail-safe: frames that authored nothing keep their deterministic
    intent; any failure leaves the sidecar untouched.
    """
    from pipeline.manifest_language import (
        _persist_frame_intent_sidecar,
        load_frame_intent_sidecar,
    )

    # Merge over the ON-DISK sidecar, not just the t0 result: in scene-
    # construction bypass mode t0 contributes nothing, and overwriting from an
    # empty base erased the Phase-1 (G1) authored intents for every frame the
    # t2 wave didn't author — the parser then found neither key domain complete.
    merged: dict[str, dict[str, Any]] = {}
    try:
        merged.update(load_frame_intent_sidecar(project_dir) or {})
    except Exception:  # noqa: BLE001 - a corrupt sidecar must not block the authored persist
        pass
    merged.update(t0_result.get("frame_intents") or {})
    updated = 0
    for scene, marker, frame_id in frame_spawn:
        contract = best_contract.get(frame_id)
        if not isinstance(contract, dict):
            continue
        skeleton = _contract_to_skeleton(contract, marker)
        # Only override when the agent actually authored coordinates.
        if not (skeleton.get("cast_placements") or skeleton.get("camera_intent")):
            continue
        intent = _cold_place_from_contract(contract, marker, scene, t0_result)
        if isinstance(intent, dict) and intent.get("placements"):
            merged[str(frame_id)] = intent
            updated += 1
    if updated:
        try:
            _persist_frame_intent_sidecar(project_dir, merged)
        except Exception:  # noqa: BLE001 - persistence must never break the run
            return 0
    return updated


async def _run_frame_authoring_rounds(
    project_dir: Path,
    spawn: dict[str, Any],
    llm: Phase2RepLLM,
    sem: asyncio.Semaphore,
    sp_contract: str,
    context_files: list[dict[str, str]] | None,
    *,
    frame_spawn: list[tuple[dict[str, Any], dict[str, Any], str]],
    prose_by_scene: dict[str, list[str]],
    checkpoint_namespace: str,
    round_total: int,
    t0_result: dict[str, Any],
    summary: dict[str, Any],
) -> list[dict[str, Any]]:
    """SYNCHRONOUS per-scene frame-authoring loop (plan Part A §4.3).

    All frames finish round N before any starts N+1 (the Ripple-Effect barrier =
    awaiting the per-round checkpoint wave). Each round re-grounds on the prior
    round's solved camera-view + the refreshed 3x3 storyboard so the scene settles
    a coherent MOVING camera. ``round_total <= 1`` is the legacy single parallel,
    text-only pass. Per-frame last-good retention: a failed/stub frame keeps its
    best prior-round contract. Returns contract_results in ``frame_spawn`` order.
    """
    round_total = max(1, min(4, int(round_total)))

    # Scene grouping (frame ids in scene order) for boards + neighbor REP.
    frames_by_scene: dict[str, list[str]] = {}
    for scene, marker, frame_id in frame_spawn:
        frames_by_scene.setdefault(scene["scene_id"], []).append(frame_id)

    # Hybrid REP chunk authoring (Gate 3): one shared wave registry — seam
    # hints + per-scene chunk telemetry. None on the default json path, so
    # the flag-off run is untouched.
    hybrid_state = _init_hybrid_wave_state(frame_spawn) if _phase2_hybrid_authoring() else None

    # Hybrid REP rounds (Stage 4.3): chunk waves 1..REP_ROUNDS plus ONE
    # confidence-gated extra round (skipped when no frame carries a
    # high-confidence unresolved sensitivity). Coordination between rounds is
    # the deterministic barrier (θ + inboxes), not the render re-grounding of
    # the legacy Part-A loop — renders stay off for hybrid rounds.
    rep_rounds_target = 0
    if hybrid_state is not None:
        from pipeline.graph import rep_chunks as _rep_chunks
        rep_rounds_target = max(1, _rep_chunks.rep_rounds())
        round_total = max(round_total, min(4, rep_rounds_target + 1))

    # Scene-scoped context files (audit B4) — projected ONCE per scene (not
    # per frame, not per round); every frame job in the scene, across all
    # authoring rounds, reuses the same projection.
    context_by_scene: dict[str, list[dict[str, str]]] = {}
    for scene, _marker, _frame_id in frame_spawn:
        sid = scene["scene_id"]
        if sid not in context_by_scene:
            context_by_scene[sid] = _scene_scoped_context_files(context_files, scene)

    # Legacy prior-FRAME continuity hint (used only on round 1, as before).
    prior_frame_hint: dict[str, dict[str, Any] | None] = {}
    prev_by_scene: dict[str, tuple[str, dict[str, Any]]] = {}
    for scene, marker, frame_id in frame_spawn:
        sid = scene["scene_id"]
        hint: dict[str, Any] | None = None
        if sid in prev_by_scene:
            pfid, pmk = prev_by_scene[sid]
            hint = {
                "frame_id": pfid,
                "local_frame": pmk.get("local_frame"),
                "stage1_shot_type_tag": pmk.get("shot_type_tag"),
                "stage1_description": pmk.get("description"),
                "cam_direction": pmk.get("cam_direction"),
                "cast_in_frame": pmk.get("cast_in_frame") or [],
                "prop_in_frame": pmk.get("prop_in_frame") or [],
                "has_dialogue": bool(pmk.get("has_dialogue")),
            }
        prior_frame_hint[frame_id] = hint
        prev_by_scene[sid] = (frame_id, marker)

    # One directional provider for the whole loop (Chromium startup is expensive).
    provider: Any = None
    grounding_dir = project_dir / "creative_output" / "stage2_grounding"
    if round_total > 1 and not _rep_text_only() and hybrid_state is None:
        try:
            from pipeline.directional import DirectionalProvider
            provider = DirectionalProvider()
        except Exception:  # noqa: BLE001 - engine unavailable -> placeholder renders
            provider = None

    best_contract: dict[str, dict[str, Any]] = {}
    frame_images: dict[str, list[str]] = {}
    frame_board: dict[str, str] = {}

    # Round-1 grounding = the FLOORPLAN only, rendered from the t0 deterministic
    # intent (no camera view exists until round 1's placement is solved).
    if round_total > 1 and not _rep_text_only() and hybrid_state is None:
        try:
            frame_images, _ = _render_frame_authoring_grounding(
                frame_spawn, dict(t0_result.get("frame_intents") or {}), t0_result,
                out_dir=grounding_dir, provider=provider, with_camera_view=False,
            )
        except Exception:  # noqa: BLE001 - grounding is additive
            frame_images = {}

    for round_idx in range(round_total):
        focus = (
            _FRAME_ROUND_FOCUS[min(round_idx, len(_FRAME_ROUND_FOCUS) - 1)]
            if round_total > 1 else ""
        )
        # Confidence-gated extra round (hybrid, Stage 4.3): only frames whose
        # inbox still carries a high-confidence unresolved sensitivity re-run.
        spawn_this_round = frame_spawn
        if hybrid_state is not None and rep_rounds_target and round_idx >= rep_rounds_target:
            threshold = _rep_chunks.rep_conf_threshold()
            spawn_this_round = [
                (s, m, fid) for s, m, fid in frame_spawn
                if any(
                    (item.get("confidence") or 0) >= threshold
                    for item in (best_contract.get(fid) or {}).get("incoming_sensitivities") or []
                    if isinstance(item, dict)
                )
            ]
            if not spawn_this_round:
                logger.info(
                    "hybrid round %d skipped: no frame carries an unresolved "
                    "sensitivity at confidence >= %.2f", round_idx + 1, threshold,
                )
                break
            logger.info(
                "hybrid round %d gated to %d/%d frames (confidence >= %.2f)",
                round_idx + 1, len(spawn_this_round), len(frame_spawn), threshold,
            )
        emit_substage(
            phase=2,
            stage=f"2.node_rep.t2.r{round_idx + 1}",
            label=f"Stage 2 frame authoring round {round_idx + 1}/{round_total}",
            total=len(spawn_this_round),
        )
        jobs: list[CheckpointJob] = []
        for scene, marker, frame_id in spawn_this_round:
            sid = scene["scene_id"]
            prev_contract = (
                best_contract.get(frame_id) if round_idx > 0
                else prior_frame_hint.get(frame_id)
            )
            neighbor = (
                _frame_authoring_neighbor_text(frames_by_scene.get(sid, []), frame_id, best_contract)
                if round_idx > 0 else ""
            )
            if _rep_text_only():
                img_paths = []  # text-only: the position FORM lives in prev_contract + neighbor text
            else:
                img_paths = list(frame_images.get(frame_id, []))
                board = frame_board.get(frame_id)
                if board:
                    img_paths.append(board)
            tier_key = (
                frame_id if round_total <= 1
                else f"{frame_id}:r{round_idx + 1}of{round_total}"
            )
            jobs.append((
                tier_key,
                f"frame_contract:{frame_id}",
                lambda scene=scene, marker=marker, frame_id=frame_id,
                       prev_contract=prev_contract, neighbor=neighbor,
                       img_paths=img_paths, round_idx=round_idx, focus=focus,
                       ctx=context_by_scene.get(sid), hybrid_state=hybrid_state:
                    _run_frame_contract_writer(
                        llm, scene, marker, frame_id,
                        prose_by_scene.get(scene["scene_id"], []),
                        prev_contract,
                        spawn["world_lock"], sem, sp_contract, ctx,
                        dialogue_policy=spawn.get("dialogue_policy"),
                        round_idx=round_idx, round_total=round_total, round_focus=focus,
                        image_paths=img_paths or None,
                        neighbor_sensitivities=neighbor,
                        hybrid_state=hybrid_state,
                    ),
                lambda payload, frame_id=frame_id: (
                    isinstance(payload, dict) and payload.get("frame_id") == frame_id
                ),
            ))

        tier = (
            "t2_frame_contract" if round_total <= 1
            else f"t2_frame_contract_r{round_idx + 1}"
        )
        raw, checkpoint = await _run_checkpointed_jobs(
            project_dir,
            namespace=checkpoint_namespace,
            tier=tier,
            jobs=jobs,
            progress_kind="stage2_frame_contract",
            progress_action="frame_contract_writer",
        )
        summary["checkpoint_waves"][tier] = checkpoint

        # BARRIER reached: fold this round's results with last-good retention.
        for (scene, marker, frame_id), r in zip(spawn_this_round, raw):
            if isinstance(r, dict) and r.get("frame_id") == frame_id:
                best_contract[frame_id] = r
            # else keep the prior round's best (last-good); stubbed at the end.

        # Hybrid REP barrier (Stage 4): deterministic aggregation between chunk
        # rounds — snaps/fills, engine re-solve, θ, sensitivity routing into
        # inboxes, advisory seam check. The next round's revision calls read
        # the settled form from best_contract and θ from hybrid_state.
        if hybrid_state is not None:
            _apply_hybrid_barrier(
                frame_spawn, best_contract, t0_result, summary, hybrid_state,
                round_index=round_idx + 1,
            )

        # Re-ground for the NEXT round (skip after the final round, and entirely
        # in text-only mode — the agent re-reads neighbor coordinates, not renders).
        # Hybrid rounds coordinate via the barrier (θ + inboxes), never renders.
        if round_idx < round_total - 1 and not _rep_text_only() and hybrid_state is None:
            intents_by_frame: dict[str, dict[str, Any]] = {}
            for scene, marker, frame_id in frame_spawn:
                c = best_contract.get(frame_id)
                if isinstance(c, dict):
                    intent = _cold_place_from_contract(c, marker, scene, t0_result)
                    if isinstance(intent, dict):
                        intents_by_frame[frame_id] = intent
            try:
                frame_images, frame_board = _render_frame_authoring_grounding(
                    frame_spawn, intents_by_frame, t0_result,
                    out_dir=grounding_dir, provider=provider, with_camera_view=True,
                )
            except Exception:  # noqa: BLE001 - grounding is additive
                pass

    # Text-only authored BLIND (no images fed to any agent), but render the
    # SETTLED positions ONCE through the directional engine so its output is
    # viewable for QC/report. These renders are never returned to an agent.
    if _rep_text_only():
        try:
            from pipeline.directional import DirectionalProvider
            render_provider: Any = DirectionalProvider()
        except Exception:  # noqa: BLE001 - engine unavailable -> placeholder renders
            render_provider = None
        settled_intents: dict[str, dict[str, Any]] = {}
        for scene, marker, frame_id in frame_spawn:
            c = best_contract.get(frame_id)
            if isinstance(c, dict):
                intent = _cold_place_from_contract(c, marker, scene, t0_result)
                if isinstance(intent, dict):
                    settled_intents[frame_id] = intent
        try:
            _render_frame_authoring_grounding(
                frame_spawn, settled_intents, t0_result,
                out_dir=grounding_dir, provider=render_provider, with_camera_view=True,
            )
            summary["tier_calls"]["t2_text_only_settled_renders"] = len(settled_intents)
        except Exception:  # noqa: BLE001 - render is additive, never fatal
            pass

    # Assemble contract_results in spawn order; stub frames that never authored.
    contract_results: list[dict[str, Any]] = []
    t2_stubs = 0
    for scene, marker, frame_id in frame_spawn:
        c = best_contract.get(frame_id)
        if not (isinstance(c, dict) and "frame_id" in c):
            summary["errors"].append({
                "tier": "2", "frame_id": frame_id,
                "error": "BadShape: no valid contract after all rounds",
                "remediation": "stub",
            })
            contract_results.append(_stub_frame_contract(scene, marker, frame_id))
            t2_stubs += 1
            continue
        contract_results.append(c)
    summary["tier_calls"]["t2"] = len(frame_spawn)
    summary["tier_calls"]["t2_stubs"] = t2_stubs
    summary["tier_calls"]["t2_rounds"] = round_total

    # Hybrid chunk telemetry: one summary line per scene + counters into the
    # phase2_node_rep summary JSON (fallback_rate is the plan §6 metric).
    # The per-round barrier already ran inside the loop.
    if hybrid_state is not None:
        _log_hybrid_chunk_summary(hybrid_state, frames_by_scene, summary)

    # Persist the settled AUTHORED scene_intents over the deterministic sidecar.
    try:
        authored = _persist_authored_frame_intents(project_dir, frame_spawn, best_contract, t0_result)
        summary["tier_calls"]["t2_authored_intents_persisted"] = authored
    except Exception:  # noqa: BLE001 - persistence must never break the run
        summary["tier_calls"]["t2_authored_intents_persisted"] = 0

    return contract_results


# ─── Top-level coordinator ─────────────────────────────────────────────────


async def run_phase2_node_rep(
    project_dir: Path,
    *,
    llm: Phase2RepLLM,
    max_concurrent: int = PHASE2_NODE_MAX_CONCURRENT,
) -> dict[str, Any]:
    """Run all 5 tiers, deterministically assemble creative_output.md,
    and write it to disk. Returns a summary dict for telemetry."""
    # Phase 2 runs BEFORE the graph exists, so no GraphStore has set the
    # default contact-log dir yet — set it here so the phase2_vision_grounding
    # (and any other Stage-2) contacts land in <project>/logs like every later
    # phase's contacts do.
    try:
        from observability.continuity_report import set_default_report_dir

        set_default_report_dir(Path(project_dir) / "logs")
    except Exception:  # noqa: BLE001 - observability never breaks the run
        pass
    spawn = derive_spawn_manifest(project_dir)
    checkpoint_namespace = _spawn_checkpoint_namespace(spawn)
    sem = asyncio.Semaphore(max(1, max_concurrent))

    # Load agent system prompts from disk
    from agent_prompts import load_system_prompt
    sp_prose = load_system_prompt("stage2/phase2/prose_writer.md", fallback="(prose writer prompt missing)")
    sp_stager = load_system_prompt("stage2/phase2/scene_stager.md", fallback="(scene stager prompt missing)")
    sp_contract = load_system_prompt("stage2/phase2/frame_contract_writer.md", fallback="(frame contract writer prompt missing)")
    sp_spatial = load_system_prompt("stage2/phase2/spatial_distance_agent.md", fallback="(spatial distance agent prompt missing)")
    sp_setdesign = load_system_prompt("stage2/phase2/set_designer_agent.md", fallback="(set designer agent prompt missing)")
    context_files = spawn.get("context_files") if isinstance(spawn.get("context_files"), list) else []

    summary: dict[str, Any] = {
        "tier_calls": {},
        "errors": [],
        "writer": "phase2_node_rep:r2_option1",
        "started_at": datetime.now(timezone.utc).isoformat(),
        "cast_roster_repairs": spawn.get("cast_roster_repairs") or {},
        "context_files": _context_file_fingerprints(context_files),
        "context_scope": _stage2_context_scope_mode(),
        "checkpoint_namespace": checkpoint_namespace,
        "checkpoint_waves": {},
    }

    # ── TIER 0: Scene construction (spatial-distance + set-designer) ─
    # Author cast/object blocking on the GRID, collapse it cold into
    # per-frame FrameSceneIntents, and persist the frame-intent + identity
    # sidecars. Additive + fail-safe: any failure falls back to stubs and the
    # downstream legacy screen-space path still applies.
    t0_result: dict[str, Any] = {}
    if _scene_construction_bypassed():
        # The 3D scene-construction layer is being extracted into a separate
        # microservice. In bypass mode nothing here runs: no Tier-0 agents, no
        # floorplans, no previs renders, no engine solve — locations serve the
        # prompt-driven cardinal view images and the frame writers author the
        # legacy screen-space fields directly (any authored room intent is
        # retained as data for the future service, unsolved). Execution falls
        # through to Tier 1 with an empty t0_result.
        logger.info(
            "phase2_node_rep tier 0 BYPASSED (MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE=bypass): "
            "no scene-construction agents, no previs renders, no engine solve"
        )
        summary["tier_calls"]["t0"] = "bypassed"
        summary["scene_construction"] = {"mode": "bypass"}
    else:
        logger.info("phase2_node_rep tier 0: %d spatial_distance + %d set_designer agents", len(spawn["scenes"]), len(spawn["scenes"]))
        try:
            t0_result = await run_tier0_scene_construction(
                project_dir,
                spawn,
                llm=llm,
                sem=sem,
                checkpoint_namespace=checkpoint_namespace,
                sp_spatial=sp_spatial,
                sp_setdesign=sp_setdesign,
                context_files=context_files,
            )
            summary["checkpoint_waves"]["t0_scene_construction"] = t0_result.get("checkpoint")
            summary["tier_calls"]["t0"] = t0_result.get("jobs", 0)
            summary["tier_calls"]["t0_spatial_stubs"] = t0_result.get("spatial_stubs", 0)
            summary["tier_calls"]["t0_setdesign_stubs"] = t0_result.get("setdesign_stubs", 0)
            summary["tier_calls"]["t0_sensitivities"] = t0_result.get("sensitivities_recorded", 0)
            summary["scene_construction"] = {
                "frame_intents_written": t0_result.get("frame_intents_written", 0),
                "registry_size": len(t0_result.get("registry") or {}),
                "set_object_ids": t0_result.get("set_object_ids") or [],
            }
        except Exception as exc:  # noqa: BLE001 - scene construction must never break a run
            logger.warning("phase2_node_rep tier 0 scene construction skipped: %s", exc)
            summary["errors"].append({"tier": "0", "error": f"{type(exc).__name__}: {exc}",
                                      "remediation": "legacy_screen_space_path"})

    # ── TIER 1: Scene-level (parallel) ──────────────────────────────
    logger.info("phase2_node_rep tier 1: %d scene_stagers + %d prose_writers", len(spawn["scenes"]), len(spawn["scenes"]))
    emit_substage(
        phase=2,
        stage="2.node_rep.t1",
        label="Stage 2 node-REP scene writers",
        total=len(spawn["scenes"]) * 2,
    )
    t1_jobs: list[CheckpointJob] = []
    for scene in spawn["scenes"]:
        sid = scene["scene_id"]
        # Scene-scoped context files (audit B4) — projected ONCE per scene;
        # the stager + prose writer for the scene share the same projection.
        scene_context = _scene_scoped_context_files(context_files, scene)
        t1_jobs.append(
            (
                f"{sid}__stager",
                f"scene_stager:{sid}",
                lambda scene=scene, ctx=scene_context: _run_scene_stager(
                    llm, scene, spawn["cast_roster"], spawn["prop_roster"],
                    spawn["world_lock"], sem, sp_stager,
                    spawn.get("dialogue_policy") or {},
                    ctx,
                ),
                lambda payload, sid=sid: (
                    isinstance(payload, dict)
                    and payload.get("scene_id") == sid
                    and isinstance(payload.get("markers"), list)
                ),
            )
        )
        t1_jobs.append(
            (
                f"{sid}__prose",
                f"prose_writer:{sid}",
                lambda scene=scene, ctx=scene_context: _run_prose_writer(
                    llm, scene, spawn["cast_seeds"], spawn["world_lock"], sem, sp_prose,
                    spawn.get("dialogue_policy") or {},
                    ctx,
                ),
                lambda payload, sid=sid: (
                    isinstance(payload, dict)
                    and payload.get("scene_id") == sid
                    and isinstance(payload.get("prose_paragraphs"), list)
                ),
            )
        )
    t1_raw, t1_checkpoint = await _run_checkpointed_jobs(
        project_dir,
        namespace=checkpoint_namespace,
        tier="t1_scene",
        jobs=t1_jobs,
        progress_kind="stage2_node",
        progress_action="scene_writer",
    )
    summary["checkpoint_waves"]["t1_scene"] = t1_checkpoint
    summary["tier_calls"]["t1"] = len(t1_jobs)

    # Split into stager + prose lists with stub fallback for any failure.
    # Critical for parity: if a scene's stager fails, we still need
    # frame_count markers so Tier-2 contracts are spawned and the
    # quality gate's marker-count check passes.
    stager_results: list[dict[str, Any]] = []
    prose_results: list[dict[str, Any]] = []
    t1_stager_stubs = 0
    t1_prose_stubs = 0
    for i, r in enumerate(t1_raw):
        scene_idx = i // 2
        is_stager = (i % 2 == 0)
        scene = spawn["scenes"][scene_idx]
        sid = scene["scene_id"]
        valid = isinstance(r, dict) and r.get("scene_id") == sid and (
            ("markers" in r) if is_stager else ("prose_paragraphs" in r)
        )
        if not valid:
            err_kind = type(r).__name__ if isinstance(r, Exception) else "BadShape"
            err_msg = str(r) if isinstance(r, Exception) else "missing required fields"
            summary["errors"].append({"tier": "1", "scene": sid,
                                       "agent": "stager" if is_stager else "prose",
                                       "error": f"{err_kind}: {err_msg}",
                                       "remediation": "stub"})
            if is_stager:
                stager_results.append(_stub_stager(scene))
                t1_stager_stubs += 1
            else:
                prose_results.append(_stub_prose(scene))
                t1_prose_stubs += 1
            continue
        if is_stager:
            stager_results.append(r)
        else:
            prose_results.append(r)
    summary["tier_calls"]["t1_stager_stubs"] = t1_stager_stubs
    summary["tier_calls"]["t1_prose_stubs"] = t1_prose_stubs

    dialogue_turns_bound = _apply_dialogue_plan_to_stagers(spawn, prose_results, stager_results)
    summary["dialogue_turns_bound"] = dialogue_turns_bound

    # Force camera movement: no two consecutive frames within a scene may
    # share a cam_direction. The stager LLM is only instructed to vary, so a
    # degenerate/locked sequence would otherwise pass straight through.
    cams_adjusted = 0
    camera_enforcement_originals: dict[tuple[str, int], dict[str, Any]] = {}
    for s_result in stager_results:
        markers = s_result.get("markers") or []
        scene_id = str(s_result.get("scene_id") or "")
        before = [
            (marker, _camera_enforcement_snapshot(marker))
            for marker in markers
            if isinstance(marker, dict)
        ]
        cams_adjusted += _enforce_camera_movement(markers)
        for marker, snapshot in before:
            local_frame = int(marker.get("local_frame") or 1)
            if (
                marker.get("cam_direction") != snapshot.get("cam_direction")
                or marker.get("screen_position_map") != snapshot.get("screen_position_map")
            ):
                camera_enforcement_originals[(scene_id, local_frame)] = snapshot
    summary["camera_moves_enforced"] = cams_adjusted

    # ── TIER 2: Per-frame contract shells ────────────────────────────
    # Walk stager outputs in scene order to build the frame spawn list
    frame_spawn: list[tuple[dict[str, Any], dict[str, Any], str]] = []
    for scene in spawn["scenes"]:
        sid = scene["scene_id"]
        s_result = next((s for s in stager_results if s.get("scene_id") == sid), None)
        if not s_result:
            continue
        for marker in s_result.get("markers") or []:
            frame_id = _frame_id_for(sid, marker.get("local_frame", 1))
            frame_spawn.append((scene, marker, frame_id))

    logger.info("phase2_node_rep tier 2: %d frame_contract_writers", len(frame_spawn))
    emit_substage(
        phase=2,
        stage="2.node_rep.t2",
        label="Stage 2 frame contract writers",
        total=len(frame_spawn),
    )
    # Get prose paragraphs per scene for context
    prose_by_scene: dict[str, list[str]] = {p["scene_id"]: p.get("prose_paragraphs") or [] for p in prose_results}
    # Part A — SYNCHRONOUS per-scene frame-authoring loop: all frames advance
    # round N together (barrier), each round re-grounded on the prior round's
    # solved camera-view + 3x3 storyboard so the scene settles a coherent MOVING
    # camera. MORPHEUSWIRE_FRAME_AUTHORING_ROUNDS<=1 = legacy single text-only pass.
    contract_results = await _run_frame_authoring_rounds(
        project_dir, spawn, llm, sem, sp_contract, context_files,
        frame_spawn=frame_spawn,
        prose_by_scene=prose_by_scene,
        checkpoint_namespace=checkpoint_namespace,
        round_total=_frame_authoring_rounds(),
        t0_result=t0_result,
        summary=summary,
    )

    contract_by_frame: dict[str, dict[str, Any]] = {c["frame_id"]: c for c in contract_results}

    # ── Bundles authored inside frame contracts ─────────────────────
    # Separate per-cast/per-prop LLM tiers were retired for cost. Frame
    # contract writers now emit all same-frame bundles and sensitivities in
    # one structured response; this adapter keeps downstream markdown/parser
    # behavior stable.
    emit_substage(
        phase=2,
        stage="2.node_rep.bundles",
        label="Stage 2 folding frame bundles",
        total=len(frame_spawn),
    )
    cast_bundles, prop_bundles, t3_cast_stubs, t3_prop_stubs = _normalize_frame_writer_bundles(
        frame_spawn=frame_spawn,
        contract_by_frame=contract_by_frame,
        summary=summary,
    )
    emit_checkpoint(
        kind="stage2_node",
        id="frame_writer_bundles",
        status="succeeded",
        action="fold_frame_writer_bundles",
        cast_bundles=len(cast_bundles),
        prop_bundles=len(prop_bundles),
        cast_stubs=t3_cast_stubs,
        prop_stubs=t3_prop_stubs,
        total=len(frame_spawn),
    )
    summary["checkpoint_waves"]["t3_cast_bundle"] = {
        "tier": "t3_cast_bundle",
        "mode": "folded_into_frame_contract_writer",
        "total": len(cast_bundles),
        "completed": len(cast_bundles) - t3_cast_stubs,
        "missing": t3_cast_stubs,
        "waves": [],
    }
    summary["checkpoint_waves"]["t3_prop_bundle"] = {
        "tier": "t3_prop_bundle",
        "mode": "folded_into_frame_contract_writer",
        "total": len(prop_bundles),
        "completed": len(prop_bundles) - t3_prop_stubs,
        "missing": t3_prop_stubs,
        "waves": [],
    }
    summary["tier_calls"]["t3_cast"] = 0
    summary["tier_calls"]["t3_prop"] = 0
    summary["tier_calls"]["t3_cast_bundles_from_frame_writer"] = len(cast_bundles)
    summary["tier_calls"]["t3_prop_bundles_from_frame_writer"] = len(prop_bundles)
    summary["tier_calls"]["t3_cast_stubs"] = t3_cast_stubs
    summary["tier_calls"]["t3_prop_stubs"] = t3_prop_stubs

    # ── REP coordination wave ────────────────────────────────────────
    # Frame writers make local frame/cast/prop decisions in one response.
    # This deterministic wave publishes their sensitivity messages and applies
    # bounded repairs before markdown materialization.
    emit_substage(
        phase=2,
        stage="2.node_rep.rep",
        label="Stage 2 coordinating sensitivities",
        total=len(frame_spawn),
    )
    rep_wave = _run_rep_coordination_wave(
        spawn, frame_spawn, contract_results, cast_bundles, prop_bundles,
        camera_enforcement_originals=camera_enforcement_originals,
    )
    summary["rep_wave"] = {
        "protocol": rep_wave["protocol"],
        "wave_count": rep_wave["wave_count"],
        "sensitivities_reported": rep_wave.get("sensitivities_reported", 0),
        "adjustments_applied": rep_wave["adjustments_applied"],
        "match_cut_camera_reconciliations": rep_wave.get("match_cut_camera_reconciliations", 0),
        "node_counts": rep_wave["node_counts"],
    }
    summary["tier_calls"]["rep_wave_sensitivities_reported"] = rep_wave.get("sensitivities_reported", 0)
    summary["tier_calls"]["rep_wave_adjustments"] = rep_wave["adjustments_applied"]
    summary["tier_calls"]["rep_wave_match_cut_camera_reconciliations"] = rep_wave.get("match_cut_camera_reconciliations", 0)
    emit_checkpoint(
        kind="stage2_node",
        id="rep_sensitivity_wave",
        status="succeeded",
        action="coordinate_sensitivities",
        sensitivities=rep_wave.get("sensitivities_reported", 0),
        adjustments=rep_wave["adjustments_applied"],
        total=len(frame_spawn),
    )
    co_dir = project_dir / "creative_output"
    co_dir.mkdir(parents=True, exist_ok=True)
    rep_wave_path = co_dir / "phase2_node_rep_wave.json"
    rep_wave_path.write_text(json.dumps(rep_wave, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    summary["rep_wave_path"] = str(rep_wave_path)

    # ── Deterministic assembly ───────────────────────────────────────
    emit_substage(
        phase=2,
        stage="2.node_rep.assembly",
        label="Stage 2 assembling creative output",
        total=len(frame_spawn),
    )
    assembled = assemble_creative_output(
        spawn, prose_results, stager_results, contract_results,
        cast_bundles, prop_bundles,
    )
    co_path = co_dir / "creative_output.md"
    backup = co_path.with_suffix(".md.pre_node_rep.bak")
    if co_path.exists():
        try:
            backup.write_text(co_path.read_text(encoding="utf-8"))
        except Exception:
            pass
    scene_drafts_written = _write_scene_drafts(project_dir, assembled)
    tmp_co_path = co_path.with_suffix(".md.tmp")
    tmp_co_path.write_text(assembled, encoding="utf-8")
    tmp_co_path.replace(co_path)
    emit_checkpoint(
        kind="stage2_node",
        id="creative_output",
        status="succeeded",
        action="assemble_creative_output",
        frames=len(frame_spawn),
        cast_bundles=len(cast_bundles),
        prop_bundles=len(prop_bundles),
        total=len(frame_spawn),
    )

    summary.update({
        "completed_at": datetime.now(timezone.utc).isoformat(),
        "scenes": len(spawn["scenes"]),
        "frames": len(frame_spawn),
        "cast_bundles": len(cast_bundles),
        "prop_bundles": len(prop_bundles),
        "scene_drafts_written": scene_drafts_written,
        "creative_output_path": str(co_path),
        "creative_output_bytes": len(assembled.encode("utf-8")),
    })
    tc = summary["tier_calls"]
    total_stubs = (
        tc.get("t1_stager_stubs", 0) + tc.get("t1_prose_stubs", 0)
        + tc.get("t2_stubs", 0)
        + tc.get("t3_cast_stubs", 0) + tc.get("t3_prop_stubs", 0)
    )
    summary["total_stubs"] = total_stubs
    # Guarantee every persisted contract is gate-valid (fills only fields a
    # json_object provider dropped; no-op for strict-schema providers).
    contract_results = [_normalize_frame_contract(c) for c in contract_results]
    contracts_path = co_dir / "phase2_node_rep_frame_contracts.json"
    contracts_doc = {
        "schema": "phase2_node_rep_frame_contracts.v1",
        "writer": summary["writer"],
        "checkpoint_namespace": checkpoint_namespace,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "frame_contracts": contract_results,
        "context_files": _context_file_fingerprints(context_files),
        "scene_stagers": stager_results,
        "scene_prose": prose_results,
        "cast_bundles": cast_bundles,
        "prop_bundles": prop_bundles,
        "rep_wave": rep_wave,
    }
    contracts_path.write_text(
        json.dumps(contracts_doc, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    summary["frame_contracts_path"] = str(contracts_path)
    summary_path = co_dir / "phase2_node_rep_summary.json"
    summary["summary_path"] = str(summary_path)
    summary_path.write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    logger.info(
        "phase2_node_rep r2_option1 complete: %d scenes / %d frames / "
        "%d cast_bundles / %d prop_bundles / %d errors / %d stub backfills "
        "(t1_stager=%d t1_prose=%d t2=%d t3_cast=%d t3_prop=%d)",
        summary["scenes"], summary["frames"],
        summary["cast_bundles"], summary["prop_bundles"], len(summary["errors"]),
        total_stubs,
        tc.get("t1_stager_stubs", 0), tc.get("t1_prose_stubs", 0),
        tc.get("t2_stubs", 0),
        tc.get("t3_cast_stubs", 0), tc.get("t3_prop_stubs", 0),
    )
    return summary


__all__ = [
    "run_phase2_node_rep",
    "run_tier0_scene_construction",
    "derive_spawn_manifest",
    "assemble_creative_output",
    "Phase2RepLLM",
]
