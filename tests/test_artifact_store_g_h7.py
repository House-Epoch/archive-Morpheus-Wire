"""G-H7: cloud-first act_frame artifact store (Q-B).

Confirm:
- keys resolve without local spatial/ tree when cloud has bytes
- Phase 5 load succeeds with storage_key only (MapCog offline)
- upload stamps storage_key + bucket
"""

from __future__ import annotations

import json
from pathlib import Path

from pipeline.spatial.act_frame import (
    ActFramePayload,
    ActFrameRef,
    load_act_frame,
    load_act_frame_for_generation,
    write_act_frame,
)
from pipeline.spatial.artifact_store import (
    InMemoryCloudStore,
    is_spatial_logical_path,
    logical_act_frame_path,
    object_key_for_logical,
    phase5_resolves_without_local_spatial_tree,
    set_process_cloud_store,
    stamp_storage_keys_on_ref,
    storage_bucket,
    upload_act_artifacts,
)
from persistence.assets.core import guess_asset_kind


def test_logical_path_and_object_key() -> None:
    logical = logical_act_frame_path(
        scene_id="scene_01",
        beat_id="beat_01",
        frame_id="f_001",
    )
    assert logical.startswith("spatial/acts/")
    assert logical.endswith("act_frame.json")
    assert is_spatial_logical_path(logical)
    key = object_key_for_logical("proj_abc", logical)
    assert key == f"proj_abc/{logical}"


def test_guess_asset_kind_spatial() -> None:
    assert guess_asset_kind("spatial/acts/s/b/f/act_frame.json") == "spatial_artifact"
    assert guess_asset_kind("spatial/acts/s/b/f/pov.png") == "spatial_artifact"


def test_write_stamps_storage_keys(tmp_path: Path) -> None:
    # project dir name becomes project_id for key prefix
    project = tmp_path / "proj_h7"
    project.mkdir()
    ref = write_act_frame(
        project,
        ActFramePayload(
            frame_id="f_001",
            beat_id="beat_01",
            scene_id="scene_01",
            shot_description="cloud stamp",
            source="mapcog",
        ),
    )
    assert ref.storage_bucket == storage_bucket()
    assert ref.storage_key
    assert ref.storage_key.startswith("proj_h7/")
    assert "spatial/acts/" in ref.storage_key
    assert (project / ref.act_frame_path).is_file()


def test_upload_then_load_without_local_tree(tmp_path: Path) -> None:
    project = tmp_path / "proj_cloud"
    project.mkdir()
    store = InMemoryCloudStore()
    set_process_cloud_store(store)
    try:
        ref = write_act_frame(
            project,
            ActFramePayload(
                frame_id="f_010",
                beat_id="beat_a",
                scene_id="scene_a",
                shot_description="from cloud only",
                lighting="neon",
                camera_facing="north",
                source="mapcog",
                world_version="3",
            ),
            project_id="proj_cloud",
        )
        # also write a POV sibling so upload picks it up
        pov = project / Path(ref.act_frame_path).parent / "pov.png"
        pov.write_bytes(b"\x89PNG\r\n\x1a\n" + b"fake")
        ref.pov_path = str(pov.relative_to(project)).replace("\\", "/")

        summary = upload_act_artifacts(
            project,
            ref,
            project_id="proj_cloud",
            store=store,
            keep_local_cache=True,
        )
        assert summary["storageKey"]
        assert "spatial/acts/" in summary["logicalPath"]
        assert any(u.endswith("act_frame.json") for u in summary["uploaded"])
        assert any(u.endswith("pov.png") for u in summary["uploaded"])

        # Wipe local spatial tree — cloud must be enough (Q-B / G-H7)
        spatial = project / "spatial"
        for path in sorted(spatial.rglob("*"), reverse=True):
            if path.is_file():
                path.unlink()
            elif path.is_dir():
                path.rmdir()
        assert not (project / ref.act_frame_path).exists()

        cloud_ref = ActFrameRef.model_validate(summary["ref"])
        assert cloud_ref.storage_key
        loaded = load_act_frame(
            project,
            ref=cloud_ref,
            prefer_cloud=True,
            cloud_store=store,
            project_id="proj_cloud",
        )
        assert loaded is not None
        assert loaded.shot_description == "from cloud only"
        assert loaded.camera_facing == "north"

        gen = load_act_frame_for_generation(
            project,
            frame_id="f_010",
            scene_id="scene_a",
            beat_id="beat_a",
            ref=cloud_ref,
            project_id="proj_cloud",
            prefer_cloud=True,
            cloud_store=store,
        )
        assert gen["mode"] == "act_frame"
        assert gen["blocking"] is False
        assert gen["act_frame"] is not None
        assert "from cloud only" in gen["prompt_seed"]["shot_description"]
    finally:
        set_process_cloud_store(None)


def test_phase5_without_local_tree_policy() -> None:
    assert phase5_resolves_without_local_spatial_tree(
        has_storage_key=True,
        has_local_file=False,
        cloud_bytes_available=True,
    )
    # FCW-only still non-blocking even with no cloud
    assert phase5_resolves_without_local_spatial_tree(
        has_storage_key=False,
        has_local_file=False,
        cloud_bytes_available=False,
    )


def test_stamp_keys_idempotent() -> None:
    ref = ActFrameRef(
        scene_id="s1",
        beat_id="b1",
        frame_id="f1",
        act_frame_path="spatial/acts/s1/b1/f1/act_frame.json",
    )
    a = stamp_storage_keys_on_ref(ref, project_id="p1")
    b = stamp_storage_keys_on_ref(a, project_id="p1")
    assert a.storage_key == b.storage_key
    assert a.storage_key == object_key_for_logical(
        "p1", "spatial/acts/s1/b1/f1/act_frame.json"
    )


def test_cloud_payload_roundtrip_json(tmp_path: Path) -> None:
    store = InMemoryCloudStore()
    project = tmp_path / "p2"
    project.mkdir()
    payload = {
        "schema_version": 1,
        "frame_id": "fx",
        "shot_description": "json cloud",
        "source": "mapcog",
    }
    logical = logical_act_frame_path(scene_id="s", beat_id="b", frame_id="fx")
    key = object_key_for_logical("p2", logical)
    store.put(storage_bucket(), key, json.dumps(payload).encode("utf-8"))
    ref = ActFrameRef(
        scene_id="s",
        beat_id="b",
        frame_id="fx",
        act_frame_path=logical,
        storage_key=key,
        storage_bucket=storage_bucket(),
    )
    loaded = load_act_frame(
        project,
        ref=ref,
        prefer_cloud=True,
        cloud_store=store,
        project_id="p2",
    )
    assert loaded is not None
    assert loaded.shot_description == "json cloud"
