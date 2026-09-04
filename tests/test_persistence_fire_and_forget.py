"""The persistence fire-and-forget scheduler must actually run.

Commit cb8b7452 deleted the background-loop globals but left the functions
that used them, so every ``_fire_and_forget`` call raised ``NameError`` and
every caller swallowed it: graph snapshot, checkpoint and manifest syncs
never reached Supabase from async contexts (2026-09-04 Production Audit,
D-1). Every test here calls the real scheduler, unstubbed.
"""
from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
from typing import Any

import pytest

from persistence import runtime


@pytest.fixture(autouse=True)
def _not_shutting_down(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runtime, "_shutting_down", False)


def test_fire_and_forget_runs_inline_without_a_running_loop() -> None:
    ran: list[str] = []

    async def _work() -> None:
        ran.append("done")

    runtime._fire_and_forget(_work)

    assert ran == ["done"]


async def test_fire_and_forget_schedules_on_the_running_loop() -> None:
    ran: list[str] = []

    async def _work() -> None:
        ran.append("done")

    runtime._fire_and_forget(_work)
    assert ran == [], "must not run synchronously inside a running loop"

    await runtime.drain_background_persistence(timeout=2.0)

    assert ran == ["done"]
    assert not runtime._BACKGROUND_TASKS


async def test_fire_and_forget_logs_a_failed_task(caplog: pytest.LogCaptureFixture) -> None:
    async def _boom() -> None:
        raise RuntimeError("upload exploded")

    with caplog.at_level(logging.ERROR, logger="SupabasePersistence"):
        runtime._fire_and_forget(_boom)
        await runtime.drain_background_persistence(timeout=2.0)

    messages = [record.getMessage() for record in caplog.records]
    assert any("persistence_background_task_failed" in message for message in messages)
    assert any(record.exc_info for record in caplog.records)


def test_fire_and_forget_is_a_no_op_after_shutdown(monkeypatch: pytest.MonkeyPatch) -> None:
    ran: list[str] = []

    async def _work() -> None:
        ran.append("done")

    runtime.shutdown_persistence()
    runtime._fire_and_forget(_work)

    assert ran == []


class _RecordingPersistence:
    def __init__(self) -> None:
        self.synced: list[tuple[Path, str, Path]] = []

    async def ensure_asset_synced(
        self, project_dir: Path, rel: str, *, local_path: Path, **_: Any
    ) -> None:
        self.synced.append((project_dir, rel, local_path))


async def test_schedule_checkpoint_sync_reaches_persistence_unstubbed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = _RecordingPersistence()
    monkeypatch.setattr(runtime, "get_persistence_client", lambda *a, **k: fake)
    checkpoint = tmp_path / "logs" / "pipeline" / "phase_3_checkpoint.json"
    checkpoint.parent.mkdir(parents=True)
    checkpoint.write_text(json.dumps({"phase": 3}), encoding="utf-8")

    runtime.schedule_checkpoint_sync(tmp_path, phase_number=3)
    await runtime.drain_background_persistence(timeout=2.0)

    assert fake.synced == [(tmp_path, "logs/pipeline/phase_3_checkpoint.json", checkpoint)]


def test_schedule_checkpoint_sync_from_sync_code_reaches_persistence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = _RecordingPersistence()
    monkeypatch.setattr(runtime, "get_persistence_client", lambda *a, **k: fake)
    checkpoint = tmp_path / "logs" / "pipeline" / "phase_1_checkpoint.json"
    checkpoint.parent.mkdir(parents=True)
    checkpoint.write_text("{}", encoding="utf-8")

    runtime.schedule_checkpoint_sync(tmp_path, phase_number=1)

    assert fake.synced == [(tmp_path, "logs/pipeline/phase_1_checkpoint.json", checkpoint)]


async def test_drain_returns_when_nothing_is_pending() -> None:
    await asyncio.wait_for(runtime.drain_background_persistence(timeout=1.0), timeout=2.0)
