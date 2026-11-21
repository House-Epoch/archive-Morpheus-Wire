from __future__ import annotations

from pathlib import Path

from graph.materializer import materialize_manifest
from graph.prompt_assembler import assemble_image_prompt, assemble_video_prompt
from graph.schema import (
    CastFrameState,
    CastNode,
    DialogueNode,
    FrameNode,
    LocationFrameState,
    LocationNode,
    NarrativeGraph,
    ProjectNode,
    PropFrameState,
    PropNode,
    SceneNode,
)
from graph.store import GraphStore

from .workspace import SwarmWorkspace


PROMPT_OUTPUT_LOCATIONS = [
    "frames/prompts/{frame_id}_image.json",
    "video/prompts/{frame_id}_video.json",
    "cast/prompts/{cast_id}_composite.json",
    "locations/prompts/{location_id}_location.json",
    "props/prompts/{prop_id}_prop.json",
    "frames/storyboard_prompts/{scene_id}_storyboard.json",
]


def _model_fields(model_cls: type) -> list[str]:
    return sorted(model_cls.model_fields.keys())


def capture_compatibility_baseline(project_dir: str | Path, workspace: SwarmWorkspace) -> Path:
    workspace.ensure_dirs()
    project_dir = Path(project_dir)
    store = GraphStore(project_dir)
    graph = store.load() if store.exists() else None
    manifest_path = project_dir / "project_manifest.json"

    baseline = {
        "project_dir": str(project_dir),
        "graph_contract": {
            "top_level_keys": _model_fields(NarrativeGraph),
            "project_fields": _model_fields(ProjectNode),
            "cast_fields": _model_fields(CastNode),
            "location_fields": _model_fields(LocationNode),
            "prop_fields": _model_fields(PropNode),
            "scene_fields": _model_fields(SceneNode),
            "frame_fields": _model_fields(FrameNode),
            "dialogue_fields": _model_fields(DialogueNode),
            "cast_frame_state_fields": _model_fields(CastFrameState),
            "prop_frame_state_fields": _model_fields(PropFrameState),
            "location_frame_state_fields": _model_fields(LocationFrameState),
        },
        "output_contract": {
            "prompt_output_locations": PROMPT_OUTPUT_LOCATIONS,
            "image_prompt_keys": [],
            "video_prompt_keys": [],
            "manifest_top_level_keys": [],
            "manifest_frame_keys": [],
        },
        "project_counts": {},
    }

    if graph:
        baseline["project_counts"] = {
            "cast": len(graph.cast),
            "locations": len(graph.locations),
            "props": len(graph.props),
            "scenes": len(graph.scenes),
            "frames": len(graph.frames),
            "dialogue": len(graph.dialogue),
            "edges": len(graph.edges),
        }
        if graph.frame_order:
            first_frame_id = graph.frame_order[0]
            baseline["output_contract"]["image_prompt_keys"] = sorted(
                assemble_image_prompt(graph, first_frame_id).keys()
            )
            baseline["output_contract"]["video_prompt_keys"] = sorted(
                assemble_video_prompt(graph, first_frame_id).keys()
            )

    if manifest_path.exists():
        manifest = workspace.read_json(manifest_path)
        baseline["output_contract"]["manifest_top_level_keys"] = sorted(manifest.keys())
        frames = manifest.get("frames") or []
        if frames:
            baseline["output_contract"]["manifest_frame_keys"] = sorted(frames[0].keys())

    out_path = workspace.compatibility_dir / "baseline_contract.json"
    workspace.write_json(out_path, baseline)
    return out_path


def snapshot_manifest_projection(project_dir: str | Path, workspace: SwarmWorkspace) -> Path | None:
    project_dir = Path(project_dir)
    store = GraphStore(project_dir)
    if not store.exists():
        return None
    graph = store.load()
    temp_manifest = workspace.compatibility_dir / "project_manifest_projection.json"
    materialize_manifest(graph, temp_manifest)
    return temp_manifest
