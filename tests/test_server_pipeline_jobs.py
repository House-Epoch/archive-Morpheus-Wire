from __future__ import annotations

import asyncio
import importlib
import json
import sys
import types
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image


def _load_server(monkeypatch, project_dir: Path):
    monkeypatch.setenv("PROJECT_DIR", str(project_dir))
    fake_xai_sdk = types.ModuleType("xai_sdk")

    class _FakeAsyncClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def close(self) -> None:
            return None

    fake_xai_sdk.AsyncClient = _FakeAsyncClient
    sys.modules["xai_sdk"] = fake_xai_sdk
    sys.modules.pop("server", None)
    import server

    return importlib.reload(server)


def test_build_pipeline_job_command_uses_resume_through_phase(tmp_path: Path, monkeypatch) -> None:
    server = _load_server(monkeypatch, tmp_path)

    command = server._build_pipeline_job_command(3)

    assert command[0] == sys.executable
    assert command[1].endswith("run_pipeline.py")
    assert command[2:] == [
        "--project",
        tmp_path.name,
        "--resume",
        "--through-phase",
        "3",
        "--live",
    ]


def test_build_pipeline_job_command_supports_skeleton_only_checkpoint(tmp_path: Path, monkeypatch) -> None:
    server = _load_server(monkeypatch, tmp_path)

    command = server._build_pipeline_job_command(1, skeleton_only=True)

    assert command[0] == sys.executable
    assert command[1].endswith("run_pipeline.py")
    assert command[2:] == [
        "--project",
        tmp_path.name,
        "--resume",
        "--through-phase",
        "1",
        "--skeleton-only",
        "--live",
    ]


def test_build_pipeline_job_command_runs_frame_generation_phase_directly(tmp_path: Path, monkeypatch) -> None:
    server = _load_server(monkeypatch, tmp_path)

    command = server._build_pipeline_job_command(5)

    assert command[0] == sys.executable
    assert command[1].endswith("run_pipeline.py")
    assert command[2:] == [
        "--project",
        tmp_path.name,
        "--phase",
        "5",
        "--live",
    ]


def test_batch_publish_missing_output_marks_item_failed(tmp_path: Path, monkeypatch) -> None:
    server = _load_server(monkeypatch, tmp_path)
    output = tmp_path / "frames" / "composed" / "f_001_gen.png"
    entry = {"success": True, "path": str(output)}

    published = server._publish_batch_handler_output(
        entry,
        None,
        output,
        handler="frame",
        asset_id="f_001",
    )
    response = server._batch_response([entry])

    assert published is False
    assert entry["success"] is False
    assert entry["error_detail"]["failure_type"] == "HANDLER_CONTRACT_ERROR"
    assert response["succeeded"] == 0
    assert response["failed"] == 1


