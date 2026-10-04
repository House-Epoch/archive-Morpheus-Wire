"""Compiler stages cannot mutate accepted asset or graph projections."""
import asyncio
import os
from pathlib import Path

import pytest

from persistence import SupabasePersistence, SupabaseSettings
from persistence.assets import core
from core.windows_path import path_for_io


OWNER = "00000000-0000-0000-0000-000000000001"
ASSET = "00000000-0000-0000-0000-000000000002"


def client():
    return SupabasePersistence(SupabaseSettings(
        url="http://localhost", service_role_key="isolated-test",
        asset_bucket="assets", export_bucket="exports", signed_url_ttl_seconds=60,
    ))


def spec(**overrides):
    return dict(ownerUserId=OWNER, assetId=ASSET, assetKind="creative_output",
                bucket="assets", contentType="application/json", **overrides)


async def forbidden(*_args, **_kwargs):
    raise AssertionError("accepted publication side effect attempted")


def forbid_publication(persistence):
    for name in ("ensure_project", "get_asset_by_rel_path", "upsert_rows",
                 "upsert_graph_snapshot", "_upload_storage_object",
                 "_publish_reference_asset_event"):
        setattr(persistence, name, forbidden)


def test_stage_only_uses_create_only_bytes_and_proof_before_any_index_io(tmp_path):
    project = tmp_path / "project_1"
    local = project / "graph" / "narrative_graph.v5.json"
    local.parent.mkdir(parents=True)
    content = b'{"review":"new compiler bytes"}'
    local.write_bytes(content)
    persistence = client()
    forbid_publication(persistence)
    calls = []

    async def request(method, path, **kwargs):
        calls.append((method, path, kwargs))

    async def download(bucket, path):
        assert bucket == "assets" and "/.objects/compiler/" in path
        return content

    persistence._request = request
    persistence.download_storage_object = download
    staged = asyncio.run(persistence.ensure_asset_synced(
        project, "graph/narrative_graph.v5.json", stage_only=spec(),
        metadata={"compiler": "fixture"},
    ))
    assert staged["assetId"] == ASSET
    assert staged["logicalPath"] == "graph/narrative_graph.v5.json"
    assert staged["metadata"] == {"compiler": "fixture"}
    assert staged["byteSize"] == len(content)
    assert len(calls) == 2
    method, path, kwargs = calls[0]
    assert method == "POST" and path.startswith("/storage/v1/object/assets/")
    assert "/.objects/compiler/" in path
    assert kwargs["headers"]["x-upsert"] == "false"
    assert kwargs["content"] == content
    assert calls[1][1] == "/rest/v1/rpc/morpheuswire_record_verified_staged_asset"
    assert calls[1][2]["json"]["p_owner_user_id"] == OWNER
    assert local.read_bytes() == content


@pytest.mark.parametrize("rel", ["source_files/input.txt", "../escape.json",
                                   "graph/../escape.json", "graph\\review.json",
                                   "ms/receipt", "/graph/review.json", "./graph/review.json"])
def test_stage_only_rejects_invalid_paths_before_any_io(tmp_path, rel):
    persistence = client()
    forbid_publication(persistence)
    persistence._request = forbidden
    with pytest.raises(ValueError, match="compiler_publication_path_invalid"):
        asyncio.run(persistence.ensure_asset_synced(tmp_path / "absent", rel,
                                                   stage_only=spec()))


@pytest.mark.parametrize("field,value", [("ownerUserId", ""), ("assetId", "bad"),
                                        ("bucket", "unexpected"), ("assetKind", ""),
                                        ("contentType", "")])
def test_stage_only_requires_explicit_identity_before_any_io(tmp_path, field, value):
    persistence = client()
    forbid_publication(persistence)
    persistence._request = forbidden
    identity = spec()
    identity[field] = value
    with pytest.raises(ValueError, match="compiler_publication_identity_invalid"):
        asyncio.run(persistence.ensure_asset_synced(tmp_path / "absent", "review.json",
                                                   stage_only=identity))


def test_stage_only_rejects_local_file_outside_project(tmp_path):
    project = tmp_path / "project_1"
    project.mkdir()
    external = tmp_path / "external.json"
    external.write_bytes(b"{}")
    persistence = client()
    forbid_publication(persistence)
    persistence._request = forbidden
    with pytest.raises(ValueError, match="compiler_publication_path_invalid"):
        asyncio.run(persistence.ensure_asset_synced(project, "review.json",
                                                   local_path=external, stage_only=spec()))


