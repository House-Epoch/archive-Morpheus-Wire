from __future__ import annotations

import asyncio
import inspect
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from pipeline.storyatom import adapter as storyatom_adapter
from workers import supabase_pipeline_worker as worker


# Every job now runs through the ensemble worker bridge. The legacy
# `python orchestrator.py --resume --through-phase N` routing is gone, along
# with worker.ORCHESTRATOR_PATH -- these three used to assert that shape and
# died on AttributeError before checking anything.
BRIDGE_PREFIX = ["-m", "pipeline.ensemble.worker_bridge"]


def test_outer_stuck_watchdog_outlives_storyatom_subprocess_timeout() -> None:
    assert worker.STUCK_PROGRESS_REQUEUE_SECONDS > storyatom_adapter.DEFAULT_TIMEOUT_SECONDS


def test_stalled_authoring_recovery_persists_storyatom_store_checkpoint() -> None:
    source = inspect.getsource(worker._run_claimed_job_body)
    recovery_start = source.index("Saving checkpoint after stalled-job recovery")
    recovery_end = source.index("worker_stuck_progress_sync_failed", recovery_start)
    recovery_sync = source[recovery_start:recovery_end]

    assert "include_story_atom_store=True" in recovery_sync


def test_pipeline_row_projection_falls_back_only_for_missing_fence_columns() -> None:
    class Persistence:
        def __init__(self) -> None:
            self.columns: list[str] = []

        async def select_rows(self, _table, *, columns, filters):
            self.columns.append(columns)
            if len(self.columns) == 1:
                raise RuntimeError(
                    '400 {"code":"42703","message":"column '
                    'morpheuswire_pipeline_jobs.project_fence_token does not exist"}'
                )
            return [{"status": "running"}]

    persistence = Persistence()
    rows = asyncio.run(
        worker._select_pipeline_rows_compat(
            persistence,
            columns="status,project_fence_token",
            legacy_columns="status",
            filters={"status": "eq.running"},
        )
    )

    assert rows == [{"status": "running"}]
    assert persistence.columns == ["status,project_fence_token", "status"]


def test_pipeline_row_projection_does_not_hide_transport_failures() -> None:
    class Persistence:
        async def select_rows(self, _table, *, columns, filters):
            raise RuntimeError("503 upstream unavailable")

    try:
        asyncio.run(
            worker._select_pipeline_rows_compat(
                Persistence(),
                columns="status,project_fence_token",
                legacy_columns="status",
                filters={"status": "eq.running"},
            )
        )
    except RuntimeError as exc:
        assert "503" in str(exc)
    else:  # pragma: no cover - assertion branch
        raise AssertionError("transport failure must remain fail-closed")


def test_worker_skeleton_command_targets_phase_1_with_skeleton_only() -> None:
    command = worker._build_pipeline_command("project-test", 1, skeleton_only=True)

    assert command[1:3] == BRIDGE_PREFIX
    assert command[command.index("--target-phase") + 1] == "1"
    assert command[command.index("--project-id") + 1] == "project-test"
    assert "--skeleton-only" in command


def test_worker_preproduction_command_targets_phase_3() -> None:
    command = worker._build_pipeline_command("project-test", 3)

    assert command[1:3] == BRIDGE_PREFIX
    assert command[command.index("--target-phase") + 1] == "3"
    assert "--skeleton-only" not in command


def test_worker_reference_command_targets_phase_4() -> None:
    command = worker._build_pipeline_command("project-test", 4)

    assert command[1:3] == BRIDGE_PREFIX
    assert command[command.index("--target-phase") + 1] == "4"
    assert "--skeleton-only" not in command
    # Phase-6 deliverable flags belong only to phase 6.
    assert "--comic-pages" not in command
    assert "--compat-through-export" not in command


