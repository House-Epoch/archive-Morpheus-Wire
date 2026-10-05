"""Registered checkpoint producers cannot infer completion from loose files."""
from __future__ import annotations

import asyncio
import hashlib
import re
import sqlite3
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

from pipeline import checkpoint_producers as producers


def job(operation: str) -> dict:
    return {"id": str(uuid4()), "job_key": operation, "project_id": "project",
            "owner_user_id": str(uuid4()), "project_fence_token": str(uuid4()),
            "project_fence_version": 2, "expected_authoring_revision": "revision-a",
            "payload": {"storyatom_launch_intent_id": "launch"}}


def assets(root: Path, paths: tuple[str, ...]) -> dict:
    result = {}
    for path in paths:
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        if path.endswith(".db"):
            with sqlite3.connect(target) as db:
                db.execute("create table if not exists authored (id integer primary key)")
        else:
            target.write_bytes(b"same authored bytes" if path.endswith(".md") else b'{}')
        body = target.read_bytes()
        result[path] = {"assetId": str(uuid4()), "sha256": hashlib.sha256(body).hexdigest(),
                        "bytes": len(body), "bucket": "assets", "objectPath": "project/" + path}
    return result


def heads(root: Path, monkeypatch) -> dict:
    from pipeline.storyatom import v15_graph

    monkeypatch.setattr(v15_graph, "find_sandbox_dir", lambda _: root)
    indexed = assets(root, ("store.db", "graph/project_graph.json"))
    return {role: {"logicalPath": path, "assetId": row["assetId"],
            "sha256": row["sha256"], "byteSize": row["bytes"],
            "bucket": row["bucket"], "objectPath": row["objectPath"]}
            for role, path, row in (("store", "store.db", indexed["store.db"]),
                                    ("graph", "graph/project_graph.json", indexed["graph/project_graph.json"]))}


def with_head_artifacts(review: dict, indexed_heads: dict) -> dict:
    return {**review, **{row["logicalPath"]: {"assetId": row["assetId"],
            "sha256": row["sha256"], "bytes": row["byteSize"],
            "bucket": row["bucket"], "objectPath": row["objectPath"]}
            for row in indexed_heads.values()}}


def patch_revision(monkeypatch):
    monkeypatch.setattr(producers, "_current_revision", lambda *a, **kw: "revision-b")
    monkeypatch.setattr(producers, "_scope", lambda _: ["film"])


def test_outline_requires_real_stage1_checker_and_exact_six_receipts(tmp_path, monkeypatch):
    from workers import supabase_pipeline_worker as worker

    patch_revision(monkeypatch)
    monkeypatch.setattr(worker, "_phase1_skeleton_success_contract_issues", lambda _: [])
    claimed = job("atom_outline")
    indexed_heads = heads(tmp_path, monkeypatch)
    receipt = {"operation": "atom_outline", "projectId": "project",
               "ownerUserId": claimed["owner_user_id"],
               "outputAuthoringRevision": "revision-b",
               "artifacts": with_head_artifacts(assets(tmp_path, producers.OUTLINE_PATHS), indexed_heads),
               "canonicalHeads": indexed_heads}
    launch = {"id": "launch", "input_revision": "launch-revision"}
    published = producers.outline_evidence(claimed, tmp_path, receipt, launch)
    checker = published["checker"]
    assert checker["kind"] == "outline_stage1_v1"
    assert (checker["input_revision"], checker["output_revision"]) == ("launch-revision", "revision-b")
    assert set(published["artifacts"]) == set(producers.OUTLINE_PATHS) | {
        "store.db", "graph/project_graph.json"}
    monkeypatch.setattr(worker, "_phase1_skeleton_success_contract_issues", lambda _: ["chronology missing"])
    with pytest.raises(producers.CheckpointProducerClosed, match="Stage-1"):
        producers.outline_evidence(claimed, tmp_path, receipt, launch)
    monkeypatch.setattr(worker, "_phase1_skeleton_success_contract_issues", lambda _: [])
    (tmp_path / producers.OUTLINE_PATHS[0]).write_bytes(b"changed")
    with pytest.raises(producers.CheckpointProducerClosed, match="bytes differ"):
        producers.outline_evidence(claimed, tmp_path, receipt, launch)


