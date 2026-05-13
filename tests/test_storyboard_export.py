from __future__ import annotations

import asyncio

from web.routes.frame_review import _read_project_export_asset


def test_read_project_export_asset_reads_local_media(tmp_path) -> None:
    image = tmp_path / "frames" / "composed" / "frame_001.png"
    image.parent.mkdir(parents=True)
    image.write_bytes(b"png-bytes")

    data = asyncio.run(
        _read_project_export_asset(
            tmp_path,
            "frames/composed/frame_001.png",
            persistence=None,
        )
    )

    assert data == b"png-bytes"


def test_read_project_export_asset_falls_back_to_storage(tmp_path) -> None:
    class FakePersistence:
        async def get_asset_by_rel_path(self, project_id, rel_path):
            assert project_id == tmp_path.name
            assert rel_path == "frames/composed/frame_001.png"
            return {
                "storage_bucket": "project-assets",
                "storage_object_path": "projects/p1/frames/composed/frame_001.png",
            }

        async def download_storage_object(self, bucket, object_path):
            assert bucket == "project-assets"
            assert object_path == "projects/p1/frames/composed/frame_001.png"
            return b"remote-png-bytes"

    data = asyncio.run(
        _read_project_export_asset(
            tmp_path,
            "frames/composed/frame_001.png",
            persistence=FakePersistence(),
        )
    )

    assert data == b"remote-png-bytes"


def test_read_project_export_asset_blocks_path_escape(tmp_path) -> None:
    data = asyncio.run(
        _read_project_export_asset(
            tmp_path,
            "../outside.png",
            persistence=None,
        )
    )

    assert data is None
