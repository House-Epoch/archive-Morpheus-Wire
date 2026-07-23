import asyncio
import os
import tempfile
from pathlib import Path

import pytest

from persistence.assets import (
    ASSET_SCAFFOLD_KINDS,
    MORPHEUSWIRE_PROJECT_ASSETS_TABLE,
    Assets,
    guess_asset_kind,
    should_persist_rel_path,
)
from persistence.assets.core import _positive_int_env, _write_bytes_atomic
from persistence import SupabasePersistence, SupabaseSettings


def _client() -> SupabasePersistence:
    return SupabasePersistence(
        SupabaseSettings(
            url="https://example.supabase.co",
            service_role_key="service-role",
            asset_bucket="assets",
            export_bucket="exports",
            signed_url_ttl_seconds=3600,
        )
    )


def test_asset_helpers_classify_and_filter_paths():
    assert guess_asset_kind("source_files/script.txt") == "source_file"
    assert guess_asset_kind("frames/composed/frame_001.png") == "frame_image"
    assert guess_asset_kind("video/export/final.mp4") == "video_export"
    assert should_persist_rel_path("graph/narrative_graph.json")
    assert not should_persist_rel_path("dispatch/manifest_queue/job.json")
    assert not should_persist_rel_path("creative_output/.gitkeep")
    assert not should_persist_rel_path("observability/workflow_ledger.sqlite3")
    assert not should_persist_rel_path("observability/workflow_ledger.sqlite3-wal")
    assert should_persist_rel_path("observability/workflow_report.json")
    assert not should_persist_rel_path("creative_output/p2cp/.cp.abc123.tmp")
    assert not should_persist_rel_path("graph/narrative_graph.json.partial")
    assert not should_persist_rel_path("frames/composed/frame_001.png.lock")
    assert "graph_artifact" in ASSET_SCAFFOLD_KINDS


def test_runtime_persistence_inherits_assets_domain():
    client = _client()
    captured = []

    async def fake_select(table, *, filters, columns="*"):
        captured.append((table, filters, columns))
        return [{"logical_path": "graph/narrative_graph.json"}]

    client.select_rows = fake_select

    rows = asyncio.run(client.list_project_assets("project_1", asset_kinds=["graph_artifact"]))

    table, filters, columns = captured[0]
    assert isinstance(client, Assets)
    assert rows == [{"logical_path": "graph/narrative_graph.json"}]
    assert table == MORPHEUSWIRE_PROJECT_ASSETS_TABLE
    assert columns == "*"
    assert filters["project_id"] == "eq.project_1"
    assert filters["asset_kind"] == "in.(graph_artifact)"


def test_positive_int_env_uses_first_valid_positive_value(monkeypatch):
    monkeypatch.setenv("PRIMARY_LIMIT", "0")
    monkeypatch.setenv("SECONDARY_LIMIT", "6")

    assert _positive_int_env("PRIMARY_LIMIT", "SECONDARY_LIMIT", default=4) == 6

    monkeypatch.setenv("SECONDARY_LIMIT", "invalid")

    assert _positive_int_env("PRIMARY_LIMIT", "SECONDARY_LIMIT", default=4) == 4


def test_atomic_hydrate_temp_name_does_not_repeat_long_target_name(
    tmp_path: Path,
    monkeypatch,
):
    desired_path_length = 248
    stem_length = max(
        24,
        min(220, desired_path_length - len(str(tmp_path)) - len(".json") - 1),
    )
    target = tmp_path / (("x" * stem_length) + ".json")
    observed: dict[str, str] = {}
    real_mkstemp = tempfile.mkstemp

    def capture_mkstemp(*, dir, prefix, suffix):
        fd, name = real_mkstemp(dir=dir, prefix=prefix, suffix=suffix)
        observed["name"] = name
        return fd, name

    monkeypatch.setattr("persistence.assets.core.tempfile.mkstemp", capture_mkstemp)

    _write_bytes_atomic(target, b"hydrated")

    assert target.read_bytes() == b"hydrated"
    assert Path(observed["name"]).name.startswith(".mw-")
    assert target.name not in Path(observed["name"]).name
    assert len(observed["name"]) < len(str(target))
    assert list(tmp_path.glob(".mw-*.tmp")) == []


@pytest.mark.skipif(os.name == "nt", reason="POSIX permission semantics")
def test_atomic_hydrate_preserves_existing_target_mode(tmp_path: Path) -> None:
    target = tmp_path / "asset.json"
    target.write_bytes(b"old")
    target.chmod(0o640)

    _write_bytes_atomic(target, b"new")

    assert target.read_bytes() == b"new"
    assert target.stat().st_mode & 0o777 == 0o640


@pytest.mark.skipif(os.name == "nt", reason="POSIX permission semantics")
def test_atomic_hydrate_new_target_remains_private_under_restrictive_umask(
    tmp_path: Path,
) -> None:
    target = tmp_path / "private-asset.json"
    previous_umask = os.umask(0o077)
    try:
        _write_bytes_atomic(target, b"private")
    finally:
        os.umask(previous_umask)

    assert target.read_bytes() == b"private"
    assert target.stat().st_mode & 0o077 == 0


def test_atomic_hydrate_replace_failure_preserves_original_and_cleans_temp(
    tmp_path: Path,
    monkeypatch,
) -> None:
    target = tmp_path / "asset.json"
    target.write_bytes(b"old")

    def fail_replace(_source, _target):
        raise OSError("replace failed")

    monkeypatch.setattr("persistence.assets.core.os.replace", fail_replace)

    with pytest.raises(OSError, match="replace failed"):
        _write_bytes_atomic(target, b"new")

    assert target.read_bytes() == b"old"
    assert list(tmp_path.glob(".mw-*.tmp")) == []


def test_sync_project_tree_ensures_project_once_for_all_assets(
    tmp_path: Path,
):
    project_dir = tmp_path / "project_1"
    project_dir.mkdir()
    (project_dir / "project_manifest.json").write_text("{}", encoding="utf-8")
    (project_dir / "onboarding_config.json").write_text("{}", encoding="utf-8")
    client = _client()
    ensure_calls: list[tuple[Path, bool]] = []
    asset_calls: list[tuple[str, bool]] = []

    async def fake_ensure_project(path, *, include_graph_snapshot=False):
        ensure_calls.append((path, include_graph_snapshot))
        return {"id": path.name}

    async def fake_ensure_asset_synced(
        path,
        rel,
        *,
        local_path=None,
        metadata=None,
        _skip_ensure_project=False,
    ):
        asset_calls.append((str(rel), _skip_ensure_project))
        return {"logical_path": str(rel), "asset_kind": "project_file"}

    client.ensure_project = fake_ensure_project
    client.ensure_asset_synced = fake_ensure_asset_synced

    result = asyncio.run(client.sync_project_tree(project_dir, concurrency=2))

    assert result["synced"] == 2
    assert ensure_calls == [(project_dir, True)]
    assert sorted(asset_calls) == [
        ("onboarding_config.json", True),
        ("project_manifest.json", True),
    ]
