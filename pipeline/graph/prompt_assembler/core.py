"""
Prompt Assembler — Deterministic graph → prompt construction
=============================================================

Builds image generation prompts and video motion prompts directly
from structured FrameNode / PromptNode graph data. No LLM involved.

Image prompts consume FrameNode visual fields only. Dialogue, SFX, and
atmospheric audio stay out of Phase 5 frame generation. Video prompts consume
FrameNode dialogue/audio fields plus VideoPromptNode-compatible runtime state.

Video prompt note: prompts are preserved in full. action_summary should still
carry the most important environmental context because it leads the prompt and
helps downstream refiners/generators prioritize the right beat.
"""

from __future__ import annotations

import json
import logging
import math
import os
import re
from pathlib import Path
from typing import Any, Mapping, Optional

from pipeline.graph.schema import (
    NarrativeGraph, FrameNode, FrameCastVisible, CastNode,
    LocationNode, FramePropVisible,
    Posture, EmotionalArc,
    FramePromptNode,
    resolve_cast_state_tag,
)
from pipeline.graph.frame_dialogue import (
    dialogue_records_by_id,
    frame_dialogue_ids,
    frame_dialogue_records,
)
from pipeline.graph.reference_collector import (
    ReferenceImageCollector,
    cast_bible_snapshot_for_frame,
    resolve_cast_state_reference_path,
)
from pipeline.graph.directional import resolve_directional_view
from pipeline.graph.subject_count import effective_rendered_cast_ids

from pipeline.graph.store import GraphStore
from core.morpheuswire_contracts import normalize_creative_freedom_tier
from core.telemetry import current_run_id
from media.paths import (
    cast_age_identity_path,
    cast_composite_path,
    frame_image_path,
    location_primary_path,
    prop_image_path,
    prop_variant_path,
)

logger = logging.getLogger("graph.prompt_assembler")


# ═══════════════════════════════════════════════════════════════════════════════
# LOOKUP TABLES
# ═══════════════════════════════════════════════════════════════════════════════

# Media style → style prefix. Canonical table lives in pipeline.media_style
# so every image lane (graph assembler, ensemble runtime, grid builders,
# cover generator, agent skills) resolves the same prefix text; re-exported
# here for the existing import surface.
from pipeline.media_style import MEDIA_STYLE_PREFIX, resolve_media_style_prefix  # noqa: E402

# Media style → kinetic motion physics hint for video lead lines.
# Injected as a 2-3 word constraint so motion physics survive style_prefix omission in video.
KINETIC_STYLE_HINT: dict[str, str] = {
    # Live-action variants
    "live_action":        "Motion physics: live-action",
    "live_retro_grain":   "Motion physics: live-action",
    "chiaroscuro_live":   "Motion physics: live-action",
    "live_soft_light":    "Motion physics: live-action",
    "live_clear":         "Motion physics: live-action",
    # Anime-cel variants
    "anime":              "Motion physics: anime-cel",
    "anime_cel":          "Motion physics: anime-cel",
    "new_digital_anime":  "Motion physics: anime-cel",
    "chiaroscuro_anime":  "Motion physics: anime-cel",
    "black_ink_anime":    "Motion physics: anime-cel",
    # 3D render variants
    "3d_render":          "Motion physics: 3d-render",
    "chiaroscuro_3d":     "Motion physics: 3d-render",
    # Stop-motion and drawn 2D variants
    "claymation":         "Motion physics: stop-motion",
    "2d_animation":       "Motion physics: 2d-cel",
    "western_comic":      "Motion physics: 2d-cel",
}

# Native runtime floor/ceiling for grok-video clips.
#
# Stage 2 authors `suggested_duration` as the direct video duration for the
# frame's rise/resolve action. Grok R2V supports 1-10s, so keep the runtime
# floor aligned with that authored contract.
MIN_VIDEO_DURATION_SECONDS = 1
MAX_VIDEO_DURATION_SECONDS = 10
def _frame_beat_id(frame: dict | object) -> str:
    """Return canonical beat id while accepting legacy frame payloads."""
    if isinstance(frame, dict):
        return str(frame.get("beat_id") or frame.get("parent_beat_id") or frame.get("scene_id") or "")
    return str(getattr(frame, "beat_id", "") or getattr(frame, "parent_beat_id", "") or getattr(frame, "scene_id", "") or "")


DIALOGUE_SHOT_COMPOSITION_LIBRARY = {
    "speaker_sync": {
        "label": "speaker sync",
        "image_rule": "Keep the active speaker dominant and fully readable; the listener can stay secondary or partial, but eyelines and geography must stay locked.",
        "video_rule": "Let expression, breath, and small hand behavior carry the line. Do not restage the room. Preserve staging and vary only crop, angle, or a gentle push.",
        "duration_weight": 1.35,
        "padding_weight": 0.75,
    },
    "listener_reaction": {
        "label": "listener reaction",
        "image_rule": "Hold on the listener's response while dialogue continues under the shot. The speaker can fall off-camera or remain only as soft partial coverage.",
        "video_rule": "Treat this as a reaction hold: tiny eye shifts, breath, and posture changes only. Do not restage the room.",
        "duration_weight": 1.0,
        "padding_weight": 0.45,
    },
    "prelap_entry": {
        "label": "prelap entry",
        "image_rule": "The voice can begin before the speaker becomes the visual focus. Frame the receiver or space so the upcoming line feels motivated without a hard staging reset.",
        "video_rule": "Use this as the dialogue lead-in. Keep motion minimal and let the audio cue pull the shot into the next angle.",
        "duration_weight": 0.8,
        "padding_weight": 0.35,
    },
    "carryover_tail": {
        "label": "carryover tail",
        "image_rule": "Let the spoken line finish over aftermath or reaction coverage. Preserve the established blocking and avoid introducing a new visual idea.",
        "video_rule": "Use a restrained hold so the end of the line lands cleanly before the cut.",
        "duration_weight": 0.9,
        "padding_weight": 0.4,
    },
    "bridge_coverage": {
        "label": "bridge coverage",
        "image_rule": "Bridge between adjacent dialogue angles while holding the same cast positions, prop placement, and room geography.",
        "video_rule": "Do not restage the room. This clip should stitch the exchange together with minimal variation: one visual axis may change, but not the whole blocking plan.",
        "duration_weight": 1.05,
        "padding_weight": 0.5,
    },
}

# Dialogue env_medium → audio quality modifier for delivery instructions
ENV_MEDIUM_AUDIO = {
    "radio":     "transmitted through radio — static-filtered, compressed frequency",
    "comms":     "over communications channel — digital clarity with slight compression",
    "phone":     "through phone speaker — tinny, narrow frequency band",
    "muffled":   "muffled through barrier — dampened highs, reduced clarity",
    "intercom":  "over intercom — reverberant, speaker distortion",
    "whisper":   "whispered — breathy, minimal vocalization",
    "distant":   "distant — reduced volume, environmental reverb",
}

# Screen-space -> world-space direction mapping.
# Key: camera_facing direction. Value: {screen_side: world_direction}
#
# TWO vocabularies, deliberately kept apart. 'north' and 'south' are members of
# BOTH, so a shared table cannot be right for both: at 90 degrees north-right is
# 'east', at 60 degrees it is 'northeast'. Sharing the rows silently gave Story
# Atom frames the legacy answer for the two most common facings.
#
# Legacy 4-cardinal model, unchanged.
SPATIAL_WORLD_MAP = {
    'north': {'left': 'west',  'right': 'east',  'center': None, 'behind': 'north'},
    'south': {'left': 'east',  'right': 'west',  'center': None, 'behind': 'south'},
    'east':  {'left': 'north', 'right': 'south', 'center': None, 'behind': 'east'},
    'west':  {'left': 'south', 'right': 'north', 'center': None, 'behind': 'west'},
}

# Story Atom six-direction model (SIX_DIR_VIEW_KEYS) at 60-degree spacing:
# 'right' is the next sector clockwise, 'left' the next counter-clockwise, and
# 'behind' is depth into frame -- the facing itself, as in the legacy rows.
SIX_DIR_WORLD_MAP = {
    'northwest': {'left': 'southwest', 'right': 'north',     'center': None, 'behind': 'northwest'},
    'north':     {'left': 'northwest', 'right': 'northeast', 'center': None, 'behind': 'north'},
    'northeast': {'left': 'north',     'right': 'southeast', 'center': None, 'behind': 'northeast'},
    'southeast': {'left': 'northeast', 'right': 'south',     'center': None, 'behind': 'southeast'},
    'south':     {'left': 'southeast', 'right': 'southwest', 'center': None, 'behind': 'south'},
    'southwest': {'left': 'south',     'right': 'northwest', 'center': None, 'behind': 'southwest'},
}

# Emotion label → (facial_descriptors, body_descriptors)
EMOTION_EXPRESSION_MAP: dict[str, tuple[str, str]] = {
    "contemplative":       ("softened gaze, slightly furrowed brow, lips gently pressed",
                            "chin tilted slightly down, shoulders relaxed"),
    "fearful":             ("wide eyes, raised eyebrows, parted lips, visible tension in jaw",
                            "shoulders raised, body slightly recoiled"),
    "controlled_fury":     ("jaw clenched, eyes narrowed, nostrils flared, lips pressed into a thin line",
                            "spine rigid, hands tightly closed at sides"),
    "nervous":             ("darting eyes, lips slightly parted, faint tension around mouth corners",
                            "weight shifting, hands fidgeting or clasped"),
    "determined":          ("eyes steady and focused, jaw set, chin level",
                            "shoulders squared, posture upright and firm"),
    "grief":               ("eyes glistening, brow drawn inward, lower lip trembling",
                            "shoulders curved inward, head bowed slightly"),
    "restrained_anger":    ("jaw tight, eyes fixed and hard, expression deliberately neutral",
                            "stillness in the body suggesting coiled tension"),
    "serene":              ("eyes soft and half-lidded, gentle expression, relaxed mouth",
                            "shoulders dropped, body loose and unhurried"),
    "amused":              ("eyes crinkling at corners, lips curved in a subtle smile",
                            "slight tilt of the head, easy relaxed posture"),
    "suspicious":          ("eyes narrowed, one brow slightly raised, mouth faintly drawn",
                            "head tilted back marginally, weight balanced and watchful"),
    "desperate":           ("eyes wide and urgent, brow creased, mouth open with tension",
                            "leaning forward, hands outstretched or pressed to chest"),
    "hopeful":             ("eyes wide and bright, soft upturn at the mouth corners",
                            "chin lifted slightly, posture open and forward-leaning"),
    "resigned":            ("eyes downcast, expression flat and heavy, mouth slack",
                            "shoulders slumped, body weighted and still"),
    "bitter":              ("tight-lipped with a faint downward curl, eyes dull and hard",
                            "arms drawn inward, posture slightly withdrawn"),
    "defiant":             ("chin raised, eyes direct and unyielding, mouth set firm",
                            "stance wide, chest forward, arms loose but ready"),
    "vulnerable":          ("eyes exposed and searching, lips parted, brow softly raised",
                            "arms close to body, slight inward curve of the torso"),
    "conflicted":          ("eyes shifting, brow furrowed, mouth caught between expressions",
                            "body half-turned, weight undecided between directions"),
    "relieved":            ("eyes closing briefly, soft slack in the jaw, breath released",
                            "shoulders dropping, chest expanding with a slow exhale"),
    "awed":                ("eyes wide and still, mouth slightly open, expression suspended",
                            "body motionless, head tilted slightly upward"),
    "disgusted":           ("upper lip curling, nose wrinkling, eyes narrowing",
                            "head pulled back, body leaning away"),
    "ashamed":             ("eyes averted downward, cheeks flushed, chin tucked",
                            "shoulders curved forward, body turning inward"),
    "proud":               ("eyes bright and level, slight lift at the chin, quiet smile",
                            "spine tall, chest open, unhurried stillness"),
    "tender":              ("eyes soft and warm, faint smile, expression open and unhurried",
                            "body angled toward the subject, hands relaxed and near"),
    "playful":             ("eyes bright with mischief, lips quirked, expression light",
                            "loose easy posture, weight shifted to one side"),
    "melancholic":         ("eyes distant and liquid, expression quiet and aching",
                            "shoulders low, head inclined, breath slow"),
    "startled":            ("eyes snapping wide, eyebrows shooting up, breath caught",
                            "body jolting back, hands raised instinctively"),
    "wary":                ("eyes scanning, expression carefully neutral, jaw slightly set",
                            "weight on the balls of the feet, body coiled and alert"),
    "furious":             ("eyes blazing, brow slammed down, mouth open or bared",
                            "every muscle taut, body surging forward with force"),
    "joyful":              ("eyes bright and full, wide genuine smile, expression unguarded",
                            "body open and expansive, energy radiating outward"),
    "sorrowful":           ("eyes red-rimmed and wet, brow collapsed inward, mouth trembling",
                            "body folded inward, head bowed, breath ragged"),
    "longing":             ("eyes soft and faraway, lips gently parted, expression aching",
                            "body turned toward the absent subject, one hand drifting"),
    "confused":            ("brow furrowed, eyes searching, head tilted with uncertainty",
                            "slight pause in movement, hands hovering indecisively"),
    "embarrassed":         ("eyes quickly averted, cheeks and ears flushed, tight small smile",
                            "chin ducking, shoulders rising, body turning slightly away"),
    "quiet_determination": ("jaw level, eyes calm and fixed, breath controlled",
                            "spine straight, hands at rest, stillness that reads as resolve"),
    "bitter_amusement":    ("lips twisted in a humorless half-smile, eyes cold and knowing",
                            "head tilted, arms loosely crossed, an air of tired cynicism"),
}



# ═══════════════════════════════════════════════════════════════════════════════
# STYLE PREFIX RESOLUTION — Single authoritative source
# ═══════════════════════════════════════════════════════════════════════════════


def _resolve_style_prefix(graph: NarrativeGraph) -> str:
    """Resolve the media style prefix DETERMINISTICALLY.

    Priority chain (first non-empty wins):
    1. ProjectNode.media_style_prefix — set from onboarding_config.json, exact user selection
    2. MEDIA_STYLE_PREFIX lookup from ProjectNode.media_style
    3. Fallback to live_clear prefix

    NEVER uses VisualDirection.style_prefix — that field is LLM-authored and
    has historically produced wrong prefixes.

    Returns stripped prefix text (no trailing space) — join with an explicit
    separator when leading a prompt.
    """
    return resolve_media_style_prefix(
        graph.project.media_style_prefix,
        graph.project.media_style,
    )


# A photographic image model can fall back to anime/illustration priors when a
# live-action project contains fantastical or non-human cast. Keep the
# photoreal lock, but do not force non-human cast into human performers: animal,
# creature, and alien species records are first-class cast identities.
_LIVE_ACTION_GROUNDING_CLAUSE = (
    "LIVE-ACTION RENDER LOCK: depict as real photographed physical subjects in cinematic "
    "photorealism with natural lighting and lens depth. Honor every cast member's declared "
    "species and anatomy exactly; animal or non-human cast must remain species-accurate, not "
    "converted into a person or mascot suit unless the source explicitly says so. Realize "
    "fantastical traits as believable practical creature effects, makeup, prosthetics, fur, "
    "scales, feathers, skin, or wardrobe appropriate to that species. Absolutely not anime, "
    "not manga, not cel-shaded, not illustrated, not a cartoon, not a stylized 3D or CGI character."
)


def _is_live_action_style(graph: NarrativeGraph) -> bool:
    """True when the project's resolved style prefix is a live-action aesthetic.

    Reads the same resolved prefix the renderer uses, so a user-authored prefix
    is honored; anime/3D styles return False and never get the live-action lock.
    """
    prefix = _resolve_style_prefix(graph).strip().lower()
    return prefix.startswith("live action") or prefix.startswith("live-action")


def _live_action_grounding_clause(graph: NarrativeGraph) -> str:
    return _LIVE_ACTION_GROUNDING_CLAUSE if _is_live_action_style(graph) else ""


def _world_grounding_prompt(graph: NarrativeGraph) -> str:
    """Compact world context for reference prompts.

    Phase 4 prompts consume this when Stage 1 emits ///SETTING. Keep it
    short enough that it anchors period/culture without crowding out the
    entity's own visual description.
    """
    world = getattr(graph, "world", None)
    if world is None:
        return ""
    parts: list[str] = []
    for field in (
        "era",
        "culture",
        "technology_level",
        "world_description",
        "visuals",
        "architecture_style",
        "principles",
    ):
        value = str(getattr(world, field, "") or "").strip()
        if value:
            label = field.replace("_", " ")
            parts.append(f"{label}: {value}")
    if not parts:
        return ""
    text = "; ".join(parts)
    if len(text) > 420:
        text = text[:420].rsplit(" ", 1)[0] + "..."
    return f"World grounding: {text}."


_REFERENCE_WORLD_KEYS: dict[str, tuple[str, ...]] = {
    "cast": ("era",),
    # Location identity is authored on the graph/prompt node. Never infer it
    # from story-specific keywords in an id or name.
    "location": ("era", "technology_level", "architecture_style"),
    "prop": ("era", "technology_level"),
    # Frame renders receive only visual/technology/set context. These fields
    # constrain palette and material plausibility without adding subjects.
    # architecture_style stays location-scoped so it cannot overwrite a
    # frame's explicitly selected set.
    "frame": ("visuals", "technology_level", "architecture_style"),
}


def _location_world_grounding(
    graph: NarrativeGraph,
    location_id: str,
    loc: object | None = None,
    prompt_node: object | None = None,
) -> str:
    """Build a project-agnostic world lock from authored location fields."""

    del location_id  # identity is carried by the authored node, never keyword rules
    world = getattr(graph, "world", None)
    node_fields = getattr(prompt_node, "world_fields", {}) if prompt_node else {}
    if not isinstance(node_fields, dict):
        node_fields = {}
    parts: list[str] = []
    for key in (
        "era",
        "culture",
        "technology_level",
        "architecture_style",
        "world_description",
    ):
        value = str(
            (getattr(loc, key, "") if loc is not None else "")
            or node_fields.get(key)
            or (getattr(world, key, "") if world is not None else "")
            or ""
        ).strip()
        if value:
            parts.append(f"{key.replace('_', ' ')}: {value}")
    return "; ".join(parts)


def _reference_world_fields(
    graph: NarrativeGraph,
    category: str,
    prompt_node: object | None = None,
) -> dict[str, str]:
    """Category-specific prompt context for reference assets.

    Cast references get only the era from WorldContext. Location fields are
    authored data; no project-specific keyword classifier rewrites them.
    """

    keys = _REFERENCE_WORLD_KEYS.get(category, ())
    node_fields = getattr(prompt_node, "world_fields", {}) if prompt_node is not None else {}
    if not isinstance(node_fields, dict):
        node_fields = {}
    world = getattr(graph, "world", None)
    fields: dict[str, str] = {}
    for key in keys:
        value = str(node_fields.get(key) or getattr(world, key, "") or "").strip()
        if value:
            fields[key] = value

    media_style = str(getattr(graph.project, "media_style", "") or getattr(graph.visual, "media_style", "") or "").strip()
    style_prefix = _resolve_style_prefix(graph).strip()
    if media_style:
        fields["media_style"] = media_style
    if style_prefix:
        fields["style_prefix"] = style_prefix
    return fields


def _reference_world_prompt(
    graph: NarrativeGraph,
    category: str,
    prompt_node: object | None = None,
) -> str:
    fields = _reference_world_fields(graph, category, prompt_node)
    world_keys = _REFERENCE_WORLD_KEYS.get(category, ())
    parts = []
    for key in world_keys:
        value = fields.get(key, "")
        if value:
            parts.append(f"{key.replace('_', ' ')}: {value}")
    return "; ".join(parts)


def _infer_location_template_type(prompt_text: str) -> str:
    lowered = (prompt_text or "").lower()
    interior_tokens = (
        "interior", "room", "chamber", "hall", "corridor", "office", "bedroom",
        "kitchen", "lab", "laboratory", "shop", "store", "temple room", "courtroom",
    )
    exterior_tokens = (
        "exterior", "outdoor", "street", "road", "forest", "garden", "courtyard",
        "rooftop", "sky", "field", "quarry", "shore", "river", "mountain",
    )
    if any(token in lowered for token in interior_tokens):
        return "interior"
    if any(token in lowered for token in exterior_tokens):
        return "exterior"
    return "exterior"


def _frame_uses_six_dir_facing(frame: Any) -> bool:
    """Whether this frame's camera_facing came from the Story Atom six-dir edge.

    The edge sets camera.facing_direction / facing_view; a legacy frame has
    neither, and its camera_facing is a 90-degree cardinal.
    """
    camera = getattr(frame, "camera", None)
    if camera is None:
        return False
    for attr in ("facing_view", "facing_direction"):
        if str(getattr(camera, attr, "") or "").strip():
            return True
    return False


def _directional_engine_on() -> bool:
    """Whether 3D geometry work may run (see graph.directional)."""
    try:
        from pipeline.graph.directional import directional_engine_enabled

        return bool(directional_engine_enabled())
    except Exception:  # noqa: BLE001 - gate must never break assembly
        return False


def _resolve_world_position(
    camera_facing: str,
    screen_position: str,
    *,
    six_dir: bool = False,
) -> Optional[str]:
    """Derive world-space cardinal direction from camera facing + screen position.

    Args:
        camera_facing: e.g. 'east', 'camera_facing_north', 'West', or any of
            the six-direction keys ('northeast', 'southwest', ...).
        screen_position: e.g. 'frame_left', 'foreground_right', 'background_center'
        six_dir: read the facing in the Story Atom 60-degree vocabulary rather
            than the legacy 90-degree one. Matters for 'north'/'south', which
            belong to both: north-right is 'east' at 90 degrees but 'northeast'
            at 60.

    Returns:
        World-space direction string, or None when the facing or the screen side
        is unknown. The result is six-dir aware: a diagonal facing yields a
        diagonal world direction ('northeast'/'southeast'/'southwest'/
        'northwest'), so callers must not assume a strictly cardinal answer.
    """
    if not camera_facing or not screen_position:
        return None

    # Normalize camera_facing: lowercase, strip prefix
    facing = camera_facing.lower().strip()
    if facing.startswith("camera_facing_"):
        facing = facing[len("camera_facing_"):]

    # Parse screen side from position value
    pos = screen_position.lower()
    if "left" in pos:
        side = "left"
    elif "right" in pos:
        side = "right"
    else:
        side = "center"

    # Six-dir frames use the 60-degree table; anything only the other table
    # knows still resolves, so an unusual facing never silently drops to None.
    primary = SIX_DIR_WORLD_MAP if six_dir else SPATIAL_WORLD_MAP
    fallback = SPATIAL_WORLD_MAP if six_dir else SIX_DIR_WORLD_MAP
    mapping = primary.get(facing) or fallback.get(facing)
    if not mapping:
        return None
    return mapping.get(side)


# ═══════════════════════════════════════════════════════════════════════════════
# EXPRESSION RESOLUTION
# ═══════════════════════════════════════════════════════════════════════════════


def _resolve_expression(emotion: str, intensity: float = 0.5) -> str:
    """Translate an emotion label into concrete facial/body descriptors.

    Intensity bands:
      <0.4  → 'subtle ' + facial only
      0.4–0.7 → facial only
      >0.7  → facial + body combined

    Fuzzy fallback: splits on underscore and tries partial matches before
    returning the raw label unchanged.
    """
    if not emotion:
        return emotion

    key = emotion.lower().strip()

    # Direct lookup
    entry = EMOTION_EXPRESSION_MAP.get(key)

    # Fuzzy lookup if not found
    if entry is None:
        words = key.split("_")
        # Try individual words first
        for w in words:
            entry = EMOTION_EXPRESSION_MAP.get(w)
            if entry:
                break
        # Try partial substring match if still nothing
        if entry is None:
            for map_key, val in EMOTION_EXPRESSION_MAP.items():
                if key in map_key or map_key in key:
                    entry = val
                    break

    # Graceful fallback — return raw label
    if entry is None:
        return emotion

    facial, body = entry

    if intensity < 0.4:
        return f"subtle {facial}"
    elif intensity <= 0.7:
        return facial
    else:
        return f"{facial}, {body}"


def _compact_text(value: str | None) -> str:
    """Collapse whitespace in a free-text field."""
    if not value:
        return ""
    return " ".join(str(value).split())


def _compact_prompt_value(value: object) -> str:
    """Collapse prompt field values while rendering enum values cleanly."""
    if value is None:
        return ""
    if hasattr(value, "value"):
        value = getattr(value, "value")
    return _compact_text(str(value or ""))


SIZE_PRESET_MAP = {
    "16:9": "landscape_16_9",
    "9:16": "portrait_9_16",
    "4:3": "landscape_4_3",
    "3:2": "landscape_3_2",
    "1:1": "square_hd",
}


def _format_section(title: str, lines: list[str]) -> str:
    cleaned = [_compact_text(line) for line in lines if _compact_text(line)]
    if not cleaned:
        return ""
    return f"{title}:\n" + "\n".join(f"- {line}" for line in cleaned)


def _shot_description_lines(packet) -> list[str]:
    return [getattr(packet, "shot_description", "")]


