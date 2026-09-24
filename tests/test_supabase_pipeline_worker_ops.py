from __future__ import annotations

import ast
import builtins
import inspect
import json
import sys
import time
from types import SimpleNamespace
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from workers import supabase_pipeline_worker as worker


class _ProgressiveCheckpointPersistence:
    def __init__(self, *, fail_path: str | None = None) -> None:
        self.fail_path = fail_path
        self.calls: list[tuple[str, object]] = []

    async def ensure_asset_synced(self, _project_dir, rel_path, **_kwargs):
        self.calls.append(("upload", rel_path))
        if rel_path == self.fail_path:
            raise RuntimeError("durable upload failed")
        return {"path": rel_path}

    async def rpc(self, name, payload):
        self.calls.append(("rpc", {"name": name, **payload}))
        return {"event_id": payload["p_event_id"]}


@pytest.mark.asyncio
async def test_story_atom_progress_event_follows_checkpoint_and_pointer_uploads(tmp_path):
    checkpoint = "story_atom/run-a/agents/outline/step.json"
    (tmp_path / checkpoint).parent.mkdir(parents=True)
    (tmp_path / checkpoint).write_text("checkpoint", encoding="utf-8")
    pointer = tmp_path / "graph" / "production_state.json"
    pointer.parent.mkdir()
    pointer.write_text("{}", encoding="utf-8")
    persistence = _ProgressiveCheckpointPersistence()
    event = {"kind": "agent", "id": "outline_step_1", "status": "succeeded", "path": checkpoint}

    await worker._sync_checkpoint_batch_and_publish_story_events(
        persistence, tmp_path, checkpoint_paths=[checkpoint], checkpoint_events=[event],
        project_id="project-1", owner_user_id="00000000-0000-0000-0000-000000000011",
        job_id="00000000-0000-0000-0000-000000000022", job_key="atom_outline", target_phase=1,
    )

    assert [call[0:2] for call in persistence.calls] == [
        ("upload", checkpoint), ("upload", "graph/production_state.json"),
        ("rpc", persistence.calls[-1][1]),
    ]
    rpc = persistence.calls[-1][1]
    assert rpc["name"] == "morpheuswire_append_progressive_project_event"
    assert rpc["p_kind"] == "story_atom"
    assert rpc["p_metadata"]["stepLabel"] == "outline_step_1"
    assert "checkpoint" not in json.dumps(rpc["p_metadata"]).lower()


@pytest.mark.asyncio
async def test_story_atom_progress_event_retry_uses_same_idempotency_key(tmp_path):
    checkpoint = "story_atom/run-a/step.json"
    (tmp_path / checkpoint).parent.mkdir(parents=True)
    (tmp_path / checkpoint).write_text("checkpoint", encoding="utf-8")
    pointer = tmp_path / "graph" / "production_state.json"
    pointer.parent.mkdir()
    pointer.write_text("{}", encoding="utf-8")
    persistence = _ProgressiveCheckpointPersistence()
    kwargs = dict(
        checkpoint_paths=[checkpoint],
        checkpoint_events=[{"kind": "agent", "id": "outline_step_1", "status": "succeeded", "path": checkpoint}],
        project_id="project-1", owner_user_id="00000000-0000-0000-0000-000000000011",
        job_id="00000000-0000-0000-0000-000000000022", job_key="atom_outline", target_phase=1,
    )

    await worker._sync_checkpoint_batch_and_publish_story_events(persistence, tmp_path, **kwargs)
    await worker._sync_checkpoint_batch_and_publish_story_events(persistence, tmp_path, **kwargs)
    event_ids = [payload[1]["p_event_id"] for payload in persistence.calls if payload[0] == "rpc"]
    assert len(event_ids) == 2
    assert event_ids[0] == event_ids[1]


@pytest.mark.asyncio
@pytest.mark.parametrize("fail_path", [
    "story_atom/run-a/step.json", "graph/production_state.json",
])
async def test_story_atom_progress_event_not_emitted_when_durable_upload_fails(tmp_path, fail_path):
    checkpoint = "story_atom/run-a/step.json"
    (tmp_path / checkpoint).parent.mkdir(parents=True)
    (tmp_path / checkpoint).write_text("checkpoint", encoding="utf-8")
    pointer = tmp_path / "graph" / "production_state.json"
    pointer.parent.mkdir()
    pointer.write_text("{}", encoding="utf-8")
    persistence = _ProgressiveCheckpointPersistence(fail_path=fail_path)

    with pytest.raises(RuntimeError, match="durable upload failed"):
        await worker._sync_checkpoint_batch_and_publish_story_events(
            persistence, tmp_path, checkpoint_paths=[checkpoint],
            checkpoint_events=[{"kind": "agent", "id": "step_1", "status": "succeeded", "path": checkpoint}],
            project_id="project-1", owner_user_id="00000000-0000-0000-0000-000000000011",
            job_id="00000000-0000-0000-0000-000000000022", job_key="atom_outline", target_phase=1,
        )

    assert not any(call[0] == "rpc" for call in persistence.calls)


@pytest.mark.asyncio
@pytest.mark.parametrize('job_key', ['frame_generation', 'video_generation'])
async def test_pending_cloud_hydrated_edits_block_stale_media_packages(tmp_path, monkeypatch, job_key):
    from pipeline.storyatom import story_patch
    monkeypatch.setattr(story_patch, 'pending_project_asks', lambda _: [SimpleNamespace(ask_id='ask_0011')])
    issues = await worker._storyatom_job_prerequisite_issues(None, 'p', job_key, tmp_path)
    assert len(issues) == 1
    assert 'ask_0011' in issues[0]
    assert 'before rendering' in issues[0]


class _MediaStyleMutationPersistence:
    def __init__(self, *, lose_on_heartbeat: int | None = None) -> None:
        self.lose_on_heartbeat = lose_on_heartbeat
        self.heartbeat_count = 0
        self.events: list[tuple[str, object]] = []

    async def update_pipeline_job_if_owned(self, **kwargs):
        self.heartbeat_count += 1
        self.events.append(
            (
                "heartbeat",
                {
                    "message": kwargs.get("message"),
                    "payload": dict(kwargs.get("payload") or {}),
                },
            )
        )
        return self.heartbeat_count != self.lose_on_heartbeat

    async def ensure_asset_synced(self, _project_dir, rel_path, **_kwargs):
        self.events.append(("asset", str(rel_path)))
        return {"logical_path": str(rel_path)}

    async def sync_project_tree(self, _project_dir, **kwargs):
        self.events.append(("tree", None))
        await kwargs["heartbeat"]({"synced": 2, "total": 2})
        return {"synced": 2, "total": 2}

    async def delete_asset_by_rel_path(self, _project_id, rel_path):
        self.events.append(("delete", str(rel_path)))
        return {"logical_path": str(rel_path)}


def _media_style_claim(payload: dict | None = None) -> dict:
    return {
        "project_id": "project-a",
        "job_key": "media_restyle",
        "worker_name": worker.WORKER_NAME,
        "progress": 7,
        "project_fence_token": "00000000-0000-0000-0000-000000000201",
        "project_fence_version": 9,
        "payload": dict(payload or {"target_media_style": "new_digital_anime"}),
    }


def _patch_style_mutation(
    monkeypatch: pytest.MonkeyPatch,
    project_dir: Path,
    events: list[tuple[str, object]],
    *,
    mode: str = "restyle",
) -> None:
    from web import media_style_service

    def apply_style_change(
        _project_dir: Path,
        target: str,
        *,
        checkpoint=None,
        replay: bool = False,
    ):
        assert replay is True
        if checkpoint is not None:
            checkpoint()
        events.append(("apply", target))
        production = project_dir / "graph" / "production_state.json"
        production.parent.mkdir(parents=True, exist_ok=True)
        production.write_text(
            json.dumps(
                {
                    "revision": 12,
                    "media_style": target,
                    "artifacts": {},
                }
            ),
            encoding="utf-8",
        )
        onboarding = project_dir / "source_files" / "onboarding_config.json"
        onboarding.parent.mkdir(parents=True, exist_ok=True)
        onboarding.write_text(
            json.dumps({"mediaStyle": target}),
            encoding="utf-8",
        )
        if checkpoint is not None:
            checkpoint()
        return SimpleNamespace(
            quote=SimpleNamespace(mode=mode),
            needs_restyle_job=(mode == "restyle"),
        )

    monkeypatch.setattr(media_style_service, "apply_style_change", apply_style_change)


