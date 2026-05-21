"""Controlled vocabularies for the canonical graph schema."""

from __future__ import annotations

from enum import Enum


class EntityType(str, Enum):
    CAST = "cast"
    LOCATION = "location"
    PROP = "prop"


class NarrativeRole(str, Enum):
    PROTAGONIST = "protagonist"
    ANTAGONIST = "antagonist"
    MENTOR = "mentor"
    ALLY = "ally"
    CATALYST = "catalyst"
    SUPPORTING = "supporting"
    BACKGROUND = "background"


class CastFrameRole(str, Enum):
    """How a cast member participates in a specific frame."""
    SUBJECT = "subject"          # Camera's focus, grammatical agent
    OBJECT = "object"            # Action directed at them
    BACKGROUND = "background"    # Visible but not focal
    PARTIAL = "partial"          # Partially visible (OTS back of head, hand)
    REFERENCED = "referenced"    # Mentioned in dialogue but not physically present


class PropFrameRole(str, Enum):
    """How a prop participates in a specific frame."""
    ACTIVE_HELD = "active_held"      # Character gripping/using it
    ACTIVE_FOCAL = "active_focal"    # F11 — the frame is about this object
    PASSIVE_PRESENT = "passive_present"  # Visible but not interacted with
    TRANSFERRED = "transferred"      # Changes hands in this frame
    INTRODUCED = "introduced"        # First appearance in the story


class PropRelation(str, Enum):
    """Controlled vocabulary for cast↔prop interactions rendered into the
    prompt as a verb phrase (e.g. "Lyra holding needle", "Kael leaning
    against workbench"). Keep values lowercase snake_case so the prompt
    builder can drop them into sentences directly. Lets the B-author and
    prompt_assembler agree on what the image model should draw instead of
    free-wheeling text like "interacts with".
    """

    # Manual / hand contact
    HOLDING = "holding"              # Single- or two-handed grip, active use
    GRASPING = "grasping"            # Gripping firmly, tension implied
    CARRYING = "carrying"            # Holding while in motion
    LIFTING = "lifting"              # Picking up from below
    PLACING = "placing"              # Setting down onto a surface
    DROPPING = "dropping"            # Releasing intentionally
    REACHING_FOR = "reaching_for"    # Hand extended, not yet touching
    TOUCHING = "touching"            # Finger/hand contact, no grip
    POINTING_AT = "pointing_at"      # Directing attention toward it
    PASSING = "passing"              # Handing to another character
    RECEIVING = "receiving"          # Accepting from another character

    # Body contact (non-hand)
    SITTING_ON = "sitting_on"        # Seated on a surface/chair/ground feature
    STANDING_ON = "standing_on"      # Feet planted on prop/surface
    STEPPING_ON = "stepping_on"      # Foot contact in transit
    KNEELING_BESIDE = "kneeling_beside"  # Knee-level contact or proximity
    LEANING_ON = "leaning_on"        # Body weight on top of the prop
    LEANING_AGAINST = "leaning_against"  # Body weight against side of prop
    WEARING = "wearing"              # On body: coat, glasses, hat

    # Purely visual / implied
    LOOKING_AT = "looking_at"        # Eyes directed at prop, no contact
    EXAMINING = "examining"          # Focused inspection, close proximity
    USING = "using"                  # Operating it (writing, cutting, etc.)
    AIMING_AT = "aiming_at"          # Directing a weapon/tool toward it
    BEHIND = "behind"                # Prop between cast and camera (occluding)
    IN_FRONT_OF = "in_front_of"      # Cast between prop and camera
    NEAR = "near"                    # Proximity only
    ADJACENT_TO = "adjacent_to"      # Immediately beside


class EdgeType(str, Enum):
    # Frame linkage
    APPEARS_IN = "appears_in"            # entity → frame
    AT_LOCATION = "at_location"          # frame → location variant
    USES_PROP = "uses_prop"              # frame → prop (with role)
    DIALOGUE_SPANS = "dialogue_spans"    # dialogue → frame (temporal span)
    SPOKEN_BY = "spoken_by"              # dialogue → cast
    FOLLOWS = "follows"                  # frame → frame (sequence)
    CONTINUITY_CHAIN = "continuity_chain"  # frame → frame (same scene+loc)

    # Entity relationships
    CO_OCCURRENCE = "co_occurrence"
    DIALOGUE_EXCHANGE = "dialogue_exchange"
    POSSESSION = "possession"            # temporal: cast → prop
    CONTAINMENT = "containment"          # location → entity
    AUTHORITY = "authority"
    CONFLICT = "conflict"
    KINSHIP = "kinship"
    ALLIANCE = "alliance"
    AVERSION = "aversion"

    # Hierarchy
    CHILD_OF = "child_of"                # location variant → parent
    BELONGS_TO_SCENE = "belongs_to_scene"  # frame → scene
    SCENE_IN_ACT = "scene_in_act"        # scene → act


class LightingDirection(str, Enum):
    TOP = "top"
    SIDE_LEFT = "side_left"
    SIDE_RIGHT = "side_right"
    SIDE_RAKING = "side_raking"
    BACK = "back"
    RIM = "rim"
    UNDER = "under"
    AMBIENT = "ambient"
    SPLIT = "split"


class LightingQuality(str, Enum):
    HARSH = "harsh"
    SOFT = "soft"
    DIFFUSED = "diffused"
    DAPPLED = "dappled"
    VOLUMETRIC = "volumetric"
    FLICKERING = "flickering"


class TimeOfDay(str, Enum):
    DAWN = "dawn"
    MORNING = "morning"
    MIDDAY = "midday"
    AFTERNOON = "afternoon"
    DUSK = "dusk"
    NIGHT = "night"


