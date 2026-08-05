"""Story-atom execution spine: subprocess adapter + graph-v5 translation.

The vendored story-atom pipeline (``vendors/story_atom``) executes only as a
subprocess (never imported); its per-project sandbox is translated into the
wire's strict :class:`~pipeline.graph.v5.models.NarrativeGraphV5`.  The
deterministic fixture engine used by unit tests lives in
``pipeline.storyatom.testing``.
"""

from __future__ import annotations

from pipeline.storyatom.adapter import (
    ATOM_OUTLINE_PHASES,
    DEFAULT_TIMEOUT_SECONDS,
    STAGE1_PHASES,
    STAGE3_PHASES,
    STAGE4_PHASES,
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
    project_scope,
    run_atom_outline,
    run_stage1,
    run_stage3,
    run_stage4,
    sandbox_root,
    select_intake_files,
    stage_phases,
    storyatom_project_id,
)
from pipeline.storyatom.outline_artifacts import (
    ATOM_OUTLINE_MD,
    ATOM_OUTLINE_PHASE_NAMES,
    materialize_atom_outline_artifacts,
)
from pipeline.storyatom.translate import (
    dialogue_coverage_losses,
    load_dialogue_coverage,
    translate_stage1,
    translate_stage3,
    write_graph,
    write_spatial_degraded_report,
)

__all__ = [
    "ATOM_OUTLINE_MD",
    "ATOM_OUTLINE_PHASE_NAMES",
    "ATOM_OUTLINE_PHASES",
    "DEFAULT_TIMEOUT_SECONDS",
    "STAGE1_PHASES",
    "STAGE3_PHASES",
    "STAGE4_PHASES",
    "SUPPORTED_SOURCE_SUFFIXES",
    "StoryAtomEngine",
    "StoryAtomError",
    "StoryAtomRunResult",
    "StoryAtomStageError",
    "StoryAtomUnavailableError",
    "SubprocessStoryAtomEngine",
    "WIRE_FREEDOM_TO_STORYATOM",
    "WIRE_SCOPE_TO_STORYATOM",
    "dialogue_coverage_losses",
    "load_dialogue_coverage",
    "map_creative_freedom",
    "map_scope",
    "materialize_atom_outline_artifacts",
    "package_wiki",
    "project_scope",
    "run_atom_outline",
    "run_stage1",
    "run_stage3",
    "run_stage4",
    "sandbox_root",
    "select_intake_files",
    "stage_phases",
    "storyatom_project_id",
    "translate_stage1",
    "translate_stage3",
    "write_graph",
    "write_spatial_degraded_report",
]