def test_pre_assets_inherits_exact_approved_bytes_without_minting_output(tmp_path, monkeypatch):
    patch_revision(monkeypatch)
    claimed = job("preproduction_build")
    claimed["expected_authoring_revision"] = "revision-b"
    indexed_heads = heads(tmp_path, monkeypatch)
    review = with_head_artifacts(assets(tmp_path, producers.OUTLINE_PATHS), indexed_heads)
    predecessor = {"id": str(uuid4()), "gate": "skeleton", "project_id": "project",
                   "owner_user_id": claimed["owner_user_id"], "output_revision": "revision-b",
                   "checker": {"canonical_heads": [{"role": role, **row}
                                                 for role, row in indexed_heads.items()]},
                   "review_assets": [{"logicalPath": path, "assetId": row["assetId"],
                       "sha256": row["sha256"], "byteSize": row["bytes"],
                       "bucket": row["bucket"], "objectPath": row["objectPath"]}
                       for path, row in review.items()]}
    published = producers.pre_assets_evidence(claimed, tmp_path, predecessor)
    assert published["inputAuthoringRevision"] == published["outputAuthoringRevision"] == "revision-b"
    assert published["checker"]["required_facts"] == []
    assert published["checker"]["path_mode"] == "inherited"
    assert published["artifacts"] == review
    predecessor["output_revision"] = "stale"
    with pytest.raises(producers.CheckpointProducerClosed, match="revision"):
        producers.pre_assets_evidence(claimed, tmp_path, predecessor)


def test_store_head_rejects_nonempty_wal_and_corrupt_db(tmp_path, monkeypatch):
    indexed = heads(tmp_path, monkeypatch)
    assert len(producers._canonical_heads(tmp_path, {"canonicalHeads": indexed},
                                          roles=("store", "graph"))) == 2
    wal = tmp_path / "store.db-wal"
    wal.write_bytes(b"uncheckpointed")
    with pytest.raises(producers.CheckpointProducerClosed, match="uncheckpointed WAL"):
        producers._canonical_heads(tmp_path, {"canonicalHeads": indexed}, roles=("store", "graph"))
    wal.unlink()
    (tmp_path / "store.db").write_bytes(b"not SQLite")
    with pytest.raises(producers.CheckpointProducerClosed, match="Store could not be verified"):
        producers._canonical_heads(tmp_path, {"canonicalHeads": indexed}, roles=("store", "graph"))


def test_script_requires_current_stage3_and_exact_creative_output(tmp_path, monkeypatch):
    from pipeline.storyatom import authoring_checkpoint, v15_graph

    patch_revision(monkeypatch)
    monkeypatch.setattr(v15_graph, "find_sandbox_dir", lambda _: tmp_path)
    checked_scopes = []
    def stage3(_root, scope):
        checked_scopes.append(scope)
        return True
    monkeypatch.setattr(authoring_checkpoint, "stage3_authorship_complete", stage3)
    claimed = job("script_generation")
    indexed_heads = heads(tmp_path, monkeypatch)
    receipt = {"operation": "script_generation", "projectId": "project",
               "ownerUserId": claimed["owner_user_id"],
               "inputAuthoringRevision": "revision-a", "outputAuthoringRevision": "revision-b",
               "projection": {"beatCount": 2},
               "artifacts": with_head_artifacts(assets(tmp_path, (producers.SCRIPT_PATH,)), indexed_heads),
               "canonicalHeads": indexed_heads}
    assert producers.script_evidence(claimed, tmp_path, receipt)["checker"]["verified_facts"] == ["script_authored"]
    assert checked_scopes == ["feature-length"]
    monkeypatch.setattr(authoring_checkpoint, "stage3_authorship_complete", lambda _root, _scope: False)
    with pytest.raises(producers.CheckpointProducerClosed, match="Stage-3"):
        producers.script_evidence(claimed, tmp_path, receipt)


