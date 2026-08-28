"""Graph snapshot path must prefer narrative_graph.v5.json for Supabase wiring."""

from __future__ import annotations

import json
from pathlib import Path

from persistence.graph_snapshots import resolve_local_graph_path, write_local_graph_files


def test_resolve_local_graph_path_prefers_v5(tmp_path: Path) -> None:
    graph_dir = tmp_path / "graph"
    graph_dir.mkdir()
    legacy = graph_dir / "narrative_graph.json"
    v5 = graph_dir / "narrative_graph.v5.json"
    legacy.write_text('{"schema_version": 4}', encoding="utf-8")
    v5.write_text('{"schema_version": 5, "scenes": []}', encoding="utf-8")
    assert resolve_local_graph_path(tmp_path) == v5


def test_resolve_local_graph_path_falls_back_to_legacy(tmp_path: Path) -> None:
    graph_dir = tmp_path / "graph"
    graph_dir.mkdir()
    legacy = graph_dir / "narrative_graph.json"
    legacy.write_text('{"schema_version": 4}', encoding="utf-8")
    assert resolve_local_graph_path(tmp_path) == legacy


def test_resolve_local_graph_path_keeps_schema_v3_authoritative(tmp_path: Path) -> None:
    graph_dir = tmp_path / "graph"
    graph_dir.mkdir()
    legacy = graph_dir / "narrative_graph.json"
    v5 = graph_dir / "narrative_graph.v5.json"
    legacy.write_text(
        '{"schema_version": 3, "frames": {"f_1": {}}, "frame_order": ["f_1"]}',
        encoding="utf-8",
    )
    v5.write_text(
        '{"schema_version": 5, "frames": [{"frame_id": "f_1"}]}',
        encoding="utf-8",
    )

    assert resolve_local_graph_path(tmp_path) == legacy


def test_write_local_graph_files_dual_writes(tmp_path: Path) -> None:
    payload = {"schema_version": 5, "scenes": [{"scene_id": "scene_001"}]}
    written = write_local_graph_files(tmp_path, payload)
    assert written.name == "narrative_graph.v5.json"
    assert written.is_file()
    legacy = tmp_path / "graph" / "narrative_graph.json"
    assert legacy.is_file()
    assert json.loads(legacy.read_text(encoding="utf-8"))["schema_version"] == 5


# ─── snapshot → local v5 sync ───────────────────────────────────────────────
# sync_graph_snapshot_to_local wrote only narrative_graph.json, but every
# Studio gate reads the v5 file (load_graph_v5 / _graph_facts /
# ensemble_phase_status / direct_outline_scenes). On a web/sidecar host the v5
# copy was therefore only ever populated by the project-assets hydrate and
# never refreshed from the authoritative snapshot, so a project whose sidecar
# spawned before atom_outline finished kept its zero-scene scaffold forever.


def _v5(scenes: int, *, cast: int = 1) -> dict:
    return {
        "schema_version": 5,
        "project": {"pipeline_engine": "ensemble_v0_2_1"},
        "scenes": [{"scene_id": f"scene_{i:03d}"} for i in range(1, scenes + 1)],
        "cast": [{"cast_id": f"cast_{i:03d}"} for i in range(1, cast + 1)],
    }


def test_snapshot_sync_lands_on_the_canonical_v5_path(tmp_path: Path) -> None:
    from persistence.runtime import _sync_snapshot_to_local_v5

    write_local_graph_files(tmp_path, _v5(0))  # scaffold: no scenes yet
    assert _sync_snapshot_to_local_v5(tmp_path, _v5(10)) is True

    v5 = json.loads((tmp_path / "graph" / "narrative_graph.v5.json").read_text(encoding="utf-8"))
    assert len(v5["scenes"]) == 10


def test_snapshot_sync_writes_v5_when_absent(tmp_path: Path) -> None:
    from persistence.runtime import _sync_snapshot_to_local_v5

    assert _sync_snapshot_to_local_v5(tmp_path, _v5(3)) is True
    assert (tmp_path / "graph" / "narrative_graph.v5.json").is_file()


def test_snapshot_sync_skips_story_atom_owned_projects(tmp_path: Path) -> None:
    from persistence.runtime import _sync_snapshot_to_local_v5

    sandbox = tmp_path / "story_atom" / "proj" / "graph"
    sandbox.mkdir(parents=True)
    (sandbox / "project_graph.json").write_text(
        json.dumps({"nodes": [{"cid": "cast_a", "type": "cast_"}]}),
        encoding="utf-8",
    )
    assert _sync_snapshot_to_local_v5(tmp_path, _v5(8)) is False
    assert not (tmp_path / "graph" / "narrative_graph.v5.json").exists()


