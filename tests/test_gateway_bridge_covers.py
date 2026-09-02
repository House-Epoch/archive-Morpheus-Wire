from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image
from fastapi import HTTPException
from starlette.datastructures import Headers, UploadFile

from web.routes import gateway_bridge_covers


def _deps(tmp_path: Path, calls: dict[str, Any]) -> gateway_bridge_covers.GatewayBridgeCoverDependencies:
    project_dir = tmp_path / "owner_1" / "project_1"

    async def require_authenticated_user(_request):
        return {"id": "owner_1"}

    async def resolve_authorized_project_dir(owner_user_id: str, project_id: str) -> Path:
        calls["resolved"] = (owner_user_id, project_id)
        return project_dir

    async def regenerate_project_cover(project_id: str, cover_project_dir: Path) -> dict[str, Any]:
        calls["regenerated"] = (project_id, cover_project_dir)
        cover_path = cover_project_dir / "reports" / "project_cover.png"
        cover_path.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (1536, 2048), (20, 30, 40)).save(cover_path, format="PNG")
        with cover_path.open("ab") as handle:
            handle.write(b"\0" * gateway_bridge_covers.COVER_MIN_VALID_SIZE)
        (cover_project_dir / "reports" / "project_cover_meta.json").write_text(
            '{"generationStatus":"generated","summary":"Fresh cover."}\n',
            encoding="utf-8",
        )
        return {"generationStatus": "generated"}

    async def touch_user_project_row(*args, **kwargs):
        calls["touch"] = (args, kwargs)

    return gateway_bridge_covers.GatewayBridgeCoverDependencies(
        require_authenticated_user=require_authenticated_user,
        resolve_authorized_project_dir=resolve_authorized_project_dir,
        regenerate_project_cover=regenerate_project_cover,
        read_json_if_exists=lambda path, fallback: gateway_bridge_covers.json.loads(path.read_text(encoding="utf-8")) if path.exists() else fallback,
        phase_completion_state=lambda _project_dir, _manifest: {},
        get_assets_persistence=lambda _client: None,
        touch_user_project_row=touch_user_project_row,
        now_utc=lambda: datetime(2026, 5, 24, tzinfo=timezone.utc),
        gateway_log=lambda *_args, **_kwargs: None,
        run_directory_jobs_inline=True,
    )


def _mark_references_rendered(tmp_path: Path) -> Path:
    """Give the project a phase-4-complete manifest.

    Cover generation is gated on reference media existing, so any test that
    expects a regenerate to run has to describe a project that got that far.
    """
    project_dir = tmp_path / "owner_1" / "project_1"
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "project_manifest.json").write_text(
        '{"phases": {"phase_4": {"status": "complete"}}}',
        encoding="utf-8",
    )
    return project_dir


def test_bridge_regenerate_project_cover_updates_listing_metadata(tmp_path: Path) -> None:
    calls: dict[str, Any] = {}
    deps = _deps(tmp_path, calls)
    _mark_references_rendered(tmp_path)

    import asyncio

    result = asyncio.run(
        gateway_bridge_covers.bridge_regenerate_project_cover(
            "project_1",
            object(),
            deps=deps,
        )
    )

    assert result["applied"] is True
    assert result["coverImageUrl"].startswith("/bridge/projects/project_1/cover?v=")
    assert result["coverSummary"] == "Fresh cover."
    assert calls["resolved"] == ("owner_1", "project_1")
    assert calls["regenerated"][0] == "project_1"
    assert calls["touch"][0] == ("owner_1", "project_1")
    assert calls["touch"][1]["cover_image_url"] == result["coverImageUrl"]
    assert calls["touch"][1]["manifest_summary"]["coverSummary"] == "Fresh cover."
    assert calls["touch"][1]["manifest_summary"]["coverGenerationStatus"] == "generated"


