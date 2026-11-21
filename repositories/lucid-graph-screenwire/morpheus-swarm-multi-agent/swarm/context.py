from __future__ import annotations

from pathlib import Path

from graph.store import GraphStore

from .models import ChunkSpec
from .workspace import SwarmWorkspace


def build_graph_slice(project_dir: str | Path, chunk: ChunkSpec, workspace: SwarmWorkspace) -> Path:
    project_dir = Path(project_dir)
    store = GraphStore(project_dir)
    graph = store.load() if store.exists() else None

    payload: dict = {
        "chunk": chunk.model_dump(),
        "project": {},
        "scene": None,
        "frames": [],
        "dialogue": [],
        "cast": [],
        "locations": [],
        "props": [],
    }

    if graph:
        payload["project"] = graph.project.model_dump()
        if chunk.scene_id and chunk.scene_id in graph.scenes:
            scene = graph.scenes[chunk.scene_id]
            payload["scene"] = scene.model_dump()
            payload["frames"] = [
                graph.frames[fid].model_dump()
                for fid in chunk.frame_ids
                if fid in graph.frames
            ]
            payload["dialogue"] = [
                graph.dialogue[did].model_dump()
                for did in chunk.dialogue_ids
                if did in graph.dialogue
            ]
            payload["cast"] = [
                graph.cast[cid].model_dump()
                for cid in chunk.cast_ids
                if cid in graph.cast
            ]
            if chunk.location_id and chunk.location_id in graph.locations:
                payload["locations"] = [graph.locations[chunk.location_id].model_dump()]
            payload["props"] = [
                graph.props[pid].model_dump()
                for pid in chunk.prop_ids
                if pid in graph.props
            ]

    out_path = workspace.slices_dir / f"{chunk.chunk_id}.json"
    workspace.write_json(out_path, payload)
    return out_path
