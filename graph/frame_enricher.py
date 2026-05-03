"""
Frame Enricher — Parallel per-frame enrichment via Grok reasoning
=================================================================

Step 3b of the CC-First pipeline. Receives the base NarrativeGraph
(already seeded by cc_parser.py) and dispatches parallel frame-enricher
API calls to fill in:

  - CastFrameState: screen_position, looking_at, emotion, posture, ...
  - FrameComposition: shot, angle, movement, focus
  - FrameEnvironment: lighting, atmosphere, materials
  - FrameBackground: background_action, depth_layers
  - FrameDirecting: dramatic_purpose, beat_turn, pov_owner, ...
  - FrameNode: action_summary, emotional_arc, visual_flow_element

Usage:
    python3 graph/frame_enricher.py --project-dir ./projects/test
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
import time
from functools import lru_cache
from pathlib import Path
from typing import Optional

from llm.xai_client import XAIClient, build_prompt_cache_key

from .schema import (
    CastFrameState,
    CinematicTag,
    EmotionalArc,
    FrameAtmosphere,
    FrameBackground,
    FrameComposition,
    FrameDirecting,
    FrameEnvironment,
    FrameLighting,
    NarrativeGraph,
    Provenance,
)
from .store import GraphStore

logger = logging.getLogger(__name__)

# ─── Constants ───────────────────────────────────────────────────────────────

FRAME_ENRICHER_MODEL = "grok-4-1-fast-reasoning"
FRAME_ENRICHER_TEMPERATURE = 0.3
FRAME_ENRICHER_MAX_TOKENS = 1500


_DEFAULT_CINEMATIC_TAGS: dict[str, CinematicTag] = {
    "D": CinematicTag(
        tag="D01.det",
        full_tag="D01.det",
        family="D",
        definition="Deterministic dialogue coverage with readable speaker/listener geography.",
        editorial_function="Dialogue or reaction coverage.",
        ai_prompt_language="Dialogue-focused cinematic coverage with clear eyelines, readable expression, and stable speaker/listener blocking.",
        lens_guidance="Natural portrait lens, medium to close framing.",
        dof_guidance="Moderate shallow depth of field while keeping the active speaker readable.",
    ),
    "E": CinematicTag(
        tag="E01.det",
        full_tag="E01.det",
        family="E",
        definition="Deterministic environmental or establishing coverage.",
        editorial_function="Location, transition, or environmental story context.",
        ai_prompt_language="Environmental establishing composition that clearly presents the location, lighting, and spatial context before character detail.",
        lens_guidance="Wider cinematic lens with stable perspective.",
        dof_guidance="Deep enough depth of field to keep key location features readable.",
    ),
    "R": CinematicTag(
        tag="R01.det",
        full_tag="R01.det",
        family="R",
        definition="Deterministic reaction coverage anchored on a character response.",
        editorial_function="Emotional reaction or internal beat.",
        ai_prompt_language="Reaction-focused cinematic frame emphasizing facial expression, posture change, and emotional consequence.",
        lens_guidance="Portrait lens with restrained camera distance.",
        dof_guidance="Shallow depth of field focused on the reacting subject.",
    ),
    "A": CinematicTag(
        tag="A01.det",
        full_tag="A01.det",
        family="A",
        definition="Deterministic action coverage for visible movement or physical task.",
        editorial_function="Action, blocking change, or tactile activity.",
        ai_prompt_language="Action-oriented cinematic frame that makes the physical movement, body direction, and prop interaction legible.",
        lens_guidance="Medium lens with enough room for motion.",
        dof_guidance="Balanced depth of field to preserve action readability.",
    ),
    "C": CinematicTag(
        tag="C01.det",
        full_tag="C01.det",
        family="C",
        definition="Deterministic continuity coverage for a standard story beat.",
        editorial_function="General continuity, connective coverage, or neutral story progression.",
        ai_prompt_language="Continuity-focused cinematic frame with clear subject placement, stable geography, and readable dramatic intent.",
        lens_guidance="Natural cinematic lens matching the scene continuity.",
        dof_guidance="Balanced depth of field.",
    ),
}


def _has_visible_cast_for_frame(graph: NarrativeGraph, frame_id: str) -> bool:
    for state in graph.cast_frame_states.values():
        if getattr(state, "frame_id", "") != frame_id:
            continue
        role = getattr(getattr(state, "frame_role", None), "value", getattr(state, "frame_role", ""))
        if str(role or "").lower() != "referenced":
            return True
    frame = graph.frames.get(frame_id)
    return bool(getattr(frame, "cast_ids", []) or getattr(frame, "cast_states", []))


def _select_default_cinematic_family(graph: NarrativeGraph, frame_id: str) -> str:
    frame = graph.frames.get(frame_id)
    if frame is None:
        return "C"
    if getattr(frame, "is_dialogue", False) or getattr(frame, "dialogue_ids", None):
        return "D"

    flow = str(getattr(frame, "visual_flow_element", "") or "").strip().lower()
    if flow in {"establishment", "transition", "location", "weight"}:
        return "E"
    if flow in {"reaction", "aftermath", "beat_turn"}:
        return "R"

    action_text = " ".join(
        str(value or "")
        for value in (
            getattr(frame, "action_summary", ""),
            getattr(frame, "narrative_beat", ""),
            getattr(frame, "source_text", ""),
            getattr(getattr(frame, "composition", None), "movement", ""),
        )
    ).lower()
    if any(token in action_text for token in ("run", "rush", "cross", "grab", "strike", "fall", "turn", "push", "pull", "reach")):
        return "A"
    if not _has_visible_cast_for_frame(graph, frame_id):
        return "E"
    return "C"


def assign_deterministic_cinematic_tags(
    graph: NarrativeGraph,
    *,
    force: bool = False,
) -> int:
    """Fill missing cinematic tags without calling a model.

    The retired cinematic tagger was a second LLM pass after frame enrichment. The
    pipeline now keeps that contract deterministic: prompts still receive a
    non-empty cinematic tag, but the tag is derived from graph state instead of
    a separate agent process.
    """
    assigned = 0
    for frame_id in graph.frame_order or sorted(graph.frames):
        frame = graph.frames.get(frame_id)
        if frame is None:
            continue
        existing_tag = str(getattr(getattr(frame, "cinematic_tag", None), "tag", "") or "").strip()
        if existing_tag and not force:
            continue
        family = _select_default_cinematic_family(graph, frame_id)
        frame.cinematic_tag = _DEFAULT_CINEMATIC_TAGS.get(family, _DEFAULT_CINEMATIC_TAGS["C"]).model_copy(deep=True)
        assigned += 1
    return assigned


def apply_position_block_tokens(graph: NarrativeGraph, frame_id: str) -> None:
    """Generate deterministic position block tokens for a frame's entity states."""
    frame = graph.frames.get(frame_id)
    if frame is None:
        return
    try:
        from .position_blocks import CastPositionBlock, LocationPositionBlock, PropPositionBlock
        from .schema import LocationFrameState
    except Exception as exc:  # pragma: no cover - defensive import guard
        logger.debug("Position block generation unavailable for %s: %s", frame_id, exc)
        return

    for state_key, cast_state in list(graph.cast_frame_states.items()):
        if getattr(cast_state, "frame_id", "") != frame_id:
            continue
        cast_node = graph.cast.get(getattr(cast_state, "cast_id", ""))
        if cast_node is None:
            continue
        cast_state.position_block_token = CastPositionBlock.build_token(cast_node, cast_state)

    for state_key, prop_state in list(graph.prop_frame_states.items()):
        if getattr(prop_state, "frame_id", "") != frame_id:
            continue
        prop_node = graph.props.get(getattr(prop_state, "prop_id", ""))
        if prop_node is None:
            continue
        prop_state.position_block_token = PropPositionBlock.build_token(prop_node, prop_state)

    location_id = getattr(frame, "location_id", None)
    if location_id and location_id in graph.locations:
        key = f"{location_id}@{frame_id}"
        location_state = graph.location_frame_states.get(key)
        if location_state is None:
            location_state = LocationFrameState(location_id=location_id, frame_id=frame_id)
            graph.location_frame_states[key] = location_state
        camera_facing = getattr(getattr(frame, "background", None), "camera_facing", None)
        location_state.position_block_token = LocationPositionBlock.build_token(
            graph.locations[location_id],
            location_state,
            camera_facing,
        )


def _coerce_text_scalar(value: object) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, str):
        cleaned = value.strip()
        return cleaned or None
    if isinstance(value, (list, tuple, set)):
        parts: list[str] = []
        for item in value:
            normalized = _coerce_text_scalar(item)
            if normalized:
                parts.append(normalized)
        if not parts:
            return None
        return ", ".join(dict.fromkeys(parts))
    if isinstance(value, (int, float, bool)):
        return str(value)
    return None


def _coerce_enum_token(value: object) -> Optional[str]:
    if isinstance(value, (list, tuple, set)):
        for item in value:
            normalized = _coerce_enum_token(item)
            if normalized:
                return normalized
        return None
    return _coerce_text_scalar(value)


def _coerce_float_scalar(value: object) -> Optional[float]:
    if value is None:
        return None
    if isinstance(value, (list, tuple, set)):
        for item in value:
            normalized = _coerce_float_scalar(item)
            if normalized is not None:
                return normalized
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            return None
    return None

# ─── System Prompt ───────────────────────────────────────────────────────────