def test_snapshot_sync_never_downgrades_a_richer_local_graph(tmp_path: Path) -> None:
    """A stale/poorer snapshot must not roll back local stamps."""
    from persistence.runtime import _sync_snapshot_to_local_v5

    write_local_graph_files(tmp_path, _v5(10))
    assert _sync_snapshot_to_local_v5(tmp_path, _v5(0)) is False

    v5 = json.loads((tmp_path / "graph" / "narrative_graph.v5.json").read_text(encoding="utf-8"))
    assert len(v5["scenes"]) == 10


def test_snapshot_sync_ignores_a_legacy_shaped_snapshot(tmp_path: Path) -> None:
    from persistence.runtime import _sync_snapshot_to_local_v5

    write_local_graph_files(tmp_path, _v5(2))
    assert _sync_snapshot_to_local_v5(tmp_path, {"schema_version": 4, "scenes": {}}) is False

    v5 = json.loads((tmp_path / "graph" / "narrative_graph.v5.json").read_text(encoding="utf-8"))
    assert len(v5["scenes"]) == 2


def test_snapshot_sync_heals_an_unreadable_local_v5(tmp_path: Path) -> None:
    """load_graph_v5 returns {} for a corrupt file, so the Studio reads the
    project as non-direct. The snapshot can repair that for free."""
    from persistence.runtime import _sync_snapshot_to_local_v5

    graph_dir = tmp_path / "graph"
    graph_dir.mkdir(parents=True, exist_ok=True)
    (graph_dir / "narrative_graph.v5.json").write_text("{not json", encoding="utf-8")

    assert _sync_snapshot_to_local_v5(tmp_path, _v5(4)) is True
    v5 = json.loads((graph_dir / "narrative_graph.v5.json").read_text(encoding="utf-8"))
    assert len(v5["scenes"]) == 4


def test_snapshot_sync_preserves_an_equal_score_local_edit(tmp_path: Path) -> None:
    """A field edit does not change graph_content_score. Ties must keep local."""
    from persistence.runtime import _sync_snapshot_to_local_v5

    edited = _v5(3)
    edited["scenes"][0]["title"] = "locally edited, not yet persisted"
    write_local_graph_files(tmp_path, edited)

    assert _sync_snapshot_to_local_v5(tmp_path, _v5(3)) is False

    v5 = json.loads((tmp_path / "graph" / "narrative_graph.v5.json").read_text(encoding="utf-8"))
    assert v5["scenes"][0]["title"] == "locally edited, not yet persisted"


# ─── public entry point ─────────────────────────────────────────────────────
# The wrapper's checksum short-circuit is exactly the state every already-broken
# volume is in: legacy narrative_graph.json already matches the snapshot, v5
# still scaffold. The v5 repair has to run BEFORE that early return or the
# rollout heals nothing.


def _drive_sync(monkeypatch, tmp_path: Path, payload: dict, **kwargs) -> bool:
    from persistence import runtime as rt

    monkeypatch.setattr(rt, "prefer_remote_graph_source", lambda: True)
    monkeypatch.setattr(
        rt, "fetch_graph_snapshot_sync", lambda _project_id: {"graph": payload}
    )
    rt._GRAPH_SYNC_CACHE.clear()
    return rt.sync_graph_snapshot_to_local(tmp_path, **kwargs)


def test_public_sync_heals_v5_even_when_legacy_checksum_matches(
    tmp_path: Path, monkeypatch
) -> None:
    snapshot = _v5(10)
    graph_dir = tmp_path / "graph"
    graph_dir.mkdir(parents=True, exist_ok=True)
    # Legacy already carries the snapshot byte-for-byte. The wrapper derives
    # its checksum as sha256 of exactly this serialization when the row has no
    # graph_checksum column, so writing `raw` is what puts us in the
    # short-circuit state -- the precondition this regression test needs.
    raw = json.dumps(snapshot, indent=2) + "\n"
    legacy = graph_dir / "narrative_graph.json"
    legacy.write_text(raw, encoding="utf-8")
    # ...while v5 is still the zero-scene scaffold.
    (graph_dir / "narrative_graph.v5.json").write_text(
        json.dumps(_v5(0)), encoding="utf-8"
    )

    assert _drive_sync(monkeypatch, tmp_path, snapshot) is True

    v5 = json.loads((graph_dir / "narrative_graph.v5.json").read_text(encoding="utf-8"))
    assert len(v5["scenes"]) == 10
    # Legacy untouched proves the checksum short-circuit really was taken --
    # otherwise this test would pass through the ordinary write path and would
    # not pin the defect it exists for.
    assert legacy.read_text(encoding="utf-8") == raw


def test_public_sync_reports_no_change_when_both_paths_are_current(
    tmp_path: Path, monkeypatch
) -> None:
    snapshot = _v5(10)
    write_local_graph_files(tmp_path, snapshot)
    (tmp_path / "graph" / "narrative_graph.json").write_text(
        json.dumps(snapshot, indent=2) + "\n", encoding="utf-8"
    )

    assert _drive_sync(monkeypatch, tmp_path, snapshot) is False
