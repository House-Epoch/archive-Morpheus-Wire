from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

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
    assert side_effects == [("context", None), ("catchup", "project-a")]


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
        "cancelledJobs": ["frame-job"],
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
            "frame-job",
            "Reference image uploaded; downstream generation will restart with the latest source.",
            False,
        )
    ]
    assert events == [
        (
            "reference_upload_cancelled_downstream_jobs",
            {
                "project_id": "project-a",
                "entity_type": "cast",
                "entity_id": "cast_nova",
                "job_keys": ["frame-job"],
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
