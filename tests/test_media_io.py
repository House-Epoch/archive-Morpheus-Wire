from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from handlers.base import BaseHandler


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
