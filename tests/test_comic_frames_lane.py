"""A comic's phase 5 authors panels; it renders no frame images.

Phase 5 does two things and only one of them is universal. Every scope
*authors* frames -- the shot/panel records Story Atom writes to
``graph/frames.json``. Only a frame-rendering scope then draws each one as an
image: ``MediaRuntime.render_frames`` returns early for a comic-only mix
because a comic's render unit is the whole page, composed from the panel prose.

Three places treated the frame lane as universal, and each one refused a comic:

* ``POST /approve`` at the script gate always authorized ``frames`` spend, so
  ``build_spend_plan`` raised "frames plan has no payable items" and the route
  409'd. PR #280 added this skip to ``GET /media-spend-plans/{stage}``, which
  the Studio calls best-effort inside a try/catch -- the approve that actually
  refuses was never unblocked.
* ``job_spend_plans`` always priced ``frames`` for ``frame_generation``, so the
  job could not even be spawned ("Cannot price the complete frame_generation
  plan").
* ``_graph_facts`` required an ``image_artifact_id`` on every authored frame,
  so ``frames_rendered`` was unreachable for a comic: the job failed its own
  gate contract, ``ensemble_next_operation`` re-queued it forever, and the
  ladder could never reach the timeline gate.

Live on 2026-08-04, `Interknotted ep 1` sat at Script Approval with 30 pages,
30 beats, and 0 frames on the graph -- every Accept refused, and no page could
ever be drawn.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

import web.sidecar_app as server
from pipeline.ensemble.spend import (
    SpendAuthorizationError,
    build_spend_plan,
    job_spend_ceiling_usd,
    job_spend_plans,
)
from pipeline.graph.v5.models import NarrativeGraphV5, ProjectNode
from web.workspace_progress_v5 import _graph_facts, ensemble_next_operation


FIXTURE = (
    Path(__file__).resolve().parent / "fixtures" / "graph_v5" / "smoke_project_graph.v5.json"
)


def _graph(scope: str) -> NarrativeGraphV5:
    graph = NarrativeGraphV5.model_validate_json(FIXTURE.read_text(encoding="utf-8"))
    return graph.model_copy(
        update={"project": graph.project.model_copy(update={"scope": scope})}
    )


def _project(tmp_path: Path, scope: str) -> Path:
    (tmp_path / "graph").mkdir(parents=True, exist_ok=True)
    (tmp_path / "graph" / "narrative_graph.v5.json").write_text(
        _graph(scope).model_dump_json(), encoding="utf-8"
    )
    (tmp_path / "source_files").mkdir(parents=True, exist_ok=True)
    (tmp_path / "source_files" / "onboarding_config.json").write_text(
        json.dumps({"projectScope": scope, "projectScopes": [scope]}), encoding="utf-8"
    )
    return tmp_path


def _story_atom_comic_with_empty_v5(tmp_path: Path) -> tuple[Path, NarrativeGraphV5]:
    """Reproduce the 2026-08-11 live graph split exactly where it matters."""
    project_dir = tmp_path / "comic_story_atom_truth"
    empty_v5 = NarrativeGraphV5(
        project=ProjectNode(
            project_id=project_dir.name,
            title="Story Atom Comic",
            scope="comic",
        )
    )
    graph_dir = project_dir / "graph"
    graph_dir.mkdir(parents=True, exist_ok=True)
    (graph_dir / "narrative_graph.v5.json").write_text(
        empty_v5.model_dump_json(), encoding="utf-8"
    )
    source_dir = project_dir / "source_files"
    source_dir.mkdir(parents=True, exist_ok=True)
    (source_dir / "onboarding_config.json").write_text(
        json.dumps(
            {
                "projectScope": "comic",
                "projectScopes": ["comic"],
                "pipelineEngine": "ensemble_v0_2_1",
            }
        ),
        encoding="utf-8",
    )

    nodes = [
        *(
            {"cid": f"cast_{index}", "fields": {"name": f"Cast {index}"}}
            for index in range(1, 3)
        ),
        *(
            {"cid": f"loc_{index}", "fields": {"name": f"Location {index}"}}
            for index in range(1, 6)
        ),
        *(
            {"cid": f"prop_{index}", "fields": {"name": f"Prop {index}"}}
            for index in range(1, 4)
        ),
    ]
    sa_graph_dir = project_dir / "story_atom" / "sw_test" / "graph"
    sa_graph_dir.mkdir(parents=True, exist_ok=True)
    payload = {"schema": "storyatom.graph/v1.5", "nodes": nodes}
    for name in ("project_graph.json", "project_graph.comic.json"):
        (sa_graph_dir / name).write_text(json.dumps(payload), encoding="utf-8")
    return project_dir, empty_v5


def _facts_graph(scope: str, *, frames: int, stamped: bool) -> dict:
    """The live shape: authored panels carrying no image stamp.

    A comic's phase-5 lane is graded on pages, not frames (see
    tests/test_comic_phase5_gates_on_pages.py), so the panels are wired onto a
    page here — authoring panels and leaving every page empty is the wedged
    state, not the finished one.
    """
    payload = json.loads(_graph(scope).model_dump_json())
    payload["frames"] = [
        {**frame, "image_artifact_id": f"frames/{frame['frame_id']}.png" if stamped else ""}
        for frame in payload["frames"][:frames]
    ]
    payload["pages"] = [
        {
            "page_id": "page_001",
            "scene_id": payload["scenes"][0]["scene_id"],
            "number": 1,
            "beat_ids": [payload["beats"][0]["beat_id"]],
            "frame_ids": [frame["frame_id"] for frame in payload["frames"]],
            "dialogue_map": [],
            "render_status": "pending",
            "media_artifact_id": "",
            "onomatopoeia_cues": [],
        }
    ] if frames else []
    return payload


# ── the script gate ────────────────────────────────────────────────────────


def _run_script_gate(tmp_path: Path, scope: str, monkeypatch) -> list[str]:
    """Approve the script gate and return the stages it authorized spend for."""
    project_dir = _project(tmp_path, scope)
    charged: list[str] = []

    async def _record(_project_dir, stage, *, gate_name, only=None, defer_authoring_binding=False):
        charged.append(stage)

    async def _noop_async(*_args, **_kwargs):
        return None

    monkeypatch.setattr(server, "_assert_project", lambda _pid: project_dir)
    monkeypatch.setattr(server, "_workspace_state", lambda: {})
    monkeypatch.setattr(server, "_authorize_paid_stage_spend", _record)
    monkeypatch.setattr(server, "_apply_gate_approval", lambda _state, _gate: {})
    monkeypatch.setattr(server, "_sync_checkpoint_state_to_supabase", _noop_async)
    monkeypatch.setattr(server, "_spawn_pipeline_phase_job", _noop_async)
    monkeypatch.setattr(server, "_pipeline_spawn_kwargs", lambda *_a, **_k: {})
    monkeypatch.setattr(server, "_workspace_snapshot_async", _noop_async)

    asyncio.run(server._continue_workflow_gate("p", "script"))
    return charged


def test_the_script_gate_does_not_charge_a_comic_for_frames(tmp_path, monkeypatch) -> None:
    # The live refusal: authorizing this stage raises, and the approve route
    # turns that into a 409 the Studio shows as a failed Accept.
    assert _run_script_gate(tmp_path, "comic", monkeypatch) == []


@pytest.mark.parametrize("scope", ["film", "short_story", "trailer"])
def test_a_frame_rendering_scope_is_still_charged_at_the_script_gate(
    tmp_path, monkeypatch, scope: str
) -> None:
    # The skip must be narrow: the gate is what authorizes the frame render,
    # so every scope that renders frames must still pay here.
    assert _run_script_gate(tmp_path, scope, monkeypatch) == ["frames"]


# ── spawning the job ───────────────────────────────────────────────────────


def test_building_a_comic_frames_plan_really_does_raise(tmp_path) -> None:
    # The precondition both skips exist for. Without it the tests below could
    # pass for the wrong reason.
    project_dir = _project(tmp_path, "comic")
    with pytest.raises(SpendAuthorizationError, match="frames plan has no payable items"):
        build_spend_plan(_graph("comic"), "frames", project_dir=project_dir)


def test_a_comic_frame_generation_job_prices_nothing(tmp_path) -> None:
    project_dir = _project(tmp_path, "comic")
    assert job_spend_plans(_graph("comic"), "frame_generation", project_dir=project_dir) == ()


def test_a_comic_frame_render_skips_spend_instead_of_failing_the_job(tmp_path) -> None:
    # The HTTP plan route already skipped; the worker called build_spend_plan
    # directly and wrote an error row (live 2026-08-12 comic_test).
    from types import SimpleNamespace

    from pipeline.ensemble.media_runtime import EnsembleMediaRuntime

    project_dir = _project(tmp_path, "comic")
    graph = _graph("comic")
    runtime = EnsembleMediaRuntime(
        SimpleNamespace(
            project_dir=project_dir,
            config={"projectScope": "comic", "projectScopes": ["comic"]},
            _graph=lambda: graph,
        ),
        require_spend=True,
    )
    runtime._check_spend("frames")


def test_a_film_frame_generation_job_is_still_priced(tmp_path) -> None:
    project_dir = _project(tmp_path, "film")
    plans = job_spend_plans(_graph("film"), "frame_generation", project_dir=project_dir)
    assert [plan.stage for plan in plans] == ["frames"]
    assert plans[0].estimated_max_usd > 0


def test_empty_v5_comic_prices_story_atom_references_and_spawns_reference_build(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """The live comic failure: authored entities must beat an empty v5 copy."""
    from pipeline.storyatom.graph_handle import open_story_atom_graph

    project_dir, empty_v5 = _story_atom_comic_with_empty_v5(tmp_path)
    assert not empty_v5.cast and not empty_v5.locations and not empty_v5.props
    counts = open_story_atom_graph(project_dir).counts()
    assert (counts["cast"], counts["locations"], counts["props"]) == (2, 5, 3)

    plans = job_spend_plans(
        empty_v5,
        "reference_build",
        project_dir=project_dir,
    )
    assert [plan.stage for plan in plans] == ["references"]
    assert len(plans[0].expected_items) == 10
    assert plans[0].estimated_max_usd > 0

    # A comic authors panels in frame_generation but draws no frame images.
    # That legitimate inactive lane is zero, not an unpriceable job.
    assert job_spend_plans(
        empty_v5,
        "frame_generation",
        project_dir=project_dir,
    ) == ()
    assert job_spend_ceiling_usd(
        empty_v5,
        "frame_generation",
        project_dir=project_dir,
    ) == 0.0

    authorized: list[str] = []
    spawned: list[str] = []

    async def _authorize(
        actual_dir: Path,
        stage: str,
        *,
        gate_name: str,
        only=None,
        defer_authoring_binding=False,
    ) -> None:
        assert actual_dir == project_dir
        assert gate_name == "entity"
        plan = build_spend_plan(empty_v5, stage, project_dir=actual_dir)
        assert plan.expected_items == plans[0].expected_items
        authorized.append(stage)

    async def _spawn(job_name: str, *_args, **_kwargs) -> None:
        spawned.append(job_name)

    async def _noop_async(*_args, **_kwargs):
        return None

    async def _refresh(_project_id: str, state: dict) -> dict:
        return state

    monkeypatch.setattr(server, "PROJECT_DIR", project_dir)
    monkeypatch.setattr(server, "_assert_project", lambda _pid: project_dir)
    monkeypatch.setattr(
        server,
        "_workspace_state",
        lambda: {"approvals": {"skeletonApprovedAt": "approved"}},
    )
    monkeypatch.setattr(server, "_authorize_paid_stage_spend", _authorize)
    monkeypatch.setattr(server, "_refresh_project_scaffold", _noop_async)
    monkeypatch.setattr(server, "_refresh_checkpoint_state_from_supabase", _refresh)
    monkeypatch.setattr(server, "_sync_checkpoint_state_to_supabase", _noop_async)
    monkeypatch.setattr(server, "_spawn_pipeline_phase_job", _spawn)
    monkeypatch.setattr(server, "_save_workspace_state_file", lambda _state: None)
    monkeypatch.setattr(server, "_workspace_snapshot_async", _noop_async)

    asyncio.run(server._continue_workflow_gate(project_dir.name, "entity"))

    assert authorized == ["references"]
    assert spawned == ["reference_build"]


def test_active_story_atom_rejects_a_stale_script_gate_skip(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """A stale Studio cannot turn one Script click into four approvals."""
    project_dir, _empty_v5 = _story_atom_comic_with_empty_v5(tmp_path)
    authorized: list[str] = []

    async def _authorize(*_args, **_kwargs) -> None:
        authorized.append("called")

    async def _refresh(_project_id: str, state: dict) -> dict:
        return state

    monkeypatch.setattr(server, "_assert_project", lambda _pid: project_dir)
    monkeypatch.setattr(server, "_workspace_state", lambda: {"approvals": {}})
    monkeypatch.setattr(server, "_refresh_checkpoint_state_from_supabase", _refresh)
    monkeypatch.setattr(server, "_authorize_paid_stage_spend", _authorize)

    with pytest.raises(server.HTTPException) as caught:
        asyncio.run(server._continue_workflow_gate(project_dir.name, "script"))

    assert caught.value.status_code == 409
    assert caught.value.detail["error"] == "approval_gate_out_of_sequence"
    assert caught.value.detail["missing_approval_keys"] == [
        "skeletonApprovedAt",
        "preAssetsApprovedAt",
        "referencesApprovedAt",
    ]
    assert authorized == []


def test_active_story_atom_refreshes_durable_approvals_before_gate_validation(
    tmp_path: Path,
    monkeypatch,
) -> None:
    project_dir, _empty_v5 = _story_atom_comic_with_empty_v5(tmp_path)
    refreshed: list[dict[str, object]] = []

    async def _refresh(
        _project_id: str, state: dict[str, object]
    ) -> dict[str, object]:
        refreshed.append(state)
        return {"approvals": {"skeletonApprovedAt": "durable"}}

    monkeypatch.setattr(server, "_assert_project", lambda _pid: project_dir)
    monkeypatch.setattr(
        server,
        "_workspace_state",
        lambda: {
            "approvals": {
                "skeletonApprovedAt": "old",
                "preAssetsApprovedAt": "stale",
            }
        },
    )
    monkeypatch.setattr(server, "_queue_execution_enabled", lambda: True)
    monkeypatch.setattr(server, "_refresh_checkpoint_state_from_supabase", _refresh)

    with pytest.raises(server.HTTPException) as caught:
        asyncio.run(server._continue_workflow_gate(project_dir.name, "script"))

    assert caught.value.status_code == 409
    assert caught.value.detail["missing_approval_keys"] == [
        "preAssetsApprovedAt",
        "referencesApprovedAt",
    ]
    assert refreshed == [
        {
            "approvals": {
                "skeletonApprovedAt": "old",
                "preAssetsApprovedAt": "stale",
            }
        }
    ]


def test_active_story_atom_treats_corrupt_approval_state_as_unapproved(
    tmp_path: Path,
    monkeypatch,
) -> None:
    project_dir, _empty_v5 = _story_atom_comic_with_empty_v5(tmp_path)

    async def _refresh(_project_id: str, state: dict) -> dict:
        return state

    monkeypatch.setattr(server, "_assert_project", lambda _pid: project_dir)
    monkeypatch.setattr(
        server,
        "_workspace_state",
        lambda: {"approvals": "corrupt-persisted-value"},
    )
    monkeypatch.setattr(server, "_refresh_checkpoint_state_from_supabase", _refresh)

    with pytest.raises(server.HTTPException) as caught:
        asyncio.run(server._continue_workflow_gate(project_dir.name, "script"))

    assert caught.value.status_code == 409
    assert caught.value.detail["error"] == "approval_gate_out_of_sequence"


def test_script_approval_waits_for_the_script_generation_job(
    tmp_path: Path,
    monkeypatch,
) -> None:
    project_dir, _empty_v5 = _story_atom_comic_with_empty_v5(tmp_path)
    approvals = {
        "skeletonApprovedAt": "one",
        "preAssetsApprovedAt": "two",
        "referencesApprovedAt": "three",
    }

    class StoryAtom:
        ready = True

        @staticmethod
        def gate_facts():
            return {"beats_compiled": True}

    class Jobs:
        async def get_pipeline_job(self, _project_id, job_key):
            assert job_key == "script_generation"
            return {"job_key": job_key, "status": "running"}

    async def refresh(_project_id, _state):
        return {"approvals": approvals}

    monkeypatch.setattr(server, "_assert_project", lambda _pid: project_dir)
    monkeypatch.setattr(server, "_workspace_state", lambda: {"approvals": approvals})
    monkeypatch.setattr(server, "_queue_execution_enabled", lambda: True)
    monkeypatch.setattr(server, "_refresh_checkpoint_state_from_supabase", refresh)
    monkeypatch.setattr(server, "get_pipeline_jobs_persistence", lambda _client: Jobs())
    monkeypatch.setattr(
        "pipeline.storyatom.graph_handle.open_story_atom_graph",
        lambda _project_dir: StoryAtom(),
    )

    with pytest.raises(server.HTTPException) as caught:
        asyncio.run(server._continue_workflow_gate(project_dir.name, "script"))

    assert caught.value.status_code == 409
    assert caught.value.detail["error"] == "approval_gate_producer_incomplete"
    assert caught.value.detail["blockers"] == [
        {"job_key": "script_generation", "status": "running"}
    ]


def test_script_approval_409s_when_complete_job_has_not_landed_beats(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """Live 2026-09-02: script_generation was complete, web disk had no beats.

    A leftover `or not fact_true` check 409s even when blockers is empty.
    """
    project_dir, _empty_v5 = _story_atom_comic_with_empty_v5(tmp_path)
    approvals = {
        "skeletonApprovedAt": "one",
        "preAssetsApprovedAt": "two",
        "referencesApprovedAt": "three",
    }

    class StoryAtom:
        ready = True

        @staticmethod
        def gate_facts():
            return {"beats_compiled": False}

    class Jobs:
        async def get_pipeline_job(self, _project_id, job_key):
            return {"job_key": job_key, "status": "complete"}

    async def refresh(_project_id, _state):
        return {"approvals": approvals}

    async def noop(*_args, **_kwargs):
        return None

    monkeypatch.setattr(server, "_assert_project", lambda _pid: project_dir)
    monkeypatch.setattr(server, "_workspace_state", lambda: {"approvals": approvals})
    monkeypatch.setattr(server, "_queue_execution_enabled", lambda: True)
    monkeypatch.setattr(server, "_refresh_checkpoint_state_from_supabase", refresh)
    monkeypatch.setattr(server, "_refresh_project_scaffold", noop)
    monkeypatch.setattr(server, "get_pipeline_jobs_persistence", lambda _client: Jobs())
    monkeypatch.setattr(
        "pipeline.storyatom.graph_handle.open_story_atom_graph",
        lambda _project_dir: StoryAtom(),
    )

    with pytest.raises(server.HTTPException) as caught:
        asyncio.run(server._continue_workflow_gate(project_dir.name, "script"))

    assert caught.value.status_code == 409
    assert caught.value.detail["error"] == "approval_gate_producer_incomplete"
    assert caught.value.detail["required_fact"] == "beats_compiled"
    assert caught.value.detail["fact_true"] is False
    assert caught.value.detail["blockers"] == []


def test_script_approval_hydrates_worker_graph_before_measuring_beats(
    tmp_path: Path,
    monkeypatch,
) -> None:
    project_dir, _empty_v5 = _story_atom_comic_with_empty_v5(tmp_path)
    approvals = {
        "skeletonApprovedAt": "one",
        "preAssetsApprovedAt": "two",
        "referencesApprovedAt": "three",
    }
    order: list[str] = []
    spawned: list[str] = []
    landed = {"beats": False}

    class StoryAtom:
        ready = True

        @staticmethod
        def gate_facts():
            order.append("facts")
            return {"beats_compiled": landed["beats"]}

    class Jobs:
        async def get_pipeline_job(self, _project_id, job_key):
            return {"job_key": job_key, "status": "complete"}

    async def hydrate(project_id, *, force=False, hydrate_timeout_seconds=None, **_kwargs):
        order.append("hydrate")
        assert force is True
        assert hydrate_timeout_seconds == server._GATE_APPROVE_HYDRATE_TIMEOUT_SECONDS
        landed["beats"] = True

    async def refresh(_project_id, _state):
        return {"approvals": approvals}

    async def noop(*_args, **_kwargs):
        return None

    async def spawn(job_name, *_args, **_kwargs):
        spawned.append(job_name)

    async def snapshot(_project_id):
        return {"id": project_dir.name}

    monkeypatch.setattr(server, "PROJECT_DIR", project_dir)
    monkeypatch.setattr(server, "_assert_project", lambda _pid: project_dir)
    monkeypatch.setattr(server, "_workspace_state", lambda: {"approvals": approvals})
    monkeypatch.setattr(server, "_queue_execution_enabled", lambda: True)
    monkeypatch.setattr(server, "_refresh_checkpoint_state_from_supabase", refresh)
    monkeypatch.setattr(server, "_refresh_project_scaffold", hydrate)
    monkeypatch.setattr(server, "_sync_checkpoint_state_to_supabase", noop)
    monkeypatch.setattr(server, "_spawn_pipeline_phase_job", spawn)
    monkeypatch.setattr(server, "_workspace_snapshot_async", snapshot)
    monkeypatch.setattr(server, "_apply_gate_approval", lambda _state, _gate: approvals)
    monkeypatch.setattr(server, "get_pipeline_jobs_persistence", lambda _client: Jobs())
    monkeypatch.setattr(
        "pipeline.storyatom.graph_handle.open_story_atom_graph",
        lambda _project_dir: StoryAtom(),
    )
    monkeypatch.setattr(server, "_authorize_paid_stage_spend", noop)

    result = asyncio.run(server._continue_workflow_gate(project_dir.name, "script"))

    assert order[0] == "hydrate"
    assert "facts" in order
    assert order.index("hydrate") < order.index("facts")
    assert result["id"] == project_dir.name
    assert spawned == ["frame_generation"]


def test_script_approval_continues_when_running_job_is_only_retracking(
    tmp_path: Path,
    monkeypatch,
) -> None:
    project_dir, _empty_v5 = _story_atom_comic_with_empty_v5(tmp_path)
    approvals = {
        "skeletonApprovedAt": "one",
        "preAssetsApprovedAt": "two",
        "referencesApprovedAt": "three",
    }
    spawned: list[str] = []

    class StoryAtom:
        ready = True

        @staticmethod
        def gate_facts():
            return {"beats_compiled": True}

    class Jobs:
        async def get_pipeline_job(self, _project_id, job_key):
            assert job_key == "script_generation"
            return {
                "job_key": job_key,
                "status": "running",
                "payload": {
                    "failure_cause": "authoring_revision_mismatch",
                    "replanRequired": True,
                    "resolutionAction": "retry_current_revision",
                },
            }

    async def refresh(_project_id, _state):
        return {"approvals": approvals}

    async def noop(*_args, **_kwargs):
        return None

    async def spawn(job_name, *_args, **_kwargs):
        spawned.append(job_name)

    async def snapshot(_project_id):
        return {"id": project_dir.name}

    monkeypatch.setattr(server, "PROJECT_DIR", project_dir)
    monkeypatch.setattr(server, "_assert_project", lambda _pid: project_dir)
    monkeypatch.setattr(server, "_workspace_state", lambda: {"approvals": approvals})
    monkeypatch.setattr(server, "_queue_execution_enabled", lambda: True)
    monkeypatch.setattr(server, "_refresh_checkpoint_state_from_supabase", refresh)
    monkeypatch.setattr(server, "_sync_checkpoint_state_to_supabase", noop)
    monkeypatch.setattr(server, "_spawn_pipeline_phase_job", spawn)
    monkeypatch.setattr(server, "_workspace_snapshot_async", snapshot)
    monkeypatch.setattr(server, "_apply_gate_approval", lambda _state, _gate: approvals)
    monkeypatch.setattr(server, "get_pipeline_jobs_persistence", lambda _client: Jobs())
    monkeypatch.setattr(
        "pipeline.storyatom.graph_handle.open_story_atom_graph",
        lambda _project_dir: StoryAtom(),
    )
    monkeypatch.setattr(server, "_authorize_paid_stage_spend", noop)

    result = asyncio.run(server._continue_workflow_gate(project_dir.name, "script"))

    assert result["id"] == project_dir.name
    assert spawned == ["frame_generation"]


def test_replayed_reference_approval_does_not_rerun_current_script_generation(
    tmp_path: Path,
    monkeypatch,
) -> None:
    project_dir, _empty_v5 = _story_atom_comic_with_empty_v5(tmp_path)
    approvals = {
        "skeletonApprovedAt": "one",
        "preAssetsApprovedAt": "two",
        "referencesApprovedAt": "three",
    }
    spawned: list[str] = []

    class StoryAtom:
        ready = True

        @staticmethod
        def gate_facts():
            return {"references_complete": True, "beats_compiled": True}

    async def refresh(_project_id, _state):
        return {"approvals": approvals}

    async def noop(*_args, **_kwargs):
        return None

    async def completed(*_args, **_kwargs):
        return {"job_key": "script_generation", "status": "complete"}

    async def spawn(job_name, *_args, **_kwargs):
        spawned.append(job_name)

    async def snapshot(_project_id):
        return {"id": project_dir.name}

    monkeypatch.setattr(server, "PROJECT_DIR", project_dir)
    monkeypatch.setattr(server, "_assert_project", lambda _pid: project_dir)
    monkeypatch.setattr(server, "_workspace_state", lambda: {"approvals": approvals})
    monkeypatch.setattr(server, "_queue_execution_enabled", lambda: True)
    monkeypatch.setattr(server, "_refresh_checkpoint_state_from_supabase", refresh)
    monkeypatch.setattr(server, "_refresh_project_scaffold", noop)
    monkeypatch.setattr(server, "_completed_queue_job_covers_dirty_state", completed)
    monkeypatch.setattr(server, "_sync_checkpoint_state_to_supabase", noop)
    monkeypatch.setattr(server, "_spawn_pipeline_phase_job", spawn)
    monkeypatch.setattr(server, "_workspace_snapshot_async", snapshot)
    monkeypatch.setattr(server, "_apply_gate_approval", lambda _state, _gate: approvals)
    monkeypatch.setattr(
        "pipeline.storyatom.graph_handle.open_story_atom_graph",
        lambda _project_dir: StoryAtom(),
    )

    result = asyncio.run(
        server._continue_workflow_gate(project_dir.name, "references")
    )

    assert result == {"id": project_dir.name}
    assert spawned == []


def test_active_story_atom_lane_without_items_is_not_free(tmp_path: Path) -> None:
    project_dir, empty_v5 = _story_atom_comic_with_empty_v5(tmp_path)
    onboarding_path = project_dir / "source_files" / "onboarding_config.json"
    onboarding_path.write_text(
        json.dumps(
            {
                "projectScope": "film",
                "projectScopes": ["film"],
                "pipelineEngine": "ensemble_v0_2_1",
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(
        SpendAuthorizationError,
        match="cannot be priced from its Story Atom media items",
    ):
        job_spend_ceiling_usd(
            empty_v5,
            "frame_generation",
            project_dir=project_dir,
        )


# ── the phase-5 gate fact ──────────────────────────────────────────────────


def test_authored_comic_panels_satisfy_the_frame_gate_without_images(tmp_path) -> None:
    project_dir = _project(tmp_path, "comic")
    facts = _graph_facts(_facts_graph("comic", frames=6, stamped=False), project_dir=project_dir)
    assert facts["frames_rendered"] is True


def test_a_comic_selection_beats_a_graph_still_stamped_film(tmp_path) -> None:
    """The gate fact follows the selection, not a scope the graph has outgrown.

    The graph's scalar is a copy of ``projectScopes[0]`` taken at phase 0, so
    between a scope change and the re-stamp that copies it, it says film for a
    comic. Reading it first answered the frame-shaped question -- "does every
    frame carry an image_artifact_id?" -- which a comic can never satisfy: the
    frame_generation job fails its own gate contract, ensemble_next_operation
    re-queues it forever, and the ladder never reaches the timeline gate. Same
    wedge as `Interknotted ep 1` above, reached by a stale scalar instead of an
    unconditional frame lane.
    """
    project_dir = _project(tmp_path, "comic")
    stale = json.loads(
        (project_dir / "graph" / "narrative_graph.v5.json").read_text(encoding="utf-8")
    )
    stale["project"]["scope"] = "film"
    (project_dir / "graph" / "narrative_graph.v5.json").write_text(
        json.dumps(stale), encoding="utf-8"
    )
    graph = _facts_graph("comic", frames=6, stamped=False)
    graph["project"]["scope"] = "film"

    facts = _graph_facts(graph, project_dir=project_dir)

    assert facts["frames_rendered"] is True


def test_a_comic_with_no_authored_panels_still_owes_phase_5(tmp_path) -> None:
    # The lane still gates: no panels means stage 4 has not lifted
    # graph/frames.json onto the graph yet, which is exactly what keeps
    # frame_generation queued. Relaxing that would park the comic at the
    # timeline gate with nothing to draw and 409 the pages plan instead.
    project_dir = _project(tmp_path, "comic")
    facts = _graph_facts(_facts_graph("comic", frames=0, stamped=False), project_dir=project_dir)
    assert facts["frames_rendered"] is False


@pytest.mark.parametrize("scope", ["film", "short_story", "trailer"])
def test_a_frame_rendering_scope_still_owes_its_images(tmp_path, scope: str) -> None:
    project_dir = _project(tmp_path, scope)
    unstamped = _graph_facts(_facts_graph(scope, frames=6, stamped=False), project_dir=project_dir)
    stamped = _graph_facts(_facts_graph(scope, frames=6, stamped=True), project_dir=project_dir)
    assert unstamped["frames_rendered"] is False
    assert stamped["frames_rendered"] is True


def test_the_ladder_leaves_the_frame_lane_once_a_comic_has_panels(tmp_path) -> None:
    project_dir = _project(tmp_path, "comic")
    approvals = {
        "skeletonApprovedAt": "2026-08-04T00:00:00+00:00",
        "preAssetsApprovedAt": "2026-08-04T00:00:00+00:00",
        "referencesApprovedAt": "2026-08-04T00:00:00+00:00",
        "scriptApprovedAt": "2026-08-04T00:00:00+00:00",
    }
    before = ensemble_next_operation(
        _facts_graph("comic", frames=0, stamped=False), approvals, project_dir=project_dir
    )
    after = ensemble_next_operation(
        _facts_graph("comic", frames=6, stamped=False), approvals, project_dir=project_dir
    )
    # Authoring is still owed, so phase 5 runs. Once the panels are on the
    # graph the ladder moves on instead of re-queueing a job that can never
    # make frames_rendered true -- and because the fixture's timeline gate is
    # already approved, "moves on" is the page render itself.
    assert before == ("frame_generation", 5)
    assert after == ("video_generation", 6)