_PURE_BLACK_TOKENS = (
    "pure black",
    "black screen",
    "cuts abruptly to pure black",
    "fade to black",
    "fades to black",
    "fades fully to black",
    "image fades to black",
)
_LOADING_WHEEL_TOKENS = (
    "loading wheel",
    "loading spinner",
    "spinner on black",
)
_SCREEN_MEDIATED_TOKENS = (
    "screen within screen",
    "laptop screen",
    "video feed",
    "virtual window",
    "camera on",
    "camera off",
    "chat explodes",
    "inset video",
)
_HAND_ACTION_TOKENS = (
    "hand",
    "hands",
    "finger",
    "fingers",
    "thumb",
    "forefinger",
)
_HAND_MANIPULATION_TOKENS = (
    "driven",
    "grinding",
    "crushing",
    "probe",
    "probing",
    "extract",
    "lifted",
    "dropped",
)
_OBJECT_MACRO_TOKENS = (
    "cutting board",
    "bowl",
    "cherries",
    "cherry",
    "mortar",
    "pestle",
    "splatter",
    "powder",
    "pit",
    "pulp",
)
_LANDSCAPE_TRANSITION_TOKENS = (
    "sunset",
    "horizon",
    "canyon",
    "sky",
    "landscape",
)
_TITLE_CARD_TOKENS = (
    "title card",
    "burns brightly",
    "screen suddenly flashes",
    "flashes with a bold title card",
)
_SINGLE_SUBJECT_DIRECTIVE_TOKENS = (
    "single person",
    "single speaker",
    "isolated framing",
    "clean single",
    "single_subject",
)
_PROFILE_TWO_SHOT_TOKENS = (
    "profile 50/50",
    "profile view",
    "facing each other",
    "frame split evenly",
)


def _frame_text(frame) -> str:
    parts = [
        frame.get("narrative_beat", "") if isinstance(frame, dict) else getattr(frame, "narrative_beat", ""),
        frame.get("action_summary", "") if isinstance(frame, dict) else getattr(frame, "action_summary", ""),
        frame.get("source_text", "") if isinstance(frame, dict) else getattr(frame, "source_text", ""),
    ]
    return " ".join(_compact_text(str(part)) for part in parts if _compact_text(str(part))).lower()


def _classify_prompt_mode(packet, frame) -> str:
    text = _frame_text(frame)
    if any(token in text for token in _PURE_BLACK_TOKENS):
        return "pure_black"
    if any(token in text for token in _LOADING_WHEEL_TOKENS):
        return "loading_wheel"
    if any(token in text for token in _TITLE_CARD_TOKENS):
        return "title_card"
    if any(token in text for token in _SCREEN_MEDIATED_TOKENS):
        return "screen_presence"
    if not packet.visible_cast_ids and any(token in text for token in _HAND_ACTION_TOKENS):
        return "hand_object_action"
    if packet.subject_count == 0 and any(token in text for token in _OBJECT_MACRO_TOKENS):
        if any(token in text for token in _HAND_MANIPULATION_TOKENS):
            return "hand_object_action"
        return "object_macro"
    if packet.subject_count == 0 and any(token in text for token in _LANDSCAPE_TRANSITION_TOKENS):
        return "environment_transition"
    return "standard"


def _effective_subject_count(packet, mode: str) -> int:
    if packet.subject_count:
        return packet.subject_count
    if mode in {"screen_presence", "hand_object_action"}:
        return 1
    return 0


def _special_handling_lines(mode: str) -> list[str]:
    if mode == "pure_black":
        return [
            "This beat is an intentional authored blackout transition.",
            "Render a clean full-frame black screen only.",
            "No visible objects, no silhouettes, no gradients, no light leaks, and no film grain texture.",
        ]
    if mode == "loading_wheel":
        return [
            "This beat is a minimal UI-like transition card, not a cinematic scene.",
            "Render a single white loading spinner centered on pure black.",
            "No browser chrome, no window frame, no text, no logos, and no extra icons.",
        ]
    if mode == "screen_presence":
        return [
            "The visible person is mediated through the laptop or video-call screen.",
            "Keep the on-screen caller or listener visibly present rather than replacing the beat with a UI-only insert.",
        ]
    if mode == "title_card":
        return [
            "This beat is an authored graphic title-card insert, not a photographed room scene.",
            "Render only the intended slogan or title treatment from the beat description with clean bold typography.",
        ]
    if mode == "hand_object_action":
        return [
            "This beat is carried by anonymous hands and object interaction, not a full human portrait.",
            "If hands are visible, keep them anonymous and tightly framed; do not invent a face, torso, or extra people.",
        ]
    if mode == "object_macro":
        return [
            "This beat is carried by tightly framed objects, surfaces, and material detail rather than a human portrait.",
            "Keep the frame macro and tactile; do not introduce faces, bodies, or unrelated environment expansion.",
        ]
    if mode == "environment_transition":
        return [
            "This beat is a landscape or environmental transition with no visible human subject.",
            "Keep the frame focused on atmosphere, horizon, and place rather than introducing people or close-up objects.",
        ]
    return []


def _is_single_subject_dialogue_coverage(packet, mode: str) -> bool:
    if mode != "standard":
        return False
    if _effective_subject_count(packet, mode) != 1:
        return False
    if not packet.audio.dialogue_present:
        return False
    shot = _compact_text(getattr(packet, "shot_description", "")).lower()
    return any(
        token in shot
        for token in {"close_up", "medium_shot", "medium_close_up", "closeup", "close up", "medium shot"}
    )


def _is_group_cast_frame(packet, mode: str) -> bool:
    return mode == "standard" and _effective_subject_count(packet, mode) > 5


def _cast_name_tokens(graph: NarrativeGraph) -> set[str]:
    names: set[str] = set()
    for cast in graph.cast.values():
        name = _compact_text(getattr(cast, "name", "") or "")
        if name:
            names.add(name.lower())
    return names


def _line_name(line: str) -> str:
    return _compact_text((line or "").split("|", 1)[0].strip("- ").strip())


def _screen_position_rank(value: str) -> int:
    token = (value or "").strip().lower()
    order = {
        "frame_left_edge": 0,
        "frame_left": 1,
        "frame_left_third": 2,
        "frame_center_left": 3,
        "frame_center": 4,
        "frame_center_right": 5,
        "frame_right_third": 6,
        "frame_right": 7,
        "frame_right_edge": 8,
    }
    if token in order:
        return order[token]
    if "left" in token:
        return 1
    if "right" in token:
        return 7
    if "center" in token:
        return 4
    return 4


def _line_screen_position_rank(line: str) -> int:
    match = re.search(r"\|\s*at\s+([^|]+)", line or "", flags=re.IGNORECASE)
    if match:
        return _screen_position_rank(match.group(1))
    return 4


def _image_background_lines(
    graph: NarrativeGraph,
    packet,
    *,
    mode: str,
    single_subject_dialogue: bool,
) -> list[str]:
    lines = [
        line for line in packet.background
        if not _compact_text(line).lower().startswith("sound cue ")
    ]
    if single_subject_dialogue:
        cast_names = _cast_name_tokens(graph)
        lines = [
            line for line in lines
            if not any(name in _compact_text(line).lower() for name in cast_names)
        ]
        return lines[:4]
    if _is_large_group_cast_frame(packet, mode):
        visual_lines = [line for line in lines if "sound cue " not in _compact_text(line).lower()]
        return visual_lines[:3]
    if _is_group_cast_frame(packet, mode):
        visual_lines = [line for line in lines if "sound cue " not in _compact_text(line).lower()]
        return visual_lines[:4]
    return lines


def _image_location_lines(packet, *, mode: str, single_subject_dialogue: bool) -> list[str]:
    lines = list(packet.location_invariants)
    if _is_large_group_cast_frame(packet, mode):
        return lines[:4]
    if _is_group_cast_frame(packet, mode):
        return lines[:5]
    if single_subject_dialogue:
        return lines[:5]
    return lines


def _is_large_group_cast_frame(packet, mode: str) -> bool:
    return _is_group_cast_frame(packet, mode)


def _image_cast_lines(packet, *, mode: str) -> list[str]:
    lines = list(packet.cast_invariants)
    if not _is_group_cast_frame(packet, mode):
        return lines

    ordered_names = [
        _line_name(line)
        for line in sorted(packet.blocking, key=_line_screen_position_rank)
        if _line_name(line)
    ]
    if not ordered_names:
        ordered_names = [_line_name(line) for line in lines if _line_name(line)]
    if _is_large_group_cast_frame(packet, mode):
        anchors = ordered_names[:5]
        summary = [
            "Use the stitched group cast reference as the authority for each visible character's identity, wardrobe, and relative placement.",
            f"Preserve the full visible ensemble as one coherent group tableau with {_effective_subject_count(packet, mode)} people.",
        ]
        if anchors:
            summary.append("Primary left-to-right anchors: " + ", ".join(anchors) + ".")
        summary.append("Keep any remaining visible cast in stitched-sheet order without inventing extras.")
        return summary
    visible_names = ", ".join(ordered_names) if ordered_names else "the visible group"
    return [
        "Use the stitched group cast reference as the authority for each visible character's identity, wardrobe, and relative placement.",
        f"Visible cast left-to-right in the frame: {visible_names}.",
    ]


# Prop blocking lines use spatial_position values that are distinct from
# cast screen_position / spatial_position. Prop state rows may use values
# like "on_table" or "in_hand" (see
# graph/schema.py::FramePropVisible.spatial_position). Matching against these
# prefixes lets us exclude pure-prop rows from _blocking_names without relying on the presence of a
# "frame_" substring, which legitimately-positioned cast rows ("at
# center_frame", "at foreground_left") do not contain.
_PROP_AT_MARKER_PREFIXES: tuple[str, ...] = (
    "at in_",
    "at on_",
    "at mounted_",
    "at held_",
)


def _cast_id_key(cast_id: str) -> str:
    """Normalize a cast identifier for comparison against rendered display names.

    Blocking lines carry rendered names ("Lyra"), while packets carry cast ids
    ("cast_lyra" or the bare "lyra"). Strip the optional "cast_" prefix and
    lowercase so both shapes compare equal. Using ``removeprefix`` rather than
    ``replace('cast_', '')`` avoids corrupting ids such as ``broadcast_host``
    that incidentally contain the substring.
    """
    if not cast_id:
        return ""
    return cast_id.removeprefix("cast_").lower()


def _line_action(line: str) -> str:
    """Return the action/posture segment of a blocking line, regardless of order.

    ``_build_blocking_lines`` in graph/api.py emits cast rows as
    ``Name | at {position} | facing {direction} | {action/posture} | looking at ... | ...``
    where most middle segments are optional. ``facing_direction`` is expected
    by the blocking contract but is absent in older test data. Rather than
    relying on a fixed index (which flips between parts[2] and parts[3]
    depending on whether ``facing`` is present and would otherwise surface
    "facing profile_left" as the action), skip over the known non-action
    prefixes and return the first remaining segment.
    """
    parts = [_compact_text(part) for part in (line or "").split("|")]
    # Only skip "looking at " (the gaze-target shape emitted by
    # _build_blocking_lines); legitimate actions like "looking out the
    # window" or "looking down at the floor" must still be returned.
    non_action_prefixes = ("at ", "facing ", "looking at ", "eyes ")
    for part in parts[1:]:
        if not part:
            continue
        if part.lower().startswith(non_action_prefixes):
            continue
        return part
    return "holds position"


def _line_parts(line: str) -> list[str]:
    return [_compact_text(part.strip("- ").strip()) for part in (line or "").split("|") if _compact_text(part)]


def _first_line_by_name(lines: list[str], name: str) -> str:
    target = name.strip().lower()
    for line in lines:
        if _line_name(line).lower() == target:
            return line
    return ""


def _field_after_prefix(parts: list[str], prefix: str) -> str:
    prefix_l = prefix.lower()
    for part in parts:
        if part.lower().startswith(prefix_l):
            return _compact_text(part[len(prefix):].strip())
    return ""


def _cast_prompt_sheet_fields(
    *,
    name: str,
    invariant_line: str,
    blocking_line: str,
    pose_line: str,
    performances: list[str],
) -> list[str]:
    fields: list[str] = []
    invariant_parts = _line_parts(invariant_line)
    blocking_parts = _line_parts(blocking_line)

    def field(prefix: str, *, parts: list[str] | None = None) -> str:
        return _field_after_prefix(parts or (invariant_parts + blocking_parts), prefix)

    # Only pass cast identity plus FrameNode.cast_visible facts into frame
    # generation. Appearance and wardrobe are locked by reference images, not
    # repeated as text on prompt_sheet_nodes.png.
    cast_id = field("cast_id ")
    if cast_id:
        fields.append(f"  cast_id: {cast_id}")

    if performances:
        fields.append(f"  performance: {'; '.join(performances)}")

    position = _field_after_prefix(blocking_parts, "at ")
    depth = field("depth ", parts=blocking_parts)
    head_facing = field("head_facing ", parts=blocking_parts)
    body_facing = field("body_facing ", parts=blocking_parts)
    if not body_facing:
        body_facing = field("facing ", parts=blocking_parts)
    state = field("state ", parts=blocking_parts)
    interaction_document = field("interaction_document ", parts=blocking_parts)

    if position:
        fields.append(f"  position: {position}")
    if depth:
        fields.append(f"  depth: {depth}")
    if head_facing:
        fields.append(f"  head_facing: {head_facing}")
    if body_facing:
        fields.append(f"  body_facing: {body_facing}")
    if state:
        fields.append(f"  state: {state}")
    if interaction_document:
        fields.append(f"  interaction_document: {interaction_document}")

    return fields or ["  state: visible"]


def _prop_prompt_sheet_fields(line: str) -> list[str]:
    parts = _line_parts(line)
    fields: list[str] = []
    for part in parts[1:]:
        lower = part.lower()
        if lower.startswith("condition "):
            fields.append(f"  condition: {part[len('condition '):].strip()}")
        elif lower.startswith("visibility "):
            fields.append(f"  visibility: {part[len('visibility '):].strip()}")
        elif lower.startswith("held by "):
            fields.append(f"  held_by: {part[len('held by '):].strip()}")
        elif lower.startswith("at "):
            fields.append(f"  position: {part[len('at '):].strip()}")
        else:
            fields.append(f"  detail: {part}")
    return fields or ["  state: visible"]


def _location_prompt_sheet_fields(
    image_location_lines: list[str],
    image_background_lines: list[str],
) -> list[str]:
    lines = [_compact_text(line) for line in image_location_lines if _compact_text(line)]
    bg_lines = [_compact_text(line) for line in image_background_lines if _compact_text(line)]
    fields: list[str] = []
    if lines:
        fields.append(f"location: {lines[0]}")
    else:
        fields.append("location: current frame location")

    visible_items: list[str] = []
    atmosphere_items: list[str] = []
    unprefixed_count = 0
    for line in lines[1:]:
        lower = line.lower()
        if lower.startswith("camera_facing "):
            fields.append(f"  camera_facing: {line[len('camera_facing '):].strip()}")
        elif lower.startswith("time_of_day "):
            fields.append(f"  time_of_day: {line[len('time_of_day '):].strip()}")
        elif lower.startswith("lighting "):
            fields.append(f"  lighting: {line[len('lighting '):].strip()}")
        elif lower.startswith("atmosphere "):
            atmosphere_items.append(line[len("atmosphere "):].strip())
        elif lower.startswith("location atmosphere "):
            atmosphere_items.append(line[len("location atmosphere "):].strip())
        elif lower.startswith("location lighting "):
            fields.append(f"  lighting: {line[len('location lighting '):].strip()}")
        elif lower.startswith("location modifiers "):
            fields.append(f"  condition: {line[len('location modifiers '):].strip()}")
        else:
            unprefixed_count += 1
            if unprefixed_count == 1:
                fields.append(f"  description: {line}")
            elif unprefixed_count == 2:
                atmosphere_items.append(line)
            else:
                visible_items.append(line)

    if visible_items:
        fields.append(f"  visible: {'; '.join(visible_items)}")
    if atmosphere_items:
        fields.append(f"  atmosphere: {'; '.join(atmosphere_items)}")

    background_details: list[str] = []
    for line in bg_lines:
        lower = line.lower()
        if lower.startswith("foreground "):
            fields.append(f"  foreground: {line[len('foreground '):].strip()}")
        elif lower.startswith("midground "):
            fields.append(f"  midground: {line[len('midground '):].strip()}")
        elif lower.startswith("background depth "):
            fields.append(f"  background_depth: {line[len('background depth '):].strip()}")
        elif lower.startswith("time_of_day "):
            fields.append(f"  time_of_day: {line[len('time_of_day '):].strip()}")
        elif lower.startswith("lighting "):
            fields.append(f"  lighting: {line[len('lighting '):].strip()}")
        else:
            background_details.append(line)
    if background_details:
        fields.append(f"  background: {'; '.join(background_details)}")
    return fields


def _build_prompt_sheet_nodes_text(
    graph: NarrativeGraph,
    packet,
    *,
    image_cast_lines: list[str],
    cast_guidance_lines: list[str] | None = None,
    image_blocking_lines: list[str],
    image_location_lines: list[str],
    image_background_lines: list[str],
    pose_lock_lines: list[str],
    prompt_mode: str,
) -> str:
    if prompt_mode in {"pure_black", "loading_wheel", "title_card"}:
        return ""

    sections: list[str] = []
    visible_cast_names = [
        graph.cast[cast_id].name
        for cast_id in packet.visible_cast_ids
        if cast_id in graph.cast and _compact_text(graph.cast[cast_id].name)
    ]
    visible_cast_labels = [
        (
            f"{cast_id} ({_compact_text(graph.cast[cast_id].name)})"
            if cast_id in graph.cast and _compact_text(graph.cast[cast_id].name)
            else cast_id
        )
        for cast_id in packet.visible_cast_ids
        if _compact_text(cast_id)
    ]
    performance_by_cast: dict[str, list[str]] = {}
    for turn in packet.audio.turns:
        if turn.cast_id and turn.performance_direction:
            performance_by_cast.setdefault(turn.cast_id, []).append(_compact_text(turn.performance_direction))

    if visible_cast_names:
        cast_blocks: list[str] = ["cast:"]
        guidance = [
            line for line in (cast_guidance_lines or [])
            if _compact_text(line) and not _first_line_by_name(image_cast_lines, _line_name(line))
        ]
        if guidance and guidance != image_cast_lines:
            cast_blocks.append("guidance:")
            cast_blocks.extend(f"  - {line}" for line in guidance)
        for cast_id in packet.visible_cast_ids:
            cast = graph.cast.get(cast_id)
            if cast is None:
                continue
            name = _compact_text(cast.name or cast_id)
            cast_blocks.append(f"{name}:")
            cast_blocks.extend(
                _cast_prompt_sheet_fields(
                    name=name,
                    invariant_line=_first_line_by_name(image_cast_lines, name),
                    blocking_line=_first_line_by_name(image_blocking_lines, name),
                    pose_line=_first_line_by_name(pose_lock_lines, name),
                    performances=performance_by_cast.get(cast_id, []),
                )
            )
        sections.append("\n".join(cast_blocks))

    cast_name_keys = {name.lower() for name in visible_cast_names}
    prop_blocks: list[str] = []
    for line in list(packet.prop_invariants) + [
        line for line in image_blocking_lines
        if _line_name(line).lower() not in cast_name_keys
    ]:
        name = _line_name(line)
        if not name or name.lower() in cast_name_keys:
            continue
        prop_blocks.append(f"{name}:")
        prop_blocks.extend(_prop_prompt_sheet_fields(line))
    if prop_blocks:
        sections.append("props:\n" + "\n".join(prop_blocks))

    location_fields = _location_prompt_sheet_fields(image_location_lines, image_background_lines)
    if location_fields:
        sections.append("location_background:\n" + "\n".join(location_fields))

    return "\n\n".join(section for section in sections if section).strip()


def _build_prompt_sheet_video_text(
    graph: NarrativeGraph,
    packet,
    *,
    image_location_lines: list[str],
    image_background_lines: list[str],
    pose_lock_lines: list[str],
    dialogue_coverage_lines: list[str],
    prompt_mode: str,
    ambient_sound: str = "",
    background_visual_description: str = "",
    sfx_description: str = "",
    atmospheric_sound_description: str = "",
    shot_description: str = "",
    lighting: str = "",
    emotion: str = "",
) -> str:
    nodes = _build_prompt_sheet_nodes_text(
        graph,
        packet,
        image_cast_lines=list(packet.cast_invariants),
        cast_guidance_lines=list(packet.cast_invariants),
        image_blocking_lines=list(packet.blocking),
        image_location_lines=image_location_lines,
        image_background_lines=image_background_lines,
        pose_lock_lines=pose_lock_lines,
        prompt_mode=prompt_mode,
    )
    extras: list[str] = []
    if dialogue_coverage_lines and prompt_mode != "title_card":
        extras.append("dialogue_coverage:")
        extras.extend(f"  - {line}" for line in dialogue_coverage_lines if _compact_text(line))
    atmosphere_lines: list[str] = []
    if ambient_sound:
        atmosphere_lines.append(f"ambient_sound: {ambient_sound}")
    if sfx_description:
        atmosphere_lines.append(f"sfx_description: {sfx_description}")
    if atmospheric_sound_description:
        atmosphere_lines.append(f"atmospheric_sound_description: {atmospheric_sound_description}")
    if shot_description:
        atmosphere_lines.append(f"shot_description: {shot_description}")
    if lighting:
        atmosphere_lines.append(f"lighting: {lighting}")
    if emotion:
        atmosphere_lines.append(f"emotion: {emotion}")
    # background_visual_description ships LAST: every other atmosphere/shot
    # line is established first, background description closes the section.
    if background_visual_description:
        atmosphere_lines.append(f"background_visual_description: {background_visual_description}")
    atmosphere_section = ""
    if atmosphere_lines:
        atmosphere_section = "atmosphere_direction:\n" + "\n".join(f"  - {line}" for line in atmosphere_lines)
    return "\n\n".join(
        section for section in [nodes, "\n".join(extras), atmosphere_section] if section
    ).strip()


def _blocking_names(lines: list[str]) -> list[str]:
    """Return unique display names from blocking lines, skipping pure-prop rows.

    Prop blocking lines (emitted by graph/api._build_blocking_lines for props
    without cast interactions) use ``at {spatial_position}`` values like
    ``at in_hand`` / ``at on_table`` that never appear on cast rows. Filtering
    on those prefixes lets cast rows with spatial_position values ("at
    center_frame", "at foreground_left") pass through, which the previous
    ``"frame_" in line`` heuristic would have dropped.
    """
    names: list[str] = []
    seen: set[str] = set()
    for line in lines:
        name = _line_name(line)
        key = name.lower()
        if not name or key in seen:
            continue
        low = line.lower()
        if any(marker in low for marker in _PROP_AT_MARKER_PREFIXES):
            continue
        names.append(name)
        seen.add(key)
    return names


def _cast_blocking_names(packet, lines: list[str]) -> list[str]:
    """Return display names from blocking lines that match a visible cast id.

    Compares normalized cast id keys (see ``_cast_id_key``) so that names like
    ``Lyra`` match ids ``cast_lyra`` or ``lyra`` without the brittle
    ``replace('cast_', '')`` substring rewrite previously used inline.
    """
    cast_keys = {_cast_id_key(cid) for cid in packet.visible_cast_ids}
    return [name for name in _blocking_names(lines) if name.lower() in cast_keys]


def _shot_descriptor_text(packet, frame) -> str:
    parts = [
        _compact_text(getattr(packet, "shot_description", "")),
        _compact_text(packet.current_beat),
    ]
    return " ".join(part for part in parts if part).lower()


def _is_single_subject_focus(packet, mode: str, frame, blocking_lines: list[str]) -> bool:
    if mode != "standard":
        return False
    # Count only cast members, not props, so a frame with one cast + one
    # prop (e.g. "holding needle") still qualifies as a single-subject focus.
    if len(_cast_blocking_names(packet, blocking_lines)) != 1:
        return False
    shot_text = _shot_descriptor_text(packet, frame)
    return any(token in shot_text for token in _SINGLE_SUBJECT_DIRECTIVE_TOKENS)


def _is_profile_two_shot(packet, mode: str, frame, blocking_lines: list[str]) -> bool:
    if mode != "standard":
        return False
    # Count only cast members, not props, so a frame with two cast + one
    # prop (e.g. "holding needle") still qualifies as a profile two-shot.
    if len(_cast_blocking_names(packet, blocking_lines)) != 2:
        return False
    shot_text = _shot_descriptor_text(packet, frame)
    return any(token in shot_text for token in _PROFILE_TWO_SHOT_TOKENS)


def _filter_pose_snapshot(snapshot: dict | None, allowed_names: list[str]) -> dict | None:
    if not snapshot or not allowed_names:
        return snapshot
    allowed = {name.lower() for name in allowed_names}
    characters = [
        character
        for character in snapshot.get("characters", [])
        if _compact_text(str(character.get("name") or character.get("character_id") or "")).lower() in allowed
    ]
    if not characters:
        return None
    filtered = dict(snapshot)
    filtered["characters"] = characters
    return filtered


def _image_blocking_lines(packet, *, mode: str, profile_two_shot: bool = False) -> list[str]:
    lines = list(packet.blocking)
    if profile_two_shot:
        # Filter to cast-only names so props don't inflate the count.
        names = _cast_blocking_names(packet, lines)
        if len(names) == 2:
            # Find the original lines for each name to preserve actions.
            name_to_line = {}
            for line in lines:
                n = _line_name(line)
                if n and n.lower() in {name.lower() for name in names} and n not in name_to_line:
                    name_to_line[n] = line
            # Sort by original screen position so left stays left and right stays right.
            names = sorted(names, key=lambda name: _line_screen_position_rank(name_to_line.get(name, "")))
            left_action = _line_action(name_to_line.get(names[0], lines[0]))
            right_action = _line_action(name_to_line.get(names[1], lines[1] if len(lines) > 1 else lines[0]))
            return [
                f"{names[0]} | at frame_left | facing profile_right | {left_action} | looking at {names[1]} | eyes forward",
                f"{names[1]} | at frame_right | facing profile_left | {right_action} | looking at {names[0]} | eyes forward",
            ]
    if not _is_group_cast_frame(packet, mode):
        return lines

    ordered = sorted(lines, key=_line_screen_position_rank)
    anchors = ordered[:3] if _is_large_group_cast_frame(packet, mode) else ordered[:4]
    remaining = [_line_name(line) for line in ordered[4:] if _line_name(line)]
    summary = [
        "Use the stitched group cast reference as the authoritative left-to-right blocking map. Preserve relative spacing and screen positions."
    ]
    summary.extend(anchors)
    if remaining:
        summary.append(
            "Additional visible group members remain established in the stitched reference: "
            + ", ".join(remaining)
            + "."
        )
    if _is_large_group_cast_frame(packet, mode):
        summary.append("Treat the remaining visible cast as one coherent moving cluster rather than isolated hero poses.")
    return summary


