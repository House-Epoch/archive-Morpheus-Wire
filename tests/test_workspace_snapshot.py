from __future__ import annotations

from web import workspace_api, workspace_snapshot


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
