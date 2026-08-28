"""Phase-5 multi-scope fan-out: additive film/comic/trailer passes (Tranche 2)."""
from __future__ import annotations

import asyncio
import copy
import json
from pathlib import Path

import pytest

from pipeline.ensemble.export_runtime import ExportResult
from pipeline.ensemble.media_plan import build_phase5_plan
from pipeline.ensemble.runner import EnsemblePipeline
from pipeline.ensemble.media_runtime import EnsembleMediaRuntime
from pipeline.ensemble.spend import (
    SpendAuthorizationError,
    authorize_spend_plan,
    build_spend_plan,
    stage_spend_required,
)
from pipeline.graph.v5.models import NarrativeGraphV5, VideoClipNode, stamp_content_hash

from tests.test_ensemble_pipeline_v31 import FakeClient, _project
from tests.test_ensemble_story_order import _graph as _story_order_graph


PAGE_BATCH_RESPONSE = {
    "scene_id": "scene_observatory_arrival",
    "pages": [
        {
            "id": "page_arrival_01",
            "number": 1,
            "beats": ["beat_light_lantern"],
            "frames": ["frame_beat_light_lantern_01"],
            "dialogue_map": [],
            "onomatopoeia_cues": [],
        },
        {
            "id": "page_arrival_02",
            "number": 2,
            "beats": [],
            "frames": [],
            "dialogue_map": [],
            "onomatopoeia_cues": [],
        },
    ],
    "assumptions": [],
    "coverage": ["every scene beat appears on exactly one page"],
    "logic_checks": ["page frames belong to their assigned beats"],
}

TRAILER_CUT_RESPONSE = {
    "source_project": "project_lantern_test",
    "slots": [
        {
            "order": 1,
            "role": "hook",
            "beat": "beat_light_lantern",
            "narration": "A lantern waits in the dark.",
            "reuse_frames": ["frame_beat_light_lantern_01"],
            "dialogue_ids": [],
        },
        {
            "order": 2,
            "role": "escalation",
            "beat": "beat_light_lantern",
            "narration": "She reaches for it.",
            "reuse_frames": [],
            "dialogue_ids": [],
        },
        {
            "order": 3,
            "role": "button",
            "beat": "beat_light_lantern",
            "narration": "Light.",
            "reuse_frames": [],
            "dialogue_ids": [],
        },
    ],
    "withheld": [],
    "assumptions": [],
    "coverage": ["slot roles cover hook, escalation, and button"],
    "logic_checks": ["slots reference approved beats and frames"],
}


class ScopedFakeClient(FakeClient):
    """FakeClient plus deterministic phase-5 scope-pass fixtures."""

    _EXTRA = {
        "page_batch_schema": PAGE_BATCH_RESPONSE,
        "trailer_cut_schema": TRAILER_CUT_RESPONSE,
    }

    def generate_json(self, **kwargs):
        schema_name = kwargs["schema_name"]
        if schema_name not in self._EXTRA:
            return super().generate_json(**kwargs)
        self.calls.append(schema_name)
        usage_callback = kwargs.get("usage_callback")
        if usage_callback:
            usage_callback(
                {
                    "provider": "xai",
                    "model": kwargs.get("model", "grok-4.3"),
                    "response_id": f"test-{len(self.calls)}",
                    "input_tokens": 100,
                    "output_tokens": 25,
                    "reasoning_tokens": 5,
                    "cached_input_tokens": 10,
                    "total_tokens": 125,
                    "estimated_cost_usd": 0.000188,
                    "provider_reported_cost_usd": None,
                    "cost_source": "rate_card_estimate",
                }
            )
        payload = copy.deepcopy(self._EXTRA[schema_name])
        return json.loads(json.dumps(payload).replace("DOC", self.document_id))


def _scoped_project(tmp_path: Path, scopes: list[str]) -> tuple[Path, str]:
    project, document_id = _project(tmp_path)
    config_path = project / "source_files" / "onboarding_config.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    config["projectScopes"] = list(scopes)
    config["projectScope"] = scopes[0]
    config_path.write_text(json.dumps(config), encoding="utf-8")
    return project, document_id


def _run_through_phase5(tmp_path: Path, scopes: list[str]) -> tuple[EnsemblePipeline, ScopedFakeClient]:
    project, document_id = _scoped_project(tmp_path, scopes)
    client = ScopedFakeClient(document_id)
    pipeline = EnsemblePipeline(project, client=client, model="grok-4.3")
    pipeline.run(through_phase=5, auto_approve=True, approval_actor="test")
    return pipeline, client


