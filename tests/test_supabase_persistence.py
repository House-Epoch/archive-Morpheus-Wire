from __future__ import annotations

import asyncio
import json
from pathlib import Path

from supabase_persistence import (
    SupabasePersistence,
    SupabaseSettings,
    guess_asset_kind,
    prefer_remote_graph_source,
    project_metadata_from_dir,
    should_persist_rel_path,
    stable_project_slug,
)


def test_guess_asset_kind_classifies_core_paths() -> None:
    assert guess_asset_kind("source_files/pitch.md") == "source_file"
    assert guess_asset_kind("frames/composed/f_001_gen.png") == "frame_image"
    assert guess_asset_kind("video/export/project_demo_final.mp4") == "video_export"
    assert guess_asset_kind("graph/narrative_graph.json") == "graph_artifact"


def test_should_persist_rel_path_skips_cache_and_queue() -> None:
    assert should_persist_rel_path("frames/composed/f_001_gen.png") is True
    assert should_persist_rel_path(".cache/thumbnails/example.webp") is False
    assert should_persist_rel_path("dispatch/manifest_queue/update.json") is False


def test_should_persist_rel_path_skips_gitkeep_placeholders() -> None:
    """`.gitkeep` files are git directory placeholders (zero-byte sentinels);
    sending them through `_upload_storage_object` trips the empty-content
    guard added in dce94c1 and crashes `_spawn_pipeline_phase_job` with a
    503 on every fresh project's first skeleton-generate. They must be
    filtered upstream."""
    assert should_persist_rel_path("creative_output/scenes/.gitkeep") is False
    assert should_persist_rel_path("frames/composed/.gitkeep") is False
    assert should_persist_rel_path(".gitkeep") is False
    # A real file inside the same directory still persists.
    assert should_persist_rel_path("creative_output/scenes/scene_01.json") is True


