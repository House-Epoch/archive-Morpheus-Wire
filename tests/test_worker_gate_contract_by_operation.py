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
from types import SimpleNamespace
from pathlib import Path
from typing import Any

from pipeline.ensemble.spec import PIPELINE_ENGINE
from workers.supabase_pipeline_worker import _gate_fact_success_contract_issues
import pytest


def _issues(project_dir: Path, **kwargs: Any) -> list[str]:
    return _gate_fact_success_contract_issues(project_dir, 5, **kwargs)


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


@pytest.mark.parametrize('scopes,frames,pages,passes', [
    (['film', 'comic'], False, True, False),
    (['film', 'comic'], True, False, False),
    (['film', 'comic'], True, True, True),
    (['film'], False, True, False),
    (['film'], True, False, True),
    (['comic'], False, True, True),
])
def test_frame_terminal_contract_requires_each_configured_scope(
    tmp_path, monkeypatch, scopes, frames, pages, passes,
):
    import pipeline.storyatom.graph_handle as graph_module
    import workers.supabase_pipeline_worker as worker
    source = tmp_path / 'source_files'
    source.mkdir()
    (source / 'onboarding_config.json').write_text(json.dumps({
        'projectScope': scopes[0], 'projectScopes': scopes}), encoding='utf-8')
    facts = {'references_complete': True, 'beats_compiled': True,
        'frames_rendered': frames, 'has_pages': pages,
        'clips_complete': False, 'pages_rendered': False}
    monkeypatch.setattr(graph_module, 'open_story_atom_graph', lambda _path:
        SimpleNamespace(ready=True, gate_facts=lambda: facts))
    monkeypatch.setattr(worker, '_native_gate_unresolved_context', lambda *_args: '')
    issues = _issues(tmp_path, operation='frame_generation')
    assert (not issues) is passes