def _subject_count_lines(packet, mode: str, override: int | None = None) -> list[str]:
    effective_count = override if override is not None else _effective_subject_count(packet, mode)
    if mode == "screen_presence":
        return [f"Exactly {effective_count} visible subject(s), counted within the laptop or video-call screen."]
    if mode == "hand_object_action":
        return [f"Exactly {effective_count} visible human subject(s), expressed only as anonymous hands if present."]
    if mode in {"pure_black", "loading_wheel", "title_card", "environment_transition", "object_macro"}:
        return ["Exactly 0 visible human subject(s)."]
    return [f"Exactly {effective_count} visible subject(s)."]


def _continuity_lines(packet, *, mode: str = "standard") -> list[str]:
    lines = []
    if packet.previous_beat:
        lines.append(f"Previous beat: {packet.previous_beat.narrative_beat or packet.previous_beat.action_summary or packet.previous_beat.frame_id}")
    lines.append(f"Current beat: {packet.current_beat}")
    if packet.next_beat:
        lines.append(f"Next beat: {packet.next_beat.narrative_beat or packet.next_beat.action_summary or packet.next_beat.frame_id}")
    continuity_deltas = list(packet.continuity_deltas)
    if mode == "screen_presence":
        continuity_deltas = [
            line for line in continuity_deltas
            if not line.startswith("Cast leaving frame:")
        ]
    elif mode == "title_card":
        continuity_deltas = [
            line for line in continuity_deltas
            if not (line.startswith("Cast leaving frame:") or line.startswith("Cast entering frame:"))
        ]
    lines.extend(continuity_deltas)
    return lines


def _image_continuity_lines(
    packet,
    *,
    mode: str,
    single_subject_focus: bool = False,
    large_group_frame: bool = False,
) -> list[str]:
    lines = _continuity_lines(packet, mode=mode)
    if single_subject_focus:
        lines = [line for line in lines if not line.startswith("Cast leaving frame:")]
    if large_group_frame:
        lines = [
            line for line in lines
            if not (line.startswith("Cast entering frame:") or line.startswith("Cast leaving frame:"))
        ]
    return lines


def _negative_constraints(
    packet,
    *,
    dialogue_present: bool,
    mode: str = "standard",
    subject_count_override: int | None = None,
) -> list[str]:
    lines = [
        "Do not add or remove cast, props, wardrobe, architecture, or light sources.",
        "No subtitles, captions, speech bubbles, lyric text, labels, watermarks, or UI overlays."
        if mode != "title_card"
        else "Do not add captions, subtitles, browser chrome, logos, or any extra UI beyond the authored title text.",
        "Keep anatomy, hands, faces, prop scale, and object physics coherent.",
    ]
    if dialogue_present:
        lines.append("Dialogue is conveyed through performance and native audio only; do not render spoken words visually.")
    else:
        lines.append("No spoken dialogue should be implied visually through text.")
    effective_subject_count = subject_count_override if subject_count_override is not None else _effective_subject_count(packet, mode)
    if mode == "pure_black":
        lines.append("Render pure black only. No imagery, no silhouettes, no texture, and no visible subject.")
    elif mode == "loading_wheel":
        lines.append("Render only a minimal white loading spinner on black. No extra UI, no browser chrome, and no additional symbols.")
    elif mode == "screen_presence":
        lines.append("Treat the on-screen caller or listener as the visible subject; do not reduce the frame to a faceless interface.")
    elif mode == "title_card":
        lines.append("Render only the intended title-card wording from the beat. Do not add extra copy, slogans, labels, or logos.")
    elif mode == "hand_object_action":
        lines.append("Do not invent a face, torso, or additional people around the hand-driven action.")
    elif mode == "object_macro":
        lines.append("Do not introduce people, faces, or extra room geography into this macro object beat.")
    elif mode == "environment_transition":
        lines.append("Do not introduce people, faces, or hands into this transition beat.")
    if effective_subject_count:
        lines.append(f"Do not exceed {effective_subject_count} visible subject(s).")
    else:
        lines.append("Keep visible human subject count at zero.")
    return lines


def _span_frame_ids(graph: NarrativeGraph, start_frame: str, end_frame: str) -> list[str]:
    if not start_frame:
        return []
    if not end_frame or start_frame == end_frame:
        return [start_frame]
    try:
        si = graph.frame_order.index(start_frame)
        ei = graph.frame_order.index(end_frame)
    except ValueError:
        return [start_frame]
    if ei < si:
        return [start_frame]
    return graph.frame_order[si:ei + 1]


def _split_span_text_chunk(text: str, chunk_index: int, total_chunks: int) -> str:
    sentences = [s.strip() for s in re.split(r"(?<=[.!?…])\s+", text or "") if s.strip()]
    if len(sentences) >= total_chunks > 0:
        per_chunk = len(sentences) / total_chunks
        start = round(chunk_index * per_chunk)
        end = round((chunk_index + 1) * per_chunk)
        return " ".join(sentences[start:end])

    words = (text or "").split()
    if not words or total_chunks <= 0:
        return ""
    per_chunk = len(words) / total_chunks
    start = round(chunk_index * per_chunk)
    end = max(round((chunk_index + 1) * per_chunk), start + 1)
    if start >= len(words):
        return ""
    return " ".join(words[start:end])


def _dialogue_record_value(dialogue_record: dict[str, Any], key: str, default: Any = "") -> Any:
    return dialogue_record.get(key, default)


def _dialogue_role_for_frame(dialogue_record: dict[str, Any], frame_id: str, span_frames: list[str]) -> str:
    if frame_id == _dialogue_record_value(dialogue_record, "primary_visual_frame"):
        return "speaker_sync"
    if frame_id in set(_dialogue_record_value(dialogue_record, "reaction_frame_ids", []) or []):
        return "listener_reaction"
    if span_frames:
        if frame_id == span_frames[0]:
            return "prelap_entry"
        if frame_id == span_frames[-1]:
            return "carryover_tail"
    return "bridge_coverage"


def _dialogue_scene_stitch_lines() -> list[str]:
    return [
        "Hold cast positions, eyelines, and prop geography stable across the dialogue run.",
        "Between adjacent dialogue clips, change only one visual axis at a time: angle, crop, or camera distance.",
        "Prefer readable coverage progression such as speaker close coverage, listener reaction, then a wider re-anchor shot instead of restaging the room.",
    ]


def _build_dialogue_coverage(
    graph: NarrativeGraph,
    frame_id: str,
    ctx: dict,
    packet,
) -> list[dict[str, object]]:
    if not packet.audio.dialogue_present:
        return []

    visible_cast_ids = set(packet.visible_cast_ids)
    cast_name_by_id = {cast.cast_id: cast.name for cast in graph.cast.values()}
    records_by_id = dialogue_records_by_id(graph)

    coverage: list[dict[str, object]] = []
    for turn in packet.audio.turns:
        dialogue = records_by_id.get(turn.dialogue_id)
        if dialogue is None:
            continue

        span_frames = _span_frame_ids(
            graph,
            str(dialogue.get("start_frame") or dialogue.get("frame_id") or ""),
            str(dialogue.get("end_frame") or dialogue.get("start_frame") or dialogue.get("frame_id") or ""),
        )
        if not span_frames:
            span_frames = [frame_id]
        try:
            span_index = span_frames.index(frame_id) + 1
        except ValueError:
            span_index = 1
        role = _dialogue_role_for_frame(dialogue, frame_id, span_frames)
        role_policy = DIALOGUE_SHOT_COMPOSITION_LIBRARY[role]
        speaker_cast_id = str(dialogue.get("cast_id") or "")
        listener_ids = [cast_id for cast_id in sorted(visible_cast_ids) if cast_id != speaker_cast_id]
        listener_names = [cast_name_by_id.get(cast_id, cast_id) for cast_id in listener_ids]

        coverage.append({
            "dialogue_id": str(dialogue.get("dialogue_id") or turn.dialogue_id),
            "speaker": str(dialogue.get("speaker") or ""),
            "speaker_cast_id": speaker_cast_id,
            "speaker_visible": speaker_cast_id in visible_cast_ids,
            "listener_names": listener_names,
            "span_frames": span_frames,
            "span_index": span_index,
            "span_length": len(span_frames),
            "role": role,
            "role_label": role_policy["label"],
            "image_rule": role_policy["image_rule"],
            "video_rule": role_policy["video_rule"],
            "duration_weight": role_policy["duration_weight"],
            "padding_weight": role_policy["padding_weight"],
            "line_chunk": turn.line or "",
            "line": str(dialogue.get("line") or dialogue.get("raw_line") or turn.line or ""),
            "env_intensity": str(dialogue.get("env_intensity") or turn.env_intensity or ""),
            "video_extension_required": bool(dialogue.get("video_extension_required", False)),
            "video_extension_count": int(dialogue.get("video_extension_count", 0) or 0),
            "video_extension_total_duration_sec": float(dialogue.get("video_extension_total_duration_sec", 0.0) or 0.0),
            "video_extension_segment_duration_sec": int(dialogue.get("video_extension_segment_duration_sec", 0) or 0),
            "video_extension_prompt": str(dialogue.get("video_extension_prompt") or ""),
            "primary_clip_duration_sec": dialogue.get("primary_clip_duration_sec"),
        })

    coverage.sort(key=lambda item: next(
        (idx for idx, turn in enumerate(packet.audio.turns) if turn.dialogue_id == item["dialogue_id"]),
        0,
    ))
    return coverage


def _dialogue_coverage_lines(coverage: list[dict[str, object]], *, for_video: bool) -> list[str]:
    if not coverage:
        return []

    lines = _dialogue_scene_stitch_lines()
    seen_dialogues: set[str] = set()
    for item in coverage:
        dialogue_id = str(item["dialogue_id"])
        if dialogue_id in seen_dialogues:
            continue
        seen_dialogues.add(dialogue_id)
        listener_names = item.get("listener_names") or []
        listener_text = ""
        if listener_names:
            listener_text = " | listener coverage: " + ", ".join(str(name) for name in listener_names[:2])
        lines.append(
            f'{item["speaker"]} | {item["role_label"]} | span {item["span_index"]}/{item["span_length"]}{listener_text}'
        )
        if item.get("video_extension_required"):
            lines.append(
                "Long speaker turn: keep the same primary speaker frame; "
                "the video clip will be extended for the remaining dialogue."
            )
        policy_line = item["video_rule"] if for_video else item["image_rule"]
        if policy_line:
            lines.append(str(policy_line))
    return lines


def _dialogue_prompt_guard_lines(coverage: list[dict[str, object]]) -> list[str]:
    """Compact dialogue guards that must stay in the text prompt.

    The detailed dialogue coverage lives in prompt_sheet_video_text for R2V, but
    the video model and prompt_pair_validator both need the restaging prohibition
    in the primary motion prompt for guarded dialogue roles.
    """
    roles = {str(item.get("role") or "") for item in coverage}
    if not roles.intersection({"speaker_sync", "listener_reaction", "bridge_coverage"}):
        return []
    return [
        (
            "Do not restage the room. Preserve cast positions, eyelines, prop "
            "geography, and blocking; use only expression, breath, posture, "
            "crop, angle, or a gentle push for dialogue motion."
        )
    ]


def _motion_continuity_lines(frame: dict, packet) -> list[str]:
    lines: list[str] = []
    composition = frame.get("composition") if isinstance(frame, dict) else getattr(frame, "composition", None)
    composition = composition or {}
    transition = _compact_text(composition.get("transition") if isinstance(composition, dict) else getattr(composition, "transition", None))
    if transition:
        lines.append(f"Transition from previous frame: {transition}")
    visual_flow = frame.get("visual_flow_element") if isinstance(frame, dict) else getattr(frame, "visual_flow_element", None)
    if visual_flow:
        lines.append(f'Visual flow emphasis: {visual_flow}')
    next_beat = packet.next_beat.narrative_beat if packet.next_beat else ""
    if next_beat:
        lines.append(f"End the clip ready to cut into: {next_beat}")
    return lines


def _require_video_shot_payload(frame_id: str, packet) -> None:
    if not _compact_text(getattr(packet, "shot_description", "")):
        raise ValueError(
            f"{frame_id}: incomplete frame prompt packet for video prompt assembly; missing shot_description"
        )


def _assemble_prompt_sections(
    packet,
    lead_lines: list[str],
    *,
    audio_title: str,
    audio_lines: list[str],
    dialogue_coverage_lines: list[str] | None = None,
    motion_lines: list[str] | None = None,
) -> list[str]:
    sections = [
        "\n".join(_compact_text(line) for line in lead_lines if _compact_text(line)),
        _format_section("SHOT DESCRIPTION", _shot_description_lines(packet)),
        _format_section("SUBJECT COUNT", [f"Exactly {packet.subject_count} visible subject(s)."]),
        _format_section("CAST INVARIANTS", packet.cast_invariants),
        _format_section("PROP INVARIANTS", packet.prop_invariants),
        _format_section("LOCATION INVARIANTS", packet.location_invariants),
        _format_section("DIALOGUE COVERAGE", dialogue_coverage_lines or []),
        _format_section("BLOCKING", packet.blocking),
        _format_section("BACKGROUND", packet.background),
        _format_section("MOTION", motion_lines or []),
        _format_section(audio_title, audio_lines),
        _format_section(
            "NEGATIVE CONSTRAINTS",
            _negative_constraints(packet, dialogue_present=packet.audio.dialogue_present),
        ),
    ]
    return [section for section in sections if section]


def _load_cast_bible_snapshot(
    graph: NarrativeGraph,
    *,
    frame_id: str,
    project_dir: str | Path | None = None,
    cast_ids: list[str] | None = None,
):
    if project_dir is None:
        return None

    base = Path(project_dir)
    store = GraphStore(base)
    run_id = current_run_id("")
    sequence_id = getattr(graph.project, "project_id", "") or ""
    cast_bible = store.load_latest_cast_bible(run_id=run_id, sequence_id=sequence_id)
    if cast_bible is None:
        collector = ReferenceImageCollector(graph, base)
        cast_bible = collector.build_cast_bible(run_id=run_id, sequence_id=sequence_id)

    return cast_bible_snapshot_for_frame(cast_bible, graph, frame_id, cast_ids=cast_ids)


def _pose_lock_lines(snapshot: dict | None, *, include_history: bool = True) -> list[str]:
    if not snapshot:
        return []

    lines: list[str] = []
    for character in snapshot.get("characters", []):
        pose = character.get("pose") or {}
        pose_name = _compact_text(str(pose.get("pose") or ""))
        if not pose_name:
            continue

        name = _compact_text(str(character.get("name") or character.get("character_id") or "Character"))
        modifiers = [
            _compact_text(str(item))
            for item in pose.get("modifiers", [])
            if _compact_text(str(item))
        ]
        line = f"{name}: exactly match locked pose {pose_name}."
        if modifiers:
            line += " Locked modifiers: " + ", ".join(modifiers) + "."

        recent_history = character.get("recent_pose_history") or []
        if include_history and recent_history:
            trail = [
                _compact_text(str(item.get("pose") or ""))
                for item in recent_history
                if _compact_text(str(item.get("pose") or ""))
            ]
            if trail:
                line += " Recent transition trail: " + " -> ".join(trail + [pose_name]) + "."

        line += " Do not change posture unless the blocking explicitly calls for a transition."
        lines.append(line)

    return lines


def _position_block_lines(graph: NarrativeGraph, frame_id: str) -> list[str]:
    """Position-block sidecars were removed; frame records carry blocking directly."""
    return []


def _build_core_sections(
    packet,
    frame_node,
    graph: "NarrativeGraph",
    frame_id: str = "",
    refs: dict | None = None,
    pose_snapshot: dict | None = None,
    include_pose_history: bool = True,
) -> dict[str, str]:
    """Build the shared prompt sections consumed by both image and video assembly.

    Returns a dict with keys:
        shot_description — SHOT DESCRIPTION section string
        continuity     — reserved legacy section string; prompt output no longer emits
                         previous/current/next frame continuity prose
        visual_anchors — VISUAL ANCHORS section string (empty string when refs is None)
        audio_context  — AUDIO CONTEXT section string (dialogue presence + performance
                         direction; no raw dialogue text, safe for image prompts)

    Args:
        packet:      frame prompt packet for the frame.
        frame_node:  Frame dict or FrameNode object (reserved for future per-frame hints).
        graph:       NarrativeGraph (reserved for entity lookups).
        refs:        Optional dict from ReferenceImageCollector.get_frame_references(),
                     mapping role label strings to image path(s). Each entry becomes a
                     VISUAL ANCHORS bullet so the generator knows each ref's purpose.
                     Pass None (default) to skip the section — fully backward compatible.
    """
    # SHOT DESCRIPTION — canonical FrameNode composition prose
    shot_description = _format_section("SHOT DESCRIPTION", _shot_description_lines(packet))

    continuity = ""

    pose_lock = _format_section("POSE LOCK", _pose_lock_lines(pose_snapshot, include_history=include_pose_history))
    position_blocks = _format_section("POSITION BLOCKS", _position_block_lines(graph, frame_id) if frame_id else [])

    # VISUAL ANCHORS — reference images listed with their role labels
    visual_anchors = ""
    if refs:
        anchor_lines: list[str] = []
        for role, path in refs.items():
            if isinstance(path, (list, tuple)):
                for p in path:
                    if p:
                        anchor_lines.append(f"{role}: {p}")
            elif path:
                anchor_lines.append(f"{role}: {path}")
        visual_anchors = _format_section("VISUAL ANCHORS", anchor_lines)

    # AUDIO CONTEXT — dialogue presence + performance direction (no raw line text;
    # raw dialogue text is intentionally excluded so this section is safe for image
    # prompts where visible dialogue words must not be rendered)
    audio_ctx_lines: list[str] = []
    if packet.audio.dialogue_present:
        audio_ctx_lines.append(
            "Dialogue is happening in this frame; preserve the speaking beat through expression and body language only."
        )
        for turn in packet.audio.turns:
            if turn.performance_direction:
                audio_ctx_lines.append(f"Performance: {turn.performance_direction}")
        audio_ctx_lines.append(
            "Do not render subtitles, captions, lyric text, speech bubbles, or visible dialogue words."
        )
    else:
        audio_ctx_lines.append("No spoken dialogue in this frame.")
    audio_context = _format_section("AUDIO CONTEXT", audio_ctx_lines)

    return {
        "shot_description": shot_description,
        "continuity": continuity,
        "pose_lock": pose_lock,
        "position_blocks": position_blocks,
        "visual_anchors": visual_anchors,
        "audio_context": audio_context,
    }


_VIDEO_PROMPT_LEAD_KEY = "__LEAD__"
_VIDEO_PROMPT_TIER1_KEYS = {"AUDIO:", "MOTION:"}
_VIDEO_PROMPT_TIER3_DROP_ORDER = (
    "VISUAL ANCHORS:",
    "BACKGROUND:",
    "LOCATION INVARIANTS:",
    "PROP INVARIANTS:",
)
_VIDEO_PROMPT_TIER2_SHRINK_ORDER = (
    _VIDEO_PROMPT_LEAD_KEY,
    "BLOCKING:",
    "DIALOGUE COVERAGE:",
    "SHOT DESCRIPTION:",
    "CAST INVARIANTS:",
    "SUBJECT COUNT:",
    "NEGATIVE CONSTRAINTS:",
)
_VIDEO_PROMPT_TIER2_DROP_ORDER = (
    "NEGATIVE CONSTRAINTS:",
    "DIALOGUE COVERAGE:",
    "CAST INVARIANTS:",
)


def _parse_prompt_section(section: str) -> dict[str, object]:
    lines = [_compact_text(line) for line in section.splitlines() if _compact_text(line)]
    if not lines:
        return {"key": _VIDEO_PROMPT_LEAD_KEY, "heading": "", "lines": []}
    heading = lines[0] if lines[0].endswith(":") else ""
    return {
        "key": heading or _VIDEO_PROMPT_LEAD_KEY,
        "heading": heading,
        "lines": lines[1:] if heading else lines,
    }


def _render_prompt_section(section_info: dict[str, object]) -> str:
    lines = [str(line) for line in section_info.get("lines", []) if _compact_text(str(line))]
    heading = str(section_info.get("heading", "") or "")
    if heading:
        if not lines:
            return ""
        return "\n".join([heading, *lines])
    return "\n".join(lines)


def _serialize_prompt_sections(section_infos: list[dict[str, object]]) -> str:
    return "\n\n".join(
        rendered for rendered in (_render_prompt_section(info) for info in section_infos) if rendered
    ).strip()


def _drop_section(section_infos: list[dict[str, object]], key: str) -> bool:
    for idx, info in enumerate(section_infos):
        if info.get("key") == key:
            section_infos.pop(idx)
            return True
    return False


def _shrink_section(section_infos: list[dict[str, object]], key: str) -> bool:
    for info in section_infos:
        if info.get("key") != key:
            continue
        lines = info.get("lines", [])
        if isinstance(lines, list) and len(lines) > 1:
            lines.pop()
            return True
    return False


def _serialize_video_prompt_sections(sections: list[str]) -> str:
    """Serialize the assembled video prompt sections without length capping."""
    return "\n\n".join(section for section in sections if section).strip()


def _tempo_units_per_second(tempo: str = "", env_intensity: str = "") -> float:
    tempo_lower = (tempo or "").lower()
    env_lower = (env_intensity or "").lower()
    units_per_second = 2.15

    if "fast" in tempo_lower:
        units_per_second = 2.75
    elif any(token in tempo_lower for token in ("slow", "measured", "deliberate", "careful")):
        units_per_second = 1.8

    if any(token in env_lower for token in ("whisper", "quiet", "soft", "hushed")):
        units_per_second = min(units_per_second, 1.75)
    elif any(token in env_lower for token in ("loud", "shouting", "shout", "yelling", "urgent")):
        units_per_second = max(units_per_second, 2.45)

    return units_per_second


def _allocate_dialogue_span_duration(
    graph: NarrativeGraph,
    dialogue_record: dict[str, Any],
    *,
    frame_id: str,
    tempo: str = "",
    env_intensity: str = "",
) -> float:
    start_frame = str(dialogue_record.get("start_frame") or dialogue_record.get("frame_id") or "")
    end_frame = str(dialogue_record.get("end_frame") or start_frame)
    span_frames = _span_frame_ids(graph, start_frame, end_frame)
    if not span_frames:
        span_frames = [frame_id]

    full_line = _normalize_ws(str(dialogue_record.get("raw_line") or dialogue_record.get("line") or ""))
    full_timing = _estimate_dialogue_timing(
        [full_line] if full_line else [],
        tempo=tempo,
        env_intensity=env_intensity or str(dialogue_record.get("env_intensity") or ""),
    )

    extra_budget = max(
        float(full_timing["recommended_duration"]) - (MIN_VIDEO_DURATION_SECONDS * len(span_frames)),
        0.0,
    )

    weighted_frames: list[tuple[str, float]] = []
    for idx, span_frame_id in enumerate(span_frames):
        role = _dialogue_role_for_frame(dialogue_record, span_frame_id, span_frames)
        role_policy = DIALOGUE_SHOT_COMPOSITION_LIBRARY[role]
        chunk_text = _split_span_text_chunk(full_line, idx, len(span_frames)) if full_line else ""
        chunk_units = max(_count_dialogue_units(chunk_text), 1)
        weight = (
            chunk_units * float(role_policy["duration_weight"]) +
            float(role_policy["padding_weight"])
        )
        weighted_frames.append((span_frame_id, weight))

    total_weight = sum(weight for _, weight in weighted_frames) or 1.0
    allocation = next(
        (
            MIN_VIDEO_DURATION_SECONDS + (extra_budget * weight / total_weight)
            for span_frame_id, weight in weighted_frames
            if span_frame_id == frame_id
        ),
        float(MIN_VIDEO_DURATION_SECONDS),
    )
    return allocation


def _formula_default_duration(frame: dict, tag: str) -> int:
    duration = 4
    visual_flow = frame.get("visual_flow_element") if isinstance(frame, dict) else getattr(frame, "visual_flow_element", "")
    visual_flow = (visual_flow or "").lower()
    if visual_flow in {"establishment", "transition", "weight"}:
        duration += 1
    elif visual_flow in {"reaction", "dialogue"}:
        duration = max(duration, 3)

    shot_description = frame.get("shot_description", "") if isinstance(frame, dict) else getattr(frame, "shot_description", "")
    if any(token in _compact_text(shot_description).lower() for token in ("match", "carry", "linger", "hold")):
        duration += 1
    return min(max(duration, MIN_VIDEO_DURATION_SECONDS), MAX_VIDEO_DURATION_SECONDS)


def _coerce_authored_video_duration(value: Any) -> int | None:
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return None
    if numeric <= 0:
        return None
    return int(min(MAX_VIDEO_DURATION_SECONDS, max(MIN_VIDEO_DURATION_SECONDS, math.ceil(numeric))))


