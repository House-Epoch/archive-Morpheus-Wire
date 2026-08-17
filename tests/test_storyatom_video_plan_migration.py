from __future__ import annotations

import json
from pathlib import Path

from pipeline.storyatom.production_state import load_production_state, save_production_state
from pipeline.storyatom.video_plan_migration import (
    VIDEO_PLANNING_CONTRACT,
    _invalidate_all_video_outputs,
    complete_video_plan_update_for_worker,
    ensure_native_video_planning_contract,
    prepare_video_plan_update_for_worker,
    video_plan_update_status,
)
from web.workspace_state import load_workspace_state, save_workspace_state


def _state() -> dict:
    return {
        "schema": "morpheus.production_state/v1",
        "revision": 0,
        "media_style": "live_clear",
        "media_style_prefix": "",
        "artifacts": {
            "frame_0001": {
                "kind": "image",
                "status": "complete",
                "image_artifact_id": "frames/composed/frame_0001.png",
            },
            "video_frame_0001": {
                "kind": "video",
                "status": "complete",
                "video_artifact_id": "video/clips/frame_0001.mp4",
            },
            "video_frame_0002": {
                "kind": "video",
                "status": "complete",
                "video_artifact_id": "video/clips/frame_0002.mp4",
            },
            "export_film": {
                "kind": "export",
                "status": "complete",
                "artifact_id": "video/export/project_final.mp4",
            },
        },
        "meta": {},
    }


def test_old_rendered_storyatom_project_gets_opt_in(monkeypatch, tmp_path: Path) -> None:
    save_production_state(tmp_path, _state())
    sandbox = tmp_path / "story_atom" / "sa_project"
    sandbox.mkdir(parents=True)

    import pipeline.storyatom.video_plan_migration as migration

    monkeypatch.setattr(migration, "find_sandbox_dir", lambda _root: sandbox)
    monkeypatch.setattr(migration, "project_scope", lambda _root: "short-film")

    status = video_plan_update_status(tmp_path)
    assert status["available"] is True
    assert status["existingVideoCount"] == 2
    assert status["contract"] == VIDEO_PLANNING_CONTRACT
    assert "regenerate all 2 existing video clips" in status["summary"]


def test_current_contract_does_not_reprompt(monkeypatch, tmp_path: Path) -> None:
    state = _state()
    state["meta"]["video_planning_contract"] = VIDEO_PLANNING_CONTRACT
    save_production_state(tmp_path, state)
    sandbox = tmp_path / "story_atom" / "sa_project"
    sandbox.mkdir(parents=True)

    import pipeline.storyatom.video_plan_migration as migration

    monkeypatch.setattr(migration, "find_sandbox_dir", lambda _root: sandbox)
    monkeypatch.setattr(migration, "project_scope", lambda _root: "short-film")

    assert video_plan_update_status(tmp_path)["available"] is False


def test_comic_never_gets_video_plan_update(monkeypatch, tmp_path: Path) -> None:
    save_production_state(tmp_path, _state())
    sandbox = tmp_path / "story_atom" / "sa_project"
    sandbox.mkdir(parents=True)

    import pipeline.storyatom.video_plan_migration as migration

    monkeypatch.setattr(migration, "find_sandbox_dir", lambda _root: sandbox)
    monkeypatch.setattr(migration, "project_scope", lambda _root: "comic")

    assert video_plan_update_status(tmp_path)["available"] is False