def test_film_and_comic_project_runs_both_phase5_passes(tmp_path: Path) -> None:
    pipeline, client = _run_through_phase5(tmp_path, ["film", "comic"])
    plan = pipeline.phase5_plan

    assert "page_batch_schema" in client.calls
    assert "trailer_cut_schema" not in client.calls
    assert plan.scopes == ("film", "comic")
    assert [item.beat_id for item in plan.clips] == ["beat_light_lantern"]
    assert [page.page_id for page in plan.pages] == [
        "page_scene_observatory_arrival_01",
        "page_scene_observatory_arrival_02",
    ]

    graph = NarrativeGraphV5.model_validate_json(
        pipeline.graph_path.read_text(encoding="utf-8")
    )
    assert [page.page_id for page in graph.pages] == [page.page_id for page in plan.pages]
    # Multi-scope execution must not disturb the stored checkpoint contract.
    assert stamp_content_hash(graph).content_hash == graph.content_hash

    authoring = json.loads(
        (pipeline.project_dir / "reports" / "scope_authoring.json").read_text(encoding="utf-8")
    )
    assert "scene_observatory_arrival" in authoring["comic"]


def test_film_and_trailer_project_keeps_film_clips_and_records_selection(tmp_path: Path) -> None:
    pipeline, client = _run_through_phase5(tmp_path, ["film", "trailer"])
    plan = pipeline.phase5_plan

    assert "trailer_cut_schema" in client.calls
    assert "page_batch_schema" not in client.calls
    assert plan.scopes == ("film", "trailer")
    # The film base pass survives untouched; the trailer selection is additive.
    assert [item.beat_id for item in plan.clips] == ["beat_light_lantern"]
    assert [item.beat_id for item in plan.trailer_clips] == ["beat_light_lantern"] * 3

    authoring = json.loads(
        (pipeline.project_dir / "reports" / "scope_authoring.json").read_text(encoding="utf-8")
    )
    assert [slot["role"] for slot in authoring["trailer"]["slots"]] == [
        "hook",
        "escalation",
        "button",
    ]


def test_trailer_only_project_still_renders_only_the_cut(tmp_path: Path) -> None:
    pipeline, _client = _run_through_phase5(tmp_path, ["trailer"])
    plan = pipeline.phase5_plan

    assert plan.scopes == ("trailer",)
    # Without an active film pass the legacy behavior holds: only the
    # trailer_cut selection is planned for rendering.
    assert plan.clips == plan.trailer_clips
    assert [item.beat_id for item in plan.clips] == ["beat_light_lantern"] * 3


def test_comic_only_project_authors_pages_and_runtime_plans_no_clip_render(tmp_path: Path) -> None:
    pipeline, client = _run_through_phase5(tmp_path, ["comic"])
    plan = pipeline.phase5_plan

    assert "page_batch_schema" in client.calls
    assert plan.scopes == ("comic",)
    assert plan.pages
    # The film base clip plan always exists (comic pages cite its frames) …
    assert plan.clips
    # … but a comic-only project must not render video clips, and the video
    # R2V spike caveat must not surface on a pages-only deliverable.
    assert "multi-frame R2V cuts unverified; using per-frame subclip fallback" not in plan.blockers
    runtime = EnsembleMediaRuntime(
        pipeline, handler_factory=lambda name, **kwargs: None
    )
    render_plan = runtime._phase5_render_plan()
    assert render_plan.clips == ()
    assert render_plan.pages


def test_film_only_project_skips_scope_passes(tmp_path: Path) -> None:
    project, document_id = _project(tmp_path)
    client = ScopedFakeClient(document_id)
    pipeline = EnsemblePipeline(project, client=client, model="grok-4.3")
    pipeline.run(through_phase=5, auto_approve=True, approval_actor="test")
    plan = pipeline.phase5_plan

    assert "page_batch_schema" not in client.calls
    assert "trailer_cut_schema" not in client.calls
    assert plan.scopes == ("film",)
    assert plan.pages == ()
    assert plan.trailer_clips == ()