def test_job_checkpoint_progress_treats_missing_frames_as_incomplete_phase_five(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "project_manifest.json").write_text(
        json.dumps(
            {
                "projectName": "Checkpoint Frames",
                "phases": {f"phase_{idx}": {"status": "complete"} for idx in range(5)},
                "frames": [{"frameId": "f_001"}],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    server = _load_server(monkeypatch, tmp_path)

    active_phase, progress = server._job_checkpoint_progress(5)

    assert active_phase == 5
    assert progress == 58


def test_job_progress_details_uses_phase_2_checkpoint_message(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "project_manifest.json").write_text(
        json.dumps(
            {
                "projectName": "Checkpoint Detail",
                "phases": {
                    "phase_0": {"status": "complete"},
                        "phase_1": {"status": "complete"},
                        "phase_2": {"status": "running"},
                    "phase_3": {"status": "ready"},
                },
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    checkpoint_path = tmp_path / "logs" / "pipeline" / "phase_2_checkpoint.json"
    checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
    checkpoint_path.write_text(
        json.dumps(
            {
                    "phase": 2,
                "stage": "skeleton_complete",
                "expected_scene_count": 6,
                "completed_scene_count": 3,
                "missing_scene_count": 3,
                "skeleton_exists": True,
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    server = _load_server(monkeypatch, tmp_path)

    active_phase, progress, message = server._job_progress_details(3)

    assert active_phase == 2
    assert 20 < progress < 30
    assert message == "Writing scene prose (3/6 scenes complete)..."


def test_resolve_worker_origin_picks_local_dev_when_flagged(tmp_path: Path, monkeypatch) -> None:
    """`_resolve_worker_origin()` stamps the claim-filter tag onto freshly
    queued rows. The explicit `SCREENWIRE_WORKER_ORIGIN` wins over every
    signal; absent that, `SCREENWIRE_LOCAL_DEV=1` flips the default to
    `local-dev`; otherwise the default is `deploy` so historical rows
    (pre-migration 20260429030000) remain claimable by Railway."""
    for name in ("SCREENWIRE_WORKER_ORIGIN", "SCREENWIRE_LOCAL_DEV"):
        monkeypatch.delenv(name, raising=False)
    server = _load_server(monkeypatch, tmp_path)

    assert server._resolve_worker_origin() == "deploy"

    monkeypatch.setenv("SCREENWIRE_LOCAL_DEV", "1")
    assert server._resolve_worker_origin() == "local-dev"

    monkeypatch.setenv("SCREENWIRE_WORKER_ORIGIN", "ci-smoke")
    assert server._resolve_worker_origin() == "ci-smoke"

    monkeypatch.delenv("SCREENWIRE_WORKER_ORIGIN", raising=False)
    monkeypatch.setenv("SCREENWIRE_LOCAL_DEV", "0")
    assert server._resolve_worker_origin() == "deploy"


def test_supabase_worker_payload_exposes_worker_origin(tmp_path: Path, monkeypatch) -> None:
    server = _load_server(monkeypatch, tmp_path)

    payload = server._supabase_job_to_worker_payload(
        {
            "id": "job_123",
            "job_key": "preproduction_build",
            "status": "running",
            "progress": 27,
            "message": "Running locally against live queue",
            "target_phase": 3,
            "active_phase": 2,
            "worker_name": "local-devhost-123",
            "payload": {
                "workerOrigin": "local-dev",
                "phaseNumbers": [3],
            },
        }
    )

    assert payload["workerName"] == "local-devhost-123"
    assert payload["workerOrigin"] == "local-dev"


def test_next_pipeline_target_stops_before_phase_three_until_pre_assets_approved(
    tmp_path: Path, monkeypatch
) -> None:
    server = _load_server(monkeypatch, tmp_path)

    manifest = {
        "phases": {
            "phase_0": {"status": "complete"},
            "phase_1": {"status": "complete"},
            "phase_2": {"status": "complete"},
            "phase_3": {"status": "ready"},
        }
    }

    assert server._next_pipeline_target(manifest, {}) is None
    assert server._next_pipeline_target(manifest, {"preAssetsApprovedAt": "2026-04-13T06:00:00Z"}) == (
        "preproduction_build",
        3,
    )
    assert server._next_pipeline_target(manifest, {"referencesApprovedAt": "2026-04-13T06:30:00Z"}) == (
        "preproduction_build",
        3,
    )


def test_checkpoint_state_sync_patches_user_project_row(tmp_path: Path, monkeypatch) -> None:
    server = _load_server(monkeypatch, tmp_path)
    calls: list[dict[str, object]] = []

    class _FakePersistence:
        async def update_user_project_checkpoint_state(self, project_id, approvals, *, current_gate):
            calls.append(
                {
                    "project_id": project_id,
                    "approvals": dict(approvals),
                    "current_gate": current_gate,
                }
            )

    monkeypatch.setattr(server, "get_supabase_persistence", lambda *_args, **_kwargs: _FakePersistence())

    asyncio.run(
        server._sync_checkpoint_state_to_supabase(
            "proj_123",
            {"skeletonApprovedAt": "2026-04-26T10:00:00Z"},
            current_gate=None,
        )
    )

    assert calls == [
        {
            "project_id": "proj_123",
            "approvals": {"skeletonApprovedAt": "2026-04-26T10:00:00Z"},
            "current_gate": None,
        }
    ]


def test_continue_references_gate_advances_to_phase4_after_pre_asset_approval(
    tmp_path: Path, monkeypatch
) -> None:
    """Regression: References-gate approval must advance to Phase 4 even when
    `phase_completion_state(3)` reports incomplete due to a graph desync
    (location/prop nodes missing storage_object_path while every reference
    asset is signable through screenwire_project_assets). Without this
    guarantee, approving the references gate re-spawned Phase 3 forever on
    the live deploy."""
    (tmp_path / "project_manifest.json").write_text(
        json.dumps(
            {
                "projectName": "Reference Loop",
                "phases": {
                    "phase_0": {"status": "complete"},
                    "phase_1": {"status": "complete"},
                    "phase_2": {"status": "complete"},
                    "phase_3": {"status": "ready"},
                },
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    workspace_state = tmp_path / "logs" / "ui_workspace_state.json"
    workspace_state.parent.mkdir(parents=True, exist_ok=True)
    workspace_state.write_text(
        json.dumps(
            {
                "approvals": {
                    "skeletonApprovedAt": "2026-04-26T10:00:00Z",
                    "preAssetsApprovedAt": "2026-04-26T11:25:12Z",
                }
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    server = _load_server(monkeypatch, tmp_path)

    spawn_calls: list[tuple[str, int]] = []

    async def _fake_spawn(job_name: str, target_phase: int, **_kwargs):
        spawn_calls.append((job_name, target_phase))
        return {}

    async def _fake_sync(*_args, **_kwargs):
        return None

    async def _fake_snapshot(_project_id: str):
        return {}

    monkeypatch.setattr(server, "_spawn_pipeline_phase_job", _fake_spawn)
    monkeypatch.setattr(server, "_sync_checkpoint_state_to_supabase", _fake_sync)
    monkeypatch.setattr(server, "_workspace_snapshot_async", _fake_snapshot)
    # Force `_phase_complete(3) == False` so the legacy branch would have
    # re-spawned Phase 3. The fix must short-circuit on `preAssetsApprovedAt`.
    monkeypatch.setattr(server, "_phase_complete", lambda _manifest, _phase: False)

    asyncio.run(server._continue_workflow_gate(tmp_path.name, "references"))

    assert spawn_calls == [("frame_generation", 5)], (
        "References-gate approval must advance to Phase 5 once reference "
        "assets have been approved, not re-spawn Phase 3."
    )

    # The approval bookkeeping must record `referencesApprovedAt` (the gate
    # the user clicked) — the legacy bug overwrote `preAssetsApprovedAt`
    # instead, leaving `referencesApprovedAt` empty and trapping the loop.
    saved_state = json.loads(workspace_state.read_text(encoding="utf-8"))
    assert saved_state["approvals"].get("referencesApprovedAt"), (
        "References-gate approval must stamp referencesApprovedAt."
    )


def test_continue_references_gate_without_pre_asset_approval_still_spawns_reference_build(
    tmp_path: Path, monkeypatch
) -> None:
    """Edge case: if a `references` gate fires before entity-review was ever
    approved (no `preAssetsApprovedAt`), treat it as the reference-build
    authorization so Phase 4 can populate references before frame generation."""
    (tmp_path / "project_manifest.json").write_text(
        json.dumps(
            {
                "projectName": "Reference First Touch",
                "phases": {
                    "phase_0": {"status": "complete"},
                    "phase_1": {"status": "complete"},
                    "phase_2": {"status": "complete"},
                    "phase_3": {"status": "ready"},
                },
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    workspace_state = tmp_path / "logs" / "ui_workspace_state.json"
    workspace_state.parent.mkdir(parents=True, exist_ok=True)
    workspace_state.write_text(
        json.dumps({"approvals": {"skeletonApprovedAt": "2026-04-26T10:00:00Z"}}, indent=2),
        encoding="utf-8",
    )
    server = _load_server(monkeypatch, tmp_path)

    spawn_calls: list[tuple[str, int]] = []

    async def _fake_spawn(job_name: str, target_phase: int, **_kwargs):
        spawn_calls.append((job_name, target_phase))
        return {}

    async def _fake_sync(*_args, **_kwargs):
        return None

    async def _fake_snapshot(_project_id: str):
        return {}

    monkeypatch.setattr(server, "_spawn_pipeline_phase_job", _fake_spawn)
    monkeypatch.setattr(server, "_sync_checkpoint_state_to_supabase", _fake_sync)
    monkeypatch.setattr(server, "_workspace_snapshot_async", _fake_snapshot)
    monkeypatch.setattr(server, "_phase_complete", lambda _manifest, _phase: False)

    asyncio.run(server._continue_workflow_gate(tmp_path.name, "references"))

    assert spawn_calls == [("reference_build", 4)], (
        "Without prior entity-review approval the references gate must still "
        "build Phase 4 references before frame generation."
    )


def test_pipeline_status_for_phase_splits_reference_generation(tmp_path: Path, monkeypatch) -> None:
    server = _load_server(monkeypatch, tmp_path)

    assert server._pipeline_status_for_phase(2) == "generating_assets"
    assert server._pipeline_status_for_phase(3) == "generating_assets"
    assert server._pipeline_status_for_phase(4) == "generating_references"
    assert server._pipeline_status_for_phase(5) == "generating_frames"


def test_next_pipeline_target_starts_skeleton_generation_when_outline_missing(
    tmp_path: Path, monkeypatch
) -> None:
    server = _load_server(monkeypatch, tmp_path)

    manifest = {
        "phases": {
            "phase_0": {"status": "complete"},
            "phase_1": {"status": "ready"},
            "phase_2": {"status": "ready"},
            "phase_3": {"status": "ready"},
        }
    }

    assert server._next_pipeline_target(manifest, {}) == ("skeleton_generation", 1)


def test_next_pipeline_target_pauses_when_outline_needs_approval(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "creative_output").mkdir(parents=True)
    (tmp_path / "creative_output" / "outline_skeleton.md").write_text("# Outline\n", encoding="utf-8")
    server = _load_server(monkeypatch, tmp_path)

    manifest = {
        "phases": {
            "phase_0": {"status": "complete"},
            "phase_1": {"status": "ready"},
            "phase_2": {"status": "ready"},
            "phase_3": {"status": "ready"},
        }
    }

    assert server._next_pipeline_target(manifest, {}) is None


def test_next_pipeline_target_resumes_preproduction_after_skeleton_approval(
    tmp_path: Path, monkeypatch
) -> None:
    (tmp_path / "creative_output").mkdir(parents=True)
    (tmp_path / "creative_output" / "outline_skeleton.md").write_text("# Outline\n", encoding="utf-8")
    server = _load_server(monkeypatch, tmp_path)

    manifest = {
        "phases": {
            "phase_0": {"status": "complete"},
            "phase_1": {"status": "ready"},
            "phase_2": {"status": "ready"},
            "phase_3": {"status": "ready"},
        }
    }

    assert server._next_pipeline_target(manifest, {"skeletonApprovedAt": "2026-04-13T06:00:00Z"}) == (
        "preproduction_build",
        3,
    )


def test_next_pipeline_target_uses_approvals_for_later_resume_jobs(tmp_path: Path, monkeypatch) -> None:
    server = _load_server(monkeypatch, tmp_path)

    manifest = {
        "phases": {
            "phase_0": {"status": "complete"},
            "phase_1": {"status": "complete"},
            "phase_2": {"status": "complete"},
            "phase_3": {"status": "complete"},
            "phase_4": {"status": "ready"},
            "phase_5": {"status": "ready"},
        }
    }

    assert server._next_pipeline_target(manifest, {"referencesApprovedAt": "2026-04-13T07:00:00Z"}) == (
        "frame_generation",
        5,
    )
    assert server._next_pipeline_target(
        manifest
        | {
            "phases": manifest["phases"]
            | {"phase_4": {"status": "complete"}, "phase_5": {"status": "complete"}}
        },
        {"referencesApprovedAt": "2026-04-13T07:00:00Z", "timelineApprovedAt": "2026-04-13T07:05:00Z"},
    ) == ("video_generation", 6)


def test_next_pipeline_target_repairs_incomplete_frames_before_video(tmp_path: Path, monkeypatch) -> None:
    server = _load_server(monkeypatch, tmp_path)

    manifest = {
        "phases": {
            "phase_0": {"status": "complete"},
            "phase_1": {"status": "complete"},
            "phase_2": {"status": "complete"},
            "phase_3": {"status": "complete"},
            "phase_4": {"status": "complete"},
            "phase_5": {"status": "complete"},
        }
    }

    assert server._next_pipeline_target(
        manifest,
        {"referencesApprovedAt": "2026-04-13T07:00:00Z", "timelineApprovedAt": "2026-04-13T07:05:00Z"},
        {"expectedFrameCount": 4, "composedFrameCount": 3, "clipCount": 0},
    ) == ("frame_generation", 5)


def test_next_pipeline_target_repairs_incomplete_clips_even_after_phase_complete(tmp_path: Path, monkeypatch) -> None:
    server = _load_server(monkeypatch, tmp_path)

    manifest = {
        "phases": {
            "phase_0": {"status": "complete"},
            "phase_1": {"status": "complete"},
            "phase_2": {"status": "complete"},
            "phase_3": {"status": "complete"},
            "phase_4": {"status": "complete"},
            "phase_5": {"status": "complete"},
        }
    }

    assert server._next_pipeline_target(
        manifest,
        {"referencesApprovedAt": "2026-04-13T07:00:00Z", "timelineApprovedAt": "2026-04-13T07:05:00Z"},
        {"expectedFrameCount": 4, "composedFrameCount": 4, "clipCount": 3},
    ) == ("video_generation", 6)


def test_next_pipeline_target_replays_dirty_frame_phase_even_when_artifacts_exist(tmp_path: Path, monkeypatch) -> None:
    server = _load_server(monkeypatch, tmp_path)

    manifest = {
        "phases": {
            "phase_0": {"status": "complete"},
            "phase_1": {"status": "complete"},
            "phase_2": {"status": "complete"},
            "phase_3": {"status": "complete"},
            "phase_4": {"status": "complete"},
            "phase_5": {"status": "complete"},
        }
    }

    assert server._next_pipeline_target(
        manifest,
        {"referencesApprovedAt": "2026-04-13T07:00:00Z"},
        {"expectedFrameCount": 4, "composedFrameCount": 4, "clipCount": 4},
        {"phase_5": {"phase": 5}},
    ) == ("frame_generation", 5)


def test_next_pipeline_target_replays_dirty_graph_phase_after_skeleton_approval(
    tmp_path: Path, monkeypatch
) -> None:
    server = _load_server(monkeypatch, tmp_path)

    manifest = {
        "phases": {
            "phase_0": {"status": "complete"},
            "phase_1": {"status": "complete"},
            "phase_2": {"status": "complete"},
            "phase_3": {"status": "complete"},
            "phase_4": {"status": "complete"},
            "phase_5": {"status": "complete"},
        }
    }

    assert server._next_pipeline_target(
        manifest,
        {"skeletonApprovedAt": "2026-04-13T06:00:00Z"},
        {"expectedFrameCount": 4, "composedFrameCount": 4, "clipCount": 4},
        {"phase_3": {"phase": 3}},
    ) == ("preproduction_build", 3)


def test_next_pipeline_target_replays_dirty_asset_phase_after_pre_assets_approval(
    tmp_path: Path, monkeypatch
) -> None:
    server = _load_server(monkeypatch, tmp_path)

    manifest = {
        "phases": {
            "phase_0": {"status": "complete"},
            "phase_1": {"status": "complete"},
            "phase_2": {"status": "complete"},
            "phase_3": {"status": "complete"},
            "phase_4": {"status": "complete"},
            "phase_5": {"status": "complete"},
        }
    }

    assert server._next_pipeline_target(
        manifest,
        {"preAssetsApprovedAt": "2026-04-13T06:10:00Z"},
        {"expectedFrameCount": 4, "composedFrameCount": 4, "clipCount": 4},
        {"phase_3": {"phase": 3}},
    ) == ("preproduction_build", 3)


def test_next_pipeline_target_returns_none_when_phase_three_is_blocked(tmp_path: Path, monkeypatch) -> None:
    """Phase-3 partial checkpoint (2026-04-24): a blocked phase is
    terminal-but-not-advanceable. PipelineCatchup must NOT re-queue the
    preproduction_build job — the operator path back to runnable is
    /clear-failure + /retry after healing the underlying references.
    Returning a next_target here would recreate the infinite loop on
    `interknotted_*` that motivated the fix."""
    server = _load_server(monkeypatch, tmp_path)

    manifest = {
        "phases": {
            "phase_0": {"status": "complete"},
            "phase_1": {"status": "complete"},
            "phase_2": {"status": "complete"},
            "phase_3": {
                "status": "blocked",
                "blockedReason": "reference_assets_incomplete",
                "blockedAt": "2026-04-24T08:59:00Z",
                "blockedDetails": {
                    "reference_ready": 3,
                    "reference_expected": 5,
                },
            },
        }
    }

    assert server._next_pipeline_target(manifest, {}) is None
    assert server._phase_blocked(manifest, 3) is True
    assert server._phase_blocked(manifest, 2) is False


def test_next_pipeline_target_replays_dirty_video_phase_even_when_clips_exist(tmp_path: Path, monkeypatch) -> None:
    server = _load_server(monkeypatch, tmp_path)

    manifest = {
        "phases": {
            "phase_0": {"status": "complete"},
            "phase_1": {"status": "complete"},
            "phase_2": {"status": "complete"},
            "phase_3": {"status": "complete"},
            "phase_4": {"status": "complete"},
            "phase_5": {"status": "complete"},
        }
    }

    assert server._next_pipeline_target(
        manifest,
        {"referencesApprovedAt": "2026-04-13T07:00:00Z", "timelineApprovedAt": "2026-04-13T07:05:00Z"},
        {"expectedFrameCount": 4, "composedFrameCount": 4, "clipCount": 4},
        {"phase_6": {"phase": 6}},
    ) == ("video_generation", 6)


def test_storyboard_and_timeline_compat_routes_delegate_to_gate_approval(tmp_path: Path, monkeypatch) -> None:
    server = _load_server(monkeypatch, tmp_path)
    client = TestClient(server.app)

    calls: list[tuple[str, str]] = []

    async def _fake_continue(project_id: str, gate: str) -> dict[str, object]:
        calls.append((project_id, gate))
        return {
            "storyboardFrames": [{"id": "sb_001"}],
            "timelineFrames": [{"id": "fr_001"}],
        }

    monkeypatch.setattr(server, "_continue_workflow_gate", _fake_continue)

    storyboard_response = client.post(f"/api/projects/{tmp_path.name}/storyboard/approve")
    timeline_generate_response = client.post(f"/api/projects/{tmp_path.name}/timeline/generate")
    timeline_approve_response = client.post(f"/api/projects/{tmp_path.name}/timeline/approve")

    assert storyboard_response.status_code == 200
    assert storyboard_response.json() == [{"id": "sb_001"}]
    assert timeline_generate_response.status_code == 200
    assert timeline_generate_response.json() == [{"id": "fr_001"}]
    assert timeline_approve_response.status_code == 200
    assert timeline_approve_response.json() == [{"id": "fr_001"}]
    assert calls == [
        (tmp_path.name, "references"),
        (tmp_path.name, "references"),
        (tmp_path.name, "timeline"),
    ]


def test_ensure_pipeline_catchup_respawns_frame_generation_when_artifacts_are_partial(tmp_path: Path, monkeypatch) -> None:
    server = _load_server(monkeypatch, tmp_path)

    (tmp_path / "project_manifest.json").write_text(
        json.dumps(
            {
                "projectName": "Auto Heal",
                "phases": {
                    "phase_0": {"status": "complete"},
                    "phase_1": {"status": "complete"},
                    "phase_2": {"status": "complete"},
                    "phase_3": {"status": "complete"},
                    "phase_4": {"status": "complete"},
                    "phase_5": {"status": "complete"},
                },
                "frames": [
                    {"frameId": "f_001", "generatedImagePath": "frames/composed/f_001_gen.png"},
                    {"frameId": "f_002"},
                ],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    workspace_state = tmp_path / "logs" / "ui_workspace_state.json"
    workspace_state.parent.mkdir(parents=True, exist_ok=True)
    workspace_state.write_text(
        json.dumps(
            {
                "approvals": {
                    "referencesApprovedAt": "2026-04-13T07:00:00Z",
                    "timelineApprovedAt": "2026-04-13T07:05:00Z",
                }
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    frame_path = tmp_path / "frames" / "composed" / "f_001_gen.png"
    frame_path.parent.mkdir(parents=True, exist_ok=True)
    frame_path.write_bytes(b"png")

    calls: list[tuple[str, int, dict[str, object]]] = []

    async def _fake_spawn(job_name: str, target_phase: int, **kwargs):
        calls.append((job_name, target_phase, kwargs))
        return {}

    monkeypatch.setattr(server, "_spawn_pipeline_phase_job", _fake_spawn)
    server.ui_pipeline_jobs.clear()

    asyncio.run(server._ensure_pipeline_catchup(tmp_path.name))

    assert calls
    assert calls[0][0:2] == ("frame_generation", 5)
    assert calls[0][2]["prelaunch_message"] == "Applying review updates before frame generation..."


def test_ensure_pipeline_catchup_runs_overlay_self_heal_when_phase3_storage_pointers_are_missing(
    tmp_path: Path, monkeypatch
) -> None:
    """Phase C1 regression: existing live projects whose worker uploaded
    entity assets *before* the graph storage-pointer fix shipped have
    `screenwire_project_assets` rows but no graph `storage_object_path`.
    Catchup must run `_overlay_asset_index_onto_local_graph` to back-fill
    the graph from the DB; without this self-heal the manifest claims
    phase_3 complete while `phase_completion_state(3)` keeps returning
    False and `_next_pipeline_target` re-queues Phase 3 forever."""
    # `_overlay_asset_index_onto_local_graph` looks the graph up at
    # `PROJECTS_ROOT / project_id`. Point the projects-root env var at
    # `tmp_path.parent` so that resolution lands inside the test's tmpdir.
    monkeypatch.setenv("SCREENWIRE_PROJECTS_ROOT", str(tmp_path.parent))
    (tmp_path / "project_manifest.json").write_text(
        json.dumps(
            {
                "projectName": "Cold Pod Heal",
                "phases": {
                    "phase_0": {"status": "complete"},
                    "phase_1": {"status": "complete"},
                    "phase_2": {"status": "complete"},
                    "phase_3": {"status": "complete"},
                    "phase_4": {"status": "complete"},
                },
                "cast": [{"castId": "cast_julie", "compositePath": "cast/composites/cast_julie_ref.png"}],
                "locations": [{"locationId": "loc_field", "primaryImagePath": "locations/primary/loc_field.png"}],
                "props": [{"propId": "prop_football", "imagePath": "props/generated/prop_football.png"}],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    workspace_state = tmp_path / "logs" / "ui_workspace_state.json"
    workspace_state.parent.mkdir(parents=True, exist_ok=True)
    workspace_state.write_text(
        json.dumps({"approvals": {"preAssetsApprovedAt": "2026-04-26T11:25:12Z"}}, indent=2),
        encoding="utf-8",
    )

    # Graph with cast/location/prop nodes but no storage_object_path on
    # any of them — the exact live-bug shape. Cinematic tags satisfy the
    # phase_3 graphing check so it's only phase_4 reference population that mismatches.
    graph_path = tmp_path / "graph" / "narrative_graph.json"
    graph_path.parent.mkdir(parents=True, exist_ok=True)
    graph_path.write_text(
        json.dumps(
            {
                "cast": {
                    "cast_julie": {
                        "cast_id": "cast_julie",
                        "composite_path": "cast/composites/cast_julie_ref.png",
                    }
                },
                "locations": {
                    "loc_field": {
                        "location_id": "loc_field",
                        "primary_image_path": "locations/primary/loc_field.png",
                    }
                },
                "props": {
                    "prop_football": {
                        "prop_id": "prop_football",
                        "image_path": "props/generated/prop_football.png",
                    }
                },
                "frames": {
                    "f_001": {
                        "frame_id": "f_001",
                        "cinematic_tag": {"tag": "establishing"},
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    server = _load_server(monkeypatch, tmp_path)

    overlay_calls: list[str] = []
    spawn_calls: list[tuple[str, int]] = []

    class _FakePersistence:
        async def list_project_assets(self, project_id: str, *, asset_kinds=None):
            overlay_calls.append(project_id)
            return [
                {
                    "logical_path": "cast/composites/cast_julie_ref.png",
                    "storage_bucket": "project-assets",
                    "storage_object_path": "owner/proj/cast/composites/cast_julie_ref.png",
                },
                {
                    "logical_path": "locations/primary/loc_field.png",
                    "storage_bucket": "project-assets",
                    "storage_object_path": "owner/proj/locations/primary/loc_field.png",
                },
                {
                    "logical_path": "props/generated/prop_football.png",
                    "storage_bucket": "project-assets",
                    "storage_object_path": "owner/proj/props/generated/prop_football.png",
                },
            ]

        async def upsert_graph_snapshot(self, _project_dir, *, reason: str):
            return {"reason": reason}

    async def _fake_spawn(job_name: str, target_phase: int, **_kwargs):
        spawn_calls.append((job_name, target_phase))
        return {}

    monkeypatch.setattr(server, "get_supabase_persistence", lambda *_args, **_kwargs: _FakePersistence())
    monkeypatch.setattr(server, "_spawn_pipeline_phase_job", _fake_spawn)
    # Force the local-execution branch so `_active_queue_jobs` isn't consulted.
    monkeypatch.setattr(server, "_queue_execution_enabled", lambda: False)
    server.ui_pipeline_jobs.clear()

    asyncio.run(server._ensure_pipeline_catchup(tmp_path.name))

    # Overlay must have been invoked exactly once for this project.
    assert overlay_calls == [tmp_path.name]

    # The graph file is now patched with storage pointers for every entity
    # whose `screenwire_project_assets` row was returned.
    patched_graph = json.loads(graph_path.read_text(encoding="utf-8"))
    assert patched_graph["cast"]["cast_julie"]["storage_object_path"].endswith("cast_julie_ref.png")
    assert patched_graph["locations"]["loc_field"]["storage_object_path"].endswith("loc_field.png")
    assert patched_graph["props"]["prop_football"]["storage_object_path"].endswith("prop_football.png")

    # With the graph back-filled, `_next_pipeline_target` advances past
    # Phase 4 instead of re-queueing it. (No phase 5 spawn either because
    # `referencesApprovedAt` is not set in this fixture; the user still
    # has to approve the references gate. The non-spawn is the test:
    # before C1 the catchup spawned `reference_build, 4` here.)
    assert ("preproduction_build", 3) not in spawn_calls
    assert ("reference_build", 4) not in spawn_calls


def test_project_scoped_file_route_serves_assets_for_active_project(tmp_path: Path, monkeypatch) -> None:
    asset_path = tmp_path / "cast" / "composites" / "cast_001_ref.png"
    asset_path.parent.mkdir(parents=True, exist_ok=True)
    asset_path.write_bytes(b"\x89PNG\r\n\x1a\n")

    # Disable Supabase persistence so the file endpoint serves from disk.
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)
    server = _load_server(monkeypatch, tmp_path)
    client = TestClient(server.app)

    response = client.get(f"/api/projects/{tmp_path.name}/file/cast/composites/cast_001_ref.png")

    assert response.status_code == 200
    assert response.content.startswith(b"\x89PNG")


def test_project_scoped_thumbnail_route_serves_resized_derivative(tmp_path: Path, monkeypatch) -> None:
    asset_path = tmp_path / "frames" / "composed" / "f_001_gen.png"
    asset_path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (1600, 900), color=(32, 54, 88)).save(asset_path, "PNG")

    server = _load_server(monkeypatch, tmp_path)
    client = TestClient(server.app)

    response = client.get(f"/api/projects/{tmp_path.name}/thumbnail/frames/composed/f_001_gen.png?w=320&h=180&format=png")

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.content.startswith(b"\x89PNG")


def test_normalize_video_request_duration_rounds_up_to_whole_seconds(tmp_path: Path, monkeypatch) -> None:
    server = _load_server(monkeypatch, tmp_path)

    assert server._normalize_video_request_duration(2.0) == 2
    assert server._normalize_video_request_duration(2.1) == 3
    assert server._normalize_video_request_duration(14.2) == 10
    assert server._normalize_video_request_duration(0.5) == 2


def test_spawn_pipeline_job_preserves_invalidations_created_after_start(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("SCREENWIRE_EXECUTION_MODE", "local")
    (tmp_path / "project_manifest.json").write_text(
        json.dumps(
            {
                "projectName": "Mid Run Dirty",
                "phases": {f"phase_{idx}": {"status": "complete"} for idx in range(7)},
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    workspace_state = tmp_path / "logs" / "ui_workspace_state.json"
    workspace_state.parent.mkdir(parents=True, exist_ok=True)
    workspace_state.write_text(json.dumps({"approvals": {}}, indent=2), encoding="utf-8")

    server = _load_server(monkeypatch, tmp_path)
    hold = asyncio.Event()
    catchup_calls: list[str] = []

    class _FakeProc:
        def __init__(self):
            self.returncode = None

        async def communicate(self):
            await hold.wait()
            self.returncode = 0
            return (b"", b"")

    async def _fake_create_subprocess_exec(*_args, **_kwargs):
        return _FakeProc()

    async def _fake_ensure(project_id: str):
        catchup_calls.append(project_id)

    monkeypatch.setattr(server.asyncio, "create_subprocess_exec", _fake_create_subprocess_exec)
    monkeypatch.setattr(server, "_job_checkpoint_progress", lambda _target_phase: (4, 64))
    monkeypatch.setattr(server, "_ensure_pipeline_catchup", _fake_ensure)
    server.ui_pipeline_jobs.clear()

    async def _exercise() -> None:
        await server._spawn_pipeline_phase_job("frame_generation", 4)
        await asyncio.sleep(0.05)
        state = json.loads(workspace_state.read_text(encoding="utf-8"))
        state["pipelineInvalidations"] = {
            "phase_4": {
                "phase": 4,
                "dirtyAt": "9999-12-31T23:59:59+00:00",
                "reason": "graph_downstream_updated",
            }
        }
        workspace_state.write_text(json.dumps(state, indent=2), encoding="utf-8")
        hold.set()
        for _ in range(20):
            if catchup_calls:
                break
            await asyncio.sleep(0.05)

    asyncio.run(_exercise())

    state = json.loads(workspace_state.read_text(encoding="utf-8"))
    assert "phase_4" in state["pipelineInvalidations"]
    assert catchup_calls == [tmp_path.name]


def test_ensure_pipeline_catchup_starts_video_preflight_repair_for_invalid_timeline_approval(
    tmp_path: Path, monkeypatch
) -> None:
    (tmp_path / "project_manifest.json").write_text(
        json.dumps(
            {
                "projectName": "Video Gate Reset",
                "phases": {
                    "phase_0": {"status": "complete"},
                    "phase_1": {"status": "complete"},
                    "phase_2": {"status": "complete"},
                    "phase_3": {"status": "complete"},
                    "phase_4": {"status": "complete"},
                    "phase_5": {"status": "ready"},
                },
                "frames": [
                    {"frameId": "f_001", "generatedImagePath": "frames/composed/f_001_gen.png"},
                ],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    workspace_state = tmp_path / "logs" / "ui_workspace_state.json"
    workspace_state.parent.mkdir(parents=True, exist_ok=True)
    workspace_state.write_text(
        json.dumps(
            {
                "approvals": {
                    "referencesApprovedAt": "2026-04-13T07:00:00Z",
                    "timelineApprovedAt": "2026-04-13T07:05:00Z",
                }
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    frame_path = tmp_path / "frames" / "composed" / "f_001_gen.png"
    frame_path.parent.mkdir(parents=True, exist_ok=True)
    frame_path.write_bytes(b"png")

    server = _load_server(monkeypatch, tmp_path)
    phase_calls: list[tuple[str, int, dict[str, object]]] = []
    repair_calls: list[str] = []

    async def _fake_spawn(job_name: str, target_phase: int, **kwargs):
        phase_calls.append((job_name, target_phase, kwargs))
        return {}

    async def _fake_repair():
        repair_calls.append("repair")
        return {}

    monkeypatch.setattr(server, "_spawn_pipeline_phase_job", _fake_spawn)
    monkeypatch.setattr(server, "_spawn_video_preflight_repair_job", _fake_repair)
    monkeypatch.setattr(
        server,
        "_video_generation_preflight_error",
        lambda: "f_001: incomplete shot packet for video prompt assembly; missing shot, angle, movement",
    )
    server.ui_pipeline_jobs.clear()

    asyncio.run(server._ensure_pipeline_catchup(tmp_path.name))

    state = json.loads(workspace_state.read_text(encoding="utf-8"))
    approvals = state["approvals"]
    assert approvals["timelineApprovedAt"] == "2026-04-13T07:05:00Z"
    assert "pipelineInvalidations" not in state
    assert repair_calls == ["repair"]
    assert phase_calls == []


def test_clear_invalid_video_generation_state_can_preserve_timeline_approval(
    tmp_path: Path, monkeypatch
) -> None:
    workspace_state = tmp_path / "logs" / "ui_workspace_state.json"
    workspace_state.parent.mkdir(parents=True, exist_ok=True)
    workspace_state.write_text(
        json.dumps(
            {
                "approvals": {
                    "referencesApprovedAt": "2026-04-13T07:00:00Z",
                    "timelineApprovedAt": "2026-04-13T07:05:00Z",
                }
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    server = _load_server(monkeypatch, tmp_path)

    asyncio.run(
        server._clear_invalid_video_generation_state(
            "repair failed",
            source="video_preflight_repair",
            preserve_approval=True,
        )
    )

    state = json.loads(workspace_state.read_text(encoding="utf-8"))
    assert state["approvals"]["timelineApprovedAt"] == "2026-04-13T07:05:00Z"
    assert state["pipelineInvalidations"]["phase_6"]["reason"] == "video_generation_preflight_failed"
    assert state["pipelineInvalidations"]["phase_6"]["source"] == "video_preflight_repair"


def test_workspace_snapshot_reports_video_generation_when_preflight_repair_is_running(
    tmp_path: Path, monkeypatch
) -> None:
    server = _load_server(monkeypatch, tmp_path)
    server.ui_pipeline_jobs.clear()
    server.ui_pipeline_jobs["video_preflight_repair"] = {
        "id": "video_preflight_repair",
        "name": "Video Prep Repair",
        "status": "running",
        "progress": 12,
        "message": "Repairing timeline direction on 35 frame(s)...",
        "process": None,
        "phaseNumbers": [6],
        "activePhase": 6,
        "targetPhase": 6,
    }

    monkeypatch.setattr(
        server,
        "build_workspace_snapshot",
        lambda project_id, _project_dir: {
            "project": {
                "id": project_id,
                "name": "Video Resume",
                "status": "timeline_review",
                "progress": 82,
            }
        },
    )

    snapshot = server._workspace_snapshot(tmp_path.name)

    assert snapshot["project"]["status"] == "generating_video"
    assert snapshot["project"]["progress"] == 82


def test_cancel_ui_pipeline_job_clears_timeline_approval_and_removes_worker(
    tmp_path: Path, monkeypatch
) -> None:
    workspace_state = tmp_path / "logs" / "ui_workspace_state.json"
    workspace_state.parent.mkdir(parents=True, exist_ok=True)
    workspace_state.write_text(
        json.dumps(
            {
                "approvals": {
                    "referencesApprovedAt": "2026-04-13T07:00:00Z",
                    "timelineApprovedAt": "2026-04-13T07:05:00Z",
                }
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    server = _load_server(monkeypatch, tmp_path)
    job = {
        "id": "video_generation",
        "name": "Video Generation",
        "status": "running",
        "progress": 83,
        "message": "Generating approved video clips...",
        "process": None,
        "task": None,
        "targetPhase": 5,
    }
    server.ui_pipeline_jobs.clear()
    server.ui_pipeline_jobs["video_generation"] = job

    asyncio.run(server._cancel_ui_pipeline_job(job))

    state = json.loads(workspace_state.read_text(encoding="utf-8"))
    assert "timelineApprovedAt" not in state["approvals"]
    assert state["pipelineInvalidations"]["phase_5"]["reason"] == "stopped_by_user"
    assert "video_generation" not in server.ui_pipeline_jobs


def test_cancel_project_workers_route_stops_running_video_generation(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("SCREENWIRE_EXECUTION_MODE", "local")
    workspace_state = tmp_path / "logs" / "ui_workspace_state.json"
    workspace_state.parent.mkdir(parents=True, exist_ok=True)
    workspace_state.write_text(
        json.dumps(
            {
                "approvals": {
                    "referencesApprovedAt": "2026-04-13T07:00:00Z",
                    "timelineApprovedAt": "2026-04-13T07:05:00Z",
                }
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (tmp_path / "project_manifest.json").write_text(
        json.dumps({"projectName": "Stop Route", "phases": {}, "frames": []}, indent=2),
        encoding="utf-8",
    )

    server = _load_server(monkeypatch, tmp_path)
    server.ui_pipeline_jobs.clear()
    server.ui_pipeline_jobs["video_generation"] = {
        "id": "video_generation",
        "name": "Video Generation",
        "status": "running",
        "progress": 83,
        "message": "Generating approved video clips...",
        "process": None,
        "task": None,
        "targetPhase": 5,
    }
    client = TestClient(server.app)

    response = client.post(f"/api/projects/{tmp_path.name}/workers/cancel")

    assert response.status_code == 200
    assert response.json()["cancelled"] == ["video_generation"]
    state = json.loads(workspace_state.read_text(encoding="utf-8"))
    assert "timelineApprovedAt" not in state["approvals"]


def test_request_changes_cancels_in_flight_queue_job_above_revoke_threshold(
    tmp_path: Path, monkeypatch
) -> None:
    """Revoking a gate via /request-changes must cancel any in-flight queue
    job whose target_phase the now-revoked approval authorised. Without
    this the worker keeps composing/rendering against a gate the user has
    explicitly retracted, burning Replicate spend on output that will be
    invalidated the moment the run finishes.

    Threshold: timeline → cancel target_phase >= 6. The phase-3 job in
    this fixture is below the threshold and must be left alone.
    """
    monkeypatch.setenv("SCREENWIRE_EXECUTION_MODE", "queue")
    workspace_state = tmp_path / "logs" / "ui_workspace_state.json"
    workspace_state.parent.mkdir(parents=True, exist_ok=True)
    workspace_state.write_text(
        json.dumps(
            {
                "approvals": {
                    "skeletonApprovedAt": "2026-04-13T07:00:00Z",
                    "preAssetsApprovedAt": "2026-04-13T07:01:00Z",
                    "referencesApprovedAt": "2026-04-13T07:02:00Z",
                    "timelineApprovedAt": "2026-04-13T07:05:00Z",
                }
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (tmp_path / "project_manifest.json").write_text(
        json.dumps({"projectName": "Revoke Cancels", "phases": {}, "frames": []}, indent=2),
        encoding="utf-8",
    )

    server = _load_server(monkeypatch, tmp_path)

    update_calls: list[dict[str, object]] = []

    class _FakePersistence:
        async def list_pipeline_jobs(self, _project_id: str, *, include_terminal: bool = True):
            return [
                {
                        "job_key": "video_generation",
                        "project_id": tmp_path.name,
                        "status": "running",
                        "target_phase": 6,
                        "active_phase": 6,
                    "progress": 30,
                    "payload": {},
                    "result": {},
                    "worker_name": "fake-worker",
                },
                {
                    "job_key": "preproduction_build",
                    "project_id": tmp_path.name,
                    "status": "queued",
                    "target_phase": 3,
                    "active_phase": 3,
                    "progress": 0,
                    "payload": {},
                    "result": {},
                    "worker_name": "",
                },
            ]

        async def update_pipeline_job(self, **kwargs):
            update_calls.append(kwargs)
            return kwargs

        async def update_user_project_checkpoint_state(self, *_args, **_kwargs):
            return None

        async def sync_project_tree(self, _dir: Path):
            return {"synced": 0}

    persistence = _FakePersistence()
    monkeypatch.setattr(server, "get_supabase_persistence", lambda *_a, **_k: persistence)

    async def _fake_snapshot(project_id: str):
        return {"project": {"id": project_id, "status": "reference_review", "progress": 50}}

    monkeypatch.setattr(server, "_workspace_snapshot_async", _fake_snapshot)

    client = TestClient(server.app)
    response = client.post(
        f"/api/projects/{tmp_path.name}/request-changes",
        json={"gate": "timeline", "feedback": "needs more cinematic timing"},
    )

    assert response.status_code == 200, response.text

    cancel_invocations = [c for c in update_calls if c.get("status") == "cancel_requested"]
    assert len(cancel_invocations) == 1, cancel_invocations
    assert cancel_invocations[0]["cancel_requested"] is True
    assert cancel_invocations[0]["target_phase"] == 6
    assert cancel_invocations[0]["job_key"] == "video_generation"
    # Phase-3 job is below the threshold for a timeline revoke and must
    # not be cancelled — that work is still authorised by the upstream
    # references approval which was not revoked by this request.
    assert all(c.get("job_key") != "preproduction_build" for c in cancel_invocations)

    state = json.loads(workspace_state.read_text(encoding="utf-8"))
    assert "timelineApprovedAt" not in state["approvals"]
    assert state["approvals"]["referencesApprovedAt"] == "2026-04-13T07:02:00Z"


def test_target_phase_threshold_for_gate_revoke_maps_each_gate(tmp_path: Path, monkeypatch) -> None:
    """Pure mapping check — keeps the gate→phase contract documented and
    catches accidental regressions in the helper."""
    server = _load_server(monkeypatch, tmp_path)
    assert server._target_phase_threshold_for_gate_revoke("skeleton") == 2
    assert server._target_phase_threshold_for_gate_revoke("entity_review") == 4
    assert server._target_phase_threshold_for_gate_revoke("pre_assets") == 4
    assert server._target_phase_threshold_for_gate_revoke("references") == 5
    assert server._target_phase_threshold_for_gate_revoke("timeline") == 6
    assert server._target_phase_threshold_for_gate_revoke("unknown") is None


def test_spawn_pipeline_job_queues_remote_work_when_execution_mode_is_queue(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("SCREENWIRE_EXECUTION_MODE", "queue")
    server = _load_server(monkeypatch, tmp_path)

    class _FakePersistence:
        def __init__(self) -> None:
            self.updated: list[dict[str, object]] = []
            self.synced: list[Path] = []

        async def list_pipeline_jobs(self, _project_id: str, *, include_terminal: bool = True):
            return []

        async def sync_project_tree(self, project_dir: Path):
            self.synced.append(project_dir)
            return {"synced": 3, "skipped": 1}

        async def update_pipeline_job(self, **kwargs):
            self.updated.append(kwargs)
            return kwargs

    persistence = _FakePersistence()
    monkeypatch.setattr(server, "get_supabase_persistence", lambda *_args, **_kwargs: persistence)
    server.ui_pipeline_jobs.clear()

    job = asyncio.run(server._spawn_pipeline_phase_job("frame_generation", 4, display_name="Frame Generation"))

    assert job["status"] == "queued"
    assert job["id"] == "frame_generation"
    assert server.ui_pipeline_jobs == {}
    assert persistence.synced == [tmp_path]
    assert persistence.updated
    assert persistence.updated[0]["status"] == "queued"
    assert persistence.updated[0]["job_key"] == "frame_generation"


def test_spawn_pipeline_job_does_not_fallback_to_local_when_queue_enqueue_fails(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("SCREENWIRE_EXECUTION_MODE", "queue")
    (tmp_path / "project_manifest.json").write_text(
        json.dumps(
            {
                "projectName": "Queue Fallback",
                "phases": {"phase_0": {"status": "complete"}},
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    server = _load_server(monkeypatch, tmp_path)

    class _FailingPersistence:
        async def list_pipeline_jobs(self, _project_id: str, *, include_terminal: bool = True):
            return []

        async def sync_project_tree(self, _project_dir: Path):
            raise RuntimeError("storage sync unavailable")

    subprocess_calls = 0
    async def _fake_create_subprocess_exec(*_args, **_kwargs):
        nonlocal subprocess_calls
        subprocess_calls += 1
        raise AssertionError("queue mode must not fall back to local subprocess execution")

    monkeypatch.setattr(server, "get_supabase_persistence", lambda *_args, **_kwargs: _FailingPersistence())
    monkeypatch.setattr(server.asyncio, "create_subprocess_exec", _fake_create_subprocess_exec)
    server.ui_pipeline_jobs.clear()

    async def _exercise() -> None:
        with pytest.raises(server.HTTPException) as exc_info:
            await server._spawn_pipeline_phase_job("preproduction_build", 3, display_name="Preproduction Build")
        assert exc_info.value.status_code == 503
        assert exc_info.value.detail["error"] == "queue_enqueue_failed"

    asyncio.run(_exercise())
    assert subprocess_calls == 0
    assert server.ui_pipeline_jobs == {}


def test_ensure_pipeline_catchup_does_not_duplicate_remote_queue_jobs(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("SCREENWIRE_EXECUTION_MODE", "queue")
    server = _load_server(monkeypatch, tmp_path)

    class _FakePersistence:
        async def list_pipeline_jobs(self, _project_id: str, *, include_terminal: bool = True):
            return [
                {
                    "job_key": "frame_generation",
                    "status": "queued",
                    "progress": 40,
                    "message": "Queued: Generating approved frames...",
                    "target_phase": 4,
                    "active_phase": 4,
                }
            ]

    spawn_calls: list[tuple[str, int]] = []

    async def _fake_spawn(job_name: str, target_phase: int, **_kwargs):
        spawn_calls.append((job_name, target_phase))
        return {}

    monkeypatch.setattr(server, "get_supabase_persistence", lambda *_args, **_kwargs: _FakePersistence())
    monkeypatch.setattr(server, "_spawn_pipeline_phase_job", _fake_spawn)

    asyncio.run(server._ensure_pipeline_catchup(tmp_path.name))

    assert spawn_calls == []


def test_ensure_pipeline_catchup_skips_when_queue_state_is_unavailable(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("SCREENWIRE_EXECUTION_MODE", "queue")
    server = _load_server(monkeypatch, tmp_path)

    class _FailingPersistence:
        async def list_pipeline_jobs(self, _project_id: str, *, include_terminal: bool = True):
            raise RuntimeError("supabase unavailable")

    spawn_calls: list[tuple[str, int]] = []

    async def _fake_spawn(job_name: str, target_phase: int, **_kwargs):
        spawn_calls.append((job_name, target_phase))
        return {}

    monkeypatch.setattr(server, "get_supabase_persistence", lambda *_args, **_kwargs: _FailingPersistence())
    monkeypatch.setattr(server, "_next_pipeline_target", lambda *_args, **_kwargs: ("preproduction_build", 3))
    monkeypatch.setattr(server, "_spawn_pipeline_phase_job", _fake_spawn)

    asyncio.run(server._ensure_pipeline_catchup(tmp_path.name))

    assert spawn_calls == []


def test_worker_status_route_fails_closed_when_queue_status_is_unavailable(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("SCREENWIRE_EXECUTION_MODE", "queue")
    server = _load_server(monkeypatch, tmp_path)

    class _FailingPersistence:
        async def list_pipeline_jobs(self, _project_id: str, *, include_terminal: bool = True):
            raise RuntimeError("supabase unavailable")

    async def _no_catchup(_project_id: str) -> None:
        return None

    monkeypatch.setattr(server, "get_supabase_persistence", lambda *_args, **_kwargs: _FailingPersistence())
    monkeypatch.setattr(server, "_ensure_pipeline_catchup", _no_catchup)
    server.ui_pipeline_jobs["frame_generation"] = {
        "id": "frame_generation",
        "name": "Frame Generation",
        "status": "running",
        "progress": 42,
        "message": "Local fallback that must not leak into queue mode",
        "targetPhase": 4,
    }

    client = TestClient(server.app)
    response = client.get(f"/api/projects/{tmp_path.name}/workers")

    assert response.status_code == 503
    assert "queue status" in response.json()["detail"]


def test_ensure_pipeline_catchup_does_not_retry_failed_remote_queue_jobs(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("SCREENWIRE_EXECUTION_MODE", "queue")
    server = _load_server(monkeypatch, tmp_path)

    (tmp_path / "project_manifest.json").write_text(
        json.dumps(
            {
                "projectName": "Failed Auto Catchup",
                "phases": {
                    "phase_0": {"status": "complete"},
                    "phase_1": {"status": "complete"},
                    "phase_2": {"status": "complete"},
                    "phase_3": {"status": "complete"},
                    "phase_4": {"status": "complete"},
                    "phase_5": {"status": "complete"},
                },
                "frames": [
                    {"frameId": "f_001", "generatedImagePath": "frames/composed/f_001_gen.png"},
                    {"frameId": "f_002"},
                ],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    workspace_state = tmp_path / "logs" / "ui_workspace_state.json"
    workspace_state.parent.mkdir(parents=True, exist_ok=True)
    workspace_state.write_text(
        json.dumps(
            {
                "approvals": {
                    "referencesApprovedAt": "2026-04-13T07:00:00Z",
                    "timelineApprovedAt": "2026-04-13T07:05:00Z",
                }
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    frame_path = tmp_path / "frames" / "composed" / "f_001_gen.png"
    frame_path.parent.mkdir(parents=True, exist_ok=True)
    frame_path.write_bytes(b"png")

    class _FakePersistence:
        async def list_pipeline_jobs(self, _project_id: str, *, include_terminal: bool = True):
            return []

        async def get_pipeline_job(self, _project_id: str, job_key: str):
            assert job_key == "frame_generation"
            return {
                "job_key": "frame_generation",
                "status": "error",
                "target_phase": 4,
                "message": "Build failed while constructing the graph",
            }

    spawn_calls: list[tuple[str, int]] = []

    async def _fake_spawn(job_name: str, target_phase: int, **_kwargs):
        spawn_calls.append((job_name, target_phase))
        return {}

    monkeypatch.setattr(server, "get_supabase_persistence", lambda *_args, **_kwargs: _FakePersistence())
    monkeypatch.setattr(server, "_spawn_pipeline_phase_job", _fake_spawn)

    asyncio.run(server._ensure_pipeline_catchup(tmp_path.name))

    assert spawn_calls == []


def test_ensure_pipeline_catchup_does_not_requeue_completed_remote_target(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("SCREENWIRE_EXECUTION_MODE", "queue")
    server = _load_server(monkeypatch, tmp_path)

    (tmp_path / "project_manifest.json").write_text(
        json.dumps(
            {
                "projectName": "Completed Catchup",
                "phases": {
                    "phase_0": {"status": "complete"},
                    "phase_1": {"status": "complete"},
                    "phase_2": {"status": "complete"},
                    "phase_3": {"status": "ready"},
                },
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    workspace_state = tmp_path / "logs" / "ui_workspace_state.json"
    workspace_state.parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / "creative_output").mkdir(parents=True, exist_ok=True)
    (tmp_path / "creative_output" / "outline_skeleton.md").write_text("# Outline\n", encoding="utf-8")
    workspace_state.write_text(
        json.dumps(
            {
                "approvals": {"skeletonApprovedAt": "2026-04-24T19:19:00+00:00"},
                "pipelineInvalidations": {
                    "phase_1": {
                        "phase": 1,
                        "dirtyAt": "2026-04-24T19:20:00+00:00",
                        "reason": "quality_heal",
                    },
                    "phase_2": {
                        "phase": 2,
                        "dirtyAt": "2026-04-24T19:20:00+00:00",
                        "reason": "quality_heal",
                    },
                    "phase_4": {
                        "phase": 4,
                        "dirtyAt": "2026-04-24T19:20:00+00:00",
                        "reason": "frame_heal",
                    }
                }
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    class _FakePersistence:
        def __init__(self) -> None:
            self.synced: list[str] = []

        async def list_pipeline_jobs(self, _project_id: str, *, include_terminal: bool = True):
            return []

        async def get_pipeline_job(self, _project_id: str, job_key: str):
            assert job_key == "preproduction_build"
            return {
                "job_key": "preproduction_build",
                "status": "complete",
                "target_phase": 3,
                "updated_at": "2026-04-24T19:21:08+00:00",
            }

        async def ensure_asset_synced(self, _project_dir: Path, rel: str):
            self.synced.append(rel)
            return {}

    spawn_calls: list[tuple[str, int]] = []

    async def _fake_spawn(job_name: str, target_phase: int, **_kwargs):
        spawn_calls.append((job_name, target_phase))
        return {}

    persistence = _FakePersistence()
    monkeypatch.setattr(server, "get_supabase_persistence", lambda *_args, **_kwargs: persistence)
    monkeypatch.setattr(server, "_spawn_pipeline_phase_job", _fake_spawn)

    asyncio.run(server._ensure_pipeline_catchup(tmp_path.name))

    assert spawn_calls == []
    assert persistence.synced == ["logs/ui_workspace_state.json"]
    state = json.loads(workspace_state.read_text(encoding="utf-8"))
    assert set(state["pipelineInvalidations"]) == {"phase_4"}


def test_ensure_pipeline_catchup_requeues_when_dirty_state_is_newer_than_completion(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("SCREENWIRE_EXECUTION_MODE", "queue")
    server = _load_server(monkeypatch, tmp_path)

    (tmp_path / "project_manifest.json").write_text(
        json.dumps(
            {
                "projectName": "New Dirty Catchup",
                "phases": {
                    "phase_0": {"status": "complete"},
                    "phase_1": {"status": "complete"},
                    "phase_2": {"status": "complete"},
                    "phase_3": {"status": "complete"},
                },
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    workspace_state = tmp_path / "logs" / "ui_workspace_state.json"
    workspace_state.parent.mkdir(parents=True, exist_ok=True)
    workspace_state.write_text(
        json.dumps(
            {
                "approvals": {"preAssetsApprovedAt": "2026-04-24T19:19:00+00:00"},
                "pipelineInvalidations": {
                    "phase_3": {
                        "phase": 3,
                        "dirtyAt": "2026-04-24T19:22:00+00:00",
                        "reason": "operator_edit",
                    }
                }
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    class _FakePersistence:
        async def list_pipeline_jobs(self, _project_id: str, *, include_terminal: bool = True):
            return []

        async def get_pipeline_job(self, _project_id: str, job_key: str):
            assert job_key == "preproduction_build"
            return {
                "job_key": "preproduction_build",
                "status": "complete",
                "target_phase": 3,
                "updated_at": "2026-04-24T19:21:08+00:00",
            }

    monkeypatch.setattr(server, "get_supabase_persistence", lambda *_args, **_kwargs: _FakePersistence())
    spawn_calls: list[tuple[str, int]] = []

    async def _fake_spawn(job_name: str, target_phase: int, **_kwargs):
        spawn_calls.append((job_name, target_phase))
        return {}

    monkeypatch.setattr(server, "_spawn_pipeline_phase_job", _fake_spawn)

    asyncio.run(server._ensure_pipeline_catchup(tmp_path.name))

    assert spawn_calls == [("preproduction_build", 3)]


def test_timeline_approval_starts_video_preflight_repair_when_direction_is_missing(
    tmp_path: Path, monkeypatch
) -> None:
    (tmp_path / "project_manifest.json").write_text(
        json.dumps(
            {
                "projectName": "Timeline Approval Guard",
                "phases": {
                    "phase_0": {"status": "complete"},
                    "phase_1": {"status": "complete"},
                    "phase_2": {"status": "complete"},
                    "phase_3": {"status": "complete"},
                    "phase_4": {"status": "complete"},
                    "phase_5": {"status": "ready"},
                },
                "frames": [],
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    server = _load_server(monkeypatch, tmp_path)
    repair_calls: list[str] = []

    async def _fake_repair():
        repair_calls.append("repair")
        return {}

    monkeypatch.setattr(server, "_spawn_video_preflight_repair_job", _fake_repair)
    monkeypatch.setattr(
        server,
        "_video_generation_preflight_error",
        lambda: "f_001: incomplete shot packet for video prompt assembly; missing shot, angle, movement",
    )
    client = TestClient(server.app)

    response = client.post(f"/api/projects/{tmp_path.name}/approve", json={"gate": "timeline"})

    assert response.status_code == 200
    body = response.json()
    assert "timelineApprovedAt" in body["workflow"]["approvals"]
    assert repair_calls == ["repair"]

    state = json.loads((tmp_path / "logs" / "ui_workspace_state.json").read_text(encoding="utf-8"))
    assert "timelineApprovedAt" in state["approvals"]


def test_timeline_approval_spawns_video_generation_when_preflight_clean(
    tmp_path: Path, monkeypatch
) -> None:
    """B1 regression guard: the timeline gate must spawn video_generation
    directly in the happy path. Earlier the elif branch that called
    `_spawn_pipeline_phase_job("video_generation", 6, ...)` was unreachable
    because the first `if normalized_gate == "timeline":` block fell through
    without short-circuiting the rest of the chain."""
    (tmp_path / "project_manifest.json").write_text(
        json.dumps(
            {
                "projectName": "Timeline Approval Happy Path",
                "phases": {
                    "phase_0": {"status": "complete"},
                    "phase_1": {"status": "complete"},
                    "phase_2": {"status": "complete"},
                    "phase_3": {"status": "complete"},
                    "phase_4": {"status": "complete"},
                    "phase_5": {"status": "ready"},
                },
                "frames": [],
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    server = _load_server(monkeypatch, tmp_path)
    phase_calls: list[tuple[str, int, dict[str, object]]] = []
    repair_calls: list[str] = []

    async def _fake_spawn(job_name: str, target_phase: int, **kwargs):
        phase_calls.append((job_name, target_phase, kwargs))
        return {}

    async def _fake_repair():
        repair_calls.append("repair")
        return {}

    monkeypatch.setattr(server, "_spawn_pipeline_phase_job", _fake_spawn)
    monkeypatch.setattr(server, "_spawn_video_preflight_repair_job", _fake_repair)
    monkeypatch.setattr(server, "_video_generation_preflight_error", lambda: None)
    client = TestClient(server.app)

    response = client.post(f"/api/projects/{tmp_path.name}/approve", json={"gate": "timeline"})

    assert response.status_code == 200
    body = response.json()
    assert "timelineApprovedAt" in body["workflow"]["approvals"]
    assert repair_calls == []
    assert len(phase_calls) == 1
    job_name, target_phase, _kwargs = phase_calls[0]
    assert job_name == "video_generation"
    assert target_phase == 6


def test_ui_route_audit_failures_do_not_break_chat_focus_route(tmp_path: Path, monkeypatch) -> None:
    server = _load_server(monkeypatch, tmp_path)
    client = TestClient(server.app)

    def _boom(*_args, **_kwargs):
        raise RuntimeError("report write failed")

    monkeypatch.setattr(server, "write_ui_phase_report", _boom)

    response = client.post(
        f"/api/projects/{tmp_path.name}/chat/focus",
        json={"focus": {"scope": "timeline", "entityId": "f_001"}},
    )

    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_retry_worker_route_requeues_failed_queue_job(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("SCREENWIRE_EXECUTION_MODE", "queue")
    server = _load_server(monkeypatch, tmp_path)

    class _FakePersistence:
        async def get_pipeline_job(self, project_id: str, job_key: str):
            assert project_id == tmp_path.name
            assert job_key == "frame_generation"
            return {
                "project_id": project_id,
                "job_key": job_key,
                "status": "error",
                "target_phase": 4,
                "message": "Graph save failed",
            }

    spawn_calls: list[tuple[str, int, dict[str, object]]] = []

    async def _fake_spawn(job_name: str, target_phase: int, **kwargs):
        spawn_calls.append((job_name, target_phase, kwargs))
        return {"id": job_name, "targetPhase": target_phase}

    monkeypatch.setattr(server, "get_supabase_persistence", lambda *_args, **_kwargs: _FakePersistence())
    monkeypatch.setattr(server, "_spawn_pipeline_phase_job", _fake_spawn)
    client = TestClient(server.app)

    response = client.post(f"/api/projects/{tmp_path.name}/workers/frame_generation/retry")

    assert response.status_code == 200
    assert response.json() == {"id": "frame_generation", "targetPhase": 4}
    assert spawn_calls == [
        (
            "frame_generation",
            4,
            {
                "prelaunch": server._finalize_review_and_resume_phase4,
                "prelaunch_message": "Applying review updates before frame generation...",
            },
        )
    ]


def test_retry_worker_route_tolerates_persistence_without_get_pipeline_job(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("SCREENWIRE_EXECUTION_MODE", "queue")
    server = _load_server(monkeypatch, tmp_path)

    class _FakePersistence:
        """Persistence object intentionally missing ``get_pipeline_job``."""

    monkeypatch.setattr(
        server, "get_supabase_persistence", lambda *_args, **_kwargs: _FakePersistence()
    )

    client = TestClient(server.app)
    response = client.post(
        f"/api/projects/{tmp_path.name}/workers/frame_generation/retry"
    )

    assert response.status_code == 404
    assert "not found" in response.json()["detail"]


def test_retry_worker_route_rejects_non_errored_local_worker(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("SCREENWIRE_EXECUTION_MODE", "local")
    server = _load_server(monkeypatch, tmp_path)

    server.ui_pipeline_jobs["frame_generation"] = {
        "id": "frame_generation",
        "status": "complete",
        "targetPhase": 4,
    }

    async def _fake_spawn(*_args, **_kwargs):  # pragma: no cover - should not fire
        raise AssertionError("_spawn_pipeline_phase_job must not be invoked")

    monkeypatch.setattr(server, "_spawn_pipeline_phase_job", _fake_spawn)

    client = TestClient(server.app)
    response = client.post(
        f"/api/projects/{tmp_path.name}/workers/frame_generation/retry"
    )

    assert response.status_code == 409
    assert "retryable failed state" in response.json()["detail"]


def test_retry_worker_route_requeues_errored_local_worker(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("SCREENWIRE_EXECUTION_MODE", "local")
    server = _load_server(monkeypatch, tmp_path)

    server.ui_pipeline_jobs["frame_generation"] = {
        "id": "frame_generation",
        "status": "error",
        "targetPhase": 4,
    }

    spawn_calls: list[tuple[str, int, dict[str, object]]] = []

    async def _fake_spawn(job_name: str, target_phase: int, **kwargs):
        spawn_calls.append((job_name, target_phase, kwargs))
        return {"id": job_name, "targetPhase": target_phase}

    monkeypatch.setattr(server, "_spawn_pipeline_phase_job", _fake_spawn)

    client = TestClient(server.app)
    response = client.post(
        f"/api/projects/{tmp_path.name}/workers/frame_generation/retry"
    )

    assert response.status_code == 200
    assert response.json() == {"id": "frame_generation", "targetPhase": 4}
    assert spawn_calls and spawn_calls[0][0] == "frame_generation"
    assert spawn_calls[0][1] == 4



def test_set_project_concept_succeeds_when_sync_and_catchup_fail(tmp_path: Path, monkeypatch) -> None:
    server = _load_server(monkeypatch, tmp_path)
    client = TestClient(server.app)

    class _FailingPersistence:
        async def ensure_project(self, *_args, **_kwargs):
            raise RuntimeError("supabase unavailable")

    async def _failing_catchup(_project_id: str):
        raise RuntimeError("queue unavailable")

    monkeypatch.setattr(server, "get_supabase_persistence", lambda *_args, **_kwargs: _FailingPersistence())
    monkeypatch.setattr(server, "_ensure_pipeline_catchup", _failing_catchup)

    response = client.post(
        f"/api/projects/{tmp_path.name}/concept",
        json={
            "sourceText": "A courier uncovers a buried machine city beneath Phoenix.",
            "mediaStyle": "live_clear",
            "frameCount": "auto",
            "creativityLevel": "balanced",
            "genre": "Sci-Fi, Mystery",
            "tone": "Tense, Wonder",
        },
    )

    assert response.status_code == 200
    assert response.json() == {
        "title": tmp_path.name,
        "logline": "A courier uncovers a buried machine city beneath Phoenix.",
        "synopsis": "A courier uncovers a buried machine city beneath Phoenix.",
        "tone": "Tense, Wonder",
        "genre": "Sci-Fi, Mystery",
    }
    assert (tmp_path / "source_files" / "onboarding_config.json").exists()
    assert (tmp_path / "source_files" / "pitch.md").read_text(encoding="utf-8").strip() == (
        "A courier uncovers a buried machine city beneath Phoenix."
    )


def test_spawn_pipeline_job_refuses_dead_lettered_row_without_clear_failure(
    tmp_path: Path, monkeypatch
) -> None:
    """Phase-3 loop fix A (2026-04-24): re-queueing a dead-lettered row
    without first calling /clear-failure must raise 409 rather than
    silently flipping status='error' -> 'queued' with attempt_count
    still at the cap. That silent flip was the trigger for the
    interknotted_* infinite loop."""
    monkeypatch.setenv("SCREENWIRE_EXECUTION_MODE", "queue")
    server = _load_server(monkeypatch, tmp_path)

    class _FakePersistence:
        async def list_pipeline_jobs(self, _project_id: str, *, include_terminal: bool = True):
            return []

        async def get_pipeline_job(self, project_id: str, job_key: str):
            return {
                "project_id": project_id,
                "job_key": job_key,
                "status": "error",
                "target_phase": 3,
                "attempt_count": 5,
                "payload": {
                    "dead_lettered": True,
                    "dead_lettered_at": "2026-04-24T08:59:00Z",
                    "dead_lettered_by": "worker-host:42",
                    "failure_cause": "attempts_exhausted",
                    "attempt_count": 5,
                },
                "message": "Dead-letter: 5 attempts exceeded cap 5.",
            }

        async def sync_project_tree(self, project_dir: Path):
            return {"synced": 0, "skipped": 0}

        async def update_pipeline_job(self, **kwargs):  # pragma: no cover - should not fire
            raise AssertionError("update_pipeline_job must not be called when row is dead-lettered")

    monkeypatch.setattr(server, "get_supabase_persistence", lambda *_args, **_kwargs: _FakePersistence())
    server.ui_pipeline_jobs.clear()

    async def _exercise() -> None:
        try:
            await server._spawn_pipeline_phase_job("preproduction_build", 3)
        except server.HTTPException as http_exc:
            assert http_exc.status_code == 409
            detail = http_exc.detail
            assert isinstance(detail, dict)
            assert detail["error"] == "job_dead_lettered"
            assert detail["job_key"] == "preproduction_build"
            assert "clear-failure" in detail["message"]
        else:
            raise AssertionError("expected HTTPException 409 for dead-lettered spawn")

    asyncio.run(_exercise())


def test_spawn_pipeline_job_resets_attempt_count_on_re_enqueue(
    tmp_path: Path, monkeypatch
) -> None:
    """Phase-3 loop fix A (2026-04-24): every fresh enqueue must reset
    attempt_count and next_eligible_at on the upsert, even when a prior
    (non-dead-lettered) error exists on the same job_key. Without this,
    the claim RPC bumped the stale counter straight into the dead-letter
    cap on the next claim — dead-lettering the job without running it."""
    monkeypatch.setenv("SCREENWIRE_EXECUTION_MODE", "queue")
    server = _load_server(monkeypatch, tmp_path)

    update_calls: list[dict[str, object]] = []

    class _FakePersistence:
        async def list_pipeline_jobs(self, _project_id: str, *, include_terminal: bool = True):
            return []

        async def get_pipeline_job(self, project_id: str, job_key: str):
            return {
                "project_id": project_id,
                "job_key": job_key,
                "status": "error",
                "target_phase": 3,
                "attempt_count": 3,
                "payload": {"failure_cause": "replicate_api"},
            }

        async def sync_project_tree(self, project_dir: Path):
            return {"synced": 0, "skipped": 0}

        async def update_pipeline_job(self, **kwargs):
            update_calls.append(kwargs)
            return kwargs

    monkeypatch.setattr(server, "get_supabase_persistence", lambda *_args, **_kwargs: _FakePersistence())
    server.ui_pipeline_jobs.clear()

    async def _exercise() -> None:
        await server._spawn_pipeline_phase_job("preproduction_build", 3)

    asyncio.run(_exercise())

    assert update_calls, "expected update_pipeline_job to be called"
    call = update_calls[0]
    assert call["status"] == "queued"
    assert call["attempt_count"] == 0
    assert call["next_eligible_at"] is None


def test_clear_worker_failure_resets_attempt_count_and_wipes_dead_lettered(
    tmp_path: Path, monkeypatch
) -> None:
    """Phase-3 loop fix A (2026-04-24): POST /clear-failure must reset
    attempt_count=0, drop the dead_lettered flag, and leave status='error'
    so the operator's follow-up /retry reads as a fresh enqueue from a
    clean slate. Preserving prior_failure_cause keeps the observability
    signal for why the original dead-letter happened."""
    monkeypatch.setenv("SCREENWIRE_EXECUTION_MODE", "queue")
    server = _load_server(monkeypatch, tmp_path)

    captured: list[dict[str, object]] = []
    events: list[dict[str, object]] = []

    class _FakePersistence:
        async def get_pipeline_job(self, project_id: str, job_key: str):
            return {
                "project_id": project_id,
                "job_key": job_key,
                "status": "error",
                "target_phase": 3,
                "progress": 0,
                "active_phase": 3,
                "attempt_count": 5,
                "message": "Dead-letter: 5 attempts exceeded cap 5.",
                "payload": {
                    "dead_lettered": True,
                    "dead_lettered_at": "2026-04-24T08:59:00Z",
                    "dead_lettered_by": "worker-host:42",
                    "failure_cause": "attempts_exhausted",
                    "attempt_count": 5,
                    "phaseNumbers": [3],
                },
                "result": {},
                "worker_name": "worker-host:42",
            }

        async def update_pipeline_job(self, **kwargs):
            captured.append(kwargs)
            return {**kwargs, "status": "error"}

        async def append_pipeline_event(self, **kwargs):
            events.append(kwargs)

    monkeypatch.setattr(server, "get_supabase_persistence", lambda *_args, **_kwargs: _FakePersistence())
    client = TestClient(server.app)

    response = client.post(
        f"/api/projects/{tmp_path.name}/workers/preproduction_build/clear-failure"
    )

    assert response.status_code == 200
    body = response.json()
    assert body["jobKey"] == "preproduction_build"
    assert body["deadLetteredCleared"] is True
    assert body["priorAttemptCount"] == 5
    assert body["priorFailureCause"] == "attempts_exhausted"
    assert "/retry" in body["nextStep"]

    assert captured, "expected update_pipeline_job to be called"
    call = captured[0]
    assert call["status"] == "error"
    assert call["attempt_count"] == 0
    assert call["next_eligible_at"] is None
    payload = call["payload"]
    assert "dead_lettered" not in payload
    assert "dead_lettered_at" not in payload
    assert "failure_cause" not in payload
    assert payload["prior_failure_cause"] == "attempts_exhausted"
    assert payload["failure_cleared_prior_attempts"] == 5
    assert "phaseNumbers" in payload

    assert events, "expected a worker_job_failure_cleared event"
    assert events[0]["event"] == "worker_job_failure_cleared"


def test_clear_worker_failure_rejects_running_worker(tmp_path: Path, monkeypatch) -> None:
    """A non-failed row should return 409 so operators don't accidentally
    overwrite attempt counters while a job is actually progressing."""
    monkeypatch.setenv("SCREENWIRE_EXECUTION_MODE", "queue")
    server = _load_server(monkeypatch, tmp_path)

    class _FakePersistence:
        async def get_pipeline_job(self, project_id: str, job_key: str):
            return {
                "project_id": project_id,
                "job_key": job_key,
                "status": "running",
                "payload": {},
            }

    monkeypatch.setattr(server, "get_supabase_persistence", lambda *_args, **_kwargs: _FakePersistence())
    client = TestClient(server.app)

    response = client.post(
        f"/api/projects/{tmp_path.name}/workers/frame_generation/clear-failure"
    )

    assert response.status_code == 409
    body = response.json()
    assert body["detail"]["error"] == "not_failed"
