"""Morpheus edit quotes are computed, not authored by the model.

The regression these lock down: ``_plan_preview`` used to report
``estimated_cost_units`` straight from the LLM's operation payload,
``estimated_provider_calls`` defaulted to 1, and ``estimated_asset_count`` was
the length of the resolved-frame list rather than the downstream closure. A
cast edit that re-renders every frame the cast appears in could therefore be
approved as "1 call" at a price nothing had checked against the rate card.

Every assertion here ties a number in the form back to either the graph DAG or
core.financials, so a quote cannot drift from what the render gates authorize.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from core.financials import job_credits_billed
from pipeline.agent.edit_cost import (
    estimate_edit_cost,
    quote_edit,
    resolve_edit_scope,
)
from pipeline.ensemble.spec import PIPELINE_ENGINE
from pipeline.graph.v5.models import (
    BeatNode,
    CameraIntent,
    CastNode,
    DialogueLine,
    EntityState,
    EntityStateBinding,
    FrameNode,
    LocationNode,
    NarrativeGraphV5,
    PageNode,
    ProjectNode,
    PropNode,
    SceneNode,
    VideoClipNode,
    stamp_content_hash,
)

_CAMERA_ROLES = (
    "establishing",
    "wide_action",
    "medium_primary",
    "medium_secondary",
    "close_emotion",
    "detail_insert",
)


def build_graph() -> NarrativeGraphV5:
    """Six frames: 1-2 show Nova in 'rain_slicker', 3-4 Nova in 'dry_coat'.

    The split is the point — a state-scoped edit must reach two frames, not the
    four Nova appears in, and not the six in the project.
    """
    frames = []
    for index in range(1, 7):
        if index <= 2:
            visible, bound = ["cast_nova"], [
                EntityStateBinding(entity_id="cast_nova", state_id="rain_slicker")
            ]
        elif index <= 4:
            visible, bound = ["cast_nova"], [
                EntityStateBinding(entity_id="cast_nova", state_id="dry_coat")
            ]
        else:
            visible, bound = ["prop_lantern"], []
        frames.append(
            FrameNode(
                frame_id=f"frame_{index}",
                beat_id="beat_1",
                scene_id="scene_1",
                camera_ordinal=index,
                camera=CameraIntent(role=_CAMERA_ROLES[index - 1]),
                location_id="loc_atrium",
                visible_entity_ids=visible,
                bound_states=bound,
            )
        )
    return stamp_content_hash(
        NarrativeGraphV5(
            project=ProjectNode(
                project_id="project_1",
                title="Signal",
                pipeline_engine=PIPELINE_ENGINE,
                pipeline_spec_version="0.2.1",
            ),
            cast=[
                CastNode(
                    cast_id="cast_nova",
                    name="Nova",
                    states=[
                        EntityState(state_id="rain_slicker"),
                        EntityState(state_id="dry_coat"),
                    ],
                )
            ],
            props=[PropNode(prop_id="prop_lantern", name="Lantern")],
            locations=[LocationNode(location_id="loc_atrium", name="Atrium")],
            dialogue=[
                DialogueLine(dialogue_id="dlg_1", speaker_id="cast_nova", text="Here.")
            ],
            scenes=[
                SceneNode(
                    scene_id="scene_1",
                    ordinal=1,
                    title="Arrival",
                    cast_ids=["cast_nova"],
                    location_ids=["loc_atrium"],
                    prop_ids=["prop_lantern"],
                    dialogue_ids=["dlg_1"],
                )
            ],
            beats=[
                BeatNode(
                    beat_id="beat_1",
                    scene_id="scene_1",
                    ordinal=1,
                    location_id="loc_atrium",
                    initial_action="Nova enters.",
                    resolving_action="She finds the source.",
                    act={"status": "compiled", "lines": ["W: wait 1"]},
                )
            ],
            frames=frames,
            video_clips=[
                VideoClipNode(
                    clip_id="clip_beat_1", beat_id="beat_1", hero_frame_id="frame_1"
                )
            ],
            pages=[
                PageNode(page_id="page_1", beat_ids=["beat_1"], frame_ids=["frame_1"])
            ],
        )
    )


# ── scope expansion ───────────────────────────────────────────────────────


def test_cast_edit_reaches_every_frame_the_cast_appears_in() -> None:
    scope = resolve_edit_scope(build_graph(), kind="entity", target_id="cast_nova")

    # The trickle-down the form must show: four frames, not the one the user
    # happened to name.
    assert set(scope.frame_ids) == {"frame_1", "frame_2", "frame_3", "frame_4"}
    assert "cast_nova" in scope.entity_ids
    assert scope.narrowed_by_state is False


def test_cascade_mode_reaches_frames_the_character_is_absent_from() -> None:
    # plan_dirty walks entity -> scene -> beat -> act -> frame, so the
    # invalidation closure includes frames 5-6 (same beat, Nova not visible).
    # That width is right for the ledger and right for a "re-render the beat"
    # quote — it just must not be charged to a character swap.
    scope = resolve_edit_scope(
        build_graph(), kind="entity", target_id="cast_nova", mode="cascade"
    )

    assert set(scope.frame_ids) == {f"frame_{i}" for i in range(1, 7)}


def test_targeted_swap_is_cheaper_than_the_cascade_it_would_otherwise_bill() -> None:
    graph = build_graph()

    cascade = quote_edit(
        graph, kind="entity", target_id="cast_nova", mode="cascade", stages=["frames"]
    )
    targeted = quote_edit(
        graph, kind="entity", target_id="cast_nova", mode="targeted", stages=["frames"]
    )

    cascade_line = next(line for line in cascade.lines if line.stage == "frames")
    targeted_line = next(line for line in targeted.lines if line.stage == "frames")
    assert cascade_line.count == 6
    assert targeted_line.count == 4
    assert targeted.credits_billed < cascade.credits_billed


def test_state_tag_narrows_the_frame_set_to_that_state() -> None:
    scope = resolve_edit_scope(
        build_graph(), kind="entity", target_id="cast_nova", state_tag="rain_slicker"
    )

    assert set(scope.frame_ids) == {"frame_1", "frame_2"}
    assert scope.narrowed_by_state is True


def test_narrowing_re_derives_clips_and_pages_from_surviving_frames() -> None:
    # frame_1 is the clip's hero and the page's only frame, so a dry_coat edit
    # (frames 3-4) must drop both rather than inherit them from the wide
    # closure — otherwise the quote bills a clip re-render the run never does.
    scope = resolve_edit_scope(
        build_graph(), kind="entity", target_id="cast_nova", state_tag="dry_coat"
    )

    assert set(scope.frame_ids) == {"frame_3", "frame_4"}
    assert scope.clip_beat_ids == ()
    assert scope.page_ids == ()


def test_scene_filter_accepts_a_real_scene_id_not_just_a_beat_id() -> None:
    """v5 frames carry scene_id and beat_id as distinct fields.

    The legacy sweep's `scene_id` argument was beat-keyed, so filtering only on
    beat_id meant a caller passing an actual scene id priced zero frames and
    read it as "nothing to do" rather than "wrong key". A live project has 2
    scenes across 7 beats, so the two are not interchangeable.
    """
    graph = build_graph()

    by_beat = resolve_edit_scope(
        graph, kind="entity", target_id="cast_nova", scene_id="beat_1"
    )
    by_scene = resolve_edit_scope(
        graph, kind="entity", target_id="cast_nova", scene_id="scene_1"
    )

    assert by_beat.frame_ids, "beat-keyed filter must keep working"
    assert by_scene.frame_ids == by_beat.frame_ids
    # And a genuinely unknown key still narrows to nothing.
    assert resolve_edit_scope(
        graph, kind="entity", target_id="cast_nova", scene_id="scene_absent"
    ).frame_ids == ()


def test_state_tag_matching_nothing_yields_zero_frames_and_a_note() -> None:
    graph = build_graph()
    scope = resolve_edit_scope(
        graph, kind="entity", target_id="cast_nova", state_tag="spacesuit"
    )
    assert scope.frame_ids == ()

    estimate = estimate_edit_cost(graph, scope)
    # Never silently widen to the full entity: the user scoped this down on
    # purpose, and a full sweep is the expensive surprise.
    assert any("spacesuit" in note for note in estimate.notes)


def test_max_frames_defers_the_remainder_instead_of_hiding_it() -> None:
    scope = resolve_edit_scope(
        build_graph(), kind="entity", target_id="cast_nova", max_frames=2
    )

    assert len(scope.frame_ids) == 2
    assert len(scope.deferred_frame_ids) == 2

    estimate = estimate_edit_cost(build_graph(), scope)
    assert any("beyond the requested cap" in note for note in estimate.notes)


# ── pricing ───────────────────────────────────────────────────────────────


def test_frame_line_is_priced_from_the_rate_card_not_the_model() -> None:
    graph = build_graph()
    estimate = quote_edit(graph, kind="entity", target_id="cast_nova", stages=["frames"])

    frame_line = next(line for line in estimate.lines if line.stage == "frames")
    assert frame_line.count == 4
    # A real model id off the handler route, and a real per-unit price. The old
    # preview reported a bare integer the LLM chose.
    assert frame_line.model
    assert frame_line.unit_usd > 0
    assert frame_line.subtotal_usd == pytest.approx(
        frame_line.unit_usd * frame_line.count, rel=1e-6
    )
    assert estimate.total_usd > 0


def test_billed_credits_convert_once_per_stage_like_settlement_does() -> None:
    graph = build_graph()
    estimate = quote_edit(graph, kind="entity", target_id="cast_nova", stages=["frames"])
    line = next(item for item in estimate.lines if item.stage == "frames")

    # A stage render is ONE pipeline_job. list_job_unit_costs resolves it to
    # many usage rows and settle_credits_for_units sums their USD before a
    # single job_credits_billed call, so the ceiling and the 1-credit floor
    # land once for the stage — not once per image.
    assert line.credits_billed == job_credits_billed(line.subtotal_usd)
    assert line.credits_billed >= line.credits_exact


def test_cheap_lanes_are_not_over_quoted_by_a_per_item_floor() -> None:
    """The regression: flooring per item inflates sub-credit lanes enormously.

    At a $0.005 unit against a $0.10 credit, each image is 0.14 credits. Charging
    a 1-credit floor per image would quote 42 credits for work that settles at 6
    — the same class of error spend.py records as a 22x quote on a 64-frame
    comic.
    """
    per_item = 42 * job_credits_billed(0.005)
    once_per_stage = job_credits_billed(42 * 0.005)

    assert once_per_stage < per_item
    # And the module must use the settlement rule, not the inflated one.
    line = next(
        item
        for item in quote_edit(
            build_graph(), kind="entity", target_id="cast_nova", stages=["frames"]
        ).lines
        if item.stage == "frames"
    )
    assert line.credits_billed != line.count * job_credits_billed(line.unit_usd) or (
        job_credits_billed(line.unit_usd) * line.count
        == job_credits_billed(line.subtotal_usd)
    )


def test_a_narrower_state_edit_costs_strictly_less_than_the_whole_entity() -> None:
    graph = build_graph()

    whole = quote_edit(graph, kind="entity", target_id="cast_nova", stages=["frames"])
    scoped = quote_edit(
        graph,
        kind="entity",
        target_id="cast_nova",
        state_tag="rain_slicker",
        stages=["frames"],
    )

    # The headline reason the form exists: "swap only the rain slicker" must be
    # visibly cheaper than "change Nova everywhere".
    assert scoped.total_usd < whole.total_usd
    assert scoped.credits_billed < whole.credits_billed


# ── dry_run must not mutate and must not spend ────────────────────────────


def _direct_project(tmp_path: Path) -> Path:
    """A direct graph-v5 project on disk, with a reference image to edit."""
    source_dir = tmp_path / "source_files"
    source_dir.mkdir(parents=True, exist_ok=True)
    (source_dir / "onboarding_config.json").write_text(
        json.dumps({"pipelineEngine": PIPELINE_ENGINE}), encoding="utf-8"
    )
    graph_path = tmp_path / "graph" / "narrative_graph.v5.json"
    graph_path.parent.mkdir(parents=True, exist_ok=True)
    graph_path.write_text(build_graph().model_dump_json(indent=2), encoding="utf-8")
    return tmp_path


def test_dry_run_neither_patches_the_graph_nor_calls_the_render_api(
    tmp_path: Path, monkeypatch
) -> None:
    """The bug this locks: dry_run used to be checked four steps too late.

    A dry_run carrying `updates` or `reference_edit_prompt` would patch the
    node, mark the ledger dirty, and fire a paid /internal/edit-image call
    before it ever reached the check — so a preview both changed the project
    and charged for it.
    """
    import pipeline.llm.project_tools as project_tools

    project = _direct_project(tmp_path)
    before = (project / "graph" / "narrative_graph.v5.json").read_text(encoding="utf-8")

    calls: list[str] = []

    def _explode(path, payload, timeout=None):  # noqa: ANN001
        calls.append(path)
        raise AssertionError(f"dry_run must not call the render API (hit {path})")

    monkeypatch.setattr(project_tools, "_post_internal_api", _explode, raising=False)

    executor = project_tools.make_project_tool_executor(
        project_root=project,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd() / "pipeline" / "agent" / "skills",
    )
    report = json.loads(
        executor(
            "update_entity_reference_and_propagate",
            json.dumps(
                {
                    "entity_kind": "cast",
                    "entity_id": "cast_nova",
                    "updates": {"name": "Nova Prime"},
                    "reference_edit_prompt": "change the slicker to orange",
                    "dry_run": True,
                }
            ),
        )
    )

    assert calls == []
    assert report["mutated"] is False
    assert report["propagated"] is False
    # Byte-identical: no patch, no dirty record, no re-stamped content hash.
    assert (project / "graph" / "narrative_graph.v5.json").read_text(encoding="utf-8") == before
    # And it still answers the question it was asked.
    assert set(report["frames_matched"]) == {"frame_1", "frame_2", "frame_3", "frame_4"}
    assert report["cost"]["credits_billed"] >= 1


def test_execution_scope_cannot_widen_past_the_previewed_scope(tmp_path: Path) -> None:
    """Approve one scope, pay for that scope — not a wider one.

    `mark_dirty` in the propagate tool's step 1 writes the full
    entity -> scene -> beat -> act -> frame cascade, stamping
    source_id=<entity> on every frame in the entity's beats including frames the
    entity is not visible in. The scope resolver's ledger branch matched on that
    provenance alone, so a dry_run quoting 4 targeted frames became a 6-frame
    sweep the moment a node patch seeded the records. The user approved one
    number and was billed against another.
    """
    import pipeline.llm.project_tools as project_tools
    from pipeline.graph.v5.models import DirtyRecord

    graph = build_graph()
    # Exactly what a node patch leaves behind: the whole cascade, all sourced
    # to the entity, including frames 5-6 where Nova never appears.
    graph.dirty = [
        DirtyRecord(
            kind="frame", target_id=f"frame_{i}", reason="edit", source_id="cast_nova"
        )
        for i in range(1, 7)
    ]
    source_dir = tmp_path / "source_files"
    source_dir.mkdir(parents=True, exist_ok=True)
    (source_dir / "onboarding_config.json").write_text(
        json.dumps({"pipelineEngine": PIPELINE_ENGINE}), encoding="utf-8"
    )
    graph_path = tmp_path / "graph" / "narrative_graph.v5.json"
    graph_path.parent.mkdir(parents=True, exist_ok=True)
    graph_path.write_text(
        stamp_content_hash(graph).model_dump_json(indent=2), encoding="utf-8"
    )

    executor = project_tools.make_project_tool_executor(
        project_root=tmp_path,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd() / "pipeline" / "agent" / "skills",
    )
    report = json.loads(
        executor(
            "update_entity_reference_and_propagate",
            json.dumps(
                {"entity_kind": "cast", "entity_id": "cast_nova", "dry_run": True}
            ),
        )
    )

    # Ledger is the scope source here, but visibility still bounds it.
    assert report["frame_scope_source"] == "graph_dirty_records"
    assert set(report["frames_planned"]) == {"frame_1", "frame_2", "frame_3", "frame_4"}
    assert "frame_5" not in report["frames_matched"]
    assert "frame_6" not in report["frames_matched"]


def test_dry_run_cost_matches_a_standalone_quote(tmp_path: Path) -> None:
    import pipeline.llm.project_tools as project_tools

    project = _direct_project(tmp_path)
    executor = project_tools.make_project_tool_executor(
        project_root=project,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd() / "pipeline" / "agent" / "skills",
    )
    report = json.loads(
        executor(
            "update_entity_reference_and_propagate",
            json.dumps(
                {"entity_kind": "cast", "entity_id": "cast_nova", "dry_run": True}
            ),
        )
    )
    quote = json.loads(
        executor(
            "estimate_edit_cost",
            json.dumps({"node_kind": "entity", "node_id": "cast_nova"}),
        )
    )

    # The preview and the quote tool must agree, or the user approves one
    # number and is billed against another.
    assert quote["available"] is True
    assert report["cost"]["credits_billed"] == quote["credits_billed"]
    assert report["cost"]["affected"]["frames"] == quote["affected"]["frames"]


def test_estimate_edit_cost_is_available_without_mutation_rights() -> None:
    from pipeline.llm.project_tools import build_project_tools

    names = {tool["name"] for tool in build_project_tools(allow_mutations=False)}

    # Suggest mode proposes work it cannot perform; if it cannot price that
    # work either, the model fills the gap by inventing a number.
    assert "estimate_edit_cost" in names
    assert "plan_commit" not in names


def test_form_payload_carries_affected_ids_and_both_credit_figures() -> None:
    form = quote_edit(build_graph(), kind="entity", target_id="cast_nova").to_form()

    assert form["kind"] == "morpheus_edit_cost"
    assert form["target"]["id"] == "cast_nova"
    assert len(form["affected"]["frames"]) == 4
    assert form["affected"]["total_nodes"] >= 4
    assert form["credits_billed"] >= 1
    assert form["credits_exact"] > 0
    assert form["lines"], "a costed form with no line items is not a quote"
