"""Video generation preflight helpers for the sidecar.

Story Atom packages the clip set and the media runtime validates every clip
input again before it spends, so the sidecar's only remaining preflight duty is
to refuse to spawn a render on a project whose Story Atom graph cannot be read.

The legacy repair lane (``graph_validate_video_direction`` /
``graph_assemble_prompts`` / ``prompt_pair_validator`` reruns against a v3
``GraphStore``) is gone with the narrative graphs it repaired.
"""
from __future__ import annotations

from pathlib import Path


def video_generation_preflight_error(project_dir: Path) -> str | None:
    """Return a blocking reason when Story Atom cannot describe a clip set."""
    try:
        from pipeline.storyatom.graph_handle import open_story_atom_graph

        graph = open_story_atom_graph(project_dir)
    except Exception as exc:  # noqa: BLE001 - surfaced as a preflight message
        return f"Video generation preflight failed while reading the Story Atom graph: {exc}"

    if not graph.ready:
        return (
            "Video generation preflight failed: the Story Atom graph is not "
            "authored yet."
        )
    return None