def test_opt_in_stales_every_video_and_export_but_not_frames(tmp_path: Path) -> None:
    save_production_state(tmp_path, _state())
    save_workspace_state(
        tmp_path,
        {
            "approvals": {
                "timelineApprovedAt": "2026-08-01T00:00:00+00:00",
                "videoApprovedAt": "2026-08-01T01:00:00+00:00",
            },
            "changeRequests": [],
            "reviewEntityChanges": [],
            "pipelineInvalidations": {},
        },
    )
    manifest = {
        "phases": {
            f"phase_{phase}": {"status": "complete", "completedAt": "old"}
            for phase in range(1, 8)
        }
    }
    (tmp_path / "project_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    videos, exports = _invalidate_all_video_outputs(tmp_path)
    assert videos == 2
    assert exports == 1

    state = load_production_state(tmp_path)
    assert state["artifacts"]["video_frame_0001"]["status"] == "stale"
    assert state["artifacts"]["video_frame_0002"]["status"] == "stale"
    assert state["artifacts"]["export_film"]["status"] == "stale"
    assert state["artifacts"]["frame_0001"]["status"] == "complete"
    assert state["meta"].get("video_planning_contract") is None
    assert state["meta"]["video_planning_migration_requested"] == VIDEO_PLANNING_CONTRACT
    assert state["meta"]["video_planning_forced_full_regeneration"] is True

    workspace = load_workspace_state(tmp_path)
    assert workspace["approvals"]["timelineApprovedAt"]
    assert "videoApprovedAt" not in workspace["approvals"]
    assert workspace["pipelineInvalidations"]["phase_6"]["reason"] == "video_planning_contract_upgrade"

    rewound = json.loads((tmp_path / "project_manifest.json").read_text(encoding="utf-8"))
    assert rewound["phases"]["phase_6"]["status"] == "ready"
    assert rewound["phases"]["phase_7"]["status"] == "pending"


def test_native_unrendered_project_is_stamped_and_never_offered_legacy_update(
    monkeypatch, tmp_path: Path
) -> None:
    state = _state()
    state["artifacts"] = {"frame_0001": state["artifacts"]["frame_0001"]}
    save_production_state(tmp_path, state)
    sandbox = tmp_path / "story_atom" / "sa_project"
    sandbox.mkdir(parents=True)

    import pipeline.storyatom.video_plan_migration as migration

    monkeypatch.setattr(migration, "find_sandbox_dir", lambda _root: sandbox)
    monkeypatch.setattr(migration, "project_scope", lambda _root: "short-film")
    monkeypatch.setattr(migration, "stage_video_complete", lambda _root: False)

    unread = video_plan_update_status(tmp_path)
    assert unread["available"] is False
    assert unread["currentContract"] is None
    assert load_production_state(tmp_path)["meta"].get("video_planning_contract") is None

    assert ensure_native_video_planning_contract(tmp_path) is True
    status = video_plan_update_status(tmp_path)
    assert status["available"] is False
    assert status["currentContract"] == VIDEO_PLANNING_CONTRACT
    persisted = load_production_state(tmp_path)
    assert persisted["meta"]["video_planning_contract"] == VIDEO_PLANNING_CONTRACT
    assert persisted["meta"]["video_planning_contract_reason"] == "native_unrendered_project"


def test_preauthored_legacy_wave9_is_not_silently_blessed(monkeypatch, tmp_path: Path) -> None:
    state = _state()
    state["artifacts"] = {"frame_0001": state["artifacts"]["frame_0001"]}
    save_production_state(tmp_path, state)
    sandbox = tmp_path / "story_atom" / "sa_project"
    sandbox.mkdir(parents=True)

    import pipeline.storyatom.video_plan_migration as migration

    monkeypatch.setattr(migration, "find_sandbox_dir", lambda _root: sandbox)
    monkeypatch.setattr(migration, "project_scope", lambda _root: "short-film")
    monkeypatch.setattr(migration, "stage_video_complete", lambda _root: True)

    status = video_plan_update_status(tmp_path)
    assert status["available"] is False  # no paid media yet
    assert status["currentContract"] is None
    assert load_production_state(tmp_path)["meta"].get("video_planning_contract") is None


def test_worker_prepare_restarts_wave9_from_clean_projection(monkeypatch, tmp_path: Path) -> None:
    state = _state()
    state["meta"]["video_planning_migration_requested"] = VIDEO_PLANNING_CONTRACT
    save_production_state(tmp_path, state)
    sandbox = tmp_path / "story_atom" / "sa_project"
    sandbox.mkdir(parents=True)

    import pipeline.storyatom.video_plan_migration as migration

    monkeypatch.setattr(migration, "find_sandbox_dir", lambda _root: sandbox)
    calls: list[Path] = []
    monkeypatch.setattr(migration, "_reset_wave9_fields", lambda path: calls.append(path) or 7)

    assert prepare_video_plan_update_for_worker(tmp_path) == 7
    assert calls == [sandbox]
    meta = load_production_state(tmp_path)["meta"]
    assert meta["video_planning_wave9_reset_count"] == 7
    assert meta["video_planning_migration_requested"] == VIDEO_PLANNING_CONTRACT
    assert meta.get("video_planning_contract") is None


def test_worker_completion_stamps_contract_only_after_provider_ready(monkeypatch, tmp_path: Path) -> None:
    state = _state()
    state["meta"]["video_planning_migration_requested"] = VIDEO_PLANNING_CONTRACT
    save_production_state(tmp_path, state)

    import pipeline.storyatom.video_plan_migration as migration

    monkeypatch.setattr(migration, "stage_video_complete", lambda _root: False)
    assert complete_video_plan_update_for_worker(tmp_path) is False
    assert load_production_state(tmp_path)["meta"].get("video_planning_contract") is None

    monkeypatch.setattr(migration, "stage_video_complete", lambda _root: True)
    assert complete_video_plan_update_for_worker(tmp_path) is True
    meta = load_production_state(tmp_path)["meta"]
    assert meta["video_planning_contract"] == VIDEO_PLANNING_CONTRACT
    assert "video_planning_migration_requested" not in meta
