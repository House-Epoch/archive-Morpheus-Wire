"""Parity tests for the three status-derivation functions.

The audit (Pipeline Sync Audit Wave 1) found three divergent
implementations of "what status is this project in?":

  - workspace_api._status_from_phase_files (sidecar)
  - web_gateway.derive_workflow_status (gateway HTTP)
  - desktop-runtime.mjs deriveWorkflowStatus (Electron desktop runtime)

These tests pin the Python pair (sidecar + gateway) so they always
agree on the same input. The Electron runtime is a separate JS
implementation that mirrors the Python helper `resolve_dirty_phase_status`
and is tested separately when a JS test runner is configured.

TODO (separate task): once a JS test runner (vitest/jest) is added to
package.json, port these fixtures into apps/morpheus-studio/electron/__tests__/
and assert deriveWorkflowStatus returns the same status string for each
fixture. The package currently has no JS test runner configured, so we
intentionally do not add a JS test file here.
"""
from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path
from typing import Any

import pytest


def _load_modules(monkeypatch):
    """Fresh import so test-time monkeypatches stick."""
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("VITE_SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_ANON_KEY", raising=False)
    monkeypatch.delenv("VITE_SUPABASE_ANON_KEY", raising=False)
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)
    sys.modules.pop("web_gateway", None)
    sys.modules.pop("workspace_api", None)
    import workspace_api as wa

    importlib.reload(wa)
    import web_gateway as wg

    importlib.reload(wg)
    return wa, wg


