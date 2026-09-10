"""Project Story Atom's legacy FrameIntent into model-visible narrative truth.

Frame Director v2 must not be primed by Wave-6-era camera, shot, reference or
editing suggestions. The complete source intent remains durable outside the LLM
input for revision identity and historical recovery; this projection contains
only story/continuity facts useful to directing the next cinematic still.
"""
from __future__ import annotations

from copy import deepcopy

from pipeline.directing.prompts import DirectorInputError

STORY_GOAL_FIELDS = (
    "schema_version",
    "frame_id",
    "scene_id",
    "ordinal",
    "chr_ids",
    "evt_ids",
    "beat_ids",
    "story_time",
    "narrative_purpose",
    "required_variant_ids",
    "offscreen_entity_ids",
    "dialogue_ids",
    "required_actions",
    "constraints",
    "look_snapshot_id",
)

RETIRED_CREATIVE_FIELDS = frozenset(
    {"base_shot", "allowed_changes", "locks", "eligible_variant_ids"}
)


def project_frame_story_goal(intent: dict) -> dict:
    """Return the narrative cursor v2 may see, with old shot authorship removed."""
    if not isinstance(intent, dict):
        raise DirectorInputError("Frame story goal requires one canonical source intent")
    missing = [field for field in STORY_GOAL_FIELDS if field not in intent]
    if missing:
        raise DirectorInputError(
            "Frame story goal source is missing canonical fields: " + ", ".join(missing)
        )
    goal = {field: deepcopy(intent[field]) for field in STORY_GOAL_FIELDS}
    if RETIRED_CREATIVE_FIELDS & set(goal):
        raise DirectorInputError("Retired FrameIntent creative fields leaked into the v2 story goal")
    return goal
