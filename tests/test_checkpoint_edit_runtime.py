from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from core.windows_path import path_for_io, path_write_bytes_atomic
from core.cloud_errors import SupabaseRequestError
from web.checkpoint_edit_runtime import (CheckpointEditRuntime, RegisteredEditPolicies,
    checkpoint_actor_middleware, explicit_sidecar_actor, reviewed_dispatch_intent)


@pytest.fixture(autouse=True)
def no_real_configuration(monkeypatch):
    monkeypatch.setenv("MORPHEUSWIRE_DOTENV_LOADED", "1")
    monkeypatch.setattr("pipeline.production.runs.production_director_enabled", lambda: False)


class Store:
    def __init__(self):
        self.owner = str(uuid4())
        self.project = dict(id="p", owner_user_id=self.owner, approval_revision=4,
            skeleton_approved_at=None, pre_assets_approved_at=None, references_approved_at=None,
            script_approved_at=None, timeline_approved_at=None, video_approved_at=None)
        self.settings = SimpleNamespace(asset_bucket="assets", export_bucket="exports")
        self.policies = [dict(path_pattern=r"^graph/production_state[.]json$", asset_kind="project_file", storage_bucket="assets", gate="timeline"),
            dict(path_pattern=r"^logs/ui_timeline_overrides[.]json$", asset_kind="project_file", storage_bucket="assets", gate="timeline")]
        self.rows = []
        self.objects = {}
        self.downloads = []
        self.snapshots = 0
        self.download_hook = None
    def add(self, path, data, kind="project_file"):
        object_path = "p/.objects/" + hashlib.sha256(data).hexdigest()
        self.objects[object_path] = data
        self.rows = [r for r in self.rows if r["logical_path"] != path]
        self.rows.append(dict(id=str(uuid4()), logical_path=path, asset_kind=kind, storage_bucket="assets",
            storage_object_path=object_path, checksum_sha256=hashlib.sha256(data).hexdigest(), byte_size=len(data), metadata={}))
    async def select_rows(self, table, **_kwargs):
        if table == "user_projects":
            return [copy.deepcopy(self.project)]
        if table == "morpheuswire_human_edit_policy":
            return copy.deepcopy(self.policies)
        if table == "morpheuswire_checkpoint_commands":
            return []
        raise AssertionError(table)
    async def list_project_assets(self, _pid):
        return copy.deepcopy(self.rows)
    def _headers(self, value):
        return value
    async def _request(self, _method, path, **kwargs):
        if path.endswith("morpheuswire_human_edit_snapshot"):
            assert kwargs["json"]["p_owner_user_id"] == self.owner
            self.snapshots += 1
            result = dict(approvalRevision=self.project["approval_revision"], publications=[],
                sourceAssets=[], sourceContext={}, nativeRun=None)
        elif path.endswith("morpheuswire_checkpoint_review"):
            assert kwargs["json"]["p_actor_user_id"] == self.owner
            result = dict(approvalRevision=self.project["approval_revision"], approvals={}, gates={}, admissions={})
        else:
            raise AssertionError("Unexpected mutation/provider request: " + path)
        return SimpleNamespace(json=lambda: copy.deepcopy(result))
    async def download_storage_object(self, bucket, path):
        self.downloads.append((bucket, path))
        data = self.objects[path]
        if self.download_hook:
            hook, self.download_hook = self.download_hook, None
            hook()
        return data


def projection(_pid, root):
    production = root / "graph/production_state.json"
    state = json.loads(path_for_io(production).read_text()) if path_for_io(production).is_file() else {}
    return {"timelineFrames": [{"id": "f", "imageUrl": state.get("pointer")}],
        "workflow": {}, "localOverridesPresent": path_for_io(root / "logs/ui_timeline_overrides.json").exists()}


def pair(runtime, store, root):
    return asyncio.run(runtime.paired_workspace(project_id="p", actor_user_id=store.owner, project_dir=root))