def test_build_phase5_plan_film_base_always_and_comic_pages_additive() -> None:
    multi = build_phase5_plan(
        _story_order_graph("film"),
        multi_frame_r2v_verified=False,
        scopes=("film", "comic"),
    )
    assert [item.beat_id for item in multi.clips] == [
        "beat_opening_first",
        "beat_opening_second",
        "beat_finale_only",
    ]
    assert multi.pages
    assert multi.scopes == ("film", "comic")

    # A comic-primary graph without an explicit scope list still carries the
    # film base clip superset (pages cite its frames) …
    comic = build_phase5_plan(_story_order_graph("comic"), multi_frame_r2v_verified=False)
    assert comic.pages
    assert comic.clips
    # … but none of it is payable: comic-only renders no clips, so spend
    # planning must skip the stage instead of pricing phantom video spend.
    assert stage_spend_required(_story_order_graph("comic"), "clips") is False
    with pytest.raises(SpendAuthorizationError, match="no payable items"):
        build_spend_plan(_story_order_graph("comic"), "clips")


# --- scope-aware clip spend ---------------------------------------------------


def test_film_clips_spend_still_prices_the_full_superset() -> None:
    spend = build_spend_plan(_story_order_graph("film"), "clips")
    assert list(spend.expected_items) == [
        "clip:beat_opening_first",
        "clip:beat_opening_second",
        "clip:beat_finale_only",
    ]
    assert stage_spend_required(_story_order_graph("film"), "clips") is True


def test_comic_only_gate_requires_no_clip_spend_via_onboarding_config(tmp_path: Path) -> None:
    source = tmp_path / "source_files"
    source.mkdir(parents=True)
    (source / "onboarding_config.json").write_text(
        json.dumps(
            {
                "storyEngine": "ensemble",
                "projectScope": "comic",
                "projectScopes": ["comic"],
            }
        ),
        encoding="utf-8",
    )
    graph = _story_order_graph("comic")
    # A comic ships neither clips nor frame images: it has no video
    # deliverable, and Story Atom's `pages` phase replaced beats and frames for
    # the scope, so each page is drawn whole rather than composed from
    # separately rendered panels. Both stages are skippable; the spend lands on
    # `pages` and on the entity references every scope needs.
    assert stage_spend_required(graph, "clips", project_dir=tmp_path) is False
    assert stage_spend_required(graph, "frames", project_dir=tmp_path) is False
    assert stage_spend_required(graph, "pages", project_dir=tmp_path) is True


def test_unusable_scope_authoring_falls_back_to_the_superset(tmp_path: Path) -> None:
    """An unreadable selection degrades to the film superset, never raises.

    `scoped_render_plan` read `authoring.get("trailer")` straight off whatever
    json.loads returned. Valid JSON that is not an object -- a bare list --
    therefore raised AttributeError in the middle of phase 5 instead of falling
    back, even though the gate in web/workspace_progress_v5.py already treats
    "no usable selection" as "render everything".
    """
    from pipeline.ensemble.media_plan import scoped_render_plan

    graph = _story_order_graph("trailer")
    (tmp_path / "reports").mkdir(parents=True)
    selection = tmp_path / "reports" / "scope_authoring.json"

    for payload in ("[]", '["beat_finale_only"]', "null", '"trailer"', "42"):
        selection.write_text(payload, encoding="utf-8")
        plan = scoped_render_plan(
            graph,
            multi_frame_r2v_verified=True,
            scopes=("trailer",),
            project_dir=tmp_path,
        )
        assert [item.beat_id for item in plan.clips] == [
            "beat_opening_first",
            "beat_opening_second",
            "beat_finale_only",
        ], f"{payload} must fall back to the full superset"
        assert plan.trailer_clips == ()

    # A usable selection still narrows, so the fallback has not swallowed it.
    selection.write_text(
        json.dumps({"slots": [{"order": 1, "role": "hook", "beat": "beat_finale_only"}]}),
        encoding="utf-8",
    )
    narrowed = scoped_render_plan(
        graph,
        multi_frame_r2v_verified=True,
        scopes=("trailer",),
        project_dir=tmp_path,
    )
    assert [item.beat_id for item in narrowed.clips] == ["beat_finale_only"]


def test_trailer_only_clips_spend_prices_exactly_the_cut(tmp_path: Path) -> None:
    graph = _story_order_graph("trailer")
    (tmp_path / "reports").mkdir(parents=True)
    (tmp_path / "reports" / "scope_authoring.json").write_text(
        json.dumps(
            {
                "slots": [
                    {"order": 1, "role": "hook", "beat": "beat_finale_only"},
                    {"order": 2, "role": "button", "beat": "beat_opening_first"},
                ]
            }
        ),
        encoding="utf-8",
    )
    spend = build_spend_plan(graph, "clips", scopes=("trailer",), project_dir=tmp_path)
    # Authored slot order, not story order — and never the 3-beat superset.
    assert list(spend.expected_items) == ["clip:beat_finale_only", "clip:beat_opening_first"]


