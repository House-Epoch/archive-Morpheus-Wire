"""Story Atom execution spine and native authored-graph adapter.

The vendored story-atom pipeline (``skills/story_atom/engine``) executes only as a
subprocess (never imported); its per-project ``project_graph*.json`` package is
the authored graph consumed by Morpheus. The deterministic fixture engine used
by unit tests lives in ``pipeline.storyatom.testing``. Translation helpers
remain in their migration module but are not loaded by this runtime package.
"""

from __future__ import annotations

from pipeline.storyatom.readiness import (
    inspect_project,
    inspect_sandbox,
    outline_issues,
)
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
__all__ = [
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
    "map_creative_freedom",
    "map_scope",
    "package_wiki",
    "project_scope",
    "run_atom_outline",
    "run_stage1",
    "run_stage3",
    "run_stage4",
    "sandbox_root",
    "select_intake_files",
    "inspect_project",
    "inspect_sandbox",
    "outline_issues",
    "stage_phases",
    "storyatom_project_id",
]
