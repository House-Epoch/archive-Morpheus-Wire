from __future__ import annotations

import asyncio
import json
from pathlib import Path

from supabase_persistence import (
    SupabasePersistence,
    SupabaseSettings,
    guess_asset_kind,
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
