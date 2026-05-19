from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from web.sidecar_asset_runtime import SidecarAssetRuntime


class FakeAssetPersistence:
    def __init__(self) -> None:
        self.deleted: list[tuple[str, str]] = []
        self.synced: list[tuple[Path, str, Path]] = []
        self.signed: list[tuple[Path, str]] = []

    async def delete_asset_by_rel_path(self, project_id: str, rel_path: str) -> None:
        self.deleted.append((project_id, rel_path))

    async def ensure_asset_synced(self, project_dir: Path, rel_path: str, *, local_path: Path) -> dict[str, Any]:
        self.synced.append((project_dir, rel_path, local_path))
        return {"rel_path": rel_path}

    async def get_signed_url_for_rel_path(self, project_dir: Path, rel_path: str) -> str:
        self.signed.append((project_dir, rel_path))
        return f"https://storage.example/{rel_path}"


def _runtime(tmp_path: Path, persistence: FakeAssetPersistence | None = None) -> SidecarAssetRuntime:
    return SidecarAssetRuntime(
        project_dir=lambda: tmp_path,
        get_assets_persistence=lambda _client: persistence,
        get_http_client=lambda: object(),
        should_persist_rel_path=lambda rel_path: rel_path.startswith("frames/"),
        log_exception=lambda *_args, **_kwargs: None,
    )


def test_asset_runtime_builds_versioned_project_file_url(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    target = tmp_path / "frames" / "f_001.png"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"png")

    url = runtime.project_file_url("frames/f_001.png")

    assert url is not None
    assert url.startswith(f"/api/projects/{tmp_path.name}/file/frames/f_001.png?v=")


def test_asset_runtime_syncs_and_deletes_persisted_assets(tmp_path: Path) -> None:
    persistence = FakeAssetPersistence()
    runtime = _runtime(tmp_path, persistence)
    target = tmp_path / "frames" / "f_001.png"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"png")

    result = asyncio.run(runtime.sync_project_asset_if_needed(tmp_path, "frames/f_001.png"))
    asyncio.run(runtime.delete_stale_project_assets_if_needed(tmp_path, ["frames/old.png", "notes/skip.txt"]))

    assert result == {"rel_path": "frames/f_001.png"}
    assert persistence.synced == [(tmp_path, "frames/f_001.png", target.resolve())]
    assert persistence.deleted == [(tmp_path.name, "frames/old.png")]


def test_asset_runtime_project_file_response_uses_signed_storage_url(tmp_path: Path) -> None:
    persistence = FakeAssetPersistence()
    runtime = _runtime(tmp_path, persistence)

    response = asyncio.run(runtime.project_file_response(tmp_path, "frames/f_001.png"))

    assert response.status_code == 307
    assert response.headers["location"] == "https://storage.example/frames/f_001.png"
    assert persistence.signed == [(tmp_path, "frames/f_001.png")]
