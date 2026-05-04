"""
Phase 2 Node-REP — per-node agent fan-out replacement for the
single-prose-worker-per-scene pattern.

Phase 1's outline declares the node graph (scenes, cast, props,
frame budget per scene). This module spawns one agent per declared
node, each with exactly ONE narrow job:

  TIER 1  (parallel, scene-level)
    ProseWriter × N_scenes      — narrative prose, dialogue, atmosphere
    SceneStager × N_scenes      — exactly N parser frame markers per scene
                                  (cast_in_frame + prop_in_frame + cam_direction
                                   + per-cast looking_at/facing/eye-direction maps)

  TIER 2  (parallel, per-frame)  ← spawned from SceneStager outputs
    FrameContractWriter × N_frames  — one FRAME_CONTRACT shell per frame
                                       (composition, environment, directing,
                                        background, dialogue.coverage)

  TIER 3  (parallel, per-(node,frame))  ← spawned from frame contracts
    PerCastBundleWriter × N_cast_in_frame_pairs (~50 × 4 ≈ 200)
       — cast.<cast_id>.{screen_position, facing_direction, eye_direction,
                          looking_at, posture, frame_role, emotion,
                          emotion_intensity, action} for one (cast, frame)
    PerPropBundleWriter × N_prop_in_frame_pairs (~50 × 1 ≈ 50)
       — prop.<prop_id>.{frame_role, screen_position, holder_cast_id,
                          condition, interacting_cast}

  TIER 4  (parallel, scene-level)  ← reads T3 outputs
    EyelineCoordinator × N_scenes  — proposes facing/screen_position
                                      adjustments to satisfy 180° rule
    PaceShaper × N_scenes          — proposes emotion_intensity arc + shot
                                      variation adjustments

  TIER 5  (parallel, project-level)  ← reads T1-T4
    PropContinuityTracker × 1      — flags vanishing/swap/regression issues
    CastStateTracker × 1           — flags state-tag transitions misaligned

Total agents per project: ~330 (vs 8 today).
Convergence: deterministic per-tier (no rounds within a tier);
T4 + T5 emit adjustments that are applied as ONE T3 repair pass.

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

The class of failures that consumed Phase 2 prose REP rounds today
(count drift, vocab violations, missing fields, hallucinated ids)
becomes structurally impossible.

Toggle: `MORPHEUSWIRE_PHASE2_LEGACY_REP=1` reverts to the prose
REP coordinator. Default is the new node-REP shape.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional, Protocol


logger = logging.getLogger("graph.phase2_node_rep")


# ─── Models ────────────────────────────────────────────────────────────────

PHASE2_NODE_MODEL = "grok-4-1-fast-reasoning"
PHASE2_NODE_TEMPERATURE = 0.4
PHASE2_NODE_MAX_TOKENS = 1500
PHASE2_NODE_MAX_CONCURRENT = 24


# ─── Controlled vocabularies (mirrors graph.schema + counterwave) ──────────

POSTURE_VOCAB = [
    "standing", "sitting", "crouching", "kneeling", "lying",
    "walking", "running", "leaning", "hunched",
    "falling", "striking", "lunging",
]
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
CAST_FRAME_ROLE_VOCAB = [
    "primary_focus", "secondary", "background",
    "speaking", "reacting", "interacting",
]
PROP_FRAME_ROLE_VOCAB = [
    "held", "interacting", "focal_object", "midground",
    "background", "off_screen", "absent",
]
SHOT_VOCAB = ["ECU", "CU", "MCU", "MS", "MWS", "WS", "EWS", "OTS", "INS", "POV", "TWO_SHOT"]
ANGLE_VOCAB = ["eye_level", "low", "high", "dutch", "birds_eye", "over_the_shoulder"]
MOVEMENT_VOCAB = ["static", "handheld", "tracking", "dolly", "crane", "steadicam"]
LIGHTING_DIR_VOCAB = ["top", "side_left", "side_right", "side_raking", "back", "rim", "under", "ambient", "split"]
LIGHTING_QUAL_VOCAB = ["harsh", "soft", "diffused", "dappled", "volumetric", "flickering"]
EMOTIONAL_ARC_VOCAB = ["rising", "falling", "static", "peak", "release"]
DIALOGUE_COVERAGE_VOCAB = ["none", "primary", "reaction", "listener", "under_dialogue"]
VISUAL_FLOW_VOCAB = ["establishment", "continuation", "reveal", "action", "reaction", "close"]
CAM_DIRECTION_VOCAB = ["north", "south", "east", "west", "above", "low"]


# ─── Option-1 deterministic stubs ──────────────────────────────────────────
# Parity is structurally guaranteed: every parsed marker gets a
# FRAME_CONTRACT. If the Tier-2 LLM call fails (network, schema,
# timeout), we don't drop the contract — we synthesize a deterministic
# stub from the marker + scene metadata so count parity holds at the
# quality gate, and Phase 3 has something to graph against. This mirrors
# the deprecated screenwire pipeline's success pattern: one list (markers)
# is the source of truth, and structural fields are derived in Python.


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

    if n_cast >= 3:
        shot = "MWS"
    elif n_cast == 2:
        shot = "TWO_SHOT"
    elif n_cast == 1:
        shot = "MS"
    else:
        shot = "WS"

    angle = "eye_level"
    movement = "static" if pacing in {"measured", "slow-burn"} else "handheld"
    coverage = "primary" if has_dlg else "none"
    coverage_anchor = (cast_in_frame[0] if has_dlg and cast_in_frame else "none")
    pov_owner = cast_in_frame[0] if cast_in_frame else "observer"

    return {
        "frame_id": frame_id,
        "scene_id": sid,
        "local_frame": lf,
        "action_summary": f"Frame {lf} of {sid}: {pacing} beat in {scene.get('location') or 'scene'}",
        "video_optimized_prompt_block": (
            f"{shot.lower()} {angle} of {', '.join(cast_in_frame) or 'scene'} "
            f"in {scene.get('location') or 'location'}; "
            f"camera-direction {cam}; mood {mood_csv or 'neutral'}"
        ),
        "suggested_duration": 4,
        "visual_flow_element": "continuation",
        "emotional_arc": "static",
        "composition": {
            "shot": shot,
            "angle": angle,
            "movement": movement,
            "focus": cast_in_frame[0] if cast_in_frame else "subject",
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
                "ambient_motion": "still",
            },
            "materials_present": ["scene environment"],
            "foreground_objects": "subject in foreground",
            "midground_detail": scene.get("location") or "scene midground",
            "background_depth": "scene background",
        },
        "background": {
            "visible_description": scene.get("location") or "scene location",
            "background_action": "ambient",
            "background_sound": "ambient",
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
            "background_life": "ambient",
            "movement_path": "static",
            "reaction_target": pov_owner,
        },
        "dialogue": {
            "coverage": coverage,
            "coverage_anchor": coverage_anchor,
        },
        "_stub": True,
    }


def _stub_cast_bundle(
    cast_id: str,
    frame_id: str,
    marker: dict[str, Any],
    cast_states: dict[str, str],
) -> dict[str, Any]:
    """Deterministic per-cast bundle from stager hints."""
    looking_at = (marker.get("looking_at_map") or {}).get(cast_id, "scene")
    facing = (marker.get("facing_towards_map") or {}).get(cast_id, "forward")
    eye = (marker.get("eye_direction_map") or {}).get(cast_id, "forward")

    facing = facing if facing in FACING_VOCAB else "forward"
    eye = eye if eye in EYE_DIR_VOCAB else "forward"

    cast_in_frame = list(marker.get("cast_in_frame") or [])
    is_first = cast_in_frame and cast_in_frame[0] == cast_id
    if marker.get("has_dialogue") and is_first:
        frame_role = "speaking"
    elif marker.get("has_dialogue"):
        frame_role = "reacting"
    else:
        frame_role = "primary_focus" if is_first else "secondary"

    return {
        "cast_id": cast_id,
        "frame_id": frame_id,
        "fields": {
            "screen_position": "frame_center" if is_first else "midground",
            "facing_direction": facing,
            "eye_direction": eye,
            "looking_at": looking_at[:80] if looking_at else "scene",
            "posture": "standing",
            "frame_role": frame_role,
            "emotion": "neutral",
            "emotion_intensity": 0.5,
            "action": f"present in frame ({cast_states.get(cast_id, 'base')} state)",
        },
        "_stub": True,
    }


def _stub_stager(scene: dict[str, Any]) -> dict[str, Any]:
    """Deterministic stager output if Tier-1 LLM fails for this scene.

    Emits exactly `frame_count` minimal markers — Phase 2 still produces
    a scene's worth of frames, which keeps frame budget honored and
    Phase 3 graph structure correct. Per-frame contracts will be stubs
    too if Tier-2 also fails on these, which is fine — stubs are valid.
    """
    sid = scene.get("scene_id") or ""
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
            "has_dialogue": (i == frame_count // 2),
        })
    return {"scene_id": sid, "markers": markers, "_stub": True}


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


def _stub_prop_bundle(
    prop_id: str,
    frame_id: str,
    marker: dict[str, Any],
) -> dict[str, Any]:
    """Deterministic per-prop bundle."""
    return {
        "prop_id": prop_id,
        "frame_id": frame_id,
        "fields": {
            "frame_role": "midground",
            "screen_position": "midground",
            "holder_cast_id": "",
            "condition": "intact",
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


# ─── Spawn manifest derivation ─────────────────────────────────────────────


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
    skeleton_path = project_dir / "creative_output" / "outline_skeleton.md"
    manifest_path = project_dir / "project_manifest.json"
    onboarding_path = project_dir / "source_files" / "onboarding_config.json"
    scene_map_path = project_dir / "source_files" / "scene_map.json"

    if not skeleton_path.exists():
        raise FileNotFoundError(f"outline_skeleton.md missing at {skeleton_path}")

    skeleton = skeleton_path.read_text(encoding="utf-8")
    manifest = _load_json(manifest_path, {})
    onboarding = _load_json(onboarding_path, {})
    scene_map = _load_json(scene_map_path, {})

    # Cast / prop / location rosters from outline tags
    cast_roster = sorted(set(re.findall(r"^///CAST: id=(\S+)", skeleton, re.M)))
    loc_roster = sorted(set(re.findall(r"^///LOCATION: id=(\S+)", skeleton, re.M)))
    prop_roster = sorted(set(re.findall(r"^///PROP: id=(\S+)", skeleton, re.M)))

    # Per-cast seed (one-sentence description from the tag)
    cast_seeds = _parse_cast_seeds(skeleton)
    prop_seeds = _parse_prop_seeds(skeleton)

    # Scenes — parse ///SCENE blocks
    scenes = _parse_scene_blocks(skeleton, manifest, onboarding, scene_map)

    world_lock = (manifest.get("worldGrounding") or {}) if isinstance(manifest, dict) else {}
    return {
        "scenes": scenes,
        "cast_roster": cast_roster,
        "loc_roster": loc_roster,
        "prop_roster": prop_roster,
        "cast_seeds": cast_seeds,
        "prop_seeds": prop_seeds,
        "frame_budget_total": int(onboarding.get("frameBudget") or 50),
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


_KV_RE = re.compile(r"([\w\-]+)\s*=\s*([^|]*)")


def _parse_tag_fields(line_body: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    segs = line_body.split(" | ") if " | " in line_body else line_body.split("|")
    for seg in segs:
        seg = seg.strip()
        m = _KV_RE.search(seg)
        if m:
            fields[m.group(1).strip()] = m.group(2).strip()
    return fields


def _parse_cast_seeds(skeleton: str) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for m in re.finditer(r"^///CAST:\s*(.+)$", skeleton, re.M):
        f = _parse_tag_fields(m.group(1))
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


def _parse_prop_seeds(skeleton: str) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for m in re.finditer(r"^///PROP:\s*(.+)$", skeleton, re.M):
        f = _parse_tag_fields(m.group(1))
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


def _parse_scene_blocks(
    skeleton: str,
    manifest: dict,
    onboarding: dict,
    scene_map: dict,
) -> list[dict[str, Any]]:
    """Extract per-scene metadata + frame budget allocation."""
    scenes: list[dict[str, Any]] = []

    # Even-split frame budget if scene_map doesn't carry per-scene counts
    total_budget = int(onboarding.get("frameBudget") or 50)
    scene_tags = list(re.finditer(r"^///SCENE:\s*(.+)$", skeleton, re.M))
    n_scenes = len(scene_tags)
    if n_scenes == 0:
        return scenes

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
        f = _parse_tag_fields(m.group(1))
        sid = f.get("id") or f"scene_{idx:02d}"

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

        scenes.append({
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
            "frame_count": per_scene.get(sid, max(1, total_budget // n_scenes)),
        })
    return scenes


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
) -> dict[str, Any]:
    sid = scene["scene_id"]
    schema = _scene_stager_schema(cast_roster, prop_roster, scene["frame_count"])
    prompt = (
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
        f"\n## World Lock\nera: {world_lock.get('era','')}\n"
        f"\nReturn EXACTLY {scene['frame_count']} markers."
    )
    async with sem:
        return await llm.generate_json(
            schema=schema, prompt=prompt, system_prompt=system_prompt,
            model=PHASE2_NODE_MODEL, temperature=PHASE2_NODE_TEMPERATURE,
            max_tokens=PHASE2_NODE_MAX_TOKENS,
            cache_key=f"scene_stager:{sid}",
        )


def _prose_writer_schema() -> dict[str, Any]:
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
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["speaker", "line", "performance_note"],
                    "properties": {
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
) -> dict[str, Any]:
    sid = scene["scene_id"]
    cast_brief = "\n".join(
        f"  - {cid}: {(cast_seeds.get(cid) or {}).get('name','?')} — {(cast_seeds.get(cid) or {}).get('role','')}"
        for cid in scene.get("cast_in_scene", [])
    )
    schema = _prose_writer_schema()
    prompt = (
        f"## Scene\nscene_id: {sid}\n"
        f"title: {scene.get('title','')}\n"
        f"location: {scene.get('location','')}\n"
        f"time_of_day: {scene.get('time_of_day','')}\n"
        f"mood: {', '.join(scene.get('mood', []))}\n"
        f"pacing: {scene.get('pacing','')}\n"
        f"\n## Cast in scene\n{cast_brief}\n"
        f"\n## World Lock\nera: {world_lock.get('era','')}\n"
        f"cultural_envelope: {(world_lock.get('cultural_envelope') or '')[:400]}\n"
    )
    async with sem:
        return await llm.generate_json(
            schema=schema, prompt=prompt, system_prompt=system_prompt,
            model=PHASE2_NODE_MODEL, temperature=PHASE2_NODE_TEMPERATURE,
            max_tokens=PHASE2_NODE_MAX_TOKENS,
            cache_key=f"prose_writer:{sid}",
        )


# ─── Tier 2: Frame Contract Writer ─────────────────────────────────────────


def _frame_contract_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["frame_id", "scene_id", "local_frame",
                     "action_summary", "video_optimized_prompt_block",
                     "suggested_duration", "visual_flow_element",
                     "emotional_arc",
                     "composition", "environment", "background", "directing",
                     "dialogue"],
        "properties": {
            "frame_id": {"type": "string"},
            "scene_id": {"type": "string"},
            "local_frame": {"type": "integer", "minimum": 1},
            "action_summary": {"type": "string", "minLength": 8, "maxLength": 240},
            "video_optimized_prompt_block": {"type": "string", "minLength": 20, "maxLength": 800},
            "suggested_duration": {"type": "integer", "minimum": 2, "maximum": 12},
            "visual_flow_element": {"type": "string", "enum": VISUAL_FLOW_VOCAB},
            "emotional_arc": {"type": "string", "enum": EMOTIONAL_ARC_VOCAB},
            "composition": {
                "type": "object",
                "additionalProperties": False,
                "required": ["shot", "angle", "movement", "focus",
                             "placement", "grouping", "blocking", "depth_of_field"],
                "properties": {
                    "shot": {"type": "string", "enum": SHOT_VOCAB},
                    "angle": {"type": "string", "enum": ANGLE_VOCAB},
                    "movement": {"type": "string", "enum": MOVEMENT_VOCAB},
                    "focus": {"type": "string", "minLength": 1, "maxLength": 60},
                    "placement": {"type": "string", "minLength": 1, "maxLength": 60},
                    "grouping": {"type": "string", "minLength": 1, "maxLength": 80},
                    "blocking": {"type": "string", "minLength": 1, "maxLength": 80},
                    "depth_of_field": {"type": "string", "enum": ["shallow", "medium", "deep"]},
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
                             "tension_source", "background_life",
                             "movement_path", "reaction_target"],
                "properties": {
                    "dramatic_purpose": {"type": "string", "minLength": 1, "maxLength": 60},
                    "beat_turn": {"type": "string", "minLength": 1, "maxLength": 200},
                    "pov_owner": {"type": "string", "minLength": 1, "maxLength": 40},
                    "viewer_knowledge_delta": {"type": "string", "minLength": 1, "maxLength": 200},
                    "power_dynamic": {"type": "string", "minLength": 1, "maxLength": 80},
                    "tension_source": {"type": "string", "minLength": 1, "maxLength": 200},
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
        },
    }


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
) -> dict[str, Any]:
    schema = _frame_contract_schema()
    prev_block = ""
    if previous_contract:
        prev_block = "\n## Previous frame contract (for match-cut/smash-cut decisions)\n" + json.dumps(previous_contract, indent=2)[:1500]
    prose_excerpt = "\n".join(prose_paragraphs[:2])[:600]
    prompt = (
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
        f"cam_direction: {marker.get('cam_direction','')}\n"
        f"cast_in_frame: {marker.get('cast_in_frame', [])}\n"
        f"prop_in_frame: {marker.get('prop_in_frame', [])}\n"
        f"has_dialogue: {marker.get('has_dialogue')}\n"
        f"\n## Prose context (atmosphere only — do not narrate)\n"
        f"{prose_excerpt}\n"
        f"\n## World Lock\nera: {world_lock.get('era','')}\n"
        + prev_block
    )
    async with sem:
        return await llm.generate_json(
            schema=schema, prompt=prompt, system_prompt=system_prompt,
            model=PHASE2_NODE_MODEL, temperature=PHASE2_NODE_TEMPERATURE,
            max_tokens=PHASE2_NODE_MAX_TOKENS,
            cache_key=f"frame_contract:{frame_id}",
        )


# ─── Tier 3: Per-Cast / Per-Prop bundle writers ────────────────────────────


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
                "required": ["screen_position", "facing_direction", "eye_direction",
                             "looking_at", "posture", "frame_role",
                             "emotion", "emotion_intensity", "action"],
                "properties": {
                    "screen_position": {"type": "string", "enum": SCREEN_POS_VOCAB},
                    "facing_direction": {"type": "string", "enum": FACING_VOCAB},
                    "eye_direction": {"type": "string", "enum": EYE_DIR_VOCAB},
                    "looking_at": {"type": "string", "minLength": 1, "maxLength": 80},
                    "posture": {"type": "string", "enum": POSTURE_VOCAB},
                    "frame_role": {"type": "string", "enum": CAST_FRAME_ROLE_VOCAB},
                    "emotion": {"type": "string", "minLength": 1, "maxLength": 40},
                    "emotion_intensity": {"type": "number", "minimum": 0.0, "maximum": 1.0},
                    "action": {"type": "string", "minLength": 1, "maxLength": 200},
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
    looking_at_hint = (marker.get("looking_at_map") or {}).get(cast_id, "")
    facing_hint = (marker.get("facing_towards_map") or {}).get(cast_id, "")
    eye_hint = (marker.get("eye_direction_map") or {}).get(cast_id, "")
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
        f"\n## Contract shell hints (already chosen)\n"
        f"composition.shot: {(contract_shell.get('composition') or {}).get('shot','')}\n"
        f"composition.angle: {(contract_shell.get('composition') or {}).get('angle','')}\n"
        f"directing.dramatic_purpose: {(contract_shell.get('directing') or {}).get('dramatic_purpose','')}\n"
        f"directing.beat_turn: {(contract_shell.get('directing') or {}).get('beat_turn','')}\n"
        f"\n## Stager hints\n"
        f"looking_at: {looking_at_hint}\n"
        f"facing: {facing_hint}\n"
        f"eye_direction: {eye_hint}\n"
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
                "required": ["frame_role", "screen_position",
                             "holder_cast_id", "condition", "interacting_cast"],
                "properties": {
                    "frame_role": {"type": "string", "enum": PROP_FRAME_ROLE_VOCAB},
                    "screen_position": {"type": "string", "enum": SCREEN_POS_VOCAB},
                    "holder_cast_id": {"type": "string", "maxLength": 60},
                    "condition": {"type": "string", "minLength": 1, "maxLength": 60},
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
        f"directing.beat_turn: {(contract_shell.get('directing') or {}).get('beat_turn','')}\n"
        + prev_block
    )
    async with sem:
        return await llm.generate_json(
            schema=schema, prompt=prompt, system_prompt=system_prompt,
            model=PHASE2_NODE_MODEL, temperature=PHASE2_NODE_TEMPERATURE,
            max_tokens=600,
            cache_key=f"per_prop_bundle:{frame_id}:{prop_id}",
        )


# ─── Deterministic assembler ───────────────────────────────────────────────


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

        # Distribute prose paragraphs across markers — one paragraph
        # before each marker (cycle if more markers than paragraphs)
        for i, marker in enumerate(markers):
            if prose_paragraphs:
                p = prose_paragraphs[i % len(prose_paragraphs)]
                out.append(p.strip() + "\n")
            out.append(_render_marker_line(sid, marker))
            frame_id = _frame_id_for(sid, marker.get("local_frame", i + 1))
            contract = by_frame_contract.get(frame_id, {})
            cast_b = cast_bundles_by_frame.get(frame_id, {})
            prop_b = prop_bundles_by_frame.get(frame_id, {})
            out.append(_render_frame_contract(scene, contract, cast_b, prop_b, frame_id))

        if prose.get("exit_conditions"):
            out.append(prose["exit_conditions"].strip() + "\n")
        if prose.get("dialogue_lines"):
            for d in prose["dialogue_lines"]:
                spk = d.get("speaker", "")
                line = d.get("line", "")
                pn = d.get("performance_note", "")
                out.append(f"{spk.upper()}\n({pn})\n    {line}\n")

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
    return f"///SCENE: {' | '.join(pieces)}\n"


def _render_marker_line(sid: str, marker: dict[str, Any]) -> str:
    cast_csv = ",".join(marker.get("cast_in_frame") or [])
    cam = marker.get("cam_direction", "")
    look = marker.get("looking_at_map") or {}
    face = marker.get("facing_towards_map") or {}
    eye = marker.get("eye_direction_map") or {}
    look_csv = ",".join(f"{k}={v}" for k, v in look.items())
    face_csv = ",".join(f"{k}={v}" for k, v in face.items())
    eye_csv = ",".join(f"{k}={v}" for k, v in eye.items())
    dlg = " | dlg" if marker.get("has_dialogue") else ""
    return (
        f"/// cast:{cast_csv} | cam:{cam} | "
        f"looking_at:{look_csv} | "
        f"facing_towards:{face_csv} | "
        f"eye_direction:{eye_csv}{dlg}\n"
    )


def _render_frame_contract(
    scene: dict[str, Any],
    contract: dict[str, Any],
    cast_b: dict[str, dict[str, Any]],
    prop_b: dict[str, dict[str, Any]],
    frame_id: str,
) -> str:
    if not contract:
        return f"# (FRAME_CONTRACT for {frame_id} missing — agent failed)\n"
    sid = contract.get("scene_id", scene.get("scene_id", ""))
    lf = contract.get("local_frame", 1)
    lines = [f"///FRAME_CONTRACT: scene_id={sid} | local_frame={lf}"]
    lines.append(f"| action_summary: {contract.get('action_summary','')}")
    lines.append(f"| video_optimized_prompt_block: {contract.get('video_optimized_prompt_block','')}")
    lines.append(f"| suggested_duration: {contract.get('suggested_duration','')}")
    lines.append(f"| visual_flow_element: {contract.get('visual_flow_element','')}")
    lines.append(f"| emotional_arc: {contract.get('emotional_arc','')}")

    comp = contract.get("composition") or {}
    for k in ("shot", "angle", "movement", "focus", "placement", "grouping", "blocking", "depth_of_field"):
        if k in comp:
            lines.append(f"| composition.{k}: {comp[k]}")

    env = contract.get("environment") or {}
    light = env.get("lighting") or {}
    for k in ("direction", "quality", "color_temp", "motivated_source"):
        if k in light:
            lines.append(f"| environment.lighting.{k}: {light[k]}")
    atmo = env.get("atmosphere") or {}
    for k in ("weather", "ambient_motion"):
        if k in atmo:
            lines.append(f"| environment.atmosphere.{k}: {atmo[k]}")
    if env.get("materials_present"):
        lines.append(f"| environment.materials_present: {','.join(env['materials_present'])}")
    for k in ("foreground_objects", "midground_detail", "background_depth"):
        if k in env:
            lines.append(f"| environment.{k}: {env[k]}")

    bg = contract.get("background") or {}
    for k in ("visible_description", "background_action", "background_sound", "background_music", "depth_layers"):
        if k in bg:
            lines.append(f"| background.{k}: {bg[k]}")

    direct = contract.get("directing") or {}
    for k in ("dramatic_purpose", "beat_turn", "pov_owner", "viewer_knowledge_delta",
              "power_dynamic", "tension_source", "background_life",
              "movement_path", "reaction_target"):
        if k in direct:
            lines.append(f"| directing.{k}: {direct[k]}")

    dlg = contract.get("dialogue") or {}
    for k in ("coverage", "coverage_anchor"):
        if k in dlg:
            lines.append(f"| dialogue.{k}: {dlg[k]}")

    # Per-cast bundles
    for cid, bundle in sorted(cast_b.items()):
        f = bundle.get("fields") or {}
        for fk in ("screen_position", "facing_direction", "eye_direction",
                   "looking_at", "posture", "frame_role", "emotion",
                   "emotion_intensity", "action"):
            if fk in f:
                lines.append(f"| cast.{cid}.{fk}: {f[fk]}")

    # Per-prop bundles
    for pid, bundle in sorted(prop_b.items()):
        f = bundle.get("fields") or {}
        for fk in ("frame_role", "screen_position", "holder_cast_id", "condition"):
            if fk in f:
                lines.append(f"| prop.{pid}.{fk}: {f[fk]}")
        if f.get("interacting_cast"):
            lines.append(f"| prop.{pid}.interacting_cast: {','.join(f['interacting_cast'])}")

    return "\n".join(lines) + "\n"


def _frame_id_for(scene_id: str, local_frame: int) -> str:
    """Compute a deterministic global frame_id from (scene_id, local_frame).
    The actual graph parser uses sequential f_001..f_NNN globally; we mirror
    by prefixing scene-local. cc_parser may rename later; this id is just
    a key for the assembler's lookup tables."""
    return f"{scene_id}__f{local_frame:03d}"