FRAME_ENRICHER_SYSTEM_PROMPT = """You are a cinematic enrichment worker for a screenplay-to-visual pipeline.

You receive a single frame's context and must fill out a structured enrichment form. Your output
drives image generation, video direction, and continuity tracking. Be precise and visual — every
field must be directly useful to an image/video generation model.

## YOUR TASK

Fill the structured enrichment form for the given frame. Return ONLY valid JSON — no markdown,
no explanation, no commentary outside the JSON object.

## HARD REQUIREMENTS (non-negotiable)

The downstream validator rejects any frame missing these fields, which rolls the whole pipeline
back. Every output MUST contain non-empty string values for:

  - action_summary              (verb-first, e.g. "Watanabe hunches over oscilloscope")
  - video_optimized_prompt_block (one dense cinematic sentence, <=500 chars)
  - emotional_arc               (rising | falling | static | peak | release)
  - visual_flow_element         (motion | dialogue | reaction | action | weight | establishment)
  - composition.shot            (e.g. "medium_shot", "close_up", "wide")
  - composition.angle           (e.g. "eye_level", "low", "high")
  - composition.movement        (e.g. "static", "push", "pull", "tracking")
  - environment.lighting.direction (front | side_left | side_right | back | overhead | under | ambient)
  - environment.lighting.quality   (hard | soft | harsh | diffused | golden | flat | dappled | silhouette)
  - background.camera_facing    (copy the input `camera_facing` when present; otherwise infer from scene cardinal view / frame action)
  - directing.dramatic_purpose  (reveal | reaction | intimidation | intimacy | concealment | introduction | transition)
  - directing.beat_turn         (one sentence summarising what changes by frame end)
  - directing.pov_owner         (cast_id of the perspective owner, or "audience")
  - directing.camera_motivation (why this framing/movement serves the beat)

For each entry in cast_states, you MUST also provide: screen_position, looking_at,
facing_direction, eye_direction, emotion, posture. Never emit null for any of the fields listed above. If you
lack source evidence, pick the single most plausible cinematic default rather than leaving a
field blank — the validator cannot tell null apart from "the model refused to enrich".

## CAST STATE ENRICHMENT — per-character blocking

Four-field blocking model:
- `screen_position` = where in the 16:9 frame the cast/item is placed.
- `facing_direction` = which way the body/torso points.
- `looking_at` = what the character is attending to semantically.
- `eye_direction` = where the eyes render relative to the face/facing direction.

Input you rely on for this section:

- `camera_facing` — the CC-authored frame marker camera direction. Preserve it
  in `background.camera_facing` unless the source text clearly contradicts it.
- `previous_frame` and `next_frame` — compact context for continuity and setup.
  Use previous_frame to avoid unexplained jumps; use next_frame to anticipate
  motivated turns, reactions, exits, and transitions.
- `scene_frames` — every frame in this scene, in order, with `is_current`
  marking the one you are enriching. The other frames are context only: use
  them to understand pacing, setup/payoff, reveals, and contrast, but output
  enrichment ONLY for the current frame_id.
- `dialogue_context` — speaker, performance direction, and ENV tags. Use these
  to choose emotion, posture, shot scale, and camera motivation.
- `staging_anchor.scene_progress` — float 0.0..1.0. 0.0 means this is the
  scene's opening frame; 1.0 means the scene's closing frame.
- `staging_anchor.current_beat` — the beat the frame is AT / closest behind
  (e.g. "start", "mid", "end").
- `staging_anchor.next_beat` — the beat the frame is HEADING TOWARD. For a
  frame exactly at a beat this equals `current_beat`.
- `staging_anchor.by_cast[cast_id].now` — the quadruplet (screen_position,
  looking_at, facing_direction, eye_direction) that the named character holds at
  `current_beat`.
- `staging_anchor.by_cast[cast_id].heading_to` — the quadruplet the named
  character holds at `next_beat`.
- `coordination_context` — optional REP neighbor decisions from the prior
  coordination round. When present, treat it as a consistency signal from
  adjacent frames, not a replacement for source text or staging anchors.

These are GUARDRAILS, not exact targets. The outliner declared start / mid /
end as positional totality for each character across the whole scene — your
job is to author a fluid, coherent position for each character on THIS
frame that sits somewhere in the cone between `now` and `heading_to`, paced
by `scene_progress` and informed by the frame's action.

### Template — apply this per character, every frame

For each entry in `cast_in_frame` (key the lookup by `cast_id`):

1. Look up `staging_anchor.by_cast[cast_id]`. If missing (character not in
   the authored plan for this scene), derive a sensible position from the
   frame's action_summary and the previous_frame_state — and keep it
   locally consistent with other characters' positions.
2. Let `A = by_cast[cast_id].now`, `B = by_cast[cast_id].heading_to`.
3. Pick `screen_position` (MANDATORY, one of: frame_left | frame_left_third
   | frame_center | frame_right_third | frame_right):
   - If `scene_progress` is near 0 OR `A == B` → emit `A.screen_position`.
   - If `scene_progress` is near 1 → emit `B.screen_position`.
   - In between:
     * If the frame's action_summary describes motivated movement for this
       character (crosses, walks, approaches, retreats, steps, turns,
       moves…) → place them at a believable intermediate point of that
       motion (e.g. `frame_left → frame_left_third → frame_center`).
       Include "screen_position" in that cast_state's `delta_fields`.
     * Otherwise → stay on `A.screen_position`. Do NOT jump to B without
       motivation. The smoothing pass WILL overwrite you if you teleport.
4. Pick `looking_at` (MANDATORY): same cone rule applied to
   `A.looking_at` ↔ `B.looking_at`. Honor dialogue / reaction / interaction
   in the frame's action over the anchor (if a character is speaking, they
   usually look at who they're addressing, which may differ from the
   scene-wide default).
5. Pick `facing_direction` (MANDATORY, one of: toward_camera | away |
   profile_left | profile_right | three_quarter_left | three_quarter_right):
   same cone rule applied to `A.facing_direction` ↔ `B.facing_direction`.
   This is BODY/TORSO orientation — independent of gaze target. A character
   can face toward_camera while their head turns to look at someone at
   frame_left (classic reaction shot). Only hard contradiction: `away`
   (back to camera) with `looking_at=camera`. Body turns are slower than
   eye movements — prefer holding the previous frame's facing_direction
   unless the action motivates a body turn (crosses, turns, pivots).
6. Pick `eye_direction` (MANDATORY, one of: forward | glancing_left |
   glancing_right | downward | upward | closed):
   This bridges facing_direction and looking_at for the image model.
   `forward` = eyes align with facing_direction. `glancing_left` = eyes
   track left of body orientation. Derive from the spatial relationship
   between facing_direction and the looking_at target:
   - If looking_at target is to the LEFT of facing_direction → glancing_left
   - If looking_at target is to the RIGHT of facing_direction → glancing_right
   - If looking_at target aligns with facing_direction → forward
   - If looking_at = "distance" or character is lost in thought → forward or upward
   - If looking_at a prop below eye level → downward
   Eye direction can change every frame without motivation (eyes are fast).
   Same cone rule applied to `A.eye_direction` ↔ `B.eye_direction` but with
   loose enforcement — deviate freely when dialogue or action motivates a
   gaze shift.

### Hard rule — frame-to-frame locality

`screen_position` can move at most ONE step on this ladder between
consecutive frames of the same scene:

  frame_left  -  frame_left_third  -  frame_center  -  frame_right_third  -  frame_right

If this frame's position differs from the previous frame's by more than one
step, the character MUST be flagged with a motivated-movement action
(`crosses`, `walks`, `runs`, etc.) and `"screen_position"` in
`delta_fields`. The smoothing pass corrects violators.

- `emotion`: Single compound term (e.g. restrained_anger, quiet_determination, bitter_amusement).
  Match to the emotional content of the source_text.

- `emotion_intensity`: Float 0.0–1.0. Low = subtle, High = breaking point.

- `posture`: standing | sitting | crouching | kneeling | lying | walking | running | leaning | hunched | falling | striking | lunging

- `eye_direction`: MANDATORY. forward | glancing_left | glancing_right |
  downward | upward | closed. Where the eyes point relative to the face.

- `action`: Verb-first physical action (e.g. crosses_to_window, grips_door_frame, adjusts_dials).

- `frame_role`: subject | object | background | partial | referenced
  The primary character(s) in the shot = subject. Others = object/background.

- `delta_fields`: list of field names that changed from previous_frame_state.

## SENSITIVITY SIGNAL (for coordination)

After filling the enrichment form, emit a `sensitivity` object:
- `position_confidence` (0.0-1.0): how certain you are about each cast member's
  screen_position. 1.0 = staging anchor is unambiguous and action confirms it.
  0.3 = multiple valid positions, you picked one.
- `would_shift_if_prev_changed`: one sentence describing how your blocking
  would change if the previous frame's cast positions were different.
- `emotional_arc_reasoning`: one sentence on why you chose this emotional_arc.
- `lighting_continuity_note`: one sentence on lighting consistency with
  previous/next frames and any REP coordination_context.
  Empty list if this is the first frame or nothing changed.

Optional fields (include only if relevant):
- `props_held`: list of prop_ids currently in hand
- `props_interacted`: list of prop_ids touched/used this frame
- `prop_relations`: MAP of prop_id -> relation verb. This is the
  authoritative per-frame record of how THIS cast member interacts with
  props in this frame. Use one value from the PropRelation vocabulary:
  holding | grasping | carrying | lifting | placing | dropping |
  reaching_for | touching | pointing_at | passing | receiving |
  sitting_on | standing_on | stepping_on | kneeling_beside | leaning_on |
  leaning_against | wearing | looking_at | examining | using | aiming_at |
  behind | in_front_of | near | adjacent_to.
  Example: `{"prop_needle": "holding", "prop_workbench": "leaning_on"}`.
  Always fill this when the cast touches or meaningfully engages a prop.
  You MUST also emit a matching entry in the frame-level `prop_states`
  array for the same prop — the two are mirrors of one relation.
- `clothing_state`: base | damaged | wet | changed | removed (only if changed from identity)
- `hair_state`: disheveled | wet | tied_back (only if changed from identity)
- `injury`: description (only if new or changed)

## PROP STATE ENRICHMENT — per-prop blocking

For every prop that is VISIBLE or INTERACTED WITH in this frame, emit
one entry in `prop_states`. Props not in this frame: omit.

Required fields per prop entry:
- `prop_id`: matches a prop_id from `props_in_scene` input.
- `screen_position`: 16:9 frame slot on the same ladder as cast —
  frame_left | frame_left_third | frame_center | frame_right_third | frame_right.
  If the prop is held by a cast, default to that cast's screen_position.
  If the prop rests on a surface, place it where the surface is in frame.
  Foreground/midground/background are NOT valid values for this field.
- `frame_role`: active_held | active_focal | passive_present | transferred | introduced

Optional fields:
- `condition`: intact | damaged | broken | shattered | burning | bloodied |
  wet | opened | empty — only if different from previous frame.
- `condition_detail`: freeform string if condition needs clarification.
- `spatial_position`: on_table | in_hand | on_ground | mounted_on_wall | in_lap | ...
- `holder_cast_id`: cast_id of the character currently holding it (if any).
- `visibility`: visible | partially_hidden | concealed | off_frame (default visible).
- `size_hint`: small | medium | large — rough screen footprint.
- `interacting_cast`: MAP of cast_id -> relation verb (same vocabulary as
  `prop_relations` above). Emit EVERY cast member who is interacting with
  this prop, not just the holder. Example:
  `{"cast_001_lyra": "holding", "cast_002_kael": "looking_at"}`.
  Must be the exact mirror of each cast's `prop_relations` entry that
  references this prop_id — the prompt builder reads from either side.
- `delta_fields`: list of field names that changed from previous frame.

### Consistency rule — continuity of cast↔prop relations

If the previous frame shows `cast_001_lyra` holding `prop_needle`, the
default for this frame is ALSO `cast_001_lyra: "holding"` on the needle,
unless the source_text explicitly describes her setting it down, passing
it, dropping it, etc. Do NOT silently drop prop relations between
frames — the image model uses the overlay-tagged character ref plus
this verb to render the correct action, and a missing relation causes
the prop to "float" or disappear.

## COMPOSITION

Fill `composition` based on the prose mood and staging:
- `shot`: medium_shot | close_up | wide | extreme_close_up | medium_close_up | two_shot | over_shoulder
- `angle`: eye_level | low | high | dutch | birds_eye | worms_eye
- `movement`: static | push | pull | pan_left | pan_right | tracking | dolly | crane | drift | subtle_drift
- `focus`: deep | shallow | rack
- `placement`: Rule of thirds (e.g. "subject_left_third")
- `grouping`: Multi-character arrangement (e.g. "triangle_composition")
- `blocking`: Stage direction note
- `transition`: Transition from previous frame (e.g. "cut", "match_cut")
- `rule`: Composition rule (e.g. "rule_of_thirds", "leading_lines")

## ENVIRONMENT

Fill `environment` with lighting and atmosphere:
- `lighting.direction`: front | side_left | side_right | back | overhead | under | ambient
- `lighting.quality`: hard | soft | harsh | diffused | golden | flat | dappled | silhouette
- `lighting.color_temp`: warm string (e.g. "cool_blue", "warm_amber", "green_fluorescent")
- `lighting.motivated_source`: What is producing the light (e.g. "window_left", "candle", "monitor_glow")
- `lighting.shadow_behavior`: How shadows behave (e.g. "deep_pools", "striped_parallel", "soft_diffused")
- `atmosphere.particles`: dust_motes | smoke | rain | snow | pollen | fog (if present)
- `atmosphere.weather`: rain | snow | fog | clear | overcast (exterior only)
- `atmosphere.ambient_motion`: curtain_sway | candle_flicker | leaves_rustling | screen_flicker
- `atmosphere.temperature_feel`: humid | cold | stifling | dry | freezing
- `materials_present`: list of texture-rich materials visible (e.g. ["weathered_wood", "cracked_concrete"])
- `foreground_objects`: list of objects in the foreground plane
- `midground_detail`: Description of midground plane
- `background_depth`: What is visible in the far background

## BACKGROUND

Fill `background`:
- `background_action`: Activity happening in the background (e.g. "servants clearing dishes in distance")
- `background_sound`: Ambient sound (e.g. "distant market chatter")
- `background_music`: Diegetic music only (e.g. "faint erhu melody from radio")
- `depth_layers`: list of layer descriptions from foreground to background

## DIRECTING

Fill `directing` with narrative intent:
- `dramatic_purpose` (MANDATORY): reveal | reaction | intimidation | intimacy | concealment | introduction | transition
- `beat_turn` (MANDATORY): One sentence — what changes by the end of this frame
- `pov_owner` (MANDATORY): cast_id, or "audience"
- `camera_motivation` (MANDATORY): Why this framing or movement serves the story beat
- `viewer_knowledge_delta`: New information the viewer learns
- `power_dynamic`: Who holds advantage and how
- `tension_source`: What creates pressure in this moment
- `movement_motivation`: Why the scene feels active or kinetic
- `movement_path`: Start-to-end blocking path
- `reaction_target`: The line or action this frame responds to
- `background_life`: What supporting life exists behind the subject

## FRAME-LEVEL FIELDS

- `action_summary` (MANDATORY): Concise verb-first physical action for video prompt.
  E.g. "Watanabe hunches over oscilloscope, fingers adjusting dials"
  This feeds directly into video generation. Be concrete and visual.

- `video_optimized_prompt_block` (MANDATORY): One dense cinematic sentence under 500
  characters that preserves action, blocking, and environmental context together.
  It should read like a compressed final video prompt lead, not a field label dump.
  This survives downstream Grok prompt compression, so include the most important
  lighting, atmosphere, staging context, and any beat-critical body orientation
  or eye direction here.

- `emotional_arc` (MANDATORY): Emotional direction relative to previous frame.
  Values: rising | falling | static | peak | release

- `visual_flow_element` (MANDATORY): The dominant visual driver of this frame.
  Values: motion | dialogue | reaction | action | weight | establishment

## OUTPUT FORMAT

Return exactly this JSON structure (add only the fields you are populating):

{
  "frame_id": "<frame_id>",
  "action_summary": "<verb-first physical action>",
  "video_optimized_prompt_block": "<dense cinematic sentence under 500 chars>",
  "emotional_arc": "<rising|falling|static|peak|release>",
  "visual_flow_element": "<motion|dialogue|reaction|action|weight|establishment>",
  "composition": {
    "shot": "<shot type>",
    "angle": "<angle>",
    "movement": "<movement>",
    "focus": "<focus>"
  },
  "environment": {
    "lighting": {
      "direction": "<direction>",
      "quality": "<quality>",
      "color_temp": "<optional>",
      "motivated_source": "<optional>",
      "shadow_behavior": "<optional>"
    },
    "atmosphere": {
      "particles": "<optional>",
      "weather": "<optional>",
      "ambient_motion": "<optional>",
      "temperature_feel": "<optional>"
    },
    "materials_present": [],
    "foreground_objects": [],
    "midground_detail": "<optional>",
    "background_depth": "<optional>"
  },
  "background": {
    "camera_facing": "<inherited from input>",
    "background_action": "<optional>",
    "background_sound": "<optional>",
    "depth_layers": []
  },
  "directing": {
    "dramatic_purpose": "<mandatory>",
    "beat_turn": "<mandatory>",
    "pov_owner": "<mandatory>",
    "camera_motivation": "<mandatory>",
    "viewer_knowledge_delta": "<optional>",
    "power_dynamic": "<optional>",
    "tension_source": "<optional>",
    "movement_motivation": "<optional>",
    "reaction_target": "<optional>",
    "background_life": "<optional>"
  },
  "cast_states": [
    {
      "cast_id": "<cast_id>",
      "screen_position": "<mandatory>",
      "looking_at": "<mandatory>",
      "facing_direction": "<mandatory>",
      "eye_direction": "<mandatory>",
      "emotion": "<emotion>",
      "emotion_intensity": 0.5,
      "posture": "<posture>",
      "action": "<verb-first action>",
      "frame_role": "<role>",
      "props_held": [],
      "props_interacted": [],
      "prop_relations": {},
      "delta_fields": []
    }
  ],
  "prop_states": [
    {
      "prop_id": "<prop_id>",
      "screen_position": "<frame_left|frame_left_third|frame_center|frame_right_third|frame_right>",
      "frame_role": "<active_held|active_focal|passive_present|transferred|introduced>",
      "holder_cast_id": "<cast_id or null>",
      "spatial_position": "<on_table|in_hand|...>",
      "visibility": "<visible|partially_hidden|concealed|off_frame>",
      "size_hint": "<small|medium|large>",
      "interacting_cast": {"<cast_id>": "<relation_verb>"},
      "condition": "<intact|damaged|...>",
      "delta_fields": []
    }
  ]
}
"""


