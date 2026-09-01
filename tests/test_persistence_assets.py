import asyncio
import json
import os
import tempfile
import threading
from pathlib import Path

import pytest

from core.file_lock import advisory_path_lock
from core.windows_path import path_for_io
from pipeline.storyatom.graph_handle import open_story_atom_graph
from pipeline.storyatom.production_state import load_production_state, save_production_state
from persistence.assets import (
    ASSET_SCAFFOLD_KINDS,
    MORPHEUSWIRE_PROJECT_ASSETS_TABLE,
    Assets,
    guess_asset_kind,
    should_persist_rel_path,
)
from persistence.assets.core import (
    _is_ephemeral_story_atom_rel_path,
    _is_story_atom_graph_asset_path,
    _is_story_atom_store_asset_path,
    _merge_hydrated_production_state,
    _normalize_rel_path,
    _positive_int_env,
    _stamp_local_production_storage_pointer,
    _write_bytes_atomic,
    is_scaffold_hydrate_path,
)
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
    assert guess_asset_kind("comic/pages/page_0001.png") == "comic_page"
    assert guess_asset_kind("video/export/final.mp4") == "video_export"
    assert not should_persist_rel_path("video/export/final.mp4")
    assert should_persist_rel_path("graph/narrative_graph.json")
    assert not should_persist_rel_path("dispatch/manifest_queue/job.json")
    assert not should_persist_rel_path("creative_output/.gitkeep")
    assert not should_persist_rel_path("observability/workflow_ledger.sqlite3")
    assert not should_persist_rel_path("observability/workflow_ledger.sqlite3-wal")
    assert should_persist_rel_path("observability/workflow_report.json")
    assert not should_persist_rel_path("creative_output/p2cp/.cp.abc123.tmp")
    assert not should_persist_rel_path("graph/narrative_graph.json.partial")
    assert not should_persist_rel_path("frames/composed/frame_001.png.lock")
    assert not should_persist_rel_path(
        "story_atom/sw_123/.morpheuswire_execution_frontier.json"
    )
    assert not should_persist_rel_path(
        "story_atom/sw_123.orphaned-20260829/store.db"
    )
    assert not should_persist_rel_path(
        "story_atom/.sw_123.migrating-20260829/graph/project_graph.json"
    )
    assert should_persist_rel_path(
        "story_atom/sw_123/.morpheuswire_retry_checkpoint.json"
    )
    assert "graph_artifact" in ASSET_SCAFFOLD_KINDS


def test_story_atom_attempt_local_paths_are_not_durable() -> None:
    assert _is_ephemeral_story_atom_rel_path(
        "story_atom/sw_123/.morpheuswire_execution_frontier.json"
    )
    assert _is_ephemeral_story_atom_rel_path(
        "story_atom/sw_123.orphaned-20260829/store.db"
    )
    assert not _is_ephemeral_story_atom_rel_path(
        "story_atom/sw_123/.morpheuswire_retry_checkpoint.json"
    )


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


@pytest.mark.skipif(os.name != "nt", reason="Windows reader-lock behavior")
def test_atomic_hydrate_retries_transient_windows_reader_lock(
    tmp_path: Path,
    monkeypatch,
) -> None:
    target = tmp_path / "asset.json"
    target.write_bytes(b"old")
    real_replace = os.replace
    calls = 0

    def flaky_replace(source, destination):
        nonlocal calls
        calls += 1
        if calls < 3:
            raise PermissionError(5, "reader lock")
        return real_replace(source, destination)

    monkeypatch.setattr("persistence.assets.core.os.replace", flaky_replace)
    monkeypatch.setattr("persistence.assets.core.time.sleep", lambda _seconds: None)

    _write_bytes_atomic(target, b"new")

    assert calls == 3
    assert target.read_bytes() == b"new"