def test_worker_routes_v021_operation_through_ensemble_bridge(tmp_path: Path) -> None:
    project = tmp_path / "project"
    source_dir = project / "source_files"
    source_dir.mkdir(parents=True)
    (source_dir / "onboarding_config.json").write_text(
        json.dumps({"pipelineEngine": "ensemble_v0_2_1"}),
        encoding="utf-8",
    )
    command = worker._build_pipeline_command(
        "project-test",
        5,
        project_dir=project,
        operation="script_generation",
    )
    assert command[:3] == [worker.sys.executable, "-m", "pipeline.ensemble.worker_bridge"]
    assert command[command.index("--target-phase") + 1] == "5"
    assert command[command.index("--operation") + 1] == "script_generation"


def test_worker_forwards_retry_targets_only_for_paid_media_operations(tmp_path: Path) -> None:
    media = worker._build_pipeline_command(
        "project-test",
        5,
        project_dir=tmp_path,
        operation="frame_generation",
        only=["frame-a", "frame-b", "frame-a"],
    )
    authoring = worker._build_pipeline_command(
        "project-test",
        5,
        project_dir=tmp_path,
        operation="script_generation",
        only=["scene-a"],
    )

    assert [media[index + 1] for index, value in enumerate(media) if value == "--only"] == [
        "frame-a",
        "frame-b",
    ]
    assert "--only" not in authoring


