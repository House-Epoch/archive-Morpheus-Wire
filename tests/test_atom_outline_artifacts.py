"""atom_outline materializes Story Atom stages 1–4 into Studio outline surfaces."""

from __future__ import annotations

import json
from pathlib import Path

from pipeline.storyatom.adapter import ATOM_OUTLINE_PHASES, STAGE1_PHASES
from pipeline.storyatom.outline_artifacts import (
    ATOM_OUTLINE_MD,
    ATOM_OUTLINE_PHASE_NAMES,
    materialize_atom_outline_artifacts,
)
from web.workspace_outline import _build_skeleton_plan


def test_atom_outline_phases_are_story_atom_stage1_waves() -> None:
    # v1.5: the outline is waves of reading, not v1 phase names.
    assert ATOM_OUTLINE_PHASES == STAGE1_PHASES
    assert ATOM_OUTLINE_PHASES[0] == "1"
    # Wave 4 is the first wave that cuts, and it belongs to stage 3 now.
    assert "4" not in ATOM_OUTLINE_PHASES
    assert ATOM_OUTLINE_PHASES[-1] == "3.5"
    # Outline markdown labels stay human-readable product names.
    # `scenes` is deliberately absent: the cut runs in stage 3, after the
    # reference images, so crediting the outline with it would misreport what
    # produced the bible files this tuple is stamped into.
    assert ATOM_OUTLINE_PHASE_NAMES == ("world", "story", "enrich")


