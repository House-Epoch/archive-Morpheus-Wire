from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from media.paths import entity_upload_media_path
from web.routes.entities import EntityRouteDependencies, create_entity_router


def _client_for(
    project_dir: Path,
    *,
    entities: dict[str, dict[str, Any]] | None = None,
    created: list[tuple[str, dict[str, Any], str]] | None = None,
    patched: list[tuple[str, str, dict[str, Any], str]] | None = None,
    deleted: list[tuple[str, str, str]] | None = None,
    saved_uploads: list[tuple[str, str, bytes]] | None = None,
    saved_state_uploads: list[tuple[str, bytes]] | None = None,
    state_attached: list[dict[str, Any]] | None = None,
    state_targets: dict[tuple[str, str, str], tuple[str, str]] | None = None,
    attached: list[dict[str, Any]] | None = None,
    synced_assets: list[str] | None = None,
    deleted_assets: list[list[str]] | None = None,
    cancelled: list[tuple[str, str, bool]] | None = None,
    events: list[tuple[str, dict[str, Any]]] | None = None,
    side_effects: list[tuple[str, str | None]] | None = None,
    queue_enabled: bool = True,
    active_jobs: list[dict[str, Any]] | None = None,
    ui_jobs: dict[str, dict[str, Any]] | None = None,
) -> TestClient:
    entity_map = entities or {
        "cast_nova": {"id": "cast_nova", "type": "cast", "name": "Nova"},
        "loc_platform": {"id": "loc_platform", "type": "location", "name": "Platform"},
        "prop_key": {"id": "prop_key", "type": "prop", "name": "Key"},
    }

    def workspace_snapshot(project_id: str) -> dict[str, Any]:
        return {"projectId": project_id, "entities": list(entity_map.values())}

    def project_entity_by_id(_project_id: str, entity_id: str) -> dict[str, Any]:
        return dict(entity_map[entity_id])

    def create_graph_node(
        _project_dir: Path,
        node_type: str,
        payload: dict[str, Any],
        *,
        modified_by: str,
    ) -> dict[str, Any]:
        if created is not None:
            created.append((node_type, payload, modified_by))
        return {"cast_id": "cast_created"}

    def patch_graph_node(
        _project_dir: Path,
        node_type: str,
        entity_id: str,
        updates: dict[str, Any],
        *,
        modified_by: str,
    ) -> None:
        if patched is not None:
            patched.append((node_type, entity_id, updates, modified_by))

    def delete_graph_node(
        _project_dir: Path,
        node_type: str,
        entity_id: str,
        *,
        modified_by: str,
    ) -> None:
        if deleted is not None:
            deleted.append((node_type, entity_id, modified_by))

    def save_entity_upload_as_png(
        _project_dir: Path,
        entity_id: str,
        entity_type: str,
        raw_bytes: bytes,
        **_kwargs: Any,
    ) -> tuple[Path, list[str]]:
        if saved_uploads is not None:
            saved_uploads.append((entity_id, entity_type, raw_bytes))
        target = project_dir / "media" / f"{entity_id}.png"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw_bytes)
        return target, ["media/stale.jpeg"]

    def attach_entity_image(
        _project_dir: Path,
        entity_type: str,
        entity_id: str,
        target: Path,
        **kwargs: Any,
    ) -> None:
        if attached is not None:
            attached.append(
                {
                    "entity_type": entity_type,
                    "entity_id": entity_id,
                    "target": target.relative_to(project_dir).as_posix(),
                    **kwargs,
                }
            )

    def resolve_entity_state_upload(
        _project_dir: Path,
        entity_type: str,
        entity_id: str,
        state_tag: str,
    ) -> tuple[str, str] | None:
        return (state_targets or {}).get((entity_type, entity_id, state_tag))

    def save_entity_state_upload_as_png(
        _project_dir: Path,
        rel_path: str,
        raw_bytes: bytes,
    ) -> Path:
        if saved_state_uploads is not None:
            saved_state_uploads.append((rel_path, raw_bytes))
        target = project_dir / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw_bytes)
        return target

    def attach_entity_state_image(
        _project_dir: Path,
        entity_type: str,
        entity_id: str,
        state_tag: str,
        target: Path,
        **kwargs: Any,
    ) -> None:
        if state_attached is not None:
            state_attached.append(
                {
                    "entity_type": entity_type,
                    "entity_id": entity_id,
                    "state_tag": state_tag,
                    "target": target.relative_to(project_dir).as_posix(),
                    **kwargs,
                }
            )

    async def sync_project_asset(_project_dir: Path, rel_path: str | Path) -> dict[str, Any]:
        if synced_assets is not None:
            synced_assets.append(Path(rel_path).as_posix())
        return {"storage_object_path": "objects/ref.png", "storage_bucket": "bucket-a"}

    async def delete_stale_project_assets(_project_dir: Path, rel_paths: list[str]) -> None:
        if deleted_assets is not None:
            deleted_assets.append(list(rel_paths))

    async def cancel_queue_job(job: dict[str, Any], **kwargs: Any) -> None:
        if cancelled is not None:
            cancelled.append(
                (
                    str(job.get("job_key") or ""),
                    str(kwargs.get("reason") or ""),
                    bool(kwargs.get("invalidate")),
                )
            )

    async def cancel_ui_pipeline_job(job: dict[str, Any], **kwargs: Any) -> None:
        if cancelled is not None:
            cancelled.append(
                (
                    str(job.get("id") or ""),
                    str(kwargs.get("reason") or ""),
                    bool(kwargs.get("invalidate")),
                )
            )

    async def get_active_jobs(_project_id: str) -> list[dict[str, Any]] | None:
        return active_jobs

    async def sync_context_review() -> None:
        if side_effects is not None:
            side_effects.append(("context", None))

    async def sync_story_atom_graph_edit(_project_dir: Path) -> None:
        if side_effects is not None:
            side_effects.append(("graph", None))

    async def ensure_pipeline_catchup(project_id: str) -> None:
        if side_effects is not None:
            side_effects.append(("catchup", project_id))

    def log_event(_logger: Any, _level: int, event_name: str, **fields: Any) -> None:
        if events is not None:
            events.append((event_name, fields))

    app = FastAPI()
    app.include_router(
        create_entity_router(
            EntityRouteDependencies(
                assert_project=lambda _project_id: project_dir,
                workspace_snapshot=workspace_snapshot,
                project_entity_by_id=project_entity_by_id,
                create_graph_node=create_graph_node,
                patch_graph_node=patch_graph_node,
                delete_graph_node=delete_graph_node,
                save_entity_upload_as_png=save_entity_upload_as_png,
                save_entity_state_upload_as_png=save_entity_state_upload_as_png,
                resolve_entity_state_upload=resolve_entity_state_upload,
                attach_entity_image=attach_entity_image,
                attach_entity_state_image=attach_entity_state_image,
                sync_project_asset_if_needed=sync_project_asset,
                sync_story_atom_graph_edit=sync_story_atom_graph_edit,
                delete_stale_project_assets_if_needed=delete_stale_project_assets,
                queue_execution_enabled=lambda: queue_enabled,
                active_queue_jobs=get_active_jobs,
                cancel_queue_job=cancel_queue_job,
                ui_pipeline_jobs=ui_jobs or {},
                cancel_ui_pipeline_job=cancel_ui_pipeline_job,
                sync_context_review_if_needed=sync_context_review,
                ensure_pipeline_catchup=ensure_pipeline_catchup,
                project_file_url=lambda rel_path: f"/api/project/file/{Path(rel_path).as_posix()}",
                log=lambda *args, **kwargs: None,
                log_exception=lambda *args, **kwargs: None,
                log_event=log_event,
            )
        )
    )
    return TestClient(app)