def test_bridge_regenerate_project_cover_blocks_before_references_render(tmp_path: Path) -> None:
    """A project that hasn't rendered references has nothing to compose a
    poster from, so regenerate must refuse with a reason the studio can show
    rather than billing the user for another placeholder."""
    import asyncio

    import pytest

    calls: dict[str, Any] = {}
    deps = _deps(tmp_path, calls)
    (tmp_path / "owner_1" / "project_1").mkdir(parents=True, exist_ok=True)

    with pytest.raises(HTTPException) as excinfo:
        asyncio.run(
            gateway_bridge_covers.bridge_regenerate_project_cover(
                "project_1",
                object(),
                deps=deps,
            )
        )

    assert excinfo.value.status_code == 409
    assert "Progress the project further" in excinfo.value.detail
    # Nothing was generated, charged, or written.
    assert "regenerated" not in calls
    assert "touch" not in calls


def test_bridge_regenerate_allowed_when_cover_meta_exists_without_phase4(tmp_path: Path) -> None:
    import asyncio

    calls: dict[str, Any] = {}
    deps = _deps(tmp_path, calls)
    project_dir = tmp_path / "owner_1" / "project_1"
    reports = project_dir / "reports"
    reports.mkdir(parents=True)
    (reports / "project_cover_meta.json").write_text(
        '{"generationStatus":"queued"}',
        encoding="utf-8",
    )

    result = asyncio.run(
        gateway_bridge_covers.bridge_regenerate_project_cover("project_1", object(), deps=deps)
    )

    assert result["applied"] is True
    assert calls["regenerated"][0] == "project_1"


def test_bridge_regenerate_allowed_once_phase_completion_reports_references(tmp_path: Path) -> None:
    """The gate also accepts the derived completion state, not just a manifest
    that happens to carry a phase_4 block."""
    import asyncio

    calls: dict[str, Any] = {}
    deps = replace(_deps(tmp_path, calls), phase_completion_state=lambda _dir, _manifest: {4: True})
    (tmp_path / "owner_1" / "project_1").mkdir(parents=True, exist_ok=True)

    result = asyncio.run(
        gateway_bridge_covers.bridge_regenerate_project_cover("project_1", object(), deps=deps)
    )

    assert result["applied"] is True
    assert calls["regenerated"][0] == "project_1"


def test_bridge_cover_entities_accept_story_atom_node_lists(tmp_path: Path) -> None:
    calls: dict[str, Any] = {}
    deps = _deps(tmp_path, calls)
    project_dir = tmp_path / "owner_1" / "project_1"
    graph_dir = project_dir / "graph"
    graph_dir.mkdir(parents=True)
    (graph_dir / "narrative_graph.json").write_text(
        '{"cast":[{"cast_id":"cast_nova","name":"Nova"}],'
        '"locations":[{"location_id":"loc_atrium","name":"Atrium"}]}',
        encoding="utf-8",
    )

    entities = gateway_bridge_covers.bridge_cover_entities(project_dir, deps=deps)

    assert [item["name"] for item in entities] == ["Atrium", "Nova"]


def test_bridge_upload_project_cover_persists_and_updates_listing_metadata(tmp_path: Path) -> None:
    calls: dict[str, Any] = {}
    deps = _deps(tmp_path, calls)

    import asyncio

    raw = BytesIO()
    Image.new("RGB", (24, 32), (200, 40, 90)).save(raw, format="PNG")
    raw.seek(0)
    upload = UploadFile(
        filename="cover.png",
        file=raw,
        headers=Headers({"content-type": "image/png"}),
    )

    result = asyncio.run(
        gateway_bridge_covers.bridge_upload_project_cover(
            "project_1",
            object(),
            upload,
            deps=deps,
        )
    )

    cover_path = tmp_path / "owner_1" / "project_1" / "reports" / "project_cover.png"
    meta_path = tmp_path / "owner_1" / "project_1" / "reports" / "project_cover_meta.json"

    assert result["applied"] is True
    assert result["coverImageUrl"].startswith("/bridge/projects/project_1/cover?v=")
    assert result["coverSummary"] == "User uploaded project cover."
    assert cover_path.exists()
    assert gateway_bridge_covers.bridge_cover_is_valid(cover_path.parent.parent)
    assert gateway_bridge_covers.json.loads(meta_path.read_text(encoding="utf-8"))["generationStatus"] == "uploaded"
    assert calls["touch"][0] == ("owner_1", "project_1")
    assert calls["touch"][1]["cover_image_url"] == result["coverImageUrl"]
    assert calls["touch"][1]["manifest_summary"] == {"coverSummary": "User uploaded project cover."}