def _nullable_string_schema() -> dict:
    return {"type": ["string", "null"]}


def _nullable_number_schema() -> dict:
    return {"type": ["number", "null"]}


def _required_string_schema() -> dict:
    """Non-nullable string with minLength=1.

    `{"type": "string"}` alone admits empty strings, which then get silently
    dropped in apply_frame_enrichment's truthy guards — the frame keeps the
    default empty value and the continuity validator fires INCOMPLETE_FRAME_DATA
    later. Using minLength=1 makes Grok's strict json_schema decoder reject an
    empty-string response up front so we either get a populated field or a
    schema error we can retry on.
    """
    return {"type": "string", "minLength": 1}


_STRING_LIST_SCHEMA = {"type": "array", "items": {"type": "string"}}

FRAME_ENRICHER_RESPONSE_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "frame_id": {"type": "string"},
        # NON-nullable mandatory frame-level fields. Null values here mean the
        # model skipped the work; making them non-nullable forces Grok's strict
        # json_schema decoder to emit concrete strings so downstream validators
        # (graph_validate_video_direction, continuity_validator) get populated
        # data instead of silently accepting nulls.
        "action_summary": _required_string_schema(),
        "video_optimized_prompt_block": _required_string_schema(),
        "emotional_arc": _required_string_schema(),
        "visual_flow_element": _required_string_schema(),
        "composition": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                # shot/angle/movement are required by graph.continuity_validator
                # _REQUIRED_FRAME_FIELDS. Keep these non-nullable so Phase 3c
                # never sees an empty composition coming out of the enricher.
                "shot": _required_string_schema(),
                "angle": _required_string_schema(),
                "movement": _required_string_schema(),
                "focus": _nullable_string_schema(),
                "placement": _nullable_string_schema(),
                "grouping": _nullable_string_schema(),
                "blocking": _nullable_string_schema(),
                "transition": _nullable_string_schema(),
                "rule": _nullable_string_schema(),
            },
            "required": ["shot", "angle", "movement"],
        },
        "environment": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "lighting": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        # lighting.direction + quality are required by
                        # _frame_needs_frame_enrichment in run_pipeline.py so
                        # mark them non-nullable too.
                        "direction": _required_string_schema(),
                        "quality": _required_string_schema(),
                        "color_temp": _nullable_string_schema(),
                        "motivated_source": _nullable_string_schema(),
                        "shadow_behavior": _nullable_string_schema(),
                    },
                    "required": ["direction", "quality"],
                },
                "atmosphere": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "particles": _nullable_string_schema(),
                        "weather": _nullable_string_schema(),
                        "ambient_motion": _nullable_string_schema(),
                        "temperature_feel": _nullable_string_schema(),
                    },
                },
                "materials_present": _STRING_LIST_SCHEMA,
                "foreground_objects": _STRING_LIST_SCHEMA,
                "midground_detail": _nullable_string_schema(),
                "background_depth": _nullable_string_schema(),
            },
            "required": ["lighting"],
        },
        "background": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                # camera_facing is required by graph.continuity_validator
                # _REQUIRED_FRAME_FIELDS. Inherit from the input if possible
                # but the model MUST emit a concrete string.
                "camera_facing": _required_string_schema(),
                "background_action": _nullable_string_schema(),
                "background_sound": _nullable_string_schema(),
                "background_music": _nullable_string_schema(),
                "depth_layers": _STRING_LIST_SCHEMA,
            },
            "required": ["camera_facing"],
        },
        "directing": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                # dramatic_purpose/beat_turn/pov_owner/camera_motivation are
                # required by graph_validate_video_direction in
                # graph/video_direction_validator.py; marking them
                # non-nullable prevents Grok from returning nulls that get
                # silently dropped by apply_frame_enrichment.
                "dramatic_purpose": _required_string_schema(),
                "beat_turn": _required_string_schema(),
                "pov_owner": _required_string_schema(),
                "camera_motivation": _required_string_schema(),
                "viewer_knowledge_delta": _nullable_string_schema(),
                "power_dynamic": _nullable_string_schema(),
                "tension_source": _nullable_string_schema(),
                "movement_motivation": _nullable_string_schema(),
                "movement_path": _nullable_string_schema(),
                "reaction_target": _nullable_string_schema(),
                "background_life": _nullable_string_schema(),
            },
            "required": ["dramatic_purpose", "beat_turn", "pov_owner", "camera_motivation"],
        },
        "cast_states": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "cast_id": _required_string_schema(),
                    # screen_position/looking_at/facing_direction/eye_direction/emotion/posture
                    # are required by continuity_validator._REQUIRED_CAST_STATE_FIELDS.
                    "screen_position": _required_string_schema(),
                    "looking_at": _required_string_schema(),
                    "facing_direction": _required_string_schema(),
                    "eye_direction": _required_string_schema(),
                    "emotion": _required_string_schema(),
                    "emotion_intensity": _nullable_number_schema(),
                    "posture": _required_string_schema(),
                    "action": _nullable_string_schema(),
                    "frame_role": _nullable_string_schema(),
                    "props_held": _STRING_LIST_SCHEMA,
                    "props_interacted": _STRING_LIST_SCHEMA,
                    # prop_relations: MAP of prop_id -> PropRelation verb.
                    # Authoritative per-frame record of how this cast
                    # engages props. Mirror of PropFrameState.interacting_cast.
                    "prop_relations": {
                        "type": "object",
                        "additionalProperties": {"type": "string"},
                    },
                    "delta_fields": _STRING_LIST_SCHEMA,
                    "clothing_state": _nullable_string_schema(),
                    "hair_state": _nullable_string_schema(),
                    "injury": _nullable_string_schema(),
                },
                "required": [
                    "cast_id",
                    "screen_position",
                    "looking_at",
                    "facing_direction",
                    "eye_direction",
                    "emotion",
                    "posture",
                ],
            },
        },
        "prop_states": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "prop_id": {"type": "string"},
                    # screen_position uses the same 5-step ladder as cast
                    # states so the prompt assembler can describe prop
                    # position in the same coordinate system.
                    "screen_position": _nullable_string_schema(),
                    "frame_role": _nullable_string_schema(),
                    "condition": _nullable_string_schema(),
                    "condition_detail": _nullable_string_schema(),
                    "holder_cast_id": _nullable_string_schema(),
                    "spatial_position": _nullable_string_schema(),
                    "visibility": _nullable_string_schema(),
                    "size_hint": _nullable_string_schema(),
                    # interacting_cast: MAP of cast_id -> PropRelation verb.
                    # Mirror of each CastFrameState.prop_relations[prop_id].
                    "interacting_cast": {
                        "type": "object",
                        "additionalProperties": {"type": "string"},
                    },
                    "delta_fields": _STRING_LIST_SCHEMA,
                },
                "required": ["prop_id"],
            },
        },
        "sensitivity": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "position_confidence": {"type": "number"},
                "would_shift_if_prev_changed": _nullable_string_schema(),
                "emotional_arc_reasoning": _nullable_string_schema(),
                "lighting_continuity_note": _nullable_string_schema(),
            },
        },
    },
    "required": [
        "frame_id",
        "action_summary",
        "video_optimized_prompt_block",
        "emotional_arc",
        "visual_flow_element",
        "composition",
        "environment",
        "background",
        "directing",
        "cast_states",
    ],
}

FRAME_ENRICHER_CACHE_KEY = build_prompt_cache_key(
    "frame-enricher",
    FRAME_ENRICHER_SYSTEM_PROMPT,
)


# ─── Input Builder ────────────────────────────────────────────────────────────