def test_script_mixed_scopes_require_each_authored_projection(tmp_path, monkeypatch):
    from pipeline.storyatom import authoring_checkpoint, v15_graph

    monkeypatch.setattr(producers, "_current_revision", lambda *a, **kw: "revision-b")
    monkeypatch.setattr(producers, "_scope", lambda _: ["film", "comic"])
    monkeypatch.setattr(v15_graph, "find_sandbox_dir", lambda _: tmp_path)
    monkeypatch.setattr(authoring_checkpoint, "stage3_authorship_complete", lambda _root, _scope: True)
    claimed = job("script_generation")
    indexed_heads = heads(tmp_path, monkeypatch)
    receipt = {"operation": "script_generation", "projectId": "project",
               "ownerUserId": claimed["owner_user_id"],
               "inputAuthoringRevision": "revision-a", "outputAuthoringRevision": "revision-b",
               "projection": {"beatCount": 2},
               "artifacts": with_head_artifacts(assets(tmp_path, (producers.SCRIPT_PATH,)), indexed_heads),
               "canonicalHeads": indexed_heads}
    with pytest.raises(producers.CheckpointProducerClosed, match="comic output"):
        producers.script_evidence(claimed, tmp_path, receipt)
    receipt["projection"]["pageCount"] = 1
    assert producers.script_evidence(claimed, tmp_path, receipt)["checker"]["scopes"] == ["film", "comic"]


def test_reference_set_comes_from_current_packages_with_deferred_and_aliases(tmp_path, monkeypatch):
    from pipeline.storyatom import graph_handle, recovery
    from pipeline.storyatom import packages
    from pipeline.storyatom.packages import planner

    patch_revision(monkeypatch)
    indexed = heads(tmp_path, monkeypatch)
    for role, path in (("packages", "graph/generation_packages.json"),
                       ("production", "graph/production_state.json")):
        row = assets(tmp_path, (path,))[path]
        indexed[role] = {"logicalPath": path, "assetId": row["assetId"],
                         "sha256": row["sha256"], "byteSize": row["bytes"],
                         "bucket": row["bucket"], "objectPath": row["objectPath"]}
    package_ids = ("pkg_cast", "pkg_room")
    deferred = ("pkg_prop",)
    status = SimpleNamespace(source="storyatom.packages", ready=True,
        expected_ids=package_ids, complete_ids=package_ids,
        details={"deferredIds": list(deferred)})
    graph = SimpleNamespace(ready=True, production={"artifacts": {
        "pkg_cast": {"image_artifact_id": "references/cast.png"},
        "subloc_room": {"image_artifact_id": "references/room.png"}}})
    records = [SimpleNamespace(identity=identity) for identity in (*package_ids, *deferred)]
    registry = SimpleNamespace(manifest=SimpleNamespace(path=tmp_path / "graph/generation_packages.json"),
                               of_kind=lambda *_: records)
    monkeypatch.setattr(packages.PackageRegistry, "load", lambda *_a, **_kw: registry)
    monkeypatch.setattr(graph_handle, "open_story_atom_graph", lambda _: graph)
    monkeypatch.setattr(recovery, "reference_package_status", lambda _: status)
    planned = [SimpleNamespace(identity=identity) for identity in (*package_ids, *deferred)]
    monkeypatch.setattr(packages, "plan_packages", lambda *_a, **_kw: planned)
    monkeypatch.setattr(planner, "recoverable_sublocation_placeholder",
                        lambda item: item.identity == "pkg_room")
    monkeypatch.setattr(planner, "sublocation_placeholder_entity_id", lambda _: "subloc_room")
    claimed = job("reference_build")
    review = assets(tmp_path, ("references/cast.png", "references/room.png"))
    receipt = {"operation": "reference_build", "projectId": "project",
               "ownerUserId": claimed["owner_user_id"],
               "inputAuthoringRevision": "revision-a", "outputAuthoringRevision": "revision-b",
               "canonicalHeads": indexed, "artifacts": with_head_artifacts(review, indexed)}
    result = producers.reference_evidence(claimed, tmp_path, receipt)
    assert result["checker"]["package_expected_ids"] == list(package_ids)
    assert result["checker"]["package_deferred_ids"] == list(deferred)
    assert result["checker"]["package_artifact_aliases"][1]["artifactId"] == "subloc_room"
    receipt["artifacts"].pop("references/room.png")
    with pytest.raises(producers.CheckpointProducerClosed, match="exact registered review"):
        producers.reference_evidence(claimed, tmp_path, receipt)
    receipt["artifacts"]["references/room.png"] = review["references/room.png"]
    receipt["artifacts"]["references/extra.png"] = assets(tmp_path, ("references/extra.png",))["references/extra.png"]
    with pytest.raises(producers.CheckpointProducerClosed, match="exact registered review"):
        producers.reference_evidence(claimed, tmp_path, receipt)
    receipt["artifacts"].pop("references/extra.png")
    status.details["deferredIds"] = []
    with pytest.raises(producers.CheckpointProducerClosed, match="authored manifest"):
        producers.reference_evidence(claimed, tmp_path, receipt)


