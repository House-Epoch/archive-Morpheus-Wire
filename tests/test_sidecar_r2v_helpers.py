from __future__ import annotations

import sys
from pathlib import Path
from types import ModuleType
from typing import Any

from web.sidecar_r2v_helpers import downsample_many_for_r2v


def test_downsample_many_for_r2v_delegates_to_media_downsample(tmp_path: Path, monkeypatch) -> None:
    media_module = ModuleType("media.downsample")
    calls: list[dict[str, Any]] = []

    def fake_downsample_many(sources: list[Path], output_dir: Path, *, letterbox: bool) -> list[str]:
        calls.append({"sources": sources, "output_dir": output_dir, "letterbox": letterbox})
        return ["ok"]

    media_module.downsample_many = fake_downsample_many  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "media.downsample", media_module)

    sources = [tmp_path / "a.png"]
    output_dir = tmp_path / "out"

    assert downsample_many_for_r2v(sources, output_dir, letterbox=True) == ["ok"]
    assert calls == [{"sources": sources, "output_dir": output_dir, "letterbox": True}]