def test_pair_replaces_stale_production_bytes_and_removes_absent_registered_replica_file(tmp_path):
    root = tmp_path / "p"
    path_write_bytes_atomic(root / "graph/production_state.json", b'{"pointer":"stale","updated_at":"future"}')
    path_write_bytes_atomic(root / "logs/ui_timeline_overrides.json", b'{"hiddenFrameIds":["f"]}')
    path_write_bytes_atomic(root / "logs/ui_workspace_state.json", b'{"approvals":{"timelineApprovedAt":"stale"}}')
    path_write_bytes_atomic(root / "unregistered-local.json", b"preserve")
    store = Store()
    current = b'{"pointer":"accepted","paid_provider_request":"keep"}'
    store.add("graph/production_state.json", current)
    result = pair(CheckpointEditRuntime(lambda: store, projection), store, root)
    assert path_for_io(root / "graph/production_state.json").read_bytes() == current
    assert result["workspace"]["timelineFrames"][0]["imageUrl"] == "accepted"
    assert result["workspace"]["localOverridesPresent"] is False
    assert path_for_io(root / "unregistered-local.json").read_bytes() == b"preserve"
    assert result["authority"]["ownerUserId"] == store.owner
    assert result["authority"]["humanEditPolicies"] == store.policies
    assert result["workspace"]["approvalAuthority"]["approvalRevision"] == 4
    assert result["workspace"]["workflow"] == {"approvals": {}, "approvalRevision": 4}


def test_corrupt_indexed_bytes_fail_before_local_replacement(tmp_path):
    root = tmp_path / "p"
    path_write_bytes_atomic(root / "graph/production_state.json", b"keep-local")
    store = Store()
    store.add("graph/production_state.json", b'{"pointer":"accepted"}')
    store.objects[store.rows[0]["storage_object_path"]] = b"corrupt"
    with pytest.raises(HTTPException) as exc:
        pair(CheckpointEditRuntime(lambda: store, projection), store, root)
    assert exc.value.detail["code"] == "human_edit_indexed_bytes_mismatch"
    assert path_for_io(root / "graph/production_state.json").read_bytes() == b"keep-local"


def test_absent_sql_coordination_files_cannot_supply_scope_graph_or_handoff_revision(tmp_path):
    from pipeline.project_runtime_config import read_project_scopes
    from pipeline.storyatom.consumption import resolve_presentation_revision
    root = tmp_path / "p"
    stale = {"source_files/onboarding_config.json": b'{"projectScope":"comic"}',
        "graph/narrative_graph.json": b'{"revision":"stale"}',
        "graph/narrative_graph.v5.json": b'{"revision":"stale"}',
        "story_atom/sw/graph/project_graph.json": b'{"schema":"storyatom.graph/v1.5","nodes":[]}',
        "story_atom/sw/graph/generation_packages.json": b'{"format":"storyatom.generation_packages.v1","authoring_revision":"stale","packages":[]}'}
    preserved = {"source_files/upload.txt": b"launch ingestion", "ms/runs/r/paid.json": b"purchased",
        "story_atom/sw/agents/a/output.json": b"producer scratch", "story_atom/sw/map/a.md": b"map scratch",
        "frames/composed/paid.png": b"purchased media"}
    for rel, data in {**stale, **preserved}.items():
        path_write_bytes_atomic(root / rel, data)
    assert read_project_scopes(root) == ["comic"]
    def actual_projection(pid, directory):
        return {"timelineFrames": [], "workflow": {}, "scopes": read_project_scopes(directory),
            "authoringRevision": resolve_presentation_revision(directory)[0]}
    store = Store()
    result = pair(CheckpointEditRuntime(lambda: store, actual_projection), store, root)
    assert result["workspace"]["scopes"] == ["film"]
    assert result["workspace"]["authoringRevision"] == ""
    assert all(not path_for_io(root / rel).exists() for rel in stale)
    assert all(path_for_io(root / rel).read_bytes() == data for rel, data in preserved.items())


def test_concurrent_index_change_retries_and_exposes_only_paired_new_bytes(tmp_path):
    root = tmp_path / "p"
    store = Store()
    store.add("graph/production_state.json", b'{"pointer":"old"}')
    store.download_hook = lambda: store.add("graph/production_state.json", b'{"pointer":"new"}')
    result = pair(CheckpointEditRuntime(lambda: store, projection), store, root)
    assert result["workspace"]["timelineFrames"][0]["imageUrl"] == "new"
    assert len(store.downloads) == 2