class _StubPipeline:
    """Just enough EnsemblePipeline surface for EnsembleMediaRuntime."""

    def __init__(self, project_dir: Path, graph: NarrativeGraphV5, config: dict) -> None:
        self.project_dir = project_dir
        self.config = config
        self._stub_graph = graph

    def _graph(self) -> NarrativeGraphV5:
        return self._stub_graph

    def _save_graph(self, *, phase: int | None = None) -> None:
        return None


def test_render_clip_spend_accepts_gate_time_superset_authorization(tmp_path: Path) -> None:
    """The timeline gate authorizes clips before phase 5 authors the trailer
    cut, so its authorization prices the film superset; the runtime must
    accept it for the (strictly smaller) cut and persist the real plan."""
    graph = _story_order_graph("trailer")
    (tmp_path / "reports").mkdir(parents=True)
    (tmp_path / "reports" / "scope_authoring.json").write_text(
        json.dumps({"slots": [{"order": 1, "role": "hook", "beat": "beat_finale_only"}]}),
        encoding="utf-8",
    )
    runtime = EnsembleMediaRuntime(
        _StubPipeline(tmp_path, graph, {"projectScopes": ["trailer"]}),
        handler_factory=lambda name, **kwargs: None,
        require_spend=True,
    )
    with pytest.raises(SpendAuthorizationError):
        runtime._check_spend("clips")

    superset = build_spend_plan(graph, "clips", scopes=("trailer",))
    assert len(superset.expected_items) == 3
    authorize_spend_plan(
        tmp_path,
        superset,
        actor_id="00000000-0000-0000-0000-000000000001",
        max_usd=superset.estimated_max_usd,
        idempotency_key="timeline-gate",
    )
    runtime._check_spend("clips")
    persisted = json.loads(
        (tmp_path / "reports" / "media_plans" / "clips.json").read_text(encoding="utf-8")
    )
    assert persisted["expectedItems"] == ["clip:beat_finale_only"]


def test_comic_only_render_clips_requires_no_authorization_and_persists_no_plan(tmp_path: Path) -> None:
    pipeline, _client = _run_through_phase5(tmp_path, ["comic"])
    runtime = EnsembleMediaRuntime(
        pipeline, handler_factory=lambda name, **kwargs: None, require_spend=True
    )
    report = asyncio.run(runtime.render_clips())
    assert report.complete
    assert report.expected == []
    assert not (pipeline.project_dir / "reports" / "media_plans" / "clips.json").exists()
    assert not (pipeline.project_dir / "reports" / "media_spend_authorizations").exists()


# --- multi-scope final export -------------------------------------------------


def _mark_clips_complete(pipeline: EnsemblePipeline, runtime: EnsembleMediaRuntime) -> None:
    graph = pipeline._graph()
    plan = runtime._phase5_render_plan()
    for item in {clip.beat_id: clip for clip in (*plan.clips, *plan.trailer_clips)}.values():
        clip_id = f"clip_{item.beat_id}"
        if any(clip.clip_id == clip_id for clip in graph.video_clips):
            continue
        graph.video_clips.append(
            VideoClipNode(
                clip_id=clip_id,
                beat_id=item.beat_id,
                hero_frame_id=item.frame_ids[0],
                video_artifact_id=f"video/clips/{item.beat_id}.mp4",
                status="complete",
            )
        )
    pipeline._save_graph()


def _fake_export(calls: list[dict]) -> object:
    def fake(project_dir, *, project_id, ordered_clip_paths, variant="final"):
        calls.append({"variant": variant, "clips": [path.name for path in ordered_clip_paths]})
        return ExportResult(
            artifact_id=f"video/export/project_{project_id}_{variant}.mp4",
            content_hash="ab" * 32,
            size_bytes=1024,
            duration_seconds=2.0,
            video_codec="h264",
            audio_codec="aac",
            resolution="1280x720",
        )

    return fake


def _assert_stored_hash_stable(pipeline: EnsemblePipeline) -> None:
    stored = NarrativeGraphV5.model_validate_json(
        pipeline.graph_path.read_text(encoding="utf-8")
    )
    assert stamp_content_hash(stored).content_hash == stored.content_hash


