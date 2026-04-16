from __future__ import annotations

from pathlib import Path

from PIL import Image

import image_tagger


def test_open_image_for_tagging_retries_transient_errors(monkeypatch, tmp_path: Path) -> None:
    image_path = tmp_path / "sample.png"
    Image.new("RGB", (16, 16), "white").save(image_path)

    original_open = image_tagger.Image.open
    attempts = {"count": 0}

    def flaky_open(path: Path, *args, **kwargs):
        attempts["count"] += 1
        if attempts["count"] < 3:
            raise OSError("image file is truncated")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(image_tagger.Image, "open", flaky_open)
    monkeypatch.setattr(image_tagger.time, "sleep", lambda _seconds: None)

    opened = image_tagger._open_image_for_tagging(image_path)

    assert opened.mode == "RGBA"
    assert attempts["count"] == 3


def test_tag_image_logs_ascii_status(capsys, tmp_path: Path) -> None:
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    image_path = tmp_path / "sample.png"
    Image.new("RGB", (24, 24), "white").save(image_path)

    assert image_tagger.tag_image(image_path, "Sample Label", project_dir=project_dir) is True

    captured = capsys.readouterr()
    assert 'Tagged: sample.png -> "Sample Label"' in captured.out