def test_director_media_set_uses_verified_current_run_and_indexed_cloud_rows(tmp_path, monkeypatch):
    from pipeline.production import output
    from pipeline.production.artifacts import Artifact
    from pipeline.storyatom import live_terminal_bind, packages

    patch_revision(monkeypatch)
    indexed = heads(tmp_path, monkeypatch)
    for role, path in (("packages", "graph/generation_packages.json"),
                       ("production", "graph/production_state.json")):
        row = assets(tmp_path, (path,))[path]
        indexed[role] = {"logicalPath": path, "assetId": row["assetId"],
                         "sha256": row["sha256"], "byteSize": row["bytes"],
                         "bucket": row["bucket"], "objectPath": row["objectPath"]}
    claimed = job("frame_generation")
    claimed["expected_authoring_revision"] = "revision-b"
    run_id = str(uuid4())
    artifact = Artifact(str(uuid4()), "project", "assets", "project/ms/production/frame/key",
                        "a" * 64, "image/png", 4, "frame")
    evidence = live_terminal_bind.CurrentTerminalEvidence(
        operation="frame_generation", project_id="project", owner_user_id=claimed["owner_user_id"],
        run_id=run_id, job_id=claimed["id"], fence_token=claimed["project_fence_token"],
        fence_version=2, authoring_revision="revision-b", scopes=("film",),
        verified_prerequisites=(), required_facts=("frames_rendered",),
        verified_facts=("frames_rendered",), generated_count=1, observed_accepted_count=1,
        comic_page_count=0, assembly_reference=None)
    async def verified(*_args, **_kw): return evidence
    monkeypatch.setattr(live_terminal_bind, "verify_current_director_terminal", verified)
    class Cloud:
        namespace = "production"
        async def describe(self, **_kw): return artifact
    class Service:
        def __init__(self, _persistence): self.cloud = Cloud()
        async def current(self, **_kw):
            return {"run_id": run_id, "fingerprint": "fingerprint", "frames": [
                {"artifact": artifact.reference()}]}
        async def require_current(self, **_kw): pass
    monkeypatch.setattr(output, "ProductionOutput", Service)
    registry = SimpleNamespace(manifest=SimpleNamespace(path=tmp_path / "graph/generation_packages.json"))
    monkeypatch.setattr(packages.PackageRegistry, "load", lambda *_a, **_kw: registry)
    staged = {"operation": "frame_generation", "projectId": "project",
              "ownerUserId": claimed["owner_user_id"], "inputAuthoringRevision": "revision-b",
              "outputAuthoringRevision": "revision-b", "canonicalHeads": indexed,
              "artifacts": with_head_artifacts({}, indexed)}
    result = asyncio.run(producers.director_evidence(None, job=claimed, project_dir=tmp_path,
        binding={"operation": "frames"}, value={"status": "complete"}, staged_receipt=staged))
    media_path = f"ms/production/frame/{artifact.artifact_id}"
    assert result["checker"]["artifact_paths"] == [media_path]
    assert result["artifacts"][media_path]["sha256"] == artifact.sha256
    staged["artifacts"].pop("store.db")
    with pytest.raises(producers.CheckpointProducerClosed, match="exact registered review"):
        asyncio.run(producers.director_evidence(None, job=claimed, project_dir=tmp_path,
            binding={"operation": "frames"}, value={"status": "complete"}, staged_receipt=staged))