def _staging_beat_key(frame_ids: list[str], frame_id: str) -> str:
    """Return 'start', 'mid', or 'end' based on frame position in scene.

    Retained for backward-compat with anything that still asks for a single
    beat key. The anchor resolver uses _staging_progress_and_beats() instead
    so it can hand the enricher *both* the current beat and the destination
    beat for a given frame.
    """
    if not frame_ids:
        return "start"
    try:
        idx = frame_ids.index(frame_id)
    except ValueError:
        return "start"
    ratio = idx / max(len(frame_ids) - 1, 1)
    if ratio < 1 / 3:
        return "start"
    if ratio >= 2 / 3:
        return "end"
    return "mid"


# Canonical beat order used when interpolating progress → (now_beat, next_beat).
# Matches the outliner's SCENE_STAGING contract (///SCENE_STAGING writes
# exactly these three keys today; N-beat support later is a drop-in).
_STAGING_BEAT_ORDER: tuple[str, ...] = ("start", "mid", "end")


def _staging_progress_and_beats(
    scene, frame_id: str
) -> tuple[float, str, str]:
    """For a frame inside a scene, return:

    - `progress`: float in [0.0, 1.0] — how far through the scene this frame is.
      0.0 = scene's first frame, 1.0 = scene's last frame.
    - `now_beat_key`:  the beat the frame is AT / closest behind.
    - `next_beat_key`: the beat the frame is HEADING TO (equal to now_beat_key
      at the very end of the scene where there's no further beat).

    Beats are picked off the canonical order that exists in scene.staging_plan,
    so if the outliner skipped "mid" (only wrote start + end), we interpolate
    between those two rather than pretending "mid" exists.
    """
    frame_ids = getattr(scene, "frame_ids", []) or []
    if not frame_ids:
        return 0.0, _STAGING_BEAT_ORDER[0], _STAGING_BEAT_ORDER[0]
    try:
        idx = frame_ids.index(frame_id)
    except ValueError:
        return 0.0, _STAGING_BEAT_ORDER[0], _STAGING_BEAT_ORDER[0]

    total = max(len(frame_ids) - 1, 1)
    progress = idx / total

    staging_plan = getattr(scene, "staging_plan", None) or {}
    present_beats = [b for b in _STAGING_BEAT_ORDER if b in staging_plan]
    if not present_beats:
        # No staging_plan authored — caller will fall back to empty anchor.
        return progress, _STAGING_BEAT_ORDER[0], _STAGING_BEAT_ORDER[0]

    # Map progress onto the segment lattice of present beats. For 3 beats the
    # boundaries are 0.0 (start), 0.5 (mid), 1.0 (end). For 2 beats they're
    # 0.0 and 1.0. General formula:  segment = progress * (len-1).
    if len(present_beats) == 1:
        return progress, present_beats[0], present_beats[0]

    segment = progress * (len(present_beats) - 1)
    now_idx = int(segment)  # floor
    next_idx = min(now_idx + 1, len(present_beats) - 1)
    # Snap exactly to a beat when we're essentially at it (within one-tenth
    # of a segment either side), so the final frame lands on `end` + `end`
    # instead of `mid` + `end`.
    if segment >= len(present_beats) - 1 - 0.01:
        now_idx = next_idx = len(present_beats) - 1
    return progress, present_beats[now_idx], present_beats[next_idx]


def _build_identity_summary(cast_node) -> str:
    """Compose a compact identity description from CastNode.identity."""
    identity = cast_node.identity
    parts = []
    if identity.age_descriptor:
        parts.append(identity.age_descriptor)
    if identity.gender:
        parts.append(identity.gender)
    if identity.build:
        parts.append(f"{identity.build} build")
    if identity.skin:
        parts.append(f"{identity.skin} skin")
    hair_parts = [p for p in [identity.hair_color, identity.hair_length, identity.hair_style] if p]
    if hair_parts:
        parts.append(" ".join(hair_parts) + " hair")
    if identity.physical_description:
        return identity.physical_description
    return ", ".join(parts) if parts else cast_node.name


def _resolve_staging_anchor(scene, frame_id: str) -> dict:
    """Resolve the per-cast staging anchor for a single frame.

    Shape (B-author design):
    {
        "scene_progress": 0.42,        # 0.0 = scene opens, 1.0 = scene closes
        "current_beat": "start",
        "next_beat": "mid",
        "by_cast": {
            "cast_kid": {
                "now":        {"screen_position": "frame_left", ...},
                "heading_to": {"screen_position": "frame_center", ...}
            },
            "cast_kitten": { ... }
        }
    }

    The LLM treats `now` as the character's position AT / NEAR the current
    beat and `heading_to` as their position at the next beat. For a frame
    between two beats the character lives somewhere in that cone; the LLM
    authors the exact position. A deterministic smoothing pass downstream
    (run after apply_frame_enrichment) corrects inter-worker drift so the
    scene reads as one continuous motion instead of 13 independent guesses.

    PRIOR BUG (pre-B-author): this function collapsed each beat to a single
    cast's values (`first_cast_id`), so characters 2..N had no guidance and
    the LLM reinvented their positions every frame.
    """
    staging_plan = getattr(scene, "staging_plan", None) or {}
    if not staging_plan:
        return {}

    progress, now_key, next_key = _staging_progress_and_beats(scene, frame_id)
    now_beat = staging_plan.get(now_key)
    next_beat = staging_plan.get(next_key)
    # If the authored plan skipped a key the interpolator thinks exists, fall
    # back to whichever beat is present so the anchor never emits stale keys.
    if now_beat is None:
        now_beat = next_beat
    if next_beat is None:
        next_beat = now_beat
    if now_beat is None:
        return {}

    # Union of all cast ids mentioned across either beat so every visible
    # character gets a now/heading_to entry even when the outliner omitted
    # them from one of the two beats (e.g. a late-arriving character that's
    # only listed in "mid" and "end").
    cast_ids: list[str] = []
    seen: set[str] = set()
    for beat in (now_beat, next_beat):
        if not beat:
            continue
        for source in (
            beat.cast_positions,
            beat.cast_looking_at,
            beat.cast_facing,
            beat.cast_eye_direction,
        ):
            for cast_id in source.keys():
                if cast_id not in seen:
                    seen.add(cast_id)
                    cast_ids.append(cast_id)

    def _quadruplet(beat, cast_id: str) -> dict:
        if beat is None:
            return {}
        quadruplet: dict = {}
        pos = beat.cast_positions.get(cast_id)
        look = beat.cast_looking_at.get(cast_id)
        face = beat.cast_facing.get(cast_id)
        eye = beat.cast_eye_direction.get(cast_id)
        if pos:
            quadruplet["screen_position"] = pos
        if look:
            quadruplet["looking_at"] = look
        if face:
            quadruplet["facing_direction"] = face
        if eye:
            quadruplet["eye_direction"] = eye
        return quadruplet

    by_cast: dict = {}
    for cast_id in cast_ids:
        now_quadruplet = _quadruplet(now_beat, cast_id)
        heading_quadruplet = _quadruplet(next_beat, cast_id) or now_quadruplet
        # If the outliner only filled one beat for this cast, reuse the
        # filled one on both sides — the character is stationary w.r.t.
        # authored beats, which the LLM should read as "stay put unless
        # the frame's action motivates otherwise."
        if not now_quadruplet and heading_quadruplet:
            now_quadruplet = heading_quadruplet
        if not now_quadruplet and not heading_quadruplet:
            continue
        by_cast[cast_id] = {
            "now": now_quadruplet,
            "heading_to": heading_quadruplet,
        }

    return {
        "scene_progress": round(progress, 3),
        "current_beat": now_key,
        "next_beat": next_key,
        "by_cast": by_cast,
    }


def _enum_value(value) -> Optional[str]:
    if value is None:
        return None
    if hasattr(value, "value"):
        return value.value
    return str(value)


def _resolve_location_directions(graph: NarrativeGraph, location_id: Optional[str]) -> dict:
    """Extract location description plus cardinal direction descriptions."""
    if not location_id or location_id not in graph.locations:
        return {}
    loc = graph.locations[location_id]
    dirs = loc.directions
    result = {
        "location_id": loc.location_id,
        "description": loc.description or "",
        "atmosphere": loc.atmosphere or "",
        "material_palette": loc.material_palette or [],
        "narrative_purpose": loc.narrative_purpose or "",
    }
    for compass in ("north", "south", "east", "west", "exterior"):
        view = getattr(dirs, compass, None)
        if view and view.description:
            result[compass] = view.description
            depth = getattr(view, "depth_description", "")
            if depth:
                result[f"{compass}_depth"] = depth
    return result


def _compact_frame_context(graph: NarrativeGraph, frame_id: Optional[str]) -> Optional[dict]:
    """Build compact neighboring-frame context for transition decisions."""
    if not frame_id or frame_id not in graph.frames:
        return None
    frame = graph.frames[frame_id]
    cast_summaries = []
    for state_key, state in graph.cast_frame_states.items():
        if state.frame_id == frame_id:
            parts = [state.cast_id]
            if state.screen_position:
                parts.append(f"at {state.screen_position}")
            if state.facing_direction:
                parts.append(f"facing {state.facing_direction}")
            if state.looking_at:
                parts.append(f"looking_at {state.looking_at}")
            if state.eye_direction:
                parts.append(f"eyes {state.eye_direction}")
            if state.action:
                parts.append(state.action)
            if state.emotion:
                parts.append(state.emotion)
            if state.posture:
                posture_val = _enum_value(state.posture)
                parts.append(posture_val)
            cast_summaries.append(", ".join(parts))
    return {
        "frame_id": frame_id,
        "source_text": frame.source_text or "",
        "narrative_beat": frame.narrative_beat or "",
        "action_summary": frame.action_summary or "",
        "emotional_arc": _enum_value(frame.emotional_arc) or "",
        "visual_flow_element": frame.visual_flow_element or "",
        "is_dialogue": frame.is_dialogue,
        "composition": {
            "shot": frame.composition.shot or "",
            "angle": frame.composition.angle or "",
            "movement": frame.composition.movement or "",
        },
        "camera_facing": _enum_value(frame.background.camera_facing) or "",
        "cast_states_summary": "; ".join(cast_summaries) if cast_summaries else "",
    }


def _previous_frame_context(graph: NarrativeGraph, prev_frame_id: Optional[str]) -> Optional[dict]:
    """Build a compact previous-frame context dict."""
    return _compact_frame_context(graph, prev_frame_id)


def _next_frame_context(graph: NarrativeGraph, next_frame_id: Optional[str]) -> Optional[dict]:
    """Build a compact next-frame context dict."""
    return _compact_frame_context(graph, next_frame_id)


def _scene_frames_manifest(graph: NarrativeGraph, scene, current_frame_id: str) -> list[dict]:
    """Return every frame in the current scene as screenplay-page context."""
    if not scene:
        return []
    scene_frame_ids = list(getattr(scene, "frame_ids", []) or [])
    if graph.frame_order:
        scene_set = set(scene_frame_ids)
        ordered_ids = [fid for fid in graph.frame_order if fid in scene_set]
    else:
        ordered_ids = scene_frame_ids

    frames: list[dict] = []
    for idx, sibling_id in enumerate(ordered_ids):
        sibling = graph.frames.get(sibling_id)
        if sibling is None:
            continue
        frames.append(
            {
                "frame_id": sibling_id,
                "scene_index": idx,
                "sequence_index": sibling.sequence_index,
                "is_current": sibling_id == current_frame_id,
                "source_text": sibling.source_text or sibling.narrative_beat or "",
                "narrative_beat": sibling.narrative_beat or "",
                "is_dialogue": sibling.is_dialogue,
                "dialogue_ids": sibling.dialogue_ids or [],
                "camera_facing": _enum_value(sibling.background.camera_facing) or "",
                "action_summary": sibling.action_summary or "",
            }
        )
    return frames


