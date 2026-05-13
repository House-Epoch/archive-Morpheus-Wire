from __future__ import annotations

from typing import Any

from pipeline.phase6_video_planning import (
    VideoBundlePlanningContext,
    load_rep_manifest_context,
    plan_phase6_video_bundles,
)


def _context(**overrides) -> VideoBundlePlanningContext:
    values = {
        "build_video_push_judge_contexts": lambda graph, project_dir, frame_ids: [],
        "judge_rep_video_push_boundaries": lambda contexts, project_dir: {"status": "skipped:test", "decisions": []},
        "plan_video_prompt_bundles": lambda graph, project_dir, *, visual_push_decisions, dry_run: [],
        "merge_existing_video_bundle_prompts": lambda project_dir, bundles: 0,
        "refine_rep_video_bundle_prompt": lambda bundle, project_dir: bundle,
        "write_video_prompt_bundles": lambda project_dir, bundles: None,
        "run_async": lambda value: value,
        "log": lambda message: None,
        "log_warn": lambda message: None,
    }
    values.update(overrides)
    return VideoBundlePlanningContext(**values)


def test_load_rep_manifest_context_truncates_to_configured_limit(tmp_path) -> None:
    manifest = tmp_path / "project_manifest.json"
    manifest.write_text("abcdef", encoding="utf-8")

    assert load_rep_manifest_context(manifest, max_context_chars=3, log_warn=lambda message: None) == (
        "abc\n...[truncated 3 chars for phase-6 REP video prompt context]"
    )


def test_plan_phase6_video_bundles_returns_defaults_without_graph(tmp_path) -> None:
    result = plan_phase6_video_bundles(
        None,
        tmp_path,
        ["f_001"],
        context=_context(),
        refine_enabled=True,
        judge_enabled=True,
        dry_run=False,
    )

    assert result.video_bundles == []
    assert result.bundle_by_frame == {}
    assert result.bundle_anchor_by_id == {}
    assert result.bundle_clip_rel_by_id == {}
    assert result.visual_push_report == {"status": "skipped:no_graph", "decisions": []}


def test_plan_phase6_video_bundles_runs_judge_refines_writes_and_builds_maps(tmp_path) -> None:
    graph = object()
    calls: list[tuple[str, Any]] = []
    logs: list[str] = []
    writes: list[list[dict[str, Any]]] = []

    def build_contexts(graph_arg, project_dir, frame_ids):
        calls.append(("build", (graph_arg, project_dir, frame_ids)))
        return [{"image_exists": True}, {"image_exists": True}]

    def judge(contexts, project_dir):
        calls.append(("judge", contexts))
        return {"status": "ok", "decisions": [{"from": "f_001", "to": "f_002"}]}

    def planner(graph_arg, project_dir, *, visual_push_decisions, dry_run):
        calls.append(("plan", (visual_push_decisions, dry_run)))
        return [{"bundle_id": "bundle_001", "frame_ids": ["f_001", "f_002"]}]

    def refine(bundle, project_dir):
        calls.append(("refine", dict(bundle)))
        return {**bundle, "video_bundle_prompt": "refined"}

    def write(project_dir, bundles):
        writes.append([dict(bundle) for bundle in bundles])

    result = plan_phase6_video_bundles(
        graph,
        tmp_path,
        ["f_001", "f_002"],
        context=_context(
            build_video_push_judge_contexts=build_contexts,
            judge_rep_video_push_boundaries=judge,
            plan_video_prompt_bundles=planner,
            merge_existing_video_bundle_prompts=lambda project_dir, bundles: 1,
            refine_rep_video_bundle_prompt=refine,
            write_video_prompt_bundles=write,
            log=logs.append,
        ),
        refine_enabled=True,
        judge_enabled=True,
        dry_run=False,
    )

    assert result.visual_push_report == {"status": "ok", "decisions": [{"from": "f_001", "to": "f_002"}]}
    assert result.video_bundles == [{"bundle_id": "bundle_001", "frame_ids": ["f_001", "f_002"], "video_bundle_prompt": "refined"}]
    assert result.bundle_anchor_by_id == {"bundle_001": "f_001"}
    assert result.bundle_clip_rel_by_id == {"bundle_001": "video/clips/bundles/bundle_001.mp4"}
    assert result.bundle_by_frame["f_001"] is result.video_bundles[0]
    assert result.bundle_by_frame["f_002"] is result.video_bundles[0]
    assert writes == [result.video_bundles]
    assert logs == [
        "REP visual push judge: ok (1 adjacent decision(s))",
        "Reused 1 video bundle prompt checkpoint(s)",
        "Video bundles planned: 1 total, 1 multi-frame push(es)",
    ]
    assert [call[0] for call in calls] == ["build", "judge", "plan", "refine"]


def test_plan_phase6_video_bundles_marks_missing_prompt_when_refine_disabled(tmp_path) -> None:
    bundle = {"bundle_id": "bundle_002", "frame_ids": ["f_003"], "video_bundle_prompt": ""}

    result = plan_phase6_video_bundles(
        object(),
        tmp_path,
        ["f_003"],
        context=_context(
            plan_video_prompt_bundles=lambda graph, project_dir, *, visual_push_decisions, dry_run: [bundle],
        ),
        refine_enabled=False,
        judge_enabled=True,
        dry_run=False,
    )

    assert result.visual_push_report == {"status": "skipped:no_api_key", "decisions": []}
    assert result.video_bundles[0]["video_bundle_prompt_status"] == "skipped:no_api_key"
