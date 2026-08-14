from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import pytest

from pipeline.graph.v5.models import (
    BeatNode,
    CastAgeNode,
    CastNode,
    EntityState,
    FrameNode,
    LocationNode,
    NarrativeGraphV5,
    ProjectNode,
    PropNode,
    SceneNode,
    SubLocationNode,
    VideoClipNode,
    stamp_content_hash,
)
from pipeline.ensemble.spend import build_spend_plan
from pipeline.storyatom.production_state import load_production_state
from pipeline.storyatom.production_state import empty_state, save_production_state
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


def _write_graph_v5(project_dir: Path, graph: NarrativeGraphV5) -> Path:
    graph_path = project_dir / "graph" / "narrative_graph.v5.json"
    graph_path.parent.mkdir(parents=True)
    graph_path.write_text(
        stamp_content_hash(graph).model_dump_json(indent=2) + "\n",
        encoding="utf-8",
    )
    return graph_path


def _write_story_atom(project_dir: Path, nodes: list[dict[str, Any]]) -> None:
    graph_dir = project_dir / "story_atom" / "sw_test" / "graph"
    graph_dir.mkdir(parents=True, exist_ok=True)
    (graph_dir / "project_graph.json").write_text(
        json.dumps({"schema": "storyatom.graph/v1.5", "nodes": nodes}),
        encoding="utf-8",
    )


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
async def test_story_atom_overlay_adopts_legacy_media_without_wiping_other_rows(
    tmp_path: Path,
) -> None:
    project_id = "project_sa"
    project_dir = tmp_path / project_id
    _write_story_atom(
        project_dir,
        [
            {"cid": "frame_scene_0001_0001", "fields": {"composition": "shore"}},
            {
                "cid": "image_frame_scene_0001_0001",
                "fields": {"of": "frame_scene_0001_0001", "prompt": "shore at dawn"},
            },
            {
                "cid": "video_frame_scene_0001_0001",
                "fields": {"of": "frame_scene_0001_0001", "prompt": "slow push"},
            },
        ],
    )
    image = project_dir / "frames/composed/frame_beat_01_frame_scene_0001_0001_gen.png"
    clip = project_dir / "video/clips/frame_beat_01_frame_scene_0001_0001.mp4"
    image.parent.mkdir(parents=True, exist_ok=True)
    clip.parent.mkdir(parents=True, exist_ok=True)
    image.write_bytes(b"image")
    clip.write_bytes(b"video")
    state = empty_state()
    state["artifacts"]["cast_keeper"] = {
        "kind": "cast",
        "image_artifact_id": "cast/composites/cast_keeper_ref.png",
    }
    save_production_state(project_dir, state)
    persistence = FakeAssetPersistence([])

    await overlay_asset_index_onto_local_graph(project_id, persistence, tmp_path)

    production = load_production_state(project_dir)
    assert "cast_keeper" in production["artifacts"]
    assert production["artifacts"]["frame_scene_0001_0001"]["image_artifact_id"].endswith(
        "frame_beat_01_frame_scene_0001_0001_gen.png"
    )
    assert production["artifacts"]["video_frame_scene_0001_0001"]["video_artifact_id"].endswith(
        "frame_beat_01_frame_scene_0001_0001.mp4"
    )
    assert production["meta"]["legacy_media_adoption_v1"] == {
        "pictures": 1,
        "clips": 1,
    }


