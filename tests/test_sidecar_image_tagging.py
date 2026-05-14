from __future__ import annotations

import sys
from pathlib import Path
from types import ModuleType

from web.sidecar_image_tagging import tag_all_project_images


def test_tag_all_project_images_delegates_to_media_tagger(tmp_path: Path, monkeypatch) -> None:
    media_module = ModuleType("media.image_tagger")
    calls: list[Path] = []

    def fake_tag_all(project_dir: Path) -> tuple[int, list[str]]:
        calls.append(project_dir)
        return (2, ["a.png", "b.png"])

    media_module.tag_all_project_images = fake_tag_all  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "media.image_tagger", media_module)

    assert tag_all_project_images(tmp_path) == (2, ["a.png", "b.png"])
    assert calls == [tmp_path]
