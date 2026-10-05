from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

from workers import checkpoint_publication_bridge as bridge


def test_registered_contract_requires_durable_job_marker():
    assert bridge.registered_checkpoint_job({"job_key": "atom_outline", "payload": {
        "checkpoint_publication_contract": "v1"}})
    assert not bridge.registered_checkpoint_job({"job_key": "atom_outline", "payload": {}})
    assert not bridge.registered_checkpoint_job({"job_key": "export", "payload": {
        "checkpoint_publication_contract": "v1"}})


def test_registered_claim_root_is_fence_unique_and_keeps_project_leaf(tmp_path):
    owner, job_id, first, second = (str(uuid4()) for _ in range(4))
    job = {"id": job_id, "job_key": "atom_outline",
           "project_fence_token": first, "project_fence_version": 1,
           "payload": {"checkpoint_publication_contract": "v1"}}
    first_root = bridge.registered_claim_root(tmp_path, job, owner)
    job["project_fence_token"] = second
    job["project_fence_version"] = 2
    second_root = bridge.registered_claim_root(tmp_path, job, owner)
    assert first_root != second_root
    assert first_root / "project_abc" != second_root / "project_abc"
    assert first_root.parent.name == ".registered_claims"
    assert len(first_root.name) == 32


def test_closed_store_backup_preserves_exact_no_output_bytes(tmp_path, monkeypatch):
    project = tmp_path / "project"
    sandbox = project / "story_atom" / "sw_project"
    sandbox.mkdir(parents=True)
    store = sandbox / "store.db"
    with sqlite3.connect(store) as db:
        db.execute("create table fact(value text)")
        db.execute("insert into fact values ('approved')")
    before = store.read_bytes()
    from pipeline.storyatom import v15_graph
    monkeypatch.setattr(v15_graph, "find_sandbox_dir", lambda root: sandbox)
    bridge.checkpoint_store_after_child(project)
    assert store.read_bytes() == before


