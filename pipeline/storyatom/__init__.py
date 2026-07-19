"""Story-atom execution spine: subprocess adapter + graph-v5 translation.

The vendored story-atom pipeline (``vendors/story_atom``) executes only as a
subprocess (never imported); its per-project sandbox is translated into the
wire's strict :class:`~pipeline.graph.v5.models.NarrativeGraphV5`.  The
deterministic fixture engine used by tests and the smoke lane lives in
``pipeline.storyatom.testing``.
"""

from __future__ import annotations

from pipeline.storyatom.adapter import (
    DEFAULT_TIMEOUT_SECONDS,
    STAGE1_PHASES,
    STAGE3_PHASES,
    SUPPORTED_SOURCE_SUFFIXES,
    StoryAtomEngine,
    StoryAtomError,
    StoryAtomRunResult,
    StoryAtomStageError,
    StoryAtomUnavailableError,
    SubprocessStoryAtomEngine,
    WIRE_FREEDOM_TO_STORYATOM,
    WIRE_SCOPE_TO_STORYATOM,
    map_creative_freedom,
    map_scope,
    package_wiki,
    run_stage1,
    run_stage3,
    sandbox_root,
    select_intake_files,
    storyatom_project_id,
)
from pipeline.storyatom.translate import (
    translate_stage1,
    translate_stage3,
    write_graph,
    write_spatial_degraded_report,
)

__all__ = [
    "DEFAULT_TIMEOUT_SECONDS",
    "STAGE1_PHASES",
    "STAGE3_PHASES",
    "SUPPORTED_SOURCE_SUFFIXES",
    "StoryAtomEngine",
    "StoryAtomError",
    "StoryAtomRunResult",
    "StoryAtomStageError",
    "StoryAtomUnavailableError",
    "SubprocessStoryAtomEngine",
    "WIRE_FREEDOM_TO_STORYATOM",
    "WIRE_SCOPE_TO_STORYATOM",
    "map_creative_freedom",
    "map_scope",
    "package_wiki",
    "run_stage1",
    "run_stage3",
    "sandbox_root",
    "select_intake_files",
    "storyatom_project_id",
    "translate_stage1",
    "translate_stage3",
    "write_graph",
    "write_spatial_degraded_report",
]
