"""Runtime adapter for sidecar project file and upload helpers."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from web import sidecar_upload_helpers as _upload_helpers
from web.sidecar_project_files import (
    ProjectFileResponseDependencies,
    project_file_response as _project_file_response,
    thumbnail_response as _thumbnail_response,
)
from web.workspace_assets import project_file_url as _project_file_url


@dataclass(frozen=True)
class SidecarAssetRuntime:
    project_dir: Callable[[], Path]
    get_assets_persistence: Callable[[Any], Any | None]
    get_http_client: Callable[[], Any]
    should_persist_rel_path: Callable[[str], bool]
    log_exception: Callable[..., None]

    def project_file_url(self, rel_path: str | Path | None) -> str | None:
        return _project_file_url(self.project_dir(), rel_path)

    def asset_persistence_deps(self) -> _upload_helpers.AssetPersistenceDependencies:
        return _upload_helpers.AssetPersistenceDependencies(
            get_assets_persistence=self.get_assets_persistence,
            http_client=self.get_http_client(),
            should_persist_rel_path=self.should_persist_rel_path,
            log_exception=self.log_exception,
        )

    def project_file_response_deps(self) -> ProjectFileResponseDependencies:
        return ProjectFileResponseDependencies(
            get_assets_persistence=self.get_assets_persistence,
            http_client=self.get_http_client(),
            should_persist_rel_path=self.should_persist_rel_path,
            log_exception=self.log_exception,
        )

    def save_entity_upload_as_png(
        self,
        project_dir: Path,
        entity_id: str,
        entity_type: str,
        raw_bytes: bytes,
        *,
        cast_id: str = "",
    ) -> tuple[Path, list[str]]:
        return _upload_helpers.save_entity_upload_as_png(
            project_dir,
            entity_id,
            entity_type,
            raw_bytes,
            log_exception=self.log_exception,
            cast_id=cast_id,
        )

    def save_cover_upload_as_png(self, project_dir: Path, raw_bytes: bytes) -> Path:
        return _upload_helpers.save_cover_upload_as_png(project_dir, raw_bytes)

    def record_cover_upload_meta(self, project_dir: Path) -> None:
        _upload_helpers.record_cover_upload_meta(project_dir)

    async def delete_stale_project_assets_if_needed(self, project_dir: Path, rel_paths: list[str]) -> None:
        await _upload_helpers.delete_stale_project_assets_if_needed(
            project_dir,
            rel_paths,
            deps=self.asset_persistence_deps(),
        )

    async def sync_project_asset_if_needed(self, project_dir: Path, rel_path: str | Path) -> dict[str, Any] | None:
        return await _upload_helpers.sync_project_asset_if_needed(
            project_dir,
            rel_path,
            deps=self.asset_persistence_deps(),
        )

    async def project_file_response(self, project_dir: Path, requested_path: str) -> Any:
        return await _project_file_response(
            project_dir,
            requested_path,
            deps=self.project_file_response_deps(),
        )

    def thumbnail_response(
        self,
        project_dir: Path,
        requested_path: str,
        *,
        width: int | None,
        height: int | None,
        fit: str,
        fmt: str,
        quality: int | None = None,
    ) -> Any:
        return _thumbnail_response(
            project_dir,
            requested_path,
            width=width,
            height=height,
            fit=fit,
            fmt=fmt,
            quality=quality,
        )