def test_production_state_hydrate_keeps_dialogue_gate_over_stale_complete(
    tmp_path: Path,
) -> None:
    target = tmp_path / "graph" / "production_state.json"
    target.parent.mkdir(parents=True)
    target.write_text(
        json.dumps(
            {
                "schema": "morpheus.production_state.v1",
                "artifacts": {
                    "video_frame_0002": {
                        "status": "complete",
                        "dialogue_status": "dialogue_incomplete",
                        "dialogue_verified": False,
                        "storage_object_path": "project/video/frame_0002.mp4",
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    remote = json.dumps(
        {
            "schema": "morpheus.production_state.v1",
            "artifacts": {
                "video_frame_0002": {
                    "status": "dialogue_incomplete",
                    "dialogue_status": "dialogue_incomplete",
                    "dialogue_verified": False,
                    "dialogue_detail": "no_transcript_progress",
                }
            },
        }
    ).encode("utf-8")

    merged = json.loads(_merge_hydrated_production_state(target, remote))
    row = merged["artifacts"]["video_frame_0002"]

    # The verdict survives hydration, as a warning on the delivered clip
    # (docs/Architecture/PIPELINE_RELIABILITY.md rule 2); a bare ``complete``
    # must not erase it, and a legacy review status must not revive a stop.
    assert row["status"] == "complete_with_dialogue_verification_warning"
    assert row["dialogue_status"] == "dialogue_incomplete"
    assert row["dialogue_detail"] == "no_transcript_progress"
    assert row["storage_object_path"] == "project/video/frame_0002.mp4"


def test_production_state_hydrate_prefers_a_newer_remote_same_cid_row(
    tmp_path: Path,
) -> None:
    target = tmp_path / "graph" / "production_state.json"
    target.parent.mkdir(parents=True)
    target.write_text(
        json.dumps({
            "schema": "morpheus.production_state/v1",
            "artifacts": {
                "export_film": {
                    "artifact_id": "video/export/stale.mp4",
                    "ordered_clip_ids": ["clip_1", "clip_3", "clip_2"],
                    "local_only": "preserved",
                    "updated_at": "2026-08-19T13:00:00+00:00",
                }
            },
        }),
        encoding="utf-8",
    )
    remote = json.dumps({
        "schema": "morpheus.production_state/v1",
        "artifacts": {
            "export_film": {
                "artifact_id": "video/export/correct.mp4",
                "ordered_clip_ids": ["clip_1", "clip_2", "clip_3"],
                "updated_at": "2026-08-19T14:00:00+00:00",
            }
        },
    }).encode("utf-8")

    row = json.loads(_merge_hydrated_production_state(target, remote))["artifacts"]["export_film"]

    assert row["artifact_id"] == "video/export/correct.mp4"
    assert row["ordered_clip_ids"] == ["clip_1", "clip_2", "clip_3"]
    assert row["local_only"] == "preserved"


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


def test_sync_project_tree_propagates_heartbeat_failure_and_cancels_uploads(
    tmp_path: Path,
) -> None:
    project_dir = tmp_path / "project_fenced_sync"
    project_dir.mkdir()
    (project_dir / "project_manifest.json").write_text("{}", encoding="utf-8")
    client = _client()
    upload_cancelled = asyncio.Event()

    class LeaseLost(RuntimeError):
        pass

    async def fake_ensure_project(_path, *, include_graph_snapshot=False):
        return {"id": project_dir.name}

    async def slow_sync(*_args, **_kwargs):
        try:
            await asyncio.sleep(5)
        except asyncio.CancelledError:
            upload_cancelled.set()
            raise

    async def lose_lease(_snapshot):
        raise LeaseLost("project fence expired")

    client.ensure_project = fake_ensure_project
    client.ensure_asset_synced = slow_sync

    with pytest.raises(LeaseLost, match="project fence expired"):
        asyncio.run(
            client.sync_project_tree(
                project_dir,
                heartbeat=lose_lease,
                heartbeat_interval_seconds=0.001,
            )
        )
    assert upload_cancelled.is_set()


def test_story_atom_tree_sync_can_publish_heads_without_style_authorities(
    tmp_path: Path,
) -> None:
    project_dir = tmp_path / "project_ordered_style_sync"
    story_graph = project_dir / "story_atom" / "sa" / "graph" / "project_graph.json"
    story_graph.parent.mkdir(parents=True)
    story_graph.write_text('{"nodes":[]}', encoding="utf-8")
    production = project_dir / "graph" / "production_state.json"
    production.parent.mkdir(parents=True)
    production.write_text('{"artifacts":{}}', encoding="utf-8")
    onboarding = project_dir / "source_files" / "onboarding_config.json"
    onboarding.parent.mkdir(parents=True)
    onboarding.write_text("{}", encoding="utf-8")
    head = project_dir / "frames" / "composed" / "frame_1.png"
    head.parent.mkdir(parents=True)
    head.write_bytes(b"head")
    client = _client()
    synced: list[str] = []

    async def forbidden_ensure_project(*_args, **_kwargs):
        raise AssertionError("ordered style sync must skip scaffold publication")

    async def fake_sync(_path, rel, **_kwargs):
        synced.append(str(rel))
        return {"logical_path": str(rel), "asset_kind": guess_asset_kind(rel)}

    async def fake_graph_snapshot(*_args, **_kwargs):
        return {"project_id": project_dir.name}

    client.ensure_project = forbidden_ensure_project
    client.ensure_asset_synced = fake_sync
    client.upsert_graph_snapshot = fake_graph_snapshot

    asyncio.run(
        client.sync_project_tree(
            project_dir,
            exclude_rel_paths={
                "graph/production_state.json",
                "source_files/onboarding_config.json",
            },
            _skip_ensure_project=True,
        )
    )

    assert "frames/composed/frame_1.png" in synced
    assert "graph/production_state.json" not in synced
    assert "source_files/onboarding_config.json" not in synced


def test_story_atom_tree_sync_skips_residual_narrative_graphs(tmp_path: Path) -> None:
    project_dir = tmp_path / "project_story_atom"
    story_graph = project_dir / "story_atom" / "sa" / "graph" / "project_graph.json"
    story_graph.parent.mkdir(parents=True)
    story_graph.write_text('{"nodes":[{"cid":"cast_ada"}]}', encoding="utf-8")
    (story_graph.parents[1] / "store.db").write_bytes(b"sqlite-checkpoint")
    graph_dir = project_dir / "graph"
    graph_dir.mkdir(parents=True)
    (graph_dir / "production_state.json").write_text('{"artifacts":{}}', encoding="utf-8")
    (graph_dir / "narrative_graph.v5.json").write_text('{"schema_version":5}', encoding="utf-8")
    (graph_dir / "narrative_graph.json").write_text('{}', encoding="utf-8")
    client = _client()
    synced: list[str] = []
    ensure_calls: list[bool] = []

    async def fake_ensure_project(_path, *, include_graph_snapshot=False):
        ensure_calls.append(include_graph_snapshot)
        return {"id": project_dir.name}

    async def fake_sync(_path, rel, **_kwargs):
        synced.append(str(rel))
        return {"logical_path": str(rel), "asset_kind": guess_asset_kind(rel)}

    client.ensure_project = fake_ensure_project
    client.ensure_asset_synced = fake_sync
    client.upsert_graph_snapshot = lambda *_args, **_kwargs: (_ for _ in ()).throw(
        AssertionError("narrative snapshot must be bypassed")
    )

    result = asyncio.run(client.sync_project_tree(project_dir, concurrency=2))

    assert ensure_calls == [False]
    assert "story_atom/sa/graph/project_graph.json" in synced
    assert "story_atom/sa/store.db" not in synced
    assert "graph/production_state.json" in synced
    assert "graph/narrative_graph.v5.json" not in synced
    assert "graph/narrative_graph.json" not in synced
    assert result["skipped"] >= 2


def test_terminal_story_atom_tree_sync_persists_closed_store_checkpoint(
    tmp_path: Path,
) -> None:
    project_dir = tmp_path / "project_story_atom_checkpoint"
    sandbox = project_dir / "story_atom" / "sa"
    graph = sandbox / "graph" / "project_graph.json"
    graph.parent.mkdir(parents=True)
    graph.write_text('{"nodes":[{"cid":"cast_ada"}]}', encoding="utf-8")
    (sandbox / "store.db").write_bytes(b"closed-sqlite-checkpoint")
    client = _client()
    synced: list[str] = []

    async def fake_ensure_project(_path, *, include_graph_snapshot=False):
        return {"id": project_dir.name}

    async def fake_sync(_path, rel, **_kwargs):
        synced.append(str(rel))
        return {"logical_path": str(rel), "asset_kind": guess_asset_kind(rel)}

    client.ensure_project = fake_ensure_project
    client.ensure_asset_synced = fake_sync

    asyncio.run(
        client.sync_project_tree(
            project_dir,
            include_story_atom_store=True,
            concurrency=2,
        )
    )

    assert "story_atom/sa/store.db" in synced


def test_story_atom_tree_sync_stamps_storage_before_unlink_and_resyncs_state(
    tmp_path: Path,
) -> None:
    project_dir = tmp_path / "project_story_atom_media"
    story_graph = project_dir / "story_atom" / "sa" / "graph" / "project_graph.json"
    story_graph.parent.mkdir(parents=True)
    story_graph.write_text(
        json.dumps(
            {
                "nodes": [
                    {"cid": "prop_key", "fields": {"name": "Key"}},
                ]
            }
        ),
        encoding="utf-8",
    )
    prop = project_dir / "props" / "grids" / "prop_key.png"
    prop.parent.mkdir(parents=True)
    prop.write_bytes(b"prop")
    state = {
        "artifacts": {
            "prop_key": {
                "kind": "prop",
                "status": "complete",
                "image_artifact_id": "props/grids/prop_key.png",
            }
        }
    }
    save_production_state(project_dir, state)
    client = _client()
    synced: list[str] = []

    async def fake_ensure_project(_path, *, include_graph_snapshot=False):
        return {"id": project_dir.name}

    async def fake_sync(_path, rel, **_kwargs):
        logical = str(rel)
        synced.append(logical)
        return {
            "logical_path": logical,
            "asset_kind": guess_asset_kind(logical),
            "storage_bucket": "assets",
            "storage_object_path": f"{project_dir.name}/{logical}",
        }

    client.ensure_project = fake_ensure_project
    client.ensure_asset_synced = fake_sync

    asyncio.run(
        client.sync_project_tree(
            project_dir,
            concurrency=2,
            unlink_uploaded=True,
        )
    )

    production = load_production_state(project_dir)
    record = production["artifacts"]["prop_key"]
    assert record["storage_bucket"] == "assets"
    assert record["storage_object_path"] == (
        f"{project_dir.name}/props/grids/prop_key.png"
    )
    assert not prop.exists()
    assert synced.count("graph/production_state.json") == 2
    assert open_story_atom_graph(project_dir).gate_facts()["references_complete"] is True


def test_production_storage_stamp_waits_for_shared_lock_and_preserves_newer_rows(
    tmp_path: Path,
) -> None:
    project_dir = tmp_path / "project_locked_state"
    state_path = project_dir / "graph" / "production_state.json"
    save_production_state(
        project_dir,
        {
            "artifacts": {
                "prop_key": {
                    "image_artifact_id": "props/grids/prop_key.png",
                    "status": "complete",
                }
            }
        },
    )
    started = threading.Event()
    completed = threading.Event()

    def stamp_pointer() -> None:
        started.set()
        _stamp_local_production_storage_pointer(
            project_dir,
            "props/grids/prop_key.png",
            {
                "storage_bucket": "assets",
                "storage_object_path": "project/props/grids/prop_key.png",
            },
        )
        completed.set()

    with advisory_path_lock(state_path):
        thread = threading.Thread(target=stamp_pointer)
        thread.start()
        assert started.wait(1)
        assert not completed.wait(0.1)
        newer = json.loads(state_path.read_text(encoding="utf-8"))
        newer["artifacts"]["loc_hall"] = {
            "image_artifact_id": "locations/primary/loc_hall.png"
        }
        _write_bytes_atomic(
            state_path,
            (json.dumps(newer, indent=2) + "\n").encode("utf-8"),
        )

    thread.join(timeout=2)
    assert completed.is_set()
    final = json.loads(state_path.read_text(encoding="utf-8"))
    assert "loc_hall" in final["artifacts"]
    assert final["artifacts"]["prop_key"]["storage_object_path"] == (
        "project/props/grids/prop_key.png"
    )


@pytest.mark.skipif(os.name != "nt", reason="exercises the Win32 MAX_PATH boundary")
def test_advisory_lock_supports_a_long_project_state_path(tmp_path: Path) -> None:
    """The lock filename must not make a new deep project scaffold fail."""
    project_dir = tmp_path / ("segment_" * 12) / ("project_" * 12)
    state_path = project_dir / "graph" / "production_state.json"
    lock_path = state_path.with_name(f".{state_path.name}.lock")
    assert len(str(lock_path)) >= 260

    path_for_io(state_path.parent).mkdir(parents=True, exist_ok=True)
    with advisory_path_lock(state_path):
        assert os.path.isfile(os.fspath(path_for_io(lock_path)))


def test_story_atom_asset_path_detection_is_scoped_to_authored_package() -> None:
    assert _is_story_atom_graph_asset_path("story_atom/sa/graph/project_graph.json")
    assert _is_story_atom_graph_asset_path("story_atom/sa/graph/project_graph.comic.json")
    assert not _is_story_atom_graph_asset_path("graph/narrative_graph.v5.json")
    assert not _is_story_atom_graph_asset_path("story_atom/sa/agents/cast.json")
    assert _is_story_atom_store_asset_path("story_atom/sa/store.db")
    assert not _is_story_atom_store_asset_path("story_atom/sa/store.db-wal")
    assert not _is_story_atom_store_asset_path("store.db")
    assert is_scaffold_hydrate_path("story_atom/sa/store.db") is False
    assert is_scaffold_hydrate_path("story_atom/sa/graph/project_graph.json") is True


def test_normalizing_a_rel_path_keeps_hidden_dirs_and_cannot_escape_the_project() -> None:
    """A leading dot is part of the name, not noise to be trimmed.

    Producers write hidden scratch (`.pipeline/staging/`, `.morpheus-staging/`).
    Erasing the dot stored those under a sibling name the producer never reads
    and made the exclusions written for them unreachable.
    """
    assert _normalize_rel_path(".morpheus-staging/a/b.png") == ".morpheus-staging/a/b.png"
    assert _normalize_rel_path(".pipeline/staging/tmp.json") == ".pipeline/staging/tmp.json"
    assert _normalize_rel_path(".hidden.json") == ".hidden.json"
    # A `./` or `/` prefix is still noise, and interior dot-dirs never regressed.
    assert _normalize_rel_path("./graph/x.json") == "graph/x.json"
    assert _normalize_rel_path("/graph/x.json") == "graph/x.json"
    assert _normalize_rel_path("graph/x.json") == "graph/x.json"
    assert _normalize_rel_path("source_files/.normalized/lyra.txt") == (
        "source_files/.normalized/lyra.txt"
    )
    # Stored logical paths get joined back onto a project dir, so `..` must not
    # climb out of it — including from the middle, which the old form ignored.
    assert _normalize_rel_path("../../etc/passwd") == "etc/passwd"
    assert _normalize_rel_path("a/../b") == "b"
    assert _normalize_rel_path("a/c/../b") == "a/b"
    assert _normalize_rel_path("..") == ""


def test_producer_staging_scratch_is_never_uploaded() -> None:
    assert should_persist_rel_path(".morpheus-staging/reference-grids/a/x.png") is False
    assert should_persist_rel_path(".pipeline/staging/tmp.json") is False
    # Rows written before the dot was preserved carry the undotted spelling.
    assert should_persist_rel_path("morpheus-staging/reference-grids/a/x.png") is False
    assert should_persist_rel_path("graph/production_state.json") is True


def test_staged_reference_grids_stay_off_the_web_read_path() -> None:
    """Producer scratch must not ride the scaffold set onto a read replica.

    These paths carry no asset-kind prefix, so they land in ``project_file``
    and would otherwise be re-fetched on every force-refreshed workspace open
    — measured at 104 PNGs of the 183 downloads for one short film. Both
    spellings count: ``_normalize_rel_path`` strips the producer's leading dot.
    """
    assert is_scaffold_hydrate_path(".morpheus-staging/reference-grids/a/x.png") is False
    assert is_scaffold_hydrate_path("morpheus-staging/reference-grids/a/x.png") is False
    assert is_scaffold_hydrate_path("morpheus-staging/reference-grids/a/b.grid.json") is False
    # A real project file that merely starts with the same word still hydrates.
    assert is_scaffold_hydrate_path("morpheus-staging-notes/summary.json") is True
    assert is_scaffold_hydrate_path("source_files/onboarding_config.json") is True


def test_targeted_media_hydrate_downloads_reference_assets(tmp_path: Path) -> None:
    client = _client()
    rows = [
        {
            "logical_path": "cast/variants/cast_ada_state_ready.png",
            "storage_bucket": "assets",
            "storage_object_path": "project/cast/variants/cast_ada_state_ready.png",
            "updated_at": "2026-08-14T00:00:00+00:00",
        }
    ]
    downloads: list[str] = []

    async def fake_list(_project_id, *, asset_kinds=None):
        assert asset_kinds == ["cast_asset", "location_asset", "prop_asset"]
        return rows

    async def fake_download(_bucket, object_path):
        downloads.append(object_path)
        return b"cast-reference"

    async def noop(*_args, **_kwargs):
        return False

    client.list_project_assets = fake_list
    client.download_storage_object = fake_download
    client._rehydrate_asset_by_logical_path = noop
    client._restore_onboarding_selection = noop

    project = asyncio.run(
        client.hydrate_project_tree(
            "comic",
            tmp_path,
            asset_kinds=["cast_asset", "location_asset", "prop_asset"],
        )
    )

    assert downloads == ["project/cast/variants/cast_ada_state_ready.png"]
    assert (project / "cast/variants/cast_ada_state_ready.png").read_bytes() == b"cast-reference"


def test_explicit_scaffold_hydrate_still_skips_story_atom_scratch(tmp_path: Path) -> None:
    client = _client()
    rows = [
        {
            "logical_path": "story_atom/sa/agents/wave_5/output.json",
            "storage_bucket": "assets",
            "storage_object_path": "project/story_atom/sa/agents/wave_5/output.json",
        },
        {
            "logical_path": "story_atom/sa/graph/project_graph.json",
            "storage_bucket": "assets",
            "storage_object_path": "project/story_atom/sa/graph/project_graph.json",
        },
    ]
    downloads: list[str] = []

    async def fake_list(_project_id, *, asset_kinds=None):
        assert asset_kinds == ["project_file", "graph_artifact"]
        return rows

    async def fake_download(_bucket, object_path):
        downloads.append(object_path)
        return b'{}'

    async def noop(*_args, **_kwargs):
        return False

    client.list_project_assets = fake_list
    client.download_storage_object = fake_download
    client._rehydrate_asset_by_logical_path = noop
    client._restore_onboarding_selection = noop

    project = asyncio.run(
        client.hydrate_project_tree(
            "comic",
            tmp_path,
            asset_kinds=["project_file", "graph_artifact"],
        )
    )

    assert downloads == ["project/story_atom/sa/graph/project_graph.json"]
    assert not (project / "story_atom/sa/agents/wave_5/output.json").exists()


def test_force_refresh_preserves_newer_local_story_atom_generation_handoff(
    tmp_path: Path,
) -> None:
    client = _client()
    rel = "story_atom/sa/graph/generation_packages.short-film.json"
    rows = [{
        "logical_path": rel,
        "storage_bucket": "assets",
        "storage_object_path": f"project/{rel}",
        "updated_at": "2026-08-30T08:00:00+00:00",
    }]
    downloads: list[str] = []

    async def fake_list(_project_id, *, asset_kinds=None):
        return rows

    async def fake_download(_bucket, object_path):
        downloads.append(object_path)
        return b'{"packages": []}'

    async def noop(*_args, **_kwargs):
        return False

    client.list_project_assets = fake_list
    client.download_storage_object = fake_download
    client._rehydrate_asset_by_logical_path = noop
    client._restore_onboarding_selection = noop
    local = tmp_path / "project" / rel
    local.parent.mkdir(parents=True)
    local.write_bytes(b'{"packages": [{"clip_id": "local-new"}]}')
    local.touch()

    asyncio.run(
        client.hydrate_project_tree(
            "project",
            tmp_path,
            asset_kinds=["project_file", "graph_artifact"],
            force_refresh=True,
        )
    )

    assert downloads == []
    assert b"local-new" in local.read_bytes()


def _max_path_spend_auth(tmp_path: Path) -> tuple[Path, str]:
    """Build the owner/project/hash layout that lands on Windows MAX_PATH."""
    owner = "9835f239-5a5d-4797-a1b2-b3f8915e6e44"
    project = "cast_cascade_0813_1786661718335_01kzyncj9zt5zfevsa4c9byk9f"
    rel = "reports/media_spend_authorizations/" + "references_" + ("ab" * 32) + ".json"
    project_dir = tmp_path / owner / project
    target = project_dir / rel
    _write_bytes_atomic(target, b'{"status":"authorized"}\n')
    return project_dir, rel


def test_path_exists_sees_windows_max_path_spend_auth(tmp_path: Path) -> None:
    from persistence.assets.core import _path_exists, _path_is_file, _read_bytes

    project_dir, rel = _max_path_spend_auth(tmp_path)
    target = project_dir / rel
    if os.name == "nt" and len(str(target)) >= 260:
        assert target.exists() is False
    assert _path_exists(target) is True
    assert _path_is_file(target) is True
    assert _read_bytes(target).startswith(b"{")


def test_sync_project_asset_publishes_windows_max_path_spend_auth(tmp_path: Path) -> None:
    from web.sidecar_upload_helpers import AssetPersistenceDependencies, sync_project_asset_if_needed

    project_dir, rel = _max_path_spend_auth(tmp_path)

    class _Assets:
        async def ensure_asset_synced(self, *_args, **_kwargs):
            return {"ok": True, "logical_path": rel}

    deps = AssetPersistenceDependencies(
        get_assets_persistence=lambda _http: _Assets(),
        http_client=None,
        should_persist_rel_path=lambda _rel: True,
        log_exception=lambda *_args, **_kwargs: None,
    )
    result = asyncio.run(sync_project_asset_if_needed(project_dir, rel, deps=deps))
    assert result == {"ok": True, "logical_path": rel}


def test_story_atom_hydrate_does_not_recreate_narrative_v5(tmp_path: Path) -> None:
    client = _client()
    rows = [
        {
            "logical_path": "story_atom/sa/graph/project_graph.json",
            "storage_bucket": "assets",
            "storage_object_path": "story",
        },
        {
            "logical_path": "graph/narrative_graph.v5.json",
            "storage_bucket": "assets",
            "storage_object_path": "legacy-v5",
        },
        {
            "logical_path": "project_manifest.json",
            "storage_bucket": "assets",
            "storage_object_path": "manifest",
        },
        {
            "logical_path": "source_files/onboarding_config.json",
            "storage_bucket": "assets",
            "storage_object_path": "config",
        },
    ]
    bodies = {
        "story": b'{"nodes":[{"cid":"cast_ada","fields":{"name":"Ada"}}]}',
        "legacy-v5": b'{"schema_version":5,"cast":[]}',
        "manifest": b'{"projectName":"Native"}',
        "config": b'{"projectScope":"film","projectScopes":["film"]}',
    }

    async def fake_list(_project_id, *, asset_kinds=None):
        return rows

    async def fake_download(_bucket, object_path):
        return bodies[object_path]

    async def fake_restore(*_args, **_kwargs):
        return False

    client.list_project_assets = fake_list
    client.download_storage_object = fake_download
    client._restore_onboarding_selection = fake_restore

    project = asyncio.run(client.hydrate_project_tree("native", tmp_path))

    assert (project / "story_atom" / "sa" / "graph" / "project_graph.json").is_file()
    assert not (project / "graph" / "narrative_graph.v5.json").exists()