def test_bridge_regenerate_returns_queued_when_not_inline(tmp_path: Path) -> None:
    """Home-screen regen must not sit on the image model.

    The card stamps queued, the HTTP call returns, and the job hydrates
    the project graph then picks a random SA narrative in the background.
    """
    import asyncio

    calls: dict[str, Any] = {}
    scheduled: list[Any] = []

    def schedule_background(coro):
        scheduled.append(coro)
        coro.close()
        return None

    deps = replace(
        _deps(tmp_path, calls),
        run_directory_jobs_inline=False,
        schedule_background=schedule_background,
    )
    _mark_references_rendered(tmp_path)

    result = asyncio.run(
        gateway_bridge_covers.bridge_regenerate_project_cover(
            "project_1",
            object(),
            deps=deps,
        )
    )

    assert result["accepted"] is True
    assert result["applied"] is False
    assert result["generationStatus"] == "queued"
    assert scheduled, "cover regen must be scheduled as a job"
    assert "regenerated" not in calls
    assert calls["touch"][1]["manifest_summary"]["coverGenerationStatus"] == "queued"


def test_bridge_regenerate_project_cover_writes_fallback_when_generator_fails(tmp_path: Path) -> None:
    calls: dict[str, Any] = {}
    deps = _deps(tmp_path, calls)
    _mark_references_rendered(tmp_path)

    async def fail_regenerate(_project_id: str, _project_dir: Path) -> dict[str, Any]:
        raise RuntimeError("cover model unavailable")

    deps = replace(deps, regenerate_project_cover=fail_regenerate)

    import asyncio

    result = asyncio.run(
        gateway_bridge_covers.bridge_regenerate_project_cover(
            "project_1",
            object(),
            deps=deps,
        )
    )

    cover_path = tmp_path / "owner_1" / "project_1" / "reports" / "project_cover.png"
    meta_path = tmp_path / "owner_1" / "project_1" / "reports" / "project_cover_meta.json"
    meta = gateway_bridge_covers.json.loads(meta_path.read_text(encoding="utf-8"))

    assert result["applied"] is True
    assert result["coverImageUrl"].startswith("/bridge/projects/project_1/cover?v=")
    assert result["generationStatus"] == "regenerate_fallback"
    assert meta["generationStatus"] == "regenerate_fallback"
    assert cover_path.exists()
    assert gateway_bridge_covers.bridge_cover_is_valid(cover_path.parent.parent)
    assert calls["touch"][0] == ("owner_1", "project_1")


