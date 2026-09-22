"""Ready clip selection, read from Story Atom's route contract.

emit.md is the agent-facing statement of this same shape. A repair prompt
names these fields so it cannot ask for a different selection than the
schema Story Atom enforces.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

_SCHEMA = Path(__file__).resolve().parents[2] / "vendors/story_atom/storyatom/contracts/video-tool-decision.schema.json"


@lru_cache(maxsize=1)
def route_selection_contract() -> dict:
    """Required RouteSelection fields and visual modes. V2 does not alter them."""
    route = json.loads(_SCHEMA.read_text(encoding="utf-8"))["$defs"]["RouteSelection"]
    return {
        "required": tuple(route["required"]),
        "modes": tuple(route["properties"]["visual_input_mode"]["enum"]),
    }


def clip_selection_repair_instruction(*, pointer: str, code: str) -> str:
    """Tell the next director call which selection fields Story Atom requires."""
    contract = route_selection_contract()
    fields = ", ".join(contract["required"])
    modes = ", ".join(contract["modes"])
    return (
        "The previous ready reply was rejected by Story Atom at " + pointer
        + " with " + code + ". On a ready clip, selection is never null. "
        "Copy one exact offered, enabled, eligible profile into selection with "
        + fields + ". visual_input_mode is one of " + modes
        + ". board_artifact_id is the attached board id only when the mode is storyboard; otherwise null. "
        "visual_guidance is a nonempty complete provider prompt. "
        "A non-ready status keeps selection null. Do not replay the rejected reply."
    )
