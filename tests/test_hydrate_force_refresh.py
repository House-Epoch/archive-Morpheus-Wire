"""`force_refresh=True` must actually re-download.

The flag's contract is stated on `hydrate_project_tree` itself: "re-downloads
scaffold files even when they already exist on disk ... so every
`/api/projects/{id}/workspace` call reflects the worker's most recent manifest /
graph writes". The implementation never reached that branch. It read:

    if updated_at_raw:
        ...mtime comparison, may `continue`...
    elif not force_refresh:
        continue

so `force_refresh` only overrode the *no-timestamp* case. Every asset row
carries `updated_at`, so the flag was inert.

Falling through to the mtime comparison is sound for hydration alone -- the
fetch stamps the local mtime to the row's `updated_at`, so a newer remote row
still wins. It stops being sound the moment anything LOCAL writes the file.
`web/sidecar_asset_overlay.overlay_asset_index_onto_local_graph` rewrites the
graph in place on every scaffold refresh, bumping mtime to wall-clock now; from
then on `local_mtime >= remote_ts` is permanently true and the pod is pinned to
its own copy forever, while `ensure_asset_synced` pushes that copy back over
whatever the worker uploaded.

Live on `Interknotted Issue 1` 2026-08-07: the worker authored 88 panels across
30 pages and Storage's `graph/narrative_graph.json` mirror carries them, while
the canonical `graph/narrative_graph.v5.json` object stayed frozen at the
pre-stage-4 revision (0 frames, 0 panelled pages). Every gate reads the
canonical file, so the comic could not advance past `generating_frames` however
often phase 5 re-ran.
"""
from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

import pytest

from persistence.runtime import SupabasePersistence


REMOTE_ISO = "2026-08-07T21:33:31+00:00"
# Derived, not hardcoded: the production code parses the same string, and a
# constant that drifted from it would silently defeat the comparison under test.
REMOTE_EPOCH = datetime.fromisoformat(REMOTE_ISO).timestamp()


def _client(monkeypatch: pytest.MonkeyPatch, downloads: list[str]) -> SupabasePersistence:
    import asyncio

    client = SupabasePersistence.__new__(SupabasePersistence)
    client._hydrate_locks = {}
    client._hydrate_registry_lock = asyncio.Lock()

    async def _list(_project_id, asset_kinds=None):
        return [
            {
                "logical_path": "graph/narrative_graph.v5.json",
                "storage_bucket": "project-assets",
                "storage_object_path": "p/graph/narrative_graph.v5.json",
                "updated_at": REMOTE_ISO,
            }
        ]

    async def _download(_bucket, object_path):
        downloads.append(object_path)
        return b'{"schema_version": 5, "frames": [1, 2, 3]}'

    client.list_project_assets = _list  # type: ignore[method-assign]
    client.download_storage_object = _download  # type: ignore[method-assign]
    return client


def _seed_local(root: Path, *, mtime: float) -> Path:
    target = root / "proj" / "graph" / "narrative_graph.v5.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text('{"schema_version": 5, "frames": []}', encoding="utf-8")
    os.utime(target, (mtime, mtime))
    return target


@pytest.mark.asyncio
async def test_force_refresh_redownloads_a_locally_rewritten_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The live shape: a local writer bumped mtime past the remote row."""
    downloads: list[str] = []
    client = _client(monkeypatch, downloads)
    # The overlay rewrote it "now" -- far newer than the worker's upload.
    target = _seed_local(tmp_path, mtime=REMOTE_EPOCH + 86_400)

    await client.hydrate_project_tree("proj", tmp_path, scaffold_only=True, force_refresh=True)

    assert downloads == ["p/graph/narrative_graph.v5.json"]
    assert "1, 2, 3" in target.read_text(encoding="utf-8")


@pytest.mark.asyncio
async def test_without_force_refresh_a_current_local_copy_is_still_skipped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The efficiency guard stays for callers that did not ask to force.

    Hydration stamps mtime to the row's `updated_at`, so an unmodified local
    copy compares equal and is correctly skipped.
    """
    downloads: list[str] = []
    client = _client(monkeypatch, downloads)
    _seed_local(tmp_path, mtime=REMOTE_EPOCH)

    await client.hydrate_project_tree("proj", tmp_path, scaffold_only=True)

    assert downloads == []


