from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from PIL import Image

from handlers.base import BaseHandler
from handlers.models import VideoClipInput
from handlers.video_clip import VideoClipHandler


class _Response:
    content = b"new-bytes"

    def raise_for_status(self) -> None:
        return None


class _Client:
    async def get(self, url: str, *, follow_redirects: bool = False) -> _Response:
        assert url == "https://example.test/output.png"
        assert follow_redirects is True
        return _Response()


class _Handler(BaseHandler):
    async def generate(self, inp: Any) -> Any:
        return inp


def test_download_output_writes_via_temp_file(tmp_path: Path) -> None:
    output = tmp_path / "frames" / "composed" / "f_001_gen.png"
    output.parent.mkdir(parents=True)
    output.write_bytes(b"old-bytes")
    handler = _Handler("token", http_client=_Client())  # type: ignore[arg-type]

    result = asyncio.run(handler.download_output("https://example.test/output.png", output))

    assert result == output
    assert output.read_bytes() == b"new-bytes"
    assert list(output.parent.glob("*.tmp")) == []
    assert list(output.parent.glob(".*.tmp")) == []


class _FailingUploadVideoHandler(VideoClipHandler):
    async def upload_many(self, paths: list[Path]) -> list[str]:
        assert paths[0].exists()
        raise RuntimeError("upload failed")


def test_video_input_frame_is_cleaned_after_upload_failure(tmp_path: Path) -> None:
    frame = tmp_path / "frames" / "composed" / "f_001_gen.png"
    frame.parent.mkdir(parents=True)
    Image.new("RGB", (32, 18), color=(20, 30, 40)).save(frame)
    handler = _FailingUploadVideoHandler("token")

    result = asyncio.run(
        handler.generate(
            VideoClipInput(
                frame_id="f_001",
                dialogue_text="",
                motion_prompt="slow push",
                frame_image_path=frame,
                output_dir=tmp_path,
            )
        )
    )

    assert result.success is False
    assert "Failed to upload video reference images" in (result.error or "")
    assert not (tmp_path / "video" / "_inputs" / "f_001_video_input.jpg").exists()