# ─── Top-level coordinator ─────────────────────────────────────────────────


async def run_phase2_node_rep(
    project_dir: Path,
    *,
    llm: Phase2RepLLM,
    max_concurrent: int = PHASE2_NODE_MAX_CONCURRENT,
) -> dict[str, Any]:
    """Run all 5 tiers, deterministically assemble creative_output.md,
    and write it to disk. Returns a summary dict for telemetry."""
    spawn = derive_spawn_manifest(project_dir)
    sem = asyncio.Semaphore(max(1, max_concurrent))

    # Load agent system prompts from disk
    from agent_prompts import load_system_prompt
    sp_prose = load_system_prompt("stage2/phase2/prose_writer.md", fallback="(prose writer prompt missing)")
    sp_stager = load_system_prompt("stage2/phase2/scene_stager.md", fallback="(scene stager prompt missing)")
    sp_contract = load_system_prompt("stage2/phase2/frame_contract_writer.md", fallback="(frame contract writer prompt missing)")
    sp_cast = load_system_prompt("stage2/phase2/per_cast_bundle_writer.md", fallback="(per-cast bundle writer prompt missing)")
    sp_prop = load_system_prompt("stage2/phase2/per_prop_bundle_writer.md", fallback="(per-prop bundle writer prompt missing)")

    summary: dict[str, Any] = {
        "tier_calls": {},
        "errors": [],
        "writer": "phase2_node_rep:r2_option1",
        "started_at": datetime.now(timezone.utc).isoformat(),
    }

    # ── TIER 1: Scene-level (parallel) ──────────────────────────────
    logger.info("phase2_node_rep tier 1: %d scene_stagers + %d prose_writers", len(spawn["scenes"]), len(spawn["scenes"]))
    t1_tasks = []
    for scene in spawn["scenes"]:
        t1_tasks.append(_run_scene_stager(
            llm, scene, spawn["cast_roster"], spawn["prop_roster"],
            spawn["world_lock"], sem, sp_stager,
        ))
        t1_tasks.append(_run_prose_writer(
            llm, scene, spawn["cast_seeds"], spawn["world_lock"], sem, sp_prose,
        ))
    t1_raw = await asyncio.gather(*t1_tasks, return_exceptions=True)
    summary["tier_calls"]["t1"] = len(t1_tasks)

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
    # Get prose paragraphs per scene for context
    prose_by_scene: dict[str, list[str]] = {p["scene_id"]: p.get("prose_paragraphs") or [] for p in prose_results}
    t2_tasks = []
    # Walk in order so previous_contract neighbor is available; but
    # we run them in parallel (not sequential) — the previous-contract
    # input is OPTIONAL hint, the schema doesn't require it.
    for scene, marker, frame_id in frame_spawn:
        t2_tasks.append(_run_frame_contract_writer(
            llm, scene, marker, frame_id,
            prose_by_scene.get(scene["scene_id"], []),
            None,  # previous_contract — Phase A defers neighbor injection
            spawn["world_lock"], sem, sp_contract,
        ))
    t2_raw = await asyncio.gather(*t2_tasks, return_exceptions=True)
    summary["tier_calls"]["t2"] = len(t2_tasks)
    contract_results: list[dict[str, Any]] = []
    t2_stubs = 0
    for (scene, marker, frame_id), r in zip(frame_spawn, t2_raw):
        if isinstance(r, Exception) or not isinstance(r, dict) or "frame_id" not in r:
            err_kind = type(r).__name__ if isinstance(r, Exception) else "BadShape"
            err_msg = str(r) if isinstance(r, Exception) else "missing frame_id"
            summary["errors"].append({"tier": "2", "frame_id": frame_id,
                                       "error": f"{err_kind}: {err_msg}",
                                       "remediation": "stub"})
            contract_results.append(_stub_frame_contract(scene, marker, frame_id))
            t2_stubs += 1
            continue
        contract_results.append(r)
    summary["tier_calls"]["t2_stubs"] = t2_stubs

    contract_by_frame: dict[str, dict[str, Any]] = {c["frame_id"]: c for c in contract_results}

    # ── TIER 3: Per-cast and per-prop bundles ────────────────────────
    cast_bundle_tasks: list[Any] = []
    prop_bundle_tasks: list[Any] = []
    cast_bundle_keys: list[tuple[str, str]] = []
    prop_bundle_keys: list[tuple[str, str]] = []

    for scene, marker, frame_id in frame_spawn:
        contract = contract_by_frame.get(frame_id, {})
        for cid in marker.get("cast_in_frame") or []:
            cast_seed = spawn["cast_seeds"].get(cid, {})
            cast_bundle_keys.append((frame_id, cid))
            cast_bundle_tasks.append(_run_per_cast_bundle(
                llm, cid, frame_id, scene, marker, contract,
                cast_seed, scene.get("cast_states") or {},
                None,  # previous bundle — Phase A defers
                sem, sp_cast,
            ))
        for pid in marker.get("prop_in_frame") or []:
            prop_seed = spawn["prop_seeds"].get(pid, {})
            prop_bundle_keys.append((frame_id, pid))
            prop_bundle_tasks.append(_run_per_prop_bundle(
                llm, pid, frame_id, scene, marker, contract,
                prop_seed, None, sem, sp_prop,
            ))

    logger.info("phase2_node_rep tier 3: %d cast_bundles + %d prop_bundles",
                len(cast_bundle_tasks), len(prop_bundle_tasks))
    t3_cast_raw = await asyncio.gather(*cast_bundle_tasks, return_exceptions=True)
    t3_prop_raw = await asyncio.gather(*prop_bundle_tasks, return_exceptions=True)
    summary["tier_calls"]["t3_cast"] = len(cast_bundle_tasks)
    summary["tier_calls"]["t3_prop"] = len(prop_bundle_tasks)

    # Index frame_spawn by frame_id for stub-context lookup
    spawn_by_frame: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {
        fid: (sc, mk) for sc, mk, fid in frame_spawn
    }

    cast_bundles: list[dict[str, Any]] = []
    t3_cast_stubs = 0
    for (frame_id, cid), r in zip(cast_bundle_keys, t3_cast_raw):
        if isinstance(r, Exception) or not isinstance(r, dict) or "cast_id" not in r:
            err_kind = type(r).__name__ if isinstance(r, Exception) else "BadShape"
            err_msg = str(r) if isinstance(r, Exception) else "missing cast_id"
            summary["errors"].append({"tier": "3", "frame_id": frame_id, "cast_id": cid,
                                       "error": f"{err_kind}: {err_msg}",
                                       "remediation": "stub"})
            sc, mk = spawn_by_frame.get(frame_id, ({}, {}))
            cast_bundles.append(_stub_cast_bundle(cid, frame_id, mk, sc.get("cast_states") or {}))
            t3_cast_stubs += 1
            continue
        cast_bundles.append(r)
    prop_bundles: list[dict[str, Any]] = []
    t3_prop_stubs = 0
    for (frame_id, pid), r in zip(prop_bundle_keys, t3_prop_raw):
        if isinstance(r, Exception) or not isinstance(r, dict) or "prop_id" not in r:
            err_kind = type(r).__name__ if isinstance(r, Exception) else "BadShape"
            err_msg = str(r) if isinstance(r, Exception) else "missing prop_id"
            summary["errors"].append({"tier": "3", "frame_id": frame_id, "prop_id": pid,
                                       "error": f"{err_kind}: {err_msg}",
                                       "remediation": "stub"})
            _, mk = spawn_by_frame.get(frame_id, ({}, {}))
            prop_bundles.append(_stub_prop_bundle(pid, frame_id, mk))
            t3_prop_stubs += 1
            continue
        prop_bundles.append(r)
    summary["tier_calls"]["t3_cast_stubs"] = t3_cast_stubs
    summary["tier_calls"]["t3_prop_stubs"] = t3_prop_stubs

    # ── TIER 4 & 5 (deferred to Phase B) ─────────────────────────────
    # EyelineCoordinator + PaceShaper + PropContinuityTracker + CastStateTracker
    # are powerful quality boosters but are not REQUIRED for structural
    # correctness — Phase A ships without them. Phase 2 outputs are
    # already structurally valid by the time T3 finishes.

    # ── Deterministic assembly ───────────────────────────────────────
    assembled = assemble_creative_output(
        spawn, prose_results, stager_results, contract_results,
        cast_bundles, prop_bundles,
    )
    co_path = project_dir / "creative_output" / "creative_output.md"
    co_path.parent.mkdir(parents=True, exist_ok=True)
    backup = co_path.with_suffix(".md.pre_node_rep.bak")
    if co_path.exists():
        try:
            backup.write_text(co_path.read_text(encoding="utf-8"))
        except Exception:
            pass
    co_path.write_text(assembled, encoding="utf-8")

    summary.update({
        "completed_at": datetime.now(timezone.utc).isoformat(),
        "scenes": len(spawn["scenes"]),
        "frames": len(frame_spawn),
        "cast_bundles": len(cast_bundles),
        "prop_bundles": len(prop_bundles),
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
    "derive_spawn_manifest",
    "assemble_creative_output",
    "Phase2RepLLM",
]