def test_comic_primary_with_film_scope_exports_the_film_deliverable(tmp_path: Path, monkeypatch) -> None:
    pipeline, _client = _run_through_phase5(tmp_path, ["comic", "film"])
    assert pipeline._graph().project.scope == "comic"
    runtime = EnsembleMediaRuntime(pipeline, handler_factory=lambda name, **kwargs: None)
    _mark_clips_complete(pipeline, runtime)
    calls: list[dict] = []
    monkeypatch.setattr("pipeline.ensemble.export_runtime.export_ordered_clips", _fake_export(calls))

    report = asyncio.run(runtime.render_export())

    # The film MP4 ships; the comic deliverable fails LOUDLY because its pages
    # were never rendered — never a silent partial export.
    assert not report.complete
    assert report.completed == ["export:final"]
    assert report.failures == ["export:comic"]
    assert "missing rendered pages" in report.item_errors["export:comic"]
    exports = {node.export_id: node for node in pipeline._graph().exports}
    assert set(exports) == {"export_film"}
    assert exports["export_film"].scope == "film"
    assert [call["variant"] for call in calls] == ["final"]
    _assert_stored_hash_stable(pipeline)


def test_comic_primary_with_trailer_scope_exports_the_trailer_cut(tmp_path: Path, monkeypatch) -> None:
    pipeline, _client = _run_through_phase5(tmp_path, ["comic", "trailer"])
    assert pipeline._graph().project.scope == "comic"
    runtime = EnsembleMediaRuntime(pipeline, handler_factory=lambda name, **kwargs: None)
    _mark_clips_complete(pipeline, runtime)
    calls: list[dict] = []
    monkeypatch.setattr("pipeline.ensemble.export_runtime.export_ordered_clips", _fake_export(calls))

    report = asyncio.run(runtime.render_export())

    # Trailer MP4 ships; unrendered comic pages fail loudly (see film variant).
    assert not report.complete
    assert report.completed == ["export:final"]
    assert report.failures == ["export:comic"]
    exports = {node.export_id: node for node in pipeline._graph().exports}
    assert set(exports) == {"export_trailer"}
    assert exports["export_trailer"].scope == "trailer"
    _assert_stored_hash_stable(pipeline)


def test_film_and_trailer_project_exports_both_deliverables(tmp_path: Path, monkeypatch) -> None:
    pipeline, _client = _run_through_phase5(tmp_path, ["film", "trailer"])
    runtime = EnsembleMediaRuntime(pipeline, handler_factory=lambda name, **kwargs: None)
    _mark_clips_complete(pipeline, runtime)
    calls: list[dict] = []
    monkeypatch.setattr("pipeline.ensemble.export_runtime.export_ordered_clips", _fake_export(calls))

    report = asyncio.run(runtime.render_export())

    assert report.complete
    assert report.completed == ["export:final", "export:trailer"]
    # Distinct output names: the trailer never overwrites the film MP4.
    assert [call["variant"] for call in calls] == ["final", "trailer"]
    exports = {node.export_id: node for node in pipeline._graph().exports}
    assert set(exports) == {"export_film", "export_trailer"}
    assert exports["export_film"].scope == "film"
    assert exports["export_trailer"].scope == "trailer"
    # Trailer clip order follows the authored slot selection (deduped).
    assert exports["export_trailer"].ordered_clip_ids == ["clip_beat_light_lantern"]
    _assert_stored_hash_stable(pipeline)


def test_trailer_only_export_behavior_is_unchanged(tmp_path: Path, monkeypatch) -> None:
    pipeline, _client = _run_through_phase5(tmp_path, ["trailer"])
    runtime = EnsembleMediaRuntime(pipeline, handler_factory=lambda name, **kwargs: None)
    _mark_clips_complete(pipeline, runtime)
    calls: list[dict] = []
    monkeypatch.setattr("pipeline.ensemble.export_runtime.export_ordered_clips", _fake_export(calls))

    report = asyncio.run(runtime.render_export())

    assert report.complete
    assert report.completed == ["export:final"]
    assert [call["variant"] for call in calls] == ["final"]
    exports = {node.export_id: node for node in pipeline._graph().exports}
    assert set(exports) == {"export_trailer"}