def test_entities_read_and_create_delegate_to_graph_and_return_created_entity(tmp_path: Path) -> None:
    created: list[tuple[str, dict[str, Any], str]] = []
    side_effects: list[tuple[str, str | None]] = []
    client = _client_for(
        tmp_path / "project-a",
        entities={"cast_created": {"id": "cast_created", "type": "cast", "name": "Created"}},
        created=created,
        side_effects=side_effects,
    )

    get_response = client.get("/api/projects/project-a/entities")
    post_response = client.post(
        "/api/projects/project-a/entities",
        json={
            "type": "cast",
            "name": "Created",
            "description": "Lead",
            "metadata": {"story_summary": "A lead"},
        },
    )

    assert get_response.status_code == 200
    assert get_response.json() == [{"id": "cast_created", "type": "cast", "name": "Created"}]
    assert post_response.status_code == 200
    assert post_response.json() == {"id": "cast_created", "type": "cast", "name": "Created"}
    assert created == [
        (
            "cast",
            {"name": "Created", "description": "Lead", "metadata": {"story_summary": "A lead"}},
            "ui_create",
        )
    ]
    assert side_effects == [
        ("graph", None),
        ("context", None),
        ("catchup", "project-a"),
    ]


def test_entity_update_maps_cast_metadata_to_patch_fields(tmp_path: Path) -> None:
    patched: list[tuple[str, str, dict[str, Any], str]] = []

    response = _client_for(tmp_path / "project-a", patched=patched).put(
        "/api/projects/project-a/entities/cast_nova",
        json={
            "name": "Nova Prime",
            "description": "Focused",
            "metadata": {
                "identity": {"eyes": "bright", "hair": "black"},
                "story_summary": "Hears the signal",
            },
        },
    )

    assert response.status_code == 200
    assert patched == [
        (
            "cast",
            "cast_nova",
            {
                "name": "Nova Prime",
                "display_name": "Nova Prime",
                "source_name": "Nova Prime",
                "personality": "Focused",
                "identity": {"eyes": "bright", "hair": "black"},
                "story_summary": "Hears the signal",
            },
            "ui_entity_update",
        )
    ]


