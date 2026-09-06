"""A logical clip aliased to several frames must enter final export once."""
from __future__ import annotations

import threading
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
        self.ready = True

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

    monkeypatch.setattr(media_export, "_ensure_local", _local)

    await media_export._export_video(sa, report, "film")

    assert captured["hydrated"] == ["video/clips/clip_A.mp4", "video/clips/clip_B.mp4"]
    assert report.completed == ["export:film"]
    assert report.rendered == []
    _args, stamped = sa.stamps[-1]
    assert stamped["artifact_id"] == ""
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

    monkeypatch.setattr(media_export, "_ensure_local", _local)

    await media_export._export_video(
        sa,
        report,
        "film",
        only_clip_ids=clip_ids[:3],
    )

    assert captured["hydrated"] == clip_rels[:3]
    assert report.completed == ["export:film"]
    assert report.rendered == []
    _args, stamped = sa.stamps[-1]
    assert stamped["status"] == "degraded"
    assert stamped["partial"] is True
    assert stamped["artifact_id"] == ""
    assert stamped["ordered_clip_ids"] == clip_ids[:3]
    assert stamped["ordered_frame_ids"] == ["frame_001", "frame_002", "frame_003"]
    assert stamped["omitted_clip_ids"] == ["clip_004"]


@pytest.mark.asyncio
async def test_full_v2_export_rejects_missing_required_clips(monkeypatch, tmp_path) -> None:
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

    monkeypatch.setattr(media_export, "_ensure_local", _local)

    await media_export._export_video(sa, report, "film")

    assert "hydrated" not in captured
    assert report.completed == []
    assert report.rendered == []
    _args, stamped = sa.stamps[-1]
    assert stamped["status"] == "failed"
    assert stamped["error"] == "missing complete clips: clip_002"


@pytest.mark.parametrize("selected", [["clip_001", "clip_002"], []])
def test_explicit_preview_does_not_silently_omit_selected_missing_clips(monkeypatch, tmp_path, selected) -> None:
    monkeypatch.setattr(
        media_export,
        "_v2_export_rows",
        lambda *_args, **_kwargs: (["clip_001", "clip_002"], ["video/clips/clip_001.mp4", ""]),
    )
    plan = media_export._plan_video_export(_FakeStoryAtom(tmp_path), "film", only_clip_ids=selected)
    assert plan.error


def test_unstamped_scratch_clip_is_not_export_authority(tmp_path) -> None:
    path = tmp_path / "video/clips/clip_001.mp4"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"leftover-paid-attempt")
    record = SimpleNamespace(identity="clip_001", package={"clip_id": "clip_001"})
    assert media_export._v2_export_artifact(tmp_path, record, None) == ""


@pytest.mark.asyncio
async def test_ephemeral_download_stitches_to_temp_not_project_storage(
    monkeypatch, tmp_path
) -> None:
    dest = tmp_path / "download"
    dest.mkdir()
    captured = {}
    request_thread_id = threading.get_ident()

    monkeypatch.setattr(
        media_export,
        "open_story_atom_graph",
        lambda _project_dir: _FakeStoryAtom(tmp_path),
    )
    monkeypatch.setattr(
        media_export,
        "_plan_video_export",
        lambda *_args, **_kwargs: media_export.VideoExportPlan(
            logical_ids=["clip_A", "clip_B"],
            all_logical_ids=["clip_A", "clip_B"],
            rels=["video/clips/clip_A.mp4", "video/clips/clip_B.mp4"],
            ordered_frame_ids=["frame_001", "frame_002"],
            partial=False,
            variant="final",
        ),
    )

    async def _local(_project_dir, rels):
        captured["hydrated"] = list(rels)
        return []

    def _export(_project_dir, *, project_id, ordered_clip_paths, variant, output_dir=None):
        captured["thread_id"] = threading.get_ident()
        captured["ordered"] = [path.relative_to(tmp_path).as_posix() for path in ordered_clip_paths]
        captured["output_dir"] = str(output_dir)
        assembled = dest / "film.mp4"
        assembled.write_bytes(b"mp4-bytes")
        return SimpleNamespace(artifact_id="film.mp4")

    monkeypatch.setattr(media_export, "_ensure_local", _local)
    import pipeline.ensemble.export_runtime as export_runtime
    monkeypatch.setattr(export_runtime, "export_ordered_clips", _export)

    assembled = await media_export.write_ephemeral_video_export(tmp_path, dest, scope="film")

    assert captured["hydrated"] == ["video/clips/clip_A.mp4", "video/clips/clip_B.mp4"]
    assert captured["ordered"] == ["video/clips/clip_A.mp4", "video/clips/clip_B.mp4"]
    assert captured["output_dir"] == str(dest)
    assert captured["thread_id"] != request_thread_id
    assert assembled.read_bytes() == b"mp4-bytes"
    assert not (tmp_path / "video" / "export").exists()