@pytest.mark.parametrize("actor", ["", "bad", "different_owner"])
def test_owner_rejected_before_cache_download_or_change(tmp_path, actor):
    store = Store()
    actor = str(uuid4()) if actor == "different_owner" else actor
    with pytest.raises(HTTPException) as exc:
        asyncio.run(CheckpointEditRuntime(lambda: store, projection).paired_workspace(project_id="p",
            actor_user_id=actor, project_dir=tmp_path))
    assert exc.value.status_code in {401, 403}
    assert store.downloads == [] and list(tmp_path.iterdir()) == []


def test_missing_durable_owner_refuses_refresh_and_preserves_cached_bytes(tmp_path):
    store = Store()
    store.project["owner_user_id"] = None
    target = tmp_path / "graph/production_state.json"
    path_write_bytes_atomic(target, b"existing-cache")
    store.add("graph/production_state.json", b'{"pointer":"accepted"}')
    with pytest.raises(HTTPException) as exc:
        pair(CheckpointEditRuntime(lambda: store, projection), store, tmp_path)
    assert exc.value.status_code == 403 and exc.value.detail["code"] == "approval_owner_or_project_mismatch"
    assert path_for_io(target).read_bytes() == b"existing-cache" and store.downloads == []


@pytest.mark.parametrize("change", [{"path_pattern": "not-anchored"}, {"storage_bucket": "forged"},
    {"asset_kind": ""}, {"path_pattern": "^[[:alpha:]]+$"}])
def test_policy_must_come_from_valid_registered_bucket_kind_and_regex(tmp_path, change):
    store = Store()
    store.policies[0].update(change)
    with pytest.raises(HTTPException) as exc:
        pair(CheckpointEditRuntime(lambda: store, projection), store, tmp_path)
    assert exc.value.detail["code"] == "human_edit_registered_policy_invalid"
    assert store.downloads == [] and list(tmp_path.iterdir()) == []


def test_registered_policy_ambiguity_is_not_resolved_by_first_match():
    store = Store()
    store.policies.append(dict(path_pattern=r"^graph/.*$", asset_kind="project_file", storage_bucket="assets", gate="script"))
    policies = asyncio.run(RegisteredEditPolicies.load(store))
    with pytest.raises(HTTPException) as exc:
        policies.for_path("graph/production_state.json")
    assert exc.value.detail["code"] == "human_edit_registered_policy_ambiguous"


def test_registered_cutover_does_not_use_legacy_merge_when_policy_read_fails(tmp_path):
    store = Store()
    async def unavailable(*_args, **_kwargs):
        raise RuntimeError("registry temporarily unavailable")
    store.select_rows = unavailable
    with pytest.raises(RuntimeError):
        asyncio.run(CheckpointEditRuntime(lambda: store, projection).refresh_registered_cache_locked(
            project_id="p", actor_user_id=store.owner, project_dir=tmp_path))
    assert list(tmp_path.iterdir()) == []


def test_empty_registry_can_keep_legacy_reads_without_minting_edit_policy(tmp_path):
    store = Store()
    store.policies = []
    assert asyncio.run(CheckpointEditRuntime(lambda: store, projection).refresh_registered_cache_locked(
        project_id="p", actor_user_id=store.owner, project_dir=tmp_path)) is False
    assert asyncio.run(RegisteredEditPolicies.load(store)).for_path("frames/composed/f_gen.png") is None


def test_missing_policy_table_blocks_refresh_before_assets_or_authority(tmp_path):
    store = Store()
    calls = []
    async def unavailable(table, **kwargs):
        calls.append(table)
        raise SupabaseRequestError("private database response", status_code=404, postgrest_code="PGRST205")
    store.select_rows = unavailable
    with pytest.raises(HTTPException) as caught:
        asyncio.run(CheckpointEditRuntime(lambda: store, projection).refresh_registered_cache_locked(
            project_id="p", actor_user_id=store.owner, project_dir=tmp_path))
    assert caught.value.status_code == 503
    assert caught.value.detail == {
        "code": "checkpoint_schema_not_ready", "retryable": False,
        "phase": "checkpoint_registry_read", "action": "wait_for_service_repair",
        "message": "This step is temporarily unavailable.", "projectId": "p",
    }
    assert "private" not in json.dumps(caught.value.detail)
    assert calls == ["morpheuswire_human_edit_policy"]
    assert store.downloads == [] and store.snapshots == 0 and list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("status,code", [(401, "PGRST205"), (403, "PGRST205"), (404, "PGRST204"), (404, None), (500, "PGRST205")])