def _write_production_state(
    project_dir: Path, rels: dict[str, str], statuses: dict[str, str] | None = None
) -> None:
    """Stamp real clip rows, and the mp4s they point at, on disk.

    Written as an actual file read by the real loader rather than a stubbed
    handle: the first version of this fix resolved through ``StoryAtomGraph``
    and was gated behind its ``ready`` flag, which needs a narrative-graph
    sandbox an export process does not have. A stub reported ready and the
    test passed while production still failed with the same ten clips.
    """
    marks = statuses or {}
    for rel in rels.values():
        target = project_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"\x00\x00\x00\x18ftypmp42")
    state = {
        "schema": "morpheus.production_state/v1",
        "artifacts": {
            cid: {
                "kind": "video",
                "package_kind": "clip",
                "status": marks.get(cid, "complete"),
                "video_artifact_id": rel,
            }
            for cid, rel in rels.items()
        },
    }
    path = project_dir / "graph" / "production_state.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state), encoding="utf-8")


def test_export_resolves_clips_when_the_story_atom_graph_holder_is_empty(
    tmp_path: Path, monkeypatch
) -> None:
    """Export must not depend on a store Story Atom projects never reload.

    Resume treats narrative_graph.v5.json as debris for a Story Atom project
    and rebuilds an empty in-memory holder, so `graph.video_clips` is [] in
    every fresh process -- and export always runs in one, as its own queue job.
    render_clips already tolerates this by accepting the file on disk; export
    did not, so it reported *every* clip missing on the live Sinatra film whose
    ten clips had all rendered and were sitting in production_state complete.
    """
    pipeline, _client = _run_through_phase5(tmp_path, ["film"])
    runtime = EnsembleMediaRuntime(pipeline, handler_factory=lambda name, **kwargs: None)
    _mark_clips_complete(pipeline, runtime)

    graph = pipeline._graph()
    rels = {clip.clip_id: clip.video_artifact_id for clip in graph.video_clips}
    assert rels, "fixture must have clips before we take them away"
    # Exactly what resume hands a Story Atom project.
    graph.video_clips = []
    _write_production_state(pipeline.project_dir, rels)
    calls: list[dict] = []
    monkeypatch.setattr(
        "pipeline.ensemble.export_runtime.export_ordered_clips", _fake_export(calls)
    )

    report = asyncio.run(runtime.render_export())

    assert report.complete, report.item_errors
    assert report.completed == ["export:final"]
    # The cut is assembled from the same artifacts, in the same authored order.
    exported = {node.export_id: node for node in pipeline._graph().exports}
    assert set(exported) == {"export_film"}
    assert calls and calls[0]["clips"] == [
        Path(rels[clip_id]).name for clip_id in exported["export_film"].ordered_clip_ids
    ]


def test_export_still_refuses_a_clip_production_state_holds_back(
    tmp_path: Path, monkeypatch
) -> None:
    """The fallback reads status, so dialogue review still blocks the cut.

    Falling back to production_state must not weaken the bar to "a file
    exists". A clip parked in dialogue review has an mp4 on disk and would
    otherwise be spliced silently into the deliverable.
    """
    pipeline, _client = _run_through_phase5(tmp_path, ["film"])
    runtime = EnsembleMediaRuntime(pipeline, handler_factory=lambda name, **kwargs: None)
    _mark_clips_complete(pipeline, runtime)

    graph = pipeline._graph()
    rels = {clip.clip_id: clip.video_artifact_id for clip in graph.video_clips}
    held = sorted(rels)[0]
    graph.video_clips = []
    _write_production_state(
        pipeline.project_dir, rels, statuses={held: "dialogue_check_failed"}
    )
    calls: list[dict] = []
    monkeypatch.setattr(
        "pipeline.ensemble.export_runtime.export_ordered_clips", _fake_export(calls)
    )

    report = asyncio.run(runtime.render_export())

    assert not report.complete
    assert report.failures == ["export:final"]
    assert held in report.item_errors["export:final"]
    assert not calls, "nothing may be assembled when a clip is held back"


def test_comic_only_export_without_rendered_pages_fails_loudly_with_no_spend(tmp_path: Path) -> None:
    pipeline, _client = _run_through_phase5(tmp_path, ["comic"])
    runtime = EnsembleMediaRuntime(
        pipeline, handler_factory=lambda name, **kwargs: None, require_spend=True
    )

    report = asyncio.run(runtime.render_export())

    # Comic-only now has a Stage 6 deliverable (pages zip + PDF); with no
    # rendered pages the export fails loudly and still never demands clip spend.
    assert not report.complete
    assert report.expected == ["export:comic"]
    assert report.failures == ["export:comic"]
    assert "missing rendered pages" in report.item_errors["export:comic"]
    assert pipeline._graph().exports == []
    assert not (pipeline.project_dir / "reports" / "media_plans" / "clips.json").exists()
