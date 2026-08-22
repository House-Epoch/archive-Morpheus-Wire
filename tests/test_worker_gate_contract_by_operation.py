"""The worker success contract must grade a job by what it was asked to do.

`script_generation` is spawned with target_phase=5 (web/sidecar_app.py) but
authors beats and renders nothing -- `RENDER_BY_OPERATION["script_generation"]
is None`, gate contract `resume_phase=3`. Grading it against the phase-5
`frames_rendered` contract failed every first script-authoring run: subprocess
exits 0, 105 beats land, job goes `error`. Seen on both the broken 2026-07-27
project and the working 2026-07-26 one.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pipeline.ensemble.spec import PIPELINE_ENGINE
from pipeline.graph.v5.models import (
    BeatNode,
    CastNode,
    LocationNode,
    NarrativeGraphV5,
    ProjectNode,
    SceneNode,
    stamp_content_hash,
)
from workers.supabase_pipeline_worker import _gate_fact_success_contract_issues


def _project(tmp_path: Path, *, act_status: str = "compiled") -> Path:
    project_dir = tmp_path / "project_1"
    source_dir = project_dir / "source_files"
    source_dir.mkdir(parents=True, exist_ok=True)
    (source_dir / "onboarding_config.json").write_text(
        json.dumps(
            {
                "pipelineEngine": PIPELINE_ENGINE,
                # These fixtures exercise the graph-v5 contract path only.
                "storyEngine": "ensemble",
            }
        ),
        encoding="utf-8",
    )
    graph = stamp_content_hash(
        NarrativeGraphV5(
            project=ProjectNode(
                project_id="project_1",
                title="Signal",
                pipeline_engine=PIPELINE_ENGINE,
                pipeline_spec_version="0.2.1",
            ),
            cast=[CastNode(cast_id="cast_nova", name="Nova")],
            locations=[LocationNode(location_id="loc_atrium", name="Atrium")],
            scenes=[
                SceneNode(
                    scene_id="scene_1",
                    ordinal=1,
                    title="Arrival",
                    cast_ids=["cast_nova"],
                    location_ids=["loc_atrium"],
                )
            ],
            beats=[
                BeatNode(
                    beat_id="beat_1",
                    scene_id="scene_1",
                    ordinal=1,
                    location_id="loc_atrium",
                    initial_action="Nova enters the atrium.",
                    resolving_action="She finds the source.",
                    act={"status": act_status, "lines": ["W: wait 1"]},
                )
            ],
            # No frames: exactly the state a successful script_generation run
            # leaves behind, and what made the phase-5 contract unsatisfiable.
            frames=[],
        )
    )
    graph_dir = project_dir / "graph"
    graph_dir.mkdir(parents=True, exist_ok=True)
    (graph_dir / "narrative_graph.v5.json").write_text(
        graph.model_dump_json(indent=2), encoding="utf-8"
    )
    return project_dir


def _issues(project_dir: Path, **kwargs: Any) -> list[str]:
    return _gate_fact_success_contract_issues(project_dir, 5, **kwargs)


def test_script_generation_at_target5_is_graded_on_beats_not_frames(tmp_path: Path) -> None:
    project_dir = _project(tmp_path)

    assert _issues(project_dir, operation="script_generation") == []


def test_frame_generation_at_target5_still_requires_frames_rendered(tmp_path: Path) -> None:
    """The stamp-loss wedge this contract was written to catch must stay caught."""
    project_dir = _project(tmp_path)

    issues = _issues(project_dir, operation="frame_generation")

    assert issues and "frames_rendered" in issues[0]


def test_script_generation_still_fails_when_no_act_compiled(tmp_path: Path) -> None:
    """Operation-aware does not mean unguarded -- a script job that authored
    nothing usable must still fail, just against the right fact."""
    project_dir = _project(tmp_path, act_status="pending")

    issues = _issues(project_dir, operation="script_generation")

    assert issues and "beats_compiled" in issues[0]


def test_a_row_with_no_operation_keeps_the_target_phase_contract(tmp_path: Path) -> None:
    """Legacy queue rows enqueued without an operation are graded as before."""
    project_dir = _project(tmp_path)

    issues = _issues(project_dir)

    assert issues and "frames_rendered" in issues[0]


def test_an_unrecognised_operation_falls_back_to_the_target_phase(tmp_path: Path) -> None:
    project_dir = _project(tmp_path)

    issues = _issues(project_dir, operation="some_future_job")

    assert issues and "frames_rendered" in issues[0]


def test_comic_outline_movements_do_not_satisfy_script_generation_contract(
    tmp_path: Path,
) -> None:
    project_dir = tmp_path / "comic"
    graph_dir = project_dir / "story_atom" / "sa_comic" / "graph"
    graph_dir.mkdir(parents=True)
    source_dir = project_dir / "source_files"
    source_dir.mkdir(parents=True)
    (source_dir / "onboarding_config.json").write_text(
        json.dumps({"projectScope": "comic", "projectScopes": ["comic"]}),
        encoding="utf-8",
    )
    graph_path = graph_dir / "project_graph.json"
    graph_path.write_text(
        json.dumps(
            {
                "schema": "storyatom.graph/v1.5",
                "nodes": [
                    {
                        "cid": "mov_chr_0001_0001",
                        "fields": {"action": "A hand reaches for the flowers."},
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    issues = _issues(project_dir, operation="script_generation")
    assert issues and "beats_compiled" in issues[0]

    graph_path.write_text(
        json.dumps(
            {
                "schema": "storyatom.graph/v1.5",
                "nodes": [
                    {"cid": "page_0001", "fields": {"number": 1}},
                    {
                        "cid": "panel_0001",
                        "fields": {"page_id": "page_0001", "delivery_order": 1},
                    },
                ],
            }
        ),
        encoding="utf-8",
    )

    assert _issues(project_dir, operation="script_generation") == []


def test_empty_story_atom_package_never_falls_through_to_absent_v5(
    tmp_path: Path,
) -> None:
    project_dir = tmp_path / "comic"
    graph_dir = project_dir / "story_atom" / "sa_comic" / "graph"
    graph_dir.mkdir(parents=True)
    source_dir = project_dir / "source_files"
    source_dir.mkdir(parents=True)
    (source_dir / "onboarding_config.json").write_text(
        json.dumps({"projectScope": "comic", "projectScopes": ["comic"]}),
        encoding="utf-8",
    )
    (graph_dir / "project_graph.json").write_text(
        json.dumps({"format": "storyatom.graph/v1.5", "nodes": []}),
        encoding="utf-8",
    )

    issues = _issues(project_dir, operation="script_generation")

    assert issues
    assert "Story Atom authored package" in issues[0]
    assert "cannot complete" in issues[0]


def test_native_gate_failure_names_the_unresolved_units(monkeypatch) -> None:
    # "deliverable_lanes is still false" told the operator nothing while the
    # real cause was seven clips authored outside the 2..10s renderer window
    # (live 2026-08-19). The failure text must carry the recovery detail.
    import pipeline.storyatom.recovery as recovery_module
    from workers.supabase_pipeline_worker import _native_gate_unresolved_context

    monkeypatch.setattr(
        recovery_module,
        "reconcile_storyatom_production",
        lambda _project_dir, graph=None: {
            "clips": {
                "missing": [],
                "failed": [],
                "stale": [],
                "blocked": [
                    "clip_scene_0002_0001",
                    "clip_scene_0003_phone_call",
                ],
                "details": {
                    "decisions": [
                        {
                            "packageId": "clip_scene_0002_0001",
                            "detail": (
                                "clip_authored_renderer_contract_invalid: clip "
                                "duration_s 14 is outside Story Atom window 2..10"
                            ),
                        },
                        {
                            "packageId": "clip_scene_0003_phone_call",
                            "detail": (
                                "clip_authored_renderer_contract_invalid: clip "
                                "duration_s 12 is outside Story Atom window 2..10"
                            ),
                        },
                    ]
                },
            },
            "pages": {"missing": [], "failed": [], "stale": [], "blocked": []},
        },
    )

    context = _native_gate_unresolved_context(
        Path("unused"), object(), "deliverable_lanes"
    )

    assert "clip_scene_0002_0001" in context
    assert "duration_s 14 is outside Story Atom window 2..10" in context
    assert "clip_scene_0003_phone_call" in context


def test_native_gate_context_is_best_effort(monkeypatch) -> None:
    import pipeline.storyatom.recovery as recovery_module
    from workers.supabase_pipeline_worker import _native_gate_unresolved_context

    def _boom(*_args: Any, **_kwargs: Any) -> dict:
        raise RuntimeError("recovery unavailable")

    monkeypatch.setattr(recovery_module, "reconcile_storyatom_production", _boom)
    assert _native_gate_unresolved_context(Path("unused"), object(), "deliverable_lanes") == ""
    # Facts without a lane map stay silent rather than recomputing recovery.
    assert _native_gate_unresolved_context(Path("unused"), object(), "beats_compiled") == ""