@pytest.mark.asyncio
async def test_story_atom_overlay_does_not_open_graph_without_legacy_media(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_id = "project_sa_native"
    project_dir = tmp_path / project_id
    _write_story_atom(
        project_dir,
        [{"cid": "frame_scene_0001_0001", "fields": {"composition": "shore"}}],
    )
    persistence = FakeAssetPersistence([])

    def fail_open(_project_dir: Path) -> None:
        raise AssertionError("native refresh must not parse the graph for legacy adoption")

    monkeypatch.setattr("pipeline.storyatom.graph_handle.open_story_atom_graph", fail_open)

    await overlay_asset_index_onto_local_graph(project_id, persistence, tmp_path)


@pytest.mark.asyncio
async def test_story_atom_overlay_maps_storage_only_legacy_names_to_native_cids(
    tmp_path: Path,
) -> None:
    """A web pod must surface paid media without hydrating the large files."""
    project_id = "project_sa_storage"
    project_dir = tmp_path / project_id
    native_cid = "frame_scene_0001_0001"
    _write_story_atom(
        project_dir,
        [
            {"cid": native_cid, "fields": {"composition": "shore"}},
            {"cid": f"image_{native_cid}", "fields": {"of": native_cid, "prompt": "shore"}},
            {"cid": f"video_{native_cid}", "fields": {"of": native_cid, "prompt": "push"}},
        ],
    )
    translated = "frame_beat_scene_0001_01_frame_scene_0001_0001"
    rows = [
        {
            "asset_kind": "frame_image",
            "logical_path": f"frames/composed/{translated}_gen.png",
            "storage_bucket": "project-assets",
            "storage_object_path": f"{project_id}/frames/composed/{translated}_gen.png",
        },
        # The DB's collation can return working files before the final clip.
        # Neither may become the timeline artifact.
        {
            "asset_kind": "video_clip",
            "logical_path": f"video/clips/{translated}_extended_continuation_only.mp4",
            "storage_bucket": "project-assets",
            "storage_object_path": f"{project_id}/video/clips/{translated}_extended_continuation_only.mp4",
        },
        {
            "asset_kind": "video_clip",
            "logical_path": f"video/clips/{translated}_extended.concat.txt",
            "storage_bucket": "project-assets",
            "storage_object_path": f"{project_id}/video/clips/{translated}_extended.concat.txt",
        },
        {
            "asset_kind": "video_clip",
            "logical_path": f"video/clips/{translated}.mp4",
            "storage_bucket": "project-assets",
            "storage_object_path": f"{project_id}/video/clips/{translated}.mp4",
        },
    ]

    await overlay_asset_index_onto_local_graph(
        project_id,
        FakeAssetPersistence(rows),
        tmp_path,
    )

    production = load_production_state(project_dir)
    assert production["artifacts"][native_cid]["image_artifact_id"] == rows[0]["logical_path"]
    assert production["artifacts"][native_cid]["storage_object_path"] == rows[0]["storage_object_path"]
    assert production["artifacts"][f"video_{native_cid}"]["video_artifact_id"] == rows[3]["logical_path"]
    assert production["artifacts"][f"video_{native_cid}"]["storage_object_path"] == rows[3]["storage_object_path"]
    assert translated not in production["artifacts"]
    assert f"video_{translated}" not in production["artifacts"]


@pytest.mark.asyncio
async def test_story_atom_overlay_loads_authored_graph_once_for_all_asset_rows(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_id = "project_sa_single_graph_read"
    project_dir = tmp_path / project_id
    native_cids = ["frame_scene_0001_0001", "frame_scene_0001_0002"]
    _write_story_atom(
        project_dir,
        [
            {"cid": cid, "fields": {"composition": f"shot {index}"}}
            for index, cid in enumerate(native_cids, start=1)
        ],
    )
    rows = [
        {
            "asset_kind": "frame_image",
            "logical_path": f"frames/composed/frame_beat_01_{cid}_gen.png",
            "storage_bucket": "project-assets",
            "storage_object_path": f"{project_id}/frames/composed/{cid}.png",
        }
        for cid in native_cids
    ]
    from pipeline.storyatom import v15_graph

    original_load = v15_graph.load_project_graph
    graph_reads = 0

    def counted_load(sandbox: Path | None) -> dict[str, Any] | None:
        nonlocal graph_reads
        graph_reads += 1
        return original_load(sandbox)

    monkeypatch.setattr(v15_graph, "load_project_graph", counted_load)

    await overlay_asset_index_onto_local_graph(
        project_id,
        FakeAssetPersistence(rows),
        tmp_path,
    )

    assert graph_reads == 1
    production = load_production_state(project_dir)
    assert set(native_cids) <= set(production["artifacts"])


@pytest.mark.asyncio
async def test_story_atom_overlay_recovers_comic_pages_for_pending_spend(
    tmp_path: Path,
) -> None:
    """A cold replica prices only comic pages absent from durable Storage."""
    project_id = "project_sa_comic"
    project_dir = tmp_path / project_id
    _write_story_atom(
        project_dir,
        [
            {"cid": "page_0001", "fields": {"number": 1}},
            {"cid": "page_0002", "fields": {"number": 2}},
        ],
    )
    config = project_dir / "source_files" / "onboarding_config.json"
    config.parent.mkdir(parents=True)
    config.write_text(json.dumps({"projectScope": "comic"}), encoding="utf-8")
    save_production_state(project_dir, empty_state())
    durable_page = {
        "asset_kind": "comic_page",
        "logical_path": "comic/pages/page_0001.png",
        "storage_bucket": "project-assets",
        "storage_object_path": f"owner/{project_id}/comic/pages/page_0001.png",
    }
    persistence = FakeAssetPersistence([durable_page])

    await overlay_asset_index_onto_local_graph(project_id, persistence, tmp_path)

    production = load_production_state(project_dir)
    page = production["artifacts"]["page_0001"]
    assert page["kind"] == "comic_page"
    assert page["image_artifact_id"] == durable_page["logical_path"]
    assert page["storage_bucket"] == "project-assets"
    assert page["storage_object_path"] == durable_page["storage_object_path"]
    plan = build_spend_plan(None, "pages", project_dir=project_dir)
    assert plan.expected_items == ("page:page_0002",)
    assert persistence.list_calls == [
        (project_id, list(ASSET_KINDS_FOR_GRAPH_OVERLAY))
    ]


@pytest.mark.asyncio
async def test_story_atom_overlay_recovers_typed_comic_page_when_graph_is_unreadable(
    tmp_path: Path,
) -> None:
    """A durable canonical comic row does not depend on graph decode."""
    project_id = "project_sa_comic_cold"
    project_dir = tmp_path / project_id
    graph_path = project_dir / "story_atom" / "sw_test" / "graph" / "project_graph.json"
    graph_path.parent.mkdir(parents=True)
    graph_path.write_text("not-json", encoding="utf-8")
    save_production_state(project_dir, empty_state())
    durable_page = {
        "asset_kind": "comic_page",
        "logical_path": "comic/pages/page_001.png",
        "storage_bucket": "project-assets",
        "storage_object_path": f"{project_id}/comic/pages/page_001.png",
    }

    await overlay_asset_index_onto_local_graph(
        project_id,
        FakeAssetPersistence([durable_page]),
        tmp_path,
    )

    page = load_production_state(project_dir)["artifacts"]["page_001"]
    assert page["kind"] == "comic_page"
    assert page["image_artifact_id"] == durable_page["logical_path"]
    assert page["storage_object_path"] == durable_page["storage_object_path"]


@pytest.mark.asyncio
async def test_story_atom_overlay_recovers_native_age_and_prop_reference_cids(
    tmp_path: Path,
) -> None:
    """A cold replica rebuilds every native reference class from Storage."""
    project_id = "project_sa_references"
    project_dir = tmp_path / project_id
    _write_story_atom(
        project_dir,
        [
            {"cid": "cast_ada", "fields": {"name": "Ada"}},
            {
                "cid": "age_ada_adult",
                "fields": {
                    "name": "Adult",
                    "edges": [{"type": "belongs_to", "to": "cast_ada"}],
                },
            },
            {
                "cid": "prop_key",
                "fields": {"name": "Key", "modes": ["mode_key_closed"]},
            },
            {
                "cid": "mode_key_closed",
                "fields": {
                    "name": "Closed",
                    "edges": [{"type": "belongs_to", "to": "prop_key"}],
                },
            },
        ],
    )
    rows = [
        {
            "asset_kind": "cast_asset",
            "logical_path": "cast/variants/cast_ada_age_ada_adult_ref.png",
            "storage_bucket": "project-assets",
            "storage_object_path": (
                f"{project_id}/cast/variants/cast_ada_age_ada_adult_ref.png"
            ),
        },
        {
            "asset_kind": "prop_asset",
            "logical_path": "props/grids/prop_key.png",
            "storage_bucket": "project-assets",
            "storage_object_path": f"{project_id}/props/grids/prop_key.png",
        },
    ]

    await overlay_asset_index_onto_local_graph(
        project_id,
        FakeAssetPersistence(rows),
        tmp_path,
    )

    production = load_production_state(project_dir)
    assert production["artifacts"]["age_ada_adult"]["image_artifact_id"] == (
        rows[0]["logical_path"]
    )
    assert production["artifacts"]["prop_key"]["image_artifact_id"] == (
        rows[1]["logical_path"]
    )
    assert set(production["artifacts"]) == {"age_ada_adult", "prop_key"}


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
    production_path = project_dir / "graph" / "production_state.json"
    production = load_production_state(project_dir)
    assert production["artifacts"]["f_001"]["storage_object_path"] == "objects/f_001.png"
    assert production["artifacts"]["video_f_001"]["video_artifact_id"] == (
        "video/clips/f_001.mp4"
    )
    assert persistence.synced == [
        (project_dir, "graph/production_state.json", production_path),
        (project_dir, "graph/narrative_graph.json", graph_path),
    ]
    assert any(event == "asset_index_overlay_iteration_summary" and fields["changed"] for _, event, fields in events)


@pytest.mark.asyncio
async def test_overlay_asset_index_restores_direct_graph_v5_artifact_stamps(
    tmp_path: Path,
) -> None:
    project_id = "project_v5"
    project_dir = tmp_path / project_id
    graph_path = _write_graph_v5(
        project_dir,
        NarrativeGraphV5(
            project=ProjectNode(
                project_id=project_id,
                pipeline_engine="ensemble_v0_2_1",
            ),
            cast=[
                CastNode(
                    cast_id="cast_ava",
                    age_ids=["age_ava_adult"],
                    states=[
                        EntityState(
                            state_id="state_ready",
                            age_id="adult",
                        )
                    ],
                )
            ],
            ages=[
                CastAgeNode(
                    age_id="age_ava_adult",
                    cast_id="cast_ava",
                    source_age_id="adult",
                    states=[EntityState(state_id="state_ready")],
                )
            ],
            locations=[LocationNode(location_id="loc_roof")],
            sublocations=[
                SubLocationNode(
                    location_id="subloc_control_room",
                    parent_location_id="loc_roof",
                )
            ],
            props=[
                PropNode(
                    prop_id="prop_radio",
                    states=[
                        EntityState(state_id="state_idle"),
                        EntityState(state_id="state_on"),
                    ],
                )
            ],
            scenes=[SceneNode(scene_id="scene_1", ordinal=1)],
            beats=[BeatNode(beat_id="beat_1", scene_id="scene_1", ordinal=1)],
            frames=[
                FrameNode(
                    frame_id="f_001",
                    beat_id="beat_1",
                    scene_id="scene_1",
                )
            ],
            video_clips=[
                VideoClipNode(
                    clip_id="clip_beat_1",
                    beat_id="beat_1",
                    hero_frame_id="f_001",
                )
            ],
        ),
    )
    logical_paths = [
        ("cast_asset", "cast/composites/cast_ava_ref.png"),
        ("cast_asset", "cast/composites/cast_ava_adult_ref.png"),
        ("cast_asset", "cast/variants/cast_ava_adult_state_ready.png"),
        ("location_asset", "locations/primary/loc_roof.png"),
        ("location_asset", "locations/subloc_control_room_grid.png"),
        ("prop_asset", "props/generated/prop_radio.png"),
        ("prop_asset", "props/variants/prop_radio_state_on.png"),
        ("frame_image", "frames/composed/f_001_gen.png"),
        ("video_clip", "video/clips/f_001.mp4"),
    ]
    persistence = FakeAssetPersistence(
        [
            {
                "asset_kind": asset_kind,
                "logical_path": logical_path,
                "storage_bucket": "media",
                "storage_object_path": f"objects/{Path(logical_path).name}",
            }
            for asset_kind, logical_path in logical_paths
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
    assert graph["cast"][0]["states"][0]["reference_artifact_ids"] == [
        "cast/composites/cast_ava_ref.png",
        "cast/variants/cast_ava_adult_state_ready.png",
    ]
    assert graph["ages"][0]["reference_artifact_ids"] == [
        "cast/composites/cast_ava_adult_ref.png"
    ]
    assert graph["ages"][0]["states"][0]["reference_artifact_ids"] == [
        "cast/variants/cast_ava_adult_state_ready.png"
    ]
    assert graph["locations"][0]["uploaded_base_identity"] == (
        "locations/primary/loc_roof.png"
    )
    assert graph["sublocations"][0]["spatial"]["grid_artifact_ids"] == [
        "locations/subloc_control_room_grid.png"
    ]
    assert graph["props"][0]["states"][0]["reference_artifact_ids"] == [
        "props/generated/prop_radio.png"
    ]
    assert graph["props"][0]["states"][1]["reference_artifact_ids"] == [
        "props/variants/prop_radio_state_on.png"
    ]
    assert graph["frames"][0]["image_artifact_id"] == (
        "frames/composed/f_001_gen.png"
    )
    assert graph["video_clips"][0]["video_artifact_id"] == "video/clips/f_001.mp4"
    assert graph["video_clips"][0]["status"] == "complete"
    assert graph["beats"][0]["clip"]["asset_ref"] == "video/clips/f_001.mp4"
    assert graph["beats"][0]["clip"]["status"] == "complete"
    assert graph["beats"][0]["timeline_slot"]["clip_id"] == "clip_beat_1"
    assert stamp_content_hash(
        NarrativeGraphV5.model_validate(graph)
    ).content_hash == graph["content_hash"]
    assert persistence.upserted == [(project_dir, "asset_index_overlay")]
    production_path = project_dir / "graph" / "production_state.json"
    production = load_production_state(project_dir)
    assert production["artifacts"]["cast_ava"]["storage_object_path"].endswith(
        "cast_ava_ref.png"
    )
    assert production["artifacts"]["adult"]["storage_object_path"].endswith(
        "cast_ava_adult_ref.png"
    )
    assert production["artifacts"]["state_ready"]["storage_object_path"].endswith(
        "cast_ava_adult_state_ready.png"
    )
    assert production["artifacts"]["f_001"]["storage_object_path"].endswith(
        "f_001_gen.png"
    )
    assert production["artifacts"]["video_f_001"]["video_artifact_id"] == (
        "video/clips/f_001.mp4"
    )
    assert persistence.synced == [
        (project_dir, "graph/production_state.json", production_path),
        (project_dir, "graph/narrative_graph.v5.json", graph_path)
    ]
    assert any(
        event == "asset_index_overlay_iteration_summary" and fields["changed"]
        for _, event, fields in events
    )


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