def test_registered_record_rpc_preserves_frozen_cas_invariants():
    root = Path(__file__).resolve().parents[1]
    frozen = (root / "supabase/migrations/20261004040209_bounded_checkpoint_approval_authority.sql").read_text()
    registered = (root / "supabase/migrations/20261004060000_checkpoint_registered_producer_contracts.sql").read_text()
    pattern = r"create (?:or replace )?function public\.morpheuswire_record_checkpoint_publication\([\s\S]*?\nend; \$\$;"
    original = re.search(pattern, frozen).group().replace("create function", "create or replace function", 1)
    installed = re.search(pattern, registered).group()
    old_set = """  select array_agg(value->>'logicalPath' order by value->>'logicalPath')
    into artifact_paths from jsonb_array_elements(p_artifacts) value;
  select array_agg(replace(path,'{project_id}',p_project_id) order by
      replace(path,'{project_id}',p_project_id))
    into expected_paths from unnest(publication_policy.reviewed_paths) path;
  if p_checker->>'kind' is distinct from publication_policy.checker_kind
    or artifact_paths is distinct from expected_paths then
    raise exception 'approval_publication_policy_mismatch' using errcode='23514';
  end if;"""
    new_set = """  -- The registered before-insert trigger checks the complete typed set,
  -- canonical heads, and indexed immutable staging receipts. All other
  -- owner/claim/source/fence/consumed-authority checks below are unchanged.
  if not publication_policy.enabled then
    raise exception 'checkpoint_producer_policy_closed' using errcode='55000';
  end if;
  if p_checker->>'kind' is distinct from publication_policy.checker_kind then
    raise exception 'approval_publication_policy_mismatch' using errcode='23514';
  end if;"""
    old_initial_source = """  elsif job.payload->>'storyatom_launch_intent_id' is distinct from source_context->>'launch_intent_id'
    or p_input_revision is distinct from source_context->>'launch_input_revision' then
    raise exception 'approval_initial_launch_lineage_stale' using errcode='40001';
  end if;"""
    new_initial_source = """  elsif job.payload->>'storyatom_launch_intent_id' is distinct from source_context->>'launch_intent_id'
    or p_input_revision is distinct from source_context->>'launch_input_revision' then
    raise exception 'approval_initial_launch_lineage_stale' using errcode='40001';
  else
    select * into intent from public.morpheuswire_storyatom_launch_intents
      where id=(job.payload->>'storyatom_launch_intent_id')::uuid
        and project_id=p_project_id and owner_user_id=p_owner_user_id for share;
    if not found then
      raise exception 'approval_initial_launch_lineage_stale' using errcode='40001';
    end if;
    perform public.assert_morpheuswire_storyatom_inputs_fresh(
      p_project_id,p_owner_user_id,intent.source_snapshot,
      intent.confirmed_assets,intent.input_revision);
  end if;"""
    assert old_set in original
    assert old_initial_source in original
    assert installed == (original.replace(old_set, new_set, 1)
                         .replace("  gate_name text;", "  intent public.morpheuswire_storyatom_launch_intents%rowtype;\n  gate_name text;", 1)
                         .replace(old_initial_source, new_initial_source, 1))


@pytest.mark.parametrize("operation", ["reference_build", "frame_generation", "video_generation"])
def test_unbound_variable_lanes_remain_closed(operation):
    with pytest.raises(producers.CheckpointProducerClosed, match="no independently indexed"):
        producers.unsupported_evidence(operation)