def test_other_registry_failures_are_not_mislabeled_or_fallback(status, code):
    failure = SupabaseRequestError("private", status_code=status, postgrest_code=code)
    async def unavailable(*args, **kwargs):
        raise failure
    with pytest.raises(SupabaseRequestError) as caught:
        asyncio.run(RegisteredEditPolicies.load(SimpleNamespace(select_rows=unavailable)))
    assert caught.value is failure


def test_explicit_sidecar_actor_refuses_spawn_fallback_and_observers():
    owner = str(uuid4())
    app = FastAPI()
    app.middleware("http")(checkpoint_actor_middleware)
    @app.get("/actor")
    def actor():
        return {"actor": explicit_sidecar_actor({"id": owner})}
    client = TestClient(app)
    assert client.get("/actor").status_code == 401
    assert client.get("/actor", headers={"x-morpheuswire-user-id": owner, "x-morpheuswire-observer": "1"}).status_code == 403
    assert client.get("/actor", headers={"x-morpheuswire-user-id": str(uuid4())}).status_code == 401
    assert client.get("/actor", headers={"x-morpheuswire-user-id": owner}).json() == {"actor": owner}


def test_indexed_deep_paths_are_replaced_exactly_and_only_within_cache(tmp_path):
    root = tmp_path / "p"
    store = Store()
    rel = "graph/" + "/".join(["deep_" + "x" * 80] * 3) + "/state.json"
    store.policies = [dict(path_pattern=r"^graph/.*[.]json$", asset_kind="project_file", storage_bucket="assets", gate="timeline")]
    store.add(rel, b'{"accepted":true}')
    result = pair(CheckpointEditRuntime(lambda: store, projection), store, root)
    target = path_for_io(root / rel)
    assert len(str(target)) > 260 and target.read_bytes() == b'{"accepted":true}'
    assert result["authority"]["ownerUserId"] == store.owner


def test_normal_and_windows_extended_root_share_refresh_and_mirror_locks(tmp_path):
    from web.checkpoint_edit_runtime import project_refresh_lock, project_mirror_lock, _mirror_locks
    extended = path_for_io(tmp_path, force=True)
    assert project_refresh_lock(tmp_path) is project_refresh_lock(extended)
    before = set(_mirror_locks)
    with project_mirror_lock(tmp_path), project_mirror_lock(extended):
        assert len(set(_mirror_locks) - before) == 1


def test_native_projection_uses_existing_sql_reader_and_exact_authored_revision(monkeypatch, tmp_path):
    monkeypatch.setattr("pipeline.production.runs.production_director_enabled", lambda: True)
    monkeypatch.setattr("pipeline.storyatom.consumption.resolve_presentation_revision", lambda _: ("author-4", "fixture", True))
    calls = []
    async def accepted(persistence, **kwargs):
        calls.append(kwargs)
        return {"project_id": "p", "run_id": "r", "frames": [], "clips": [], "clips_complete": False}
    monkeypatch.setattr("web.production_output.project_production_output", accepted)
    store = Store()
    result = pair(CheckpointEditRuntime(lambda: store, projection), store, tmp_path)
    assert result["workspace"]["timelineFrames"] == []
    assert result["workspace"]["productionOutput"]["run_id"] == "r"
    assert calls == [{"project_id": "p", "user_id": store.owner, "authoring_revision": "author-4"}]


@pytest.mark.parametrize("director,scopes,expected", [(True, ["film"], ["production_prepare", "frame_generation"]),
    (False, ["film"], ["frame_generation"]), (True, ["comic"], []), (False, ["comic"], [])])
def test_paired_review_preserves_server_observed_script_dispatch_intent(monkeypatch, tmp_path, director, scopes, expected):
    monkeypatch.setattr("pipeline.production.runs.production_director_enabled", lambda: director)
    monkeypatch.setattr("pipeline.project_runtime_config.read_project_scopes", lambda _: scopes)
    review = {"gates": {"script": {"evidence": {"publication_id": "real-fixture"}}}}
    result = reviewed_dispatch_intent(tmp_path, review)
    assert result["gates"]["script"]["evidence"]["dispatch_jobs"] == expected
    assert "dispatch_jobs" not in review["gates"]["script"]["evidence"]
