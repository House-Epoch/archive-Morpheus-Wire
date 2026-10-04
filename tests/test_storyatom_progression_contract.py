"""One progression policy for the whole Studio ladder.

These tests prove the contract, not a live provider run. They treat recent
stage-specific patches as invariants: authored packages win, durable facts
outrank queue rows, storage exists without a local file, and recovery resumes
the earliest genuinely incomplete or blocking-failed operation.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.storyatom.consumption import consume_handoff
from pipeline.storyatom.packages.reader import HANDOFF_FORMAT
from pipeline.storyatom.packages.resolver import binding_requirements
from pipeline.storyatom.production_state import durable_artifact_exists
from pipeline.storyatom.progression import (
    STATUS_COMPLETE,
    STATUS_CREDIT_STOP,
    STATUS_FAILED_BLOCKING,
    STATUS_FAILED_NONBLOCKING,
    STATUS_INCOMPLETE,
    STATUS_WAITING,
    apply_classifications_to_workers,
    classify_job,
    evaluate,
    uses_legacy_prelaunch,
)

REV = "sha256:authored-revision-2648"


def _facts(**overrides: object) -> dict:
    base = {
        "has_story": True,
        "has_cast": True,
        "has_locations": True,
        "references_complete": False,
        "beats_compiled": False,
        "frames_rendered": False,
        "pages_rendered": False,
        "clips_complete": False,
        "exports_done": False,
    }
    base.update(overrides)
    return base


def _approvals(*gates: str) -> dict:
    keys = {
        "outline": "skeletonApprovedAt",
        "entity": "preAssetsApprovedAt",
        "references": "referencesApprovedAt",
        "script": "scriptApprovedAt",
        "timeline": "timelineApprovedAt",
        "video": "videoApprovedAt",
    }
    return {keys[gate]: "2026-08-18T00:00:00Z" for gate in gates}


def _job(operation: str, status: str, **extra: object) -> dict:
    row = {"id": operation, "status": status, **extra}
    return row


def _snapshot(**kwargs: object):
    defaults = {
        "authoring_revision": REV,
        "revision_source": "package",
        "package_native": True,
        "approvals": {},
        "jobs": (),
        "facts": _facts(),
        "recovery": None,
        "renders_comic": False,
        "renders_video": True,
    }
    defaults.update(kwargs)
    return evaluate(**defaults)


def _v2_clip(*, required=None, optional=None, frames=None) -> dict:
    return {
        "schema": "storyatom.video_generation.v2",
        "package_kind": "clip",
        "package_id": "clip_0001",
        "clip_id": "clip_0001",
        "sequence": 1,
        "provider_ready": True,
        "frames": frames
        or [
            {"frame_id": "frame_001", "role": "opening_anchor", "order": 1},
            {"frame_id": "frame_002", "role": "intermediate_anchor", "order": 2},
            {"frame_id": "frame_003", "role": "terminal_anchor", "order": 3},
        ],
        "references": {
            "required": required
            if required is not None
            else [
                {
                    "reference_id": "frame_001",
                    "role": "opening_anchor",
                    "required": True,
                }
            ],
            "optional": optional if optional is not None else [],
        },
    }


def _project_with_packages(tmp_path: Path, packages: list[dict], revision: str = REV) -> Path:
    project = tmp_path / "project"
    graph = project / "story_atom" / "sw_project" / "graph"
    graph.mkdir(parents=True)
    source = project / "source_files"
    source.mkdir(parents=True)
    (source / "onboarding_config.json").write_text(
        json.dumps(
            {
                "projectId": "sw_project",
                "projectScope": "short_story",
                "projectScopes": ["short_story"],
                "storyEngine": "storyatom",
            }
        ),
        encoding="utf-8",
    )
    (graph / "generation_packages.json").write_text(
        json.dumps(
            {
                "format": HANDOFF_FORMAT,
                "scope": "short-film",
                "authoring_revision": revision,
                "families": sorted({str(row["package_kind"]).split("_")[0] for row in packages}),
                "package_count": len(packages),
                "packages": packages,
                "gaps": [],
            }
        ),
        encoding="utf-8",
    )
    return project


def test_clean_run_walks_the_gate_ladder() -> None:
    steps = [
        ({}, _facts(has_cast=False, has_locations=False), "skeleton_review", "OUTLINE_READY", None),
        (_approvals("outline"), _facts(references_complete=False), "entity_review", "ENTITY_READY", None),
        (_approvals("outline", "entity"), _facts(references_complete=True), "reference_review", "REFERENCES_READY", None),
        (_approvals("outline", "entity", "references"), _facts(references_complete=True), "generating_script", "SCRIPT_RUNNING", "script_generation"),
        (
            _approvals("outline", "entity", "references"),
            _facts(references_complete=True, beats_compiled=True),
            "script_review",
            "SCRIPT_READY",
            None,
        ),
        (
            _approvals("outline", "entity", "references", "script"),
            _facts(references_complete=True, beats_compiled=True),
            "generating_frames",
            "FRAMES_RUNNING",
            "frame_generation",
        ),
        (
            _approvals("outline", "entity", "references", "script"),
            _facts(references_complete=True, beats_compiled=True, frames_rendered=True),
            "timeline_review",
            "TIMELINE_READY",
            None,
        ),
        (
            _approvals("outline", "entity", "references", "script", "timeline"),
            _facts(references_complete=True, beats_compiled=True, frames_rendered=True),
            "generating_video",
            "VIDEO_RUNNING",
            "video_generation",
        ),
        (
            _approvals("outline", "entity", "references", "script", "timeline"),
            _facts(
                references_complete=True,
                beats_compiled=True,
                frames_rendered=True,
                clips_complete=True,
            ),
            "video_review",
            "VIDEO_READY",
            None,
        ),
        (
            _approvals("outline", "entity", "references", "script", "timeline", "video"),
            _facts(
                references_complete=True,
                beats_compiled=True,
                frames_rendered=True,
                clips_complete=True,
            ),
            "generating_export",
            "EXPORTING",
            "export",
        ),
        (
            _approvals("outline", "entity", "references", "script", "timeline", "video"),
            _facts(
                references_complete=True,
                beats_compiled=True,
                frames_rendered=True,
                clips_complete=True,
                exports_done=True,
            ),
            "complete",
            "EXPORTED",
            None,
        ),
    ]
    for approvals, facts, workspace, machine, nxt in steps:
        snapshot = _snapshot(approvals=approvals, facts=facts)
        assert snapshot.workspace_status == workspace
        assert snapshot.machine_state == machine
        assert snapshot.next_operation == nxt


def test_unfinished_outline_authoring_cannot_look_like_entity_completion() -> None:
    snapshot = _snapshot(
        facts=_facts(outline_authored=False, has_story=True, has_cast=True, has_locations=True),
        jobs=[_job("atom_outline", "error"), _job("preproduction_build", "complete")],
    )
    outline = next(item for item in snapshot.stages if item.stage == "outline")
    entity = next(item for item in snapshot.stages if item.stage == "entity")
    assert outline.completion_true is False
    assert entity.completion_true is False
    atom = next(item for item in snapshot.operations if item.operation == "atom_outline")
    assert atom.attempts[0].status == STATUS_FAILED_BLOCKING
    assert snapshot.workspace_status == "onboarding"


def test_outline_authored_is_the_graphing_done_fact() -> None:
    snapshot = _snapshot(facts=_facts(outline_authored=False, has_story=True))
    outline = next(item for item in snapshot.stages if item.stage == "outline")
    assert outline.completion_true is False
    assert outline.completion_fact == "outline_authored"
    assert snapshot.workspace_status == "onboarding"

    snapshot = _snapshot(facts=_facts(outline_authored=True, has_story=True))
    outline = next(item for item in snapshot.stages if item.stage == "outline")
    assert outline.completion_true is True
    assert snapshot.workspace_status == "skeleton_review"


@pytest.mark.parametrize("stage_job", ["reference_build", "script_generation", "frame_generation", "video_generation"])
def test_worker_or_web_restart_does_not_change_durable_completion(stage_job: str) -> None:
    facts = _facts(references_complete=True, beats_compiled=True, frames_rendered=True)
    if stage_job == "video_generation":
        facts["clips_complete"] = True
    snapshot = _snapshot(
        approvals=_approvals("outline", "entity", "references", "script"),
        facts=facts,
        jobs=(),  # restart: no live queue
    )
    if stage_job == "reference_build":
        assert snapshot.workspace_status in {"script_review", "generating_frames", "timeline_review"}
        assert snapshot.next_operation != "reference_build"
    operation = next(item for item in snapshot.operations if item.operation == stage_job)
    if stage_job == "reference_build":
        assert operation.completion_true is True
        assert operation.status == STATUS_COMPLETE


def test_stale_failed_queue_row_does_not_retry_completed_references() -> None:
    snapshot = _snapshot(
        approvals=_approvals("outline", "entity"),
        facts=_facts(references_complete=True),
        jobs=[_job("reference_build", "error", message="old provider timeout")],
    )
    references = next(item for item in snapshot.operations if item.operation == "reference_build")
    assert references.completion_true is True
    assert references.status == STATUS_COMPLETE
    assert references.attempts[0].status == STATUS_FAILED_NONBLOCKING
    assert references.attempts[0].blocking is False
    assert snapshot.workspace_status == "reference_review"
    assert snapshot.next_operation is None


def test_stale_web_pod_revision_does_not_reopen_completed_script() -> None:
    snapshot = _snapshot(
        authoring_revision=REV,
        revision_source="package",
        approvals=_approvals("outline", "entity", "references"),
        facts=_facts(references_complete=True, beats_compiled=True),
        jobs=[
            _job(
                "script_generation",
                "complete",
                expectedAuthoringRevision=REV,
            )
        ],
    )
    assert snapshot.workspace_status == "script_review"
    assert snapshot.next_operation is None
    script = next(item for item in snapshot.operations if item.operation == "script_generation")
    assert script.completion_true is True


def test_active_failed_required_work_is_blocking() -> None:
    snapshot = _snapshot(
        approvals=_approvals("outline", "entity", "references", "script"),
        facts=_facts(references_complete=True, beats_compiled=True),
        jobs=[_job("frame_generation", "error")],
    )
    frames = next(item for item in snapshot.stages if item.stage == "frames")
    assert frames.status == STATUS_FAILED_BLOCKING
    assert frames.blocking is True
    assert snapshot.next_operation == "frame_generation"


@pytest.mark.parametrize(
    ("payload", "expected_retryable"),
    [
        ({"retryable": True}, True),
        ({"retryable": False}, False),
        ({}, True),
        ({"systemReconciliationRequired": True}, False),
    ],
)
def test_terminal_outline_launch_failure_respects_retry_authority(
    payload: dict, expected_retryable: bool
) -> None:
    classified = classify_job(
        _job("atom_outline", "error", payload=payload),
        completion_true=False,
    )
    assert classified.status == STATUS_FAILED_BLOCKING
    assert classified.blocking is True
    assert classified.retryable is expected_retryable


def test_later_stage_explicit_nonretryable_payload_keeps_existing_behavior() -> None:
    classified = classify_job(
        _job("frame_generation", "error", payload={"retryable": False}),
        completion_true=False,
    )
    assert classified.status == STATUS_FAILED_BLOCKING
    assert classified.retryable is True


@pytest.mark.parametrize("cause", ["insufficient_credits", "cancelled"])
@pytest.mark.parametrize("completion_true", [False, True])
def test_terminal_outline_retry_authority_precedes_failure_labels(cause, completion_true) -> None:
    classified = classify_job(
        _job("atom_outline", "error", payload={
            "failure_cause": cause, "retryable": False,
            "systemReconciliationRequired": True,
        }),
        completion_true=completion_true,
    )
    assert classified.retryable is False
    assert classified.blocking is not completion_true
    assert classified.status == (STATUS_FAILED_NONBLOCKING if completion_true else STATUS_FAILED_BLOCKING)


def test_credit_stop_is_not_a_generic_error() -> None:
    classified = classify_job(
        _job("video_generation", "error", waitReason="insufficient_credits"),
        completion_true=False,
    )
    assert classified.status == STATUS_CREDIT_STOP
    assert classified.blocking is True
    assert classified.retryable is True


def test_cancellation_is_not_blocking() -> None:
    classified = classify_job(
        _job("frame_generation", "cancelled"),
        completion_true=False,
    )
    assert classified.status == "cancelled"
    assert classified.blocking is False


def test_leftover_video_clips_wait_and_keep_the_video_gate_closed() -> None:
    classified = classify_job(
        _job(
            "video_generation",
            "error",
            payload={
                "failure_cause": "waiting_for_story_atom",
                "failedItemIds": ["clip_scene_0002_0002", "clip_scene_0003_0001"],
                "retryTargets": [],
            },
        ),
        completion_true=False,
    )
    assert classified.status == STATUS_WAITING
    assert classified.blocking is False
    assert classified.retryable is False
    assert classified.reason_code == "waiting_for_story_atom"

    snapshot = _snapshot(
        approvals=_approvals("outline", "entity", "references", "script", "timeline"),
        facts=_facts(
            references_complete=True,
            beats_compiled=True,
            frames_rendered=True,
            clips_complete=False,
        ),
        jobs=[
            _job(
                "video_generation",
                "error",
                payload={
                    "failure_cause": "waiting_for_story_atom",
                    "failedItemIds": ["clip_scene_0002_0002"],
                    "retryTargets": [],
                },
            )
        ],
    )
    video = next(item for item in snapshot.stages if item.stage == "video")
    assert video.completion_true is False
    assert video.status == STATUS_WAITING
    assert video.blocking is False
    assert video.retryable is False
    assert snapshot.workspace_status == "generating_video"
    assert snapshot.machine_state == "VIDEO_RUNNING"


def test_payable_leftover_clips_do_not_force_retry() -> None:
    classified = classify_job(
        _job(
            "video_generation",
            "error",
            payload={
                "failure_cause": "waiting_for_story_atom",
                "failedItemIds": ["clip_scene_0004_0001"],
                "retryTargets": ["clip_scene_0004_0001"],
            },
        ),
        completion_true=False,
    )
    assert classified.status == STATUS_WAITING
    assert classified.blocking is False
    assert classified.retryable is False


def test_script_wave_stays_open_until_the_story_plan_is_authored() -> None:
    # pictures_packaged is a legacy observation. It must not complete Script.
    snapshot = _snapshot(
        approvals=_approvals("outline", "entity", "references"),
        facts=_facts(
            references_complete=True,
            script_authored=False,
            pictures_packaged=True,
        ),
    )
    script = next(item for item in snapshot.stages if item.stage == "script")
    assert script.completion_true is False
    assert script.completion_fact == "script_authored"
    assert snapshot.workspace_status == "generating_script"
    assert snapshot.next_operation == "script_generation"


def test_script_review_opens_on_story_plan_not_pictures() -> None:
    snapshot = _snapshot(
        approvals=_approvals("outline", "entity", "references"),
        facts=_facts(
            references_complete=True,
            script_authored=True,
            pictures_packaged=False,
        ),
    )
    script = next(item for item in snapshot.stages if item.stage == "script")
    assert script.completion_true is True
    assert script.completion_fact == "script_authored"
    assert snapshot.workspace_status == "script_review"
    assert snapshot.next_operation is None


def test_active_script_job_occupies_the_wave_after_the_story_plan_lands() -> None:
    snapshot = _snapshot(
        approvals=_approvals("outline", "entity", "references"),
        facts=_facts(
            references_complete=True,
            script_authored=True,
            pictures_packaged=False,
        ),
        jobs=[_job("script_generation", "running")],
    )
    assert snapshot.workspace_status == "generating_script"
    assert snapshot.next_operation == "script_generation"


def test_storage_only_artifact_exists_without_local_file(tmp_path: Path) -> None:
    record = {
        "image_artifact_id": "frames/frame_001.png",
        "storage_bucket": "project-media",
        "storage_object_path": "projects/p/frames/frame_001.png",
    }
    assert durable_artifact_exists(tmp_path, record) is True
    assert durable_artifact_exists(tmp_path, {"image_artifact_id": "missing.png"}) is False


def test_web_does_not_treat_a_pod_local_file_as_durable(
    tmp_path: Path,
    monkeypatch,
) -> None:
    local = tmp_path / "frames/frame_001.png"
    local.parent.mkdir(parents=True)
    local.write_bytes(b"pod cache only")
    monkeypatch.setenv("MORPHEUSWIRE_SERVICE_ROLE", "web")
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "test-service-role")

    assert durable_artifact_exists(
        tmp_path,
        {"image_artifact_id": "frames/frame_001.png"},
    ) is False
    assert durable_artifact_exists(
        tmp_path,
        {
            "image_artifact_id": "frames/frame_001.png",
            "storage_bucket": "project-media",
            "storage_object_path": "projects/p/frames/frame_001.png",
        },
    ) is True


def test_every_authored_clip_frame_is_required_in_provider_order() -> None:
    package = _v2_clip()
    reqs = binding_requirements(package)
    required = [row for row in reqs if row.required]
    optional = [row for row in reqs if not row.required]
    assert [row.keys["provider_slot"] for row in required] == [
        "image1",
        "image2",
        "image3",
    ]
    assert [row.keys["reference_role"] for row in required] == [
        "opening_anchor",
        "intermediate_anchor",
        "terminal_anchor",
    ]
    assert optional == []
    assert all(row.role != "invalid_v2_reference_plan" for row in reqs)


def test_optional_terminal_duplicate_does_not_change_authored_frame_transport() -> None:
    package = _v2_clip(
        optional=[
            {
                "reference_id": "frame_003",
                "role": "terminal_anchor",
                "required": False,
            }
        ]
    )
    reqs = binding_requirements(package)
    required = [row for row in reqs if row.required]
    optional = [row for row in reqs if not row.required]
    assert [row.keys.get("reference_role") for row in required] == [
        "opening_anchor",
        "intermediate_anchor",
        "terminal_anchor",
    ]
    assert optional == []


def test_packaged_cut_does_not_become_one_clip_per_frame(tmp_path: Path) -> None:
    project = _project_with_packages(
        tmp_path,
        [
            {
                "package_kind": "frame",
                "package_id": "pkg_frame_1",
                "frame_id": "frame_1",
                "sequence": 1,
                "provider_ready": True,
                "prompt": "one",
            },
            {
                "package_kind": "frame",
                "package_id": "pkg_frame_2",
                "frame_id": "frame_2",
                "sequence": 2,
                "provider_ready": True,
                "prompt": "two",
            },
            {
                "package_kind": "frame",
                "package_id": "pkg_frame_3",
                "frame_id": "frame_3",
                "sequence": 3,
                "provider_ready": True,
                "prompt": "three",
            },
            _v2_clip(
                frames=[
                    {"frame_id": "frame_1", "role": "opening_anchor", "order": 1},
                    {"frame_id": "frame_2", "role": "intermediate_anchor", "order": 2},
                    {"frame_id": "frame_3", "role": "terminal_anchor", "order": 3},
                ],
                required=[
                    {
                        "reference_id": "frame_1",
                        "role": "opening_anchor",
                        "required": True,
                    }
                ],
            ),
        ],
    )
    consumed = consume_handoff(project)
    assert consumed.package_native is True
    assert consumed.clip_ids == ("clip_0001",)
    assert consumed.frame_ids == ("frame_1", "frame_2", "frame_3")
    assert consumed.clips[0].opening_frame_only is True


def test_multi_clip_order_is_manifest_order(tmp_path: Path) -> None:
    first = _v2_clip()
    first["clip_id"] = "clip_b"
    first["package_id"] = "clip_b"
    first["sequence"] = 2
    second = _v2_clip()
    second["clip_id"] = "clip_a"
    second["package_id"] = "clip_a"
    second["sequence"] = 1
    project = _project_with_packages(tmp_path, [first, second])
    consumed = consume_handoff(project)
    assert consumed.clip_ids == ("clip_a", "clip_b")


def test_missing_handoff_does_not_invent_clips(tmp_path: Path) -> None:
    project = tmp_path / "empty"
    project.mkdir()
    consumed = consume_handoff(project)
    assert consumed.available is False
    assert consumed.clip_ids == ()
    assert consumed.clip_set_known is False


def test_story_atom_projects_skip_legacy_prelaunch(tmp_path: Path) -> None:
    project = _project_with_packages(tmp_path, [_v2_clip()])
    assert uses_legacy_prelaunch(project) is False


def test_revision_change_after_approval_does_not_reuse_old_next_step() -> None:
    old = _snapshot(
        authoring_revision="sha256:old",
        approvals=_approvals("outline", "entity", "references", "script"),
        facts=_facts(references_complete=True, beats_compiled=True, frames_rendered=True),
    )
    new = _snapshot(
        authoring_revision="sha256:new",
        approvals=_approvals("outline", "entity", "references", "script"),
        facts=_facts(references_complete=True, beats_compiled=True, frames_rendered=False),
    )
    assert old.authoring_revision != new.authoring_revision
    assert new.next_operation == "frame_generation"
    assert old.workspace_status == "timeline_review"


def test_duplicate_complete_attempt_is_idempotent() -> None:
    snapshot = _snapshot(
        approvals=_approvals("outline", "entity"),
        facts=_facts(references_complete=True),
        jobs=[
            _job("reference_build", "complete"),
            _job("reference_build", "complete"),
        ],
    )
    references = next(item for item in snapshot.operations if item.operation == "reference_build")
    assert references.status == STATUS_COMPLETE
    assert snapshot.next_operation is None


def test_evaluate_never_raises_on_empty_inputs() -> None:
    snapshot = evaluate(
        authoring_revision="",
        revision_source="unavailable",
        package_native=False,
        approvals={},
        jobs=None,
        facts={},
    )
    assert snapshot.readable is True
    assert snapshot.workspace_status == "onboarding"


def test_historical_failed_attempt_does_not_make_workspace_status_error() -> None:
    snapshot = _snapshot(
        approvals=_approvals("outline", "entity", "references", "script"),
        facts=_facts(references_complete=True, beats_compiled=True, frames_rendered=True),
        jobs=[_job("reference_build", "error"), _job("script_generation", "error")],
    )
    assert snapshot.workspace_status == "timeline_review"
    assert snapshot.next_operation is None
    for operation in ("reference_build", "script_generation"):
        record = next(item for item in snapshot.operations if item.operation == operation)
        assert record.completion_true is True
        assert record.attempts[0].status == STATUS_FAILED_NONBLOCKING


def test_prerequisite_refusal_waits_when_upstream_fact_completed() -> None:
    snapshot = _snapshot(
        approvals=_approvals("outline", "entity", "references"),
        facts=_facts(references_complete=True),
        jobs=[
            _job("reference_build", "error"),
            _job(
                "script_generation",
                "error",
                waitReason="worker_prerequisite_incomplete",
                execution={"reasonCode": "worker_prerequisite_incomplete"},
            ),
        ],
    )
    snapshot_incomplete = _snapshot(
        approvals=_approvals("outline", "entity", "references"),
        facts=_facts(references_complete=False),
        jobs=[
            _job("reference_build", "error"),
            _job(
                "script_generation",
                "error",
                waitReason="worker_prerequisite_incomplete",
                execution={"reasonCode": "worker_prerequisite_incomplete"},
            ),
        ],
    )
    workers = apply_classifications_to_workers(
        [
            {
                "id": "reference_build",
                "status": "error",
                "execution": {"state": "failed", "action": "retry", "retryable": True},
            },
            {
                "id": "script_generation",
                "status": "error",
                "waitReason": "worker_prerequisite_incomplete",
                "execution": {
                    "state": "failed",
                    "reasonCode": "worker_prerequisite_incomplete",
                    "action": "retry",
                    "retryable": True,
                },
            },
        ],
        snapshot,
    )
    reference = next(item for item in workers if item["id"] == "reference_build")
    script = next(item for item in workers if item["id"] == "script_generation")
    assert reference["execution"]["statusClass"] == STATUS_FAILED_NONBLOCKING
    assert reference["execution"]["action"] == "none"
    assert script["execution"]["state"] == "blocked"
    assert script["execution"]["statusClass"] == STATUS_WAITING
    assert script["execution"]["action"] == "wait"
    assert script["execution"]["retryable"] is False
    assert script["execution"]["reasonCode"] == "worker_prerequisite_incomplete"
    waiting = apply_classifications_to_workers(
        [
            {
                "id": "script_generation",
                "status": "error",
                "waitReason": "worker_prerequisite_incomplete",
                "execution": {
                    "state": "failed",
                    "reasonCode": "worker_prerequisite_incomplete",
                    "action": "retry",
                    "retryable": True,
                },
            },
        ],
        snapshot_incomplete,
    )[0]
    assert waiting["execution"]["action"] == "wait"
    assert waiting["execution"]["retryable"] is False


def test_incomplete_is_not_failed() -> None:
    snapshot = _snapshot(
        approvals=_approvals("outline", "entity", "references", "script"),
        facts=_facts(references_complete=True, beats_compiled=True),
        jobs=[],
    )
    frames = next(item for item in snapshot.stages if item.stage == "frames")
    assert frames.status == STATUS_INCOMPLETE
    assert frames.blocking is False
    assert snapshot.next_operation == "frame_generation"
