"""D-089: timeout must persist usage and a terminal Story Atom status.

These tests lock the Wire-side contract that the interknotted_ep1
``atom_outline`` fail (cid e5bc1695, SHA 6d188c5a) violated:

* ``load_usage`` reconciled 26 agent rows in memory and left
  ``usage.json`` at 0 calls.
* ``status.json`` stayed ``running`` after ``worker_job_failed``.
* The 1206s subprocess bound is an idle-since-progress budget (one
  transport tree + margin), not a wall clock on a progressing authoring
  plan.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from pipeline.ensemble.runner import EnsemblePipeline
from pipeline.storyatom import adapter as sa_adapter
from pipeline.storyatom.adapter import (
    STAGE1_PHASES,
    StoryAtomError,
    SubprocessStoryAtomEngine,
    mark_sandbox_status_terminal,
)
from pipeline.storyatom.observability import (
    TICKS_PER_USD,
    load_usage,
    persist_reconciled_usage,
    persist_storyatom_failure_artifacts,
)
from pipeline.storyatom.testing import FixtureStoryAtomEngine
from tests.test_storyatom_native_usage import (
    _call,
    _project,
    _write_agent_usage,
    _write_usage,
)
from tests.test_storyatom_runner_switch import _project as _ensemble_project


def test_load_usage_does_not_write_during_a_live_reconcile(tmp_path: Path) -> None:
    """Vendor ``_record_usage`` appends on success; a live read must not rewrite."""

    project, sandbox = _project(tmp_path)
    _write_usage(sandbox, [])
    _write_agent_usage(sandbox, _call(0))

    reconciled = load_usage(project)

    assert reconciled is not None
    assert reconciled["totals"]["calls"] == 1
    disk = json.loads((sandbox / "usage.json").read_text(encoding="utf-8"))
    assert disk["totals"]["calls"] == 0
    assert disk["calls"] == []


def test_persist_reconciled_usage_writes_agent_rows_when_aggregate_is_empty(
    tmp_path: Path,
) -> None:
    project, sandbox = _project(tmp_path)
    _write_usage(sandbox, [])
    _write_agent_usage(sandbox, _call(0), ticks=123_456_789)

    persisted = persist_reconciled_usage(project)

    assert persisted is not None
    assert persisted["totals"]["calls"] == 1
    disk = json.loads((sandbox / "usage.json").read_text(encoding="utf-8"))
    assert disk["totals"]["calls"] == 1
    assert disk["calls"][0]["provider_cost_ticks"] == 123_456_789
    assert disk["totals"]["total_cost_usd"] == pytest.approx(123_456_789 / TICKS_PER_USD)


def test_timeout_writes_terminal_status_and_persists_usage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project, sandbox = _project(tmp_path)
    _write_usage(sandbox, [])
    _write_agent_usage(sandbox, _call(0), ticks=111_000_000)
    (sandbox / "status.json").write_text(
        json.dumps(
            {
                "status": "running",
                "phase": "3",
                "updated_at": "2026-08-29T19:02:20+00:00",
            }
        ),
        encoding="utf-8",
    )
    vendor = tmp_path / "vendor"
    vendor.mkdir()
    engine = SubprocessStoryAtomEngine(timeout_seconds=17)
    monkeypatch.setattr(engine, "vendor_dir", lambda: vendor)

    def _timeout(*_args: object, **_kwargs: object) -> tuple[int, str, str]:
        raise subprocess.TimeoutExpired(
            cmd=["storyatom"],
            timeout=17,
            output="preserved stdout",
            stderr="preserved stderr",
        )

    monkeypatch.setattr(sa_adapter, "_spawn_streaming", _timeout)

    result = engine._invoke(
        ["run", "--project", "sa-a"],
        sandbox_root=project / "story_atom",
        project_id="sa-a",
        phases=("1", "2", "3"),
    )

    assert result.ok is False
    assert result.returncode == 124
    status = json.loads((sandbox / "status.json").read_text(encoding="utf-8"))
    assert status["status"] == "failed"
    assert "STORYATOM_SUBPROCESS_TIMEOUT" in str(status.get("error") or "")
    assert status["updated_at"] > "2026-08-29T19:02:20"
    disk = json.loads((sandbox / "usage.json").read_text(encoding="utf-8"))
    assert disk["totals"]["calls"] == 1


def test_mark_sandbox_status_terminal_does_not_clobber_completed(
    tmp_path: Path,
) -> None:
    sandbox = tmp_path / "sandbox"
    sandbox.mkdir()
    (sandbox / "status.json").write_text(
        json.dumps({"status": "completed", "phase": "3.5", "updated_at": "t0"}),
        encoding="utf-8",
    )

    marked = mark_sandbox_status_terminal(
        sandbox, error="STORYATOM_SUBPROCESS_TIMEOUT timeout_seconds=17"
    )

    assert marked["status"] == "completed"
    disk = json.loads((sandbox / "status.json").read_text(encoding="utf-8"))
    assert disk["status"] == "completed"


def test_spawn_streaming_times_out_without_agent_progress(tmp_path: Path) -> None:
    sandbox = tmp_path / "sandbox"
    sandbox.mkdir()
    script = tmp_path / "child.py"
    script.write_text("import time; time.sleep(2)\n", encoding="utf-8")

    with pytest.raises(subprocess.TimeoutExpired):
        sa_adapter._spawn_streaming(
            [sys.executable, str(script)],
            cwd=str(tmp_path),
            env=os.environ.copy(),
            timeout=0.35,
            progress_dir=sandbox,
        )


def test_spawn_streaming_resets_idle_deadline_on_agent_progress(
    tmp_path: Path,
) -> None:
    sandbox = tmp_path / "sandbox"
    agents = sandbox / "agents" / "wave_3" / "story"
    agents.mkdir(parents=True)
    script = tmp_path / "child.py"
    script.write_text("import time; time.sleep(0.75)\n", encoding="utf-8")

    def _write_progress() -> None:
        time.sleep(0.2)
        (agents / "main.usage.json").write_text("{}", encoding="utf-8")

    writer = threading.Thread(target=_write_progress)
    writer.start()
    started = time.monotonic()
    returncode, _out, _err = sa_adapter._spawn_streaming(
        [sys.executable, str(script)],
        cwd=str(tmp_path),
        env=os.environ.copy(),
        timeout=0.4,
        progress_dir=sandbox,
    )
    elapsed = time.monotonic() - started
    writer.join()

    assert returncode == 0
    assert elapsed >= 0.7


def test_stage1_failure_harvests_and_persists_reconciled_usage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _ensemble_project(tmp_path)
    recorded: list[str] = []
    monkeypatch.setattr(
        "pipeline.storyatom.observability._record_storyatom_billing_row",
        lambda _raw, *, identity, **_kwargs: recorded.append(identity),
    )

    class _FailingWithUsage(FixtureStoryAtomEngine):
        def run_waves(self, *, sandbox_root, project_id, waves, frame_budget=None):
            sandbox_dir = Path(sandbox_root).resolve() / project_id
            if set(waves) >= set(STAGE1_PHASES):
                _write_usage(sandbox_dir, [])
                _write_agent_usage(sandbox_dir, _call(0), ticks=222_000_000)
                (sandbox_dir / "status.json").write_text(
                    json.dumps({"status": "running", "phase": "3"}),
                    encoding="utf-8",
                )
                return self._result(
                    sandbox_dir,
                    project_id,
                    phases=tuple(waves),
                    ok=False,
                    stderr="STORYATOM_SUBPROCESS_TIMEOUT timeout_seconds=17 retryable=true",
                )
            return super().run_waves(
                sandbox_root=sandbox_root,
                project_id=project_id,
                waves=waves,
                frame_budget=frame_budget,
            )

    pipeline = EnsemblePipeline(project, storyatom_engine=_FailingWithUsage())
    pipeline.phase0_freeze_sources()

    with pytest.raises(StoryAtomError, match=r"stage 1 .*failed"):
        pipeline.phase1_outline()

    sandbox = project / "story_atom" / "blue_door_switch"
    disk = json.loads((sandbox / "usage.json").read_text(encoding="utf-8"))
    assert disk["totals"]["calls"] == 1
    assert recorded
    assert (project / "graph" / "narrative_graph.v5.json").exists() is False


def test_checkpoint_requeue_syncs_usage_and_status_with_retry_marker(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import asyncio

    import workers.supabase_pipeline_worker as worker

    monkeypatch.setattr(worker, "WORKER_SUPABASE_TRANSIENT_RETRIES", 1)

    class FakePersistence:
        def __init__(self) -> None:
            self.actions: list[tuple[str, str]] = []

        async def ensure_asset_synced(self, project_dir, rel_path, **kwargs):
            del project_dir, kwargs
            self.actions.append(("sync", rel_path))
            return {"logical_path": rel_path}

        async def update_pipeline_job(self, **kwargs):
            self.actions.append(("transition", kwargs["status"]))
            return kwargs

        async def append_pipeline_event(self, **kwargs):
            self.actions.append(("event", kwargs["event"]))

    sandbox = tmp_path / "story_atom" / "sa-a"
    sandbox.mkdir(parents=True)
    (sandbox / ".morpheuswire_retry_checkpoint.json").write_text(
        '{"remainingWaves":["3"]}', encoding="utf-8"
    )
    (sandbox / "usage.json").write_text('{"totals":{"calls":1}}', encoding="utf-8")
    (sandbox / "status.json").write_text('{"status":"failed"}', encoding="utf-8")
    persistence = FakePersistence()

    requeued = asyncio.run(
        worker._requeue_transient_supabase_job(
            persistence,
            {
                "project_id": "project_1",
                "job_key": "atom_outline",
                "target_phase": 1,
                "owner_user_id": "user_1",
                "owner_email": "tester@example.com",
            },
            project_id="project_1",
            job_key="atom_outline",
            target_phase=1,
            reason="storyatom_timeout",
            error_summary="deadline",
            project_dir=tmp_path,
        )
    )

    synced = {rel for action, rel in persistence.actions if action == "sync"}
    assert requeued
    assert "story_atom/sa-a/.morpheuswire_retry_checkpoint.json" in synced
    assert "story_atom/sa-a/usage.json" in synced
    assert "story_atom/sa-a/status.json" in synced


def test_worker_failure_artifacts_persist_usage_and_terminal_status(
    tmp_path: Path,
) -> None:
    project, sandbox = _project(tmp_path)
    _write_usage(sandbox, [])
    _write_agent_usage(sandbox, _call(0), ticks=333_000_000)
    (sandbox / "status.json").write_text(
        json.dumps({"status": "running", "phase": "3"}),
        encoding="utf-8",
    )

    persist_storyatom_failure_artifacts(
        project,
        error="STORYATOM_SUBPROCESS_TIMEOUT timeout_seconds=1206 retryable=true",
    )

    status = json.loads((sandbox / "status.json").read_text(encoding="utf-8"))
    usage = json.loads((sandbox / "usage.json").read_text(encoding="utf-8"))
    assert status["status"] == "failed"
    assert "STORYATOM_SUBPROCESS_TIMEOUT" in str(status.get("error") or "")
    assert usage["totals"]["calls"] == 1