def _resolve_video_duration(
    graph: NarrativeGraph,
    frame_id: str,
    frame: dict,
    packet,
    dialogue_coverage: list[dict[str, object]],
    primary_voice_tempo: str,
) -> dict[str, object]:
    formula_duration = _formula_default_duration(frame, "")
    authored_duration = frame.get("suggested_duration") if isinstance(frame, dict) else getattr(frame, "suggested_duration", None)
    authored_direct_duration = _coerce_authored_video_duration(authored_duration)
    dialogue_lines = [turn.line for turn in packet.audio.turns if _normalize_ws(turn.line)]
    dialogue_turns = packet.audio.turns
    env_intensity = dialogue_turns[0].env_intensity if dialogue_turns else ""
    multi_frame_dialogue = any(int(item.get("span_length", 1)) > 1 for item in dialogue_coverage)
    if dialogue_lines:
        dialogue_floor = 3 if multi_frame_dialogue else max(MIN_VIDEO_DURATION_SECONDS, min(formula_duration, 4))
        duration_candidates: list[tuple[str, float]] = [("dialogue_floor", float(dialogue_floor))]
    else:
        duration_candidates = [("formula_default", float(formula_duration))]

    dialogue_timing: dict[str, float | int | bool] | None = None
    duration_allocation_details: list[dict[str, object]] = []
    extension_plans: list[dict[str, object]] = []

    if dialogue_lines:
        if multi_frame_dialogue:
            pass
        else:
            dialogue_timing = _estimate_dialogue_timing(
                dialogue_lines,
                tempo=primary_voice_tempo,
                env_intensity=env_intensity or "",
            )
            duration_candidates.append(("dialogue_timing", float(dialogue_timing["recommended_duration"])))

        seen_dialogues: set[str] = set()
        records_by_id = dialogue_records_by_id(graph)
        for item in dialogue_coverage:
            dialogue_id = str(item["dialogue_id"])
            if dialogue_id in seen_dialogues:
                continue
            seen_dialogues.add(dialogue_id)
            dialogue = records_by_id.get(dialogue_id)
            if dialogue is None:
                continue
            if bool(dialogue.get("video_extension_required", False)):
                extension_plans.append({
                    "dialogue_id": dialogue_id,
                    "dialogue_text": str(dialogue.get("line") or dialogue.get("raw_line") or ""),
                    "speaker": str(dialogue.get("speaker") or ""),
                    "primary_clip_duration_sec": float(dialogue.get("primary_clip_duration_sec", 0.0) or 0.0),
                    "extension_count": int(dialogue.get("video_extension_count", 0) or 0),
                    "extension_total_duration_sec": float(dialogue.get("video_extension_total_duration_sec", 0.0) or 0.0),
                    "extension_segment_duration_sec": int(dialogue.get("video_extension_segment_duration_sec", 0) or 0),
                    "extension_prompt": str(dialogue.get("video_extension_prompt") or ""),
                })
            allocated = _allocate_dialogue_span_duration(
                graph,
                dialogue,
                frame_id=frame_id,
                tempo=primary_voice_tempo,
                env_intensity=str(item.get("env_intensity") or env_intensity or ""),
            )
            duration_candidates.append(("dialogue_span_allocation", allocated))
            duration_allocation_details.append({
                "dialogue_id": dialogue_id,
                "role": item["role"],
                "span_index": item["span_index"],
                "span_length": item["span_length"],
                "allocated_seconds": round(allocated, 2),
            })

        if dialogue_timing is None:
            dialogue_timing = _estimate_dialogue_timing(
                dialogue_lines,
                tempo=primary_voice_tempo,
                env_intensity=env_intensity or "",
            )

    if authored_direct_duration is not None:
        if extension_plans:
            dialogue_fit_status = "extension_required"
        elif dialogue_lines and dialogue_timing and float(dialogue_timing["recommended_duration"]) > authored_direct_duration:
            dialogue_fit_status = "authored_duration_may_truncate_dialogue"
        elif dialogue_lines and multi_frame_dialogue:
            dialogue_fit_status = "span_allocated"
        elif dialogue_lines:
            dialogue_fit_status = "fits"
        else:
            dialogue_fit_status = "no_dialogue"
        return {
            "duration": authored_direct_duration,
            "recommended_duration": float(authored_direct_duration),
            "duration_reason": "authored_suggested_duration_direct",
            "dialogue_fit_status": dialogue_fit_status,
            "dialogue_timing": dialogue_timing,
            "duration_allocation_details": duration_allocation_details,
            "dialogue_extension_required": bool(extension_plans),
            "dialogue_extension_plans": extension_plans,
        }

    if extension_plans:
        primary_duration = max(
            float(plan.get("primary_clip_duration_sec") or MIN_VIDEO_DURATION_SECONDS)
            for plan in extension_plans
        )
        actual_duration = int(min(MAX_VIDEO_DURATION_SECONDS, max(MIN_VIDEO_DURATION_SECONDS, math.ceil(primary_duration))))
        return {
            "duration": actual_duration,
            "recommended_duration": round(primary_duration, 2),
            "duration_reason": "dialogue_primary_clip_for_extension",
            "dialogue_fit_status": "extension_required",
            "dialogue_timing": dialogue_timing,
            "duration_allocation_details": duration_allocation_details,
            "dialogue_extension_required": True,
            "dialogue_extension_plans": extension_plans,
        }

    reason, recommended_duration = max(duration_candidates, key=lambda item: item[1])
    recommended_duration = max(recommended_duration, float(MIN_VIDEO_DURATION_SECONDS))
    actual_duration = int(min(MAX_VIDEO_DURATION_SECONDS, math.ceil(recommended_duration)))

    if dialogue_lines:
        if recommended_duration > MAX_VIDEO_DURATION_SECONDS:
            dialogue_fit_status = "capped_to_model_max"
        elif multi_frame_dialogue:
            dialogue_fit_status = "span_allocated"
        else:
            dialogue_fit_status = "fits"
    else:
        dialogue_fit_status = "no_dialogue"

    return {
        "duration": actual_duration,
        "recommended_duration": round(recommended_duration, 2),
        "duration_reason": reason,
        "dialogue_fit_status": dialogue_fit_status,
        "dialogue_timing": dialogue_timing,
        "duration_allocation_details": duration_allocation_details,
        "dialogue_extension_required": False,
        "dialogue_extension_plans": [],
    }


# ═══════════════════════════════════════════════════════════════════════════════
# IMAGE PROMPT ASSEMBLY
# ═══════════════════════════════════════════════════════════════════════════════


def _direct_prompt_rel(project_dir: str | Path | None, value: str | Path | None) -> str:
    raw = str(value or "").strip()
    if not raw:
        return ""
    path = Path(raw)
    if project_dir and path.is_absolute():
        try:
            return path.relative_to(Path(project_dir)).as_posix()
        except ValueError:
            return path.as_posix()
    return path.as_posix()


def _direct_prompt_path_exists(project_dir: str | Path | None, rel: str) -> bool:
    if not rel:
        return False
    if not project_dir:
        return True
    path = Path(rel)
    if not path.is_absolute():
        path = Path(project_dir) / path
    return path.exists()


def _direct_prompt_join(*parts: object) -> str:
    return " ".join(_compact_text(str(part)) for part in parts if _compact_text(str(part)))


def _direct_prompt_add_ref(
    refs: list[str],
    seen: set[str],
    project_dir: str | Path | None,
    value: str | Path | None,
) -> None:
    rel = _direct_prompt_rel(project_dir, value)
    if not rel or rel in seen:
        return
    if _direct_prompt_path_exists(project_dir, rel):
        refs.append(rel)
        seen.add(rel)


def _prompt_reference_path_text(path: str | Path | None) -> str:
    return str(path or "").replace("\\", "/").lstrip("/")


def _prompt_path_basename_matches_id(path: str | Path | None, entity_id: str) -> bool:
    if not entity_id:
        return True
    stem = Path(_prompt_reference_path_text(path)).stem
    return stem == entity_id or stem.startswith(f"{entity_id}_")


def _prompt_is_cast_state_reference(path: str | Path | None, cast_id: str = "") -> bool:
    text = _prompt_reference_path_text(path)
    return (
        ("cast/variants/" in text or "cast/states/" in text)
        and "cast/composites/" not in text
        and _prompt_path_basename_matches_id(path, cast_id)
    )


def _prompt_is_prop_state_reference(path: str | Path | None, prop_id: str = "") -> bool:
    text = _prompt_reference_path_text(path)
    return (
        ("props/variants/" in text or "props/generated/" in text)
        and _prompt_path_basename_matches_id(path, prop_id)
    )


def _prompt_is_sublocation_reference(path: str | Path | None, location_id: str) -> bool:
    text = _prompt_reference_path_text(path)
    return (
        ("locations/primary/" in text or "locations/variants/" in text)
        and _prompt_path_basename_matches_id(path, location_id)
    )


def _direct_prompt_ref_entry(project_dir: str | Path | None, rel: str | None) -> dict:
    rel_path = _direct_prompt_rel(project_dir, rel)
    if not rel_path:
        return {"path": None, "sha256": None}
    if not project_dir:
        return {"path": rel_path, "sha256": None}
    path = Path(rel_path)
    if not path.is_absolute():
        path = Path(project_dir) / path
    if not path.exists():
        return {"path": rel_path, "sha256": None}
    import hashlib

    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return {"path": rel_path, "sha256": digest.hexdigest()}


def _direct_prompt_reference_manifest(
    project_dir: str | Path | None,
    frame_id: str,
    cast_refs: list[str],
    location_refs: list[str],
    prop_refs: list[str],
) -> dict:
    return {
        "frame_id": frame_id,
        "previous_frame": {"path": None, "sha256": None},
        "cast_composites": [_direct_prompt_ref_entry(project_dir, path) for path in cast_refs],
        "location_primary": (
            _direct_prompt_ref_entry(project_dir, location_refs[0])
            if location_refs else {"path": None, "sha256": None}
        ),
        "props": [_direct_prompt_ref_entry(project_dir, path) for path in prop_refs],
    }


def _prompt_node_for_frame(graph: NarrativeGraph, frame_id: str) -> FramePromptNode | None:
    return (getattr(graph, "frame_prompt_nodes", {}) or {}).get(frame_id)


def _frame_order_neighbor(graph: NarrativeGraph, frame_id: str, offset: int) -> FrameNode | None:
    order = list(getattr(graph, "frame_order", []) or [])
    if not order:
        return None
    try:
        index = order.index(frame_id)
    except ValueError:
        return None
    target = index + offset
    if target < 0 or target >= len(order):
        return None
    return graph.frames.get(order[target])


def _frame_referenced_cast_ids(frame: dict | FrameNode) -> set[str]:
    """Cast ids whose frame_role marks them off-screen (REFERENCED).

    Mentioned-but-absent cast (a voice on the phone, someone named in
    dialogue) must never be listed as VISIBLE CAST or counted in
    "Exactly N visible subject(s)" (audit G2/G11).
    """
    referenced: set[str] = set()
    raw_visible = (
        frame.get("cast_visible", []) if isinstance(frame, dict)
        else getattr(frame, "cast_visible", [])
    ) or []
    for item in raw_visible:
        if isinstance(item, dict):
            cast_id = str(item.get("cast_id") or "")
            role = item.get("frame_role")
        else:
            cast_id = str(getattr(item, "cast_id", "") or "")
            role = getattr(item, "frame_role", None)
        role_value = str(getattr(role, "value", role) or "").strip().lower()
        if cast_id and role_value == "referenced":
            referenced.add(cast_id)
    return referenced


def _frame_visible_cast_ids(
    graph: NarrativeGraph,
    frame: FrameNode,
    prompt_node: FramePromptNode | None = None,
) -> list[str]:
    ids: list[str] = []
    if prompt_node is not None:
        ids.extend(prompt_node.visible_cast_ids or [])
    ids.extend(getattr(frame, "cast_ids", []) or [])
    ids.extend(
        str(getattr(item, "cast_id", "") or "")
        for item in getattr(frame, "cast_visible", []) or []
    )
    referenced = _frame_referenced_cast_ids(frame)
    return [
        cast_id
        for cast_id in _dedupe_prompt_paths(ids)
        if cast_id in graph.cast and cast_id not in referenced
    ]


def _prop_item_is_on_screen(item: Any) -> bool:
    """True when a prop_visible entry should consume a Phase-5 image-ref slot.

    Stage-1 sometimes stamps every project prop onto every frame as
    ``screen_position=off_screen`` / ``not visible in frame`` while still
    listing them in ``prop_ids``. Those off-screen props must not steal ref
    slots from cast identity + location (they cause cross-scene bleed —
    sewing props on hangar frames, oscilloscopes on market frames, etc.).
    """
    if item is None:
        return True
    screen = str(getattr(item, "screen_position", "") or "").strip().lower()
    if screen in {"off_screen", "off-screen", "offscreen", "not_visible", "hidden"}:
        return False
    visibility = str(getattr(item, "visibility", "") or "").strip().lower()
    if visibility in {"hidden", "off_screen", "off-screen", "not_visible", "none"}:
        return False
    spatial = " ".join(
        str(getattr(item, k, "") or "")
        for k in (
            "spatial_position",
            "condition_or_action",
            "condition",
            "condition_detail",
        )
    ).lower()
    off_tokens = (
        "off screen",
        "off-screen",
        "offscreen",
        "not visible",
        "not in frame",
        "not in shot",
        "not in the shot",
        "unseen",
        "off camera",
        "off-camera",
    )
    if any(t in spatial for t in off_tokens):
        return False
    return True


def _frame_visible_prop_ids(
    graph: NarrativeGraph,
    frame: FrameNode,
    prompt_node: FramePromptNode | None = None,
) -> list[str]:
    """Prop ids that are actually on-screen for image-ref packing.

    Prefer ``prop_visible`` entries that pass the on-screen gate. Only fall
    back to bare ``prop_ids`` / prompt ``visible_prop_ids`` when no
    ``prop_visible`` list exists (legacy graphs).
    """
    visible_items = list(getattr(frame, "prop_visible", []) or [])
    if visible_items:
        ids = [
            str(getattr(item, "prop_id", "") or "")
            for item in visible_items
            if _prop_item_is_on_screen(item)
        ]
        return [prop_id for prop_id in _dedupe_prompt_paths(ids) if prop_id in graph.props]

    ids: list[str] = []
    if prompt_node is not None:
        ids.extend(prompt_node.visible_prop_ids or [])
    ids.extend(getattr(frame, "prop_ids", []) or [])
    return [prop_id for prop_id in _dedupe_prompt_paths(ids) if prop_id in graph.props]


def _frame_dialogue_turns(frame: FrameNode) -> list:
    return list(getattr(frame, "dialogue", []) or [])


def _frame_transition_hint(frame: FrameNode) -> str:
    """Advisory inter-frame transition hint from FrameSensitivityHints, surfaced
    to the Phase 6 REP refiner so the clip's motion respects authored continuity
    nudges (audit A3). Not authoritative — per-cast blocking on cast_visible[*]
    remains the only hard control surface."""
    hints = getattr(frame, "sensitivity_hints", None)
    if hints is None:
        return ""
    parts = [
        str(getattr(hints, "delta_summary", "") or "").strip(),
        str(getattr(hints, "suggest_to_next_frame", "") or "").strip(),
    ]
    return " | ".join(p for p in parts if p)


def _frame_dialogue_present(frame: FrameNode) -> bool:
    return bool(
        _frame_dialogue_turns(frame)
        or getattr(frame, "is_dialogue", False)
        or getattr(frame, "dialogue_ids", []) or []
    )


def _frame_dialogue_coordinates(frame: FrameNode) -> list[str]:
    return frame_dialogue_ids(frame)


def _frame_dialogue_coverage_roles(
    graph: NarrativeGraph,
    frame_id: str,
    dialogue_records: list[dict[str, Any]],
) -> list[str]:
    """Actual dialogue coverage roles for this frame (audit G4).

    The RESTAGING_GUARD validator matches `dialogue_coverage_roles` against
    role strings (speaker_sync / listener_reaction / bridge_coverage / ...),
    so this key must carry roles — the dialogue text-coordinate ids live
    under `dialogue_coverage_ids`. Both assemblers derive roles from the
    same `_dialogue_records_for_prompt` source so the pair stays in parity.
    """
    roles: list[str] = []
    for record in dialogue_records:
        span_frames = _span_frame_ids(
            graph,
            str(record.get("start_frame") or record.get("frame_id") or ""),
            str(
                record.get("end_frame")
                or record.get("start_frame")
                or record.get("frame_id")
                or ""
            ),
        ) or [frame_id]
        role = _dialogue_role_for_frame(record, frame_id, span_frames)
        if role and role not in roles:
            roles.append(role)
    return roles


def _dialogue_record_text(record: dict[str, Any]) -> str:
    return _compact_text(str(
        record.get("line")
        or record.get("raw_line")
        or record.get("text")
        or ""
    ))


def _dialogue_records_for_prompt(graph: NarrativeGraph, frame_id: str) -> list[dict[str, Any]]:
    records = frame_dialogue_records(graph, frame_id)
    if not records:
        return []

    frame = graph.frames.get(frame_id)
    preferred_ids = _frame_dialogue_coordinates(frame) if frame is not None else []
    order_by_id = {dialogue_id: index for index, dialogue_id in enumerate(preferred_ids)}
    return sorted(
        records,
        key=lambda record: (
            order_by_id.get(str(record.get("dialogue_id") or ""), 10_000),
            int(record.get("order", 0) or 0),
            str(record.get("dialogue_id") or ""),
        ),
    )


def _frame_visible_cast_lines(
    graph: NarrativeGraph,
    frame: FrameNode,
    visible_cast_ids: list[str],
) -> list[str]:
    cast_visible_by_id = {
        str(getattr(item, "cast_id", "") or ""): item
        for item in getattr(frame, "cast_visible", []) or []
        if str(getattr(item, "cast_id", "") or "")
    }
    camera_facing = str(getattr(frame, "camera_facing", "") or "").strip()
    # A frame carrying the Story Atom camera edge speaks the six-direction
    # vocabulary; without it, camera_facing is a legacy 90-degree cardinal.
    camera_six_dir = _frame_uses_six_dir_facing(frame)
    lines: list[str] = []
    for cast_id in visible_cast_ids:
        cast_node = graph.cast.get(cast_id)
        label = f"{cast_id}"
        if cast_node and _compact_text(getattr(cast_node, "name", "")):
            label = f"{cast_id} ({_compact_text(cast_node.name)})"
        item = cast_visible_by_id.get(cast_id)
        details: list[str] = []
        # PR-86 promoted fields — surface species + age so the cast state
        # rides as the addressing primitive in the frame prompt instead of
        # the bare cast id. Species only emitted for non-human cast (the
        # default "human" carries no info worth printing). `active_age`
        # falls back to base age when the frame doesn't pin a variant.
        if cast_node is not None:
            species_tag = (cast_node.species or "").strip()
            if species_tag and species_tag.lower() != "human":
                details.append(f"species: {species_tag}")
            active_age = ""
            if item is not None:
                # Frame may override via an active_age field if the writer
                # populated one; otherwise fall back to the cast's default.
                active_age = (
                    _compact_text(getattr(item, "active_age", ""))
                    or _compact_text(cast_node.age)
                )
            else:
                active_age = _compact_text(cast_node.age)
            if active_age:
                details.append(f"age: {active_age}")
        # Frame prompt text should name the declared state tag, not mint a
        # cast/age/state composite identifier. Age is already emitted as its
        # own field above, and the reference image locks the rendered variant.
        state_tag_for_prompt = ""
        if item is not None:
            state_tag_for_prompt = _compact_prompt_value(
                resolve_cast_state_tag(
                    getattr(item, "active_state_tag", ""),
                    getattr(item, "state", ""),
                )
            )
        if item is not None:
            # Gaze target rides next to eye_direction: resolve cast_/prop_ ids
            # to display names so the model reads "looking_at: Kael", not a
            # graph id. Non-entity targets (camera, off_screen, generic nouns)
            # pass through as authored.
            looking_at_value = _compact_prompt_value(getattr(item, "looking_at", ""))
            if looking_at_value:
                target_node = graph.cast.get(looking_at_value) or getattr(
                    graph, "props", {}
                ).get(looking_at_value)
                target_name = (
                    _compact_text(getattr(target_node, "name", ""))
                    if target_node is not None
                    else ""
                )
                if target_name:
                    looking_at_value = target_name
            emotion_value = _compact_prompt_value(getattr(item, "emotion", ""))
            try:
                emotion_intensity = float(getattr(item, "emotion_intensity", 0) or 0)
            except (TypeError, ValueError):
                emotion_intensity = 0.0
            if emotion_value and emotion_intensity > 0:
                emotion_value = f"{emotion_value} (intensity {emotion_intensity:.1f})"
            for label_name, value in (
                ("position", getattr(item, "position", "")),
                ("depth", getattr(item, "depth", "")),
                ("eye_direction", getattr(item, "eye_direction", "")),
                ("looking_at", looking_at_value),
                ("head_facing", getattr(item, "head_facing", "")),
                ("body_facing", getattr(item, "body_facing", "")),
                ("frame_role", getattr(item, "frame_role", "")),
                ("posture", getattr(item, "posture", "")),
                ("emotion", emotion_value),
                ("state", state_tag_for_prompt),
                ("action", getattr(item, "action", "")),
                ("movement", getattr(item, "movement", "")),
                ("acting_cue", getattr(item, "acting_cue", "")),
                ("interaction_document", getattr(item, "interaction_document", "")),
            ):
                cleaned = _compact_prompt_value(value)
                if cleaned:
                    details.append(f"{label_name}: {cleaned}")
            # Deterministic world-space anchor: combine the frame's camera
            # facing with this subject's screen side so the renderer knows
            # which cardinal wall/vista they stand against, keeping subjects
            # consistent across angle changes within the same location.
            world_position = _resolve_world_position(
                camera_facing, getattr(item, "position", ""), six_dir=camera_six_dir
            )
            if world_position:
                details.append(f"world_position: {world_position} side")
            props_held = [
                _compact_text(str(value))
                for value in (getattr(item, "props_held", []) or [])
                if _compact_text(str(value))
            ]
            if props_held:
                details.append(f"props_held: {', '.join(props_held)}")
            props_interacted = [
                _compact_text(str(value))
                for value in (getattr(item, "props_interacted", []) or [])
                if _compact_text(str(value))
            ]
            if props_interacted:
                details.append(f"props_interacted: {', '.join(props_interacted)}")
        lines.append(label + (": " + " | ".join(details) if details else ""))
    return lines


def _frame_visible_prop_lines(
    graph: NarrativeGraph,
    frame: FrameNode,
    visible_prop_ids: list[str],
) -> list[str]:
    prop_visible_by_id = {
        str(getattr(item, "prop_id", "") or ""): item
        for item in getattr(frame, "prop_visible", []) or []
        if str(getattr(item, "prop_id", "") or "")
    }
    lines: list[str] = []
    for prop_id in visible_prop_ids:
        prop_node = graph.props.get(prop_id)
        label = prop_id
        if prop_node and _compact_text(getattr(prop_node, "name", "")):
            label = f"{prop_id} ({_compact_text(prop_node.name)})"
        item = prop_visible_by_id.get(prop_id)
        details: list[str] = []
        if item is not None:
            for value in (
                getattr(item, "holder_cast_id", ""),
                getattr(item, "spatial_position", ""),
                getattr(item, "condition_or_action", ""),
            ):
                cleaned = _compact_text(str(value or ""))
                if cleaned:
                    details.append(cleaned)
        lines.append(label + (": " + " | ".join(details) if details else ""))
    return lines


def _frame_blocking_reference_enabled() -> bool:
    """Whether the directional engine's camera-POV render is attached to frames.

    Default OFF. The lightweight-3D camera-POV capture is bypassed in favor of
    the restored background_visual_description text-based background. Only
    ever attaches a TRUE 3D capture when explicitly re-enabled — the SVG
    top-down fallback is filtered upstream in ``resolve_frame_pov_reference``
    (the renderer contract says that schematic must never reach the image
    model). Set ``MORPHEUSWIRE_FRAME_BLOCKING_REFERENCE=1`` to turn the 3D
    blocking guide back on.
    """
    from pipeline.graph.directional import frame_blocking_reference_enabled

    return frame_blocking_reference_enabled()


def _frame_spatial_reference_enabled() -> bool:
    """Whether the packaged Media3D/act-frame camera plate is attached.

    This is intentionally separate from the legacy directional-engine flag:
    ``MORPHEUSWIRE_FRAME_SPATIAL_REFERENCE`` controls the current solid-lit
    grounding contract (default ON), while ``FRAME_BLOCKING_REFERENCE`` only
    controls the retired blocking-render fallback.
    """

    return os.getenv(
        "MORPHEUSWIRE_FRAME_SPATIAL_REFERENCE", "1"
    ).strip().lower() not in {"0", "false", "no", "off"}