def test_reference_retry_targets_are_reconciled_from_durable_state(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from pipeline.storyatom import recovery as recovery_module

    monkeypatch.setattr(
        recovery_module,
        "reconcile_storyatom_production",
        lambda _project_dir: {
            "references": {
                "retryTargets": ["pkg_stale_b", "pkg_stale_a", "pkg_stale_b"]
            }
        },
    )

    assert worker._current_reference_retry_targets(tmp_path) == [
        "pkg_stale_b",
        "pkg_stale_a",
    ]


def test_reference_retry_impact_closure_includes_same_entity_family(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from pipeline.storyatom.packages import PackageRegistry

    packages = {
        "pkg_cast_lyra": {"package_kind": "cast_base", "cast_id": "cast_lyra"},
        "pkg_cast_lyra_age": {"package_kind": "cast_variant", "cast_id": "cast_lyra"},
        "pkg_cast_lyra_state_a": {"package_kind": "cast_variant", "cast_id": "cast_lyra"},
        "pkg_cast_lyra_state_b": {"package_kind": "cast_variant", "cast_id": "cast_lyra"},
        "pkg_cast_kirya": {"package_kind": "cast_base", "cast_id": "cast_kirya"},
    }
    fake = SimpleNamespace(
        order=list(packages),
        records={
            identity: SimpleNamespace(
                package=package, kind=package["package_kind"]
            )
            for identity, package in packages.items()
        },
    )
    monkeypatch.setattr(PackageRegistry, "load", lambda _project_dir: fake)

    assert worker._reference_retry_impact_closure(
        tmp_path, ["pkg_cast_lyra_state_a"]
    ) == [
        "pkg_cast_lyra",
        "pkg_cast_lyra_age",
        "pkg_cast_lyra_state_a",
        "pkg_cast_lyra_state_b",
    ]


def test_worker_accepts_v31_project_migration_alias(tmp_path: Path) -> None:
    project = tmp_path / "project"
    source_dir = project / "source_files"
    source_dir.mkdir(parents=True)
    (source_dir / "onboarding_config.json").write_text(
        json.dumps({"pipelineEngine": "ensemble_v3_1"}),
        encoding="utf-8",
    )

    command = worker._build_pipeline_command(
        "project-test",
        3,
        project_dir=project,
        operation="preproduction_build",
    )

    assert command[:3] == [worker.sys.executable, "-m", "pipeline.ensemble.worker_bridge"]
    assert command[command.index("--operation") + 1] == "preproduction_build"


def test_worker_video_command_requests_export_compatibility(tmp_path: Path) -> None:
    project = tmp_path / "project"
    source_dir = project / "source_files"
    source_dir.mkdir(parents=True)
    (source_dir / "onboarding_config.json").write_text(
        json.dumps({"pipelineEngine": "ensemble_v0_2_1"}),
        encoding="utf-8",
    )

    command = worker._build_pipeline_command("project-test", 6, project_dir=project)

    # Missing graph defaults the primary scope to film: export kept, no comic lane.
    assert "--compat-through-export" in command
    assert "--comic-pages" not in command


def test_worker_video_command_schedules_comic_pages_for_comic_scopes(tmp_path: Path) -> None:
    def _project(name: str, scope: str, project_scopes: list[str] | None = None) -> Path:
        project = tmp_path / name
        source_dir = project / "source_files"
        source_dir.mkdir(parents=True)
        config: dict[str, object] = {"pipelineEngine": "ensemble_v0_2_1"}
        if project_scopes is not None:
            config["projectScopes"] = project_scopes
        (source_dir / "onboarding_config.json").write_text(json.dumps(config), encoding="utf-8")
        graph_dir = project / "graph"
        graph_dir.mkdir(parents=True)
        (graph_dir / "narrative_graph.v5.json").write_text(
            json.dumps({"schema_version": 5, "project": {"scope": scope}}),
            encoding="utf-8",
        )
        return project

    comic_only = worker._build_pipeline_command(
        "project-test", 6, project_dir=_project("comic", "comic")
    )
    assert "--comic-pages" in comic_only
    assert "--compat-through-export" not in comic_only

    film_comic = worker._build_pipeline_command(
        "project-test",
        6,
        project_dir=_project("mix", "film", project_scopes=["film", "comic"]),
    )
    assert "--comic-pages" in film_comic
    assert "--compat-through-export" in film_comic

    film = worker._build_pipeline_command(
        "project-test", 6, project_dir=_project("film", "film")
    )
    assert "--comic-pages" not in film
    assert "--compat-through-export" in film


def test_worker_frame_checkpoint_requests_sync_without_timeout_state() -> None:
    state = worker.JobProgressState(target_phase=5)

    state.apply_checkpoint(
        {
            "kind": "frame",
            "id": "f_001",
            "status": "succeeded",
            "path": "frames/composed/f_001.png",
        }
    )

    assert state.sync_requested is True


def test_job_progress_state_preserves_activity_ratio() -> None:
    state = worker.JobProgressState(target_phase=4)
    state.apply_activity(
        {
            "kind": "location",
            "id": "loc_a",
            "action": "reference",
            "done": "2",
            "total": "7",
        }
    )

    payload = state.snapshot_payload(target_phase=4)

    assert payload["currentActivity"]["done"] == 2
    assert payload["currentActivity"]["total"] == 7


def test_stuck_progress_watchdog_fires_after_semantic_progress_stalls() -> None:
    watchdog = worker.StuckProgressWatchdog(
        target_phase=6,
        threshold_seconds=600,
        enabled_phases={4, 5, 6},
    )
    payload = {
        "subStage": {"phase": "6", "stage": "6", "label": "Generating video clips"},
        "currentActivity": {"kind": "frame", "id": "f_016", "action": "generate"},
        "lastCompleted": {"kind": "frame", "id": "f_015", "status": "succeeded"},
        "completedCount": 15,
        "failedCount": 0,
    }

    stuck, idle, _ = watchdog.observe(
        active_phase=6,
        progress=81,
        message="Generating approved video clips (15/71 complete) · generate f_016",
        payload=payload,
        now_seconds=0,
    )
    assert stuck is False
    assert idle == 0

    stuck, idle, _ = watchdog.observe(
        active_phase=6,
        progress=81,
        message="Generating approved video clips (15/71 complete) · generate f_016",
        payload=payload,
        now_seconds=599,
    )
    assert stuck is False
    assert idle == 599

    stuck, idle, _ = watchdog.observe(
        active_phase=6,
        progress=81,
        message="Generating approved video clips (15/71 complete) · generate f_016",
        payload=payload,
        now_seconds=601,
    )
    assert stuck is True
    assert idle == 601


def test_stuck_progress_watchdog_resets_when_checkpoint_advances() -> None:
    watchdog = worker.StuckProgressWatchdog(
        target_phase=6,
        threshold_seconds=600,
        enabled_phases={4, 5, 6},
    )
    payload = {
        "currentActivity": {"kind": "frame", "id": "f_016", "action": "generate"},
        "lastCompleted": {"kind": "frame", "id": "f_015", "status": "succeeded"},
        "completedCount": 15,
        "failedCount": 0,
    }

    watchdog.observe(active_phase=6, progress=81, message="generate f_016", payload=payload, now_seconds=0)

    advanced_payload = {
        "currentActivity": {"kind": "frame", "id": "f_017", "action": "generate"},
        "lastCompleted": {"kind": "frame", "id": "f_016", "status": "succeeded"},
        "completedCount": 16,
        "failedCount": 0,
    }
    stuck, idle, _ = watchdog.observe(
        active_phase=6,
        progress=82,
        message="generate f_017",
        payload=advanced_payload,
        now_seconds=590,
    )
    assert stuck is False
    assert idle == 0

    stuck, idle, _ = watchdog.observe(
        active_phase=6,
        progress=82,
        message="generate f_017",
        payload=advanced_payload,
        now_seconds=1189,
    )
    assert stuck is False
    assert idle == 599


def test_stuck_progress_watchdog_resets_when_artifacts_advance() -> None:
    watchdog = worker.StuckProgressWatchdog(
        target_phase=4,
        threshold_seconds=600,
        enabled_phases={4, 5, 6},
    )
    payload = {
        "completedCount": 0,
        "failedCount": 0,
        "artifactProgress": {
            "phase": 4,
            "done": 2,
            "expected": 10,
            "fileCount": 8,
            "bytes": 100,
            "latestMtimeNs": 10,
        },
    }
    watchdog.observe(active_phase=4, progress=50, message="references", payload=payload, now_seconds=0)

    advanced = {
        **payload,
        "artifactProgress": {
            **payload["artifactProgress"],
            "done": 3,
            "bytes": 150,
            "latestMtimeNs": 20,
        },
    }
    stuck, idle, _ = watchdog.observe(
        active_phase=4,
        progress=50,
        message="references",
        payload=advanced,
        now_seconds=599,
    )
    assert stuck is False
    assert idle == 0


def test_artifact_progress_counts_files_and_graph_recorded_outputs(tmp_path: Path) -> None:
    graph_dir = tmp_path / "graph"
    graph_dir.mkdir()
    (graph_dir / "narrative_graph.v5.json").write_text(
        json.dumps(
            {
                "cast": [
                    {
                        "cast_id": "cast_a",
                        "states": [{"reference_artifact_ids": ["cast/composites/cast_a_ref.png"]}],
                    }
                ],
                "props": [{"prop_id": "prop_a", "states": []}],
                "locations": [{"location_id": "loc_a", "spatial": {"grid_artifact_ids": []}}],
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "props" / "generated").mkdir(parents=True)
    (tmp_path / "props" / "generated" / "prop_a.png").write_bytes(b"prop")

    progress = worker._artifact_progress(tmp_path, 4)

    assert progress["expected"] == 3
    assert progress["done"] == 2
    assert progress["fileCount"] == 1


def test_artifact_progress_uses_story_atom_production_without_v5(tmp_path: Path) -> None:
    story_graph = tmp_path / "story_atom" / "sa" / "graph" / "project_graph.json"
    story_graph.parent.mkdir(parents=True)
    story_graph.write_text(
        json.dumps(
            {
                "nodes": [
                    {"cid": "cast_a", "fields": {"name": "A"}},
                    {"cid": "prop_a", "fields": {"name": "P"}},
                    {"cid": "loc_a", "fields": {"name": "L"}},
                ]
            }
        ),
        encoding="utf-8",
    )
    from pipeline.storyatom.graph_handle import open_story_atom_graph

    story_atom = open_story_atom_graph(tmp_path)
    story_atom.stamp_image(
        "cast_a",
        image_artifact_id="cast/composites/cast_a.png",
        storage_bucket="assets",
        storage_object_path="owner/project/cast_a.png",
    )
    story_atom.stamp_image(
        "prop_a",
        image_artifact_id="props/generated/prop_a.png",
        storage_bucket="assets",
        storage_object_path="owner/project/prop_a.png",
    )
    story_atom.save_production()

    progress = worker._artifact_progress(tmp_path, 4)

    assert progress["expected"] == 3
    assert progress["done"] == 2
    assert progress["fileCount"] == 2


def test_authoring_artifact_progress_counts_durable_agent_calls(tmp_path: Path) -> None:
    story_graph = tmp_path / "story_atom" / "sa" / "graph" / "project_graph.json"
    story_graph.parent.mkdir(parents=True)
    story_graph.write_text(json.dumps({"nodes": []}), encoding="utf-8")
    agents = tmp_path / "story_atom" / "sa" / "agents" / "wave_1" / "outline_agent"
    agents.mkdir(parents=True)
    (agents / "main.usage.json").write_text("{}", encoding="utf-8")
    (agents / "main.output.json").write_text("{}", encoding="utf-8")

    progress = worker._artifact_progress(tmp_path, 1)

    assert progress["done"] == 0
    assert progress["agentCallCount"] == 1
    assert progress["agentOutputCount"] == 1
    assert progress["agentLatestMtimeNs"] == max(
        (agents / "main.usage.json").stat().st_mtime_ns,
        (agents / "main.output.json").stat().st_mtime_ns,
    )


def test_authoring_agent_call_count_resets_semantic_watchdog() -> None:
    watchdog = worker.StuckProgressWatchdog(
        target_phase=1,
        threshold_seconds=600,
        enabled_phases={1},
    )
    base = {
        "artifactProgress": {
            "phase": 1,
            "done": 0,
            "expected": 1,
            "fileCount": 0,
            "agentCallCount": 26,
            "agentOutputCount": 26,
        }
    }
    watchdog.observe(
        active_phase=1,
        progress=7,
        message="Drafting",
        payload=base,
        now_seconds=100,
    )

    stuck, idle, _ = watchdog.observe(
        active_phase=1,
        progress=7,
        message="Drafting",
        payload={
            "artifactProgress": {
                **base["artifactProgress"],
                "agentCallCount": 27,
                "agentOutputCount": 27,
            }
        },
        now_seconds=700,
    )

    assert stuck is False
    assert idle == 0


def test_authoring_agent_rewrite_resets_semantic_watchdog() -> None:
    watchdog = worker.StuckProgressWatchdog(
        target_phase=1,
        threshold_seconds=600,
        enabled_phases={1},
    )
    base = {
        "artifactProgress": {
            "phase": 1,
            "done": 0,
            "expected": 1,
            "fileCount": 0,
            "agentCallCount": 26,
            "agentOutputCount": 26,
            "agentLatestMtimeNs": 100,
        }
    }
    watchdog.observe(
        active_phase=1,
        progress=7,
        message="Drafting",
        payload=base,
        now_seconds=100,
    )

    stuck, idle, _ = watchdog.observe(
        active_phase=1,
        progress=7,
        message="Drafting",
        payload={
            "artifactProgress": {
                **base["artifactProgress"],
                "agentLatestMtimeNs": 200,
            }
        },
        now_seconds=700,
    )

    assert stuck is False
    assert idle == 0


def test_artifact_progress_observes_authored_comic_pages_before_their_stamp(
    tmp_path: Path,
) -> None:
    story_graph = tmp_path / "story_atom" / "sa" / "graph" / "project_graph.json"
    story_graph.parent.mkdir(parents=True)
    story_graph.write_text(
        json.dumps(
            {
                "nodes": [
                    {"cid": "page_0001", "fields": {"number": 1}},
                    {"cid": "page_0002", "fields": {"number": 2}},
                ]
            }
        ),
        encoding="utf-8",
    )
    first_page = tmp_path / "comic" / "pages" / "page_0001.png"
    first_page.parent.mkdir(parents=True)
    first_page.write_bytes(b"paid-page")

    progress = worker._artifact_progress(tmp_path, 6)

    assert progress["expected"] == 2
    assert progress["done"] == 1
    assert progress["fileCount"] == 1
    assert progress["bytes"] == len(b"paid-page")
    assert progress["latestMtimeNs"] == first_page.stat().st_mtime_ns


def test_stuck_progress_watchdog_ignores_disabled_phases() -> None:
    watchdog = worker.StuckProgressWatchdog(
        target_phase=1,
        threshold_seconds=600,
        enabled_phases={4, 5, 6},
    )

    stuck, idle, signature = watchdog.observe(
        active_phase=1,
        progress=20,
        message="long skeleton call",
        payload={"completedCount": 0, "failedCount": 0},
        now_seconds=1200,
    )

    assert stuck is False
    assert idle == 0
    assert signature == ""


def test_merge_artifact_progress_evidence_keeps_sync_count_monotonic() -> None:
    payload = {
        "completedCount": 0,
        "failedCount": 2,
        "currentActivity": {"id": "clip_scene_0006_0002"},
    }
    artifact_progress = {
        "phase": 6,
        "done": 23,
        "expected": 26,
    }

    merged = worker._merge_artifact_progress_evidence(payload, artifact_progress)

    assert merged["completedCount"] == 23
    assert merged["failedCount"] == 2
    assert merged["artifactProgress"] == artifact_progress
    assert payload["completedCount"] == 0


def test_storyatom_elapsed_liveness_does_not_mask_semantic_stall() -> None:
    watchdog = worker.StuckProgressWatchdog(
        target_phase=1,
        threshold_seconds=600,
        enabled_phases={1, 2, 3, 4, 5, 6},
    )

    first_payload = {
        "currentActivity": {
            "kind": "storyatom",
            "id": "vendor",
            "action": "running",
            "detail": "elapsed_30s",
        },
        "completedCount": 0,
        "failedCount": 0,
    }
    later_payload = {
        **first_payload,
        "currentActivity": {
            **first_payload["currentActivity"],
            "detail": "elapsed_630s",
        },
    }

    first_stuck, _, first_signature = watchdog.observe(
        active_phase=1,
        progress=7,
        message="Drafting the story outline · running vendor",
        payload=first_payload,
        now_seconds=100,
    )
    later_stuck, idle, later_signature = watchdog.observe(
        active_phase=1,
        progress=7,
        message="Drafting the story outline · running vendor",
        payload=later_payload,
        now_seconds=700,
    )

    assert first_stuck is False
    assert later_stuck is True
    assert idle == 600
    assert later_signature == first_signature


def test_storyatom_checkpoint_mtime_does_not_mask_semantic_stall() -> None:
    watchdog = worker.StuckProgressWatchdog(
        target_phase=1,
        threshold_seconds=600,
        enabled_phases={1},
    )
    base = {
        "completedCount": 0,
        "failedCount": 0,
        "artifactProgress": {
            "phase": 1,
            "done": 0,
            "expected": 1,
            "fileCount": 0,
            "bytes": 0,
            "latestMtimeNs": 100,
        },
    }
    first_stuck, _, first_signature = watchdog.observe(
        active_phase=1,
        progress=7,
        message="Drafting",
        payload=base,
        now_seconds=100,
    )
    later = {
        **base,
        "artifactProgress": {
            **base["artifactProgress"],
            "latestMtimeNs": 999_999,
        },
    }
    later_stuck, idle, later_signature = watchdog.observe(
        active_phase=1,
        progress=7,
        message="Drafting",
        payload=later,
        now_seconds=700,
    )

    assert first_stuck is False
    assert later_stuck is True
    assert idle == 600
    assert later_signature == first_signature


def test_media_artifact_mtime_remains_semantic_progress() -> None:
    watchdog = worker.StuckProgressWatchdog(
        target_phase=6,
        threshold_seconds=600,
        enabled_phases={6},
    )
    base = {
        "artifactProgress": {
            "phase": 6,
            "done": 0,
            "expected": 2,
            "fileCount": 0,
            "bytes": 512,
            "latestMtimeNs": 100,
        }
    }
    watchdog.observe(
        active_phase=6,
        progress=80,
        message="Rendering clips",
        payload=base,
        now_seconds=100,
    )
    stuck, idle, _ = watchdog.observe(
        active_phase=6,
        progress=80,
        message="Rendering clips",
        payload={
            "artifactProgress": {
                **base["artifactProgress"],
                "bytes": 1024,
                "latestMtimeNs": 200,
            }
        },
        now_seconds=700,
    )

    assert stuck is False
    assert idle == 0


def test_storyatom_real_activity_detail_resets_semantic_watchdog() -> None:
    watchdog = worker.StuckProgressWatchdog(
        target_phase=1,
        threshold_seconds=600,
        enabled_phases={1},
    )
    base = {
        "currentActivity": {
            "kind": "storyatom",
            "id": "vendor",
            "action": "running",
            "detail": "elapsed_30s",
        }
    }
    watchdog.observe(
        active_phase=1,
        progress=7,
        message="Drafting",
        payload=base,
        now_seconds=100,
    )

    stuck, idle, _ = watchdog.observe(
        active_phase=1,
        progress=7,
        message="Drafting",
        payload={
            "currentActivity": {
                "kind": "storyatom",
                "id": "chrono_agent",
                "action": "completed",
                "detail": "wrote_chronology",
            },
            "completedCount": 1,
        },
        now_seconds=700,
    )

    assert stuck is False
    assert idle == 0


def _write_onboarding(project: Path, payload: dict) -> None:
    source_dir = project / "source_files"
    source_dir.mkdir(parents=True, exist_ok=True)
    (source_dir / "onboarding_config.json").write_text(json.dumps(payload), encoding="utf-8")


_SA_MISSING = [
    "Story Atom produced no graph after atom_outline "
    "(no story_atom/<id>/graph/project_graph.json, or it is unreadable)"
]


def _storyatom_graph(
    project: Path,
    *,
    scenes: int = 1,
    cast: int = 1,
    locations: int = 1,
    moments: int = 1,
) -> Path:
    """Write the Story Atom sandbox the phase-1 contract measures.

    The contract asks the AUTHOR whether it wrote, not a derived copy — so its
    fixtures are the author's own artifact. Built from a v5 graph, a fixture
    could pass while Story Atom had produced nothing at all.

    `moments` are the `chr_` chronology nodes. They default to present because
    they are what the outline exists to produce: `chrono_agent` indexing the
    source. Scenes default to present too, but the outline no longer cuts them —
    they are stage 3 now — so a fixture without them is a finished outline.
    """
    sandbox = project / "story_atom" / "sw_test"
    (sandbox / "graph").mkdir(parents=True, exist_ok=True)
    nodes = (
        [{"cid": f"scene_{i:04d}", "type": "scene", "fields": {"cid": f"scene_{i:04d}"}} for i in range(scenes)]
        + [{"cid": f"chr_{i:04d}", "type": "chrono", "fields": {"cid": f"chr_{i:04d}"}} for i in range(moments)]
        + [{"cid": f"cast_{i}", "type": "cast", "fields": {"cid": f"cast_{i}", "name": f"Cast {i}"}} for i in range(cast)]
        + [{"cid": f"loc_{i}", "type": "loc", "fields": {"cid": f"loc_{i}", "name": f"Place {i}"}} for i in range(locations)]
    )
    (sandbox / "graph" / "project_graph.json").write_text(
        json.dumps({"format": "storyatom.graph/v1.5", "nodes": nodes, "edges": []}),
        encoding="utf-8",
    )
    return project


def test_phase1_contract_accepts_a_story_atom_graph(tmp_path: Path) -> None:
    """Story Atom's enrich stage lands cast and locations alongside scenes."""
    project = tmp_path / "project"
    _write_onboarding(project, {"pipelineEngine": "ensemble_v0_2_1"})
    _storyatom_graph(project, scenes=1, cast=1, locations=1)
    assert worker._phase1_skeleton_success_contract_issues(project) == []


def test_a_v5_graph_alone_no_longer_satisfies_the_contract(tmp_path: Path) -> None:
    """narrative_graph.v5.json is retired as the measure of "did it author?".

    A v5 file full of scenes proves only that a translate ran. If Story Atom
    wrote nothing, the project has no story, and the contract must say so.
    """
    project = tmp_path / "project"
    _write_onboarding(project, {"pipelineEngine": "ensemble_v0_2_1"})
    graph_dir = project / "graph"
    graph_dir.mkdir(parents=True)
    (graph_dir / "narrative_graph.v5.json").write_text(
        json.dumps(
            {
                "schema_version": 5,
                "scenes": [{"title": "Dawn"}],
                "cast": [{"cast_id": "cast_nova"}],
                "locations": [{"location_id": "loc_atrium"}],
            }
        ),
        encoding="utf-8",
    )
    assert worker._phase1_skeleton_success_contract_issues(project) == _SA_MISSING


def test_phase1_contract_flags_a_missing_story_atom_graph(tmp_path: Path) -> None:
    project = tmp_path / "project"
    _write_onboarding(project, {"pipelineEngine": "ensemble_v0_2_1"})
    assert worker._phase1_skeleton_success_contract_issues(project) == _SA_MISSING


def test_phase1_contract_flags_a_story_atom_graph_with_no_story(tmp_path: Path) -> None:
    # A declared cast and world with nothing indexed behind them. The chronology
    # is what the rest of the ladder reads -- scenes, beats, dialogue and states
    # all cite `chr_` -- so this is not an outline anyone can approve, however
    # populated the tab looks.
    project = tmp_path / "project"
    _write_onboarding(project, {"pipelineEngine": "ensemble_v0_2_1"})
    _storyatom_graph(project, scenes=0, moments=0, cast=1, locations=1)
    assert worker._phase1_skeleton_success_contract_issues(project) == [
        "Story Atom finished with no chronology after atom_outline "
        "(no chr_ nodes: the source was never indexed)"
    ]


def test_phase1_contract_accepts_an_outline_that_has_not_cut_scenes(tmp_path: Path) -> None:
    # The cut runs in stage 3, after the reference images are approved, so an
    # outline with a chronology and a world but no scenes has done all it owes.
    project = tmp_path / "project"
    _write_onboarding(project, {"pipelineEngine": "ensemble_v0_2_1"})
    _storyatom_graph(project, scenes=0, moments=3, cast=1, locations=1)
    assert worker._phase1_skeleton_success_contract_issues(project) == []


def test_phase1_contract_holds_every_project_to_the_same_check(tmp_path: Path) -> None:
    """A project with no pipelineEngine set is held to the same contract."""
    project = tmp_path / "project"
    _write_onboarding(project, {})
    assert worker._phase1_skeleton_success_contract_issues(project) == _SA_MISSING
