from __future__ import annotations

import re
from pathlib import Path

from graph.store import GraphStore

from .models import ChunkSpec
from .workspace import SwarmWorkspace


def _clean_excerpt(text: str, limit: int = 480) -> str:
    compact = re.sub(r"\s+", " ", text).strip()
    return compact[:limit]


def build_chunks(project_dir: str | Path, workspace: SwarmWorkspace) -> list[ChunkSpec]:
    project_dir = Path(project_dir)
    store = GraphStore(project_dir)
    graph = store.load() if store.exists() else None

    chunks: list[ChunkSpec] = []
    scene_dir = project_dir / "creative_output" / "scenes"
    scene_files = sorted(scene_dir.glob("scene_*.md"))

    if scene_files:
        ordered_scenes = []
        if graph and graph.scene_order:
            ordered_scenes = [graph.scenes[sid] for sid in graph.scene_order if sid in graph.scenes]

        for index, scene_file in enumerate(scene_files, start=1):
            scene = ordered_scenes[index - 1] if index - 1 < len(ordered_scenes) else None
            text = scene_file.read_text(encoding="utf-8")
            scene_id = scene.scene_id if scene else None
            frame_ids = scene.frame_ids if scene else []
            dialogue_ids = []
            if graph and scene_id:
                dialogue_ids = [
                    did for did, node in graph.dialogue.items()
                    if node.scene_id == scene_id
                ]
            chunks.append(
                ChunkSpec(
                    chunk_id=f"chunk_scene_{index:03d}",
                    label=scene_file.stem,
                    source_path=str(scene_file.relative_to(project_dir)),
                    source_kind="scene_draft",
                    scene_id=scene_id,
                    scene_number=scene.scene_number if scene else index,
                    location_id=scene.location_id if scene else None,
                    cast_ids=scene.cast_present if scene else [],
                    prop_ids=scene.props_present if scene else [],
                    frame_ids=frame_ids,
                    dialogue_ids=dialogue_ids,
                    excerpt=_clean_excerpt(text),
                )
            )
    else:
        source_dir = project_dir / "source_files"
        for index, source_file in enumerate(sorted(source_dir.glob("*.*")), start=1):
            text = source_file.read_text(encoding="utf-8", errors="ignore")
            chunks.append(
                ChunkSpec(
                    chunk_id=f"chunk_source_{index:03d}",
                    label=source_file.stem,
                    source_path=str(source_file.relative_to(project_dir)),
                    source_kind="source_file",
                    excerpt=_clean_excerpt(text),
                )
            )

    workspace.write_json(
        workspace.partitions_dir / "chunks.json",
        {"chunks": [chunk.model_dump() for chunk in chunks]},
    )
    return chunks