def _frame_reference_images(
    graph: NarrativeGraph,
    frame: FrameNode,
    prompt_node: FramePromptNode | None,
    project_dir: str | Path | None,
) -> tuple[list[str], list[str], list[str], list[str], list[str]]:
    reference_images: list[str] = []
    cast_refs: list[str] = []
    location_refs: list[str] = []
    prop_refs: list[str] = []
    pov_refs: list[str] = []
    seen: set[str] = set()

    # FIRST image input: clean native3d camera-POV previs. Strongest ref slot so the model binds
    # composition (camera angle + subject placement) before identity + set.
    frame_id = str(getattr(frame, "frame_id", "") or "")
    legacy_blocking_enabled = _frame_blocking_reference_enabled()
    spatial_reference_enabled = (
        _frame_spatial_reference_enabled() and not legacy_blocking_enabled
    )
    if frame_id and project_dir and (
        spatial_reference_enabled or legacy_blocking_enabled
    ):
        try:
            from pathlib import Path as _Path

            _pd = _Path(project_dir)
            _safe = "".join(
                ch if ch.isalnum() or ch in "._-" else "_" for ch in frame_id
            )

            def _try_attach_cam_candidates() -> bool:
                """Attach first existing cam previs; returns True if attached."""
                nonlocal reference_images, seen, pov_refs
                for _cand in (
                    # Native clean conditioning plate only. Review/label plates
                    # are deliberately never sent to the image model.
                    _pd / "frames" / "grounding" / f"{_safe}_cam.png",
                    _pd / "frames" / "grounding" / f"{frame_id}_cam.png",
                ):
                    if _cand.is_file() and _cand.stat().st_size > 2048:
                        before = len(reference_images)
                        _direct_prompt_add_ref(
                            reference_images, seen, project_dir, str(_cand)
                        )
                        if len(reference_images) > before:
                            pov_refs.append(reference_images[-1])
                            return True
                return False

            # The typed act-frame pointer is the authority. Do not adopt a
            # possibly stale on-disk PNG before its intent/solve lineage.
            if spatial_reference_enabled:
                try:
                    from pipeline.spatial.act_frame import (
                        load_act_frame,
                        validate_act_frame_lineage,
                    )

                    _af = load_act_frame(
                        project_dir,
                        scene_id=str(getattr(frame, "scene_id", "") or ""),
                        beat_id=str(
                            getattr(frame, "parent_beat_id", None)
                            or getattr(frame, "beat_id", None)
                            or ""
                        ),
                        frame_id=frame_id,
                        ref=getattr(frame, "act_frame", None),
                    )
                    _clean = (
                        getattr(_af, "clean_pov_path", None)
                        or getattr(_af, "pov_path", None)
                        if _af is not None
                        else None
                    )
                    if _af is not None and validate_act_frame_lineage(
                        project_dir,
                        _af,
                        ref=getattr(frame, "act_frame", None),
                    ):
                        _clean = None
                    if _clean:
                        before = len(reference_images)
                        _direct_prompt_add_ref(
                            reference_images, seen, project_dir, _clean
                        )
                        if len(reference_images) > before:
                            pov_refs.append(reference_images[-1])
                except Exception:  # noqa: BLE001
                    pass

            # ON-DEMAND solid-lit previs: many runs never wrote frames/grounding
            # (or only wrote location rough grids). Without a cam plate the model
            # never sees placement/camera — regenerate one frame of native
            # grounding then re-attach. Phase 5's native gate determines whether
            # a failure is blocking; assembly itself remains side-effect safe.
            # The native grounding plate is a 3D solve. On a default
            # (spatial-off) run the frame is grounded by the Story Atom
            # sub_location view instead, so do not spin the engine up on demand.
            if not pov_refs and spatial_reference_enabled and _directional_engine_on():
                try:
                    from pipeline.spatial.grounding_pipeline import run_native_grounding

                    run_native_grounding(
                        project_dir,
                        graph=graph,
                        frame_ids=[frame_id],
                        save_graph=False,
                        max_frames=0,
                    )
                    _try_attach_cam_candidates()
                except Exception:  # noqa: BLE001
                    pass
        except Exception:  # noqa: BLE001 - grounding ref must never break assembly
            pass

        # Optional: live directional blocking render when explicitly enabled.
        if not pov_refs and legacy_blocking_enabled:
            try:
                from pipeline.graph.directional_bridge import resolve_frame_pov_reference

                pov_ref = resolve_frame_pov_reference(graph, frame_id, Path(project_dir))
            except Exception:  # noqa: BLE001 - blocking render must never break assembly
                pov_ref = None
            if pov_ref:
                before = len(reference_images)
                _direct_prompt_add_ref(reference_images, seen, project_dir, pov_ref)
                if len(reference_images) > before:
                    pov_refs.append(reference_images[-1])

    for cast_id in _frame_visible_cast_ids(graph, frame, prompt_node):
        visible_item = next(
            (
                item for item in getattr(frame, "cast_visible", []) or []
                if str(getattr(item, "cast_id", "") or "") == cast_id
            ),
            None,
        )
        before = len(reference_images)
        cast_ref = resolve_cast_state_reference_path(
            graph.cast.get(cast_id),
            visible_item,
            prompt_media_path=((prompt_node.cast_media_paths or {}).get(cast_id) if prompt_node else ""),
            project_dir=project_dir,
        )
        if not _prompt_is_cast_state_reference(cast_ref, cast_id):
            continue
        _direct_prompt_add_ref(
            reference_images,
            seen,
            project_dir,
            cast_ref,
        )
        if len(reference_images) > before:
            cast_refs.append(reference_images[-1])

    location_id = _compact_text(
        str(getattr(frame, "location_id", "") or (getattr(prompt_node, "location_id", "") if prompt_node else ""))
    )
    sublocations = getattr(graph, "sublocations", {}) or {}
    locations = getattr(graph, "locations", {}) or {}
    if location_id and (location_id in sublocations or location_id in locations):
        location = sublocations.get(location_id) or locations.get(location_id)
        # STEP 5(a): the location reference is the deterministic cardinal POINTER
        # (STEP 4). The ReferenceImageCollector resolves (pointer_id, camera_facing)
        # -> the single-direction cardinal image (locations/variants/{id}_{facing}
        # .png), recording CP_CARDINAL_LOCATION. This is consulted for EVERY frame:
        # _resolve_location uses the engine solve when the frame carries room-intent
        # and the frame's authored camera_facing text otherwise, and falls back to
        # the root grid composite / primary internally — so a frame without a
        # scene_intent still gets a direction-correct view instead of a static
        # same-for-every-shot primary. The legacy candidate scan below only runs
        # when no pointer resolves at all.
        cardinal_ref = ""
        frame_id = str(getattr(frame, "frame_id", "") or "")
        if frame_id and project_dir:
            try:
                resolved = ReferenceImageCollector(
                    graph, Path(project_dir)
                )._resolve_location(frame_id)
            except Exception:  # noqa: BLE001 - pointer must never break assembly
                resolved = None
            if resolved is not None and resolved.exists():
                cardinal_ref = str(resolved)
        location_candidates = [
            cardinal_ref,
            ((prompt_node.location_media_paths or {}).get(location_id) if prompt_node else ""),
            getattr(location, "media_path", ""),
            getattr(location, "primary_image_path", ""),
            location_primary_path(location_id),
        ]
        location_ref = next(
            (
                candidate
                for candidate in location_candidates
                if (cardinal_ref and candidate == cardinal_ref)
                or _prompt_is_sublocation_reference(candidate, location_id)
            ),
            "",
        )
        before = len(reference_images)
        _direct_prompt_add_ref(
            reference_images,
            seen,
            project_dir,
            location_ref,
        )
        if len(reference_images) > before:
            location_refs.append(reference_images[-1])

    for prop_id in _frame_visible_prop_ids(graph, frame, prompt_node):
        prop_node = graph.props.get(prop_id)
        visible_item = next(
            (
                item for item in getattr(frame, "prop_visible", []) or []
                if str(getattr(item, "prop_id", "") or "") == prop_id
            ),
            None,
        )
        before = len(reference_images)
        prop_ref = (
            ((prompt_node.prop_media_paths or {}).get(prop_id) if prompt_node else "")
            or getattr(visible_item, "media_path", "")
            or getattr(prop_node, "image_path", "")
            or prop_image_path(prop_id)
        )
        if not _prompt_is_prop_state_reference(prop_ref, prop_id):
            continue
        _direct_prompt_add_ref(
            reference_images,
            seen,
            project_dir,
            prop_ref,
        )
        if len(reference_images) > before:
            prop_refs.append(reference_images[-1])

    # IMAGE-INPUT ORDER (northstar Stage-4 contract, mirrored by the send
    # layer in pipeline/handlers/reference_pack.py so the legend numbering
    # below matches what actually ships):
    #   1) camera POV previs (angle + layout lock)
    #   2) location cardinal stills (set identity/materials — never override
    #      a present cam previs' solved camera)
    #   3) cast identity refs
    #   4) prop identity refs
    # When no previs exists, location/cast/prop still attach; location is never
    # promoted ahead of a present cam previs. Legend names each role.
    _ordered: list[str] = []
    _oseen: set[str] = set()
    for _group in (pov_refs, location_refs, cast_refs, prop_refs):
        for _r in _group:
            if _r not in _oseen:
                _oseen.add(_r)
                _ordered.append(_r)
    reference_images = _ordered

    return reference_images, cast_refs, location_refs, prop_refs, pov_refs


def _frame_reference_legend_lines(
    reference_images: list[str],
    pov_refs: list[str],
    cast_refs: list[str],
    location_refs: list[str],
    prop_refs: list[str],
    cast_names: Mapping[str, str] | None = None,
) -> list[str]:
    """One labeled line per attached reference image, in attach order.

    nano-banana-2 binds references far more reliably when each image's ROLE is
    named in the text ("labeled refs" lab finding). The previs line carries the
    construction directive: match its camera and subject placement, take nothing
    else from it.
    """
    from media.paths import reference_category_for_path

    pov = set(pov_refs)
    cast = set(cast_refs)
    loc = set(location_refs)
    props = set(prop_refs)
    lines: list[str] = []
    for i, ref in enumerate(reference_images, start=1):
        if ref in pov:
            lines.append(
                f"image {i} — CLEAN NATIVE 3D PREVIS of THIS exact shot: match its "
                "camera position, lens angle, architecture, figure silhouettes, "
                "subject scale, and prop placement EXACTLY. It is text-free neutral "
                "massing and supplies geometry only; take final identity, materials, "
                "wardrobe, lighting, and style from the following references/prompt."
            )
        elif ref in cast:
            name = ""
            if cast_names:
                stem = Path(ref).stem
                for cid, cname in cast_names.items():
                    if stem.startswith(cid) or cid in ref:
                        name = cname
                        break
            label = f" ({name})" if name else ""
            lines.append(
                f"image {i} — cast identity reference{label}: lock this person's "
                "likeness, face, and wardrobe exactly."
            )
        elif ref in loc:
            lines.append(
                f"image {i} — LOCATION reference: the canonical background for this "
                "frame; reproduce this place faithfully."
            )
        elif ref in props:
            lines.append(
                f"image {i} — prop reference: depict this object faithfully where "
                "the blocking places it."
            )
        elif reference_category_for_path(str(ref)) == "previous":
            # Defensive: the live path appends the prior frame AFTER this
            # legend renders (apply_frame_continuity_ladder), where the pack
            # preamble + CONTINUITY LADDER anchor line name it. This branch
            # covers any caller whose reference list already carries a
            # frames/* path at assembly time.
            lines.append(
                f'image {i} — previous-frame continuity guide (center-stamped "(prior '
                'frame)"): match its background architecture, lighting, and time of '
                "day; do NOT copy its camera framing or subject positions, and never "
                "render the stamp text."
            )
        else:
            lines.append(f"image {i} — supplementary reference.")
    return lines


def _frame_prompt_node_sheet_text(
    graph: NarrativeGraph,
    prompt_node: FramePromptNode | None,
    frame: FrameNode,
) -> str:
    sections: list[str] = []
    cast_lines: list[str] = []
    for item in getattr(frame, "cast_visible", []) or []:
        cast_id = _compact_text(str(getattr(item, "cast_id", "") or ""))
        if not cast_id:
            continue
        cast_node = graph.cast.get(cast_id)
        name = _compact_text(str(getattr(cast_node, "name", "") or cast_id))
        cast_lines.append(f"{name}:")
        cast_lines.append(f"  cast_id: {cast_id}")
        resolved_state = _compact_text(str(((prompt_node.cast_state_prompts or {}) if prompt_node else {}).get(cast_id) or ""))
        if resolved_state:
            cast_lines.append(f"  state_description: {resolved_state}")
        sheet_looking_at = _compact_prompt_value(getattr(item, "looking_at", ""))
        if sheet_looking_at:
            sheet_target = graph.cast.get(sheet_looking_at) or graph.props.get(sheet_looking_at)
            sheet_target_name = (
                _compact_text(getattr(sheet_target, "name", ""))
                if sheet_target is not None
                else ""
            )
            if sheet_target_name:
                sheet_looking_at = sheet_target_name
        for label, value in (
            ("position", getattr(item, "position", "")),
            ("depth", getattr(item, "depth", "")),
            ("eye_direction", getattr(item, "eye_direction", "")),
            ("looking_at", sheet_looking_at),
            ("head_facing", getattr(item, "head_facing", "")),
            ("body_facing", getattr(item, "body_facing", "")),
            ("frame_role", getattr(item, "frame_role", "")),
            ("posture", getattr(item, "posture", "")),
            ("emotion", getattr(item, "emotion", "")),
            ("state", getattr(item, "state", "")),
            ("action", getattr(item, "action", "")),
            ("movement", getattr(item, "movement", "")),
            ("acting_cue", getattr(item, "acting_cue", "")),
            ("interaction_document", getattr(item, "interaction_document", "")),
        ):
            text = _compact_prompt_value(value)
            if text:
                cast_lines.append(f"  {label}: {text}")
        props_held = [
            _compact_text(str(value))
            for value in (getattr(item, "props_held", []) or [])
            if _compact_text(str(value))
        ]
        if props_held:
            cast_lines.append(f"  props_held: {', '.join(props_held)}")
        props_interacted = [
            _compact_text(str(value))
            for value in (getattr(item, "props_interacted", []) or [])
            if _compact_text(str(value))
        ]
        if props_interacted:
            cast_lines.append(f"  props_interacted: {', '.join(props_interacted)}")
        media_path = _compact_text(str(((prompt_node.cast_media_paths or {}) if prompt_node else {}).get(cast_id) or getattr(item, "media_path", "") or ""))
        if media_path:
            cast_lines.append(f"  reference_image: {media_path}")
    if cast_lines:
        sections.append("cast:\n" + "\n".join(cast_lines))

    prop_lines: list[str] = []
    for item in getattr(frame, "prop_visible", []) or []:
        prop_id = _compact_text(str(getattr(item, "prop_id", "") or ""))
        if not prop_id:
            continue
        prop_node = graph.props.get(prop_id)
        name = _compact_text(str(getattr(prop_node, "name", "") or prop_id))
        prop_lines.append(f"{name}:")
        prop_lines.append(f"  prop_id: {prop_id}")
        for label, value in (
            ("holder_cast_id", getattr(item, "holder_cast_id", "")),
            ("state", getattr(item, "state", "")),
            ("active_state_tag", getattr(item, "active_state_tag", "")),
            ("condition_or_action", getattr(item, "condition_or_action", "")),
        ):
            text = _compact_text(str(value or ""))
            if text:
                prop_lines.append(f"  {label}: {text}")
        media_path = _compact_text(str(((prompt_node.prop_media_paths or {}) if prompt_node else {}).get(prop_id) or getattr(item, "media_path", "") or ""))
        if media_path:
            prop_lines.append(f"  reference_image: {media_path}")
    if prop_lines:
        sections.append("props:\n" + "\n".join(prop_lines))

    location_lines: list[str] = []
    location_id = _compact_text(str(getattr(frame, "location_id", "") or (prompt_node.location_id if prompt_node else "") or ""))
    if location_id:
        location_lines.append(f"location_id: {location_id}")
    location_prompt = _compact_text(prompt_node.location_prompt_text if prompt_node else "")
    if location_prompt:
        location_lines.append(f"context: {location_prompt}")
    if location_lines:
        sections.append("location_background:\n" + "\n".join(f"  {line}" for line in location_lines))
    return "\n\n".join(sections).strip()


def _frame_directional_view_lines(graph: NarrativeGraph, frame: FrameNode) -> list[str]:
    """Deterministic camera-facing location view for a frame.

    Selects the location's authored directional description
    (northfacing/southfacing/…) that matches the frame's ``camera_facing``
    and emits it as a locked anchor so the renderer reproduces the
    established view instead of inventing a fresh wall/vista per frame.
    """
    camera_facing = str(getattr(frame, "camera_facing", "") or "").strip()
    location_id = str(getattr(frame, "location_id", "") or "").strip()
    # The authored numeric camera setup (rig/focus/global + orbit/height/
    # distance), projected to text at contract render — under bypass this is
    # the only route the cinematographer's setup has to the model. It must
    # ship even when the frame has no resolvable facing/location (the weak-
    # directional case is exactly where the authored camera matters most).
    lines: list[str] = []
    camera_setup = str(getattr(frame, "camera_setup", "") or "").strip()
    if camera_setup:
        lines.append(f"Authored camera setup: {camera_setup}.")
    if not location_id:
        return lines
    loc = (getattr(graph, "sublocations", {}) or {}).get(location_id) or graph.locations.get(location_id)
    resolved = resolve_directional_view(loc, camera_facing)
    facing = resolved["camera_facing"]
    if not facing:
        return lines
    lines.insert(0, f"Camera faces {facing} relative to scene geography.")
    view_text = resolved["view_text"]
    if view_text:
        lines.append(
            f"Established {facing}-facing view in this location: {view_text}. "
            "Reproduce this as the background; do not invent a different "
            "wall, vista, or orientation for this location."
        )
    return lines



def _frame_continuity_context_lines(
    graph: NarrativeGraph,
    frame: FrameNode,
    frame_id: str,
) -> list[str]:
    """Narrative-temporal context lines (restored from the pre-engine prompt era).

    Previous/current/next beat one-liners plus deterministic cast
    entering/leaving deltas derived from consecutive frames' cast_visible —
    graph-derived (never free prose), so it cannot drift from the contracts.
    A scene boundary is announced instead of cross-scene continuity.
    """
    order = list(getattr(graph, "frame_order", []) or [])
    try:
        idx = order.index(frame_id)
    except ValueError:
        return []

    def _beat(f: FrameNode | None) -> str:
        if f is None:
            return ""
        for attr in ("narrative_beat", "action_summary", "source_text"):
            value = _compact_text(str(getattr(f, attr, "") or ""))
            if value:
                return value[:140]
        return ""

    def _scene(f: FrameNode | None) -> str:
        if f is None:
            return ""
        return str(getattr(f, "scene_id", "") or getattr(f, "beat_id", "") or "").strip()

    def _cast_ids(f: FrameNode | None) -> set[str]:
        ids: set[str] = set()
        for item in (getattr(f, "cast_visible", []) or []):
            cid = str(getattr(item, "cast_id", "") or "").strip()
            if cid:
                ids.add(cid)
        return ids

    prev_frame = graph.frames.get(order[idx - 1]) if idx > 0 else None
    next_frame = graph.frames.get(order[idx + 1]) if idx + 1 < len(order) else None

    lines: list[str] = []
    same_scene_prev = prev_frame is not None and _scene(prev_frame) == _scene(frame)
    if prev_frame is None:
        lines.append("This is the FIRST frame of the film.")
    elif not same_scene_prev:
        lines.append("This frame OPENS a new scene — a deliberate location/time change from the previous shot.")
    else:
        prev_beat = _beat(prev_frame)
        if prev_beat:
            lines.append(f"Previous beat: {prev_beat}")

    current_beat = _beat(frame)
    if current_beat:
        lines.append(f"Current beat: {current_beat}")

    if next_frame is not None and _scene(next_frame) == _scene(frame):
        next_beat = _beat(next_frame)
        if next_beat:
            lines.append(f"Next beat (do not depict yet): {next_beat}")

    if same_scene_prev:
        prev_cast = _cast_ids(prev_frame)
        cur_cast = _cast_ids(frame)
        entering = sorted(cur_cast - prev_cast)
        leaving = sorted(prev_cast - cur_cast)
        if entering:
            lines.append(
                "Cast ENTERING frame this shot (absent from the previous shot): "
                + ", ".join(entering)
            )
        if leaving:
            lines.append(
                "Cast LEAVING frame (visible in the previous shot, NOT in this one — do not render): "
                + ", ".join(leaving)
            )
    return lines


def _frame_pose_trail_lines(
    graph: NarrativeGraph,
    frame: FrameNode,
    frame_id: str,
    *,
    max_history: int = 3,
) -> list[str]:
    """Per-cast pose transition trail (restored May-16 POSE LOCK capability).

    Walks back over up to ``max_history`` same-scene frames and emits each
    visible cast member's recent posture/action evolution ending at this
    frame's pose, with lock language — so the model treats the pose as a step
    in a continuous performance rather than re-rolling posture every shot.
    Graph-derived (cast_visible posture/action), never free prose.
    """
    order = list(getattr(graph, "frame_order", []) or [])
    try:
        idx = order.index(frame_id)
    except ValueError:
        return []
    scene = str(getattr(frame, "scene_id", "") or "").strip()

    def _pose_of(f: FrameNode | None, cast_id: str) -> str:
        for item in (getattr(f, "cast_visible", []) or []):
            if str(getattr(item, "cast_id", "") or "") != cast_id:
                continue
            raw_posture = getattr(item, "posture", "") or ""
            posture = _compact_text(str(getattr(raw_posture, "value", raw_posture) or "")).lower()
            action = _compact_text(str(getattr(item, "action", "") or ""))
            if posture and action and posture.lower() not in action.lower():
                return f"{posture} ({action[:60]})"
            return action[:70] or posture
        return ""

    prior_frames: list[FrameNode] = []
    for back in range(idx - 1, -1, -1):
        prior = graph.frames.get(order[back])
        if prior is None or str(getattr(prior, "scene_id", "") or "").strip() != scene:
            break
        prior_frames.append(prior)
        if len(prior_frames) >= max_history:
            break
    prior_frames.reverse()
    if not prior_frames:
        return []

    lines: list[str] = []
    for item in (getattr(frame, "cast_visible", []) or []):
        cast_id = str(getattr(item, "cast_id", "") or "").strip()
        if not cast_id:
            continue
        current = _pose_of(frame, cast_id)
        trail = [p for p in (_pose_of(f, cast_id) for f in prior_frames) if p]
        if not trail or not current:
            continue
        steps = trail + [f"NOW: {current}"]
        lines.append(
            f"{cast_id} pose trail: " + " -> ".join(steps)
            + ". Continue this evolution coherently; do not reset to an earlier "
            "pose or invent an unrelated posture unless the blocking calls for it."
        )
    return lines


def _frame_color_key_lines(
    graph: NarrativeGraph,
    frame: FrameNode,
    visible_cast_ids: list[str],
    visible_prop_ids: list[str],
    project_dir: str | Path | None,
) -> list[str]:
    """STEP 4(c) — the blocking color-key legend for the frame prompt.

    When the frame carries a ``scene_intent`` (room-intent) AND an identity
    registry exists (``creative_output/scene_identity.json``), build the
    ``color_index.color_key_line`` legend so the model maps each colored shape in
    the attached calculator/blocking renders to its named subject
    (``Mei = blue; Lin = crimson; Go Board = sage``).

    The color-key legend was sourced from the legacy ``scene_identity.json``
    registry, which was written only by the retired manifest phases. With that
    lineage removed there is no registry on disk, so this section is always
    dropped and the prompt is unchanged. Never raises.
    """
    return []


