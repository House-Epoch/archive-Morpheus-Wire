"""Completion, lease liveness and cancellation ordering during worker teardown."""
import asyncio
import os
from pathlib import Path
import shutil
import subprocess
from unittest.mock import AsyncMock

import pytest

from workers.shutdown import finish_active_jobs


@pytest.mark.asyncio
async def test_drain_allows_paid_response_persistence_without_requeuing_completed_job():
    checkpoint = asyncio.Event()
    durable = {}
    async def paid_job():
        await checkpoint.wait()
        durable['response'] = 'saved-to-cloud'
    task = asyncio.create_task(paid_job())
    jobs = {task: {'id': 'paid'}}
    async def heartbeat():
        assert not task.cancelled()
        checkpoint.set()
    assert await finish_active_jobs(jobs, timeout_seconds=1, heartbeat=heartbeat) == []
    assert task.done() and not task.cancelled()
    assert durable['response'] == 'saved-to-cloud'


@pytest.mark.asyncio
async def test_deadline_returns_only_live_jobs_and_leaves_cancellation_to_claim_owner():
    blocked = asyncio.Event()
    finished = asyncio.create_task(asyncio.sleep(0))
    unfinished = asyncio.create_task(blocked.wait())
    await finished
    jobs = {finished: {'id': 'complete'}, unfinished: {'id': 'pending'}}
    heartbeat = AsyncMock()
    try:
        result = await finish_active_jobs(jobs, timeout_seconds=0.02, heartbeat=heartbeat)
        assert result == [{'id': 'pending'}]
        assert not unfinished.cancelled() and not unfinished.done()
        heartbeat.assert_awaited()
    finally:
        blocked.set()
        await unfinished


@pytest.mark.asyncio
async def test_heartbeat_timeout_and_completion_callback_cannot_resurrect_completed_claim():
    task = asyncio.create_task(asyncio.sleep(0))
    jobs = {task: {'id': 'complete'}}
    task.add_done_callback(lambda done: jobs.pop(done, None))
    heartbeat = AsyncMock(side_effect=TimeoutError)
    assert await finish_active_jobs(jobs, timeout_seconds=1, heartbeat=heartbeat) == []
    assert task.done() and not task.cancelled()


@pytest.mark.asyncio
async def test_empty_drain_has_no_heartbeat_or_wait():
    heartbeat = AsyncMock()
    assert await finish_active_jobs({}, timeout_seconds=600, heartbeat=heartbeat) == []
    heartbeat.assert_not_awaited()


def test_container_cleanup_keeps_sidecar_alive_until_worker_finishes(tmp_path):
    git_bash = Path('C:/Program Files/Git/bin/bash.exe')
    bash = str(git_bash) if os.name == 'nt' and git_bash.exists() else shutil.which('bash')
    if not bash:
        pytest.skip('Bash is required to exercise the container entrypoint')
    source = (Path(__file__).resolve().parents[1] / 'bin/start-service.sh').read_text(encoding='utf-8')
    cleanup = source[source.index('  cleanup_worker() {'):source.index('\n  trap cleanup_worker EXIT')]
    harness = r'''
set -eu
log_jsonl() { :; }
cancel_boot_watchdog() { :; }
stop_maintenance_loop() { :; }
bash -c 'trap '\''sleep .1; echo worker-finished >> "$EVENTS"; exit 0'\'' TERM; echo worker-ready >> "$EVENTS"; for ((i=0;i<100;i++)); do sleep .05; done' &
WORKER_PID=$!
bash -c 'trap '\''echo sidecar-stopped >> "$EVENTS"; exit 0'\'' TERM; echo sidecar-ready >> "$EVENTS"; for ((i=0;i<100;i++)); do sleep .05; done' &
SERVER_PID=$!
trap 'kill "$WORKER_PID" "$SERVER_PID" 2>/dev/null || true' EXIT
for ((i=0;i<100;i++)); do
  if [[ -f "$EVENTS" ]] && [[ $(wc -l < "$EVENTS") -ge 2 ]]; then break; fi
  sleep .02
done
''' + cleanup + '\ncleanup_worker\ncleanup_worker\n'
    events = tmp_path / 'events.txt'
    subprocess.run([bash, '-c', harness], env={**os.environ, 'EVENTS': events.as_posix()},
        capture_output=True, text=True, check=True, timeout=15)
    lines = events.read_text().splitlines()
    assert lines.count('worker-finished') == lines.count('sidecar-stopped') == 1
    assert lines.index('worker-finished') < lines.index('sidecar-stopped')
