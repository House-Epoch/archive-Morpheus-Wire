from __future__ import annotations

import json

from pipeline.storyatom.production_state import empty_state, save_production_state
from web import workspace_api, workspace_snapshot
from web.workspace_state import invalidate_workspace_snapshot_cache


def test_workspace_api_reexports_snapshot_helpers_for_compatibility():
    assert workspace_api._build_workspace_snapshot_uncached is workspace_snapshot._build_workspace_snapshot_uncached
    assert workspace_api.build_workspace_snapshot is workspace_snapshot.build_workspace_snapshot


def test_workspace_snapshot_failure_payload_is_stable(monkeypatch, tmp_path):
    def fail_load_json(*_args, **_kwargs):
        raise RuntimeError("load failed")

    monkeypatch.setattr(workspace_snapshot, "load_json", fail_load_json)

    snapshot = workspace_snapshot._build_workspace_snapshot_uncached("project_a", tmp_path)

    assert snapshot["_incomplete"] is True
    assert snapshot["project"] == {"id": "project_a", "title": "", "status": "initializing"}
    assert snapshot["pipelineBlocked"] is None
    assert snapshot["schemaUpdate"] == {"stale": False}
    assert snapshot["reports"]["finalExport"] is None


def test_workspace_snapshot_cache_invalidates_when_direct_graph_changes(monkeypatch, tmp_path):
    """A reference-build graph write must retire the pre-build UI snapshot."""

    graph_dir = tmp_path / "graph"
    graph_dir.mkdir(parents=True)
    graph_path = graph_dir / "narrative_graph.v5.json"
    graph_path.write_text(json.dumps({"schema_version": "5", "revision": 1}), encoding="utf-8")

    builds: list[int] = []

    def build(_project_id, _project_dir):
        builds.append(len(builds) + 1)
        return {"build": builds[-1]}

    monkeypatch.setattr(workspace_snapshot, "_build_workspace_snapshot_uncached", build)
    invalidate_workspace_snapshot_cache(tmp_path)

    first = workspace_snapshot.build_workspace_snapshot("project_a", tmp_path)
    cached = workspace_snapshot.build_workspace_snapshot("project_a", tmp_path)

    assert first == {"build": 1}
    assert cached is first
    assert builds == [1]

    # Change both size and mtime so the assertion is stable on filesystems with
    # coarse timestamp resolution.
    graph_path.write_text(
        json.dumps({"schema_version": "5", "revision": 2, "reference_artifact_ids": ["asset_1"]}),
        encoding="utf-8",
    )

    refreshed = workspace_snapshot.build_workspace_snapshot("project_a", tmp_path)

    assert refreshed == {"build": 2}
    assert builds == [1, 2]


def test_workspace_read_does_not_mutate_production_state(tmp_path):
    state = empty_state()
    state["artifacts"]["frame_a"] = {
        "kind": "image",
        "image_artifact_id": "frames/composed/frame_a.png",
        "status": "complete",
    }
    state_path = save_production_state(tmp_path, state)
    before = state_path.read_bytes()
    invalidate_workspace_snapshot_cache(tmp_path)

    workspace_snapshot.build_workspace_snapshot("project_a", tmp_path)

    assert state_path.read_bytes() == before