def _assemble_image_prompt_from_frame_prompt_node(
    graph: NarrativeGraph,
    frame_id: str,
    project_dir: str | Path | None,
) -> dict | None:
    prompt_node = _prompt_node_for_frame(graph, frame_id)
    # Prefer graph.frames as authoritative. Nested prompt_node.frame is often a
    # Stage-1 snapshot that still lists every project prop as off_screen/on-body;
    # using it for ref packing reintroduces cross-scene prop flood after repairs.
    frame = graph.frames.get(frame_id)
    if frame is None and prompt_node is not None:
        frame = getattr(prompt_node, "frame", None)
    if frame is None:
        return None

    # STEP 5(a): when this frame carries JSON room-intent (scene_intent) and its
    # location has a floorplan, solve the directional geometry ONCE here and
    # project it onto the graph before the prompt + references are built:
    #   - frame.camera_facing  <- engine solve   (CP_CAMERA_FACING / source=engine)
    #   - each FrameCastVisible <- engine blocking (CP_BLOCKING     / source=engine)
    # Downstream prompt assembly (_frame_visible_cast_lines,
    # _frame_directional_view_lines) and the location pointer
    # (ReferenceImageCollector._resolve_location, STEP 4) then consume these
    # engine-resolved values. Additive + fail-safe: a no-op when room-intent is
    # absent (legacy LLM screen-space path applies) and never raises.
    try:
        from pipeline.graph.directional_bridge import apply_frame_geometry

        apply_frame_geometry(graph, frame_id, frame_override=frame)
    except Exception:  # noqa: BLE001 - the directional solve must never break assembly
        pass

    reference_images, cast_refs, location_refs, prop_refs, pov_refs = _frame_reference_images(
        graph,
        frame,
        prompt_node,
        project_dir,
    )
    _cast_names = {
        cid: str(getattr(node, "name", "") or "")
        for cid, node in (getattr(graph, "cast", {}) or {}).items()
    }
    reference_legend_lines = _frame_reference_legend_lines(
        reference_images, pov_refs, cast_refs, location_refs, prop_refs, _cast_names
    )
    reference_manifest = _direct_prompt_reference_manifest(
        project_dir,
        frame_id,
        cast_refs,
        location_refs,
        prop_refs,
    )

    style_prefix = _resolve_style_prefix(graph)
    _grounding = _live_action_grounding_clause(graph)
    if _grounding:
        # Reinforce the live-action lock in the frame prompt too (frames are
        # primarily reference-conditioned, but the text prompt still nudges the
        # model away from the anime prior for fantastical characters).
        style_prefix = (style_prefix.rstrip() + " " + _grounding + " ").lstrip()
    visible_cast_ids = _frame_visible_cast_ids(graph, frame, prompt_node)
    visible_prop_ids = _frame_visible_prop_ids(graph, frame, prompt_node)
    visible_cast_lines = _frame_visible_cast_lines(graph, frame, visible_cast_ids)
    visible_prop_lines = _frame_visible_prop_lines(graph, frame, visible_prop_ids)
    # Product frame_handler (spatial-off default): single hidden-instruction
    # lead from Morpheuswire.io.md / R_templates/frame_no_spatial.md. Optional
    # MORPHEUSWIRE_FRAME_EDIT_MODE collapses to an img2img pose-lock edit.
    from pipeline.frame_prompt_preset import frame_still_hidden_instruction

    hidden_instruction = frame_still_hidden_instruction()
    # frame.shot_description is emitted exactly ONCE, under the "DRIVING SHOT
    # DESCRIPTION" frame_field below. It used to ALSO be appended here as a bare
    # lead line, duplicating the entire shot directive in every frame prompt.
    lead = [
        hidden_instruction,
        _compact_text(style_prefix),
    ]
    # Inter-cast relations carved by the context-pack assembler at FCP
    # build time (`graph.cast_to_cast_relations[frame_id]`, audit G7 —
    # beat-keyed entries are read only as a legacy fallback for snapshots
    # carved before the per-frame keying). When present the frame agent
    # treats these as advisory constraints on which cast MUST appear in
    # VISIBLE CAST and how they face each other — the authoritative
    # per-cast blocking still comes from FrameCastVisible.
    beat_id_for_relations = _frame_beat_id(frame) or getattr(frame, "scene_id", "")
    cast_to_cast_lines: list[str] = []
    relations_map = getattr(graph, "cast_to_cast_relations", {}) or {}
    if frame_id in relations_map:
        relations_source = relations_map.get(frame_id, [])
    elif beat_id_for_relations and beat_id_for_relations in relations_map:
        relations_source = relations_map.get(beat_id_for_relations, [])
    else:
        relations_source = []
    cast_to_cast_lines = [
        str(rel).strip()
        for rel in relations_source
        if str(rel or "").strip()
    ]

    # Reciprocal Keyframe Model: the image is the held anchor pose. Render the
    # frozen pose (frame_state), never the motion the video clip will carry.
    held_pose = str(getattr(frame, "frame_state", "") or "").strip()
    anchor_role = str(getattr(frame, "anchor_role", "") or "").strip()
    held_pose_lines: list[str] = []
    if held_pose:
        prefix = f"({anchor_role} anchor) " if anchor_role else ""
        held_pose_lines.append(
            f"{prefix}Render this exact held pose as a still — frozen, no motion blur "
            f"and no mid-action: {held_pose}"
        )
    # POSE LOCK trail (May-16 capability, graph-derived): each cast member's
    # recent same-scene pose evolution ending at this frame, with lock language.
    held_pose_lines.extend(_frame_pose_trail_lines(graph, frame, frame_id))
    # B4: dialogue delivery shapes the visible expression/staging (not the
    # spoken words — the still never renders text).
    # Dialogue presence is computed from the SAME union the video assembler
    # uses — frame-owned turns OR span/legacy-registry records (audit G5):
    # a bridge frame inside a dialogue span needs staged dialogue, and the
    # prompt-pair validator hard-errors on an image/video mismatch.
    dialogue_records = _dialogue_records_for_prompt(graph, frame_id)
    dialogue_present = _frame_dialogue_present(frame) or bool(dialogue_records)
    delivery_lines: list[str] = []
    if dialogue_present:
        tone = str(getattr(frame, "tone_delivery", "") or "").strip()
        env = getattr(frame, "dialogue_environment", None)
        medium = str(getattr(env, "medium", "") or "").strip() if env is not None else ""
        intensity = str(getattr(env, "intensity", "") or "").strip() if env is not None else ""
        if tone:
            delivery_lines.append(f"delivery/expression: {tone}")
        if intensity:
            delivery_lines.append(f"intensity: {intensity}")
        if medium:
            delivery_lines.append(f"speaking medium — stage accordingly (e.g. holding a {medium}): {medium}")

    color_key_lines = _frame_color_key_lines(
        graph, frame, visible_cast_ids, visible_prop_ids, project_dir
    )
    # Focal hierarchy: SUBJECT COUNT counts only cast actually rendered in
    # this shot (engine/contract can stage cast off_screen for solos, OTS,
    # and inserts — counting them forced every frame back into a group shot),
    # and the FOCAL SUBJECT section names who the shot is about so the model
    # has a focal hierarchy instead of N equal subjects.
    _cv_by_id = {
        str(getattr(item, "cast_id", "") or ""): item
        for item in getattr(frame, "cast_visible", []) or []
    }

    def _cv_field(cid: str, field: str) -> str:
        rec = _cv_by_id.get(cid)
        if rec is None:
            return ""
        raw = getattr(rec, field, "")
        # frame_role (and friends) are enums on the graph model — compare the
        # enum VALUE, not str(Enum) ("CastFrameRole.SUBJECT" never matches).
        raw = getattr(raw, "value", raw)
        return str(raw or "").strip().lower()

    position_on_screen_cast_ids = [
        cid for cid in visible_cast_ids if _cv_field(cid, "position") != "off_screen"
    ]
    subject_text = "\n".join(
        _compact_text(str(getattr(frame, attr, "") or ""))
        for attr in (
            "shot_description",
            "video_optimized_prompt_block",
            "action_summary",
            "narrative_beat",
            "source_text",
        )
    )
    on_screen_cast_ids = effective_rendered_cast_ids(
        visible_cast_ids=visible_cast_ids,
        position_on_screen_cast_ids=position_on_screen_cast_ids,
        current_frame_text=subject_text,
    )
    off_screen_cast_ids = [
        cid for cid in visible_cast_ids if cid not in set(on_screen_cast_ids)
    ]
    subject_count_lines = [f"Exactly {len(on_screen_cast_ids)} visible subject(s)."]
    if off_screen_cast_ids:
        subject_count_lines.append(
            "Deliberately OUT of this shot (do NOT render): "
            + ", ".join(off_screen_cast_ids)
        )

    def _cast_display(cid: str) -> str:
        node = graph.cast.get(cid)
        name = _compact_text(getattr(node, "name", "")) if node is not None else ""
        return f"{cid} ({name})" if name else cid

    focal_ids = [
        cid for cid in on_screen_cast_ids if _cv_field(cid, "frame_role") == "subject"
    ]
    partial_ids = [
        cid for cid in on_screen_cast_ids if _cv_field(cid, "frame_role") == "partial"
    ]
    focal_lines: list[str] = []
    if focal_ids:
        focal_lines.append(
            "This shot is ABOUT: "
            + ", ".join(_cast_display(cid) for cid in focal_ids)
            + " — compose the frame for them (framing, focus, light); other cast support."
        )
    if partial_ids:
        focal_lines.append(
            "Partial presence (edge of frame, foreground shoulder, or occluded — not a full subject): "
            + ", ".join(_cast_display(cid) for cid in partial_ids)
        )
    shot_type_text = _compact_text(getattr(frame, "shot_type", ""))
    target_focus_text = _compact_text(getattr(frame, "target_focus", ""))
    if shot_type_text or target_focus_text:
        focal_lines.append(
            "Coverage: "
            + " — ".join(
                part
                for part in (
                    shot_type_text.replace("_", " "),
                    f"focus on {target_focus_text.replace('_', ' ')}" if target_focus_text else "",
                )
                if part
            )
        )
    frame_fields = [
        _format_section("IMAGE INPUTS (your materials, in attach order)", reference_legend_lines),
        _format_section("DRIVING SHOT DESCRIPTION", [getattr(frame, "shot_description", "")]),
        _format_section(
            "CONTINUITY CONTEXT",
            _frame_continuity_context_lines(graph, frame, frame_id),
        ),
        _format_section("HELD POSE (still anchor)", held_pose_lines),
        _format_section("DIALOGUE DELIVERY (visible cue only)", delivery_lines),
        _format_section("CAMERA FACING + LOCATION VIEW (locked)", _frame_directional_view_lines(graph, frame)),
        _format_section("BLOCKING COLOR KEY", color_key_lines),
        _format_section("SUBJECT COUNT", subject_count_lines),
        _format_section("FOCAL SUBJECT", focal_lines),
        _format_section(
            "SPATIAL GROUNDING",
            list(getattr(frame, "spatial_grounding", None) or []),
        ),
        _format_section("VISIBLE CAST", visible_cast_lines),
        _format_section("CAST-TO-CAST RELATIONS (advisory)", cast_to_cast_lines),
        _format_section("VISIBLE PROPS", visible_prop_lines),
        _format_section("WORLD VISUAL CONTEXT", [_reference_world_prompt(graph, "frame", prompt_node)]),
        # BACKGROUND ships LAST: every other section (cast, props, blocking,
        # world context) is established first, then the background visual
        # description closes out the prompt as the final word on the room.
        _format_section("BACKGROUND", [getattr(frame, "background_visual_description", "")]),
    ]
    # FRAME EDIT MODE: PREPEND the directional engine's solved FORM (camera + each
    # subject's facing/gaze) with an authoritative "hold orientation, do not face
    # camera" directive. Without this, the img2img edit collapses every shot into a
    # lens-facing portrait because the front-facing cast reference dominates and the
    # solved orientation sits buried mid-prompt.
    if os.getenv("MORPHEUSWIRE_FRAME_EDIT_MODE", "").strip().lower() in ("1", "true", "yes"):
        _df_lines = [
            "The blocking engine SOLVED the camera and every subject's body/head facing "
            "and gaze. Reproduce that orientation EXACTLY: each subject is engaged with "
            "the scene and the other subjects — they do NOT face or look into the camera "
            "unless their eye_direction is 'at_camera'. Never turn a profile or "
            "three-quarter-away subject into a camera-facing portrait; keep each gaze on "
            "its stated target.",
        ]
        _df_lines.extend(_frame_directional_view_lines(graph, frame))
        _df_lines.append(
            "Each subject's exact body_facing / head_facing / eye_direction / looking_at "
            "is listed under VISIBLE CAST below and is AUTHORITATIVE for orientation."
        )
        frame_fields = [
            _format_section(
                "DIRECTIONAL FORM — ORIENTATION IS AUTHORITATIVE (prepended)", _df_lines
            )
        ] + frame_fields
    prompt = "\n\n".join(
        section
        for section in [
            "\n".join(_compact_text(line) for line in lead if _compact_text(line)),
            *frame_fields,
        ]
        if section
    ).strip()
    prompt_sheet_nodes_text = _frame_prompt_node_sheet_text(graph, prompt_node, frame)
    ref_images = list(reference_images)
    beat_id = _frame_beat_id(frame)
    return {
        "frame_id": frame_id,
        "beat_id": beat_id,
        "scene_id": beat_id,
        "sequence_index": getattr(frame, "sequence_index", 0),
        "prompt": prompt,
        "prompt_sheet_nodes_text": prompt_sheet_nodes_text,
        "ref_images": ref_images,
        "reference_images": reference_images,
        "reference_manifest": reference_manifest,
        "cast_bible_snapshot": None,
        "position_block_tokens": [],
        "size": SIZE_PRESET_MAP.get(graph.project.aspect_ratio, "landscape_16_9"),
        "out_path": frame_image_path(frame_id),
        "style_prefix_used": style_prefix,
        "dialogue_present": dialogue_present,
        "dialogue_coverage_roles": _frame_dialogue_coverage_roles(graph, frame_id, dialogue_records),
        "dialogue_coverage_ids": _frame_dialogue_coordinates(frame),
        "frame_state": str(getattr(frame, "frame_state", "") or ""),
        "anchor_role": str(getattr(frame, "anchor_role", "") or ""),
        "creative_freedom": normalize_creative_freedom_tier(
            getattr(graph.project, "creative_freedom", "")
        ),
        "dialogue_policy": str(getattr(graph.project, "dialogue_policy", "") or ""),
        "directing": {},
        "assembled_from": "frame_prompt_node",
    }


def frame_prompt_node_to_handler_prompt(
    graph: NarrativeGraph,
    frame_id: str,
    project_dir: str | Path | None = None,
) -> dict:
    """Build the direct FrameHandler prompt dict from FrameNode/FramePromptNode.

    Fresh Stage 1/Stage 2 graphs use this path. It reads FrameNode truth fields
    plus any resolved FramePromptNode reference media, then returns the exact
    dict consumed by ``sw_generate_frame`` / FrameHandler.
    """
    prompt = _assemble_image_prompt_from_frame_prompt_node(graph, frame_id, project_dir)
    if prompt is None:
        raise KeyError(f"FrameNode missing for {frame_id}")
    return prompt


def assemble_image_prompt(graph: NarrativeGraph, frame_id: str,
                          project_dir: str | Path | None = None,
                          refs: dict | None = None) -> dict:
    """Build a Phase 5 image prompt directly from FrameNode visual fields."""
    prompt = _assemble_image_prompt_from_frame_prompt_node(graph, frame_id, project_dir)
    if prompt is None:
        raise KeyError(f"FrameNode missing for {frame_id}")
    return prompt


def assemble_frame_prompt(graph: NarrativeGraph, frame_id: str,
                          project_dir: str | Path | None = None,
                          refs: dict | None = None) -> dict:
    """Public rebuild entry point for Phase 5 frame prompts."""
    return assemble_image_prompt(graph, frame_id, project_dir=project_dir, refs=refs)


# ═══════════════════════════════════════════════════════════════════════════════
# VIDEO PROMPT ASSEMBLY
# ═══════════════════════════════════════════════════════════════════════════════


def _prompt_path_to_project_relative(project_dir: str | Path | None, path_value: str | Path | None) -> str:
    raw = str(path_value or "").strip()
    if not raw:
        return ""
    path = Path(raw)
    if not project_dir:
        return path.as_posix()
    project_path = Path(project_dir)
    if path.is_absolute():
        try:
            return path.relative_to(project_path).as_posix()
        except ValueError:
            return path.as_posix()
    return path.as_posix()