class FramingTier(str, Enum):
    BEGINNING = "beginning"
    MID = "mid"
    END = "end"


class Posture(str, Enum):
    STANDING = "standing"
    SITTING = "sitting"
    CROUCHING = "crouching"
    KNEELING = "kneeling"
    LYING = "lying"
    WALKING = "walking"
    RUNNING = "running"
    LEANING = "leaning"
    HUNCHED = "hunched"
    # Action-oriented postures added 2026-05-03 — Phase 2 prose REP
    # consistently emitted these for combat / stunt scenes (Power
    # Rangers audit, scene 6: Marvin Crane "falling" through a
    # warehouse skylight) and the validator's narrower set caused
    # rep_did_not_converge fails. The reference vocab in
    # `graph/prose_schema_counterwave.py:POSTURE_VALUES` and the
    # prompt-instruction strings in run_pipeline.py mirror this list.
    FALLING = "falling"
    STRIKING = "striking"
    LUNGING = "lunging"


class EmotionalArc(str, Enum):
    """Direction of tension/emotion relative to previous frame."""
    RISING = "rising"
    FALLING = "falling"
    STATIC = "static"
    PEAK = "peak"
    RELEASE = "release"


class CastStateTag(str, Enum):
    """Canonical state tags for character appearance variants.
    Each tag maps to a reference image variant generated via sw_edit_image."""
    BASE = "base"
    WET = "wet"
    SWEATING = "sweating"
    WOUNDED = "wounded"
    BLOODIED = "bloodied"
    DIRTY = "dirty"
    TORN_CLOTHING = "torn_clothing"
    FORMAL = "formal"
    CASUAL = "casual"
    DISGUISED = "disguised"
    NIGHT = "night"
    EXHAUSTED = "exhausted"


# ═══════════════════════════════════════════════════════════════════════════════
# New plan enums (morpheuswire_plan.md — additive only)
# ═══════════════════════════════════════════════════════════════════════════════


class CreativeFreedomLevel(str, Enum):
    """§3.6 creative freedom tiers."""
    STRICT = "strict"
    BALANCED = "balanced"
    CREATIVE = "creative"
    UNBOUND = "unbound"


class RippleWaveDirection(str, Enum):
    """Beat/frame ripple wave direction (§4.5.0)."""
    FORWARD = "forward"
    BACKWARD = "backward"


class BeatDirectiveKind(str, Enum):
    """Closed enum for wave-2 beat directives (§4.5.0)."""
    NONE = "none"
    SCOPE_DOWN = "scope_down"
    EMPHASIZE = "emphasize"
    TIGHTEN_THREAD = "tighten_thread"
    EXTEND_THREAD = "extend_thread"
    SHIFT_MOOD = "shift_mood"
    REVISE_FACING = "revise_facing"
    REVISE_CHOSEN_VIEW = "revise_chosen_view"
    ADD_TRANSITION = "add_transition"
    REMOVE_TRANSITION = "remove_transition"
    REVISE_STATE = "revise_state"
    RESCOPE_SEVERITY = "rescope_severity"
    REVISE_SPATIAL_RELATION = "revise_spatial_relation"


class FrameDirectiveKind(str, Enum):
    """Closed enum for wave-2 frame directives (§4.6)."""
    NONE = "none"
    REVISE_CAMERA = "revise_camera"
    REVISE_FRAMING = "revise_framing"
    ADD_CUT = "add_cut"
    DROP_CUT = "drop_cut"
    REVISE_POSITION = "revise_position"
    REVISE_FACING = "revise_facing"
    REVISE_DISTANCE = "revise_distance"


class CameraAngle(str, Enum):
    """Shot description camera angles (§4.6.1)."""
    EYE_LEVEL = "eye_level"
    LOW = "low"
    HIGH = "high"
    DUTCH = "dutch"
    OVER_SHOULDER = "over_shoulder"
    POV = "pov"


class CameraDistance(str, Enum):
    """Shot description distance classes (§4.6.1)."""
    EXTREME_WIDE = "extreme_wide"
    WIDE = "wide"
    MEDIUM = "medium"
    CLOSE = "close"
    EXTREME_CLOSE = "extreme_close"


class CameraMotion(str, Enum):
    """Shot description camera motion (§4.6.1)."""
    STATIC = "static"
    PAN = "pan"
    TRACK = "track"
    DOLLY = "dolly"
    HANDHELD = "handheld"


class BlockingFacing(str, Enum):
    """Per-cast facing in blocking (§4.6.2)."""
    CAMERA = "camera"
    AWAY = "away"
    LEFT = "left"
    RIGHT = "right"
    THREE_QUARTER_LEFT = "three_quarter_left"
    THREE_QUARTER_RIGHT = "three_quarter_right"
    PROFILE_LEFT = "profile_left"
    PROFILE_RIGHT = "profile_right"


class MorpheusJobState(str, Enum):
    """Job lifecycle states (§5.1)."""
    DRAFT = "draft"
    NORMALIZING = "normalizing"
    OUTLINING = "outlining"
    STORY_PLANNING = "story_planning"
    AWAITING_OUTLINE_APPROVAL = "awaiting_outline_approval"
    REF_GENERATING = "ref_generating"
    BEAT_WRITING = "beat_writing"
    AWAITING_SCRIPT_APPROVAL = "awaiting_script_approval"
    FRAME_WRITING = "frame_writing"
    ASSEMBLED = "assembled"
    DONE = "done"
    OUTLINE_REJECTED = "outline_rejected"
    SCRIPT_REJECTED = "script_rejected"
    REF_SERVICE_UNAVAILABLE = "ref_service_unavailable"
    AWAITING_APPROVAL_EXPIRED = "awaiting_approval_expired"
    AGENT_FAILURE_UNRECOVERABLE = "agent_failure_unrecoverable"