def test_entity_delete_delegates_and_returns_ok(tmp_path: Path) -> None:
    deleted: list[tuple[str, str, str]] = []

    response = _client_for(tmp_path / "project-a", deleted=deleted).delete(
        "/api/projects/project-a/entities/prop_key"
    )

    assert response.status_code == 200
    assert response.json() == {"ok": True}
    assert deleted == [("prop", "prop_key", "ui_delete")]


def test_entity_upload_tags_syncs_attaches_and_cancels_downstream_queue_jobs(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    tagged: list[tuple[str, str, bool]] = []
    monkeypatch.setitem(
        sys.modules,
        "media.image_tagger",
        SimpleNamespace(
            tag_image=lambda target, label, _project_dir, *, force: tagged.append(
                (Path(target).name, label, force)
            )
        ),
    )
    saved_uploads: list[tuple[str, str, bytes]] = []
    attached: list[dict[str, Any]] = []
    synced_assets: list[str] = []
    deleted_assets: list[list[str]] = []
    cancelled: list[tuple[str, str, bool]] = []
    events: list[tuple[str, dict[str, Any]]] = []
    side_effects: list[tuple[str, str | None]] = []

    response = _client_for(
        tmp_path / "project-a",
        saved_uploads=saved_uploads,
        attached=attached,
        synced_assets=synced_assets,
        deleted_assets=deleted_assets,
        cancelled=cancelled,
        events=events,
        side_effects=side_effects,
        active_jobs=[
            {"job_key": "old-reference", "target_phase": 4, "status": "running"},
            {"job_key": "frame-job", "target_phase": 5, "status": "queued"},
            {"job_key": "done-job", "target_phase": 6, "status": "complete"},
        ],
    ).post(
        "/api/projects/project-a/entities/cast_nova/upload",
        data={"label": "Uploaded Nova"},
        files={"image": ("nova.jpg", b"image-bytes", "image/jpeg")},
    )

    assert response.status_code == 200
    assert response.json() == {
        "imageUrl": "/api/project/file/media/cast_nova.png",
        "cancelledJobs": ["old-reference", "frame-job"],
    }
    assert saved_uploads == [("cast_nova", "cast", b"image-bytes")]
    assert tagged == [("cast_nova.png", "Uploaded Nova", True)]
    assert synced_assets == ["media/cast_nova.png"]
    assert deleted_assets == [["media/stale.jpeg"]]
    assert attached == [
        {
            "entity_type": "cast",
            "entity_id": "cast_nova",
            "target": "media/cast_nova.png",
            "modified_by": "ui_upload",
        },
        {
            "entity_type": "cast",
            "entity_id": "cast_nova",
            "target": "media/cast_nova.png",
            "modified_by": "ui_upload",
            "storage_object_path": "objects/ref.png",
            "storage_bucket": "bucket-a",
        },
    ]
    assert cancelled == [
        (
            "old-reference",
            "Reference image uploaded; downstream generation will restart with the latest source.",
            False,
        ),
        (
            "frame-job",
            "Reference image uploaded; downstream generation will restart with the latest source.",
            False,
        ),
    ]
    assert events == [
        (
            "reference_upload_cancelled_downstream_jobs",
            {
                "project_id": "project-a",
                "entity_type": "cast",
                "entity_id": "cast_nova",
                "job_keys": ["old-reference", "frame-job"],
            },
        )
    ]
    assert side_effects == [("context", None), ("catchup", "project-a")]


def test_entity_state_upload_targets_variant_path_and_state_attach(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    tagged: list[tuple[str, str, bool]] = []
    monkeypatch.setitem(
        sys.modules,
        "media.image_tagger",
        SimpleNamespace(
            tag_image=lambda target, label, _project_dir, *, force: tagged.append(
                (Path(target).name, label, force)
            )
        ),
    )
    saved_state_uploads: list[tuple[str, bytes]] = []
    state_attached: list[dict[str, Any]] = []
    attached: list[dict[str, Any]] = []
    synced_assets: list[str] = []

    response = _client_for(
        tmp_path / "project-a",
        saved_state_uploads=saved_state_uploads,
        state_attached=state_attached,
        attached=attached,
        synced_assets=synced_assets,
        state_targets={
            ("cast", "cast_nova", "age_old:on_duty"): (
                "cast/variants/cast_nova_age_old_on_duty.png",
                "Nova — On Duty",
            )
        },
    ).post(
        "/api/projects/project-a/entities/cast_nova/upload",
        data={"state_tag": "age_old:on_duty"},
        files={"image": ("nova.jpg", b"state-bytes", "image/jpeg")},
    )

    assert response.status_code == 200
    assert response.json() == {
        "imageUrl": "/api/project/file/cast/variants/cast_nova_age_old_on_duty.png",
        "cancelledJobs": [],
    }
    assert saved_state_uploads == [("cast/variants/cast_nova_age_old_on_duty.png", b"state-bytes")]
    assert state_attached == [
        {
            "entity_type": "cast",
            "entity_id": "cast_nova",
            "state_tag": "age_old:on_duty",
            "target": "cast/variants/cast_nova_age_old_on_duty.png",
            "modified_by": "ui_upload",
        }
    ]
    # Base attach must not run for a per-state upload.
    assert attached == []
    assert tagged == [("cast_nova_age_old_on_duty.png", "Nova — On Duty", True)]
    assert synced_assets == ["cast/variants/cast_nova_age_old_on_duty.png"]


def test_entity_state_upload_unknown_state_is_404(tmp_path: Path) -> None:
    response = _client_for(tmp_path / "project-a").post(
        "/api/projects/project-a/entities/cast_nova/upload",
        data={"state_tag": "age_old:missing"},
        files={"image": ("nova.jpg", b"state-bytes", "image/jpeg")},
    )
    assert response.status_code == 404


def test_cast_variant_row_upload_routes_to_parent_state(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    monkeypatch.setitem(
        sys.modules,
        "media.image_tagger",
        SimpleNamespace(tag_image=lambda *args, **kwargs: None),
    )
    state_attached: list[dict[str, Any]] = []
    response = _client_for(
        tmp_path / "project-a",
        entities={
            "cast_nova": {"id": "cast_nova", "type": "cast", "name": "Nova"},
            "cast_nova:on_duty": {
                "id": "cast_nova:on_duty",
                "type": "cast_variant",
                "name": "Nova (On Duty)",
                "parentId": "cast_nova",
                "tag": "on_duty",
            },
        },
        state_attached=state_attached,
        state_targets={
            ("cast", "cast_nova", "on_duty"): (
                "cast/variants/cast_nova_on_duty.png",
                "Nova — On Duty",
            )
        },
    ).post(
        "/api/projects/project-a/entities/cast_nova:on_duty/upload",
        files={"image": ("nova.jpg", b"variant-bytes", "image/jpeg")},
    )

    assert response.status_code == 200
    assert state_attached == [
        {
            "entity_type": "cast",
            "entity_id": "cast_nova",
            "state_tag": "on_duty",
            "target": "cast/variants/cast_nova_on_duty.png",
            "modified_by": "ui_upload",
        }
    ]


# ── apply one upload across an age branch ────────────────────────────
#
# An operator uploading one photograph usually means it for more than one
# card: the same actor is the same person in every wardrobe state of an age
# branch. Uploading once per state meant re-picking the same file for each,
# and any state they stopped short of rendered a generated interpretation of
# someone whose photograph was already on file.


def _branch_state_targets() -> dict[tuple[str, str, str], tuple[str, str]]:
    return {
        ("cast", "cast_nova", f"age_old:{state}"): (
            f"cast/variants/cast_nova_age_old_{state}.png",
            f"Nova — {state.title()}",
        )
        for state in ("on_duty", "storm", "ruined")
    }


def _tag_recorder(monkeypatch: Any) -> list[tuple[str, str, bool]]:
    tagged: list[tuple[str, str, bool]] = []
    monkeypatch.setitem(
        sys.modules,
        "media.image_tagger",
        SimpleNamespace(
            tag_image=lambda target, label, _project_dir, *, force: tagged.append(
                (Path(target).name, label, force)
            )
        ),
    )
    return tagged


def test_upload_applies_to_every_ticked_state_in_the_branch(
    tmp_path: Path, monkeypatch: Any
) -> None:
    _tag_recorder(monkeypatch)
    saved_state_uploads: list[tuple[str, bytes]] = []
    state_attached: list[dict[str, Any]] = []
    synced_assets: list[str] = []

    response = _client_for(
        tmp_path / "project-a",
        saved_state_uploads=saved_state_uploads,
        state_attached=state_attached,
        synced_assets=synced_assets,
        state_targets=_branch_state_targets(),
    ).post(
        "/api/projects/project-a/entities/cast_nova/upload",
        data={
            "state_tag": "age_old:on_duty",
            "apply_state_tags": json.dumps(["age_old:storm", "age_old:ruined"]),
        },
        files={"image": ("nova.jpg", b"state-bytes", "image/jpeg")},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["appliedStateCount"] == 2
    assert [item["stateTag"] for item in body["appliedStates"]] == [
        "age_old:storm",
        "age_old:ruined",
    ]
    assert all(item["applied"] for item in body["appliedStates"])
    assert "failedStates" not in body

    # The same bytes land on each state's canonical variant path, so the
    # renderer's exists/stamped skip guards honour every one of them.
    assert saved_state_uploads == [
        ("cast/variants/cast_nova_age_old_on_duty.png", b"state-bytes"),
        ("cast/variants/cast_nova_age_old_storm.png", b"state-bytes"),
        ("cast/variants/cast_nova_age_old_ruined.png", b"state-bytes"),
    ]
    assert [item["state_tag"] for item in state_attached] == [
        "age_old:on_duty",
        "age_old:storm",
        "age_old:ruined",
    ]
    assert synced_assets == [
        "cast/variants/cast_nova_age_old_on_duty.png",
        "cast/variants/cast_nova_age_old_storm.png",
        "cast/variants/cast_nova_age_old_ruined.png",
    ]


def test_upload_never_applies_to_its_own_state_twice(
    tmp_path: Path, monkeypatch: Any
) -> None:
    # The modal can legitimately send the dropped card back in the list.
    _tag_recorder(monkeypatch)
    saved_state_uploads: list[tuple[str, bytes]] = []

    response = _client_for(
        tmp_path / "project-a",
        saved_state_uploads=saved_state_uploads,
        state_targets=_branch_state_targets(),
    ).post(
        "/api/projects/project-a/entities/cast_nova/upload",
        data={
            "state_tag": "age_old:on_duty",
            "apply_state_tags": json.dumps(
                ["age_old:on_duty", "age_old:storm", "age_old:storm"]
            ),
        },
        files={"image": ("nova.jpg", b"state-bytes", "image/jpeg")},
    )

    assert response.status_code == 200
    assert response.json()["appliedStateCount"] == 1
    assert saved_state_uploads == [
        ("cast/variants/cast_nova_age_old_on_duty.png", b"state-bytes"),
        ("cast/variants/cast_nova_age_old_storm.png", b"state-bytes"),
    ]


def test_a_base_upload_can_seed_the_whole_branch(
    tmp_path: Path, monkeypatch: Any
) -> None:
    _tag_recorder(monkeypatch)
    saved_state_uploads: list[tuple[str, bytes]] = []
    attached: list[dict[str, Any]] = []

    response = _client_for(
        tmp_path / "project-a",
        saved_state_uploads=saved_state_uploads,
        attached=attached,
        state_targets=_branch_state_targets(),
    ).post(
        "/api/projects/project-a/entities/cast_nova/upload",
        data={"apply_state_tags": json.dumps(["age_old:storm", "age_old:ruined"])},
        files={"image": ("nova.jpg", b"base-bytes", "image/jpeg")},
    )

    assert response.status_code == 200
    assert response.json()["appliedStateCount"] == 2
    # The base identity attach still runs — the fan-out is additive.
    assert [item["entity_id"] for item in attached] == ["cast_nova", "cast_nova"]
    assert saved_state_uploads == [
        ("cast/variants/cast_nova_age_old_storm.png", b"base-bytes"),
        ("cast/variants/cast_nova_age_old_ruined.png", b"base-bytes"),
    ]


def test_an_occupied_state_is_versioned_aside_not_clobbered(
    tmp_path: Path, monkeypatch: Any
) -> None:
    _tag_recorder(monkeypatch)
    project_dir = tmp_path / "project-a"
    occupied = project_dir / "cast" / "variants" / "cast_nova_age_old_storm.png"
    occupied.parent.mkdir(parents=True, exist_ok=True)
    occupied.write_bytes(b"the operators previous pick")

    response = _client_for(
        project_dir,
        state_targets=_branch_state_targets(),
    ).post(
        "/api/projects/project-a/entities/cast_nova/upload",
        data={
            "state_tag": "age_old:on_duty",
            "apply_state_tags": json.dumps(["age_old:storm"]),
        },
        files={"image": ("nova.jpg", b"new-bytes", "image/jpeg")},
    )

    assert response.status_code == 200
    entry = response.json()["appliedStates"][0]
    assert entry["applied"] is True
    assert entry["replaced"].startswith("cast_nova_age_old_storm_replaced_")
    assert occupied.read_bytes() == b"new-bytes"
    preserved = list(occupied.parent.glob("cast_nova_age_old_storm_replaced_*.png"))
    assert len(preserved) == 1
    assert preserved[0].read_bytes() == b"the operators previous pick"


def test_one_unresolvable_state_does_not_sink_the_others(
    tmp_path: Path, monkeypatch: Any
) -> None:
    # The primary write has already succeeded by the time the fan-out runs;
    # losing the good targets because one state was renamed is worse than a
    # partial apply the response names precisely.
    _tag_recorder(monkeypatch)
    saved_state_uploads: list[tuple[str, bytes]] = []

    response = _client_for(
        tmp_path / "project-a",
        saved_state_uploads=saved_state_uploads,
        state_targets=_branch_state_targets(),
    ).post(
        "/api/projects/project-a/entities/cast_nova/upload",
        data={
            "state_tag": "age_old:on_duty",
            "apply_state_tags": json.dumps(
                ["age_old:storm", "age_old:vanished", "age_old:ruined"]
            ),
        },
        files={"image": ("nova.jpg", b"state-bytes", "image/jpeg")},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["appliedStateCount"] == 2
    assert [item["stateTag"] for item in body["failedStates"]] == ["age_old:vanished"]
    assert body["failedStates"][0]["error"] == "state not found"
    assert [path for path, _ in saved_state_uploads] == [
        "cast/variants/cast_nova_age_old_on_duty.png",
        "cast/variants/cast_nova_age_old_storm.png",
        "cast/variants/cast_nova_age_old_ruined.png",
    ]


def test_apply_state_tags_rejects_path_separators_and_overlong_lists(
    tmp_path: Path, monkeypatch: Any
) -> None:
    _tag_recorder(monkeypatch)
    saved_state_uploads: list[tuple[str, bytes]] = []
    client = _client_for(
        tmp_path / "project-a",
        saved_state_uploads=saved_state_uploads,
        state_targets=_branch_state_targets(),
    )

    # A state tag addresses a graph node, never a path.
    response = client.post(
        "/api/projects/project-a/entities/cast_nova/upload",
        data={
            "state_tag": "age_old:on_duty",
            "apply_state_tags": json.dumps(["../../etc/passwd", "age_old/x", "age_old:storm"]),
        },
        files={"image": ("nova.jpg", b"state-bytes", "image/jpeg")},
    )
    assert response.status_code == 200
    assert [item["stateTag"] for item in response.json()["appliedStates"]] == [
        "age_old:storm"
    ]

    over_limit = client.post(
        "/api/projects/project-a/entities/cast_nova/upload",
        data={
            "state_tag": "age_old:on_duty",
            "apply_state_tags": json.dumps([f"age_old:s{n}" for n in range(65)]),
        },
        files={"image": ("nova.jpg", b"state-bytes", "image/jpeg")},
    )
    assert over_limit.status_code == 400
    assert "maximum is 64" in over_limit.json()["detail"]


def test_age_card_upload_path_is_a_cast_plate_not_a_prop() -> None:
    assert entity_upload_media_path("cast_age", "age_lyron_adult") == (
        "cast/composites/age_lyron_adult_ref.png"
    )
    assert entity_upload_media_path(
        "cast_age", "age_lyron_adult", cast_id="cast_lyron"
    ) == "cast/composites/cast_lyron_age_lyron_adult_ref.png"
    assert not entity_upload_media_path("cast_age", "age_lyron_adult").startswith("props/")


def test_age_plate_upload_fans_states_to_the_parent_cast(
    tmp_path: Path, monkeypatch: Any
) -> None:
    # The new cast card drops an age portrait on the age_ entity. Select all
    # still means the parent's state plates, not a 400 on cast_age.
    _tag_recorder(monkeypatch)
    saved_uploads: list[tuple[str, str, bytes]] = []
    saved_state_uploads: list[tuple[str, bytes]] = []
    attached: list[dict[str, Any]] = []
    state_attached: list[dict[str, Any]] = []

    response = _client_for(
        tmp_path / "project-a",
        entities={
            "cast_nova": {"id": "cast_nova", "type": "cast", "name": "Nova"},
            "age_nova_old": {
                "id": "age_nova_old",
                "type": "cast_age",
                "name": "Nova · Old",
                "parentId": "cast_nova",
                "metadata": {"parent_cast_id": "cast_nova", "label": "Old"},
            },
        },
        saved_uploads=saved_uploads,
        saved_state_uploads=saved_state_uploads,
        attached=attached,
        state_attached=state_attached,
        state_targets=_branch_state_targets(),
    ).post(
        "/api/projects/project-a/entities/age_nova_old/upload",
        data={"apply_state_tags": json.dumps(["age_old:storm", "age_old:ruined"])},
        files={"image": ("nova.jpg", b"age-bytes", "image/jpeg")},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["appliedStateCount"] == 2
    # Single age lane: the drop occupies the parent base, then mirrors onto the age cid.
    assert saved_uploads == [("cast_nova", "cast", b"age-bytes")]
    assert [item["entity_id"] for item in attached] == [
        "cast_nova",
        "cast_nova",
        "age_nova_old",
    ]
    assert [item["state_tag"] for item in state_attached] == [
        "age_old:storm",
        "age_old:ruined",
    ]
    assert all(item["entity_id"] == "cast_nova" for item in state_attached)


def test_apply_state_tags_is_rejected_for_locations(tmp_path: Path) -> None:
    response = _client_for(tmp_path / "project-a").post(
        "/api/projects/project-a/entities/loc_platform/upload",
        data={"apply_state_tags": json.dumps(["north"])},
        files={"image": ("plat.jpg", b"bytes", "image/jpeg")},
    )
    assert response.status_code == 400
    assert "cast and prop" in response.json()["detail"]