def _dedupe_prompt_paths(paths: list[str]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for path in paths:
        value = str(path or "").strip()
        if not value or value in seen:
            continue
        seen.add(value)
        ordered.append(value)
    return ordered


def _first_media_candidate(project_dir: str | Path | None, candidates: list[str]) -> str:
    normalized = _dedupe_prompt_paths([
        _prompt_path_to_project_relative(project_dir, candidate)
        for candidate in candidates
    ])
    if not normalized:
        return ""
    if not project_dir:
        return normalized[0]
    project_path = Path(project_dir)
    for rel in normalized:
        candidate_path = Path(rel)
        if not candidate_path.is_absolute():
            candidate_path = project_path / candidate_path
        if candidate_path.exists():
            return rel
    return normalized[0]


def _frame_cast_visible_records(
    graph: NarrativeGraph,
    frame: dict | FrameNode,
    frame_id: str,
    visible_cast_ids: list[str],
    *,
    project_dir: str | Path | None,
) -> tuple[list[dict], dict[str, str]]:
    frame_prompt_node = (
        getattr(graph, "frame_prompt_nodes", {}).get(frame_id)
        if getattr(graph, "frame_prompt_nodes", None)
        else None
    )
    raw_visible = (
        frame.get("cast_visible", [])
        if isinstance(frame, dict)
        else getattr(frame, "cast_visible", [])
    ) or []
    visible_by_id: dict[str, object] = {}
    for item in raw_visible:
        cast_id = str(item.get("cast_id") if isinstance(item, dict) else getattr(item, "cast_id", "")).strip()
        if cast_id and cast_id not in visible_by_id:
            visible_by_id[cast_id] = item

    ordered_cast_ids = _dedupe_prompt_paths(
        list(visible_cast_ids or [])
        + [
            str(item.get("cast_id") if isinstance(item, dict) else getattr(item, "cast_id", "")).strip()
            for item in raw_visible
        ]
    )
    records: list[dict] = []
    media_paths: dict[str, str] = {}
    for cast_id in ordered_cast_ids:
        cast_node = graph.cast.get(cast_id)
        item = visible_by_id.get(cast_id)

        def item_value(key: str) -> str:
            if item is None:
                return ""
            if isinstance(item, dict):
                return str(item.get(key, "") or "").strip()
            return str(getattr(item, key, "") or "").strip()

        state_tag = item_value("state") or "base"
        prompt_node_media = ""
        if frame_prompt_node and getattr(frame_prompt_node, "cast_media_paths", None):
            prompt_node_media = str(frame_prompt_node.cast_media_paths.get(cast_id, "") or "")
        media_path = _first_media_candidate(
            project_dir,
            [
                item_value("media_path"),
                prompt_node_media,
            ],
        )
        if media_path:
            media_paths[cast_id] = media_path
        state_description = ""
        if frame_prompt_node and getattr(frame_prompt_node, "cast_state_prompts", None):
            state_description = str(frame_prompt_node.cast_state_prompts.get(cast_id, "") or "").strip()
        records.append({
            "cast_id": cast_id,
            "name": str(getattr(cast_node, "name", "") or cast_id) if cast_node else cast_id,
            "state": state_tag,
            "state_description": state_description,
            "position": item_value("position"),
            "depth": item_value("depth"),
            "head_facing": item_value("head_facing"),
            "body_facing": item_value("body_facing"),
            "interaction_document": item_value("interaction_document"),
            "media_path": media_path,
        })
    return records, media_paths


def assemble_video_prompt(graph: NarrativeGraph, frame_id: str,
                          project_dir: str | Path | None = None,
                          refs: dict | None = None) -> dict:
    """Build a Grok native-audio video prompt directly from FrameNode fields."""
    frame = graph.frames.get(frame_id)
    if frame is None:
        raise KeyError(f"FrameNode missing for {frame_id}")
    prompt_node = _prompt_node_for_frame(graph, frame_id)
    visible_cast_ids = _frame_visible_cast_ids(graph, frame, prompt_node)
    visible_prop_ids = _frame_visible_prop_ids(graph, frame, prompt_node)
    dialogue_records = _dialogue_records_for_prompt(graph, frame_id)
    dialogue_present = _frame_dialogue_present(frame) or bool(dialogue_records)

    reference_images: list[str] = []
    collector = ReferenceImageCollector(graph, Path(project_dir)) if project_dir else None
    if collector is not None:
        reference_images = [
            str(path.relative_to(Path(project_dir)).as_posix())
            for path in collector.get_video_reference_list(frame_id, max_refs=5)
            if path.exists()
        ]
    cast_bible_snapshot = _load_cast_bible_snapshot(
        graph,
        frame_id=frame_id,
        project_dir=project_dir,
        cast_ids=visible_cast_ids,
    )
    if not _compact_text(getattr(frame, "shot_description", "")):
        raise ValueError(f"{frame_id}: missing FrameNode.shot_description for video prompt assembly")

    # Real camera motion for the video model: the composition.movement token
    # survives typed on the frame node (was hardcoded "as described", which
    # made push/track/pan indistinguishable to the video generator).
    _movement_token = str(getattr(frame, "camera_movement", "") or "").strip().lower()
    camera_movement = {
        "static": "static locked-off camera — no camera motion",
        "slow_push": "slow push-in toward the subject",
        "tracking": "tracking move with the subject",
        "pan": "pan across the scene",
    }.get(_movement_token, "as described")
    media_style = graph.project.media_style or "live_clear"
    kinetic_hint = KINETIC_STYLE_HINT.get(media_style, "")
    compressed_lead = _direct_prompt_join(
        getattr(frame, "video_optimized_prompt_block", ""),
        getattr(frame, "action_summary", ""),
    ) or _direct_prompt_join(
        getattr(frame, "shot_description", ""),
        getattr(frame, "background_visual_description", ""),
    )
    lead_lines = ["Generate a cinematic motion clip with native audio."]

    dialogue_turn_lines: list[str] = []
    dialogue_turn_payloads: list[dict[str, str]] = []
    dialogue_line_all: list[str] = []
    speaker_tags: list[str] = []
    tone_delivery_values: list[str] = []
    primary_voice_tempo = ""
    dialogue_delivery = ""
    env = getattr(frame, "dialogue_environment", None)
    env_medium = _compact_text(str(getattr(env, "medium", "") or ""))
    env_intensity = _compact_text(str(getattr(env, "intensity", "") or ""))
    env_atmosphere = [
        _compact_text(str(item))
        for item in (getattr(env, "atmosphere", []) or [])
        if _compact_text(str(item))
    ]
    for dialogue_record in dialogue_records:
        cast_id = _compact_text(str(dialogue_record.get("cast_id") or ""))
        cast_node = graph.cast.get(cast_id)
        speaker_name = (
            _compact_text(str(dialogue_record.get("speaker") or ""))
            or _compact_text(str(getattr(cast_node, "name", "") or ""))
            or cast_id
            or "Character"
        )
        if speaker_name and speaker_name not in speaker_tags:
            speaker_tags.append(speaker_name)
        voice = getattr(cast_node, "voice", None) if cast_node else None
        speaker_voice = {
            "voice_description": getattr(voice, "voice_description", "") if voice else "",
            "delivery_style": getattr(voice, "delivery_style", "") if voice else "",
            "tone": getattr(voice, "tone", "") if voice else "",
            "tempo": getattr(voice, "tempo", "") if voice else "",
            "personality": getattr(cast_node, "personality", "") if cast_node else "",
        }
        record_env_medium = _compact_text(str(dialogue_record.get("env_medium") or env_medium))
        record_env_intensity = _compact_text(str(dialogue_record.get("env_intensity") or env_intensity))
        record_env_atmosphere_raw = dialogue_record.get("env_atmosphere")
        record_env_atmosphere = (
            [
                _compact_text(str(item))
                for item in (record_env_atmosphere_raw or [])
                if _compact_text(str(item))
            ]
            if isinstance(record_env_atmosphere_raw, list)
            else env_atmosphere
        )
        delivery, tempo = _build_dialogue_delivery({
            "performance_direction": str(dialogue_record.get("performance_direction") or ""),
            "env_intensity": record_env_intensity,
            "env_distance": str(dialogue_record.get("env_distance") or ""),
            "env_medium": record_env_medium,
            "env_atmosphere": record_env_atmosphere,
        }, speaker_voice)
        if not primary_voice_tempo:
            primary_voice_tempo = tempo
        if not dialogue_delivery:
            dialogue_delivery = delivery
        if delivery and delivery not in tone_delivery_values:
            tone_delivery_values.append(delivery)
        line_text = _dialogue_record_text(dialogue_record)
        if line_text:
            dialogue_line_all.append(line_text)
            detail = f'{speaker_name}: "{line_text}"'
            if delivery:
                detail += f" | delivery {delivery}"
            dialogue_turn_lines.append(detail)
            # Per-turn payload for VideoPromptNode (audit G6): keeps speaker
            # attribution per turn instead of collapsing a multi-speaker
            # exchange into one merged "Sarah, Marshall: ..." line.
            dialogue_turn_payloads.append({
                "text": line_text,
                "cast_id": cast_id,
                "speaker_tag": speaker_name,
                "tone_delivery": delivery,
                "text_coordinate": str(dialogue_record.get("dialogue_id") or ""),
            })

    dialogue_lines: list[str] = []
    if dialogue_present:
        dialogue_lines.append("Native spoken dialogue is required in this clip.")
        dialogue_lines.extend(dialogue_turn_lines)
    else:
        dialogue_lines.append("No spoken dialogue. Native audio should come only from ambience.")
    if getattr(frame, "sfx_description", ""):
        dialogue_lines.append("SFX: " + _compact_text(getattr(frame, "sfx_description", "")))
    if getattr(frame, "atmospheric_sound_description", ""):
        dialogue_lines.append("Atmosphere: " + _compact_text(getattr(frame, "atmospheric_sound_description", "")))

    dialogue_timing = _estimate_dialogue_timing(
        dialogue_line_all,
        tempo=primary_voice_tempo,
        env_intensity=env_intensity,
    ) if dialogue_line_all else None
    authored_duration = getattr(frame, "suggested_duration", None)
    authored_direct_duration = _coerce_authored_video_duration(authored_duration)
    if authored_direct_duration is not None:
        duration_reason = "authored_suggested_duration_direct"
        recommended_duration_float = float(authored_direct_duration)
    else:
        duration_candidates: list[tuple[str, float]] = [("formula_default", float(_formula_default_duration(frame, "")))]
        if dialogue_timing:
            duration_candidates.append(("dialogue_timing", float(dialogue_timing["recommended_duration"])))
        duration_reason, recommended_duration_float = max(duration_candidates, key=lambda item: item[1])

    dialogue_extension_required = bool(
        getattr(frame, "video_extension_required", False)
        or any(bool(record.get("video_extension_required", False)) for record in dialogue_records)
    )
    dialogue_extension_plans: list[dict[str, object]] = []
    if dialogue_extension_required and authored_direct_duration is None:
        primary_record = next(
            (record for record in dialogue_records if bool(record.get("video_extension_required", False))),
            dialogue_records[0] if dialogue_records else {},
        )
        primary_duration = float(
            getattr(frame, "primary_clip_duration_sec", 0.0)
            or primary_record.get("primary_clip_duration_sec")
            or MIN_VIDEO_DURATION_SECONDS
        )
        recommended_duration_float = max(MIN_VIDEO_DURATION_SECONDS, primary_duration)
        duration_reason = "dialogue_primary_clip_for_extension"
        dialogue_extension_plans.append({
            "dialogue_id": (
                str(primary_record.get("dialogue_id") or "")
                or (_frame_dialogue_coordinates(frame)[0] if _frame_dialogue_coordinates(frame) else frame_id)
            ),
            "dialogue_text": " ".join(dialogue_line_all),
            "speaker": ", ".join(speaker_tags),
            "primary_clip_duration_sec": primary_duration,
            "extension_count": int(
                getattr(frame, "video_extension_count", 0)
                or primary_record.get("video_extension_count", 0)
                or 0
            ),
            "extension_total_duration_sec": float(
                getattr(frame, "video_extension_total_duration_sec", 0.0)
                or primary_record.get("video_extension_total_duration_sec", 0.0)
                or 0.0
            ),
            "extension_prompts": list(
                getattr(frame, "video_extension_prompts", [])
                or primary_record.get("video_extension_prompts", [])
                or []
            ),
        })

    actual_duration = int(min(MAX_VIDEO_DURATION_SECONDS, max(MIN_VIDEO_DURATION_SECONDS, math.ceil(recommended_duration_float))))
    recommended_duration = round(recommended_duration_float, 2)
    if dialogue_extension_required:
        dialogue_fit_status = "extension_required"
    elif authored_direct_duration is not None and dialogue_line_all and dialogue_timing and float(dialogue_timing["recommended_duration"]) > authored_direct_duration:
        dialogue_fit_status = "authored_duration_may_truncate_dialogue"
    elif dialogue_line_all and recommended_duration_float > MAX_VIDEO_DURATION_SECONDS:
        dialogue_fit_status = "capped_to_model_max"
    elif dialogue_line_all:
        dialogue_fit_status = "fits"
    else:
        dialogue_fit_status = "no_dialogue"
    duration_allocation_details: list[dict[str, object]] = []

    dialogue_pacing = ""
    if dialogue_line_all:
        combined_dialogue = " ".join(_normalize_ws(line) for line in dialogue_line_all if _normalize_ws(line))
        words_per_sec = len(combined_dialogue.split()) / max(actual_duration - 0.5, 1)
        if words_per_sec > 3.5:
            dialogue_pacing = "brisk"
        elif words_per_sec > 2.5:
            dialogue_pacing = "natural"
        elif words_per_sec > 1.5:
            dialogue_pacing = "measured"
        else:
            dialogue_pacing = "slow"

    frame_scalar = lambda key: str(getattr(frame, key, "") or "").strip()
    prompt_sheet_video_text = "\n\n".join(
        section for section in [
            _frame_prompt_node_sheet_text(graph, prompt_node, frame),
            _format_section("VISIBLE CAST", _frame_visible_cast_lines(graph, frame, visible_cast_ids)),
            _format_section("VISIBLE PROPS", _frame_visible_prop_lines(graph, frame, visible_prop_ids)),
            _format_section("LOCATION", [frame_scalar("location_id")]),
            _format_section("FRAME VISUAL", [
                frame_scalar("shot_description"),
            ]),
            _format_section("FRAME AUDIO", [
                frame_scalar("sfx_description"),
                frame_scalar("atmospheric_sound_description"),
            ]),
            # BACKGROUND ships LAST, same rationale as the image prompt: every
            # other section is established first, background description closes.
            _format_section("BACKGROUND", [frame_scalar("background_visual_description")]),
        ]
        if section
    )

    acting_lines = [
        compressed_lead,
        *_frame_visible_cast_lines(graph, frame, visible_cast_ids),
    ]
    camera_lines = [
        f"Shot description: {frame_scalar('shot_description')}",
        f"Motion: {camera_movement}",
        kinetic_hint,
    ]
    motion_lines = ["Maintain physically continuous motion from the target frame."]
    negative_lines = [
        "No subtitles, captions, speech bubbles, lyric text, labels, watermarks, or UI overlays.",
        "Keep identities, wardrobe, blocking, and location consistent with the reference images and prompt-sheet-video.",
    ]
    dialogue_guard_lines = []
    if dialogue_present:
        dialogue_guard_lines.append(
            "Do not restage the room. Preserve cast positions, eyelines, prop geography, and blocking; use only expression, breath, posture, crop, angle, or a gentle push for dialogue motion."
        )

    color_key_lines = _frame_color_key_lines(
        graph, frame, visible_cast_ids, visible_prop_ids, project_dir
    )
    sections = [
        "\n".join(_compact_text(line) for line in lead_lines if _compact_text(line)),
        _format_section("DIALOGUE", dialogue_lines),
        _format_section("DIALOGUE COVERAGE", dialogue_guard_lines),
        _format_section("BLOCKING COLOR KEY", color_key_lines),
        _format_section("ACTING", acting_lines),
        _format_section("CAMERA", camera_lines),
        _format_section("MOTION", motion_lines),
        _format_section("NEGATIVE CONSTRAINTS", negative_lines),
    ]
    sections = [s for s in sections if s]
    full_prompt = _serialize_video_prompt_sections(sections)
    dialogue_text = " ".join(dialogue_line_all) if dialogue_line_all else ""
    # Prefer the per-turn aggregate over the frame scalar: the scalar mirrors
    # only the first authored turn, so on a multi-speaker frame it would name
    # just one speaker / one delivery in the packet that feeds voice/whisper
    # attribution. Fall back to the scalar only when there are no turns.
    tone_delivery_text = "; ".join(tone_delivery_values) or frame_scalar("tone_delivery") or dialogue_delivery
    speaker_tag_text = ", ".join(speaker_tags) or frame_scalar("speaker_tag")

    beat_id = _frame_beat_id(frame)
    result = {
        "frame_id": frame_id,
        "beat_id": beat_id,
        "scene_id": beat_id,
        "sequence_index": getattr(frame, "sequence_index", 0),
        "prompt": full_prompt,
        "rep_video_prompt": frame_scalar("rep_video_prompt"),
        "prompt_sheet_video_text": prompt_sheet_video_text,
        "reference_images": reference_images,
        "duration": actual_duration,
        "recommended_duration": recommended_duration,
        "duration_reason": duration_reason,
        "dialogue_fit_status": dialogue_fit_status,
        "dialogue_extension_required": dialogue_extension_required,
        "dialogue_extension_plans": dialogue_extension_plans,
        "target_api": "grok-r2v",
        "input_image_path": (frame.get("composed_image_path") if isinstance(frame, dict) else getattr(frame, "composed_image_path", None)) or frame_image_path(frame_id),
        "dialogue": dialogue_text or None,
        "dialogue_line": dialogue_text or None,
        "dialogue_turns": dialogue_turn_payloads,
        "speaker_tag": speaker_tag_text,
        "tone_delivery": tone_delivery_text,
        "background_visual_description": frame_scalar("background_visual_description"),
        "sfx_description": frame_scalar("sfx_description"),
        "atmospheric_sound_description": frame_scalar("atmospheric_sound_description"),
        "shot_description": frame_scalar("shot_description"),
        "voice_delivery": dialogue_delivery,
        "dialogue_pacing": dialogue_pacing,
        "voice_tempo": primary_voice_tempo,
        "estimated_speech_seconds": dialogue_timing["speech_seconds"] if dialogue_timing else None,
        "estimated_pause_seconds": dialogue_timing["pause_seconds"] if dialogue_timing else None,
        "dialogue_word_count": dialogue_timing["word_count"] if dialogue_timing else 0,
        "dialogue_turn_count": dialogue_timing["turn_count"] if dialogue_timing else 0,
        "dialogue_exceeds_model_max": bool(dialogue_timing["exceeds_model_max"]) if dialogue_timing else False,
        "action_summary": frame_scalar("action_summary"),
        "video_optimized_prompt_block": frame_scalar("video_optimized_prompt_block"),
        # Reciprocal Keyframe Model — carried to the Phase 6 REP refiner so the
        # clip starts at this pose (frame_state / transition_action) and lands
        # on the next frame's pose.
        "frame_state": frame_scalar("frame_state"),
        "transition_action": frame_scalar("transition_action"),
        "anchor_role": frame_scalar("anchor_role"),
        # emotional_arc is a str-Enum; take .value so the REP context gets
        # "rising" rather than "EmotionalArc.RISING".
        "emotional_arc": str(getattr(getattr(frame, "emotional_arc", None), "value", "") or "").strip(),
        "transition_hint": _frame_transition_hint(frame),
        "cast_bible_snapshot": cast_bible_snapshot,
        "position_block_tokens": _position_block_lines(graph, frame_id),
        "shot_type": frame_scalar("shot_description"),
        "camera_motion": camera_movement,
        "dialogue_present": dialogue_present,
        "dialogue_coverage_roles": _frame_dialogue_coverage_roles(graph, frame_id, dialogue_records),
        "dialogue_coverage_ids": _frame_dialogue_coordinates(frame),
        "creative_freedom": normalize_creative_freedom_tier(
            getattr(graph.project, "creative_freedom", "")
        ),
        "dialogue_policy": str(getattr(graph.project, "dialogue_policy", "") or ""),
        "duration_allocation_details": duration_allocation_details,
        "duration_model_min_seconds": MIN_VIDEO_DURATION_SECONDS,
        "duration_model_max_seconds": MAX_VIDEO_DURATION_SECONDS,
        "directing": {},
    }
    from pipeline.graph.video_prompt_node import dump_video_prompt_node
    result["video_prompt_node"] = dump_video_prompt_node(result)
    return result


# ═══════════════════════════════════════════════════════════════════════════════
# CAST COMPOSITE & LOCATION PROMPTS
# ═══════════════════════════════════════════════════════════════════════════════


# Statuses that mean "this composite is a supplied image, not a render this
# assembler may reinterpret" — the operator dropped a photograph on the card,
# or an agent locked one in on their behalf.
# Statuses that mean "an operator supplied these pixels" in a graph shape with
# no `uploaded_base_identity` field. `agent_locked` is deliberately NOT one of
# them: the agent sets it after every composite regeneration, so counting it
# here made a cast's own first regeneration look like an upload to its second.
# From then on the assembler would edit the previous render and drop every
# authored descriptor, and no path ever clears the status — a cast nobody
# uploaded would silently stop being rendered from its graph identity, with
# later edits to those fields having no effect at all.
_LOCKED_COMPOSITE_STATUSES = {"user_uploaded", "user-upload", "uploaded"}

# The upload branch mirrors EnsembleMediaRuntime's contract for the same case:
# the supplied image is the identity, so every graph-derived physical
# descriptor is a competing instruction rather than a reinforcing one, and the
# lock covers anatomy only — never the medium the plate renders in.
_UPLOAD_EDIT_PREAMBLE = (
    "Edit image: produce a new plate of the entity in the supplied reference "
    "image, keeping that individual and replacing background, pose, framing, "
    "and lighting with the studio identity setup described below."
)
_UPLOAD_IDENTITY_LOCK = (
    "Identity lock: the supplied reference image is the ONLY source of truth "
    "for WHO this entity is. Carry over the face and its proportions, head "
    "shape, hair, fur, skin tone, eye colour, markings, species features, "
    "build, and height exactly as pictured — do not idealise, correct, age, or "
    "re-interpret any of them, and do not substitute a different individual. No "
    "physical description is supplied on purpose. The lock covers identity "
    "only, never medium: render that same individual in the media style this "
    "prompt opens with, even when the reference was shot in a different one."
)


def cast_uploaded_reference_path(cast: Any) -> str:
    """Project-relative supplied identity image for a cast node, if any.

    Graph-v5 records the drop explicitly on ``uploaded_base_identity``. Older
    nodes carry no such field, so a locked ``composite_status`` plus a
    ``composite_path`` is the same statement in the shape those graphs have.

    Accepts a node model or the plain dict shape the workspace graph serves,
    because the two graph shapes disagree about which fields exist and callers
    hold whichever one their layer loads.
    """

    def _field(name: str) -> str:
        value = cast.get(name) if isinstance(cast, Mapping) else getattr(cast, name, "")
        return str(value or "").strip()

    declared = _field("uploaded_base_identity")
    if declared:
        return declared
    if _field("composite_status").lower() in _LOCKED_COMPOSITE_STATUSES:
        return _field("composite_path")
    return ""


def assemble_cast_identity_prompt(
    graph: NarrativeGraph,
    cast_id: str,
    *,
    age_tag: str = "default",
    uploaded_reference: str = "",
    upload_resolved: bool = False,
) -> dict:
    """Build an identity-only cast reference prompt for one age tier.

    When the cast carries a supplied identity image — an operator upload or an
    agent-locked one — the prompt becomes an EDIT of that image and the
    returned payload names it under ``reference_images``. This assembler used
    to have no upload awareness at all, so agent-side regeneration rebuilt the
    cast from genotype/phenotype prose and shipped no reference image: the
    operator's drop was silently discarded and the render came back as a
    different person. ``uploaded_reference`` lets a caller that already
    resolved the path (against disk, or against a graph shape this one cannot
    see) pass it in; absent, it is read off the node.

    ``upload_resolved`` makes ``uploaded_reference`` authoritative, INCLUDING
    when it is empty. Only a caller holding a project root can tell a declared
    upload from a readable one, and the upload branch both claims a supplied
    photograph and drops every physical descriptor on the premise that the
    pixels carry them — so assembling it for a file that will not be attached
    renders an unconstrained stranger. Such a caller passes the flag to say
    "I checked; there is no usable upload" and get the descriptor prompt.
    """
    cast = graph.cast.get(cast_id)
    if not cast:
        raise KeyError(f"Cast {cast_id} not found")

    style_prefix = _resolve_style_prefix(graph)
    declared = str(uploaded_reference or "").strip()
    upload_rel = declared if upload_resolved else (declared or cast_uploaded_reference_path(cast))
    requested_age_tag = str(age_tag or "").strip() or "default"
    if upload_rel:
        return _assemble_uploaded_cast_identity_prompt(
            graph,
            cast,
            cast_id,
            age_tag=requested_age_tag,
            style_prefix=style_prefix,
            upload_rel=upload_rel,
        )

    identity = cast.identity
    prompt_node = getattr(graph, "cast_prompt_nodes", {}).get(cast_id) if getattr(graph, "cast_prompt_nodes", None) else None
    requested_age = requested_age_tag
    active_age_variant = None if requested_age == "default" else (cast.age_variants or {}).get(requested_age)

    def _clean(value: object) -> str:
        if value is None:
            return ""
        if isinstance(value, (list, tuple, set)):
            return ", ".join(str(item).strip() for item in value if str(item).strip())
        return str(value).strip()

    canonical_parts: list[str] = []
    if requested_age == "default" and prompt_node is not None and _clean(getattr(prompt_node, "identity_prompt", "")):
        canonical_parts.append(_clean(getattr(prompt_node, "identity_prompt", "")))
    elif requested_age == "default" and prompt_node is not None and _clean(getattr(prompt_node, "prompt_text", "")):
        canonical_parts.append(_clean(getattr(prompt_node, "prompt_text", "")))
    else:
        # Promoted top-level identity fields (PR-86 schema): age and species
        # take precedence over their legacy `identity.*` equivalents. Empty
        # values fall through to the legacy fields below for back-compat.
        age_text = (cast.age or identity.age_descriptor) if requested_age == "default" else identity.age_descriptor
        for value in (
            cast.display_name or cast.name,
            age_text,
            identity.gender,
            identity.ethnicity,
            identity.head,
            identity.eyes,
            identity.hair,
            identity.face,
            identity.skin,
            identity.build,
            identity.stature,
            identity.upperbody,
            identity.lowerbody,
            identity.physical_description,
        ):
            cleaned = _clean(value)
            if cleaned:
                canonical_parts.append(cleaned)

    identity_species = _clean(getattr(identity, "species", ""))
    cast_species = _clean(getattr(cast, "species", ""))
    if cast_species and cast_species.lower() != "human":
        species = cast_species
    elif identity_species and identity_species.lower() != "human":
        species = identity_species
    else:
        species = identity_species or cast_species or "human"
    is_human_species = species.strip().lower() in ("", "human")
    # Species anatomy is part of identity, not state. Emit it for every
    # cast so downstream state renders inherit the same biology.
    if not is_human_species:
        anatomy = ""
        for record in getattr(graph.world, "species_records", []) or []:
            if (record.tag or "").strip().lower() == species.lower():
                anatomy = _clean(record.anatomy)
                break
        if anatomy:
            canonical_parts.append(
                f"Species: {species} ({anatomy}). Honor this anatomy as the cast's biological baseline."
            )
        else:
            canonical_parts.append(f"Species: {species}. Treat this as the biological baseline.")
    else:
        canonical_parts.append("Species: human.")

    if active_age_variant is not None:
        age_parts = [
            f"active age tag: {requested_age}",
            _clean(active_age_variant.summary),
            _clean(active_age_variant.height),
            _clean(active_age_variant.build),
            _clean(active_age_variant.hair_length),
            _clean(active_age_variant.hair_color),
        ]
        age_text = "; ".join(part for part in age_parts if part)
        if age_text:
            canonical_parts.append(
                "Active age identity override: "
                + age_text
                + ". This age identity is authoritative over any default-age wording."
            )
    elif requested_age != "default":
        canonical_parts.append(
            f"Active age identity override: active age tag: {requested_age}. "
            "This age identity is authoritative over any default-age wording."
        )

    if is_human_species:
        identity_lead = (
            "Portrait-format full-body studio identity reference of exactly one person, "
            "centered and standing alone. Render one continuous body in one pose, "
            "front-facing or slight natural angle, head to toe visible. Use a plain clean "
            "background with no design panels and no layout divisions."
        )
        identity_state_rule = (
            "Identity pass only: no authored wardrobe state, costume variant, injury, dirt, "
            "wetness, blood, carried prop, held object, or scene action. Use an "
            "undergarment-clothed, plain neutral coverage look only as needed to show the "
            "full-body identity."
        )
        identity_pose_rule = (
            "Neutral background, soft key light, natural standing pose, professional "
            "full-body portrait framing."
        )
        identity_single_rule = (
            "Output one person only. No companions, duplicate bodies, alternate versions, "
            "front-back turnarounds, contact sheets, reference sheets, team lineups, split "
            "panels, poster layout, before-and-after view, nameplate, caption, typography, "
            "logo, watermark, readable text, UI, annotation panels, silhouettes, reflections "
            "that look like extra bodies, or multiple versions of the character."
        )
    else:
        identity_lead = (
            "Portrait-format full-body studio identity reference of exactly one cast subject, "
            "centered alone. Render one continuous species-accurate body in one neutral pose, "
            "fully visible from head to tail, hoof, paw, wingtip, or other natural body extent. "
            "Use a plain clean background with no design panels and no layout divisions."
        )
        identity_state_rule = (
            "Identity pass only: no authored wardrobe state, costume variant, injury, dirt, "
            "wetness, blood, carried prop, held object, or scene action. Do not add human "
            "clothing, undergarments, or accessories unless the source or cast state explicitly "
            "requires them; show the species-appropriate baseline body, coat, fur, feathers, "
            "scales, hide, skin, shell, mane, tail, wings, horns, paws, hooves, or other declared "
            "anatomy."
        )
        identity_pose_rule = (
            "Neutral background, soft key light, natural species-appropriate pose, professional "
            "full-body reference framing."
        )
        identity_single_rule = (
            "Output one cast subject only. No companions, duplicate bodies, alternate versions, "
            "front-back turnarounds, contact sheets, reference sheets, packs, herds, litters, "
            "team lineups, split panels, poster layout, before-and-after view, nameplate, "
            "caption, typography, logo, watermark, readable text, UI, annotation panels, "
            "silhouettes, reflections that look like extra bodies, or multiple versions of the "
            "character."
        )

    parts = [
        f"{style_prefix} {identity_lead}"
    ]

    if canonical_parts:
        parts.append("Character details: " + " ".join(canonical_parts))

    world_context = _reference_world_prompt(graph, "cast", prompt_node)
    if world_context:
        parts.append(
            "Identity-era grounding: "
            + world_context
            + ". Use this only for plausible grooming, body presentation, and neutral reference garment plausibility when the species wears garments. Do not add world props, vehicles, signage, architecture, weapons, documents, or background locations."
        )

    parts.append(identity_state_rule)
    parts.append(identity_pose_rule)
    parts.append(identity_single_rule)

    grounding = _live_action_grounding_clause(graph)
    if grounding:
        parts.append(grounding)

    return {
        "cast_id": cast_id,
        "age_tag": requested_age,
        "prompt": " ".join(parts),
        "size": "portrait_9_16",  # canonical schema key — cast composites are always portrait_9_16
        "out_path": cast_age_identity_path(cast_id, requested_age),
        # Slug for handler routing (live-action upscale decision); the prompt
        # above already leads with the resolved style prefix.
        "media_style": graph.project.media_style or "live_clear",
    }


def _assemble_uploaded_cast_identity_prompt(
    graph: NarrativeGraph,
    cast: CastNode,
    cast_id: str,
    *,
    age_tag: str,
    style_prefix: str,
    upload_rel: str,
) -> dict:
    """Identity prompt for a cast whose identity is a supplied image.

    Nothing physical about the subject is described — the reference answers it.
    What ships is the style envelope, the edit instruction, the identity lock,
    the age period the plate is for, and the studio framing every identity
    plate uses.
    """
    name = str(
        getattr(cast, "display_name", "") or getattr(cast, "name", "") or cast_id
    ).strip()
    parts = [
        style_prefix,
        _UPLOAD_EDIT_PREAMBLE,
    ]
    if name:
        parts.append(f"Subject: {name} — exactly as pictured in the reference image.")
    parts.append(_UPLOAD_IDENTITY_LOCK)

    # Age is the one physical shift an upload may take, and only as an age
    # shift of the person pictured. The authored age-variant descriptors
    # (height/build/hair) are deliberately NOT sent: they restate anatomy and
    # are exactly the drift the lock exists to prevent.
    if age_tag != "default":
        variant = (cast.age_variants or {}).get(age_tag)
        label = str(getattr(variant, "summary", "") or "").strip() if variant else ""
        descriptor = f"{age_tag} ({label})" if label else age_tag
        parts.append(
            f"Age period: {descriptor}. Show the SAME individual at this age — "
            "apply only the ageing or de-ageing this age period implies, and "
            "change nothing else about them."
        )

    parts.append(
        "Identity pass only: no authored wardrobe state, costume variant, injury, "
        "dirt, wetness, blood, carried prop, held object, or scene action. Use an "
        "undergarment-clothed, plain neutral coverage look only as needed to show "
        "the full-body identity."
    )
    parts.append(
        "Portrait-format full-body plate of exactly one subject, centered and "
        "standing alone, head to toe visible, neutral background, soft key light, "
        "natural standing pose."
    )
    parts.append(
        "Output one subject only. No companions, duplicate bodies, turnarounds, "
        "contact sheets, reference sheets, split panels, poster layout, nameplate, "
        "caption, typography, logo, watermark, or readable text."
    )

    return {
        "cast_id": cast_id,
        "age_tag": age_tag,
        "prompt": " ".join(part.strip() for part in parts if part and part.strip()),
        "size": "portrait_9_16",
        "out_path": cast_age_identity_path(cast_id, age_tag),
        "media_style": graph.project.media_style or "live_clear",
        # The supplied identity, for the caller to ship as an image input. An
        # upload-conditioned prompt with no image attached is worse than the
        # graph-derived prompt it replaced.
        "reference_images": [upload_rel],
        "uploaded_reference": upload_rel,
    }


def assemble_composite_prompt(
    graph: NarrativeGraph,
    cast_id: str,
    *,
    uploaded_reference: str = "",
    upload_resolved: bool = False,
) -> dict:
    """Build the default-age CastIdentity reference prompt.

    The historical function name is kept for callers, but the prompt is now
    identity-only. CastStateVariant images are generated as a second pass from
    the matching age identity reference.
    """
    return assemble_cast_identity_prompt(
        graph,
        cast_id,
        age_tag="default",
        uploaded_reference=uploaded_reference,
        upload_resolved=upload_resolved,
    )


# Common unrenderable-script phrases that diffusion image models botch
# when asked to draw on garments / signage. The substitution swaps the
# specific-script ask for a generic emblem so the model produces a clean
# shape instead of Latin gibberish trying to imitate the script.
_UNRENDERABLE_TEXT_SUBSTITUTIONS: tuple[tuple[str, str], ...] = (
    ("with Greek lettering", "with an embroidered crest emblem (no readable text)"),
    ("Greek lettering", "an embroidered crest emblem (no readable text)"),
    ("Greek letters", "an embroidered crest emblem (no readable text)"),
    ("kanji characters", "a brushed monogram (no readable text)"),
    ("Cyrillic lettering", "an embroidered seal (no readable text)"),
    ("Arabic script", "an ornamented panel (no readable text)"),
    ("Hebrew lettering", "a stylised emblem (no readable text)"),
    ("Chinese characters", "a brushed monogram (no readable text)"),
)


def _soften_unrenderable_text(wardrobe: str) -> str:
    """Substitute non-Latin-script asks the model can't draw with
    generic emblem language so the rendered garment doesn't carry
    gibberish text. Case-insensitive match; preserves surrounding
    wording. See `assemble_composite_prompt` for the rationale.
    """
    out = wardrobe
    for needle, replacement in _UNRENDERABLE_TEXT_SUBSTITUTIONS:
        # Case-insensitive replace using a quick lower-case scan.
        idx = out.lower().find(needle.lower())
        while idx != -1:
            out = out[:idx] + replacement + out[idx + len(needle):]
            idx = out.lower().find(needle.lower())
    return out


def assemble_location_prompt(graph: NarrativeGraph, location_id: str) -> dict:
    """Build a single primary location reference prompt."""
    # Sub-locations are FIRST-CLASS: prefer the SubLocationNode record (it carries
    # parent_location_id, position_x/z, and landmarks) over a duplicate LocationNode
    # copy of the same id — graphs store sub ids in BOTH registries, and the
    # LocationNode copy DROPS those sub-only fields on load (schema has no such
    # fields), which would mis-resolve a sub as a root. Matches the sublocations-first
    # resolution in reference_collector._resolve_location.
    loc = (getattr(graph, "sublocations", {}) or {}).get(location_id) or graph.locations.get(location_id)
    if not loc:
        raise KeyError(f"Location {location_id} not found")
    parent_location_id = str(getattr(loc, "parent_location_id", "") or "").strip()

    style_prefix = _resolve_style_prefix(graph)
    prompt_node = None
    if getattr(graph, "location_prompt_nodes", None):
        prompt_node = graph.location_prompt_nodes.get(location_id)
        if prompt_node is None and parent_location_id:
            prompt_node = graph.location_prompt_nodes.get(parent_location_id)

    def _clean(value: object) -> str:
        if value is None:
            return ""
        if isinstance(value, (list, tuple, set)):
            return ", ".join(str(item).strip() for item in value if str(item).strip())
        return str(value).strip()

    canonical_prompt = ""
    if prompt_node is not None and parent_location_id:
        canonical_prompt = _clean((prompt_node.sublocation_prompts or {}).get(location_id))
    if not canonical_prompt and prompt_node is not None and not parent_location_id:
        canonical_prompt = _clean(getattr(prompt_node, "prompt_text", ""))
    if not canonical_prompt:
        canonical_prompt = " ".join(
            part
            for part in [
                loc.name,
                loc.description,
                loc.size,
                loc.structures,
                loc.appearance,
                loc.northfacing,
                loc.southfacing,
                loc.eastfacing,
                loc.westfacing,
                loc.exterior_view,
            ]
            if _clean(part)
        )
    # Project-agnostic world lock. Authored location fields take precedence over
    # global context so one location cannot overwrite another location's set.
    world_grounding = _location_world_grounding(
        graph, location_id, loc=loc, prompt_node=prompt_node
    )

    parts = [
        f"{style_prefix} Cinematic wide establishing shot.",
        f"{loc.name}: {canonical_prompt}." if canonical_prompt else f"{loc.name}.",
    ]
    if parent_location_id and parent_location_id in graph.locations:
        parent = graph.locations[parent_location_id]
        parts.append(
            f"This is sublocation {location_id} inside {parent.name or parent_location_id}; "
            "render the sublocation itself as the active reference, not a broad root-location overview."
        )
    if world_grounding:
        parts.append(
            "World and period lock (domain-isolated for THIS location only): "
            + world_grounding
            + ". Prefer location structures/appearance over global world hybrid styles."
        )
    # Note: location grids are generated as a multi-cell directional composite by
    # LocationGridHandler + build_grid_prompt — do NOT ban split panels here
    # (that used to strip multi-view detail). Still no cast presence.
    parts.append(
        "Environmental location reference only — no characters, no cast, no dialogue "
        "bubbles. Rich architectural and set-dressing detail; production-design clarity. "
        "Do not invent a different planet, ship class, or era than this location's lock."
    )

    # Direction descriptions remain textual spatial anchors for downstream frame prompts.
    direction_summaries = [
        f"north: {loc.northfacing}" if loc.northfacing else "",
        f"south: {loc.southfacing}" if loc.southfacing else "",
        f"east: {loc.eastfacing}" if loc.eastfacing else "",
        f"west: {loc.westfacing}" if loc.westfacing else "",
        f"exterior: {loc.exterior_view}" if loc.exterior_view else "",
    ]
    direction_summaries = [part for part in direction_summaries if part]
    if direction_summaries:
        parts.append(
            "Spatial orientation anchors for later camera-facing continuity: "
            + "; ".join(direction_summaries)
            + "."
        )

    # Landmark roll-up — PR-86 §3.3. Look up sub-locations owned by this
    # location (the graph keeps them in `NarrativeGraph.sublocations`,
    # parent-linked via parent_location_id) and list any landmarks pinned
    # to walls/floor. The renderer uses these as fixed anchors so
    # subsequent frame prompts can reference "carved peony lattice door
    # on the east wall" instead of inventing one per frame.
    landmark_lines: list[str] = []
    sublocation_landmark_sources = (
        [loc]
        if parent_location_id
        else [
            sl for sl in getattr(graph, "sublocations", {}).values()
            if (sl.parent_location_id or "") == location_id
        ]
    )
    for sl in sublocation_landmark_sources:
        for landmark in getattr(sl, "landmarks", []) or []:
            tag = (landmark.tag or "").strip()
            desc = _clean(landmark.visual_description)
            placement_bits = [
                landmark.wall_or_floor.strip() if landmark.wall_or_floor else "",
                landmark.fixed_or_movable.strip() if landmark.fixed_or_movable else "",
            ]
            placement = ", ".join(part for part in placement_bits if part)
            if tag and desc:
                line = f"{tag} on {placement}: {desc}" if placement else f"{tag}: {desc}"
            elif tag:
                line = tag
            else:
                line = desc
            if line:
                landmark_lines.append(line)
    if landmark_lines:
        parts.append(
            "Landmark anchors (fixed visual elements the renderer must "
            "include and that downstream frame prompts will reference): "
            + "; ".join(landmark_lines)
            + "."
        )

    ar = graph.project.aspect_ratio
    size_map = {"16:9": "landscape_16_9", "9:16": "portrait_9_16", "4:3": "landscape_4_3", "1:1": "square_hd"}

    template_type = _infer_location_template_type(canonical_prompt)

    payload = {
        "location_id": location_id,
        "prompt": " ".join(parts),
        "template_type": template_type,
        "size": size_map.get(ar, "landscape_16_9"),  # canonical schema key — do not use legacy 'image_size'
        "out_path": location_primary_path(location_id),
        # Resolved prefix text — the location grid builders LEAD the final
        # grid prompt with this verbatim, so it survives the grid wrapping.
        "media_style": style_prefix,
    }

    # Per-cardinal SEMANTIC view text (northfacing/southfacing/eastfacing/
    # westfacing/exterior_view) — the prompt-driven driver for the location
    # image grid. In scene-construction BYPASS mode this is the ONLY panel
    # source; in full mode the grid handler prefers floorplan-derived panels
    # when a floorplan is present and falls back to these.
    cardinal_views = {}
    for attr in ("northfacing", "southfacing", "eastfacing", "westfacing", "exterior_view"):
        value = str(getattr(loc, attr, "") or "").strip()
        if value:
            cardinal_views[attr] = value
    if cardinal_views:
        payload["cardinal_views"] = cardinal_views
    spatial_construct = getattr(loc, "spatial_construct", None)
    if spatial_construct is not None:
        try:
            payload["spatial_construct"] = (
                spatial_construct.model_dump(mode="json")
                if hasattr(spatial_construct, "model_dump")
                else dict(spatial_construct)
            )
        except Exception:  # noqa: BLE001
            pass
    # Seed for packaged Media3D when no authored Floorplan is available. Use
    # only graph/prompt-node fields; project-specific keyword rewrites are not
    # portable across arbitrary input stories.
    location_world_fields = _reference_world_fields(graph, "location", prompt_node)
    seed_arch = _clean(
        getattr(loc, "architecture_style", None)
        or location_world_fields.get("architecture_style")
        or ""
    )
    payload["location_seed"] = {
        "location_id": location_id,
        "name": _clean(loc.name) or location_id,
        "description": _clean(loc.description),
        "structures": _clean(loc.structures),
        "architecture_style": seed_arch,
        "appearance": _clean(loc.appearance),
        "northfacing": _clean(loc.northfacing),
        "southfacing": _clean(loc.southfacing),
        "eastfacing": _clean(loc.eastfacing),
        "westfacing": _clean(loc.westfacing),
    }

    from pipeline.graph.directional import scene_construction_bypassed

    if scene_construction_bypassed():
        # The 3D layer is bypassed: never carry floorplan geometry into the
        # location prompt — location images are generated purely from the
        # semantic per-cardinal descriptions above (no rough-grid render, no
        # img2img conditioning), regardless of any floorplan that leaked in
        # from an older run or a Phase-1 sidecar.
        return payload

    # Carry the LLM-authored top-down floorplan as JSON (NOT through the text
    # manifest DSL, which drops the coords). The location-grid handler uses it
    # to derive per-cardinal panel text and render a rough directional grid PNG
    # for conditioning. Additive + fail-safe: absent floorplan → key omitted and
    # the legacy generic preset-template path applies.
    floorplan = getattr(loc, "floorplan", None)
    if floorplan is not None:
        try:
            payload["floorplan"] = (
                floorplan.model_dump()
                if hasattr(floorplan, "model_dump")
                else dict(floorplan)
            )
        except Exception:  # noqa: BLE001 — carry is additive; never break assembly
            pass

    # SUB-LOCATION (first-class): carry the parent ROOT floorplan + the sub's
    # authored normalized position so the grid handler renders the sub's own
    # directional skeleton (cardinal cameras positioned at the sub's spot within
    # the shared root room). Only emitted for sub-locations whose parent carries a
    # floorplan; absent → handler conditions on text alone (legacy preset path).
    #
    # PRECEDENCE: only when the sub has NO floorplan OF ITS OWN. A sub that authors
    # its own floorplan (a distinct room, not a sub-region of the parent) emits it
    # as ``floorplan`` above and is generated room-centered from that — the
    # root+anchor path must NOT override it (the handler prefers root_floorplan +
    # sub_anchor when both are present).
    if parent_location_id and floorplan is None:
        parent = graph.locations.get(parent_location_id)
        parent_fp = getattr(parent, "floorplan", None) if parent is not None else None
        if parent_fp is not None:
            try:
                payload["root_floorplan"] = (
                    parent_fp.model_dump()
                    if hasattr(parent_fp, "model_dump")
                    else dict(parent_fp)
                )
                payload["sub_anchor"] = {
                    "x": float(getattr(loc, "position_x", 0.0) or 0.0),
                    "z": float(getattr(loc, "position_z", 0.0) or 0.0),
                }
            except Exception:  # noqa: BLE001 — carry is additive; never break assembly
                pass

    return payload
def assemble_prop_prompt(graph: NarrativeGraph, prop_id: str, state_tag: str = "") -> dict:
    """Build a prop reference image prompt."""
    prop = graph.props.get(prop_id)
    if not prop:
        raise KeyError(f"Prop {prop_id} not found")
    state = str(state_tag or "").strip()
    variant = (prop.state_variants or {}).get(state) if state and state != "base" else None

    style_prefix = _resolve_style_prefix(graph)
    prompt_node = getattr(graph, "prop_prompt_nodes", {}).get(prop_id) if getattr(graph, "prop_prompt_nodes", None) else None

    def _clean(value: object) -> str:
        if value is None:
            return ""
        if isinstance(value, (list, tuple, set)):
            return ", ".join(str(item).strip() for item in value if str(item).strip())
        return str(value).strip()

    canonical_prompt = ""
    if variant is not None:
        canonical_prompt = " ".join(
            part
            for part in [
                prop.name,
                prop.description,
                prop.appearance,
                prop.use,
                variant.name,
                variant.description,
                variant.appearance,
                variant.operation,
                variant.use,
            ]
            if _clean(part)
        )
    if not canonical_prompt:
        canonical_prompt = _clean(getattr(prompt_node, "prompt_text", "")) if prompt_node is not None else ""
    if not canonical_prompt:
        canonical_prompt = " ".join(
            part for part in [prop.name, prop.description, prop.appearance, prop.use] if _clean(part)
        )
    world_grounding = _reference_world_prompt(graph, "prop", prompt_node)

    parts = [
        f"{style_prefix} Detailed product-shot style image of {prop.name}.",
        f"Active prop state: {state}." if variant is not None else "",
        "Prop details: " + canonical_prompt + "." if canonical_prompt else "",
        "World and period lock: " + world_grounding + ". Use only these world fields as object material and manufacturing constraints." if world_grounding else "",
        "Centered composition, clean presentation, slight dramatic lighting.",
        (
            "Object-only reference on a neutral surface: no people, no hands, "
            "no faces, no readable text, no pseudo-writing, no labels, no logos, "
            "no watermarks. If the prop is a note or document, render only blank "
            "paper texture or abstract illegible ink marks."
        ),
    ]

    ar = graph.project.aspect_ratio
    size_map = {"16:9": "landscape_16_9", "9:16": "portrait_9_16", "4:3": "landscape_4_3", "1:1": "square_hd"}

    return {
        "prop_id": prop_id,
        "state_tag": state or "base",
        "prompt": " ".join(p for p in parts if p),
        "size": size_map.get(ar, "landscape_16_9"),  # canonical schema key — do not use legacy 'image_size'
        "out_path": prop_variant_path(prop_id, state) if variant is not None else prop_image_path(prop_id),
        # Slug for handler routing; the prompt already leads with the prefix.
        "media_style": graph.project.media_style or "live_clear",
    }


# ═══════════════════════════════════════════════════════════════════════════════
# REFERENCE IMAGE RESOLUTION
# ═══════════════════════════════════════════════════════════════════════════════


def resolve_ref_images(graph: NarrativeGraph, frame_id: str,
                       project_dir: str | Path | None = None) -> list[str]:
    """Build the reference image list for a frame generation call.

    All paths are resolved relative to *project_dir* (when supplied) so that
    existence checks work regardless of the process CWD.  Returned paths are
    still relative to project_dir for portability — the caller is responsible
    for making them absolute before handing them to the generation server.
    """
    if frame_id not in graph.frames:
        return []
    if project_dir is None:
        return []

    base = Path(project_dir)
    collector = ReferenceImageCollector(graph, base)
    frame_refs = collector.get_frame_references(frame_id)
    refs: list[str] = []
    refs.extend(
        path.relative_to(base).as_posix()
        for path in collector.get_flat_reference_list(frame_id)
        if path.exists()
    )
    return refs


# ═══════════════════════════════════════════════════════════════════════════════
# BATCH ASSEMBLY — Write all prompts to disk
# ═══════════════════════════════════════════════════════════════════════════════


def assemble_all_prompts(graph: NarrativeGraph, project_dir: str | Path) -> dict:
    """Assemble all image + video prompts and write to disk.

    Writes:
        frames/prompts/{frame_id}_image.json
        video/prompts/{frame_id}_video.json
        cast/prompts/{cast_id}_composite.json
        locations/prompts/{location_id}_location.json
        props/prompts/{prop_id}_prop.json

    Returns summary dict.
    """
    project_dir = Path(project_dir)
    frame_prompt_dir = project_dir / "frames" / "prompts"
    video_prompt_dir = project_dir / "video" / "prompts"
    cast_prompt_dir = project_dir / "cast" / "prompts"
    loc_prompt_dir = project_dir / "locations" / "prompts"
    prop_prompt_dir = project_dir / "props" / "prompts"

    for d in [frame_prompt_dir, video_prompt_dir, cast_prompt_dir, loc_prompt_dir, prop_prompt_dir]:
        d.mkdir(parents=True, exist_ok=True)

    stale_prompt_patterns = {
        frame_prompt_dir: "*_image.json",
        video_prompt_dir: "*_video.json",
        cast_prompt_dir: "*_composite.json",
        loc_prompt_dir: "*_location.json",
        prop_prompt_dir: "*_prop.json",
    }
    for directory, pattern in stale_prompt_patterns.items():
        for existing in directory.glob(pattern):
            existing.unlink()

    counts = {"image_prompts": 0, "video_prompts": 0, "composite_prompts": 0,
              "location_prompts": 0, "prop_prompts": 0}

    try:
        ReferenceImageCollector(graph, project_dir).sync_cast_bible(
            run_id=current_run_id(""),
            sequence_id=getattr(graph.project, "project_id", ""),
        )
    except Exception as exc:
        logger.warning("Failed to sync cast bible before prompt assembly: %s", exc)

    # Frame prompts — each sub-step runs in its own try-block so a failure
    # in image-prompt assembly doesn't silently skip the downstream video prompt.
    for frame_id in graph.frame_order:
        try:
            img = assemble_image_prompt(graph, frame_id, project_dir=project_dir)
            (frame_prompt_dir / f"{frame_id}_image.json").write_text(
                json.dumps(img, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            counts["image_prompts"] += 1
        except Exception as e:
            logger.warning("Failed to assemble image prompt for %s: %s", frame_id, e)

        try:
            vid = assemble_video_prompt(graph, frame_id, project_dir=project_dir)
            (video_prompt_dir / f"{frame_id}_video.json").write_text(
                json.dumps(vid, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            counts["video_prompts"] += 1
        except Exception as e:
            logger.warning("Failed to assemble video prompt for %s: %s", frame_id, e)

    # Cast composite prompts
    for cast_id in graph.cast:
        try:
            cp = assemble_composite_prompt(graph, cast_id)
            (cast_prompt_dir / f"{cast_id}_composite.json").write_text(
                json.dumps(cp, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            counts["composite_prompts"] += 1
        except Exception as e:
            logger.warning("Failed to assemble composite for %s: %s", cast_id, e)

    # Location prompts — root and sublocation primary references
    location_ids = list(graph.locations.keys()) + list((getattr(graph, "sublocations", {}) or {}).keys())
    for loc_id in location_ids:
        try:
            lp = assemble_location_prompt(graph, loc_id)
            (loc_prompt_dir / f"{loc_id}_location.json").write_text(
                json.dumps(lp, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            counts["location_prompts"] += 1
        except Exception as e:
            logger.warning("Failed to assemble location for %s: %s", loc_id, e)

    # Prop prompts
    for prop_id in graph.props:
        try:
            pp = assemble_prop_prompt(graph, prop_id)
            (prop_prompt_dir / f"{prop_id}_prop.json").write_text(
                json.dumps(pp, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            counts["prop_prompts"] += 1
        except Exception as e:
            logger.warning("Failed to assemble prop for %s: %s", prop_id, e)

    return counts


# ═══════════════════════════════════════════════════════════════════════════════
# HELPERS
# ═══════════════════════════════════════════════════════════════════════════════

def _get_cast_name(cast_list: list[dict], cast_id: str) -> str:
    """Find cast name from context cast list."""
    for c in cast_list:
        if c.get("cast_id") == cast_id:
            return c.get("name", "")
    return ""


def _get_cast_wardrobe(cast_list: list[dict], cast_id: str) -> str:
    """Return baseline wardrobe from the canonical base state variant."""
    for c in cast_list:
        if c.get("cast_id") == cast_id:
            variants = c.get("state_variants") or {}
            base = variants.get("base") or {}
            wardrobe = ", ".join(
                part
                for part in (
                    base.get("clothing", ""),
                    base.get("top", ""),
                    base.get("bottom", ""),
                    base.get("headwear", ""),
                    base.get("footwear", ""),
                    base.get("accessory", ""),
                    base.get("condition", ""),
                )
                if str(part or "").strip()
            )
            return wardrobe[:60]
    return ""


def _get_cast_appearance(cast_list: list[dict], cast_state: dict) -> str:
    """Build a brief physical appearance descriptor for video model identification."""
    for c in cast_list:
        if c.get("cast_id") == cast_state.get("cast_id"):
            identity = c.get("identity", {})
            parts = []
            if identity.get("age_descriptor"):
                parts.append(identity["age_descriptor"])
            if identity.get("ethnicity"):
                parts.append(identity["ethnicity"])
            if identity.get("gender"):
                parts.append(identity["gender"])
            if identity.get("build"):
                parts.append(f"{identity['build']} build")
            for key in ("head", "eyes", "hair", "face", "stature", "upperbody", "lowerbody"):
                value = str(identity.get(key) or "").strip()
                if value:
                    parts.append(value)
            if identity.get("skin"):
                parts.append(f"{identity['skin']} skin")
            clothing = cast_state.get("clothing_current", [])
            if clothing:
                parts.append(f"wearing {', '.join(clothing)}")
            else:
                wardrobe = _get_cast_wardrobe(cast_list, cast_state.get("cast_id") or "")
                if wardrobe:
                    parts.append(f"wearing {wardrobe}")
            return ", ".join(parts)
    return ""


def _get_cast_voice_profile(cast_list: list[dict], cast_id: str) -> dict:
    """Return canonical cast-level performance metadata for dialogue prompts."""
    for c in cast_list:
        if c.get("cast_id") == cast_id:
            return {
                "personality": c.get("personality", ""),
                "voice_notes": c.get("voice_notes", ""),
            }
    return {}


def _build_dialogue_delivery(dialogue_node: dict, speaker_voice: dict) -> tuple[str, str]:
    """Compose a concise delivery string for native-audio video generation."""
    personality = _summarize_voice_notes(speaker_voice.get("personality", ""))
    voice_desc = _summarize_voice_notes(speaker_voice.get("voice_description", ""))
    performance_direction = (dialogue_node.get("performance_direction") or "").strip()
    delivery_style = (
        speaker_voice.get("delivery_style")
        or speaker_voice.get("vocal_style")
        or _summarize_voice_notes(speaker_voice.get("voice_notes", ""))
    )
    tone = (speaker_voice.get("tone") or "").strip()
    pitch = (speaker_voice.get("pitch") or "").strip()
    accent = (speaker_voice.get("accent") or "").strip()
    env_intensity = (dialogue_node.get("env_intensity") or "").strip()
    env_distance = (dialogue_node.get("env_distance") or "").strip()
    env_medium = (dialogue_node.get("env_medium") or "").strip()
    tempo = (
        speaker_voice.get("tempo")
        or _infer_voice_tempo(
            performance_direction,
            delivery_style,
            speaker_voice.get("voice_notes", ""),
            env_intensity,
        )
    ).strip()

    parts: list[str] = []
    # Personality grounds how this character speaks — lead with it
    if personality:
        parts.append(personality)
    # Voice description provides holistic speech-style context
    if voice_desc and not _delivery_fragment_redundant(voice_desc, parts):
        parts.append(voice_desc)
    for value in (
        performance_direction,
        delivery_style,
        tone,
        pitch,
        accent,
        f"{tempo} tempo" if tempo else "",
        f"{env_intensity} projection" if env_intensity else "",
        f"{env_distance} distance" if env_distance else "",
    ):
        cleaned = _normalize_ws(value)
        if cleaned and not _delivery_fragment_redundant(cleaned, parts):
            parts.append(cleaned)
    # Audio medium modifier — affects playback quality/texture of the voice
    if env_medium and env_medium in ENV_MEDIUM_AUDIO:
        parts.append(f"Voice {ENV_MEDIUM_AUDIO[env_medium]}")
    return ", ".join(parts), tempo


def _summarize_voice_notes(voice_notes: str) -> str:
    """Trim freeform voice notes into a short prompt-safe phrase."""
    cleaned = _normalize_ws(voice_notes)
    if not cleaned:
        return ""
    first_clause = re.split(r"[.;:\n]+", cleaned, maxsplit=1)[0].strip()
    words = first_clause.split()
    if len(words) > 12:
        first_clause = " ".join(words[:12])
    return first_clause


def _infer_voice_tempo(*signals: str) -> str:
    """Infer broad tempo buckets from performance and voice hints."""
    combined = " ".join(_normalize_ws(signal).lower() for signal in signals if signal)
    if not combined:
        return "measured"
    if any(token in combined for token in ("rapid", "fast", "hurried", "urgent", "breathless", "rushed", "clipped", "shouting", "shout", "yelling", "energetic")):
        return "fast"
    if any(token in combined for token in ("slow", "measured", "deliberate", "careful", "whisper", "quiet", "soft")):
        return "slow"
    return "measured"


def _estimate_dialogue_timing(lines: list[str], tempo: str = "", env_intensity: str = "") -> dict[str, float | int | bool]:
    """Estimate full-line dialogue timing for a single clip or span budget."""
    cleaned_lines = [_normalize_ws(line) for line in lines if _normalize_ws(line)]
    if not cleaned_lines:
        return {
            "recommended_duration": MIN_VIDEO_DURATION_SECONDS,
            "speech_seconds": 0.0,
            "pause_seconds": 0.0,
            "word_count": 0,
            "turn_count": 0,
            "exceeds_model_max": False,
        }

    combined = " ".join(cleaned_lines)
    word_count = len(re.findall(r"\b[\w']+\b", combined))
    units = max(_count_dialogue_units(combined), 1)
    sentence_breaks = len(re.findall(r"[.!?]+", combined))
    clause_breaks = len(re.findall(r"[,;:—-]", combined))
    speaker_turns = max(len(cleaned_lines) - 1, 0)

    units_per_second = _tempo_units_per_second(tempo=tempo, env_intensity=env_intensity)
    speech_seconds = units / units_per_second
    pause_seconds = (
        sentence_breaks * 0.55 +
        clause_breaks * 0.2 +
        speaker_turns * 0.75
    )
    lead_in_seconds = 0.9 if speaker_turns == 0 else 1.35
    recommended_duration = max(
        MIN_VIDEO_DURATION_SECONDS,
        math.ceil(speech_seconds + pause_seconds + lead_in_seconds),
    )

    return {
        "recommended_duration": recommended_duration,
        "speech_seconds": round(speech_seconds, 2),
        "pause_seconds": round(pause_seconds + lead_in_seconds, 2),
        "word_count": word_count,
        "turn_count": speaker_turns + 1,
        "exceeds_model_max": recommended_duration > MAX_VIDEO_DURATION_SECONDS,
    }


def _estimate_dialogue_duration(lines: list[str], tempo: str = "", env_intensity: str = "") -> int:
    """Estimate clip duration for native-audio video generation.

    Conservative wrapper retained for callers that only need the integer.
    """
    return int(_estimate_dialogue_timing(
        lines,
        tempo=tempo,
        env_intensity=env_intensity,
    )["recommended_duration"])



def _count_dialogue_units(text: str) -> int:
    """Estimate spoken units across alphabetic and CJK dialogue."""
    cleaned = _normalize_ws(text)
    if not cleaned:
        return 0
    word_count = len(re.findall(r"\b[\w']+\b", cleaned))
    cjk_count = len(re.findall(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]", cleaned))
    return word_count + math.ceil(cjk_count / 2)


def _normalize_ws(text: str) -> str:
    """Collapse repeated whitespace for prompt-safe fragments."""
    return re.sub(r"\s+", " ", text or "").strip()


def _delivery_fragment_redundant(candidate: str, existing_parts: list[str]) -> bool:
    """Skip delivery fragments that substantially repeat existing phrasing."""
    candidate_lower = candidate.lower()
    candidate_words = {
        word for word in re.findall(r"[a-z']+", candidate_lower)
        if len(word) > 2
    }
    for existing in existing_parts:
        existing_lower = existing.lower()
        if candidate_lower in existing_lower or existing_lower in candidate_lower:
            return True
        existing_words = {
            word for word in re.findall(r"[a-z']+", existing_lower)
            if len(word) > 2
        }
        if candidate_words and existing_words:
            overlap = candidate_words & existing_words
            overlap_ratio = len(overlap) / min(len(candidate_words), len(existing_words))
            if len(overlap) >= 2 and overlap_ratio >= 0.5:
                return True
    return False
