from __future__ import annotations

import asyncio
import json
from pathlib import Path

import persistence
from pipeline.storyatom.graph_handle import PictureUnit
from pipeline.storyatom.recovery import (
    _clip_model_mismatch,
    compact_recovery,
    reconcile_storyatom_production,
)


def test_clip_model_mismatch_invalidates_wrong_animation_provider() -> None:
    production = {
        "provider_result": {"model_used": "grok-imagine-video-1.5"}
    }
    assert _clip_model_mismatch(production, "bytedance/seedance-2.5")
    assert not _clip_model_mismatch(production, "grok-imagine-video-1.5")
    assert not _clip_model_mismatch({}, "bytedance/seedance-2.5")
from web.workspace_workers import (
    STATUS_UNAVAILABLE_WORKER_ID,
    _failed_items_from_row,
    apply_worker_revision_overlay,
    workspace_queue_workers,
)


class _FakeStoryAtom:
    def __init__(self, root: Path, *, frame_count: int = 0, missing: set[str] | None = None) -> None:
        self.project_dir = root
        self.ready = True
        self.production = {"artifacts": {}}
        self._missing = set(missing or set())
        self._pictures = [
            PictureUnit(
                cid=f"frame_scene_0001_{index:04d}",
                kind="frame",
                fields={"composition": f"frame {index}"},
                image_prompt=f"draw frame {index}",
            )
            for index in range(1, frame_count + 1)
        ]
        for picture in self._pictures:
            if picture.cid in self._missing:
                continue
            self.production["artifacts"][picture.cid] = {
                "status": "complete",
                "image_artifact_id": f"frames/composed/{picture.cid}.png",
                "storage_bucket": "project-media",
                "storage_object_path": f"frames/composed/{picture.cid}.png",
            }
        self._scenes = [{"cid": "scene_0001", "title": "One"}]
        self._beats = [{"cid": "beat_0001", "scene_id": "scene_0001", "description": "A door opens."}]
        self._script = "# Script\n\n## Scene 1: One\n\n### beat_0001\nA door opens.\n"
        self._stage3 = True

    def pictures(self):
        return list(self._pictures)

    def image_available(self, cid: str) -> bool:
        return cid not in self._missing

    def unit_is_current(self, picture: PictureUnit, *, video: bool = False) -> bool:
        return True

    def video_available(self, cid: str) -> bool:
        return False

    def page_available(self, cid: str) -> bool:
        return False

    def page_is_current(self, cid: str) -> bool:
        return True

    def pages(self):
        return []

    def panels(self):
        return []

    def nodes(self, prefix: str):
        return []

    def cast(self):
        return []

    def ages_for_cast(self, cast_id: str):
        return []

    def scenes(self):
        return list(self._scenes)

    def beats(self):
        return list(self._beats)

    def stage3_authored(self):
        return self._stage3

    def script_markdown(self):
        return self._script

    def _artifact_available(self, cid: str, field: str) -> bool:
        row = self.production["artifacts"].get(cid) or {}
        return bool(row.get(field) or (field == "artifact_id" and row.get("artifact_id")))


def _write_scope(root: Path, scope: str = "film") -> None:
    source = root / "source_files"
    source.mkdir(parents=True, exist_ok=True)
    (source / "onboarding_config.json").write_text(
        json.dumps({"projectScope": scope, "projectScopes": [scope]}),
        encoding="utf-8",
    )


def test_recovery_reports_only_the_one_missing_frame(tmp_path: Path) -> None:
    _write_scope(tmp_path)
    missing = {"frame_scene_0001_0056"}
    sa = _FakeStoryAtom(tmp_path, frame_count=56, missing=missing)

    recovery = reconcile_storyatom_production(tmp_path, graph=sa)
    frames = recovery["frames"]

    assert frames["expected"] == 56
    assert frames["complete"] == 55
    assert frames["missing"] == ["frame_scene_0001_0056"]
    assert frames["retryTargets"] == ["frame_scene_0001_0056"]
    assert frames["recoverable"] is True
    assert frames["ready"] is False


