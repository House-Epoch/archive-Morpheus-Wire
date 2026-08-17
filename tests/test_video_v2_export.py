"""A logical clip aliased to several frames must enter final export once."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from pipeline.media import export as media_export


class _FakeStoryAtom:
    def __init__(self, project_dir):
        self.project_dir = project_dir
        self.production = {}
        self.stamps = []

    def frames(self):
        return [SimpleNamespace(cid="frame_001"), SimpleNamespace(cid="frame_002"), SimpleNamespace(cid="frame_003"), SimpleNamespace(cid="frame_004")]

    def video_artifact(self, frame_id: str) -> str:
        if frame_id in {"frame_001", "frame_002", "frame_003"}:
            return "video/clips/clip_A.mp4"
        return "video/clips/clip_B.mp4"

    def stamp_export(self, *args, **kwargs):
        self.stamps.append((args, kwargs))


@pytest.mark.asyncio
async def test_three_frame_aliases_export_one_logical_clip(monkeypatch, tmp_path) -> None:
    sa = _FakeStoryAtom(tmp_path)
    report = media_export.NativeExportReport()
    captured = {}

    async def _local(_project_dir, rels):
        captured["hydrated"] = list(rels)
        return []

    def _export(_project_dir, *, project_id, ordered_clip_paths, variant):
        captured["ordered"] = [path.relative_to(tmp_path).as_posix() for path in ordered_clip_paths]
        return SimpleNamespace(
            artifact_id="video/export/final.mp4",
            content_hash="abc",
            size_bytes=123,
            duration_seconds=12.0,
            video_codec="h264",
            audio_codec="aac",
            resolution="1920x1080",
            reused=False,
        )

    monkeypatch.setattr(media_export, "_ensure_local", _local)
    import pipeline.ensemble.export_runtime as export_runtime
    monkeypatch.setattr(export_runtime, "export_ordered_clips", _export)

    await media_export._export_video(sa, report, "film")

    assert captured["hydrated"] == ["video/clips/clip_A.mp4", "video/clips/clip_B.mp4"]
    assert captured["ordered"] == ["video/clips/clip_A.mp4", "video/clips/clip_B.mp4"]
    assert report.completed == ["export:film"]
    assert report.rendered == ["video/export/final.mp4"]
    _args, stamped = sa.stamps[-1]
    assert stamped["ordered_clip_artifacts"] == ["video/clips/clip_A.mp4", "video/clips/clip_B.mp4"]