@pytest.mark.asyncio
async def test_without_force_refresh_a_newer_remote_row_still_wins(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    downloads: list[str] = []
    client = _client(monkeypatch, downloads)
    _seed_local(tmp_path, mtime=REMOTE_EPOCH - 3600)

    await client.hydrate_project_tree("proj", tmp_path, scaffold_only=True)

    assert downloads == ["p/graph/narrative_graph.v5.json"]


@pytest.mark.asyncio
async def test_a_row_without_a_timestamp_is_skipped_unless_forced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The blind exists-skip, and the one case force_refresh already covered."""
    downloads: list[str] = []
    client = _client(monkeypatch, downloads)

    async def _list_no_ts(_project_id, asset_kinds=None):
        return [
            {
                "logical_path": "graph/narrative_graph.v5.json",
                "storage_bucket": "project-assets",
                "storage_object_path": "p/graph/narrative_graph.v5.json",
                "updated_at": "",
            }
        ]

    client.list_project_assets = _list_no_ts  # type: ignore[method-assign]
    _seed_local(tmp_path, mtime=REMOTE_EPOCH)

    await client.hydrate_project_tree("proj", tmp_path, scaffold_only=True)
    assert downloads == []

    await client.hydrate_project_tree("proj", tmp_path, scaffold_only=True, force_refresh=True)
    assert downloads == ["p/graph/narrative_graph.v5.json"]


def _sa_client(monkeypatch: pytest.MonkeyPatch, downloads: list[str]) -> SupabasePersistence:
    import asyncio

    client = SupabasePersistence.__new__(SupabasePersistence)
    client._hydrate_locks = {}
    client._hydrate_registry_lock = asyncio.Lock()

    async def _list(_project_id, asset_kinds=None):
        return [
            {
                "logical_path": "story_atom/sa/graph/project_graph.json",
                "storage_bucket": "project-assets",
                "storage_object_path": "p/story_atom/sa/graph/project_graph.json",
                "updated_at": REMOTE_ISO,
            }
        ]

    async def _download(_bucket, object_path):
        downloads.append(object_path)
        return b'{"nodes":[{"cid":"scene_0001"}]}'

    client.list_project_assets = _list  # type: ignore[method-assign]
    client.download_storage_object = _download  # type: ignore[method-assign]
    return client


@pytest.mark.asyncio
async def test_force_refresh_does_not_roll_back_a_newer_local_story_atom_graph(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A shared-tree sidecar poll must not restore the outline over wave 5."""
    downloads: list[str] = []
    client = _sa_client(monkeypatch, downloads)
    target = tmp_path / "proj" / "story_atom" / "sa" / "graph" / "project_graph.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        '{"nodes":[{"cid":"beat_0001","fields":{"summary":"A turn."}}]}',
        encoding="utf-8",
    )
    os.utime(target, (REMOTE_EPOCH + 86_400, REMOTE_EPOCH + 86_400))

    await client.hydrate_project_tree("proj", tmp_path, scaffold_only=True, force_refresh=True)

    assert downloads == []
    assert "beat_0001" in target.read_text(encoding="utf-8")


@pytest.mark.asyncio
async def test_force_refresh_still_takes_a_newer_remote_story_atom_graph(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    downloads: list[str] = []
    client = _sa_client(monkeypatch, downloads)
    target = tmp_path / "proj" / "story_atom" / "sa" / "graph" / "project_graph.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text('{"nodes":[{"cid":"scene_0001"}]}', encoding="utf-8")
    os.utime(target, (REMOTE_EPOCH - 3600, REMOTE_EPOCH - 3600))

    await client.hydrate_project_tree("proj", tmp_path, scaffold_only=True, force_refresh=True)

    assert downloads == ["p/story_atom/sa/graph/project_graph.json"]


@pytest.mark.asyncio
async def test_force_refresh_keeps_a_richer_local_story_atom_graph_after_download(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Even if Storage is fetched, an outline must not replace authored beats."""
    downloads: list[str] = []
    client = _sa_client(monkeypatch, downloads)
    target = tmp_path / "proj" / "story_atom" / "sa" / "graph" / "project_graph.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        '{"nodes":[{"cid":"beat_0001","fields":{"summary":"A turn."}}]}',
        encoding="utf-8",
    )
    os.utime(target, (REMOTE_EPOCH - 3600, REMOTE_EPOCH - 3600))

    await client.hydrate_project_tree("proj", tmp_path, scaffold_only=True, force_refresh=True)

    assert downloads == ["p/story_atom/sa/graph/project_graph.json"]
    assert "beat_0001" in target.read_text(encoding="utf-8")