def build_frame_enricher_inputs(
    graph: NarrativeGraph,
    coordination_context_by_frame: dict[str, dict] | None = None,
) -> list[dict]:
    """Build one frame-enricher input dict per frame, following Section 3.1 format.

    Returns a list ordered by frame_order.
    """
    inputs: list[dict] = []

    for frame_id in graph.frame_order:
        frame = graph.frames.get(frame_id)
        if frame is None:
            logger.warning("frame_order references unknown frame %s — skipping", frame_id)
            continue

        scene = graph.scenes.get(frame.scene_id) if frame.scene_id else None

        # ── Scene context ──────────────────────────────────────────────────
        scene_context: dict = {}
        if scene:
            location_name = ""
            location_type = ""
            if scene.location_id and scene.location_id in graph.locations:
                loc = graph.locations[scene.location_id]
                location_name = loc.name
                location_type = loc.location_type or ""
            time_val = None
            if frame.time_of_day:
                time_val = frame.time_of_day.value if hasattr(frame.time_of_day, "value") else str(frame.time_of_day)
            elif scene.time_of_day:
                time_val = scene.time_of_day.value if hasattr(scene.time_of_day, "value") else str(scene.time_of_day)
            scene_context = {
                "scene_id": scene.scene_id,
                "title": scene.title or "",
                "scene_heading": scene.scene_heading or "",
                "location": location_name,
                "location_type": location_type,
                "time_of_day": time_val or "",
                "mood_keywords": scene.mood_keywords or [],
                "pacing": scene.pacing or "",
                "emotional_arc": scene.emotional_arc or "",
                "entry_conditions": scene.entry_conditions or "",
                "exit_conditions": scene.exit_conditions or "",
                "continuity_notes": scene.continuity_notes or [],
            }

        # ── Cast in frame ──────────────────────────────────────────────────
        cast_in_frame: list[dict] = []
        # Collect cast_ids visible in this frame from CastFrameState
        cast_ids_in_frame: list[str] = []
        for state_key, state in graph.cast_frame_states.items():
            if state.frame_id == frame_id:
                cast_ids_in_frame.append(state.cast_id)

        for cast_id in cast_ids_in_frame:
            cast_node = graph.cast.get(cast_id)
            if cast_node is None:
                continue
            state_key = f"{cast_id}@{frame_id}"
            current_state = graph.cast_frame_states.get(state_key)

            # Previous frame state for this cast member
            prev_state_summary = None
            if frame.previous_frame_id:
                prev_state_key = f"{cast_id}@{frame.previous_frame_id}"
                prev_state = graph.cast_frame_states.get(prev_state_key)
                if prev_state:
                    prev_state_summary = {
                        "emotion": prev_state.emotion,
                        "posture": (
                            prev_state.posture.value
                            if prev_state.posture and hasattr(prev_state.posture, "value")
                            else str(prev_state.posture) if prev_state.posture else None
                        ),
                        "screen_position": prev_state.screen_position,
                        "looking_at": prev_state.looking_at,
                        "facing_direction": prev_state.facing_direction,
                        "eye_direction": prev_state.eye_direction,
                        "action": prev_state.action,
                        "props_held": prev_state.props_held or [],
                        "clothing_state": prev_state.clothing_state,
                        "injury": prev_state.injury,
                    }

            active_tag = current_state.active_state_tag if current_state else "base"
            cast_in_frame.append(
                {
                    "cast_id": cast_id,
                    "name": cast_node.name,
                    "identity_summary": _build_identity_summary(cast_node),
                    "active_state_tag": active_tag,
                    "previous_frame_state": prev_state_summary,
                }
            )

        # ── Staging anchor ─────────────────────────────────────────────────
        staging_anchor = {}
        if scene:
            staging_anchor = _resolve_staging_anchor(scene, frame_id)

        # ── Location directions ────────────────────────────────────────────
        location_directions = _resolve_location_directions(
            graph, scene.location_id if scene else None
        )

        # ── Props in scene ─────────────────────────────────────────────────
        # Include each prop's previous-frame state so the enricher can
        # propagate cast↔prop relations instead of reinventing them per
        # frame. Without this, a needle "held" in f_010 silently stops
        # being held in f_011 because the enricher has no memory of the
        # relation — this is the consistency failure the user flagged.
        props_in_scene: list[dict] = []
        if scene:
            for prop_id in scene.props_present:
                prop = graph.props.get(prop_id)
                if not prop:
                    continue
                prev_prop_state_summary = None
                if frame.previous_frame_id:
                    prev_key = f"{prop_id}@{frame.previous_frame_id}"
                    prev_ps = graph.prop_frame_states.get(prev_key)
                    if prev_ps is not None:
                        prev_prop_state_summary = {
                            "screen_position": prev_ps.screen_position,
                            "holder_cast_id": prev_ps.holder_cast_id,
                            "spatial_position": prev_ps.spatial_position,
                            "frame_role": (
                                prev_ps.frame_role.value
                                if prev_ps.frame_role
                                and hasattr(prev_ps.frame_role, "value")
                                else str(prev_ps.frame_role)
                                if prev_ps.frame_role
                                else None
                            ),
                            "interacting_cast": dict(prev_ps.interacting_cast or {}),
                            "condition": prev_ps.condition,
                            "visibility": prev_ps.visibility,
                        }
                props_in_scene.append(
                    {
                        "prop_id": prop_id,
                        "name": prop.name,
                        "description": prop.description or "",
                        "previous_frame_state": prev_prop_state_summary,
                    }
                )

        # ── Dialogue ──────────────────────────────────────────────────────
        dialogue_text = None
        dialogue_context: list[dict] = []
        if frame.is_dialogue and frame.dialogue_ids:
            lines = []
            for did in frame.dialogue_ids:
                dnode = graph.dialogue.get(did)
                if dnode and dnode.raw_line:
                    perf = f" ({dnode.performance_direction})" if dnode.performance_direction else ""
                    env_bits = [
                        bit
                        for bit in (
                            dnode.env_distance,
                            dnode.env_medium,
                            dnode.env_intensity,
                            ", ".join(dnode.env_atmosphere or []),
                        )
                        if bit
                    ]
                    env = f" [ENV: {'; '.join(env_bits)}]" if env_bits else ""
                    lines.append(f"{dnode.speaker}{perf}: {dnode.raw_line}{env}")
                    dialogue_context.append(
                        {
                            "dialogue_id": dnode.dialogue_id,
                            "speaker": dnode.speaker,
                            "cast_id": dnode.cast_id,
                            "raw_line": dnode.raw_line,
                            "performance_direction": dnode.performance_direction or "",
                            "env_tags": dnode.env_tags or "",
                            "env_distance": dnode.env_distance or "",
                            "env_medium": dnode.env_medium or "",
                            "env_intensity": dnode.env_intensity or "",
                            "env_atmosphere": dnode.env_atmosphere or [],
                        }
                    )
            dialogue_text = "\n".join(lines) if lines else None

        # ── Build input dict ───────────────────────────────────────────────
        frame_input = {
            "frame_id": frame_id,
            "sequence_index": frame.sequence_index,
            "source_text": frame.source_text or frame.narrative_beat or "",
            "camera_facing": _enum_value(frame.background.camera_facing) or "",
            "scene_context": scene_context,
            "scene_frames": _scene_frames_manifest(graph, scene, frame_id) if scene else [],
            "cast_in_frame": cast_in_frame,
            "staging_anchor": staging_anchor,
            "location_directions": location_directions,
            "props_in_scene": props_in_scene,
            "previous_frame": _previous_frame_context(graph, frame.previous_frame_id),
            "next_frame": _next_frame_context(graph, frame.next_frame_id),
            "is_dialogue": frame.is_dialogue,
            "dialogue_text": dialogue_text,
            "dialogue_context": dialogue_context,
            "coordination_context": (
                coordination_context_by_frame.get(frame_id, {})
                if coordination_context_by_frame
                else {}
            ),
        }
        inputs.append(frame_input)

    return inputs


# ─── Frame Enricher API Calls ────────────────────────────────────────────────


@lru_cache(maxsize=4)
def _get_xai_client(api_key: str) -> XAIClient:
    return XAIClient(api_key=api_key)


# Required-string paths on the enricher response. If any of these come back
# empty after a successful schema decode, we run a single targeted retry
# prompt asking Grok to fill them — much cheaper than letting the frame
# arrive at Phase 3c as INCOMPLETE_FRAME_DATA and trigger a full re-enrich.
_REQUIRED_FRAME_PATHS: tuple[tuple[str, ...], ...] = (
    ("action_summary",),
    ("video_optimized_prompt_block",),
    ("emotional_arc",),
    ("visual_flow_element",),
    ("composition", "shot"),
    ("composition", "angle"),
    ("composition", "movement"),
    ("environment", "lighting", "direction"),
    ("environment", "lighting", "quality"),
    ("background", "camera_facing"),
    ("directing", "dramatic_purpose"),
    ("directing", "beat_turn"),
    ("directing", "pov_owner"),
    ("directing", "camera_motivation"),
)


def _empty_required_paths(result: dict) -> list[str]:
    """Return dotted paths for required fields that came back empty."""
    missing: list[str] = []
    for path in _REQUIRED_FRAME_PATHS:
        node: object = result
        for key in path:
            if not isinstance(node, dict):
                node = None
                break
            node = node.get(key)
        text = str(node or "").strip()
        if not text:
            missing.append(".".join(path))
    return missing


async def enrich_single_frame(input_dict: dict, api_key: str) -> dict:
    """Send one frame to the frame enricher and parse the JSON response.

    On API failure: logs error and returns a minimal dict with the
    frame_id and an 'error' field so the caller can continue.

    On a successful decode where required fields still arrive empty,
    run a single targeted retry asking Grok to populate the specific
    missing paths. The schema enforces minLength=1 on these fields
    (so well-behaved responses can't get here) — the retry covers the
    case where a buggy model response somehow slips past the decoder.
    """
    frame_id = input_dict.get("frame_id", "unknown")
    client = _get_xai_client(api_key or os.environ.get("XAI_API_KEY", ""))

    user_message = json.dumps(input_dict, indent=2, ensure_ascii=False)

    async def _call(prompt: str) -> dict:
        return await client.generate_json(
            system_prompt=FRAME_ENRICHER_SYSTEM_PROMPT,
            prompt=prompt,
            schema=FRAME_ENRICHER_RESPONSE_SCHEMA,
            model=FRAME_ENRICHER_MODEL,
            temperature=FRAME_ENRICHER_TEMPERATURE,
            max_tokens=FRAME_ENRICHER_MAX_TOKENS,
            cache_key=FRAME_ENRICHER_CACHE_KEY,
            task_hint="frame_enrichment",
            schema_name="frame_enrichment",
        )

    try:
        result = await _call(user_message)
        result["frame_id"] = frame_id

        missing = _empty_required_paths(result)
        if missing:
            # One targeted retry with the empty-field list spelled out for
            # the model. If it still comes back incomplete we return the
            # (partially) populated result + an `empty_fields` marker so
            # the caller can route it through continuity re-enrichment.
            logger.warning(
                "Frame %s: %d required field(s) empty after first pass — retrying: %s",
                frame_id,
                len(missing),
                ", ".join(missing),
            )
            retry_prompt = (
                user_message
                + "\n\n---\n"
                + "PRIOR RESPONSE HAD EMPTY REQUIRED FIELDS. Re-emit the "
                + "FULL JSON response with every required field non-empty. "
                + "Specifically, populate these paths with concrete values "
                + "(never an empty string): "
                + ", ".join(missing)
            )
            retry_result = await _call(retry_prompt)
            retry_result["frame_id"] = frame_id
            still_missing = _empty_required_paths(retry_result)
            if still_missing:
                retry_result["empty_fields"] = still_missing
                logger.error(
                    "Frame %s: retry still produced %d empty field(s): %s",
                    frame_id,
                    len(still_missing),
                    ", ".join(still_missing),
                )
            return retry_result
        return result

    except json.JSONDecodeError as e:
        logger.error("Frame %s: frame enricher returned invalid JSON — %s", frame_id, e)
        return {"frame_id": frame_id, "error": f"json_parse_error: {e}"}
    except Exception as e:
        logger.error("Frame %s: frame enricher API error — %s", frame_id, e)
        return {"frame_id": frame_id, "error": f"api_error: {e}"}


