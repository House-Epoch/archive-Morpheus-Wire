"""Canonical relative paths inside a project sandbox."""

from __future__ import annotations

from pathlib import PurePosixPath

# Service outputs (fixed contract)
PROJECT_GRAPH = "graph/project_graph.json"
# Plan name alias (identical payload to project_graph.json)
STORY_ATOM = "graph/story_atom.json"
PROJECT_WIKI_PDF = "wiki/project_wiki.pdf"
WIKI_MODEL = "wiki/wiki_model.json"

STATUS = "status.json"
USAGE = "usage.json"
REPORT = "REPORT.md"

INTAKE_MANIFEST = "intake/manifest.json"
INTAKE_RAW = "intake/raw"
SOURCE_GRID_JSON = "source/source_grid.json"
SOURCE_GRID_TXT = "source/source_grid.txt"
SOURCE_ASSETS = "source/assets"
SOURCE_EXCERPTS = "source/excerpts.json"
# Every spoken line the source holds, located mechanically: coordinates, speaker
# and words. Written once and read by each phase that has to route dialogue
# downward, so the list a phase is working against is inspectable after the run
# rather than only existing inside a prompt nobody kept.
SOURCE_DIALOGUE_INDEX = "source/dialogue_index.json"

# Every word that reaches each minted entity id, and every word that reaches two
# of them and therefore reaches neither. Written at the world phase because that
# is the only moment the whole cast list exists at once; read back into each
# later phase's context so an agent selects a declared spelling instead of
# inventing a second one.
GRAPH_NAMES = "graph/naming_report.json"

GRAPH_WORLD = "graph/world.json"
GRAPH_STORY = "graph/story.json"
GRAPH_ENTITIES = "graph/entities.json"
GRAPH_SCENES = "graph/scenes.json"
GRAPH_BEATS = "graph/beats.json"
GRAPH_FRAMES = "graph/frames.json"

PHASE_DIRS = {
    "world": "agents/phase_01_world",
    "story": "agents/phase_02_story",
    "enrich": "agents/phase_03_enrich",
    "scenes": "agents/phase_04_scenes",
    "cut": "agents/phase_04_cut",
    "beats": "agents/phase_05_beats",
    "pages": "agents/phase_05_pages",
    "frames": "agents/phase_06_frames",
}


def phase_output(phase: str) -> str:
    return f"{PHASE_DIRS[phase]}/output.json"


def phase_usage(phase: str) -> str:
    return f"{PHASE_DIRS[phase]}/usage.json"


def phase_prompt_bundle(phase: str) -> str:
    return f"{PHASE_DIRS[phase]}/prompt_bundle.md"


def is_under_sandbox(rel: str) -> bool:
    """Reject path traversal; require relative path with no parent escapes."""
    p = PurePosixPath(rel.replace("\\", "/"))
    if p.is_absolute():
        return False
    return ".." not in p.parts
