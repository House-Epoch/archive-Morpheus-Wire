"""A logical clip aliased to several frames must enter final export once."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from pipeline.media import export as media_export
from pipeline.storyatom.packages import VIDEO_CONSUME_ALLOWED_GAP_KINDS
from pipeline.storyatom.packages.clip_runtime import VIDEO_V2_SCHEMA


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

    def clip_plan_row_for(self, clip_id: str):
        number = clip_id.rsplit("_", 1)[-1]
        return {"frames_consumed": [f"frame_{number}"]}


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


def test_v2_export_allows_sibling_safe_video_gaps(monkeypatch, tmp_path) -> None:
    """Ready clips must still stitch when a sibling left a clip-local plate gap."""
    seen: dict[str, object] = {}
    record = SimpleNamespace(
        identity="clip_ready",
        sequence=1,
        package={"schema": VIDEO_V2_SCHEMA, "clip_id": "clip_ready"},
    )

    class Registry:
        def clips_in_order(self):
            return [record]

    def authority(*_args, **kwargs):
        seen.update(kwargs)
        return SimpleNamespace(lane="video_v2_package", registry=Registry())

    monkeypatch.setattr(media_export, "resolve_package_authority", authority)
    monkeypatch.setattr(
        media_export,
        "plan_packages",
        lambda *_args, **_kwargs: [
            SimpleNamespace(
                identity="clip_ready",
                readiness="complete",
                production={"video_artifact_id": "video/clips/clip_ready.mp4"},
            )
        ],
    )
    sa = SimpleNamespace(project_dir=tmp_path, production={})
    ids, rels = media_export._v2_export_rows(sa, "film")
    assert seen["allowed_gap_kinds"] == VIDEO_CONSUME_ALLOWED_GAP_KINDS
    assert ids == ["clip_ready"]
    assert rels == ["video/clips/clip_ready.mp4"]


def test_v2_export_takes_clips_that_are_not_complete(monkeypatch, tmp_path) -> None:
    """A rendered clip still belongs in the film when planner status is not done."""
    record = SimpleNamespace(
        identity="clip_spoken",
        sequence=1,
        package={"schema": VIDEO_V2_SCHEMA, "clip_id": "clip_spoken"},
    )

    class Registry:
        def clips_in_order(self):
            return [record]

    monkeypatch.setattr(
        media_export,
        "resolve_package_authority",
        lambda *_args, **_kwargs: SimpleNamespace(
            lane="video_v2_package",
            registry=Registry(),
        ),
    )
    monkeypatch.setattr(
        media_export,
        "plan_packages",
        lambda *_args, **_kwargs: [
            SimpleNamespace(
                identity="clip_spoken",
                readiness="stale",
                production={"video_artifact_id": "video/clips/clip_spoken.mp4"},
            )
        ],
    )
    sa = SimpleNamespace(project_dir=tmp_path, production={})
    ids, rels = media_export._v2_export_rows(sa, "film")
    assert ids == ["clip_spoken"]
    assert rels == ["video/clips/clip_spoken.mp4"]


@pytest.mark.asyncio
async def test_targeted_v2_export_is_durable_degraded_preview(monkeypatch, tmp_path) -> None:
    sa = _FakeStoryAtom(tmp_path)
    report = media_export.NativeExportReport()
    captured = {}
    clip_ids = ["clip_001", "clip_002", "clip_003", "clip_004"]
    clip_rels = [
        "video/clips/clip_001.mp4",
        "video/clips/clip_002.mp4",
        "video/clips/clip_003.mp4",
        "",
    ]

    monkeypatch.setattr(
        media_export,
        "_v2_export_rows",
        lambda *_args, **_kwargs: (list(clip_ids), list(clip_rels)),
    )

    async def _local(_project_dir, rels):
        captured["hydrated"] = list(rels)
        return []

    def _export(_project_dir, *, project_id, ordered_clip_paths, variant):
        captured["variant"] = variant
        captured["ordered"] = [path.relative_to(tmp_path).as_posix() for path in ordered_clip_paths]
        return SimpleNamespace(
            artifact_id="video/export/project_project-test_preview.mp4",
            content_hash="preview-hash",
            size_bytes=321,
            duration_seconds=12.0,
            video_codec="h264",
            audio_codec="aac",
            resolution="1280x720",
            reused=False,
        )

    monkeypatch.setattr(media_export, "_ensure_local", _local)
    import pipeline.ensemble.export_runtime as export_runtime
    monkeypatch.setattr(export_runtime, "export_ordered_clips", _export)

    await media_export._export_video(
        sa,
        report,
        "film",
        only_clip_ids=clip_ids[:3],
    )

    assert captured["variant"] == "preview"
    assert captured["hydrated"] == clip_rels[:3]
    assert captured["ordered"] == clip_rels[:3]
    assert report.completed == ["export:film"]
    _args, stamped = sa.stamps[-1]
    assert stamped["status"] == "degraded"
    assert stamped["partial"] is True
    assert stamped["ordered_clip_ids"] == clip_ids[:3]
    assert stamped["ordered_frame_ids"] == ["frame_001", "frame_002", "frame_003"]
    assert stamped["omitted_clip_ids"] == ["clip_004"]


@pytest.mark.asyncio
async def test_full_v2_export_stitches_clips_that_are_not_done(monkeypatch, tmp_path) -> None:
    sa = _FakeStoryAtom(tmp_path)
    report = media_export.NativeExportReport()
    captured = {}
    clip_ids = ["clip_001", "clip_002", "clip_003"]
    clip_rels = [
        "video/clips/clip_001.mp4",
        "",
        "video/clips/clip_003.mp4",
    ]

    monkeypatch.setattr(
        media_export,
        "_v2_export_rows",
        lambda *_args, **_kwargs: (list(clip_ids), list(clip_rels)),
    )

    async def _local(_project_dir, rels):
        captured["hydrated"] = list(rels)
        return []

    def _export(_project_dir, *, project_id, ordered_clip_paths, variant):
        captured["variant"] = variant
        captured["ordered"] = [path.relative_to(tmp_path).as_posix() for path in ordered_clip_paths]
        return SimpleNamespace(
            artifact_id="video/export/project_project-test_preview.mp4",
            content_hash="preview-hash",
            size_bytes=321,
            duration_seconds=8.0,
            video_codec="h264",
            audio_codec="aac",
            resolution="1280x720",
            reused=False,
        )

    monkeypatch.setattr(media_export, "_ensure_local", _local)
    import pipeline.ensemble.export_runtime as export_runtime
    monkeypatch.setattr(export_runtime, "export_ordered_clips", _export)

    await media_export._export_video(sa, report, "film")

    assert captured["variant"] == "preview"
    assert captured["ordered"] == ["video/clips/clip_001.mp4", "video/clips/clip_003.mp4"]
    assert report.completed == ["export:film"]
    _args, stamped = sa.stamps[-1]
    assert stamped["status"] == "degraded"
    assert stamped["partial"] is True
    assert stamped["ordered_clip_ids"] == ["clip_001", "clip_003"]
    assert stamped["omitted_clip_ids"] == ["clip_002"]