def _make_project(
    tmp_path: Path,
    *,
    project_name: str = "proj_001",
    has_skeleton: bool = False,
    has_creative_output: bool = False,
    cast: list[dict[str, Any]] | None = None,
    locations: list[dict[str, Any]] | None = None,
    props: list[dict[str, Any]] | None = None,
    frames: list[dict[str, Any]] | None = None,
    composed_frames: list[str] | None = None,
    clip_files: list[str] | None = None,
    phases: dict[str, Any] | None = None,
    approvals: dict[str, Any] | None = None,
    pipeline_invalidations: dict[str, Any] | None = None,
    onboarding_concept_submitted: bool = False,
) -> Path:
    project_dir = tmp_path / project_name
    project_dir.mkdir(parents=True, exist_ok=True)

    # creative outputs
    co_dir = project_dir / "creative_output"
    co_dir.mkdir(parents=True, exist_ok=True)
    if has_skeleton:
        (co_dir / "outline_skeleton.md").write_text("# Outline\n", encoding="utf-8")
    if has_creative_output:
        (co_dir / "creative_output.md").write_text("# Creative\n", encoding="utf-8")

    # Create real on-disk files for declared cast/location/prop image paths.
    # The sidecar's `_asset_available` requires either a storage_object_path
    # OR the file existing under project_dir. Without this, sidecar reports
    # has_reference_assets=False while gateway reports True (gateway only
    # checks the path string, not the file). For test parity we materialize
    # both signals — `storage_object_path` on the item makes the asset
    # "available" without needing local files, but creating the file too
    # is the most realistic fixture.
    for item in (cast or []):
        rel = item.get("compositePath")
        if rel:
            target = project_dir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"png")
    for item in (locations or []):
        rel = item.get("primaryImagePath") or item.get("imagePath")
        if rel:
            target = project_dir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"png")
    for item in (props or []):
        rel = item.get("imagePath")
        if rel:
            target = project_dir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"png")

    # composed frames — create per-frame composed image files for any
    # frames declared in the manifest. The sidecar's
    # `pipeline_artifact_progress` resolves frame images via
    # `_resolve_frame_image_rel`, which expects files at
    # `frames/composed/<frameId>_gen.png`. The gateway uses a simpler
    # glob; we need both to agree, so we materialize the canonical path.
    composed_dir = project_dir / "frames" / "composed"
    composed_dir.mkdir(parents=True, exist_ok=True)
    for frame in (frames or []):
        frame_id = str(frame.get("frameId") or "").strip()
        if frame_id and frame.get("generatedImagePath"):
            target = project_dir / frame["generatedImagePath"]
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"png")
    for name in (composed_frames or []):
        (composed_dir / name).write_text("png", encoding="utf-8")

    # clip files — same parity story for video/clips/<frameId>.mp4.
    clips_dir = project_dir / "video" / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)
    for frame in (frames or []):
        frame_id = str(frame.get("frameId") or "").strip()
        if frame_id and frame.get("videoPath"):
            target = project_dir / frame["videoPath"]
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"mp4")
    for name in (clip_files or []):
        (clips_dir / name).write_text("mp4", encoding="utf-8")

    # source files
    src_dir = project_dir / "source_files"
    src_dir.mkdir(parents=True, exist_ok=True)
    onboarding: dict[str, Any] = {"projectName": project_name}
    if onboarding_concept_submitted:
        onboarding["conceptSubmittedAt"] = "2026-04-26T10:00:00Z"
    (src_dir / "onboarding_config.json").write_text(json.dumps(onboarding), encoding="utf-8")

    # manifest
    manifest = {
        "projectName": project_name,
        "phases": phases or {},
        "cast": cast or [],
        "locations": locations or [],
        "props": props or [],
        "frames": frames or [],
    }
    (project_dir / "project_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    # graph (empty narrative_graph by default)
    graph_dir = project_dir / "graph"
    graph_dir.mkdir(parents=True, exist_ok=True)
    (graph_dir / "narrative_graph.json").write_text(json.dumps({}), encoding="utf-8")

    # workspace state (logs/ui_workspace_state.json)
    logs_dir = project_dir / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    state = {
        "approvals": approvals or {},
        "changeRequests": [],
        "reviewEntityChanges": [],
        "pipelineInvalidations": pipeline_invalidations or {},
    }
    (logs_dir / "ui_workspace_state.json").write_text(json.dumps(state), encoding="utf-8")

    return project_dir


def _phase(status: str = "complete") -> dict[str, Any]:
    return {"status": status}


# Fixture matrix: each entry is (label, kwargs_for_make_project)
FIXTURES: list[tuple[str, dict[str, Any]]] = [
    (
        "blank_onboarding",
        {},
    ),
    (
        "skeleton_review",
        {"has_skeleton": True, "has_creative_output": True, "phases": {"phase_0": _phase()}},
    ),
    (
        "skeleton_approved_no_phase2",
        {
            "has_skeleton": True,
            "has_creative_output": True,
            "phases": {"phase_0": _phase(), "phase_1": _phase()},
            "approvals": {"skeletonApprovedAt": "2026-04-26T10:05:00Z"},
        },
    ),
    (
        "entity_review_phase2_complete_no_refs_ready",
        {
            "has_skeleton": True,
            "has_creative_output": True,
            "phases": {
                "phase_0": _phase(),
                "phase_1": _phase(),
                "phase_2": _phase(),
            },
            "approvals": {"skeletonApprovedAt": "2026-04-26T10:05:00Z"},
            # Cast is declared (so expected > 0) but compositePath not yet
            # produced (so reference_ready < expected, has_reference_assets=False).
            "cast": [{"castId": "c1"}],
        },
    ),
    (
        "reference_review_assets_ready",
        {
            "has_skeleton": True,
            "has_creative_output": True,
            "phases": {
                "phase_0": _phase(),
                "phase_1": _phase(),
                "phase_2": _phase(),
                "phase_3": _phase(),
            },
            "approvals": {
                "skeletonApprovedAt": "2026-04-26T10:05:00Z",
                "preAssetsApprovedAt": "2026-04-26T10:10:00Z",
            },
            "cast": [{"castId": "c1", "compositePath": "cast/composites/c1.png", "compositeStatus": "complete"}],
            "locations": [{"locationId": "l1", "imagePath": "locations/primary/l1.png", "imageStatus": "complete"}],
        },
    ),
    (
        "generating_frames_after_refs_approved",
        {
            "has_skeleton": True,
            "has_creative_output": True,
            "phases": {
                "phase_0": _phase(),
                "phase_1": _phase(),
                "phase_2": _phase(),
                "phase_3": _phase(),
            },
            "approvals": {
                "skeletonApprovedAt": "2026-04-26T10:05:00Z",
                "preAssetsApprovedAt": "2026-04-26T10:10:00Z",
                "referencesApprovedAt": "2026-04-26T10:15:00Z",
            },
            "cast": [{"castId": "c1", "compositePath": "cast/composites/c1.png", "compositeStatus": "complete"}],
        },
    ),
    (
        "timeline_review_with_composed_frames",
        {
            "has_skeleton": True,
            "has_creative_output": True,
            "phases": {
                "phase_0": _phase(),
                "phase_1": _phase(),
                "phase_2": _phase(),
                "phase_3": _phase(),
                "phase_4": _phase(),
            },
            # Note: NO referencesApprovedAt — sidecar order checks
            # `referencesApprovedAt or hasAnyComposedFrames` BEFORE the
            # `allComposedFramesReady` branch. With 1/1 composed frames the
            # sidecar would still take the timeline_review path because
            # allComposedFramesReady=True is checked earlier. To make both
            # functions agree we use the timeline_review-eligible shape.
            "approvals": {
                "skeletonApprovedAt": "2026-04-26T10:05:00Z",
                "preAssetsApprovedAt": "2026-04-26T10:10:00Z",
            },
            "cast": [{"castId": "c1", "compositePath": "cast/composites/c1.png", "compositeStatus": "complete"}],
            "frames": [
                {
                    "frameId": "frame_001",
                    "generatedImagePath": "frames/composed/frame_001_gen.png",
                },
            ],
        },
    ),
    (
        "complete_with_clips",
        {
            "has_skeleton": True,
            "has_creative_output": True,
            "phases": {f"phase_{i}": _phase() for i in range(7)},
            "approvals": {
                "skeletonApprovedAt": "2026-04-26T10:05:00Z",
                "preAssetsApprovedAt": "2026-04-26T10:10:00Z",
                "referencesApprovedAt": "2026-04-26T10:15:00Z",
                "timelineApprovedAt": "2026-04-26T10:20:00Z",
            },
            "cast": [{"castId": "c1", "compositePath": "cast/composites/c1.png", "compositeStatus": "complete"}],
            "frames": [
                {
                    "frameId": "frame_001",
                    "generatedImagePath": "frames/composed/frame_001_gen.png",
                    "videoPath": "video/clips/frame_001.mp4",
                },
            ],
        },
    ),
    # === Dirty-phase fixtures — these were the B3 fall-through bugs. ===
    (
        "dirty_phase_5_with_stale_clips",
        {
            "has_skeleton": True,
            "has_creative_output": True,
            "phases": {f"phase_{i}": _phase() for i in range(7)},
            "approvals": {
                "skeletonApprovedAt": "2026-04-26T10:05:00Z",
                "preAssetsApprovedAt": "2026-04-26T10:10:00Z",
                "referencesApprovedAt": "2026-04-26T10:15:00Z",
                # No timelineApprovedAt — the user is reworking the timeline.
            },
            "cast": [{"castId": "c1", "compositePath": "cast/composites/c1.png", "compositeStatus": "complete"}],
            "frames": [
                {
                    "frameId": "frame_001",
                    "generatedImagePath": "frames/composed/frame_001_gen.png",
                    "videoPath": "video/clips/frame_001.mp4",  # stale leftover
                },
            ],
            "pipeline_invalidations": {
                "phase_5": {"phase": 5, "dirtyAt": "2026-04-26T10:25:00Z", "reason": "timeline_edited"},
            },
        },
    ),
    (
        "dirty_phase_5_timeline_approved",
        {
            "has_skeleton": True,
            "has_creative_output": True,
            "phases": {f"phase_{i}": _phase() for i in range(7)},
            "approvals": {
                "skeletonApprovedAt": "2026-04-26T10:05:00Z",
                "preAssetsApprovedAt": "2026-04-26T10:10:00Z",
                "referencesApprovedAt": "2026-04-26T10:15:00Z",
                "timelineApprovedAt": "2026-04-26T10:20:00Z",
            },
            "cast": [{"castId": "c1", "compositePath": "cast/composites/c1.png", "compositeStatus": "complete"}],
            "pipeline_invalidations": {
                "phase_5": {"phase": 5, "dirtyAt": "2026-04-26T10:25:00Z", "reason": "regen"},
            },
        },
    ),
    (
        "dirty_phase_4_with_stale_clips",
        {
            "has_skeleton": True,
            "has_creative_output": True,
            "phases": {f"phase_{i}": _phase() for i in range(7)},
            "approvals": {
                "skeletonApprovedAt": "2026-04-26T10:05:00Z",
                "preAssetsApprovedAt": "2026-04-26T10:10:00Z",
                # references no longer approved — user reworked the assets
            },
            "cast": [{"castId": "c1", "compositePath": "cast/composites/c1.png", "compositeStatus": "complete"}],
            "frames": [
                {
                    "frameId": "frame_001",
                    "generatedImagePath": "frames/composed/frame_001_gen.png",  # stale
                    "videoPath": "video/clips/frame_001.mp4",  # stale
                },
            ],
            "pipeline_invalidations": {
                "phase_4": {"phase": 4, "dirtyAt": "2026-04-26T10:25:00Z", "reason": "asset_swap"},
            },
        },
    ),
    (
        "dirty_phase_4_refs_approved",
        {
            "has_skeleton": True,
            "has_creative_output": True,
            "phases": {f"phase_{i}": _phase() for i in range(7)},
            "approvals": {
                "skeletonApprovedAt": "2026-04-26T10:05:00Z",
                "preAssetsApprovedAt": "2026-04-26T10:10:00Z",
                "referencesApprovedAt": "2026-04-26T10:15:00Z",
            },
            "cast": [{"castId": "c1", "compositePath": "cast/composites/c1.png", "compositeStatus": "complete"}],
            "pipeline_invalidations": {
                "phase_4": {"phase": 4, "dirtyAt": "2026-04-26T10:25:00Z", "reason": "frame_redo"},
            },
        },
    ),
    (
        "dirty_preproduction_phase_2",
        {
            "has_skeleton": True,
            "has_creative_output": True,
            "phases": {f"phase_{i}": _phase() for i in range(7)},
            "approvals": {
                "skeletonApprovedAt": "2026-04-26T10:05:00Z",
                "preAssetsApprovedAt": "2026-04-26T10:10:00Z",
                "referencesApprovedAt": "2026-04-26T10:15:00Z",
                "timelineApprovedAt": "2026-04-26T10:20:00Z",
            },
            "cast": [{"castId": "c1", "compositePath": "cast/composites/c1.png", "compositeStatus": "complete"}],
            "frames": [
                {
                    "frameId": "frame_001",
                    "generatedImagePath": "frames/composed/frame_001_gen.png",
                    "videoPath": "video/clips/frame_001.mp4",
                },
            ],
            "pipeline_invalidations": {
                "phase_2": {"phase": 2, "dirtyAt": "2026-04-26T10:25:00Z", "reason": "graph_rewind"},
            },
        },
    ),
]


@pytest.mark.parametrize("label,kwargs", FIXTURES, ids=[f[0] for f in FIXTURES])
def test_sidecar_and_gateway_status_parity(monkeypatch, tmp_path: Path, label: str, kwargs: dict[str, Any]) -> None:
    """Sidecar `_status_from_phase_files` and gateway `derive_workflow_status`
    must return the same `(status, progress)` for the same project state.
    """
    wa, wg = _load_modules(monkeypatch)

    project_dir = _make_project(tmp_path, **kwargs)
    manifest = json.loads((project_dir / "project_manifest.json").read_text(encoding="utf-8"))
    graph = json.loads((project_dir / "graph" / "narrative_graph.json").read_text(encoding="utf-8"))
    workspace_state = json.loads((project_dir / "logs" / "ui_workspace_state.json").read_text(encoding="utf-8"))

    sidecar_status, sidecar_progress = wa._status_from_phase_files(project_dir, manifest)
    gateway_summary = wg.derive_workflow_status(project_dir, manifest, graph, workspace_state)

    assert gateway_summary["status"] == sidecar_status, (
        f"[{label}] sidecar={sidecar_status!r} gateway={gateway_summary['status']!r}"
    )
    assert int(gateway_summary["progress"]) == int(sidecar_progress), (
        f"[{label}] sidecar_progress={sidecar_progress} gateway_progress={gateway_summary['progress']}"
    )


def test_dirty_phase_4_never_falls_through(monkeypatch, tmp_path: Path) -> None:
    """B3 regression guard: dirty_phase_4 with stale clips must NOT
    report `complete`.
    """
    wa, wg = _load_modules(monkeypatch)

    project_dir = _make_project(
        tmp_path,
        has_skeleton=True,
        has_creative_output=True,
        phases={f"phase_{i}": _phase() for i in range(7)},
        approvals={
            "skeletonApprovedAt": "2026-04-26T10:05:00Z",
            "preAssetsApprovedAt": "2026-04-26T10:10:00Z",
        },
        cast=[{"castId": "c1", "compositePath": "cast/composites/c1.png", "compositeStatus": "complete"}],
        frames=[
            {
                "frameId": "frame_001",
                "generatedImagePath": "frames/composed/frame_001_gen.png",
                "videoPath": "video/clips/frame_001.mp4",
            },
        ],
        pipeline_invalidations={"phase_4": {"phase": 4, "dirtyAt": "2026-04-26T10:25:00Z"}},
    )
    manifest = json.loads((project_dir / "project_manifest.json").read_text(encoding="utf-8"))
    graph = json.loads((project_dir / "graph" / "narrative_graph.json").read_text(encoding="utf-8"))
    workspace_state = json.loads((project_dir / "logs" / "ui_workspace_state.json").read_text(encoding="utf-8"))
    sidecar_status, _ = wa._status_from_phase_files(project_dir, manifest)
    gateway_summary = wg.derive_workflow_status(project_dir, manifest, graph, workspace_state)
    assert sidecar_status != "complete", "dirty phase_4 must never resolve to 'complete'"
    assert gateway_summary["status"] != "complete", "gateway dirty phase_4 must never resolve to 'complete'"


def test_dirty_phase_5_never_falls_through(monkeypatch, tmp_path: Path) -> None:
    """B3 regression guard: dirty_phase_5 with stale clips must NOT
    report `complete`.
    """
    wa, wg = _load_modules(monkeypatch)

    project_dir = _make_project(
        tmp_path,
        has_skeleton=True,
        has_creative_output=True,
        phases={f"phase_{i}": _phase() for i in range(7)},
        approvals={
            "skeletonApprovedAt": "2026-04-26T10:05:00Z",
            "preAssetsApprovedAt": "2026-04-26T10:10:00Z",
            "referencesApprovedAt": "2026-04-26T10:15:00Z",
        },
        cast=[{"castId": "c1", "compositePath": "cast/composites/c1.png", "compositeStatus": "complete"}],
        frames=[
            {
                "frameId": "frame_001",
                "generatedImagePath": "frames/composed/frame_001_gen.png",
                "videoPath": "video/clips/frame_001.mp4",
            },
        ],
        pipeline_invalidations={"phase_5": {"phase": 5, "dirtyAt": "2026-04-26T10:25:00Z"}},
    )
    manifest = json.loads((project_dir / "project_manifest.json").read_text(encoding="utf-8"))
    graph = json.loads((project_dir / "graph" / "narrative_graph.json").read_text(encoding="utf-8"))
    workspace_state = json.loads((project_dir / "logs" / "ui_workspace_state.json").read_text(encoding="utf-8"))
    sidecar_status, _ = wa._status_from_phase_files(project_dir, manifest)
    gateway_summary = wg.derive_workflow_status(project_dir, manifest, graph, workspace_state)
    assert sidecar_status != "complete", "dirty phase_5 must never resolve to 'complete'"
    assert gateway_summary["status"] != "complete", "gateway dirty phase_5 must never resolve to 'complete'"


def test_resolve_dirty_phase_status_returns_none_when_clean(monkeypatch) -> None:
    """The shared helper must return None for clean projects so callers
    fall through to their normal non-dirty status logic.
    """
    wa, _ = _load_modules(monkeypatch)
    assert (
        wa.resolve_dirty_phase_status(
            approvals={"timelineApprovedAt": "x"},
            dirty_phases={},
            artifact_progress={"allComposedFramesReady": True},
        )
        is None
    )