def test_failed_stage_readback_never_records_proof_or_publishes(tmp_path):
    project = tmp_path / "project_1"
    project.mkdir()
    (project / "review.json").write_bytes(b'{"new":true}')
    persistence = client()
    forbid_publication(persistence)
    calls = []

    async def request(method, path, **kwargs):
        calls.append(path)

    async def download(*_args):
        return b'{"old":true}'

    persistence._request = request
    persistence.download_storage_object = download
    with pytest.raises(ValueError, match="staged_bytes_mismatch"):
        asyncio.run(persistence.ensure_asset_synced(project, "review.json", stage_only=spec()))
    assert len(calls) == 1 and calls[0].startswith("/storage/v1/object/")


@pytest.mark.skipif(os.name != "nt", reason="real Windows extended-length filesystem test")
def test_stage_only_reads_real_windows_path_beyond_260_characters(tmp_path):
    project = tmp_path / ("deep" * 30) / ("nested" * 20) / "project_long"
    rel = "story_atom/fixture/graph/project_graph.json"
    local = path_for_io(project / rel, force=True)
    local.parent.mkdir(parents=True)
    content = b'{"deep":"compiler output"}'
    local.write_bytes(content)
    assert len(str(project)) > 260
    persistence = client()
    forbid_publication(persistence)
    calls = []

    async def request(method, path, **kwargs):
        calls.append((path, kwargs))

    async def download(*_args):
        return content

    persistence._request = request
    persistence.download_storage_object = download
    result = asyncio.run(persistence.ensure_asset_synced(
        project, rel, local_path=project / rel, stage_only=spec(),
    ))
    assert result["assetId"] == ASSET and result["byteSize"] == len(content)
    assert calls[0][1]["content"] == content
    assert len(calls) == 2


def test_protected_tree_pass_skips_graph_aliases_and_all_project_side_effects(tmp_path):
    project = tmp_path / "project_1"
    for rel in ("graph/narrative_graph.v5.json", "graph/narrative_graph.json",
                "creative_output/review.json", "project_manifest.json"):
        path = project / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"{}")
    persistence = client()
    forbid_publication(persistence)
    calls = []

    async def sync(path, rel, *, local_path, _skip_ensure_project):
        assert _skip_ensure_project
        calls.append(rel)
        return {"logical_path": rel}

    persistence.ensure_asset_synced = sync
    stats = asyncio.run(persistence.sync_project_tree(
        project, checkpoint_stage_map={"creative_output/review.json": spec()},
        concurrency=1, unlink_uploaded=True,
    ))
    assert calls == ["project_manifest.json"]
    assert stats["synced"] == 1 and stats["skipped"] == 3
    assert (project / "creative_output/review.json").is_file()
    assert (project / "graph/narrative_graph.v5.json").is_file()


@pytest.mark.parametrize("stage_map", [{}, {"source_files/input.txt": spec()},
                                      {"review.json": {}}])
def test_invalid_protected_tree_map_fails_before_project_side_effects(tmp_path, stage_map):
    persistence = client()
    forbid_publication(persistence)
    with pytest.raises(ValueError, match="compiler_publication_"):
        asyncio.run(persistence.sync_project_tree(tmp_path, checkpoint_stage_map=stage_map))


def test_protected_production_state_skips_implicit_media_pointer_stamp(tmp_path, monkeypatch):
    project = tmp_path / "project_1"
    for rel in ("graph/production_state.json", "media/frame.png"):
        path = project / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"{}")
    persistence = client()
    forbid_publication(persistence)
    calls = []

    async def sync(path, rel, *, local_path, _skip_ensure_project):
        calls.append(rel)
        return {"logical_path": rel}

    def denied_stamp(*_args):
        raise AssertionError("protected local production state changed")

    persistence.ensure_asset_synced = sync
    monkeypatch.setattr(core, "_local_story_atom_ready", lambda _project: True)
    monkeypatch.setattr(core, "guess_asset_kind", lambda _rel: "frame_image")
    monkeypatch.setattr(core, "_stamp_local_production_storage_pointer", denied_stamp)
    asyncio.run(persistence.sync_project_tree(
        project, checkpoint_stage_map={"graph/production_state.json": spec()}, concurrency=1,
    ))
    assert calls == ["media/frame.png"]
