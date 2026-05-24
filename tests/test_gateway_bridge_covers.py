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
    )


def test_bridge_regenerate_project_cover_updates_listing_metadata(tmp_path: Path) -> None:
    calls: dict[str, Any] = {}
    deps = _deps(tmp_path, calls)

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
    assert "manifest_summary" not in calls["touch"][1]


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


def test_bridge_regenerate_project_cover_writes_fallback_when_generator_fails(tmp_path: Path) -> None:
    calls: dict[str, Any] = {}
    deps = _deps(tmp_path, calls)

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


def test_bridge_project_cover_missing_returns_not_available(tmp_path: Path) -> None:
    calls: dict[str, Any] = {}
    deps = _deps(tmp_path, calls)

    import asyncio

    try:
        asyncio.run(
            gateway_bridge_covers.bridge_project_cover(
                "project_1",
                object(),
                deps=deps,
            )
        )
    except HTTPException as exc:
        assert exc.status_code == 404
        assert exc.detail == "Project cover is not available yet."
    else:
        raise AssertionError("missing project cover should return 404")