def test_script_surface_requires_substantive_scope_complete_content(tmp_path: Path) -> None:
    _write_scope(tmp_path)
    sa = _FakeStoryAtom(tmp_path)

    ready = reconcile_storyatom_production(tmp_path, graph=sa)["script"]
    assert ready["ready"] is True
    assert ready["source"] == "storyatom.graph"
    assert "A door opens." in ready["text"]
    assert ready["contentHash"]

    # Stage-3-ish evidence alone is not enough. This is the historical awkward
    # gate shape: chrono/structural facts say "authored" while the actual review
    # surface contains no usable script.
    sa._script = "# Script\n"
    empty = reconcile_storyatom_production(tmp_path, graph=sa)["script"]
    assert empty["ready"] is False
    assert empty["missing"] == ["script_surface"]
    assert empty.get("text", "") == ""


def test_recovery_uses_clip_packages_and_owned_dialogue_failures(tmp_path: Path) -> None:
    from pipeline.storyatom.packages.reader import HANDOFF_FORMAT

    _write_scope(tmp_path, "short_story")
    sandbox = tmp_path / "story_atom" / "handoff" / "graph"
    sandbox.mkdir(parents=True)
    (sandbox / "generation_packages.short-film.json").write_text(
        json.dumps(
            {
                "format": HANDOFF_FORMAT,
                "families": ["clip"],
                "package_count": 2,
                "gaps": [],
                "packages": [
                    {
                        "package_kind": "clip",
                        "clip_id": "clip_scene_0001_0001",
                        "frames_consumed": ["frame_scene_0001_0001"],
                        "duration_s": 4,
                        "provider_ready": True,
                        "timeline": [
                            {
                                "kind": "dialogue",
                                "speaker": "cast_ren",
                                "text": "Stay.",
                            }
                        ],
                    },
                    {
                        "package_kind": "clip",
                        "clip_id": "clip_scene_0001_0002",
                        "frames_consumed": ["frame_scene_0001_0002"],
                        "duration_s": 6,
                        "provider_ready": True,
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    sa = _FakeStoryAtom(tmp_path, frame_count=2)
    sa.production["artifacts"]["video_frame_scene_0001_0001"] = {
        "status": "dialogue_incomplete",
        "video_artifact_id": "video/clips/clip_scene_0001_0001.mp4",
        "storage_bucket": "project-media",
        "storage_object_path": "video/clips/clip_scene_0001_0001.mp4",
    }

    clips = reconcile_storyatom_production(tmp_path, graph=sa)["clips"]

    assert clips["expectedIds"] == ["clip_scene_0001_0001", "clip_scene_0001_0002"]
    assert clips["failed"] == ["clip_scene_0001_0001"]
    # Frame stills exist in object storage. That satisfies the required
    # opening still, so the second clip is incomplete video work, not a
    # missing-parent block.
    assert clips["missing"] == ["clip_scene_0001_0002"]
    assert clips["retryTargets"] == ["clip_scene_0001_0002", "clip_scene_0001_0001"]


def test_leftover_video_v2_clip_is_deferred_not_blocking(tmp_path: Path) -> None:
    from pipeline.storyatom.packages.reader import HANDOFF_FORMAT

    _write_scope(tmp_path, "short_story")
    sandbox = tmp_path / "story_atom" / "handoff" / "graph"
    sandbox.mkdir(parents=True)
    (sandbox / "generation_packages.short-film.json").write_text(
        json.dumps(
            {
                "format": HANDOFF_FORMAT,
                "families": ["clip"],
                "package_count": 2,
                "gaps": [
                    {
                        "kind": "video_v2_dialogue_cross_clip_duplicate",
                        "where": "clip_scene_0001_0002",
                        "detail": "dialogue already claimed by another clip",
                    }
                ],
                "packages": [
                    {
                        "package_kind": "clip",
                        "clip_id": "clip_scene_0001_0001",
                        "frames_consumed": ["frame_scene_0001_0001"],
                        "duration_s": 4,
                        "provider_ready": True,
                    },
                    {
                        "package_kind": "clip",
                        "clip_id": "clip_scene_0001_0002",
                        "frames_consumed": ["frame_scene_0001_0002"],
                        "duration_s": 4,
                        "provider_ready": False,
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    sa = _FakeStoryAtom(tmp_path, frame_count=2)
    clips = reconcile_storyatom_production(tmp_path, graph=sa)["clips"]

    assert clips["expectedIds"] == ["clip_scene_0001_0001"]
    assert clips["details"]["deferredIds"] == ["clip_scene_0001_0002"]
    assert "clip_scene_0001_0002" not in clips["blocked"]
    assert "clip_scene_0001_0002" not in clips["missing"]
    assert clips["missing"] == ["clip_scene_0001_0001"]


def test_recovery_reports_fulfilled_gates(tmp_path: Path) -> None:
    _write_scope(tmp_path)
    sa = _FakeStoryAtom(tmp_path)
    logs = tmp_path / "logs"
    logs.mkdir()
    (logs / "ui_workspace_state.json").write_text(
        json.dumps(
            {
                "approvals": {
                    "skeletonApprovedAt": "2026-08-16T07:14:00+00:00",
                    "preAssetsApprovedAt": "2026-08-16T07:15:11+00:00",
                    "referencesApprovedAt": "2026-08-16T07:32:25+00:00",
                    "scriptApprovedAt": "2026-08-16T07:35:13+00:00",
                }
            }
        ),
        encoding="utf-8",
    )

    gates = reconcile_storyatom_production(tmp_path, graph=sa)["gates"]

    assert gates["completeIds"] == ["outline", "entity", "references", "script"]
    assert gates["missing"] == ["timeline", "video"]


def test_worker_failed_items_promote_exact_retry_targets() -> None:
    row = {
        "payload": {
            "failedItems": [
                {
                    "kind": "frame",
                    "id": "frame_scene_0004_0011",
                    "status": "failed",
                    "errorType": "provider returned no image",
                }
            ]
        }
    }
    items = _failed_items_from_row(row)
    assert items == [
        {
            "id": "frame_scene_0004_0011",
            "kind": "frame",
            "status": "failed",
            "errorType": "execution_failed",
            "reasonCode": "execution_failed",
            "displayMessage": "This media item did not finish.",
        }
    ]


def test_stale_failed_items_cannot_override_queue_replan_or_fence(
    monkeypatch,
) -> None:
    failed_items = [
        {
            "id": "frame-old",
            "kind": "frame",
            "status": "failed",
            "errorType": "Traceback /private/path token=secret",
        }
    ]

    class Jobs:
        async def list_pipeline_jobs(self, _project_id, *, include_terminal=True):
            assert include_terminal is True
            return [
                {
                    "job_key": "queued_job",
                    "status": "queued",
                    "target_phase": 5,
                    "payload": {"failedItems": failed_items},
                },
                {
                    "job_key": "revision_job",
                    "status": "error",
                    "target_phase": 6,
                    "payload": {
                        "failedItems": failed_items,
                        "failure_cause": "authoring_revision_mismatch",
                        "revisionState": "stale",
                        "replanRequired": True,
                        "resolutionAction": "retry_current_revision",
                    },
                },
                {
                    "job_key": "fence_job",
                    "status": "queued",
                    "target_phase": 5,
                    "payload": {
                        "failedItems": failed_items,
                        "wait_reason": "project_fence",
                        "blockedByJobKey": "active_job",
                    },
                },
                {
                    "job_key": "failed_job",
                    "status": "error",
                    "target_phase": 5,
                    "payload": {"failedItems": failed_items},
                },
            ]

    monkeypatch.setattr(persistence, "get_pipeline_jobs_persistence", lambda *_args: Jobs())
    workers = asyncio.run(workspace_queue_workers("project_1"))
    by_id = {worker["id"]: worker for worker in workers}

    assert by_id["queued_job"]["execution"]["state"] == "queued"
    assert by_id["revision_job"]["execution"]["state"] == "replanning"
    assert by_id["fence_job"]["execution"]["state"] == "blocked"
    for worker_id in ("queued_job", "revision_job", "fence_job"):
        assert "failedItems" not in by_id[worker_id]
        assert "Traceback" not in repr(by_id[worker_id])

    assert by_id["failed_job"]["execution"]["state"] == "failed"
    assert by_id["failed_job"]["retryTargets"] == ["frame-old"]
    assert by_id["failed_job"]["execution"]["retryTargets"] == ["frame-old"]
    assert "token=secret" not in repr(by_id["failed_job"])


def test_queue_read_failure_returns_safe_typed_status_unavailable_worker(
    monkeypatch,
) -> None:
    class Jobs:
        async def list_pipeline_jobs(self, _project_id, *, include_terminal=True):
            assert include_terminal is True
            raise RuntimeError("Traceback /private/project token=super-secret")

    monkeypatch.setattr(persistence, "get_pipeline_jobs_persistence", lambda *_args: Jobs())

    workers = asyncio.run(workspace_queue_workers("project_1"))

    assert len(workers) == 1
    worker = workers[0]
    assert worker["id"] == STATUS_UNAVAILABLE_WORKER_ID
    assert worker["subProgress"] == {
        "kind": "status_unavailable",
        "retryable": False,
        "lastFailureMessage": (
            "Pipeline queue status is temporarily unavailable. Reconnecting…"
        ),
    }
    assert worker["execution"]["state"] == "blocked"
    assert worker["execution"]["reasonCode"] == "pipeline_queue_status_unavailable"
    assert worker["execution"]["action"] == "wait"
    assert worker["execution"]["retryable"] is False
    assert "super-secret" not in repr(workers)
    assert "/private/project" not in repr(workers)


def test_current_revision_clears_superseded_replan_failure_evidence() -> None:
    workers = [
        {
            "id": "video_generation",
            "status": "queued",
            "expectedAuthoringRevision": "revision-b",
            "failedCount": 1,
            "failedItems": [{"id": "clip-old", "errorType": "old failure"}],
            "retryTargets": ["clip-old"],
            "resolutionAction": "retry_current_revision",
            "execution": {
                "state": "replanning",
                "reasonCode": "authoring_revision_mismatch",
                "displayMessage": "old retry",
                "action": "retry",
                "retryable": True,
                "revisionState": "stale",
                "replanRequired": True,
                "resolutionAction": "retry_current_revision",
                "retryTargets": ["clip-old"],
            },
        }
    ]

    apply_worker_revision_overlay(
        workers,
        current_revision="revision-b",
    )

    worker = workers[0]
    assert worker["revisionState"] == "current"
    assert worker["replanRequired"] is False
    assert worker["resolutionAction"] is None
    assert worker["failedCount"] == 0
    assert "failedItems" not in worker
    assert "retryTargets" not in worker
    assert worker["execution"]["state"] == "queued"
    assert worker["execution"]["reasonCode"] == "already_queued"
    assert worker["execution"]["action"] == "wait"
    assert worker["execution"]["retryable"] is False
    assert worker["execution"]["revisionState"] == "current"
    assert "retryTargets" not in worker["execution"]


def test_error_job_is_not_rewritten_as_story_change_when_web_pod_revision_lags() -> None:
    workers = [
        {
            "id": "reference_build",
            "status": "error",
            "message": "This step stopped before it finished.",
            "expectedAuthoringRevision": "revision-b",
            "waitReason": "worker_prerequisite_incomplete",
            "execution": {
                "state": "failed",
                "reasonCode": "worker_prerequisite_incomplete",
                "displayMessage": "This step stopped before it finished.",
                "action": "retry",
                "retryable": True,
            },
        }
    ]

    apply_worker_revision_overlay(workers, current_revision="revision-a")

    worker = workers[0]
    assert worker["revisionState"] == "current"
    assert worker["replanRequired"] is False
    assert worker.get("resolutionAction") is None
    assert worker["execution"]["state"] != "replanning"
    assert worker["execution"]["reasonCode"] == "worker_prerequisite_incomplete"
    assert worker["waitReason"] != "authoring_revision_mismatch"


def test_complete_job_is_not_marked_stale_when_web_pod_revision_lags() -> None:
    workers = [
        {
            "id": "preproduction_build",
            "status": "complete",
            "expectedAuthoringRevision": "revision-b",
            "execution": {
                "state": "complete",
                "reasonCode": "complete",
                "displayMessage": "This generation pass completed.",
                "action": "none",
                "retryable": False,
            },
        }
    ]

    apply_worker_revision_overlay(workers, current_revision="revision-a")

    worker = workers[0]
    assert worker["revisionState"] == "current"
    assert worker["replanRequired"] is False
    assert worker["execution"]["state"] != "replanning"
    assert worker["execution"]["revisionState"] == "current"


def test_running_job_output_drift_is_not_rewritten_as_revision_stall() -> None:
    workers = [
        {
            "id": "script_generation",
            "status": "running",
            "message": "Writing the script.",
            "expectedAuthoringRevision": "revision-before-output",
            "execution": {
                "state": "running",
                "reasonCode": "running",
                "displayMessage": "Writing the script.",
                "action": "wait",
                "retryable": False,
            },
        }
    ]

    apply_worker_revision_overlay(workers, current_revision="revision-with-output")

    worker = workers[0]
    assert worker["revisionState"] == "current"
    assert worker["replanRequired"] is False
    assert worker.get("waitReason") != "authoring_revision_mismatch"
    assert worker["message"] == "Writing the script."
    assert worker["execution"]["state"] == "running"
    assert worker["execution"]["reasonCode"] == "running"


def test_compact_recovery_keeps_stale_and_convertible_state() -> None:
    compact = compact_recovery(
        {
            "clips": {
                "expected": 1,
                "complete": 0,
                "ready": False,
                "recoverable": True,
                "retryTargets": ["clip_1"],
                "missing": [],
                "failed": [],
                "stale": ["clip_1"],
                "blocked": [],
                "inFlight": [],
            }
        }
    )

    assert compact["clips"]["stale"] == ["clip_1"]
    assert compact["clips"]["state"] == "replanning"
    assert compact["clips"]["readiness"] == "stale"
    assert compact["clips"]["reasonCode"] == "artifact_fingerprint_changed"
    assert compact["clips"]["action"] == "replan"


def test_compact_recovery_preserves_package_wait_and_queue_semantics() -> None:
    compact = compact_recovery(
        {
            "clips": {
                "expected": 2,
                "complete": 0,
                "ready": False,
                "recoverable": False,
                "retryTargets": [],
                "missing": [],
                "failed": [],
                "stale": [],
                "blocked": ["clip_wait"],
                "inFlight": [],
                "details": {
                    "decisions": [
                        {
                            "itemId": "clip_wait",
                            "readiness": "waiting_for_reference",
                            "reasonCode": "required_reference_missing",
                        }
                    ]
                },
            },
            "pages": {
                "expected": 1,
                "complete": 0,
                "ready": False,
                "recoverable": False,
                "retryTargets": [],
                "missing": [],
                "failed": [],
                "stale": [],
                "blocked": [],
                "inFlight": ["page_1"],
                "details": {
                    "decisions": [
                        {
                            "itemId": "page_1",
                            "readiness": "queued",
                            "reasonCode": "already_queued",
                        }
                    ]
                },
            },
        }
    )

    assert compact["clips"]["state"] == "blocked"
    assert compact["clips"]["readiness"] == "waiting_for_reference"
    assert compact["clips"]["reasonCode"] == "required_reference_missing"
    assert compact["pages"]["state"] == "queued"
    assert compact["pages"]["reasonCode"] == "already_queued"


def test_packaged_clip_alias_does_not_certify_current_completion(tmp_path: Path) -> None:
    from pipeline.storyatom.packages.reader import HANDOFF_FORMAT

    _write_scope(tmp_path, "short_story")
    sandbox = tmp_path / "story_atom" / "handoff" / "graph"
    sandbox.mkdir(parents=True)
    (sandbox / "generation_packages.short-film.json").write_text(
        json.dumps(
            {
                "format": HANDOFF_FORMAT,
                "families": ["clip"],
                "package_count": 1,
                "gaps": [],
                "packages": [
                    {
                        "package_kind": "clip",
                        "clip_id": "clip_scene_0001_0001",
                        "frames_consumed": ["frame_scene_0001_0001"],
                        "duration_s": 4,
                        "provider_ready": True,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    sa = _FakeStoryAtom(tmp_path, frame_count=1)
    sa.production["artifacts"]["video_frame_scene_0001_0001"] = {
        "status": "complete",
        "video_artifact_id": "video/clips/old.mp4",
    }
    sa.video_available = lambda cid: cid == "video_frame_scene_0001_0001"

    clips = reconcile_storyatom_production(tmp_path, graph=sa)["clips"]

    assert clips["complete"] == 0
    assert clips["completeIds"] == []
    assert clips["missing"] == ["clip_scene_0001_0001"]


def test_packaged_clip_revision_change_is_replanning_not_complete(tmp_path: Path) -> None:
    from pipeline.storyatom.packages.reader import HANDOFF_FORMAT

    _write_scope(tmp_path, "short_story")
    sandbox = tmp_path / "story_atom" / "handoff" / "graph"
    sandbox.mkdir(parents=True)
    (sandbox / "generation_packages.short-film.json").write_text(
        json.dumps(
            {
                "format": HANDOFF_FORMAT,
                "authoring_revision": "revision-b",
                "families": ["clip"],
                "package_count": 1,
                "gaps": [],
                "packages": [
                    {
                        "package_kind": "clip",
                        "clip_id": "clip_scene_0001_0001",
                        "frames_consumed": ["frame_scene_0001_0001"],
                        "duration_s": 4,
                        "provider_ready": True,
                        "prompt": "Render the authored clip exactly.",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    sa = _FakeStoryAtom(tmp_path, frame_count=1)
    frame_path = tmp_path / "frames" / "composed" / "frame_scene_0001_0001.png"
    frame_path.parent.mkdir(parents=True)
    frame_path.write_bytes(b"frame")
    sa.production["artifacts"]["clip_scene_0001_0001"] = {
        "package_id": "clip_scene_0001_0001",
        "package_kind": "clip",
        "status": "complete",
        "video_artifact_id": "video/clips/old.mp4",
        "storage_bucket": "project-media",
        "storage_object_path": "video/clips/old.mp4",
        "input_authoring_revision": "revision-a",
        "current_authoring_revision": "revision-a",
        "input_package_hash": "old-package-hash",
        "reference_binding_hash": "old-reference-hash",
        "execution_lane": "video_v2_package",
    }

    clips = reconcile_storyatom_production(tmp_path, graph=sa)["clips"]
    compact = compact_recovery({"clips": clips})["clips"]
    decision = clips["details"]["decisions"][0]

    assert clips["complete"] == 0
    assert clips["stale"] == ["clip_scene_0001_0001"]
    assert decision["reasonCode"] == "authoring_revision_mismatch"
    assert decision["revisions"] == {
        "current": "revision-a",
        "package": "revision-b",
        "input": "revision-a",
        "expected": None,
        "match": False,
    }
    assert compact["state"] == "replanning"
    assert compact["reasonCode"] == "authoring_revision_mismatch"


def test_sublocation_placeholder_counts_by_rendered_edit_not_as_blocked(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """The non-provider_ready named-room placeholder must not wedge phase 4.

    Live 2026-08-19 (Brandon Test): 48/50 references rendered, the two
    pkg_subloc_* placeholders were classified blocked forever, so
    references_complete could never become true even after the graph lane
    rendered them as exact parent-image edits.
    """
    from types import SimpleNamespace

    import pipeline.storyatom.packages as packages_module
    from pipeline.storyatom.recovery import reference_package_status

    placeholder = SimpleNamespace(
        identity="pkg_subloc_studio_control_room",
        kind="location_base",
        readiness="waiting_for_story_atom",
        package={"location_id": "subloc_studio_control_room"},
        why=lambda: (
            "pkg_subloc_studio_control_room: waiting_for_story_atom "
            "(package is not provider_ready)"
        ),
    )
    parent = SimpleNamespace(
        identity="pkg_loc_studio",
        kind="location_base",
        readiness="complete",
        package={"location_id": "loc_studio"},
        why=lambda: "pkg_loc_studio: complete (fingerprints match)",
    )
    records = [
        SimpleNamespace(identity="pkg_loc_studio"),
        SimpleNamespace(identity="pkg_subloc_studio_control_room"),
    ]
    registry = SimpleNamespace(
        manifest=SimpleNamespace(authoring_revision="sha256:authored"),
        is_current=True,
        of_kind=lambda *_kinds: records,
    )
    monkeypatch.setattr(packages_module, "packages_available", lambda _root: True)
    monkeypatch.setattr(
        packages_module.PackageRegistry, "load", classmethod(lambda _cls, _root: registry)
    )
    monkeypatch.setattr(
        packages_module, "plan_packages", lambda *_args, **_kwargs: [parent, placeholder]
    )

    class _SA:
        project_dir = tmp_path
        production: dict = {"artifacts": {}}

        def _artifact_available(self, cid: str, key: str) -> bool:
            record = (self.production.get("artifacts") or {}).get(cid) or {}
            return bool(record.get(key))

    sa = _SA()

    unrendered = reference_package_status(sa)
    assert unrendered is not None
    assert unrendered.blocked_ids == ()
    assert unrendered.missing_ids == ("pkg_subloc_studio_control_room",)
    assert unrendered.retryable_ids == ("pkg_subloc_studio_control_room",)
    assert unrendered.ready is False

    sa.production["artifacts"]["subloc_studio_control_room"] = {
        "image_artifact_id": "locations/primary/subloc_studio_control_room.png",
        "status": "complete",
    }
    rendered = reference_package_status(sa)
    assert rendered is not None
    assert rendered.ready is True
    assert rendered.complete == 2
    assert rendered.missing_ids == ()
    assert rendered.blocked_ids == ()


def test_authored_contract_violation_is_not_displayed_as_waiting() -> None:
    # Live 2026-08-19: clips authored with duration_s 12-14 against the 2..10
    # renderer window surfaced as "Waiting for the current story package."
    # Waiting can never fix an authored payload; the row must say re-author.
    from pipeline.storyatom.recovery import (
        _readiness_reason_code,
        _safe_execution_contract,
    )

    reason = (
        "clip_authored_renderer_contract_invalid: clip duration_s 14 is "
        "outside Story Atom window 2..10"
    )
    code = _readiness_reason_code("waiting_for_story_atom", reason)
    assert code == "authored_package_contract_invalid"
    row = _safe_execution_contract(
        lane="clips",
        readiness="waiting_for_story_atom",
        reason_code=code,
        retryable=False,
    )
    assert row["state"] == "blocked"
    assert "re-author" in row["displayMessage"].lower()

    # A genuinely unauthored package keeps the waiting message.
    plain = _readiness_reason_code(
        "waiting_for_story_atom", "package is not provider_ready"
    )
    assert plain == "package_not_provider_ready"
    assert (
        _safe_execution_contract(
            lane="clips",
            readiness="waiting_for_story_atom",
            reason_code=plain,
            retryable=False,
        )["displayMessage"]
        == "Waiting for the current story package."
    )


def test_unrenderable_variant_package_is_deferred_not_blocked(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """A declared variant with no renderer instruction defers; it never wedges phase 4.

    Live 2026-08-25 (The Orchid's Gambit): 122/134 references rendered, twelve
    cast-state and prop-mode packages were ``provider_ready: false`` because
    Story Atom authored no description for them, the lane graded them blocked,
    the gate never opened, and the breaker quarantined reference_build. The
    parent identities were rendered; frames fall back to those stills
    (docs/01-architecture/Reliability Contract.md rule 6).
    """
    from types import SimpleNamespace

    import pipeline.storyatom.packages as packages_module
    from pipeline.storyatom.recovery import reference_package_status

    parent = SimpleNamespace(
        identity="pkg_cast_mei",
        kind="cast_base",
        readiness="complete",
        package={"package_kind": "cast_base", "cast_id": "cast_mei"},
        why=lambda: "pkg_cast_mei: complete (fingerprints match)",
    )
    state_variant = SimpleNamespace(
        identity="pkg_cast_mei_state_mei_escape_bridal",
        kind="cast_variant",
        readiness="waiting_for_story_atom",
        reason="package is not provider_ready",
        package={
            "package_kind": "cast_variant",
            "variant_kind": "state",
            "cast_id": "cast_mei",
            "parent_package_id": "pkg_cast_mei_age_mei_adult",
            "provider_ready": False,
        },
        why=lambda: (
            "pkg_cast_mei_state_mei_escape_bridal: waiting_for_story_atom "
            "(package is not provider_ready)"
        ),
    )
    unauthored_base = SimpleNamespace(
        identity="pkg_prop_lantern",
        kind="prop_base",
        readiness="waiting_for_story_atom",
        reason="package is not provider_ready",
        package={"package_kind": "prop_base", "prop_id": "prop_lantern", "provider_ready": False},
        why=lambda: "pkg_prop_lantern: waiting_for_story_atom (package is not provider_ready)",
    )
    records = [
        SimpleNamespace(identity="pkg_cast_mei"),
        SimpleNamespace(identity="pkg_cast_mei_state_mei_escape_bridal"),
        SimpleNamespace(identity="pkg_prop_lantern"),
    ]
    registry = SimpleNamespace(
        manifest=SimpleNamespace(authoring_revision="sha256:authored"),
        is_current=True,
        of_kind=lambda *_kinds: records,
    )
    monkeypatch.setattr(packages_module, "packages_available", lambda _root: True)
    monkeypatch.setattr(
        packages_module.PackageRegistry, "load", classmethod(lambda _cls, _root: registry)
    )
    monkeypatch.setattr(
        packages_module,
        "plan_packages",
        lambda *_args, **_kwargs: [parent, state_variant, unauthored_base],
    )

    class _SA:
        project_dir = tmp_path
        production: dict = {"artifacts": {}}

        def _artifact_available(self, cid: str, key: str) -> bool:
            record = (self.production.get("artifacts") or {}).get(cid) or {}
            return bool(record.get(key))

    sa = _SA()
    status = reference_package_status(sa)
    assert status is not None
    # The variant is deferred out of the expected set; the base identity with
    # nothing to render from still blocks, because nothing can stand in for it.
    assert "pkg_cast_mei_state_mei_escape_bridal" not in status.expected_ids
    assert status.details["deferredIds"] == ["pkg_cast_mei_state_mei_escape_bridal"]
    assert status.blocked_ids == ("pkg_prop_lantern",)
    deferred_row = next(
        row
        for row in status.details["decisions"]
        if row["packageId"] == "pkg_cast_mei_state_mei_escape_bridal"
    )
    assert deferred_row["state"] == "deferred"
    assert deferred_row["reasonCode"] == "package_not_provider_ready"
    assert deferred_row["retryable"] is False

    # Without the unauthored base, the lane is ready with the variant deferred.
    monkeypatch.setattr(
        packages_module, "plan_packages", lambda *_args, **_kwargs: [parent, state_variant]
    )
    registry.of_kind = lambda *_kinds: records[:2]
    sa.production["artifacts"]["pkg_cast_mei"] = {
        "image_artifact_id": "cast/primary/cast_mei.png",
        "status": "complete",
    }
    ready = reference_package_status(sa)
    assert ready is not None
    assert ready.ready is True
    assert ready.expected_ids == ("pkg_cast_mei",)
    assert ready.blocked_ids == ()
