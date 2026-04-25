"""Unit tests for the asset-index → graph overlay added for audit finding B3.

The overlay runs on the web pod's scaffold-refresh path and patches storage
pointers into the locally cached narrative graph for frames/entities that
reached Supabase Storage but whose graph write was lost. Without it, a
worker-side transient 5xx between the Storage upload and the graph PATCH
leaves the asset permanently invisible to the UI.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from server import (
    _overlay_asset_index_onto_local_graph,
    _parse_logical_path_for_overlay,
)


class _FakePersistence:
    def __init__(self, rows: list[dict[str, Any]]):
        self._rows = rows
        self.calls: list[tuple[str, list[str] | None]] = []
        self.graph_snapshot_reasons: list[str] = []

    async def list_project_assets(
        self,
        project_id: str,
        *,
        asset_kinds: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        self.calls.append((project_id, asset_kinds))
        return list(self._rows)

    async def upsert_graph_snapshot(self, project_dir: Path, *, reason: str) -> dict[str, Any]:
        self.graph_snapshot_reasons.append(reason)
        return {"project_id": project_dir.name, "metadata": {"reason": reason}}


def test_parse_logical_path_frame_image() -> None:
    assert _parse_logical_path_for_overlay("frames/composed/scene_01_gen.png") == (
        "frames",
        "scene_01",
    )
    assert _parse_logical_path_for_overlay("frames/composed/scene_02.png") == (
        "frames",
        "scene_02",
    )


def test_parse_logical_path_video_clip() -> None:
    assert _parse_logical_path_for_overlay("video/clips/scene_01_clip.mp4") == (
        "frames_video",
        "scene_01",
    )
    assert _parse_logical_path_for_overlay("video/clips/scene_02.mp4") == (
        "frames_video",
        "scene_02",
    )


def test_parse_logical_path_entities() -> None:
    assert _parse_logical_path_for_overlay("cast/composites/nova_ref.png") == (
        "cast",
        "nova",
    )
    assert _parse_logical_path_for_overlay("locations/primary/observatory.png") == (
        "locations",
        "observatory",
    )
    assert _parse_logical_path_for_overlay("props/generated/sextant.png") == (
        "props",
        "sextant",
    )


def test_parse_logical_path_ignores_unrelated_paths() -> None:
    assert _parse_logical_path_for_overlay("project_manifest.json") is None
    assert _parse_logical_path_for_overlay("frames/prompts/scene_01.json") is None
    assert _parse_logical_path_for_overlay("") is None


@pytest.mark.asyncio
async def test_overlay_fills_missing_storage_pointers(tmp_path: Path) -> None:
    project_id = "demo_project"
    project_dir = tmp_path / project_id
    (project_dir / "graph").mkdir(parents=True)
    # Graph has a frame + entities without storage pointers (simulates a
    # worker-side graph PATCH that failed after the Storage upload landed).
    graph = {
        "frames": {
            "scene_01": {"id": "scene_01", "name": "Opening"},
            "scene_02": {
                "id": "scene_02",
                "name": "Established",
                "storage_object_path": "already/set.png",
                "storage_bucket": "screenwire",
            },
        },
        "cast": {"nova": {"id": "nova", "name": "Nova"}},
        "locations": {"observatory": {"id": "observatory", "name": "Observatory"}},
        "props": {"sextant": {"id": "sextant", "name": "Sextant"}},
    }
    (project_dir / "graph" / "narrative_graph.json").write_text(
        json.dumps(graph), encoding="utf-8"
    )

    rows = [
        {
            "logical_path": "frames/composed/scene_01_gen.png",
            "storage_bucket": "screenwire",
            "storage_object_path": "owner_x/demo_project/frames/composed/scene_01_gen.png",
        },
        # Scene 2 already has pointers — overlay must not overwrite.
        {
            "logical_path": "frames/composed/scene_02_gen.png",
            "storage_bucket": "screenwire",
            "storage_object_path": "owner_x/demo_project/frames/composed/scene_02_gen.png",
        },
        {
            "logical_path": "video/clips/scene_01_clip.mp4",
            "storage_bucket": "screenwire",
            "storage_object_path": "owner_x/demo_project/video/clips/scene_01_clip.mp4",
        },
        {
            "logical_path": "cast/composites/nova_ref.png",
            "storage_bucket": "screenwire",
            "storage_object_path": "owner_x/demo_project/cast/composites/nova_ref.png",
        },
        {
            "logical_path": "locations/primary/observatory.png",
            "storage_bucket": "screenwire",
            "storage_object_path": "owner_x/demo_project/locations/primary/observatory.png",
        },
        {
            "logical_path": "props/generated/sextant.png",
            "storage_bucket": "screenwire",
            "storage_object_path": "owner_x/demo_project/props/generated/sextant.png",
        },
        # Unknown entity: overlay must ignore rather than crash.
        {
            "logical_path": "cast/composites/ghost_ref.png",
            "storage_bucket": "screenwire",
            "storage_object_path": "x/y.png",
        },
    ]
    fake = _FakePersistence(rows)

    await _overlay_asset_index_onto_local_graph(project_id, fake, tmp_path)

    patched = json.loads(
        (project_dir / "graph" / "narrative_graph.json").read_text(encoding="utf-8")
    )
    scene_01 = patched["frames"]["scene_01"]
    assert scene_01["storage_object_path"].endswith("scene_01_gen.png")
    assert scene_01["storage_bucket"] == "screenwire"
    assert scene_01["video_storage_object_path"].endswith("scene_01_clip.mp4")
    assert scene_01["video_storage_bucket"] == "screenwire"
    # Scene 2 already had a pointer — overlay must not overwrite.
    assert patched["frames"]["scene_02"]["storage_object_path"] == "already/set.png"
    assert patched["cast"]["nova"]["storage_object_path"].endswith("nova_ref.png")
    assert patched["locations"]["observatory"]["storage_object_path"].endswith("observatory.png")
    assert patched["props"]["sextant"]["storage_object_path"].endswith("sextant.png")
    assert fake.graph_snapshot_reasons == ["asset_index_overlay"]


@pytest.mark.asyncio
async def test_overlay_noop_when_no_rows(tmp_path: Path) -> None:
    project_id = "demo_project"
    project_dir = tmp_path / project_id
    (project_dir / "graph").mkdir(parents=True)
    before = {"frames": {"scene_01": {"id": "scene_01"}}}
    path = project_dir / "graph" / "narrative_graph.json"
    path.write_text(json.dumps(before), encoding="utf-8")
    mtime_before = path.stat().st_mtime_ns

    fake = _FakePersistence([])
    await _overlay_asset_index_onto_local_graph(project_id, fake, tmp_path)

    # No rows → nothing to merge → file left untouched (no needless rewrite
    # that would invalidate the snapshot cache).
    assert path.stat().st_mtime_ns == mtime_before
    assert json.loads(path.read_text(encoding="utf-8")) == before
    assert fake.graph_snapshot_reasons == []


@pytest.mark.asyncio
async def test_overlay_skips_when_graph_file_missing(tmp_path: Path) -> None:
    project_id = "demo_project"
    # Graph file doesn't exist — overlay must not error and must not create
    # a file either (that'd be a surprising side effect for a project that
    # hasn't been hydrated yet).
    fake = _FakePersistence(
        [
            {
                "logical_path": "frames/composed/scene_01_gen.png",
                "storage_bucket": "screenwire",
                "storage_object_path": "x/y.png",
            }
        ]
    )
    await _overlay_asset_index_onto_local_graph(project_id, fake, tmp_path)
    assert not (tmp_path / project_id / "graph" / "narrative_graph.json").exists()
