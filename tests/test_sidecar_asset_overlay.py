from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import pytest

from web.sidecar_asset_overlay import (
    ASSET_KINDS_FOR_GRAPH_OVERLAY,
    overlay_asset_index_onto_local_graph,
    parse_logical_path_for_overlay,
)


class FakeAssetPersistence:
    def __init__(self, rows: list[dict[str, Any]], snapshot: dict[str, Any] | None = None) -> None:
        self.rows = rows
        self.snapshot = snapshot
        self.list_calls: list[tuple[str, list[str]]] = []
        self.upserted: list[tuple[Path, str]] = []
        self.synced: list[tuple[Path, str, Path]] = []
        self.fetch_graph_snapshot_calls: list[str] = []

    async def list_project_assets(self, project_id: str, *, asset_kinds: list[str]) -> list[dict[str, Any]]:
        self.list_calls.append((project_id, asset_kinds))
        return self.rows

    async def fetch_graph_snapshot(self, project_id: str) -> dict[str, Any] | None:
        self.fetch_graph_snapshot_calls.append(project_id)
        return self.snapshot

    async def upsert_graph_snapshot(self, project_dir: Path, *, reason: str) -> None:
        self.upserted.append((project_dir, reason))

    async def ensure_asset_synced(self, project_dir: Path, rel_path: str, *, local_path: Path) -> None:
        self.synced.append((project_dir, rel_path, local_path))


def _write_graph(project_dir: Path, graph: dict[str, Any]) -> Path:
    graph_path = project_dir / "graph" / "narrative_graph.json"
    graph_path.parent.mkdir(parents=True)
    graph_path.write_text(json.dumps(graph, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return graph_path


def _log_recorder(events: list[tuple[int, str, dict[str, Any]]]):
    def _record(_logger: logging.Logger, level: int, event: str, **fields: Any) -> None:
        events.append((level, event, fields))

    return _record


def test_parse_logical_path_for_overlay_maps_canonical_media_paths() -> None:
    assert parse_logical_path_for_overlay("frames/composed/f_001_gen.png") == ("frames", "f_001")
    assert parse_logical_path_for_overlay("video/clips/f_001.mp4") == ("frames_video", "f_001")
    assert parse_logical_path_for_overlay("cast/composites/cast_ava_ref.png") == ("cast", "cast_ava")
    assert parse_logical_path_for_overlay("locations/primary/loc_roof.png") == ("locations", "loc_roof")
    assert parse_logical_path_for_overlay("props/generated/prop_radio.png") == ("props", "prop_radio")
    assert parse_logical_path_for_overlay("video/export/final.mp4") is None


@pytest.mark.asyncio
async def test_overlay_asset_index_patches_graph_storage_fields(tmp_path: Path) -> None:
    project_id = "project_1"
    project_dir = tmp_path / project_id
    graph_path = _write_graph(
        project_dir,
        {
            "frames": {"f_001": {}},
            "cast": {"cast_ava": {"composite_path": "cast/composites/cast_ava_ref.png"}},
            "locations": {"loc_roof": {"primary_image_path": "locations/primary/loc_roof.png"}},
            "props": {"prop_radio": {"image_path": "props/generated/prop_radio.png"}},
        },
    )
    persistence = FakeAssetPersistence(
        [
            {
                "logical_path": "frames/composed/f_001_gen.png",
                "storage_bucket": "media",
                "storage_object_path": "objects/f_001.png",
            },
            {
                "logical_path": "video/clips/f_001.mp4",
                "storage_bucket": "media",
                "storage_object_path": "objects/f_001.mp4",
            },
            {
                "logical_path": "cast/composites/cast_ava_ref.png",
                "storage_bucket": "media",
                "storage_object_path": "objects/cast_ava.png",
            },
            {
                "logical_path": "locations/primary/loc_roof.png",
                "storage_bucket": "media",
                "storage_object_path": "objects/loc_roof.png",
            },
            {
                "logical_path": "props/generated/prop_radio.png",
                "storage_bucket": "media",
                "storage_object_path": "objects/prop_radio.png",
            },
        ]
    )
    events: list[tuple[int, str, dict[str, Any]]] = []

    await overlay_asset_index_onto_local_graph(
        project_id,
        persistence,
        tmp_path,
        log_event=_log_recorder(events),
    )

    graph = json.loads(graph_path.read_text(encoding="utf-8"))
    frame = graph["frames"]["f_001"]
    assert frame["storage_object_path"] == "objects/f_001.png"
    assert frame["storage_bucket"] == "media"
    assert frame["video_storage_object_path"] == "objects/f_001.mp4"
    assert frame["video_storage_bucket"] == "media"
    assert graph["cast"]["cast_ava"]["storage_object_path"] == "objects/cast_ava.png"
    assert graph["locations"]["loc_roof"]["storage_object_path"] == "objects/loc_roof.png"
    assert graph["props"]["prop_radio"]["storage_object_path"] == "objects/prop_radio.png"
    assert persistence.list_calls == [(project_id, list(ASSET_KINDS_FOR_GRAPH_OVERLAY))]
    assert persistence.upserted == [(project_dir, "asset_index_overlay")]
    assert persistence.synced == [(project_dir, "graph/narrative_graph.json", graph_path)]
    assert any(event == "asset_index_overlay_iteration_summary" and fields["changed"] for _, event, fields in events)


@pytest.mark.asyncio
async def test_overlay_hydrates_missing_graph_from_snapshot(tmp_path: Path) -> None:
    project_id = "project_1"
    project_dir = tmp_path / project_id
    persistence = FakeAssetPersistence(
        [
            {
                "logical_path": "frames/composed/f_001_gen.png",
                "storage_bucket": "media",
                "storage_object_path": "objects/f_001.png",
            }
        ],
        snapshot={"graph": {"frames": {"f_001": {}}}},
    )
    events: list[tuple[int, str, dict[str, Any]]] = []

    await overlay_asset_index_onto_local_graph(
        project_id,
        persistence,
        tmp_path,
        log_event=_log_recorder(events),
    )

    graph = json.loads((project_dir / "graph" / "narrative_graph.json").read_text(encoding="utf-8"))
    assert graph["frames"]["f_001"]["storage_object_path"] == "objects/f_001.png"
    assert persistence.fetch_graph_snapshot_calls == [project_id]
    assert any(event == "asset_index_overlay_graph_hydrated_from_snapshot" for _, event, _ in events)


@pytest.mark.asyncio
async def test_overlay_skips_noncanonical_entity_assets(tmp_path: Path) -> None:
    project_id = "project_1"
    project_dir = tmp_path / project_id
    graph_path = _write_graph(
        project_dir,
        {"cast": {"cast_ava": {"composite_path": "cast/composites/cast_ava_ref.png"}}},
    )
    persistence = FakeAssetPersistence(
        [
            {
                "logical_path": "cast/composites/cast_ava.png",
                "storage_bucket": "media",
                "storage_object_path": "objects/cast_ava_legacy.png",
            }
        ]
    )
    events: list[tuple[int, str, dict[str, Any]]] = []

    await overlay_asset_index_onto_local_graph(
        project_id,
        persistence,
        tmp_path,
        log_event=_log_recorder(events),
    )

    graph = json.loads(graph_path.read_text(encoding="utf-8"))
    assert "storage_object_path" not in graph["cast"]["cast_ava"]
    assert persistence.upserted == []
    assert any(event == "asset_index_overlay_iteration_summary" and not fields["changed"] for _, event, fields in events)
