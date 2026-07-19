"""Dirty-scoped media renders: only dirty targets render, records clear exactly."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from pipeline.ensemble.media_runtime import EnsembleMediaRuntime, run_render_operation
from pipeline.ensemble.runner import EnsemblePipeline
from pipeline.ensemble.spend import (
    SpendAuthorizationError,
    authorize_spend_plan,
    build_spend_plan,
)
from pipeline.graph.v5.dirty import plan_dirty
from pipeline.graph.v5.invalidation import dirty_targets, merge_dirty, record_graph_dirty
from pipeline.graph.v5.models import DirtyRecord, NarrativeGraphV5, stamp_content_hash
from web.workspace_state import load_pipeline_invalidations, mark_pipeline_invalidation

from tests.test_ensemble_media_runtime import (
    _FakeHandler,
    _built_pipeline,
    _fake_factory,
    _runtime,
)


def _saved_graph(pipeline: EnsemblePipeline) -> NarrativeGraphV5:
    return NarrativeGraphV5.model_validate_json(
        pipeline.graph_path.read_text(encoding="utf-8")
    )


def _mark_records(pipeline: EnsemblePipeline, records: list[DirtyRecord]) -> None:
    pipeline.graph = merge_dirty(pipeline._graph(), records)
    pipeline._save_graph()


def _plan_entity_records(pipeline: EnsemblePipeline, entity_id: str) -> list[DirtyRecord]:
    return plan_dirty(
        pipeline._graph(), kind="entity", target_id=entity_id, reason="test_edit"
    )


def test_dirty_only_references_scope_to_dirty_entity_and_clear_exactly(
    tmp_path: Path,
) -> None:
    pipeline = _built_pipeline(tmp_path)
    asyncio.run(_runtime(pipeline).render_references())
    _mark_records(pipeline, _plan_entity_records(pipeline, "cast_mara"))
    before = dirty_targets(pipeline._graph(), "frame")
    assert before, "entity plan must reach downstream frame records"

    report = asyncio.run(_runtime(pipeline).render_references(dirty_only=True))

    assert not report.failures
    assert "cast/composites/cast_mara_ref.png" in report.rendered
    assert not any("props/generated" in item for item in report.rendered)
    assert not any("locations/" in item for item in report.rendered)
    assert report.resolved_dirty == ["entity:cast_mara"]
    # The superseded base composite was versioned aside, never deleted.
    assert list((pipeline.project_dir / "cast" / "composites").glob("*_replaced_*"))

    saved = _saved_graph(pipeline)
    keys = {(item.kind, item.target_id) for item in saved.dirty}
    assert ("entity", "cast_mara") not in keys
    # Downstream frame/clip/page records stay for the later render lanes.
    assert all(key in keys for key in (("frame", fid) for fid in before))


def test_dirty_only_references_noop_without_records_or_legacy_rows(
    tmp_path: Path,
) -> None:
    pipeline = _built_pipeline(tmp_path)
    asyncio.run(_runtime(pipeline).render_references())

    report = asyncio.run(_runtime(pipeline).render_references(dirty_only=True))

    assert report.complete
    assert not report.rendered and not report.failures
    assert any("nothing to render" in note for note in report.notes)


def test_dirty_only_frames_rerender_the_atomic_beat_and_clear_frame_records(
    tmp_path: Path,
) -> None:
    pipeline = _built_pipeline(tmp_path)
    asyncio.run(_runtime(pipeline).render_references())
    asyncio.run(_runtime(pipeline).render_frames())
    graph = pipeline._graph()
    dirty_frame = graph.frames[1].frame_id
    _mark_records(
        pipeline,
        [
            DirtyRecord(kind="frame", target_id=dirty_frame, reason="edit"),
            DirtyRecord(kind="entity", target_id="prop_lantern", reason="unrelated"),
        ],
    )

    report = asyncio.run(_runtime(pipeline).render_frames(dirty_only=True))

    assert not report.failures
    # One dirty frame re-renders the whole six-frame contact sheet (the beat
    # is the provider-request unit) and the report says so.
    assert len(report.expected) == 6
    assert len(report.completed) == 6
    assert any("contact sheet" in note and dirty_frame in note for note in report.notes)
    assert report.resolved_dirty == [f"frame:{dirty_frame}"]
    assert list((pipeline.project_dir / "frames" / "grids").glob("*_replaced_*"))

    saved = _saved_graph(pipeline)
    keys = {(item.kind, item.target_id) for item in saved.dirty}
    assert ("frame", dirty_frame) not in keys
    assert ("entity", "prop_lantern") in keys  # non-dirty-kind record survives


def test_dirty_only_clips_rerender_dirty_beat_clip_and_clear_record(
    tmp_path: Path,
) -> None:
    pipeline = _built_pipeline(tmp_path)
    asyncio.run(_runtime(pipeline).render_references())
    asyncio.run(_runtime(pipeline).render_frames())
    asyncio.run(_runtime(pipeline).render_clips())
    graph = pipeline._graph()
    beat_id = graph.beats[0].beat_id
    _mark_records(
        pipeline,
        [
            DirtyRecord(kind="clip", target_id=f"clip_{beat_id}", reason="edit"),
            DirtyRecord(kind="entity", target_id="cast_mara", reason="unrelated"),
        ],
    )

    report = asyncio.run(_runtime(pipeline).render_clips(dirty_only=True))

    assert not report.failures
    assert report.completed == [f"clip:{beat_id}"]
    assert report.rendered, "dirty clip must re-render, not skip on recorded status"
    assert report.resolved_dirty == [f"clip:clip_{beat_id}"]
    assert list((pipeline.project_dir / "video" / "clips").glob("*_replaced_*"))

    saved = _saved_graph(pipeline)
    keys = {(item.kind, item.target_id) for item in saved.dirty}
    assert ("clip", f"clip_{beat_id}") not in keys
    assert ("entity", "cast_mara") in keys
    assert saved.beats[0].clip.status == "complete"


def test_dirty_only_degrades_to_full_render_on_legacy_rows_and_clears_them(
    tmp_path: Path,
) -> None:
    pipeline = _built_pipeline(tmp_path)
    mark_pipeline_invalidation(pipeline.project_dir, 4, "entity_graph_updated", source="test")

    report = asyncio.run(_runtime(pipeline).render_references(dirty_only=True))

    assert not report.failures
    assert report.rendered, "degrade rule must run the full operation"
    assert any("degraded to full render" in note for note in report.notes)
    invalidations = load_pipeline_invalidations(pipeline.project_dir)
    assert "phase_4" not in invalidations  # the consumed row clears...
    assert "phase_5" in invalidations  # ...downstream rows stay dirty


def test_degrade_after_full_render_forces_reference_rerender_before_clearing_rows(
    tmp_path: Path,
) -> None:
    # In-flight project: everything already rendered, then a legacy phase-4
    # invalidation lands. The degrade run must actually redo the work —
    # consuming the row for free would leave stale outputs marked clean.
    pipeline = _built_pipeline(tmp_path)
    asyncio.run(_runtime(pipeline).render_references())
    mark_pipeline_invalidation(pipeline.project_dir, 4, "entity_graph_updated", source="test")

    report = asyncio.run(_runtime(pipeline).render_references(dirty_only=True))

    assert not report.failures
    assert report.rendered, "degrade must re-render, not consume the row for free"
    assert any("degraded to full render" in note for note in report.notes)
    # Superseded artifacts were versioned aside, never silently kept.
    assert list((pipeline.project_dir / "cast" / "composites").glob("*_replaced_*"))
    invalidations = load_pipeline_invalidations(pipeline.project_dir)
    assert "phase_4" not in invalidations  # legitimately consumed now
    assert "phase_5" in invalidations


def test_degrade_after_full_render_forces_clip_rerender_before_clearing_rows(
    tmp_path: Path,
) -> None:
    pipeline = _built_pipeline(tmp_path)
    asyncio.run(_runtime(pipeline).render_references())
    asyncio.run(_runtime(pipeline).render_frames())
    asyncio.run(_runtime(pipeline).render_clips())
    mark_pipeline_invalidation(pipeline.project_dir, 6, "timeline_changed", source="test")

    report = asyncio.run(_runtime(pipeline).render_clips(dirty_only=True))

    assert not report.failures
    assert report.rendered, "degrade must re-render the clip, not skip on recorded status"
    assert any("degraded to full render" in note for note in report.notes)
    assert list((pipeline.project_dir / "video" / "clips").glob("*_replaced_*"))
    assert "phase_6" not in load_pipeline_invalidations(pipeline.project_dir)


def test_scoped_frame_rerender_plans_clip_downstream_for_non_hero_frame(
    tmp_path: Path,
) -> None:
    pipeline = _built_pipeline(tmp_path)
    asyncio.run(_runtime(pipeline).render_references())
    asyncio.run(_runtime(pipeline).render_frames())
    asyncio.run(_runtime(pipeline).render_clips())
    graph = pipeline._graph()
    beat_id = graph.beats[0].beat_id
    hero = graph.video_clips[0].hero_frame_id
    non_hero = next(
        frame.frame_id
        for frame in graph.frames
        if frame.beat_id == beat_id and frame.frame_id != hero
    )
    _mark_records(pipeline, [DirtyRecord(kind="frame", target_id=non_hero, reason="edit")])

    report = asyncio.run(_runtime(pipeline).render_frames(dirty_only=True))

    assert not report.failures
    assert report.resolved_dirty == [f"frame:{non_hero}"]
    saved = _saved_graph(pipeline)
    keys = {(item.kind, item.target_id) for item in saved.dirty}
    # The beat-atomic grid rewrite replaced the hero slice too, so the beat's
    # clip is planned dirty even though the dirty frame was not the hero.
    assert ("clip", f"clip_{beat_id}") in keys
    assert ("frame", non_hero) not in keys

    clip_report = asyncio.run(_runtime(pipeline).render_clips(dirty_only=True))

    assert not clip_report.failures
    assert clip_report.rendered, "the planned clip record must force a re-render"
    assert list((pipeline.project_dir / "video" / "clips").glob("*_replaced_*"))
    saved = _saved_graph(pipeline)
    assert ("clip", f"clip_{beat_id}") not in {
        (item.kind, item.target_id) for item in saved.dirty
    }


def test_plan_beat_downstream_reaches_pages_by_effective_panel_set(
    tmp_path: Path,
) -> None:
    # Pure planning unit: the beat-atomic rewrite reaches pages that list the
    # beat's frames explicitly AND fallback pages whose panels derive from
    # the beat's timeline selection (empty frame_ids).
    from types import SimpleNamespace

    from pipeline.graph.v5.models import PageNode, TimelineFrameSelection
    from tests.test_graph_v5_dirty_convergence import build_direct_graph

    graph = build_direct_graph()
    graph.beats[0].timeline_slot.frames = [TimelineFrameSelection(frame_id="frame_2")]
    graph.pages.append(PageNode(page_id="page_2", beat_ids=["beat_1"], frame_ids=[]))
    pipeline = SimpleNamespace(project_dir=tmp_path, _graph=lambda: graph, config={})
    runtime = EnsembleMediaRuntime(
        pipeline,
        replicate_token="test-token",
        xai_key="test-key",
        handler_factory=_fake_factory,
    )
    beat_frames = [frame for frame in graph.frames if frame.beat_id == "beat_1"]

    runtime._plan_beat_downstream(graph, graph.beats[0], beat_frames)

    keys = {(item.kind, item.target_id) for item in graph.dirty}
    assert ("clip", "clip_beat_1") in keys
    assert ("page", "page_1") in keys  # explicit frame_ids
    assert ("page", "page_2") in keys  # fallback panels via timeline selection
    assert not any(kind == "frame" for kind, _ in keys)


def test_concurrent_dirty_record_survives_closing_save_and_scopes_next_render(
    tmp_path: Path,
) -> None:
    pipeline = _built_pipeline(tmp_path)
    target_frame = pipeline._graph().frames[0].frame_id

    class _MarkingFactory:
        """Simulates a producer marking dirty WHILE the render is running."""

        def __init__(self) -> None:
            self.marked = False

        def __call__(self, name: str, **_kwargs) -> _FakeHandler:
            if name == "cast_image" and not self.marked:
                self.marked = True
                records = record_graph_dirty(
                    pipeline.project_dir,
                    kind="frame",
                    target_id=target_frame,
                    reason="concurrent_edit",
                )
                assert records, "the concurrent marker must land mid-render"
            return _FakeHandler(name)

    runtime = EnsembleMediaRuntime(
        pipeline,
        replicate_token="test-token",
        xai_key="test-key",
        handler_factory=_MarkingFactory(),
    )
    report = asyncio.run(runtime.render_references())
    assert not report.failures

    saved = _saved_graph(pipeline)
    keys = {(item.kind, item.target_id) for item in saved.dirty}
    assert ("frame", target_frame) in keys, "closing save must not clobber the record"
    # graph.dirty rides the content-hash-stamped model: restamp must verify.
    payload = json.loads(pipeline.graph_path.read_text(encoding="utf-8"))
    assert stamp_content_hash(saved).content_hash == payload["content_hash"]

    frames_report = asyncio.run(_runtime(pipeline).render_frames(dirty_only=True))
    assert not frames_report.failures
    assert frames_report.rendered, "the surviving record must drive the beat re-render"
    assert frames_report.resolved_dirty == [f"frame:{target_frame}"]


def test_dirty_scoped_references_demand_scoped_spend_plan_and_record_it(
    tmp_path: Path,
) -> None:
    pipeline = _built_pipeline(tmp_path)
    asyncio.run(_runtime(pipeline).render_references())
    _mark_records(pipeline, _plan_entity_records(pipeline, "cast_mara"))
    runtime = EnsembleMediaRuntime(
        pipeline,
        replicate_token="test-token",
        xai_key="test-key",
        handler_factory=_fake_factory,
        require_spend=True,
    )

    with pytest.raises(SpendAuthorizationError):
        asyncio.run(runtime.render_references(dirty_only=True))

    plan_path = pipeline.project_dir / "reports" / "media_plans" / "references.json"
    persisted = json.loads(plan_path.read_text(encoding="utf-8"))
    # The demanded plan prices only the dirty entity's items.
    assert persisted["expectedItems"]
    assert all(item.split(":")[1] == "cast_mara" for item in persisted["expectedItems"])

    scoped_plan = build_spend_plan(pipeline._graph(), "references", only=["cast_mara"])
    assert scoped_plan.plan_hash == persisted["planHash"]
    authorize_spend_plan(
        pipeline.project_dir,
        scoped_plan,
        actor_id="00000000-0000-0000-0000-000000000001",
        max_usd=scoped_plan.estimated_max_usd,
        idempotency_key="scoped-references",
    )

    report = asyncio.run(runtime.render_references(dirty_only=True))

    assert not report.failures
    assert "cast/composites/cast_mara_ref.png" in report.rendered
    persisted = json.loads(plan_path.read_text(encoding="utf-8"))
    assert persisted["expectedItems"] == list(scoped_plan.expected_items)


def test_full_stage_authorization_covers_scoped_run_but_scoped_plan_is_recorded(
    tmp_path: Path,
) -> None:
    pipeline = _built_pipeline(tmp_path)
    asyncio.run(_runtime(pipeline).render_references())
    _mark_records(pipeline, _plan_entity_records(pipeline, "cast_mara"))
    full_plan = build_spend_plan(pipeline._graph(), "references")
    authorize_spend_plan(
        pipeline.project_dir,
        full_plan,
        actor_id="00000000-0000-0000-0000-000000000001",
        max_usd=full_plan.estimated_max_usd,
        idempotency_key="full-references",
    )
    runtime = EnsembleMediaRuntime(
        pipeline,
        replicate_token="test-token",
        xai_key="test-key",
        handler_factory=_fake_factory,
        require_spend=True,
    )

    report = asyncio.run(runtime.render_references(dirty_only=True))

    assert not report.failures
    assert report.rendered
    # Subset acceptance: the full-stage authorization covered the run, but
    # the persisted spend record reflects the actual (scoped) item set.
    scoped_plan = build_spend_plan(pipeline._graph(), "references", only=["cast_mara"])
    persisted = json.loads(
        (pipeline.project_dir / "reports" / "media_plans" / "references.json").read_text(
            encoding="utf-8"
        )
    )
    assert persisted["planHash"] == scoped_plan.plan_hash
    assert set(scoped_plan.expected_items) < set(full_plan.expected_items)


def test_run_render_operation_threads_dirty_only(monkeypatch, tmp_path: Path) -> None:
    import pipeline.ensemble.media_runtime as media_runtime

    monkeypatch.setenv("MORPHEUSWIRE_REQUIRE_MEDIA_SPEND_AUTHORIZATION", "0")
    monkeypatch.setattr(media_runtime, "get_handler", _fake_factory)
    pipeline = _built_pipeline(tmp_path)

    scoped = run_render_operation(pipeline, "references", dirty_only=True)
    assert not scoped.rendered and scoped.complete

    full = run_render_operation(pipeline, "references")
    assert full.rendered and not full.failures