@pytest.mark.asyncio
async def test_outline_bridge_stages_complete_set_and_replays_exact_lost_ack(tmp_path, monkeypatch):
    project = tmp_path / "project_abc"
    project.mkdir()
    paths = ("creative_output/atom_outline.md", "story_atom/sw_project/graph/project_graph.json",
             "story_atom/sw_project/store.db")
    for path in paths:
        target = project / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((path + " authored").encode())
    job = {"id": str(uuid4()), "project_id": project.name,
           "owner_user_id": str(uuid4()), "job_key": "atom_outline",
           "project_fence_token": str(uuid4()), "project_fence_version": 2,
           "worker_name": "worker", "payload": {
               "checkpoint_publication_contract": "v1",
               "storyatom_launch_intent_id": str(uuid4())}}
    source = {"sourceAssets": [{"logicalPath": "source_files/input.json"}],
              "sourceContext": {"launch_intent_id": job["payload"]["storyatom_launch_intent_id"],
                                "launch_input_revision": "input"}}

    class Persistence:
        settings = SimpleNamespace(asset_bucket="assets")
        async def rpc(self, name, args):
            assert name == "morpheuswire_human_edit_snapshot"
            assert args["p_project_id"] == project.name
            return source
        async def get_asset_by_rel_path(self, project_id, path):
            assert project_id == project.name
            return None
    persistence = Persistence()
    monkeypatch.setattr(bridge, "_materialize_review", lambda *_: ((paths[0],), None))
    monkeypatch.setattr(bridge, "checkpoint_store_after_child", lambda *_: None)
    monkeypatch.setattr(bridge, "_head_paths", lambda *_: {"graph": paths[1], "store": paths[2]})
    from pipeline.storyatom import adapter
    monkeypatch.setattr(adapter, "current_authoring_revision", lambda *a, **kw: "output")
    stages = []
    async def stage(_service, **kwargs):
        stages.append(kwargs)
        assets = {}
        changes = []
        for spec in kwargs["artifacts"]:
            path = spec["logicalPath"]
            body = (project / path).read_bytes()
            digest = hashlib.sha256(body).hexdigest()
            row = {"assetId": str(uuid4()), "sha256": digest, "bytes": len(body),
                   "bucket": "assets", "objectPath": f"{project.name}/.objects/compiler/{digest}"}
            assets[path] = row
            changes.append({"logicalPath": path, "prior": None, "next": row})
        return {"receipt": {"operation": kwargs["operation"], "projectId": project.name,
                 "ownerUserId": job["owner_user_id"], "inputAuthoringRevision": "input",
                 "outputAuthoringRevision": "output", "artifacts": assets},
                "changes": changes}
    monkeypatch.setattr(bridge, "stage_compiler_publication_assets", stage)
    def check(_job, _root, receipt, launch):
        assert launch == {"id": job["payload"]["storyatom_launch_intent_id"],
                          "input_revision": "input"}
        assert set(receipt["artifacts"]) == set(paths)
        assert set(receipt["canonicalHeads"]) == {"graph", "store"}
        return {"artifacts": receipt["artifacts"], "checker": {"passed": True}}
    monkeypatch.setattr(bridge, "outline_evidence", check)
    calls = []
    async def commit(_service, **kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            raise TimeoutError("ack lost")
        return {"publicationId": str(uuid4()), "gate": "skeleton",
                "replayed": True, "pointersCurrent": True}
    monkeypatch.setattr(bridge, "complete_checkpoint_pointer_publication", commit)
    async def accepted(**_kwargs):
        return True
    monkeypatch.setattr(bridge, "_accepted_vector_current", accepted)
    async def heartbeat():
        return True
    proof = await bridge.publish_registered_checkpoint(persistence, job=job,
        project_dir=project, target_phase=1, payload=job["payload"], result={},
        heartbeat=heartbeat)
    assert proof["replayed"] is True
    assert len(stages) == 1 and len(stages[0]["artifacts"]) == len(paths)
    assert len(calls) == 2 and calls[0] == calls[1]
    assert {row["logicalPath"] for row in calls[0]["publication"]["p_artifacts"]} == set(paths)
    assert calls[0]["transition"]["p_expected_authoring_revision"] == "output"
    assert calls[0]["expected_source_assets"] == source["sourceAssets"]


@pytest.mark.asyncio
async def test_current_readback_rejects_stale_pointer_even_after_sql_success():
    project, owner, publication = "project_abc", str(uuid4()), str(uuid4())
    source = {"sourceAssets": [{"assetId": "source"}], "sourceContext": {"launch": "same"}}
    class Persistence:
        async def rpc(self, _name, _args):
            return {**source, "publications": [{"publicationId": publication}]}
        async def get_asset_by_rel_path(self, _project_id, _path):
            return {"id": "different"}
    assert not await bridge._accepted_vector_current(Persistence(), project_id=project,
        owner=owner, publication_id=publication, source=source, artifacts={
            "story_atom/sw_project/store.db": {"assetId": str(uuid4()), "sha256": "a" * 64,
                "bytes": 10, "bucket": "assets", "objectPath": "p/.objects/compiler/a"}})


@pytest.mark.asyncio
async def test_bridge_fails_before_staging_when_fence_is_lost(tmp_path):
    job = {"id": str(uuid4()), "project_id": tmp_path.name,
           "owner_user_id": str(uuid4()), "job_key": "atom_outline",
           "project_fence_token": str(uuid4()), "project_fence_version": 1,
           "payload": {"checkpoint_publication_contract": "v1"}}
    async def heartbeat():
        return False
    with pytest.raises(bridge.CheckpointProducerClosed, match="fence expired"):
        await bridge.publish_registered_checkpoint(object(), job=job,
            project_dir=tmp_path, target_phase=1, payload=job["payload"],
            result={}, heartbeat=heartbeat)


def test_reference_paths_permits_shared_prop_state_grid_path(tmp_path, monkeypatch):
    from types import SimpleNamespace
    project = tmp_path / "project_prop"
    project.mkdir()

    class FakeGraph:
        ready = True
        production = {}

    class FakeStatus:
        source = "storyatom.packages"
        ready = True
        expected_ids = ["pkg_prop_var1", "pkg_prop_var2"]

    item1 = SimpleNamespace(
        identity="pkg_prop_var1",
        kind="prop_variant",
        package={"prop_id": "prop_astrolabe"}
    )
    item2 = SimpleNamespace(
        identity="pkg_prop_var2",
        kind="prop_variant",
        package={"prop_id": "prop_astrolabe"}
    )

    from pipeline.storyatom import graph_handle, adapter, packages, recovery, production_state
    monkeypatch.setattr(graph_handle, "open_story_atom_graph", lambda _: FakeGraph())
    monkeypatch.setattr(adapter, "current_authoring_revision", lambda *a, **kw: "rev1")
    monkeypatch.setattr(packages.PackageRegistry, "load", lambda *a, **kw: SimpleNamespace(manifest=SimpleNamespace(path="manifest.json")))
    monkeypatch.setattr(recovery, "reference_package_status", lambda _: FakeStatus())
    monkeypatch.setattr(packages, "plan_packages", lambda *a, **kw: [item1, item2])

    from media.paths import prop_state_grid_path
    grid_path = prop_state_grid_path("prop_astrolabe", ["inert", "aligned"])
    monkeypatch.setattr(production_state, "get_artifact", lambda _prod, alias: {"image_artifact_id": grid_path})

    paths = bridge._reference_paths(project)
    assert len(paths) == 1
    assert paths[0] == grid_path