def test_bridge_list_projects_preserves_cover_summary_when_disk_returns_none(tmp_path: Path) -> None:
    """When the web replica hasn't hydrated cover_meta, coverSummary from disk
    is None.  bridge_list_projects must not overwrite the existing DB value."""
    from web.routes import gateway_bridge_projects

    touch_calls: list[tuple[Any, ...]] = []

    async def require_authenticated_user(_request):
        return {"id": "owner_1"}

    async def fetch_user_projects_rows(_owner):
        return [{
            "id": "project_1",
            "name": "My Project",
            "status": "onboarding",
            "manifest_summary": {"description": "desc", "coverSummary": "Existing summary from regen"},
        }]

    def user_project_dir(owner, pid):
        d = tmp_path / owner / pid
        d.mkdir(parents=True, exist_ok=True)
        (d / "project_manifest.json").write_text("{}", encoding="utf-8")
        return d

    def build_project_summary_scoped(_owner, _pid, user_project_row=None):
        return {
            "id": "project_1",
            "name": "My Project",
            "description": "desc from disk",
            "status": "onboarding",
            "progress": 0,
            "currentGate": None,
            "coverImageUrl": None,
            "coverSummary": None,  # cover_meta not hydrated on replica
        }

    async def touch_user_project_row(*args, **kwargs):
        touch_calls.append((args, kwargs))

    async def noop_hydrate(*_a, **_kw):
        pass

    deps = gateway_bridge_projects.GatewayBridgeProjectDependencies(
        require_authenticated_user=require_authenticated_user,
        resolve_authorized_project_dir=lambda *_a: None,
        fetch_user_projects_rows=fetch_user_projects_rows,
        user_project_dir=user_project_dir,
        hydrate_project_assets_for_replica=noop_hydrate,
        build_project_summary_scoped=build_project_summary_scoped,
        touch_user_project_row=touch_user_project_row,
        current_gate_for_status=lambda _s: None,
        get_projects_persistence=lambda _c: None,
        http_client=None,
        auth_enabled=lambda: False,
        supabase_rest_write=lambda *_a, **_kw: None,
        supabase_rest_select=lambda *_a, **_kw: None,
        runtime_stop_project=lambda *_a: None,
        media_mirror=None,
        get_http_client=lambda: None,
        supabase_url="",
        supabase_service_role_key="",
        should_force_cloud_scaffold=lambda: False,
        ensure_runtime_backend=lambda *_a, **_kw: None,
        current_correlation_id=lambda: None,
        projects_root=tmp_path,
        app_dir=tmp_path,
        template_root=tmp_path,
        create_project_script=tmp_path / "create.sh",
        slugify_project_id=lambda s: s,
        normalize_creativity=lambda _c: "balanced",
        update_onboarding_description=lambda _p, _d: None,
        upsert_user_project_row=lambda *_a, **_kw: None,
        read_json_if_exists=lambda _p, fb: fb,
        get_assets_persistence=lambda _c: None,
        delete_user_project_row=lambda *_a: None,
        normalize_email=lambda e: e or "",
        super_admin_emails=set(),
        gateway_log=lambda *_a, **_kw: None,
    )

    import asyncio
    result = asyncio.run(
        gateway_bridge_projects.bridge_list_projects(object(), deps=deps)
    )

    assert len(result["items"]) == 1
    assert len(touch_calls) == 1
    patched_summary = touch_calls[0][1]["manifest_summary"]
    assert patched_summary["description"] == "desc from disk"
    assert patched_summary["coverSummary"] == "Existing summary from regen"


def test_bridge_project_cover_missing_returns_empty_response(tmp_path: Path) -> None:
    calls: dict[str, Any] = {}
    deps = _deps(tmp_path, calls)

    import asyncio

    response = asyncio.run(
        gateway_bridge_covers.bridge_project_cover(
            "project_1",
            object(),
            deps=deps,
        )
    )

    assert response.status_code == 204


def test_bridge_project_cover_repairs_stored_jpeg_before_response(tmp_path: Path) -> None:
    calls: dict[str, Any] = {}
    deps = _deps(tmp_path, calls)
    raw = BytesIO()
    Image.new("RGB", (896, 1200), (25, 55, 85)).save(raw, format="JPEG", quality=92)

    class _Persistence:
        async def get_asset_by_rel_path(self, project_id, rel_path):
            assert project_id == "project_1"
            assert rel_path == "reports/project_cover.png"
            return {"storage_bucket": "projects", "storage_object_path": "covers/project_1.png"}

        async def download_storage_object(self, bucket, object_path):
            assert (bucket, object_path) == ("projects", "covers/project_1.png")
            return raw.getvalue()

        async def ensure_asset_synced(self, project_dir, rel_path, **kwargs):
            calls["synced"] = (project_dir, rel_path, kwargs)

        async def get_signed_url_for_rel_path(self, project_dir, rel_path):
            return "https://storage.example/repaired-cover"

    deps = replace(deps, get_assets_persistence=lambda _client: _Persistence())

    import asyncio

    response = asyncio.run(
        gateway_bridge_covers.bridge_project_cover("project_1", object(), deps=deps)
    )

    assert response.status_code == 200
    assert response.media_type == "image/png"
    cover_path = tmp_path / "owner_1" / "project_1" / "reports" / "project_cover.png"
    with Image.open(cover_path) as image:
        assert image.format == "PNG"
        assert image.size == (896, 1200)
    assert calls["synced"][1] == "reports/project_cover.png"
    assert calls["synced"][2]["metadata"]["status"] == "normalized_png"