@pytest.mark.asyncio
async def test_claimed_media_style_mutation_publishes_tree_before_authorities(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    persistence = _MediaStyleMutationPersistence()
    _patch_style_mutation(monkeypatch, tmp_path, persistence.events)

    committed = await worker._commit_claimed_media_style_mutation(
        persistence,
        _media_style_claim(),
        project_id="project-a",
        job_key="media_restyle",
        target_phase=6,
        project_dir=tmp_path,
        payload={"target_media_style": "new_digital_anime"},
    )

    names = [name for name, _value in persistence.events]
    authority_assets = [
        value
        for name, value in persistence.events
        if name == "asset" and value in worker._MEDIA_STYLE_AUTHORITY_RELS
    ]
    assert names.index("apply") < next(
        index
        for index, (name, value) in enumerate(persistence.events)
        if name == "asset" and value in worker._MEDIA_STYLE_AUTHORITY_RELS
    )
    assert authority_assets == [
        "graph/production_state.json",
        "source_files/onboarding_config.json",
    ]
    assert names.index("tree") < min(
        index
        for index, (name, value) in enumerate(persistence.events)
        if name == "asset" and value in worker._MEDIA_STYLE_AUTHORITY_RELS
    )
    assert names[-1] == "heartbeat"
    assert committed["media_style_mutation_committed"] is True
    assert committed["committed_media_style"] == "new_digital_anime"
    assert committed["media_style_mutation_mode"] == "restyle"
    assert committed["media_style_mutation_production_revision"] == 12
    journal_rel = committed["media_style_mutation_journal"]
    assert [
        value
        for name, value in persistence.events
        if name == "asset" and value == journal_rel
    ] == [journal_rel, journal_rel]
    journal = json.loads((tmp_path / journal_rel).read_text(encoding="utf-8"))
    assert journal["state"] == "committed"


@pytest.mark.asyncio
async def test_claimed_media_style_mutation_lease_loss_aborts_publication(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Lose after journal durability but before the style can publish.
    persistence = _MediaStyleMutationPersistence(lose_on_heartbeat=3)
    _patch_style_mutation(monkeypatch, tmp_path, persistence.events)

    with pytest.raises(worker.ProjectFenceOwnershipLost):
        await worker._commit_claimed_media_style_mutation(
            persistence,
            _media_style_claim(),
            project_id="project-a",
            job_key="media_restyle",
            target_phase=6,
            project_dir=tmp_path,
            payload={"targetMediaStyle": "new_digital_anime"},
        )

    assert ("asset", "graph/production_state.json") not in persistence.events
    assert ("asset", "source_files/onboarding_config.json") not in persistence.events
    assert ("tree", None) not in persistence.events
    assert not any(
        bool((value.get("payload") or {}).get("mediaStyleMutationCommitted"))
        for name, value in persistence.events
        if name == "heartbeat" and isinstance(value, dict)
    )


@pytest.mark.asyncio
async def test_claimed_media_style_checkpoint_stops_mutator_after_lease_loss(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from web import media_style_service

    persistence = _MediaStyleMutationPersistence(lose_on_heartbeat=4)
    monkeypatch.setattr(worker, "_MEDIA_STYLE_MUTATION_HEARTBEAT_SECONDS", 0.005)

    def slow_mutation(_project_dir, _target, *, checkpoint, replay):
        assert replay is True
        for _ in range(100):
            checkpoint()
            time.sleep(0.002)
        raise AssertionError("lease checkpoint should have interrupted the loop")

    monkeypatch.setattr(media_style_service, "apply_style_change", slow_mutation)

    with pytest.raises(worker.ProjectFenceOwnershipLost):
        await worker._commit_claimed_media_style_mutation(
            persistence,
            _media_style_claim(),
            project_id="project-a",
            job_key="media_restyle",
            target_phase=6,
            project_dir=tmp_path,
            payload={"target_media_style": "new_digital_anime"},
        )

    assert ("tree", None) not in persistence.events
    assert not any(
        value in worker._MEDIA_STYLE_AUTHORITY_RELS
        for name, value in persistence.events
        if name == "asset"
    )


@pytest.mark.asyncio
async def test_media_style_rollback_restores_exact_authorities_and_branch(
    tmp_path: Path,
) -> None:
    from persistence.media_branches import branch_dir

    production = tmp_path / "graph" / "production_state.json"
    production.parent.mkdir(parents=True)
    original_production = b'{"revision":7,"media_style":"classic"}\n'
    production.write_bytes(original_production)
    onboarding = tmp_path / "source_files" / "onboarding_config.json"
    onboarding.parent.mkdir(parents=True)
    original_onboarding = b'{"mediaStyle":"classic","custom":"keep"}\n'
    onboarding.write_bytes(original_onboarding)

    old_branch = branch_dir(tmp_path, "classic")
    (old_branch / "frames/composed").mkdir(parents=True)
    (old_branch / "branch.json").write_text(
        '{"mediaStyle":"classic","entries":[]}\n', encoding="utf-8"
    )
    (old_branch / "frames/composed/old.png").write_bytes(b"old-branch")

    mutation_id = "00000000-0000-0000-0000-000000000321"
    journal = worker._prepare_media_style_mutation_journal(
        tmp_path,
        mutation_id=mutation_id,
        target_media_style="new_digital_anime",
        checkpoint=lambda: None,
    )
    assert journal["sourceMediaStyle"] == "classic"

    production.write_bytes(b'{"revision":8,"media_style":"new_digital_anime"}\n')
    onboarding.write_bytes(b'{"mediaStyle":"new_digital_anime"}\n')
    (old_branch / "branch.json").write_text(
        '{"mediaStyle":"classic","entries":[{"rel_path":"new.png"}]}\n',
        encoding="utf-8",
    )
    (old_branch / "frames/composed/extra.png").write_bytes(b"new-branch")

    class StoppedPersistence(_MediaStyleMutationPersistence):
        async def get_pipeline_job(self, _project_id, _job_key):
            return {"status": "cancel_requested", "cancel_requested": True}

    # Compensation must keep heartbeating the same fence even though the Stop
    # flag that triggered it remains durable on the row.
    persistence = StoppedPersistence()
    rolled_back = await worker._rollback_claimed_media_style_mutation(
        persistence,
        _media_style_claim(),
        project_id="project-a",
        job_key="media_restyle",
        target_phase=6,
        project_dir=tmp_path,
        payload={
            "target_media_style": "new_digital_anime",
            "media_style_mutation_id": mutation_id,
        },
        failed_step="sync_project_tree",
    )

    assert production.read_bytes() == original_production
    assert onboarding.read_bytes() == original_onboarding
    assert (old_branch / "frames/composed/old.png").read_bytes() == b"old-branch"
    assert not (old_branch / "frames/composed/extra.png").exists()
    assert rolled_back["media_style_mutation_rollback"] == "complete"
    assert any(name == "delete" for name, _value in persistence.events)


def test_preapply_restore_rollback_does_not_replace_live_heads(tmp_path: Path) -> None:
    from persistence.media_branches import branch_dir

    production = tmp_path / "graph" / "production_state.json"
    production.parent.mkdir(parents=True)
    production.write_text(
        '{"revision":7,"media_style":"classic","artifacts":{}}\n',
        encoding="utf-8",
    )
    onboarding = tmp_path / "source_files" / "onboarding_config.json"
    onboarding.parent.mkdir(parents=True)
    onboarding.write_text('{"mediaStyle":"classic"}\n', encoding="utf-8")
    live_head = tmp_path / "frames" / "composed" / "frame_1.png"
    live_head.parent.mkdir(parents=True)
    live_head.write_bytes(b"current-live-head")

    source_branch = branch_dir(tmp_path, "classic")
    (source_branch / "frames/composed").mkdir(parents=True)
    (source_branch / "frames/composed/frame_1.png").write_bytes(
        b"historical-classic-head"
    )
    (source_branch / "branch.json").write_text(
        json.dumps(
            {
                "mediaStyle": "classic",
                "entries": [
                    {
                        "rel_path": "frames/composed/frame_1.png",
                        "sha256": "",
                        "bytes": 23,
                        "media": "still",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    target_branch = branch_dir(tmp_path, "new_digital_anime")
    target_branch.mkdir(parents=True)
    (target_branch / "branch.json").write_text(
        json.dumps({"mediaStyle": "new_digital_anime", "entries": []}),
        encoding="utf-8",
    )

    journal = worker._prepare_media_style_mutation_journal(
        tmp_path,
        mutation_id="00000000-0000-0000-0000-000000000322",
        target_media_style="new_digital_anime",
        checkpoint=lambda: None,
    )
    assert journal["quoteMode"] == "restore"

    worker._rollback_media_style_mutation_local(
        tmp_path,
        journal,
        lambda: None,
    )

    assert live_head.read_bytes() == b"current-live-head"


def test_restore_journal_recovers_mixed_cross_replica_heads(tmp_path: Path) -> None:
    from persistence.media_branches import branch_dir

    production = tmp_path / "graph" / "production_state.json"
    production.parent.mkdir(parents=True)
    production.write_text(
        '{"revision":4,"media_style":"classic","artifacts":{}}\n',
        encoding="utf-8",
    )
    onboarding = tmp_path / "source_files" / "onboarding_config.json"
    onboarding.parent.mkdir(parents=True)
    onboarding.write_text('{"mediaStyle":"classic"}\n', encoding="utf-8")
    first = tmp_path / "frames" / "composed" / "frame_1.png"
    second = tmp_path / "frames" / "composed" / "frame_2.png"
    first.parent.mkdir(parents=True)
    first.write_bytes(b"source-one")
    second.write_bytes(b"source-two")
    target_branch = branch_dir(tmp_path, "new_digital_anime")
    target_branch.mkdir(parents=True)
    (target_branch / "branch.json").write_text(
        json.dumps({"mediaStyle": "new_digital_anime", "entries": []}),
        encoding="utf-8",
    )

    journal = worker._prepare_media_style_mutation_journal(
        tmp_path,
        mutation_id="00000000-0000-0000-0000-000000000323",
        target_media_style="new_digital_anime",
        checkpoint=lambda: None,
    )
    assert sorted(journal["liveHeadFiles"]) == [
        "frames/composed/frame_1.png",
        "frames/composed/frame_2.png",
    ]

    # Simulate a new pod hydrating a partial prior publication: one target
    # head overwrote its source, the other source survived, and a target-only
    # head appeared. Recovery must use the durable journal, not either branch.
    first.write_bytes(b"target-one")
    extra = tmp_path / "frames" / "composed" / "target_only.png"
    extra.write_bytes(b"target-extra")
    production.write_text(
        '{"revision":5,"media_style":"new_digital_anime","artifacts":{}}\n',
        encoding="utf-8",
    )
    onboarding.write_text(
        '{"mediaStyle":"new_digital_anime"}\n', encoding="utf-8"
    )

    _restored, stale = worker._rollback_media_style_mutation_local(
        tmp_path,
        journal,
        lambda: None,
    )

    assert first.read_bytes() == b"source-one"
    assert second.read_bytes() == b"source-two"
    assert not extra.exists()
    assert "frames/composed/target_only.png" in stale


@pytest.mark.asyncio
async def test_style_failure_does_not_terminalize_when_hold_release_is_pending(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from core import economy_settlement

    class Persistence(_MediaStyleMutationPersistence):
        def __init__(self) -> None:
            super().__init__()
            self.transitions: list[dict] = []

        async def transition_pipeline_job_if_owned(self, **kwargs):
            self.transitions.append(kwargs)
            return True

        async def append_pipeline_event(self, **_kwargs):
            return None

    async def release_failed(*_args, **_kwargs):
        return None

    monkeypatch.setattr(economy_settlement, "release_hold", release_failed)
    persistence = Persistence()
    payload = {
        "target_media_style": "new_digital_anime",
        "economy_hold_id": "hold-1",
        "provider_work_started": False,
    }

    await worker._fail_claimed_media_style_mutation(
        persistence,
        _media_style_claim(payload),
        project_id="project-a",
        job_key="media_restyle",
        target_phase=6,
        payload=payload,
        error=worker.ClaimedMediaStyleMutationError("cancel_requested", "stop"),
        economy_hold_id="hold-1",
    )

    assert persistence.transitions == []
    heartbeat_payloads = [
        value["payload"]
        for name, value in persistence.events
        if name == "heartbeat"
    ]
    assert heartbeat_payloads[-1]["media_style_mutation_state"] == (
        "hold_release_recovery"
    )
    assert heartbeat_payloads[-1]["provider_work_started"] is False


@pytest.mark.asyncio
async def test_claimed_media_style_mutation_reuses_verified_durable_commit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    persistence = _MediaStyleMutationPersistence()
    _patch_style_mutation(monkeypatch, tmp_path, persistence.events)
    # Materialize the durable authorities, then prove recovery does not call
    # the mutator again when committed target/revision evidence agrees.
    from web import media_style_service

    media_style_service.apply_style_change(
        tmp_path, "new_digital_anime", replay=True
    )
    persistence.events.clear()
    monkeypatch.setattr(
        media_style_service,
        "apply_style_change",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("verified commit must not reapply")
        ),
    )
    payload = {
        "target_media_style": "new_digital_anime",
        "media_style_mutation_committed": True,
        "committed_media_style": "new_digital_anime",
        "media_style_mutation_mode": "restyle",
    }

    recovered = await worker._commit_claimed_media_style_mutation(
        persistence,
        _media_style_claim(payload),
        project_id="project-a",
        job_key="media_restyle",
        target_phase=6,
        project_dir=tmp_path,
        payload=payload,
    )

    assert recovered["mediaStyleMutationCommitted"] is True
    assert recovered["mediaStyleMutationProductionRevision"] == 12
    assert [name for name, _value in persistence.events] == ["heartbeat"]


def test_media_style_change_completes_before_subprocess_spawn() -> None:
    """The no-provider style job returns through its claimed completion path."""
    tree = ast.parse(inspect.getsource(worker._run_claimed_job_body))
    spawn_line = next(
        node.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "asyncio"
        and node.func.attr == "create_subprocess_exec"
    )
    style_branch = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.If)
        and any(
            isinstance(child, ast.Constant)
            and child.value == "media_style_change"
            for child in ast.walk(node.test)
        )
        and any(
            isinstance(child, ast.Call)
            and isinstance(child.func, ast.Name)
            and child.func.id == "_publish_completed_job_while_owned"
            for child in ast.walk(node)
        )
    )
    assert style_branch.lineno < spawn_line
    assert any(isinstance(node, ast.Return) for node in style_branch.body)


def _write_storyatom_comic(project_dir: Path) -> None:
    config = project_dir / "source_files" / "onboarding_config.json"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(
        json.dumps({"projectScope": "comic", "projectScopes": ["comic"]}),
        encoding="utf-8",
    )
    graph = project_dir / "story_atom" / "comic" / "graph" / "project_graph.json"
    graph.parent.mkdir(parents=True, exist_ok=True)
    graph.write_text(
        json.dumps(
            {
                "schema": "storyatom.graph/v1.5",
                "nodes": [
                    {"cid": "page_0001", "fields": {"number": 1}},
                    {
                        "cid": "panel_page_0001_0001",
                        "fields": {"page_id": "page_0001", "description": "Panel"},
                    },
                    {
                        "cid": "image_panel_page_0001_0001",
                        "fields": {
                            "of": "panel_page_0001_0001",
                            "prompt": "Draw the panel",
                        },
                    },
                ],
            }
        ),
        encoding="utf-8",
    )


class _ProducerRows:
    def __init__(self, statuses: dict[str, str]) -> None:
        self.statuses = statuses
        self.updates: list[dict[str, object]] = []

    async def get_pipeline_job(self, _project_id: str, job_key: str):
        status = self.statuses.get(job_key)
        return {"job_key": job_key, "status": status} if status else None

    async def update_pipeline_job(self, **kwargs):
        self.updates.append(kwargs)
        self.statuses[str(kwargs["job_key"])] = str(kwargs["status"])

    async def append_pipeline_event(self, **_kwargs):
        return None


@pytest.mark.asyncio
async def test_video_worker_refuses_to_overlap_a_running_script_author(
    tmp_path: Path,
) -> None:
    _write_storyatom_comic(tmp_path)

    issues = await worker._storyatom_job_prerequisite_issues(
        _ProducerRows(
            {"script_generation": "running", "frame_generation": "complete"}
        ),
        "comic",
        "video_generation",
        tmp_path,
    )

    assert issues == ["script_generation status is running"]


@pytest.mark.asyncio
async def test_video_worker_accepts_a_current_comic_after_both_producers_finish(
    tmp_path: Path,
) -> None:
    _write_storyatom_comic(tmp_path)

    issues = await worker._storyatom_job_prerequisite_issues(
        _ProducerRows(
            {"script_generation": "complete", "frame_generation": "complete"}
        ),
        "comic",
        "video_generation",
        tmp_path,
    )

    assert issues == []


@pytest.mark.asyncio
async def test_script_worker_preserves_producer_error_when_input_fact_is_true(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _write_storyatom_comic(tmp_path)

    class _Ready:
        ready = True

        def gate_facts(self) -> dict[str, bool]:
            return {"references_complete": True}

    monkeypatch.setattr(
        "pipeline.storyatom.graph_handle.open_story_atom_graph",
        lambda _project_dir: _Ready(),
    )

    persistence = _ProducerRows({"reference_build": "error"})
    issues = await worker._storyatom_job_prerequisite_issues(
        persistence,
        "proj",
        "script_generation",
        tmp_path,
    )

    assert issues == []
    assert persistence.statuses["reference_build"] == "error"
    assert persistence.updates == []


@pytest.mark.asyncio
async def test_script_worker_blocks_on_failed_references_when_fact_is_missing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _write_storyatom_comic(tmp_path)

    class _NotReady:
        ready = True

        def gate_facts(self) -> dict[str, bool]:
            return {"references_complete": False}

    monkeypatch.setattr(
        "pipeline.storyatom.graph_handle.open_story_atom_graph",
        lambda _project_dir: _NotReady(),
    )

    issues = await worker._storyatom_job_prerequisite_issues(
        _ProducerRows({"reference_build": "error"}),
        "proj",
        "script_generation",
        tmp_path,
    )

    assert "reference_build status is error" in issues
    assert "current Story Atom fact references_complete is false" in issues


@pytest.mark.asyncio
async def test_script_worker_still_blocks_while_references_are_running(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _write_storyatom_comic(tmp_path)

    class _Ready:
        ready = True

        def gate_facts(self) -> dict[str, bool]:
            return {"references_complete": True}

    monkeypatch.setattr(
        "pipeline.storyatom.graph_handle.open_story_atom_graph",
        lambda _project_dir: _Ready(),
    )

    issues = await worker._storyatom_job_prerequisite_issues(
        _ProducerRows({"reference_build": "running"}),
        "proj",
        "script_generation",
        tmp_path,
    )

    assert issues == ["reference_build status is running"]


@pytest.mark.asyncio
async def test_cancelled_job_settles_durable_output_and_releases_unused_hold(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, object]] = []

    async def settle_failed_job(hold_id, pipeline_job_id, **kwargs):
        calls.append({"hold_id": hold_id, "pipeline_job_id": pipeline_job_id, **kwargs})

    from core import economy_settlement

    monkeypatch.setattr(economy_settlement, "settle_failed_job", settle_failed_job)

    await worker._settle_cancelled_job_hold(
        "hold-1",
        "project-a",
        "video_generation",
        SimpleNamespace(id="usage-1"),
    )

    assert calls == [{
        "hold_id": "hold-1",
        "pipeline_job_id": "project-a:video_generation",
        "usage_job_id": "usage-1",
        "expected_authoring_revision": None,
    }]


@pytest.mark.asyncio
async def test_supervisor_failure_releases_the_exact_queue_hold(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, object]] = []

    async def settle_failed_job(hold_id, pipeline_job_id, **kwargs):
        calls.append({"hold_id": hold_id, "pipeline_job_id": pipeline_job_id, **kwargs})

    from core import economy_settlement

    monkeypatch.setattr(economy_settlement, "settle_failed_job", settle_failed_job)

    await worker._settle_supervisor_failed_job_hold(
        {
            "project_id": "project-a",
            "job_key": "export",
            "payload": {"economy_hold_id": "hold-export"},
        }
    )

    assert calls[0]["hold_id"] == "hold-export"
    assert calls[0]["pipeline_job_id"] == "project-a:export"
    assert calls[0]["usage_job_id"] is None


@pytest.mark.asyncio
async def test_supervisor_failure_without_a_hold_is_a_noop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, object]] = []

    async def settle_failed_job(hold_id, pipeline_job_id, **kwargs):
        calls.append({"hold_id": hold_id, "pipeline_job_id": pipeline_job_id, **kwargs})

    from core import economy_settlement

    monkeypatch.setattr(economy_settlement, "settle_failed_job", settle_failed_job)

    await worker._settle_supervisor_failed_job_hold(
        {"project_id": "project-a", "job_key": "export", "payload": {}}
    )

    assert calls == []


@pytest.mark.asyncio
async def test_workspace_hydration_replaces_revoked_durable_approvals(tmp_path: Path) -> None:
    state_path = tmp_path / "logs" / "ui_workspace_state.json"
    state_path.parent.mkdir(parents=True)
    state_path.write_text(
        json.dumps(
            {
                "approvals": {
                    "skeletonApprovedAt": "old",
                    "preAssetsApprovedAt": "old",
                    "referencesApprovedAt": "old",
                    "scriptApprovedAt": "old",
                }
            }
        ),
        encoding="utf-8",
    )

    class FakePersistence:
        async def select_rows(self, *_args, **_kwargs):
            return [
                {
                    "skeleton_approved_at": "durable",
                    "pre_assets_approved_at": None,
                    "references_approved_at": None,
                    "script_approved_at": None,
                    "timeline_approved_at": None,
                    "video_approved_at": None,
                }
            ]

    await worker._hydrate_workspace_state_from_user_projects(
        FakePersistence(), "project-a", tmp_path
    )

    hydrated = json.loads(state_path.read_text(encoding="utf-8"))
    assert hydrated["approvals"] == {"skeletonApprovedAt": "durable"}


@pytest.mark.asyncio
async def test_workspace_hydration_clears_all_revoked_approvals(tmp_path: Path) -> None:
    state_path = tmp_path / "logs" / "ui_workspace_state.json"
    state_path.parent.mkdir(parents=True)
    state_path.write_text(
        json.dumps({"approvals": {"scriptApprovedAt": "old"}}),
        encoding="utf-8",
    )

    class FakePersistence:
        async def select_rows(self, *_args, **_kwargs):
            return [{column: None for column in worker._UI_APPROVAL_COLUMN_MAP}]

    await worker._hydrate_workspace_state_from_user_projects(
        FakePersistence(), "project-a", tmp_path
    )

    hydrated = json.loads(state_path.read_text(encoding="utf-8"))
    assert hydrated["approvals"] == {}


def test_utc_file_stamp_is_safe_for_windows_filenames() -> None:
    stamp = worker._utc_file_stamp()

    assert not set('<>:"/\\|?*').intersection(stamp)
    datetime.strptime(stamp, "%Y%m%dT%H%M%S%fZ")


def test_completed_listing_still_skips_an_empty_project_dir(tmp_path: Path) -> None:
    """No manifest and no direct graph is genuinely nothing to report."""
    assert worker._completed_project_listing_fields(tmp_path) == {}


def _raising_import(target: str):
    real_import = builtins.__import__

    def _fake(name, *args, **kwargs):
        if name == target:
            raise ImportError(f"simulated broken import of {target}")
        return real_import(name, *args, **kwargs)

    return _fake


def test_stderr_signature_normalizes_model_values_but_preserves_error_shape() -> None:
    first_attempt = [
        "phase2_frame_contract response violates JSON Schema at "
        "$.composition.blocking: 'Courier braces against the door while Mara "
        "crosses behind him into the deep plane' is too long",
        "phase2_scene_construct response violates JSON Schema at "
        "$.levels[0].topology.barriers[0].x1: -1.273 is less than the minimum "
        "of -1.0",
    ]
    second_attempt = [
        "phase2_frame_contract response violates JSON Schema at "
        "$.composition.blocking: 'Mara reaches the console while the courier "
        "turns toward a warning light in the foreground' is too long",
        "phase2_scene_construct response violates JSON Schema at "
        "$.levels[0].topology.barriers[0].x1: -1.846 is less than the minimum "
        "of -1.0",
    ]

    signature = worker._compute_stderr_signature(first_attempt)

    assert signature
    assert signature == worker._compute_stderr_signature(second_attempt)
    assert signature != worker._compute_stderr_signature(
        [
            first_attempt[0].replace("$.composition.blocking", "$.composition.grouping"),
            first_attempt[1],
        ]
    )
    assert signature != worker._compute_stderr_signature(
        [first_attempt[0].replace("is too long", "is too short"), first_attempt[1]]
    )


def test_queue_heartbeat_stats_counts_slots_backoff_and_wait() -> None:
    now = datetime(2026, 5, 27, 12, 0, tzinfo=timezone.utc)

    stats = worker._queue_heartbeat_stats(
        [
            {
                "status": "queued",
                "next_eligible_at": (now + timedelta(seconds=30)).isoformat(),
                "created_at": (now - timedelta(seconds=90)).isoformat(),
            },
            {
                "status": "queued",
                "next_eligible_at": (now - timedelta(seconds=1)).isoformat(),
                "created_at": (now - timedelta(seconds=30)).isoformat(),
            },
            {"status": "running", "created_at": now.isoformat()},
        ],
        now=now,
        slots_active=2,
    )

    assert stats["slots_active"] == 2
    assert stats["slots_free"] == max(0, worker.MAX_CONCURRENT_JOBS - 2)
    assert stats["slots_backoff"] == 1
    assert stats["queue_depth"] == 2
    assert stats["avg_wait_seconds"] == 60.0
    assert stats["heartbeat_metadata"]["runnable_queue_depth"] == 1


def test_job_ownership_lost_detection(monkeypatch) -> None:
    """W1 regression: the mid-job poll must detect re-claims and requeues."""
    monkeypatch.setattr(worker, "WORKER_NAME", "worker:pod-a")

    # Still ours and still running — keep going.
    assert worker._job_ownership_lost(
        {"status": "running", "worker_name": "worker:pod-a"}
    ) is False
    # Owned cancel_requested is still this worker (heartbeat already accepts it).
    assert worker._job_ownership_lost(
        {"status": "cancel_requested", "worker_name": "worker:pod-a"}
    ) is False
    # Terminal / requeued statuses remain loss.
    assert worker._job_ownership_lost(
        {"status": "error", "worker_name": "worker:pod-a"}
    ) is True
    assert worker._job_ownership_lost(
        {"status": "complete", "worker_name": "worker:pod-a"}
    ) is True
    # Re-claimed by another worker after our heartbeats failed.
    assert worker._job_ownership_lost(
        {"status": "running", "worker_name": "worker:pod-b"}
    ) is True
    # claimed_by fallback when worker_name is empty.
    assert worker._job_ownership_lost(
        {"status": "running", "worker_name": "", "claimed_by": "worker:pod-b"}
    ) is True
    # Requeued by a repair pass (status flipped, claim cleared).
    assert worker._job_ownership_lost(
        {"status": "queued", "worker_name": None}
    ) is True
    # Missing row is handled by the dedicated row-vanished branch.
    assert worker._job_ownership_lost(None) is False


@pytest.mark.asyncio
async def test_quarantined_job_emits_pipeline_event() -> None:
    class FakePersistence:
        def __init__(self) -> None:
            self.updates: list[dict] = []
            self.events: list[dict] = []

        async def update_pipeline_job(self, **kwargs):
            self.updates.append(kwargs)

        async def append_pipeline_event(self, **kwargs):
            self.events.append(kwargs)

    persistence = FakePersistence()
    await worker._run_claimed_job_body(
        {
            "payload": {
                "circuit_breaker": {
                    "same_count": worker.CIRCUIT_BREAKER_MAX_SAME_FAILURES,
                    "total_count": worker.CIRCUIT_BREAKER_MAX_SAME_FAILURES,
                    "distinct_signatures": 1,
                    "signature": "abcdef1234567890",
                }
            }
        },
        persistence,
        "project-a",
        "job-a",
        5,
    )

    assert persistence.updates[0]["status"] == "error"
    assert persistence.events[0]["event"] == "circuit_breaker_quarantined"
    assert persistence.events[0]["project_id"] == "project-a"
    assert persistence.events[0]["job_key"] == "job-a"
    assert persistence.events[0]["details"]["same_count"] == worker.CIRCUIT_BREAKER_MAX_SAME_FAILURES


@pytest.mark.asyncio
async def test_worker_lifecycle_event_persists_success_milestone() -> None:
    class FakePersistence:
        def __init__(self) -> None:
            self.events: list[dict] = []

        async def append_pipeline_event(self, **kwargs):
            self.events.append(kwargs)

    persistence = FakePersistence()
    await worker._append_worker_lifecycle_event(
        persistence,
        project_id="project-a",
        job_key="frame_generation",
        target_phase=5,
        event="worker_job_completed",
        stage="job_complete",
        message="Worker completed pipeline job.",
        job={
            "owner_user_id": "user-a",
            "owner_email": "owner@example.test",
        },
        details={"synced": 10},
    )

    assert persistence.events == [
        {
            "project_id": "project-a",
            "event": "worker_job_completed",
            "level": "info",
            "job_key": "frame_generation",
            "run_id": "frame_generation",
            "phase": "phase_5",
            "stage": "job_complete",
            "message": "Worker completed pipeline job.",
            "details": {
                "target_phase": 5,
                "worker_name": worker.WORKER_NAME,
                "worker_origin": worker.WORKER_ORIGIN,
                "worker_build_revision": worker.WORKER_BUILD_REVISION,
                "synced": 10,
            },
            "owner_user_id": "user-a",
            "owner_email": "owner@example.test",
        }
    ]


def test_last_stderr_line_summary_surfaces_exception_over_structural_tail() -> None:
    """A multi-line exception message (a pretty-printed dict) must not degrade
    the failure summary to the traceback's bare closing `}`.

    Reproduces the live phase-5/6 jobs whose stored message was just `}`.
    """
    stderr = [
        "Traceback (most recent call last):",
        '  File "run_pipeline.py", line 812, in main',
        "    raise RuntimeError(...)",
        "RuntimeError: Frame cam previs incomplete: {'ok': False,",
        "  'missing_before': 53,",
        "  'width': 1920}",
        "}",
    ]

    summary = worker._last_stderr_line_summary(stderr, [])

    assert summary.startswith("RuntimeError: Frame cam previs incomplete")
    assert summary != "}"


def test_activity_liveness_update_preserves_logical_start_time() -> None:
    state = worker.JobProgressState(target_phase=1)
    state.apply_activity(
        {
            "kind": "storyatom",
            "id": "vendor",
            "action": "running",
            "detail": "elapsed_30s",
        }
    )
    started_at = state.current_activity["startedAt"]

    state.apply_activity(
        {
            "kind": "storyatom",
            "id": "vendor",
            "action": "running",
            "detail": "elapsed_60s",
        }
    )

    assert state.current_activity["startedAt"] == started_at
    assert state.current_activity["detail"] == "elapsed_60s"


def test_new_activity_identity_gets_a_new_start_time(monkeypatch) -> None:
    stamps = iter(("phase", "first", "second"))
    monkeypatch.setattr(worker, "_utc_iso", lambda: next(stamps))
    state = worker.JobProgressState(target_phase=1)
    state.apply_activity({"kind": "storyatom", "id": "vendor", "action": "running"})
    state.apply_activity({"kind": "frame", "id": "frame_0001", "action": "rendering"})

    assert state.current_activity["startedAt"] == "second"


def test_automatic_checkpoint_retry_policy_is_bounded_for_every_transient() -> None:
    assert worker._AUTOMATIC_CHECKPOINT_RETRY_LIMITS == {
        "project_path_too_long": 1,
        "storyatom_timeout": 2,
        "provider_transport_timeout": 4,
        "supabase_timeout": 3,
        "replicate_api": 2,
        "xai_api": 2,
        "dialogue_check_failed": 2,
        "media_reservation_busy": 2,
    }
    for cause, limit in worker._AUTOMATIC_CHECKPOINT_RETRY_LIMITS.items():
        counter_key = f"{cause}_retry_count"
        assert worker._automatic_checkpoint_retry_policy(cause, {}) == (
            counter_key,
            1,
            limit,
        )
        assert worker._automatic_checkpoint_retry_policy(
            cause, {counter_key: limit - 1}
        ) == (counter_key, limit, limit)
        assert worker._automatic_checkpoint_retry_policy(
            cause, {counter_key: limit}
        ) is None


def test_automatic_checkpoint_retry_policy_rejects_non_transient_cause() -> None:
    assert worker._automatic_checkpoint_retry_policy("pydantic_validation", {}) is None


def test_last_stderr_line_summary_matches_fully_qualified_exception() -> None:
    stderr = [
        "  File \"spend.py\", line 610, in bind",
        "pipeline.ensemble.spend.SpendAuthorizationError: frames media plan $85.50 exceeds the ceiling",
        "}",
    ]

    summary = worker._last_stderr_line_summary(stderr, [])

    assert summary.startswith("pipeline.ensemble.spend.SpendAuthorizationError:")


def test_last_stderr_line_summary_skips_httpx_200_ok() -> None:
    """httpx logs the status as `"HTTP/1.1 200 OK"`, not `"HTTP/1.1" 200`."""
    summary = worker._last_stderr_line_summary(
        [
            '2026-08-16 07:38:51,833 INFO httpx: HTTP Request: POST https://api.x.ai/v1/chat/completions "HTTP/1.1 200 OK"'
        ],
        [
            "{",
            '  "failed": [',
            '    {"id": "frame_scene_0004_0011", "error": "provider returned no image"}',
            "  ]",
            "}",
        ],
    )

    assert "httpx" not in summary
    assert "200 OK" not in summary
    assert "frame_scene_0004_0011" in summary or summary.startswith("{") or "failed" in summary


def test_ingest_media_cli_report_records_failed_frame() -> None:
    state = worker.JobProgressState(target_phase=5)
    report = worker.ingest_media_cli_report(
        [
            "{",
            '  "rendered": ["frames/composed/frame_scene_0001_0001.png"],',
            '  "failed": [',
            '    {"id": "frame_scene_0004_0011", "error": "provider returned no image"}',
            "  ]",
            "}",
        ],
        state,
    )

    assert report is not None
    assert state.failed_items[0]["id"] == "frame_scene_0004_0011"
    assert "provider returned no image" in state.failed_items[0]["errorType"]
    assert "0004_0011" in worker._failed_items_summary(state)


def test_ingest_media_cli_report_labels_failed_video_package_as_clip() -> None:
    state = worker.JobProgressState(target_phase=6)
    report = worker.ingest_media_cli_report(
        [
            "{",
            '  "kind": "clip_generation",',
            '  "failed": [',
            '    {"id": "clip_scene_0001_0001", "error": "xAI video submit failed with HTTP 400"}',
            "  ]",
            "}",
        ],
        state,
    )

    assert report is not None
    assert state.failed_items == [
        {
            "kind": "clip",
            "id": "clip_scene_0001_0001",
            "status": "failed",
            "errorType": "xAI video submit failed with HTTP 400",
            "errorDetail": "xAI video submit failed with HTTP 400",
        }
    ]


def test_dialogue_unverified_is_a_distinct_recoverable_failure() -> None:
    assert worker._classify_failure_cause(
        ["RuntimeError: dialogue_unverified: transcription_failed"], 1, []
    ) == "dialogue_unverified"


def test_ingest_media_cli_report_finds_pretty_report_after_json_noise() -> None:
    state = worker.JobProgressState(target_phase=6)
    noise = ['{"event":"progress","failed":"not-a-list"}'] * 80
    report_lines = [
        "{",
        '  "kind": "clip_generation",',
        '  "failed": [',
        "    {",
        '      "id": "clip_scene_0001_0001",',
        '      "error": "XAIVideoError: native body survives"',
        "    }",
        "  ]",
        "}",
        "[usage] flushed 1 pending cost row(s)",
    ]

    report = worker.ingest_media_cli_report(noise + report_lines, state)

    assert report is not None
    assert state.failed_items[0]["errorDetail"] == (
        "XAIVideoError: native body survives"
    )


def test_ingest_ensemble_media_report_records_item_errors() -> None:
    state = worker.JobProgressState(target_phase=6)
    report = worker.ingest_media_cli_report(
        [
            "{",
            '  "operation": "video_generation",',
            '  "failures": ["packages"],',
            '  "itemErrors": {',
            '    "packages": "storyatom_package_incomplete: Story Atom package revision sha256:abc declares 1 unresolved handoff gap(s)"',
            "  },",
            '  "complete": false,',
            '  "jobOk": false',
            "}",
        ],
        state,
    )

    assert report is not None
    assert state.failed_items[0]["kind"] == "clip"
    assert state.failed_items[0]["id"] == "packages"
    assert "storyatom_package_incomplete" in state.failed_items[0]["errorType"]


def test_classify_storyatom_package_incomplete() -> None:
    cause = worker._classify_failure_cause(
        [],
        1,
        [
            "storyatom_package_incomplete: Story Atom package revision "
            "sha256:abc declares 1 unresolved handoff gap(s); "
            "first gaps: clip_plan_missing@frame_0001"
        ],
    )
    assert cause == "storyatom_package_incomplete"


def test_classify_leftover_video_v2_gap_as_waiting() -> None:
    cause = worker._classify_failure_cause(
        [],
        1,
        [
            "LEFTOVER_CLIPS waiting=2 rendered=8",
            "VIDEO_PRODUCE agents=done clips=8/10 waiting=2",
            "waiting_for_story_atom (leftover_video_v2_gap: video_v2_dialogue_cross_clip_duplicate)",
        ],
    )
    assert cause == "waiting_for_story_atom"


def test_classify_waiting_for_story_atom_before_xai() -> None:
    cause = worker._classify_failure_cause(
        ["xai_client retry on grok-imagine"],
        1,
        [
            "pkg_cast_madame_chou_state_formal (reference): "
            "waiting_for_story_atom (package is not provider_ready)"
        ],
    )
    assert cause == "waiting_for_story_atom"


def test_classify_ernie_freeman_high_demand_as_provider_transient() -> None:
    cause = worker._classify_failure_cause(
        [
            "replicate.exceptions.ModelRateLimitError: Service is currently "
            "unavailable due to high demand. Please try again later.",
            "RuntimeError: cast_base provider returned no usable artifact",
        ],
        1,
        [
            "pkg_xtr_ernie_freeman (reference): ModelRateLimitError: "
            "Service is currently unavailable due to high demand. "
            "Please try again later.",
        ],
    )
    assert cause == "provider_transient"


def test_classify_generic_replicate_error_is_not_provider_transient() -> None:
    cause = worker._classify_failure_cause(
        ["replicate.exceptions.ReplicateError: prediction failed: content flagged"],
        1,
        [],
    )
    assert cause == "replicate_api"


def test_classify_storyatom_subprocess_timeout_for_bounded_recovery() -> None:
    cause = worker._classify_failure_cause(
        [
            "STORYATOM_SUBPROCESS_TIMEOUT "
            "timeout_seconds=3600 retryable=true"
        ],
        124,
    )

    assert cause == "storyatom_timeout"


def test_classify_missing_storyatom_provider_configuration() -> None:
    cause = worker._classify_failure_cause(
        [
            "DEEPSEEK_API is not set, and model tier deepseek-v4 routes to "
            "deepseek. These waves cannot run without it."
        ],
        2,
    )

    assert cause == "provider_configuration_missing"


def test_classify_revision_transition_exit_for_automatic_replan() -> None:
    cause = worker._classify_failure_cause(
        [],
        75,
        ["AUTHORING_REVISION_TRANSITION old=rev-a new=rev-b"],
    )

    assert cause == "authoring_revision_replan_required"


def test_classify_provider_read_timeout_for_bounded_checkpoint_recovery() -> None:
    cause = worker._classify_failure_cause(
        ["httpx.ReadTimeout: timed out while reading provider response"],
        1,
    )

    assert cause == "provider_transport_timeout"


def test_classify_empty_asyncio_timeout_for_bounded_checkpoint_recovery() -> None:
    cause = worker._classify_failure_cause(
        [
            "  File \\\"asyncio/timeouts.py\\\", line 115, in __aexit__",
            "    raise TimeoutError from exc_val",
            "TimeoutError: ",
        ],
        1,
    )

    assert cause == "provider_transport_timeout"


@pytest.mark.parametrize(
    "terminal_line",
    [
        "TimeoutError",
        "asyncio.exceptions.TimeoutError",
        "asyncio.TimeoutError",
        "concurrent.futures._base.TimeoutError",
        "builtins.TimeoutError",
    ],
)
def test_classify_bare_timeout_class_name_for_bounded_checkpoint_recovery(
    terminal_line: str,
) -> None:
    # CPython prints an argument-less exception as the bare class name, no
    # colon: exactly what live Bauxum/atom_outline died with on 2026-09-04
    # after the provider tree exhausted itself (filed ``unknown`` until now).
    cause = worker._classify_failure_cause(
        [
            "  File \"/usr/local/lib/python3.12/asyncio/timeouts.py\", line 115, in __aexit__",
            "    raise TimeoutError from exc_val",
            terminal_line,
        ],
        1,
    )

    assert cause == "provider_transport_timeout"
    assert worker._AUTOMATIC_CHECKPOINT_RETRY_LIMITS["provider_transport_timeout"] >= 1


def test_bare_timeout_match_needs_its_own_line() -> None:
    # A message that merely mentions the word is not the terminal line.
    cause = worker._classify_failure_cause(
        ["RuntimeError: wrapped TimeoutError inside a longer message"],
        1,
    )

    assert cause != "provider_transport_timeout"


def test_story_atom_status_error_survives_verbose_trace_tail(
    monkeypatch, tmp_path: Path
) -> None:
    sandbox = tmp_path / "story_atom" / "sw_short"
    sandbox.mkdir(parents=True)
    (sandbox / "status.json").write_text(
        '{"status":"failed","error":"TimeoutError: "}', encoding="utf-8"
    )
    monkeypatch.setattr(
        "pipeline.storyatom.v15_graph.find_sandbox_dir",
        lambda _project_dir: sandbox,
    )

    line = worker._story_atom_status_failure_line(tmp_path)

    assert line == "storyatom_status_error: TimeoutError:"
    assert (
        worker._classify_failure_cause([], 1, [line])
        == "provider_transport_timeout"
    )


def test_classify_structured_status_timeout_for_checkpoint_recovery() -> None:
    cause = worker._classify_failure_cause(
        [],
        1,
        ['{"status":"failed","error":"TimeoutError: "}'],
    )

    assert cause == "provider_transport_timeout"


def test_file_lock_timeout_is_not_mislabeled_as_provider_transport() -> None:
    cause = worker._classify_failure_cause(
        ["TimeoutError: Timed out locking C:\\\\tmp\\\\project.lock"],
        1,
    )

    assert cause != "provider_transport_timeout"


def test_classify_supabase_read_timeout_before_generic_provider_timeout() -> None:
    cause = worker._classify_failure_cause(
        ["httpx.ReadTimeout: GET https://example.supabase.co/rest/v1/jobs"],
        1,
    )

    assert cause == "supabase_timeout"


def test_missing_media_authorization_beats_stale_provider_transient_marker() -> None:
    cause = worker._classify_failure_cause(
        [
            "Replicate is experiencing high demand. Please try again later.",
            "pipeline.media.billing.MediaItemBillingError: media execution "
            "authorization missing: stage=clips revision=sha256:next",
        ],
        1,
        [],
    )

    assert cause == "media_authorization_missing"


def test_director_binding_refusal_is_not_unknown() -> None:
    cause = worker._classify_failure_cause(
        [], 1,
        ["FAIL: director_binding_required: frame/video production must execute "
         "through a validated ms.director production run"],
    )
    assert cause == "director_binding_required"


def test_classify_dialogue_check_failed_before_xai() -> None:
    cause = worker._classify_failure_cause(
        ["xai_client"],
        1,
        [
            "clip_scene_0003_0002 (clip): RuntimeError: "
            "dialogue_check_failed: see transcript audit"
        ],
    )
    assert cause == "dialogue_check_failed"


def test_orphaned_generating_row_is_repairable_for_package_wait() -> None:
    now = datetime.now(timezone.utc)
    row = {
        "status": "error",
        "attempt_count": 1,
        "updated_at": (now - timedelta(seconds=900)).isoformat(),
        "payload": {"failure_cause": "waiting_for_story_atom"},
        "message": "waiting_for_story_atom (package is not provider_ready)",
    }
    assert worker._orphaned_generating_row_is_repairable(row, now=now)


def test_orphaned_generating_row_skips_user_stop_and_dead_letter() -> None:
    now = datetime.now(timezone.utc)
    stale = (now - timedelta(seconds=900)).isoformat()
    assert not worker._orphaned_generating_row_is_repairable(
        {
            "status": "error",
            "attempt_count": 1,
            "updated_at": stale,
            "payload": {"failure_cause": "waiting_for_story_atom"},
            "message": "Stopped by user",
        },
        now=now,
    )
    assert not worker._orphaned_generating_row_is_repairable(
        {
            "status": "error",
            "attempt_count": 1,
            "updated_at": stale,
            "payload": {
                "failure_cause": "waiting_for_story_atom",
                "dead_lettered": True,
            },
            "message": "waiting_for_story_atom",
        },
        now=now,
    )


@pytest.mark.asyncio
async def test_repair_orphaned_generating_jobs_requeues_timing_fence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = datetime.now(timezone.utc)
    row = {
        "project_id": "the_orchids_gambit",
        "job_key": "frame_generation",
        "status": "error",
        "progress": 50,
        "attempt_count": 1,
        "updated_at": (now - timedelta(seconds=900)).isoformat(),
        "payload": {
            "failure_cause": "waiting_for_story_atom",
            "worker_origin": "railway-prod",
            "mediaOnly": True,
            "media_only": True,
        },
        "message": "waiting_for_story_atom (package is not provider_ready)",
        "target_phase": 5,
        "active_phase": 5,
    }

    class _Persistence:
        def __init__(self) -> None:
            self.updates: list[dict] = []

        async def select_rows(self, table, *, columns=None, filters=None):
            if table == "user_projects":
                return [{"id": "the_orchids_gambit", "status": "generating_frames"}]
            if table == worker.MORPHEUSWIRE_PIPELINE_JOBS_TABLE:
                if filters and str(filters.get("status") or "").startswith("in."):
                    return []
                return [row]
            return []

        async def update_pipeline_job(self, **kwargs):
            self.updates.append(kwargs)
            return kwargs

        async def append_pipeline_event(self, **kwargs):
            return None

    persistence = _Persistence()
    monkeypatch.setattr(worker, "WORKER_ORIGIN", "railway-prod")
    monkeypatch.setattr(worker, "WORKER_NAME", "worker-test")
    repaired = await worker.repair_orphaned_generating_jobs(persistence)
    assert repaired == 1
    assert persistence.updates[0]["status"] == "queued"
    assert persistence.updates[0]["job_key"] == "frame_generation"
    assert persistence.updates[0]["payload"]["orphanGeneratingRepairCount"] == 1
    assert persistence.updates[0]["payload"]["mediaOnly"] is False
    assert persistence.updates[0]["payload"]["media_only"] is False
    assert persistence.updates[0]["payload"]["phase5RecoveryRoute"] == "authoring_contract_then_media"
    assert "timing fence" in persistence.updates[0]["message"]


@pytest.mark.asyncio
async def test_repair_orphaned_generating_jobs_requeues_provider_transient_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = datetime.now(timezone.utc)
    started = (now - timedelta(seconds=120)).isoformat()
    row = {
        "project_id": "strangers_night",
        "job_key": "reference_build",
        "status": "error",
        "progress": 92,
        "attempt_count": 1,
        "updated_at": (now - timedelta(seconds=80)).isoformat(),
        "payload": {
            "failure_cause": "provider_transient",
            "replicateRetryWindowStartedAt": started,
            "replicateRetryAttempt": 1,
            "failedItemIds": ["pkg_xtr_ernie_freeman"],
            "worker_origin": "railway-prod",
        },
        "message": "Things are busy right now. Retrying leftover references shortly.",
        "target_phase": 4,
        "active_phase": 4,
    }

    class _Persistence:
        def __init__(self) -> None:
            self.updates: list[dict] = []

        async def select_rows(self, table, *, columns=None, filters=None):
            if table == "user_projects":
                return [{"id": "strangers_night", "status": "generating_references"}]
            if table == worker.MORPHEUSWIRE_PIPELINE_JOBS_TABLE:
                if filters and str(filters.get("status") or "").startswith("in."):
                    return []
                return [row]
            return []

        async def update_pipeline_job(self, **kwargs):
            self.updates.append(kwargs)
            return kwargs

        async def append_pipeline_event(self, **kwargs):
            return None

    persistence = _Persistence()
    monkeypatch.setattr(worker, "WORKER_ORIGIN", "railway-prod")
    monkeypatch.setattr(worker, "WORKER_NAME", "worker-test")
    repaired = await worker.repair_orphaned_generating_jobs(persistence)
    assert repaired == 1
    assert persistence.updates[0]["status"] == "queued"
    assert "leftover" in persistence.updates[0]["message"].lower()
    assert persistence.updates[0]["payload"]["failedItemIds"] == ["pkg_xtr_ernie_freeman"]
    assert "orphanGeneratingRepairCount" not in persistence.updates[0]["payload"]


def test_orphaned_generating_skips_capped_provider_transient_window() -> None:
    now = datetime.now(timezone.utc)
    row = {
        "status": "error",
        "attempt_count": 1,
        "updated_at": (now - timedelta(seconds=80)).isoformat(),
        "payload": {
            "failure_cause": "provider_transient",
            "replicateRetryWindowStartedAt": (now - timedelta(seconds=120)).isoformat(),
            "replicateRetryAttempt": 6,
        },
        "message": "Things are busy right now. Try again in a minute.",
    }
    assert not worker._orphaned_generating_row_is_repairable(row, now=now)


def test_orphaned_generating_skips_generic_replicate_api() -> None:
    now = datetime.now(timezone.utc)
    row = {
        "status": "error",
        "attempt_count": 1,
        "updated_at": (now - timedelta(seconds=900)).isoformat(),
        "payload": {"failure_cause": "replicate_api"},
        "message": "replicate.exceptions.ReplicateError: prediction failed",
    }
    assert not worker._orphaned_generating_row_is_repairable(row, now=now)
    summary = worker._last_stderr_line_summary(
        ["}"],
        [
            "storyatom_package_incomplete: Story Atom package revision "
            "sha256:abc declares 1 unresolved handoff gap(s)"
        ],
    )
    assert "storyatom_package_incomplete" in summary


def test_last_stderr_line_summary_prefers_fail_prefix_from_stdout() -> None:
    summary = worker._last_stderr_line_summary(
        ["  some noisy stderr frame"],
        ["FAIL: Hermetic Manifest output failed the manifest syntax gate"],
    )

    assert summary == "FAIL: Hermetic Manifest output failed the manifest syntax gate"


def test_worker_runtime_breaker_state_tracks_claim_loop_liveness(monkeypatch) -> None:
    """The 'worker' heartbeat row must reflect the claim loop's own Supabase
    liveness, not the Replicate breaker it used to proxy (a worker wedged on
    Supabase reported breaker_state='closed' as long as Replicate was fine).
    """
    import time as time_module

    now = time_module.monotonic()
    monkeypatch.setitem(worker._WORKER_RUNTIME_STATUS, "last_loop_tick", now)
    monkeypatch.setitem(worker._WORKER_RUNTIME_STATUS, "consecutive_supabase_failures", 0)

    assert worker._worker_runtime_breaker_state(now=now) == "closed"
    assert worker._WORKER_RUNTIME_BREAKER.state == "closed"

    # A failed Supabase op degrades to half_open; the threshold opens it.
    monkeypatch.setitem(worker._WORKER_RUNTIME_STATUS, "consecutive_supabase_failures", 1)
    assert worker._worker_runtime_breaker_state(now=now) == "half_open"

    monkeypatch.setitem(
        worker._WORKER_RUNTIME_STATUS,
        "consecutive_supabase_failures",
        float(worker._WORKER_RUNTIME_OPEN_AFTER_FAILURES),
    )
    assert worker._worker_runtime_breaker_state(now=now) == "open"

    # A success resets the ladder.
    monkeypatch.setitem(worker._WORKER_RUNTIME_STATUS, "consecutive_supabase_failures", 5)
    worker._note_worker_supabase_ok()
    assert worker._worker_runtime_breaker_state(now=now) == "closed"

    # A claim loop that stopped ticking is open regardless of failure count.
    stalled_now = now + worker._WORKER_RUNTIME_STALL_SECONDS + 1.0
    assert worker._worker_runtime_breaker_state(now=stalled_now) == "open"


@pytest.mark.asyncio
async def test_worker_heartbeat_publishes_runtime_breaker_state(monkeypatch) -> None:
    from pipeline.rep_health_coordinator import publish_health_signal

    class FakePersistence:
        enabled = True

        def __init__(self) -> None:
            self.upserts: list[dict] = []

        async def upsert_rows(self, table, payload, on_conflict=None):
            self.upserts.append({"table": table, "payload": payload, "on_conflict": on_conflict})

    import time as time_module

    monkeypatch.setitem(
        worker._WORKER_RUNTIME_STATUS, "last_loop_tick", time_module.monotonic()
    )
    monkeypatch.setitem(worker._WORKER_RUNTIME_STATUS, "consecutive_supabase_failures", 99)

    persistence = FakePersistence()
    await publish_health_signal(
        persistence,
        "worker:test",
        "worker",
        worker._WORKER_RUNTIME_BREAKER,
        {"error_rate_60s": 0.0},
    )

    assert len(persistence.upserts) == 1
    row = persistence.upserts[0]["payload"]
    assert row["service_name"] == "worker"
    assert row["breaker_state"] == "open"


@pytest.mark.asyncio
async def test_downstream_health_publishes_replicate_and_xai_rows() -> None:
    """LLM-provider degradation must be visible: the worker publishes the
    process-wide 'xai.chat' breaker as a service_name='xai' row alongside
    the Replicate row.
    """

    class FakePersistence:
        enabled = True

        def __init__(self) -> None:
            self.upserts: list[dict] = []

        async def upsert_rows(self, table, payload, on_conflict=None):
            self.upserts.append({"table": table, "payload": payload, "on_conflict": on_conflict})

        async def select_rows(self, table, columns=None, filters=None):
            return []

    persistence = FakePersistence()
    await worker._publish_downstream_health_signals(persistence)

    services = [entry["payload"]["service_name"] for entry in persistence.upserts]
    assert services == ["replicate", "xai"]
    assert all(entry["table"] == "worker_health_signals" for entry in persistence.upserts)
    assert all(
        entry["on_conflict"] == "worker_name,service_name" for entry in persistence.upserts
    )


def test_worker_xai_breaker_is_the_shared_chat_singleton() -> None:
    """The published xai row must reflect the breaker instance the LLM
    client actually guards its calls with. Resolved live from the registry
    (not pinned at import) so the identity holds even after suites that
    clear the process-wide registry (tests/test_core_circuit_breaker.py).
    """
    from core.circuit_breaker import get_breaker

    assert worker._get_xai_breaker() is get_breaker("xai.chat")
    assert worker._get_xai_breaker().name == "xai.chat"


@pytest.mark.asyncio
async def test_completion_listing_publishes_before_terminal_fence_release(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []

    async def heartbeat(*_args, **_kwargs):
        events.append("heartbeat")
        return True

    async def sync_listing(*_args, **_kwargs):
        events.append("listing")
        return {"status": "timeline_review", "progress": 75}

    async def terminal_transition(*_args, **kwargs):
        assert kwargs["status"] == "complete"
        events.append("terminal_release")
        return True

    monkeypatch.setattr(worker, "_heartbeat_claimed_job", heartbeat)
    monkeypatch.setattr(worker, "_sync_completed_project_listing", sync_listing)
    monkeypatch.setattr(worker, "_transition_claimed_job", terminal_transition)

    fields = await worker._publish_completed_job_while_owned(
        object(),
        {"project_fence_token": "fence-a", "project_fence_version": 7},
        project_id="project-a",
        job_key="frame_generation",
        target_phase=5,
        project_dir=tmp_path,
        payload={"currentAuthoringRevision": "revision-a"},
    )

    assert fields == {"status": "timeline_review", "progress": 75}
    assert events == ["heartbeat", "listing", "terminal_release"]


class _RevisionHandoffPersistence:
    def __init__(
        self,
        hold_revision: str | None,
        *,
        hold_estimated_cost_usd: float = 2.0,
    ) -> None:
        self.hold_revision = hold_revision
        self.hold_estimated_cost_usd = hold_estimated_cost_usd
        self.replans: list[dict] = []
        self.authorizations: list[dict] = []

    async def select_rows(self, _table, *, columns, filters):
        if _table == "morpheuswire_media_item_charges":
            return []
        return [
            {
                "id": "00000000-0000-0000-0000-000000000101",
                "pipeline_job_id": "project-a:frame_generation",
                "status": "held",
                "authoring_revision": self.hold_revision,
                "estimated_cost_usd": self.hold_estimated_cost_usd,
                "actual_cost_usd": 0.0,
                "settled_credits": None,
            }
        ]

    async def upsert_rows(self, _table, row, *, on_conflict):
        self.authorizations.append(dict(row))
        return [row]

    async def update_pipeline_job_if_owned(self, **_kwargs):
        return True

    async def sync_project_tree(self, _project_dir, **kwargs):
        await kwargs["heartbeat"]({"synced": 1, "total": 1})
        return {"synced": 1, "total": 1}

    async def replan_pipeline_job_revision_if_owned(self, **kwargs):
        self.replans.append(dict(kwargs))
        return True


def _revision_handoff_job(binding_mode: str) -> dict:
    return {
        "project_id": "project-a",
        "job_key": "frame_generation",
        "worker_name": worker.WORKER_NAME,
        "project_fence_token": "00000000-0000-0000-0000-000000000201",
        "project_fence_version": 7,
        "payload": {
            "authoringSpendBinding": binding_mode,
            "expected_authoring_revision": "rev-a",
            "economy_hold_id": "00000000-0000-0000-0000-000000000101",
        },
    }


def _patch_revision_handoff_planner(
    monkeypatch: pytest.MonkeyPatch,
    *,
    current_revision: str,
):
    from pipeline.ensemble import spend
    from pipeline.media import items
    from pipeline.storyatom import adapter

    plan = SimpleNamespace(
        stage="frames",
        authoring_revision=current_revision,
        estimated_max_usd=1.25,
    )
    monkeypatch.setattr(adapter, "current_authoring_revision", lambda *_args: current_revision)
    monkeypatch.setattr(
        items,
        "paid_stage_scopes_for_job",
        lambda *_args, **_kwargs: (("frames", None),),
    )
    monkeypatch.setattr(spend, "stage_spend_required", lambda *_args, **_kwargs: True)
    monkeypatch.setattr(spend, "build_spend_plan", lambda *_args, **_kwargs: plan)
    monkeypatch.setattr(
        spend,
        "authorization_database_row",
        lambda record: {"id": record["authorizationId"]},
    )
    return spend


@pytest.mark.asyncio
async def test_normal_unchanged_revision_binds_unbound_hold_and_queues_media_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spend = _patch_revision_handoff_planner(
        monkeypatch, current_revision="rev-a"
    )
    ordinary_calls: list[str] = []
    monkeypatch.setattr(
        spend,
        "bind_spend_authorization_from_gate_approval",
        lambda _project_dir, plan: ordinary_calls.append(plan.authoring_revision)
        or {"authorizationId": "auth-a"},
    )
    monkeypatch.setattr(
        spend,
        "bind_spend_authorization_for_authoring_transition",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("A -> A uses the ordinary one-time voucher binder")
        ),
    )
    persistence = _RevisionHandoffPersistence(None)

    result = await worker._replan_fenced_authoring_transition(
        persistence,
        _revision_handoff_job("deferred"),
        project_dir=tmp_path,
        project_id="project-a",
        job_key="frame_generation",
        target_phase=5,
        progress=40,
        expected_authoring_revision="rev-a",
        economy_hold_id="00000000-0000-0000-0000-000000000101",
        stderr_tail=[],
        stdout_tail=["AUTHORING_REVISION_TRANSITION old=rev-a new=rev-a"],
    )

    assert result and result["output_authoring_revision"] == "rev-a"
    assert ordinary_calls == ["rev-a"]
    assert persistence.replans[0]["old_authoring_revision"] == "rev-a"
    assert persistence.replans[0]["new_authoring_revision"] == "rev-a"
    assert persistence.replans[0]["payload"]["mediaOnly"] is True


@pytest.mark.asyncio
async def test_normal_revision_change_binds_unbound_voucher_then_requeues_b(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spend = _patch_revision_handoff_planner(
        monkeypatch, current_revision="rev-b"
    )
    transition_calls: list[tuple[str, str]] = []

    def bind_transition(_project_dir, _plan, **kwargs):
        transition_calls.append(
            (
                kwargs["input_authoring_revision"],
                kwargs["output_authoring_revision"],
            )
        )
        return {"authorizationId": "auth-b"}

    monkeypatch.setattr(
        spend, "bind_spend_authorization_for_authoring_transition", bind_transition
    )
    monkeypatch.setattr(
        spend,
        "bind_spend_authorization_from_gate_approval",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("A -> B requires the transition binder")
        ),
    )
    persistence = _RevisionHandoffPersistence(None)

    handoff_job = _revision_handoff_job("deferred")
    handoff_job["payload"].update(
        {
            "failure_cause": "provider_failure",
            "failure_detail": "Traceback /private/path token=secret",
            "failedItems": [{"id": "frame-old"}],
            "failed_items": [{"id": "frame-older"}],
            "failedCount": 2,
            "failed_count": 2,
            "retryTargets": ["frame-old"],
            "retry_targets": ["frame-older"],
            "failed_items_summary": "private failure details",
        }
    )
    result = await worker._replan_fenced_authoring_transition(
        persistence,
        handoff_job,
        project_dir=tmp_path,
        project_id="project-a",
        job_key="frame_generation",
        target_phase=5,
        progress=40,
        expected_authoring_revision="rev-a",
        economy_hold_id="00000000-0000-0000-0000-000000000101",
        stderr_tail=[],
        stdout_tail=["AUTHORING_REVISION_TRANSITION old=rev-a new=rev-b"],
    )

    assert result and result["output_authoring_revision"] == "rev-b"
    assert transition_calls == [("rev-a", "rev-b")]
    assert persistence.replans[0]["new_authoring_revision"] == "rev-b"
    replan_payload = persistence.replans[0]["payload"]
    assert replan_payload["expectedAuthoringRevision"] == "rev-b"
    assert replan_payload["authoringRevisionTransition"] == {
        "input": "rev-a",
        "output": "rev-b",
    }
    assert replan_payload["authoring_revision_transition"] == {
        "input": "rev-a",
        "output": "rev-b",
    }
    for stale_key in (
        "failure_cause",
        "failure_detail",
        "failedItems",
        "failed_items",
        "failedCount",
        "failed_count",
        "retryTargets",
        "retry_targets",
        "failed_items_summary",
    ):
        assert stale_key not in replan_payload


@pytest.mark.asyncio
async def test_an_undersized_voucher_declines_by_name_instead_of_silently(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A voucher sized on A can be short of B, and the decline must say so.

    Live 2026-08-21, project the_last_signal_24f: frame_generation took out an
    unbound $1.156 hold against revision 28958c, authored its way to 396f1c,
    and the replan re-derived $1.224 from the new revision. $1.156 < $1.224, so
    the transition was refused -- correctly, since the voucher is not authority
    to spend more -- but it refused with a bare ``return None``. The job then
    hard-failed as ``authoring_revision_replan_required`` and sat there until
    someone pressed Retry, and the released hold booked a platform loss. The
    guard has to name itself so the next one is one query, not a forensic dig.
    """
    _patch_revision_handoff_planner(monkeypatch, current_revision="rev-b")
    events: list[tuple[str, dict]] = []
    monkeypatch.setattr(
        worker,
        "log_event",
        lambda _logger, _level, event, **fields: events.append((event, fields)),
    )
    # Plan requires 1.25; the voucher was sized on rev-a and only covers 1.10.
    persistence = _RevisionHandoffPersistence(None, hold_estimated_cost_usd=1.10)

    result = await worker._replan_fenced_authoring_transition(
        persistence,
        _revision_handoff_job("deferred"),
        project_dir=tmp_path,
        project_id="project-a",
        job_key="frame_generation",
        target_phase=5,
        progress=40,
        expected_authoring_revision="rev-a",
        economy_hold_id="00000000-0000-0000-0000-000000000101",
        stderr_tail=[],
        stdout_tail=["AUTHORING_REVISION_TRANSITION old=rev-a new=rev-b"],
    )

    assert result is None
    assert persistence.replans == []
    declines = [
        fields
        for event, fields in events
        if event == "worker_authoring_revision_auto_replan_declined"
    ]
    assert len(declines) == 1
    assert declines[0]["guard"] == "hold_too_small_for_the_new_revision"
    assert declines[0]["hold_estimated_usd"] == 1.1
    assert declines[0]["required_max_usd"] == 1.25
    assert declines[0]["shortfall_usd"] == 0.15


@pytest.mark.asyncio
async def test_a_missing_transition_marker_declines_by_name(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The earliest guard is also the least obvious one to diagnose blind."""
    events: list[tuple[str, dict]] = []
    monkeypatch.setattr(
        worker,
        "log_event",
        lambda _logger, _level, event, **fields: events.append((event, fields)),
    )
    persistence = _RevisionHandoffPersistence(None)

    result = await worker._replan_fenced_authoring_transition(
        persistence,
        _revision_handoff_job("deferred"),
        project_dir=tmp_path,
        project_id="project-a",
        job_key="frame_generation",
        target_phase=5,
        progress=40,
        expected_authoring_revision="rev-a",
        economy_hold_id="00000000-0000-0000-0000-000000000101",
        stderr_tail=[],
        stdout_tail=["nothing the transition regex will match"],
    )

    assert result is None
    assert [
        fields["guard"]
        for event, fields in events
        if event == "worker_authoring_revision_auto_replan_declined"
    ] == ["transition_marker_absent"]


@pytest.mark.asyncio
async def test_bound_retry_cannot_roll_authority_from_a_to_b(tmp_path: Path) -> None:
    persistence = _RevisionHandoffPersistence("rev-a")

    result = await worker._replan_fenced_authoring_transition(
        persistence,
        _revision_handoff_job("bound"),
        project_dir=tmp_path,
        project_id="project-a",
        job_key="frame_generation",
        target_phase=5,
        progress=40,
        expected_authoring_revision="rev-a",
        economy_hold_id="00000000-0000-0000-0000-000000000101",
        stderr_tail=[],
        stdout_tail=["AUTHORING_REVISION_TRANSITION old=rev-a new=rev-b"],
    )

    assert result is None
    assert persistence.replans == []
    assert persistence.authorizations == []


@pytest.mark.asyncio
async def test_unspent_postpaid_recovery_rebinds_a_to_b(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_MEDIA_BILLING_MODE", "per_item")
    spend = _patch_revision_handoff_planner(monkeypatch, current_revision="rev-b")
    monkeypatch.setattr(
        spend,
        "bind_spend_authorization_from_gate_approval",
        lambda _project_dir, _plan: {"authorizationId": "auth-b"},
    )
    persistence = _RevisionHandoffPersistence(None)
    job = _revision_handoff_job("bound")
    job["payload"].pop("economy_hold_id", None)

    result = await worker._replan_fenced_authoring_transition(
        persistence,
        job,
        project_dir=tmp_path,
        project_id="project-a",
        job_key="frame_generation",
        target_phase=5,
        progress=40,
        expected_authoring_revision="rev-a",
        economy_hold_id="",
        stderr_tail=[],
        stdout_tail=["AUTHORING_REVISION_TRANSITION old=rev-a new=rev-b"],
    )

    assert result and result["output_authoring_revision"] == "rev-b"
    assert persistence.replans[0]["payload"]["expectedAuthoringRevision"] == "rev-b"


def test_classify_story_atom_exit_2_problem_as_authoring_problem() -> None:
    """Story Atom exit 2 with ``problem [agent]`` lines is needs-input, never unknown.

    Live 0901 Atmosphere Presence Proof: ``Pipeline job failed (exit 2, unknown)``
    while the vendor had printed exactly what was wrong (states_agent had no
    cast_ to fan out over). docs/01-architecture/Reliability Contract.md rule 4.
    """
    stdout = [
        "4 waves - 73 writes",
        "  problem [states_agent] states_agent fans out one call per cast_ and "
        "nothing is declared in cast_. No calls were made.",
        "  detail  run_report.json",
        "Packaged sw_lg_example - all media",
    ]
    stderr = [
        '{"level": "WARNING", "message": "usage_pricing_miss provider=xai model=grok-4.6"}',
    ]
    assert worker._classify_failure_cause(stderr, 2, stdout) == "storyatom_authoring_problem"
    problems = worker._story_atom_problem_lines(stderr, stdout)
    assert len(problems) == 1
    assert problems[0].startswith("problem [states_agent]")
    assert "nothing is declared in cast_" in problems[0]
    # The same text at any other exit code is not a vendor problem stop.
    assert worker._classify_failure_cause(stderr, 1, stdout) == "unknown"
    # An argparse usage error is exit 2 without problem lines and stays distinct.
    assert worker._classify_failure_cause(["usage: storyatom run [-h]"], 2, []) == "unknown"


def test_classify_authoring_incomplete_viewer_as_first_class_cause() -> None:
    stderr = [
        "AuthoringWaveFailed: authoring_incomplete: wave 3.5: viewer_agent:main; "
        "Story Atom must complete these exact subjects before downstream authorship "
        "or production. Authored output is preserved; no automatic extra call was purchased."
    ]
    assert worker._classify_failure_cause(stderr, 2, []) == "storyatom_authoring_incomplete"
    detail = worker._story_atom_authoring_incomplete_detail(stderr, [])
    assert detail == {"wave": "3.5", "agent": "viewer_agent", "subject": "main"}
    # Same text at a crash exit stays out of this bucket.
    assert worker._classify_failure_cause(stderr, 1, []) == "unknown"


def test_preserved_source_extent_refusal_keeps_its_first_boundary(tmp_path, monkeypatch) -> None:
    from pipeline.storyatom import v15_graph

    monkeypatch.setattr(v15_graph, "find_sandbox_dir", lambda _project: tmp_path)
    (tmp_path / "run_report.json").write_text(json.dumps({"waves": [{
        "wave": "2.7", "agents": [{"agent": "choreography_agent", "by_call": [{
            "target": None, "blocking_problems": [
                "choreography_agent: cho_0001 — SOURCE_EXTENT_BOUNDS at /nodes/cho_0001/extent: out of range"
            ]
        }]}]
    }]}), encoding="utf-8")
    finding = worker._story_atom_source_extent_failure(tmp_path)
    assert finding == {"wave": "2.7", "agent": "choreography_agent", "subject": "main",
                       "code": "SOURCE_EXTENT_BOUNDS", "path": "/nodes/cho_0001/extent"}
    stderr = ["AuthoringWaveFailed: authoring_incomplete: wave 2.7: choreography_agent:main"]
    assert worker._classify_failure_cause(stderr, 2, [finding["code"]]) == "storyatom_source_extent_invalid"
    assert worker._classify_failure_cause(stderr, 1, [finding["code"]]) == "unknown"


def test_preserved_page_edge_span_refusal_is_not_generic_authoring(tmp_path, monkeypatch) -> None:
    from pipeline.storyatom import v15_graph

    monkeypatch.setattr(v15_graph, "find_sandbox_dir", lambda _project: tmp_path)
    (tmp_path / "run_report.json").write_text(json.dumps({"waves": [{
        "wave": "4", "agents": [{"agent": "page_agent", "by_call": [{
            "target": None, "blocking_problems": [
                "page_agent: edges[0] carries invalid span ['r0001', 'r0001']; edge written without span"
            ]
        }]}]
    }]}), encoding="utf-8")
    finding = worker._story_atom_edge_span_failure(tmp_path)
    assert finding == {"wave": "4", "agent": "page_agent", "subject": "main",
                       "code": "SOURCE_EDGE_SPAN_INVALID", "path": "edges[0].span"}
    stderr = ["AuthoringWaveFailed: authoring_incomplete: wave 4: page_agent:main"]
    assert worker._classify_failure_cause(stderr, 2, [finding["code"]]) == "storyatom_edge_span_invalid"


def test_parse_marker_reads_clip_render_activity_counter() -> None:
    parsed = worker._parse_marker(
        "[ACTIVITY] kind=clip id=clip_scene_0003 action=render done=2 total=7"
    )

    assert parsed is not None
    marker_kind, fields = parsed
    assert marker_kind == "ACTIVITY"
    assert fields == {
        "kind": "clip",
        "id": "clip_scene_0003",
        "action": "render",
        "done": "2",
        "total": "7",
    }


async def test_clip_render_activity_marker_populates_current_activity() -> None:
    """Live 2026-09-01: video_generation ran 13 minutes with currentActivity
    null because no lane emitted a marker per clip.  The stdout stream is the
    only channel into ``JobProgressState``, so the whole path is exercised:
    ANSI-wrapped subprocess line -> marker parse -> payload snapshot."""
    import asyncio
    import logging

    state = worker.JobProgressState(target_phase=6)
    reader = asyncio.StreamReader()
    reader.feed_data(b"Rendering video clips...\n")
    reader.feed_data(
        b"\x1b[2m[ACTIVITY] kind=clip id=clip_scene_0003 action=render "
        b"done=2 total=7\x1b[0m\n"
    )
    reader.feed_eof()
    tail: list[str] = []

    await worker._stream_subprocess_output(
        reader,
        level=logging.INFO,
        event="worker_pipeline_stdout",
        project_id="proj",
        job_key="video_generation",
        progress_state=state,
        tail_buffer=tail,
    )

    activity = state.current_activity
    assert activity is not None
    assert (activity["kind"], activity["id"], activity["action"]) == (
        "clip",
        "clip_scene_0003",
        "render",
    )
    assert (activity["done"], activity["total"]) == (2, 7)
    assert activity["startedAt"]

    payload = state.snapshot_payload(target_phase=6)
    assert payload["currentActivity"]["done"] == 2
    assert payload["currentActivity"]["total"] == 7
    # Marker lines are structured progress, not log text: they must not reach
    # the stderr/stdout tail that a failure excerpt is built from.
    assert tail == ["Rendering video clips..."]

@pytest.mark.asyncio
@pytest.mark.parametrize('producer_status,resume_ready,expected', [
    ('complete', True, []),
    ('complete', False, ['current Story Atom fact references_complete is false']),
    ('running', True, ['reference_build status is running', 'current Story Atom fact references_complete is false']),
    ('error', True, ['reference_build status is error', 'current Story Atom fact references_complete is false']),
])
async def test_script_tail_resume_preserves_upstream_fences(tmp_path, monkeypatch, producer_status, resume_ready, expected):
    from types import SimpleNamespace
    monkeypatch.setattr('pipeline.storyatom.graph_handle.open_story_atom_graph',
                        lambda _: SimpleNamespace(ready=True, gate_facts=lambda: {'references_complete': False}))
    monkeypatch.setattr('pipeline.storyatom.adapter.script_tail_resume_ready', lambda _: resume_ready)
    persistence = _ProducerRows({'reference_build': producer_status})
    assert await worker._storyatom_job_prerequisite_issues(persistence, 'proj', 'script_generation', tmp_path) == expected
    assert persistence.updates == []