# Save the graph every N successful per-frame results OR K seconds,
# whichever comes first. Overridable via env for ops who want tighter
# durability (lower N) or less write churn (higher N). Every save fires
# `schedule_graph_snapshot_sync` to Supabase fire-and-forget, so
# incremental saves also land on the cloud snapshot without blocking.
_INCREMENTAL_SAVE_EVERY_N = max(1, int(os.environ.get("MORPHEUSWIRE_GRAPH_SAVE_EVERY_N", "10")))
_INCREMENTAL_SAVE_EVERY_SECONDS = max(5.0, float(os.environ.get("MORPHEUSWIRE_GRAPH_SAVE_EVERY_SECONDS", "30")))


async def frame_enricher_batch_enrich(
    inputs: list[dict],
    api_key: str,
    max_concurrent: int = 40,
    *,
    graph: "NarrativeGraph | None" = None,
    store: object | None = None,
) -> list[dict]:
    """Run all frame enrichment calls with a concurrency semaphore.

    Failures are captured per-frame and do not abort the batch.
    Returns results in the same order as inputs.

    Emits SUBSTAGE + per-frame ACTIVITY/CHECKPOINT markers so the worker
    UI shows a live "Enriching frame f_023/85 via Grok" instead of a
    static "Building the narrative graph" for the duration of the fan-out.

    When both ``graph`` and ``store`` are passed, each successful result is
    applied to the graph immediately and the graph is flushed to disk +
    Supabase every ``MORPHEUSWIRE_GRAPH_SAVE_EVERY_N`` frames (default 10)
    or every ``MORPHEUSWIRE_GRAPH_SAVE_EVERY_SECONDS`` seconds (default 30),
    whichever arrives first. Without the incremental path, the whole batch
    is applied + saved once at the end by the caller — which means a mid-
    batch worker crash loses every successful Grok response and they get
    re-billed on retry. With the incremental path, a crash loses at most
    the last N (or K seconds) of work.
    """
    from graph.progress_markers import emit_activity, emit_checkpoint, emit_substage

    total = len(inputs)
    semaphore = asyncio.Semaphore(max_concurrent)
    emit_substage(
        phase=2,
        stage="2b",
        label=f"Enriching {total} frame(s) via Grok",
    )

    completed = 0
    completed_lock = asyncio.Lock()
    incremental_save = graph is not None and store is not None
    save_state = {"unsaved": 0, "last_save_ts": time.time()}
    save_lock = asyncio.Lock()

    async def _maybe_save() -> None:
        if not incremental_save:
            return
        async with save_lock:
            now = time.time()
            if (
                save_state["unsaved"] >= _INCREMENTAL_SAVE_EVERY_N
                or (now - save_state["last_save_ts"]) >= _INCREMENTAL_SAVE_EVERY_SECONDS
            ) and save_state["unsaved"] > 0:
                try:
                    store.checkpoint(graph, reason="enrich_incremental")  # type: ignore[union-attr]
                    logger.info(
                        "Incremental graph save: %d frame(s) flushed after %ds",
                        save_state["unsaved"],
                        int(now - save_state["last_save_ts"]),
                    )
                    save_state["unsaved"] = 0
                    save_state["last_save_ts"] = now
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Incremental graph save failed (non-fatal): %s", exc)

    async def bounded_enrich(inp: dict) -> dict:
        nonlocal completed
        frame_id = str(inp.get("frame_id") or "frame")
        async with semaphore:
            emit_activity(
                kind="frame",
                id=frame_id,
                action="grok_enrich",
                done=completed,
                total=total,
            )
            started = time.time()
            try:
                result = await enrich_single_frame(inp, api_key)
            except Exception as exc:  # noqa: BLE001 — covered by per-frame error envelope below
                result = {"frame_id": frame_id, "error": f"unexpected_error: {exc}"}
            duration_ms = int((time.time() - started) * 1000)
            if "error" in result:
                status = "failed"
                error_type = str(result.get("error") or "").split(":", 1)[0] or "api_error"
            elif result.get("empty_fields"):
                status = "failed"
                error_type = "empty_required_fields"
            else:
                status = "succeeded"
                error_type = None
            emit_checkpoint(
                kind="frame",
                id=frame_id,
                status=status,
                action="grok_enrich",
                duration_ms=duration_ms,
                error_type=error_type,
            )
            async with completed_lock:
                completed += 1
            # Apply + bump save counter for successful results. The caller
            # still receives the full results list so end-of-batch
            # apply+save remains idempotent with the incremental path.
            if incremental_save and status == "succeeded":
                try:
                    apply_frame_enrichment(graph, result)  # type: ignore[arg-type]
                except Exception as exc:  # noqa: BLE001
                    logger.warning(
                        "Incremental apply failed for frame %s (will retry at end-of-batch): %s",
                        frame_id,
                        exc,
                    )
                else:
                    save_state["unsaved"] += 1
                    await _maybe_save()
            return result

    tasks = [bounded_enrich(inp) for inp in inputs]
    results = await asyncio.gather(*tasks, return_exceptions=False)
    # Final flush so the last (<N) results land even if the threshold
    # wasn't hit mid-flight. force=True stamps the sync timestamp even
    # if no net change since the last incremental flush.
    if incremental_save and save_state["unsaved"] > 0:
        try:
            store.checkpoint(graph, reason="enrich_final", force=True)  # type: ignore[union-attr]
            logger.info(
                "Final incremental graph save: %d tail frame(s) flushed",
                save_state["unsaved"],
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("Final incremental graph save failed: %s", exc)
    return list(results)


# ─── Apply Enrichment ─────────────────────────────────────────────────────────


def apply_frame_enrichment(graph: NarrativeGraph, result: dict) -> None:
    """Apply one frame enricher worker result to the graph in-place.

    Updates:
      - FrameNode: composition, environment, background, directing,
                   action_summary, emotional_arc, visual_flow_element
      - CastFrameState: all enriched fields
    """
    frame_id = result.get("frame_id")
    if not frame_id:
        logger.warning("Frame enricher result missing frame_id — skipping")
        return

    if "error" in result:
        logger.warning("Skipping frame %s due to enrichment error: %s", frame_id, result["error"])
        return

    frame = graph.frames.get(frame_id)
    if frame is None:
        logger.warning("Frame enricher result references unknown frame %s — skipping", frame_id)
        return

    provenance_source = next(
        (
            str(candidate).strip()
            for candidate in (
                getattr(frame, "source_text", ""),
                result.get("action_summary"),
                result.get("video_optimized_prompt_block"),
                getattr(frame, "narrative_beat", ""),
            )
            if str(candidate or "").strip()
        ),
        f"(frame_enricher prop state for {frame_id})",
    )

    def _ensure_prop_state_provenance(state: object) -> None:
        provenance = getattr(state, "provenance", None)
        if provenance is None:
            setattr(
                state,
                "provenance",
                Provenance(
                    source_prose_chunk=provenance_source,
                    generated_by="frame_enricher",
                ),
            )
            return
        if not str(getattr(provenance, "source_prose_chunk", "") or "").strip():
            provenance.source_prose_chunk = provenance_source
        if not str(getattr(provenance, "generated_by", "") or "").strip():
            provenance.generated_by = "frame_enricher"

    # ── Frame-level fields ─────────────────────────────────────────────────
    action_summary = _coerce_text_scalar(result.get("action_summary"))
    if action_summary:
        frame.action_summary = action_summary
    prompt_block = _coerce_text_scalar(result.get("video_optimized_prompt_block"))
    if prompt_block:
        frame.video_optimized_prompt_block = prompt_block

    emotional_arc = _coerce_enum_token(result.get("emotional_arc"))
    if emotional_arc:
        try:
            frame.emotional_arc = EmotionalArc(emotional_arc)
        except ValueError:
            logger.warning("Frame %s: invalid emotional_arc value '%s'", frame_id, emotional_arc)

    visual_flow_element = _coerce_text_scalar(result.get("visual_flow_element"))
    if visual_flow_element:
        frame.visual_flow_element = visual_flow_element

    # ── Composition ────────────────────────────────────────────────────────
    comp_data = result.get("composition")
    if comp_data and isinstance(comp_data, dict):
        comp = frame.composition
        for field in ("shot", "angle", "movement", "focus", "placement",
                      "grouping", "blocking", "transition", "rule"):
            val = _coerce_text_scalar(comp_data.get(field))
            if val:
                setattr(comp, field, val)

    # ── Environment ────────────────────────────────────────────────────────
    env_data = result.get("environment")
    if env_data and isinstance(env_data, dict):
        env = frame.environment

        lighting_data = env_data.get("lighting")
        if lighting_data and isinstance(lighting_data, dict):
            from .schema import LightingDirection, LightingQuality
            lt = env.lighting
            direction = _coerce_enum_token(lighting_data.get("direction"))
            if direction:
                try:
                    lt.direction = LightingDirection(direction)
                except ValueError:
                    logger.debug("Frame %s: unknown lighting direction '%s'", frame_id, direction)
            quality = _coerce_enum_token(lighting_data.get("quality"))
            if quality:
                try:
                    lt.quality = LightingQuality(quality)
                except ValueError:
                    logger.debug("Frame %s: unknown lighting quality '%s'", frame_id, quality)
            for field in ("color_temp", "motivated_source", "shadow_behavior"):
                val = _coerce_text_scalar(lighting_data.get(field))
                if val:
                    setattr(lt, field, val)

        atmo_data = env_data.get("atmosphere")
        if atmo_data and isinstance(atmo_data, dict):
            atmo = env.atmosphere
            for field in ("particles", "weather", "ambient_motion", "temperature_feel"):
                val = _coerce_text_scalar(atmo_data.get(field))
                if val:
                    setattr(atmo, field, val)

        materials = env_data.get("materials_present")
        if materials and isinstance(materials, list):
            env.materials_present = materials

        fg_objects = env_data.get("foreground_objects")
        if fg_objects and isinstance(fg_objects, list):
            env.foreground_objects = fg_objects

        midground_detail = _coerce_text_scalar(env_data.get("midground_detail"))
        if midground_detail:
            env.midground_detail = midground_detail

        background_depth = _coerce_text_scalar(env_data.get("background_depth"))
        if background_depth:
            env.background_depth = background_depth

    # ── Background ─────────────────────────────────────────────────────────
    bg_data = result.get("background")
    if bg_data and isinstance(bg_data, dict):
        bg = frame.background
        for field in ("background_action", "background_sound", "background_music"):
            val = _coerce_text_scalar(bg_data.get(field))
            if val:
                setattr(bg, field, val)
        depth_layers = bg_data.get("depth_layers")
        if depth_layers and isinstance(depth_layers, list):
            bg.depth_layers = depth_layers

    # ── Directing ──────────────────────────────────────────────────────────
    dir_data = result.get("directing")
    if dir_data and isinstance(dir_data, dict):
        dr = frame.directing
        for field in (
            "dramatic_purpose", "beat_turn", "pov_owner", "camera_motivation",
            "viewer_knowledge_delta", "power_dynamic", "tension_source",
            "movement_motivation", "movement_path", "reaction_target", "background_life",
        ):
            val = _coerce_text_scalar(dir_data.get(field))
            if val:
                setattr(dr, field, val)

    # ── Cast states ────────────────────────────────────────────────────────
    cast_states_data = result.get("cast_states", [])
    for cs_data in cast_states_data:
        if not isinstance(cs_data, dict):
            continue
        cast_id = cs_data.get("cast_id")
        if not cast_id:
            continue
        state_key = f"{cast_id}@{frame_id}"
        state = graph.cast_frame_states.get(state_key)
        if state is None:
            logger.warning(
                "Frame %s: no CastFrameState for %s — skipping cast enrichment (cast_id mismatch?)",
                frame_id,
                cast_id,
            )
            continue

        # Scalar fields
        for field in (
            "screen_position", "looking_at", "emotion",
            "facing_direction", "action", "eye_direction",
            "clothing_state", "hair_state", "injury",
        ):
            val = _coerce_text_scalar(cs_data.get(field))
            if val is not None:
                setattr(state, field, val)

        emotion_intensity = _coerce_float_scalar(cs_data.get("emotion_intensity"))
        if emotion_intensity is not None:
            state.emotion_intensity = emotion_intensity

        # Posture (enum)
        posture = _coerce_enum_token(cs_data.get("posture"))
        if posture:
            from .schema import Posture
            try:
                state.posture = Posture(posture)
            except ValueError:
                logger.debug("Frame %s / %s: unknown posture '%s'", frame_id, cast_id, posture)

        # CastFrameRole (enum)
        frame_role = _coerce_enum_token(cs_data.get("frame_role"))
        if frame_role:
            from .schema import CastFrameRole
            try:
                state.frame_role = CastFrameRole(frame_role)
            except ValueError:
                logger.debug("Frame %s / %s: unknown frame_role '%s'", frame_id, cast_id, frame_role)

        # List fields
        if isinstance(cs_data.get("props_held"), list):
            state.props_held = cs_data["props_held"]
        if isinstance(cs_data.get("props_interacted"), list):
            state.props_interacted = cs_data["props_interacted"]
        if isinstance(cs_data.get("delta_fields"), list):
            state.delta_fields = cs_data["delta_fields"]

        # prop_relations: map of prop_id -> PropRelation verb. Mirror
        # of PropFrameState.interacting_cast[cast_id]. We accept the
        # map as-is; the prop_states pass below fills in the reverse
        # mapping so both sides stay consistent.
        if isinstance(cs_data.get("prop_relations"), dict):
            # Strip any non-string values defensively — the JSON schema
            # pins values to string but the JSON decoder could surface
            # something odd if the model emits numbers by mistake.
            relations = {
                str(k): str(v)
                for k, v in cs_data["prop_relations"].items()
                if k and v is not None
            }
            state.prop_relations = relations

    # ── Prop states ─────────────────────────────────────────────────────────
    # Import locally to avoid circular imports at module load — the
    # schema module imports back into graph.api in some paths.
    from .schema import PropFrameRole, PropFrameState

    prop_states_data = result.get("prop_states", [])
    for ps_data in prop_states_data:
        if not isinstance(ps_data, dict):
            continue
        prop_id = ps_data.get("prop_id")
        if not prop_id:
            continue
        key = f"{prop_id}@{frame_id}"
        existing = graph.prop_frame_states.get(key)
        if existing is None:
            existing = PropFrameState(prop_id=prop_id, frame_id=frame_id)
            graph.prop_frame_states[key] = existing
        _ensure_prop_state_provenance(existing)

        # Scalar fields
        for field in (
            "screen_position",
            "condition",
            "condition_detail",
            "holder_cast_id",
            "spatial_position",
            "visibility",
            "size_hint",
        ):
            val = _coerce_text_scalar(ps_data.get(field))
            if val is not None:
                setattr(existing, field, val)

        # frame_role enum
        frame_role = _coerce_enum_token(ps_data.get("frame_role"))
        if frame_role:
            try:
                existing.frame_role = PropFrameRole(frame_role)
            except ValueError:
                logger.debug(
                    "Frame %s / %s: unknown prop frame_role '%s'",
                    frame_id, prop_id, frame_role,
                )

        # interacting_cast map — mirror of each cast's prop_relations
        # entry for this prop_id.
        interacting_raw = ps_data.get("interacting_cast")
        if isinstance(interacting_raw, dict):
            interacting = {
                str(k): str(v)
                for k, v in interacting_raw.items()
                if k and v is not None
            }
            existing.interacting_cast = interacting
            # Sync forward: ensure every cast listed here also has a
            # matching prop_relations[prop_id] entry on its
            # CastFrameState. The enricher SHOULD emit both sides but
            # this guards against drift when the model skips one map.
            for cast_id, relation in interacting.items():
                cast_key = f"{cast_id}@{frame_id}"
                cast_state = graph.cast_frame_states.get(cast_key)
                if cast_state is None:
                    continue
                if cast_state.prop_relations.get(prop_id) != relation:
                    cast_state.prop_relations[prop_id] = relation

        if isinstance(ps_data.get("delta_fields"), list):
            existing.delta_fields = ps_data["delta_fields"]

    # ── Bidirectional mirror: every cast.prop_relations entry needs a
    #    matching prop_frame_state.interacting_cast entry. The enricher
    #    emits both sides but handle the case where it only filled
    #    prop_relations — upsert a minimal PropFrameState so downstream
    #    reads don't have to check two places.
    for cs_data in cast_states_data:
        if not isinstance(cs_data, dict):
            continue
        cast_id = cs_data.get("cast_id")
        relations = cs_data.get("prop_relations") or {}
        if not cast_id or not isinstance(relations, dict):
            continue
        for prop_id, relation in relations.items():
            if not prop_id or not relation:
                continue
            key = f"{prop_id}@{frame_id}"
            existing = graph.prop_frame_states.get(key)
            if existing is None:
                existing = PropFrameState(prop_id=prop_id, frame_id=frame_id)
                graph.prop_frame_states[key] = existing
            _ensure_prop_state_provenance(existing)
            if existing.interacting_cast.get(cast_id) != relation:
                existing.interacting_cast[cast_id] = str(relation)

    apply_position_block_tokens(graph, frame_id)


# ─── Staging Smoothing Pass ──────────────────────────────────────────────────
# Runs AFTER every parallel frame-enricher worker returns and
# apply_frame_enrichment has written per-cast screen_position / looking_at /
# facing_direction into graph.cast_frame_states. The enricher is dispatched
# one-frame-at-a-time in a ThreadPoolExecutor, so inter-worker drift is a
# real failure mode: f_002's worker might write kid=frame_left while
# f_003's worker independently writes kid=frame_center even though both
# see the same (now=start, heading_to=mid) anchor. Without this pass the
# scene reads as a sequence of independently-guessed stills instead of
# continuous motion.
#
# Design goals (from the B-author discussion):
# 1. Beats remain GUIDELINES — we don't overwrite every frame with the
#    nearest beat's position. That would collapse the LLM's authored
#    motion back into three static shots.
# 2. Frame-to-frame locality is enforced — a screen_position can move at
#    most one step on the ladder between consecutive frames of the same
#    scene unless the cast state is a motivated move (_is_motivated_move).
# 3. Violators get snapped TOWARD the previous frame, not to the nearest
#    beat. This preserves the LLM's choice of "which direction am I
#    heading" while killing the teleport.

_STAGING_POSITION_LADDER: tuple[str, ...] = (
    "frame_left",
    "frame_left_third",
    "frame_center",
    "frame_right_third",
    "frame_right",
)

_FACING_DIRECTION_LADDER: tuple[str, ...] = (
    "away",
    "profile_left",
    "three_quarter_left",
    "toward_camera",
    "three_quarter_right",
    "profile_right",
)


def _ladder_index(value: Optional[str]) -> Optional[int]:
    if not value:
        return None
    try:
        return _STAGING_POSITION_LADDER.index(value)
    except ValueError:
        return None


def _nudge_toward(current_pos: str, target_idx: int) -> str:
    """Move current_pos ONE ladder step toward target_idx. Returns current
    unchanged if already within one step or not on the ladder."""
    cur_idx = _ladder_index(current_pos)
    if cur_idx is None:
        return current_pos
    if target_idx == cur_idx:
        return current_pos
    step = 1 if target_idx > cur_idx else -1
    return _STAGING_POSITION_LADDER[cur_idx + step]


def _facing_ladder_index(value: Optional[str]) -> Optional[int]:
    if not value:
        return None
    try:
        return _FACING_DIRECTION_LADDER.index(value)
    except ValueError:
        return None


def _facing_ladder_distance(a: Optional[str], b: Optional[str]) -> Optional[int]:
    a_idx = _facing_ladder_index(a)
    b_idx = _facing_ladder_index(b)
    if a_idx is None or b_idx is None:
        return None
    size = len(_FACING_DIRECTION_LADDER)
    clockwise = (b_idx - a_idx) % size
    counter_clockwise = (a_idx - b_idx) % size
    return min(clockwise, counter_clockwise)


def _nudge_facing_toward(current_face: str, target_idx: int) -> str:
    """Move current_face one circular ladder step toward target_idx."""
    cur_idx = _facing_ladder_index(current_face)
    if cur_idx is None:
        return current_face
    if target_idx == cur_idx:
        return current_face
    size = len(_FACING_DIRECTION_LADDER)
    clockwise = (target_idx - cur_idx) % size
    counter_clockwise = (cur_idx - target_idx) % size
    step = 1 if clockwise <= counter_clockwise else -1
    return _FACING_DIRECTION_LADDER[(cur_idx + step) % size]


_LIGHTING_CHANGE_WORDS = {
    "backlight",
    "blackout",
    "bright",
    "candle",
    "dark",
    "darker",
    "dim",
    "dims",
    "dusk",
    "flare",
    "flares",
    "flash",
    "flashes",
    "flicker",
    "flickers",
    "glare",
    "glint",
    "glow",
    "glows",
    "golden",
    "lamp",
    "lantern",
    "light",
    "lights",
    "lit",
    "moon",
    "neon",
    "shadow",
    "shadows",
    "silhouette",
    "spotlight",
    "strobe",
    "sun",
    "torch",
}


def _is_motivated_lighting_change(frame) -> bool:
    """Return True if frame text gives a reason for lighting to change."""
    lighting = getattr(getattr(frame, "environment", None), "lighting", None)
    text = " ".join(
        str(part or "")
        for part in (
            getattr(frame, "source_text", ""),
            getattr(frame, "narrative_beat", ""),
            getattr(frame, "action_summary", ""),
            getattr(getattr(frame, "background", None), "visible_description", ""),
            getattr(lighting, "motivated_source", ""),
            getattr(lighting, "shadow_behavior", ""),
        )
    ).lower()
    return any(word in text for word in _LIGHTING_CHANGE_WORDS)


def smooth_scene_staging(graph: NarrativeGraph) -> dict[str, int]:
    """Walk every scene in order and enforce frame-to-frame blocking locality.

    Returns a small stats dict:

        {
            "frames_inspected": N,
            "positions_corrected": M,
            "facings_corrected": K,
            "lighting_corrected": L,
        }

    which Phase 3b logs so we can tell whether the LLM did good work on
    its own or whether the smoother is shouldering most of the consistency
    load (signal for tuning the prompt).
    """
    # Local imports to avoid pulling continuity_validator at module load
    # time (would create a circular via schema re-exports on some layouts).
    from .continuity_validator import _is_motivated_move
    from .api import get_frame_cast_state_models

    frames_inspected = 0
    positions_corrected = 0
    facings_corrected = 0
    lighting_corrected = 0

    for scene_id, scene in graph.scenes.items():
        scene_frame_ids = list(getattr(scene, "frame_ids", []) or [])
        if len(scene_frame_ids) < 2:
            continue

        # Build the ordered per-cast position history as we walk the scene.
        # prev_pos[cast_id] = last-written screen_position for that cast.
        prev_pos: dict[str, str] = {}
        prev_facing: dict[str, str] = {}
        prev_lighting: Optional[dict[str, object]] = None

        for frame_id in scene_frame_ids:
            frames_inspected += 1
            frame = graph.frames.get(frame_id)
            if frame is not None:
                lighting = frame.environment.lighting
                camera_facing = _enum_value(frame.background.camera_facing)
                current_lighting = {
                    "location_id": frame.location_id,
                    "camera_facing": camera_facing,
                    "direction": lighting.direction,
                    "quality": lighting.quality,
                }
                if prev_lighting is None:
                    prev_lighting = current_lighting
                else:
                    same_view = (
                        prev_lighting.get("location_id") == frame.location_id
                        and prev_lighting.get("camera_facing") == camera_facing
                    )
                    direction_changed = (
                        lighting.direction
                        and prev_lighting.get("direction")
                        and lighting.direction != prev_lighting.get("direction")
                    )
                    quality_changed = (
                        lighting.quality
                        and prev_lighting.get("quality")
                        and lighting.quality != prev_lighting.get("quality")
                    )
                    if (
                        same_view
                        and (direction_changed or quality_changed)
                        and not _is_motivated_lighting_change(frame)
                    ):
                        if direction_changed:
                            lighting.direction = prev_lighting["direction"]
                        if quality_changed:
                            lighting.quality = prev_lighting["quality"]
                        lighting_corrected += 1
                    prev_lighting = {
                        "location_id": frame.location_id,
                        "camera_facing": camera_facing,
                        "direction": lighting.direction,
                        "quality": lighting.quality,
                    }

            cast_states = [
                cs for cs in get_frame_cast_state_models(graph, frame_id)
            ]
            for cs in cast_states:
                pos = cs.screen_position
                if pos:
                    last = prev_pos.get(cs.cast_id)
                    if last is None:
                        # First frame this cast appears in — anchor the history.
                        prev_pos[cs.cast_id] = pos
                    else:
                        # How far did screen_position move since the previous frame?
                        last_idx = _ladder_index(last)
                        cur_idx = _ladder_index(pos)
                        if last_idx is None or cur_idx is None:
                            # Off-ladder values (custom positions) — we can't
                            # measure ladder distance, so leave them alone.
                            prev_pos[cs.cast_id] = pos
                        else:
                            delta = abs(cur_idx - last_idx)
                            if delta <= 1 or _is_motivated_move(cs):
                                # Within one step, or an intentional move.
                                prev_pos[cs.cast_id] = pos
                            else:
                                # Unmotivated teleport. Snap ONE step toward the
                                # LLM's intended direction so we keep the motion
                                # vector but drop the jump distance.
                                nudged = _nudge_toward(last, cur_idx)
                                cs.screen_position = nudged
                                prev_pos[cs.cast_id] = nudged
                                positions_corrected += 1

                face = cs.facing_direction
                if not face:
                    continue

                last_face = prev_facing.get(cs.cast_id)
                if last_face is None:
                    prev_facing[cs.cast_id] = face
                    continue

                distance = _facing_ladder_distance(last_face, face)
                cur_face_idx = _facing_ladder_index(face)
                if distance is None or cur_face_idx is None:
                    prev_facing[cs.cast_id] = face
                    continue
                if distance <= 1:
                    prev_facing[cs.cast_id] = face
                    continue
                if _is_motivated_move(cs):
                    prev_facing[cs.cast_id] = face
                    continue

                nudged_face = _nudge_facing_toward(last_face, cur_face_idx)
                cs.facing_direction = nudged_face
                prev_facing[cs.cast_id] = nudged_face
                facings_corrected += 1

    return {
        "frames_inspected": frames_inspected,
        "positions_corrected": positions_corrected,
        "facings_corrected": facings_corrected,
        "lighting_corrected": lighting_corrected,
    }


# ─── Correction Re-Enrichment ────────────────────────────────────────────────

_CORRECTION_SYSTEM_PROMPT_SUFFIX = """

## CORRECTION MODE

The following correction(s) MUST be applied for this frame. Previous enrichment
produced values that violate continuity constraints. Fix ONLY the fields listed
below — do not change anything else.

{corrections}

Return the same JSON structure as normal, but with the corrected values applied.
"""


def _build_correction_block(frame_issues: list[dict]) -> str:
    """Format a list of per-frame issues into a correction instruction block."""
    lines = []
    for issue in frame_issues:
        what = issue.get("what") or issue.get("message", issue.get("check_name", "unknown"))
        lines.append(f"- CORRECTION REQUIRED: {what}")
    return "\n".join(lines)


async def re_enrich_single_frame(
    input_dict: dict,
    corrections: list[dict],
    api_key: str,
) -> dict:
    """Send one frame to the frame enricher with correction context injected into the system prompt."""
    frame_id = input_dict.get("frame_id", "unknown")
    client = _get_xai_client(api_key or os.environ.get("XAI_API_KEY", ""))

    correction_block = _build_correction_block(corrections)
    correction_system = FRAME_ENRICHER_SYSTEM_PROMPT + _CORRECTION_SYSTEM_PROMPT_SUFFIX.format(
        corrections=correction_block
    )
    correction_cache_key = build_prompt_cache_key(
        "frame-enricher-correction",
        correction_system,
    )

    user_message = json.dumps(input_dict, indent=2, ensure_ascii=False)

    try:
        result = await client.generate_json(
            system_prompt=correction_system,
            prompt=user_message,
            schema=FRAME_ENRICHER_RESPONSE_SCHEMA,
            model=FRAME_ENRICHER_MODEL,
            temperature=FRAME_ENRICHER_TEMPERATURE,
            max_tokens=FRAME_ENRICHER_MAX_TOKENS,
            cache_key=correction_cache_key,
            task_hint="frame_enricher_correction",
            schema_name="frame_enrichment_correction",
        )
        result["frame_id"] = frame_id
        return result
    except json.JSONDecodeError as e:
        logger.error("Re-enrich frame %s: frame enricher returned invalid JSON — %s", frame_id, e)
        return {"frame_id": frame_id, "error": f"json_parse_error: {e}"}
    except Exception as e:
        logger.error("Re-enrich frame %s: frame enricher API error — %s", frame_id, e)
        return {"frame_id": frame_id, "error": f"api_error: {e}"}


async def re_enrich_frames(
    graph: NarrativeGraph,
    frame_issues: list[dict],
    api_key: str = "",
    max_concurrent: int = 40,
    *,
    store: object | None = None,
) -> list[dict]:
    """Re-enrich specific frames with correction context.

    For each frame_issue, builds a frame-enricher input that INCLUDES the issue
    description so the enricher knows what to correct:

        'CORRECTION REQUIRED: Previous enrichment placed cast_rafe at
         frame_right but staging anchor requires frame_left. Fix
         screen_position to match staging plan.'

    When ``store`` is passed, each successful correction is applied + saved
    every MORPHEUSWIRE_GRAPH_SAVE_EVERY_N frames (default 10) so a mid-
    re-enrichment crash loses at most N frames of work.

    Args:
        graph:        The NarrativeGraph (used to build per-frame inputs).
        frame_issues: List of issue dicts from validate_continuity() that have
                      needs_re_enrichment=True. Each dict must have at minimum:
                      {frame_id, check_name, what} (or 'message' as fallback).
        api_key:      XAI API key. Falls back to XAI_API_KEY env var.
        max_concurrent: Max parallel frame enricher calls.
        store:        Optional GraphStore for incremental persistence.

    Returns:
        List of enrichment result dicts (same format as frame_enricher_batch_enrich).
    """
    if not api_key:
        api_key = os.environ.get("XAI_API_KEY", "")

    # Group issues by frame_id
    issues_by_frame: dict[str, list[dict]] = {}
    for issue in frame_issues:
        fid = issue.get("frame_id")
        if fid:
            issues_by_frame.setdefault(fid, []).append(issue)

    if not issues_by_frame:
        return []

    # Build full inputs for all frames, then filter to only frames needing correction
    all_inputs = build_frame_enricher_inputs(graph)
    inputs_by_frame = {inp["frame_id"]: inp for inp in all_inputs}

    semaphore = asyncio.Semaphore(max_concurrent)

    async def bounded_re_enrich(frame_id: str, corrections: list[dict]) -> dict:
        inp = inputs_by_frame.get(frame_id)
        if inp is None:
            logger.warning("re_enrich_frames: no input found for frame %s — skipping", frame_id)
            return {"frame_id": frame_id, "error": "frame_not_in_graph"}
        async with semaphore:
            result = await re_enrich_single_frame(inp, corrections, api_key)
        # Frame recoveries save IMMEDIATELY. This is the "every self-made
        # fix persists" invariant — a recovered frame lands durably on
        # disk + Supabase before the next claim can roll it back. The
        # store.checkpoint call is fingerprint-gated, so per-frame saves
        # across a 40-concurrency fan-out are cheap when many frames
        # land close together (only one write per actual change).
        if store is not None and "error" not in result:
            try:
                apply_frame_enrichment(graph, result)
                store.checkpoint(graph, reason=f"frame_recovery:{frame_id}")  # type: ignore[union-attr]
            except Exception as exc:  # noqa: BLE001
                logger.warning("re_enrich incremental apply failed for %s: %s", frame_id, exc)
        return result

    tasks = [
        bounded_re_enrich(fid, corrections)
        for fid, corrections in issues_by_frame.items()
    ]
    results = await asyncio.gather(*tasks, return_exceptions=False)
    # Final force-flush stamps the sync timestamp even if all per-frame
    # checkpoints already caught the changes.
    if store is not None:
        try:
            store.checkpoint(graph, reason="re_enrich_final", force=True)  # type: ignore[union-attr]
        except Exception as exc:  # noqa: BLE001
            logger.warning("re_enrich_frames final save failed: %s", exc)
    return list(results)


# ─── Phase Runner ─────────────────────────────────────────────────────────────


def run_phase_3b(graph: NarrativeGraph, project_dir: Path, api_key: str) -> NarrativeGraph:
    """Dispatch parallel frame enricher workers for per-frame enrichment and save."""
    inputs = build_frame_enricher_inputs(graph)
    logger.info("Dispatching %d frame enricher workers (max_concurrent=20)...", len(inputs))

    results = asyncio.run(frame_enricher_batch_enrich(inputs, api_key, max_concurrent=20))

    successes = 0
    failures = 0
    for result in results:
        if "error" in result:
            failures += 1
        else:
            apply_frame_enrichment(graph, result)
            successes += 1

    logger.info("Frame enrichment complete: %d succeeded, %d failed", successes, failures)

    assigned_tags = assign_deterministic_cinematic_tags(graph)
    if assigned_tags:
        logger.info("Assigned %d deterministic cinematic tag(s)", assigned_tags)

    store = GraphStore(project_dir)
    store.save(graph)
    return graph


# ─── CLI Entrypoint ───────────────────────────────────────────────────────────


def main() -> None:
    import argparse

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s  %(levelname)-8s  %(message)s",
        datefmt="%H:%M:%S",
    )

    parser = argparse.ArgumentParser(
        description="Run frame-enricher per-frame enrichment (Step 3b) on an existing NarrativeGraph."
    )
    parser.add_argument(
        "--project-dir",
        required=True,
        help="Path to the project directory (must contain graph/narrative_graph.json)",
    )
    parser.add_argument(
        "--api-key",
        default=None,
        help="xAI API key. Defaults to XAI_API_KEY env var.",
    )
    parser.add_argument(
        "--max-concurrent",
        type=int,
        default=20,
        help="Max concurrent frame enricher API calls (default: 20)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Build inputs and print them without calling the API",
    )
    args = parser.parse_args()

    project_dir = Path(args.project_dir).resolve()
    api_key = args.api_key or os.environ.get("XAI_API_KEY", "")

    if not api_key and not args.dry_run:
        logger.error("No API key provided. Set XAI_API_KEY or pass --api-key")
        sys.exit(1)

    store = GraphStore(project_dir)
    if not store.exists():
        logger.error("No graph found at %s", store.graph_path)
        sys.exit(1)

    graph = store.load()
    logger.info("Loaded graph: %d frames, %d cast members", len(graph.frames), len(graph.cast))

    inputs = build_frame_enricher_inputs(graph)
    logger.info("Built %d frame inputs", len(inputs))

    if args.dry_run:
        print(json.dumps(inputs, indent=2, ensure_ascii=False))
        return

    results = asyncio.run(
        frame_enricher_batch_enrich(inputs, api_key, max_concurrent=args.max_concurrent)
    )

    successes = 0
    failures = 0
    for result in results:
        if "error" in result:
            logger.warning("Frame %s failed: %s", result.get("frame_id"), result["error"])
            failures += 1
        else:
            apply_frame_enrichment(graph, result)
            successes += 1

    logger.info("Enrichment complete: %d/%d frames succeeded", successes, len(inputs))

    assigned_tags = assign_deterministic_cinematic_tags(graph)
    if assigned_tags:
        logger.info("Assigned %d deterministic cinematic tag(s)", assigned_tags)

    saved_path = store.save(graph)
    logger.info("Graph saved → %s", saved_path)

    if failures:
        sys.exit(1)

if __name__ == "__main__":
    main()