def test_project_metadata_from_dir_reads_manifest_and_onboarding(tmp_path: Path) -> None:
    (tmp_path / "source_files").mkdir(parents=True, exist_ok=True)
    (tmp_path / "project_manifest.json").write_text(
        json.dumps(
            {
                "projectId": "sw_lg_demo_project",
                "projectName": "Demo Project",
                "slug": "demo-project",
                "phases": {
                    "phase_0": {"status": "complete"},
                    "phase_1": {"status": "complete"},
                    "phase_2": {"status": "ready"},
                },
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "source_files" / "onboarding_config.json").write_text(
        json.dumps(
            {
                "frameBudget": 120,
                "mediaStyle": "live_clear",
                "creativeFreedom": "balanced",
                "aspectRatio": "16:9",
                "pipeline": "story_upload",
            }
        ),
        encoding="utf-8",
    )

    metadata = project_metadata_from_dir(tmp_path)

    assert metadata["id"] == tmp_path.name
    assert metadata["manifest_project_id"] == "sw_lg_demo_project"
    assert metadata["name"] == "Demo Project"
    assert metadata["slug"] == "demo-project"
    assert metadata["status"] == "ready"
    assert metadata["metadata"]["frameBudget"] == 120


def test_stable_project_slug_scopes_duplicate_base_slug_to_project_id() -> None:
    assert stable_project_slug("test", "test_1776322469443") == "test-1776322469443"
    assert stable_project_slug("test-1776322469443", "test_1776322469443") == "test-1776322469443"


def test_ensure_project_retries_with_project_scoped_slug_on_slug_conflict(tmp_path: Path) -> None:
    project_dir = tmp_path / "test_1776322469443"
    (project_dir / "source_files").mkdir(parents=True, exist_ok=True)
    (project_dir / "project_manifest.json").write_text(
        json.dumps({"projectName": "Test Project", "slug": "test", "phases": {"phase_0": {"status": "complete"}}}),
        encoding="utf-8",
    )

    persistence = SupabasePersistence(
        SupabaseSettings(
            url="https://example.supabase.co",
            service_role_key="service-role",
            asset_bucket="project-assets",
            export_bucket="project-exports",
            signed_url_ttl_seconds=3600,
        )
    )

    attempts: list[dict[str, str]] = []

    async def fake_fetch_project(_project_id: str) -> dict | None:
        return None

    async def fake_upsert_rows(_table: str, payload: dict, *, on_conflict: str) -> list[dict]:
        attempts.append({"slug": str(payload["slug"]), "on_conflict": on_conflict})
        if len(attempts) == 1:
            raise RuntimeError(
                'Supabase request failed: POST /rest/v1/screenwire_projects -> 409 '
                '{"message":"duplicate key value violates unique constraint \\"screenwire_projects_slug_key\\"","details":"Key (slug)=(test) already exists."}'
            )
        return [payload]

    persistence.fetch_project = fake_fetch_project  # type: ignore[method-assign]
    persistence.upsert_rows = fake_upsert_rows  # type: ignore[method-assign]

    result = asyncio.run(persistence.ensure_project(project_dir))

    assert attempts == [
        {"slug": "test", "on_conflict": "id"},
        {"slug": "test-1776322469443", "on_conflict": "id"},
    ]
    assert result["slug"] == "test-1776322469443"


def test_ensure_project_reuses_existing_remote_slug_before_upsert(tmp_path: Path) -> None:
    project_dir = tmp_path / "test_1776322469443"
    (project_dir / "source_files").mkdir(parents=True, exist_ok=True)
    (project_dir / "project_manifest.json").write_text(
        json.dumps({"projectName": "Test Project", "slug": "test", "phases": {"phase_0": {"status": "complete"}}}),
        encoding="utf-8",
    )

    persistence = SupabasePersistence(
        SupabaseSettings(
            url="https://example.supabase.co",
            service_role_key="service-role",
            asset_bucket="project-assets",
            export_bucket="project-exports",
            signed_url_ttl_seconds=3600,
        )
    )

    seen: list[str] = []

    async def fake_fetch_project(_project_id: str) -> dict | None:
        return {"id": project_dir.name, "slug": "test-test-1776322469443"}

    async def fake_upsert_rows(_table: str, payload: dict, *, on_conflict: str) -> list[dict]:
        seen.append(str(payload["slug"]))
        return [payload]

    persistence.fetch_project = fake_fetch_project  # type: ignore[method-assign]
    persistence.upsert_rows = fake_upsert_rows  # type: ignore[method-assign]

    result = asyncio.run(persistence.ensure_project(project_dir))

    assert seen == ["test-test-1776322469443"]
    assert result["slug"] == "test-test-1776322469443"


def test_signed_url_lookup_does_not_backfill_local_asset_by_default(tmp_path: Path, monkeypatch) -> None:
    project_dir = tmp_path / "project_001"
    asset_path = project_dir / "frames" / "composed" / "f_001_gen.png"
    asset_path.parent.mkdir(parents=True, exist_ok=True)
    asset_path.write_bytes(b"png")
    monkeypatch.delenv("MORPHEUSWIRE_ALLOW_LOCAL_ASSET_BACKFILL_ON_READ", raising=False)

    persistence = SupabasePersistence(
        SupabaseSettings(
            url="https://example.supabase.co",
            service_role_key="service-role",
            asset_bucket="project-assets",
            export_bucket="project-exports",
            signed_url_ttl_seconds=3600,
        )
    )
    calls: list[str] = []

    async def fake_get_asset_by_rel_path(_project_id: str, rel_path: str) -> dict | None:
        calls.append(rel_path)
        return None

    async def fake_ensure_asset_synced(*_args, **_kwargs) -> dict:
        raise AssertionError("read path must not upload local assets by default")

    persistence.get_asset_by_rel_path = fake_get_asset_by_rel_path  # type: ignore[method-assign]
    persistence.ensure_asset_synced = fake_ensure_asset_synced  # type: ignore[method-assign]

    try:
        asyncio.run(persistence.get_signed_url_for_rel_path(project_dir, "frames/composed/f_001_gen.png"))
    except FileNotFoundError as exc:
        assert str(exc) == "frames/composed/f_001_gen.png"
    else:
        raise AssertionError("Expected missing remote asset row to fail closed")

    assert calls == ["frames/composed/f_001_gen.png"]


def test_signed_url_lookup_backfill_is_explicit_opt_in(tmp_path: Path, monkeypatch) -> None:
    project_dir = tmp_path / "project_001"
    asset_path = project_dir / "frames" / "composed" / "f_001_gen.png"
    asset_path.parent.mkdir(parents=True, exist_ok=True)
    asset_path.write_bytes(b"png")
    monkeypatch.setenv("MORPHEUSWIRE_ALLOW_LOCAL_ASSET_BACKFILL_ON_READ", "1")

    persistence = SupabasePersistence(
        SupabaseSettings(
            url="https://example.supabase.co",
            service_role_key="service-role",
            asset_bucket="project-assets",
            export_bucket="project-exports",
            signed_url_ttl_seconds=3600,
        )
    )
    synced: list[str] = []

    async def fake_ensure_asset_synced(_project_dir: Path, rel_path: str, *, local_path: Path) -> dict:
        synced.append(rel_path)
        assert local_path == asset_path
        return {
            "storage_bucket": "project-assets",
            "storage_object_path": "project_001/frames/composed/f_001_gen.png",
        }

    async def fake_create_signed_url(_bucket: str, _object_path: str) -> str:
        return "https://signed.example/f_001_gen.png"

    persistence.ensure_asset_synced = fake_ensure_asset_synced  # type: ignore[method-assign]
    persistence.create_signed_url = fake_create_signed_url  # type: ignore[method-assign]

    result = asyncio.run(persistence.get_signed_url_for_rel_path(project_dir, "frames/composed/f_001_gen.png"))

    assert result == "https://signed.example/f_001_gen.png"
    assert synced == ["frames/composed/f_001_gen.png"]


def test_sync_project_tree_reuploads_graph_after_unlink_storage_pointer_patch(tmp_path: Path) -> None:
    project_dir = tmp_path / "project_001"
    image_path = project_dir / "frames" / "composed" / "f_001_gen.png"
    image_path.parent.mkdir(parents=True, exist_ok=True)
    image_path.write_bytes(b"png" * 1024)
    graph_path = project_dir / "graph" / "narrative_graph.json"
    graph_path.parent.mkdir(parents=True, exist_ok=True)
    graph_path.write_text(
        json.dumps({"frames": {"f_001": {"frame_id": "f_001"}}}),
        encoding="utf-8",
    )

    persistence = SupabasePersistence(
        SupabaseSettings(
            url="https://example.supabase.co",
            service_role_key="service-role",
            asset_bucket="project-assets",
            export_bucket="project-exports",
            signed_url_ttl_seconds=3600,
        )
    )
    upsert_reasons: list[str] = []

    async def fake_ensure_project(_project_dir: Path, include_graph_snapshot: bool = False) -> dict:
        return {"id": project_dir.name}

    async def fake_ensure_asset_synced(_project_dir: Path, rel_path: str, *, local_path: Path) -> dict:
        return {
            "storage_bucket": "project-assets",
            "storage_object_path": f"owner/project_001/{rel_path}",
        }

    async def fake_upsert_graph_snapshot(_project_dir: Path, *, reason: str) -> dict:
        upsert_reasons.append(reason)
        return {"reason": reason}

    persistence.ensure_project = fake_ensure_project  # type: ignore[method-assign]
    persistence.ensure_asset_synced = fake_ensure_asset_synced  # type: ignore[method-assign]
    persistence.upsert_graph_snapshot = fake_upsert_graph_snapshot  # type: ignore[method-assign]

    result = asyncio.run(persistence.sync_project_tree(project_dir, unlink_uploaded=True, concurrency=1))
    graph = json.loads(graph_path.read_text(encoding="utf-8"))

    assert result["unlinked"] == 1
    assert not image_path.exists()
    assert graph["frames"]["f_001"]["storage_object_path"].endswith("frames/composed/f_001_gen.png")
    assert upsert_reasons == ["tree_sync", "tree_sync_storage_pointers"]


def test_sync_project_tree_patches_entity_storage_paths_without_unlink(tmp_path: Path) -> None:
    """Phase-3 references-loop regression. Cast/location/prop graph nodes
    must end up carrying `storage_object_path` / `storage_bucket` after a
    tree sync, regardless of whether the worker is in unlink-after-upload
    mode. Local-dev workers and any failed-unlink path used to skip the
    graph patch entirely, leaving the cloud graph snapshot without entity
    pointers — which cascaded into `_completed_reference_entity_count`
    returning 0 for locations/props and the references gate looping.
    """
    project_dir = tmp_path / "project_loop"
    cast_path = project_dir / "cast" / "composites" / "cast_julie_ref.png"
    loc_path = project_dir / "locations" / "primary" / "loc_field.png"
    prop_path = project_dir / "props" / "generated" / "prop_football.png"
    for path in (cast_path, loc_path, prop_path):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 256)

    graph_path = project_dir / "graph" / "narrative_graph.json"
    graph_path.parent.mkdir(parents=True, exist_ok=True)
    graph_path.write_text(
        json.dumps(
            {
                "cast": {"cast_julie": {"cast_id": "cast_julie", "composite_path": "cast/composites/cast_julie_ref.png"}},
                "locations": {"loc_field": {"location_id": "loc_field", "primary_image_path": "locations/primary/loc_field.png"}},
                "props": {"prop_football": {"prop_id": "prop_football", "image_path": "props/generated/prop_football.png"}},
            }
        ),
        encoding="utf-8",
    )

    persistence = SupabasePersistence(
        SupabaseSettings(
            url="https://example.supabase.co",
            service_role_key="service-role",
            asset_bucket="project-assets",
            export_bucket="project-exports",
            signed_url_ttl_seconds=3600,
        )
    )
    upsert_reasons: list[str] = []

    async def fake_ensure_project(_project_dir: Path, include_graph_snapshot: bool = False) -> dict:
        return {"id": project_dir.name}

    async def fake_ensure_asset_synced(_project_dir: Path, rel_path: str, *, local_path: Path) -> dict:
        return {
            "storage_bucket": "project-assets",
            "storage_object_path": f"owner/project_loop/{rel_path}",
        }

    async def fake_upsert_graph_snapshot(_project_dir: Path, *, reason: str) -> dict:
        upsert_reasons.append(reason)
        return {"reason": reason}

    persistence.ensure_project = fake_ensure_project  # type: ignore[method-assign]
    persistence.ensure_asset_synced = fake_ensure_asset_synced  # type: ignore[method-assign]
    persistence.upsert_graph_snapshot = fake_upsert_graph_snapshot  # type: ignore[method-assign]

    asyncio.run(persistence.sync_project_tree(project_dir, unlink_uploaded=False, concurrency=1))

    # Local files must still exist (no unlink) ...
    assert cast_path.exists()
    assert loc_path.exists()
    assert prop_path.exists()

    # ... and every entity node must now carry the canonical Storage pointers
    # the workspace builder relies on for signed-URL redirects.
    graph = json.loads(graph_path.read_text(encoding="utf-8"))
    assert graph["cast"]["cast_julie"]["storage_object_path"].endswith("cast/composites/cast_julie_ref.png")
    assert graph["cast"]["cast_julie"]["storage_bucket"] == "project-assets"
    assert graph["locations"]["loc_field"]["storage_object_path"].endswith("locations/primary/loc_field.png")
    assert graph["locations"]["loc_field"]["storage_bucket"] == "project-assets"
    assert graph["props"]["prop_football"]["storage_object_path"].endswith("props/generated/prop_football.png")
    assert graph["props"]["prop_football"]["storage_bucket"] == "project-assets"

    # The graph snapshot must be re-pushed AFTER the patches land so cloud
    # hydration sees the same pointers the on-disk graph now carries.
    assert upsert_reasons == ["tree_sync", "tree_sync_storage_pointers"]


def test_sync_project_tree_tolerates_file_vanishing_mid_walk(tmp_path: Path) -> None:
    """Regression for `worker_mid_phase_sync_failed` Phase 2 crash. The
    pipeline subprocess writes agent system-prompt scratch files under
    `project_dir` and unlinks them in its `finally` block. The worker's
    mid-phase sync walks the tree concurrently; when the unlink lands
    between `rglob` enumeration and `ensure_asset_synced.read_bytes`,
    the resulting `FileNotFoundError` used to propagate out of
    `asyncio.gather(return_exceptions=False)` and abort the whole
    sync — which the worker surfaces as `worker_mid_phase_sync_failed`
    and terminates the job, never getting to the schema-REP loop.
    `upload_one` must now catch `FileNotFoundError` and treat the
    vanished file as skipped.
    """
    project_dir = tmp_path / "project_vanish"
    good_path = project_dir / "creative_output" / "scene_01.md"
    good_path.parent.mkdir(parents=True, exist_ok=True)
    good_path.write_text("scene content", encoding="utf-8")
    # This is the ephemeral file that will be "unlinked" mid-walk — we
    # create it on disk so `rglob` picks it up, then the fake
    # `ensure_asset_synced` will raise FileNotFoundError for it (as
    # would happen in real life if the pipeline subprocess unlinks it
    # between rglob and read_bytes).
    vanished_path = project_dir / "prompt_prose_worker_scene_02_abc.md"
    vanished_path.write_text("ephemeral", encoding="utf-8")
    graph_path = project_dir / "graph" / "narrative_graph.json"
    graph_path.parent.mkdir(parents=True, exist_ok=True)
    graph_path.write_text(json.dumps({"frames": {}}), encoding="utf-8")

    persistence = SupabasePersistence(
        SupabaseSettings(
            url="https://example.supabase.co",
            service_role_key="service-role",
            asset_bucket="project-assets",
            export_bucket="project-exports",
            signed_url_ttl_seconds=3600,
        )
    )
    synced_rels: list[str] = []

    async def fake_ensure_project(_project_dir, include_graph_snapshot: bool = False):
        return {"id": project_dir.name}

    async def fake_ensure_asset_synced(_project_dir, rel_path, *, local_path):
        if rel_path.startswith("prompt_prose_worker_"):
            raise FileNotFoundError(
                f"Local asset not found and no remote row exists for {rel_path}"
            )
        synced_rels.append(rel_path)
        return {"storage_bucket": "project-assets", "storage_object_path": f"owner/{rel_path}"}

    async def fake_upsert_graph_snapshot(_project_dir, *, reason):
        return {"reason": reason}

    persistence.ensure_project = fake_ensure_project  # type: ignore[method-assign]
    persistence.ensure_asset_synced = fake_ensure_asset_synced  # type: ignore[method-assign]
    persistence.upsert_graph_snapshot = fake_upsert_graph_snapshot  # type: ignore[method-assign]

    # Must NOT raise. Previously this call raised FileNotFoundError out
    # through `gather`, which the worker then logged as
    # `worker_mid_phase_sync_failed` and aborted Phase 2.
    result = asyncio.run(
        persistence.sync_project_tree(project_dir, unlink_uploaded=False, concurrency=1)
    )

    # The good file must still get synced; the vanished file must be
    # accounted for in the skipped count rather than crashing the call.
    assert "creative_output/scene_01.md" in synced_rels
    assert "graph/narrative_graph.json" in synced_rels
    assert result["synced"] >= 2  # scene_01 + graph fan-out + post-patch resync
    assert result["skipped"] >= 1  # the vanished prompt tempfile


def test_sync_project_tree_reuploads_graph_storage_object_after_patches(tmp_path: Path) -> None:
    """The fan-out's per-asset upload may push the raw `narrative_graph.json`
    storage object BEFORE the per-entity storage_object_path patches land
    (concurrency=16, ordering non-deterministic). The next pipeline that
    hydrates from `screenwire_project_assets` reads the storage object,
    not the snapshot table, so without a post-patch resync it would start
    with a graph missing every entity pointer — and on completion clobber
    the snapshot table back to that pre-patch state via
    `ensure_project(include_graph_snapshot=True)`. This test pins the
    resync.
    """
    project_dir = tmp_path / "project_resync"
    cast_path = project_dir / "cast" / "composites" / "cast_a_ref.png"
    cast_path.parent.mkdir(parents=True, exist_ok=True)
    cast_path.write_bytes(b"\x89PNG\r\n\x1a\n")
    graph_path = project_dir / "graph" / "narrative_graph.json"
    graph_path.parent.mkdir(parents=True, exist_ok=True)
    graph_path.write_text(
        json.dumps({"cast": {"cast_a": {"cast_id": "cast_a", "composite_path": "cast/composites/cast_a_ref.png"}}}),
        encoding="utf-8",
    )

    persistence = SupabasePersistence(
        SupabaseSettings(
            url="https://example.supabase.co",
            service_role_key="service-role",
            asset_bucket="project-assets",
            export_bucket="project-exports",
            signed_url_ttl_seconds=3600,
        )
    )

    upsert_reasons: list[str] = []
    asset_sync_calls: list[str] = []

    async def fake_ensure_project(_project_dir, include_graph_snapshot: bool = False):
        return {"id": project_dir.name}

    async def fake_ensure_asset_synced(_project_dir, rel_path, *, local_path):
        asset_sync_calls.append(rel_path)
        return {"storage_bucket": "project-assets", "storage_object_path": f"owner/{rel_path}"}

    async def fake_upsert_graph_snapshot(_project_dir, *, reason):
        upsert_reasons.append(reason)
        return {"reason": reason}

    persistence.ensure_project = fake_ensure_project  # type: ignore[method-assign]
    persistence.ensure_asset_synced = fake_ensure_asset_synced  # type: ignore[method-assign]
    persistence.upsert_graph_snapshot = fake_upsert_graph_snapshot  # type: ignore[method-assign]

    asyncio.run(persistence.sync_project_tree(project_dir, unlink_uploaded=False, concurrency=1))

    # `narrative_graph.json` must appear in `asset_sync_calls` AFTER the
    # cast asset was patched. We use a count-based assertion: it should
    # be present at least twice (once during the fan-out, once during
    # the post-patch resync).
    graph_resync_count = asset_sync_calls.count("graph/narrative_graph.json")
    assert graph_resync_count >= 2, (
        f"Expected graph/narrative_graph.json to be uploaded at least twice "
        f"(fan-out + post-patch resync); got {graph_resync_count}. "
        f"All sync calls: {asset_sync_calls}"
    )
    # And the LAST graph upload must come after the last cast upload, so
    # the storage object reflects the patched in-memory graph.
    cast_idx = max(i for i, p in enumerate(asset_sync_calls) if p.startswith("cast/"))
    last_graph_idx = max(i for i, p in enumerate(asset_sync_calls) if p == "graph/narrative_graph.json")
    assert last_graph_idx > cast_idx, (
        f"Expected the post-patch graph resync to come AFTER all entity "
        f"asset uploads. cast_idx={cast_idx}, last_graph_idx={last_graph_idx}. "
        f"Sequence: {asset_sync_calls}"
    )

    # Snapshot push order is unchanged.
    assert upsert_reasons == ["tree_sync", "tree_sync_storage_pointers"]


# ── _upload_storage_object: PUT semantics for idempotent upsert (2026-04-27) ──
# Pins the fix that resolved the live "Worker error: Supabase request failed:
# POST /storage/v1/object/project-assets/.../graph/narrative_graph.json -> 400"
# stall on Phase 2 first runs. Supabase's POST endpoint is "create-only"; the
# edge gateway returns an opaque HTML 400 on subsequent POSTs to the same path
# even when x-upsert: true is set. PUT collapses both create and update into a
# single idempotent path so the worker doesn't crash on re-attempts.

def test_upload_storage_object_uses_put_with_upsert_header(tmp_path: Path) -> None:
    persistence = SupabasePersistence(
        SupabaseSettings(
            url="https://example.supabase.co",
            service_role_key="service-role",
            asset_bucket="project-assets",
            export_bucket="project-exports",
            signed_url_ttl_seconds=3600,
        )
    )
    captured: dict[str, object] = {}

    async def fake_request(method: str, path: str, *, headers: dict | None = None, content: bytes | None = None, **_kwargs):
        captured["method"] = method
        captured["path"] = path
        captured["headers"] = dict(headers or {})
        captured["content_len"] = len(content or b"")
        return None

    persistence._request = fake_request  # type: ignore[method-assign]

    asyncio.run(
        persistence._upload_storage_object(
            "project-assets",
            "verify_10frame_fix_1777308579317/graph/narrative_graph.json",
            b'{"frames": {}}',
            content_type="application/json",
        )
    )

    assert captured["method"] == "PUT", (
        f"Expected PUT for idempotent upsert; got {captured['method']!r}. "
        "POST returns an opaque edge-level HTML 400 on subsequent uploads to "
        "the same path even with x-upsert: true."
    )
    assert "/storage/v1/object/project-assets/" in str(captured["path"])
    assert captured["headers"].get("x-upsert") == "true"
    assert captured["content_len"] == len(b'{"frames": {}}')


def test_upload_storage_object_rejects_empty_content(tmp_path: Path) -> None:
    # Empty payloads were the second observed failure mode — Supabase / its
    # WAF rejects 0-byte bodies before reaching the Storage handler, surfacing
    # as another opaque HTML 400. The fast-fail check converts that into a
    # clear ValueError so the caller knows what's happening.
    persistence = SupabasePersistence(
        SupabaseSettings(
            url="https://example.supabase.co",
            service_role_key="service-role",
            asset_bucket="project-assets",
            export_bucket="project-exports",
            signed_url_ttl_seconds=3600,
        )
    )
    requests_made: list[str] = []

    async def fake_request(method: str, path: str, **_kwargs):
        requests_made.append(method)
        return None

    persistence._request = fake_request  # type: ignore[method-assign]

    try:
        asyncio.run(
            persistence._upload_storage_object(
                "project-assets",
                "p/graph/narrative_graph.json",
                b"",
                content_type="application/json",
            )
        )
    except ValueError as exc:
        assert "empty content" in str(exc)
    else:
        raise AssertionError("Expected ValueError on empty payload")

    assert requests_made == [], "No HTTP request should have been issued for empty content"


def test_claim_pipeline_job_passes_worker_origin_to_rpc() -> None:
    """The claim helper must forward `worker_origin` to the RPC as
    `p_worker_origin` so the filter added in migration
    20260429030000_claim_rpc_worker_origin_filter.sql can route rows to
    the right worker class. Omitting the kwarg must keep the legacy
    single-arg call shape so old callers stay green while the migration
    rolls forward."""
    persistence = SupabasePersistence(
        SupabaseSettings(
            url="https://example.supabase.co",
            service_role_key="service-role",
            asset_bucket="project-assets",
            export_bucket="project-exports",
            signed_url_ttl_seconds=3600,
        )
    )
    rpc_calls: list[tuple[str, dict]] = []

    async def fake_rpc(name: str, args: dict):
        rpc_calls.append((name, args))
        return []

    persistence.rpc = fake_rpc  # type: ignore[method-assign]

    asyncio.run(persistence.claim_pipeline_job("devin-box:1"))
    asyncio.run(persistence.claim_pipeline_job("devin-box:1", worker_origin="local-dev"))
    asyncio.run(persistence.claim_pipeline_job("railway:42", worker_origin="deploy"))

    assert rpc_calls[0] == ("claim_screenwire_pipeline_job", {"target_worker": "devin-box:1"})
    assert rpc_calls[1] == (
        "claim_screenwire_pipeline_job",
        {"target_worker": "devin-box:1", "p_worker_origin": "local-dev"},
    )
    assert rpc_calls[2] == (
        "claim_screenwire_pipeline_job",
        {"target_worker": "railway:42", "p_worker_origin": "deploy"},
    )


class TestPreferRemoteGraphSource:
    """Covers the decision tree that controls whether a running process
    pulls the graph from the `screenwire_project_graph_snapshots` table
    or from the local `graph/narrative_graph.json` file on disk.

    The tricky case is the hosted per-user sidecar: PROJECT_DIR is set
    (so the sidecar can resolve its working tree) AND
    SCREENWIRE_OWNER_USER_ID is set (gateway stamped it on spawn). In
    that mode the remote snapshot IS the authoritative source — the
    worker writes there while the sidecar holds a potentially-stale
    copy on disk. Without that branch, composed frames compose
    successfully in Supabase but never surface in the studio timeline
    UI because the sidecar keeps serving the frozen on-disk graph.
    """

    def _apply_env(self, monkeypatch) -> None:
        # All four branches need SupabaseSettings to resolve, else the
        # short-circuit at the top of the function returns False before
        # we ever reach the per-user branch under test.
        monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
        monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "service-role")

    def test_explicit_local_override_forces_false(self, monkeypatch) -> None:
        self._apply_env(monkeypatch)
        monkeypatch.setenv("SCREENWIRE_GRAPH_SOURCE", "local")
        monkeypatch.setenv("PROJECT_DIR", "/tmp/proj")
        monkeypatch.setenv("SCREENWIRE_OWNER_USER_ID", "user-123")
        assert prefer_remote_graph_source() is False

    def test_explicit_remote_override_forces_true(self, monkeypatch) -> None:
        self._apply_env(monkeypatch)
        monkeypatch.setenv("SCREENWIRE_GRAPH_SOURCE", "remote")
        monkeypatch.delenv("PROJECT_DIR", raising=False)
        monkeypatch.delenv("SCREENWIRE_OWNER_USER_ID", raising=False)
        assert prefer_remote_graph_source() is True

    def test_hosted_per_user_sidecar_prefers_remote(self, monkeypatch) -> None:
        """PROJECT_DIR set AND owner_user_id set → hosted per-user
        sidecar mode. Without this branch returning True, the sidecar
        never re-pulls the graph from Supabase, so worker Phase N
        output is invisible to the UI."""
        self._apply_env(monkeypatch)
        monkeypatch.delenv("SCREENWIRE_GRAPH_SOURCE", raising=False)
        monkeypatch.setenv("PROJECT_DIR", "/tmp/projects/user-123/proj_abc")
        monkeypatch.setenv("SCREENWIRE_OWNER_USER_ID", "user-123")
        assert prefer_remote_graph_source() is True

    def test_legacy_single_project_dev_prefers_local(self, monkeypatch) -> None:
        """PROJECT_DIR set but NO owner_user_id → legacy single-project
        local dev. The worker doesn't push snapshots via Supabase in
        this mode, so the on-disk graph IS the authoritative source —
        hydrating from remote would wipe unflushed edits."""
        self._apply_env(monkeypatch)
        monkeypatch.delenv("SCREENWIRE_GRAPH_SOURCE", raising=False)
        monkeypatch.setenv("PROJECT_DIR", "/tmp/legacy_project")
        monkeypatch.delenv("SCREENWIRE_OWNER_USER_ID", raising=False)
        assert prefer_remote_graph_source() is False

    def test_no_project_dir_prefers_remote(self, monkeypatch) -> None:
        """No PROJECT_DIR → web gateway / worker subprocess that walks
        projects by id. Remote snapshot is authoritative."""
        self._apply_env(monkeypatch)
        monkeypatch.delenv("SCREENWIRE_GRAPH_SOURCE", raising=False)
        monkeypatch.delenv("PROJECT_DIR", raising=False)
        monkeypatch.delenv("SCREENWIRE_OWNER_USER_ID", raising=False)
        assert prefer_remote_graph_source() is True

    def test_no_supabase_settings_prefers_local(self, monkeypatch) -> None:
        """If Supabase isn't configured, there is no remote to prefer."""
        monkeypatch.delenv("SUPABASE_URL", raising=False)
        monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)
        monkeypatch.delenv("SCREENWIRE_GRAPH_SOURCE", raising=False)
        monkeypatch.setenv("PROJECT_DIR", "/tmp/proj")
        monkeypatch.setenv("SCREENWIRE_OWNER_USER_ID", "user-123")
        assert prefer_remote_graph_source() is False
