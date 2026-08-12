from __future__ import annotations

import asyncio
import threading
import time

from web.sidecar_workspace_snapshot import WorkspaceSnapshotExecutor


def test_snapshot_build_runs_off_event_loop() -> None:
    async def exercise() -> None:
        executor = WorkspaceSnapshotExecutor()
        event_loop_thread = threading.get_ident()
        heartbeat = asyncio.Event()

        async def tick() -> None:
            await asyncio.sleep(0.01)
            heartbeat.set()

        def build(project_id: str, *, workers: dict[str, object]) -> dict[str, object]:
            assert threading.get_ident() != event_loop_thread
            time.sleep(0.05)
            return {"projectId": project_id, "workers": workers}

        result, _ = await asyncio.gather(
            executor.build(build, "project-1", workers={"active": []}),
            tick(),
        )

        assert heartbeat.is_set()
        assert result == {"projectId": "project-1", "workers": {"active": []}}

    asyncio.run(exercise())


def test_snapshot_builds_are_serialized() -> None:
    async def exercise() -> None:
        executor = WorkspaceSnapshotExecutor()
        state_lock = threading.Lock()
        active = 0
        peak_active = 0
        build_count = 0

        def build(project_id: str, *, workers: dict[str, object]) -> dict[str, object]:
            nonlocal active, peak_active, build_count
            with state_lock:
                active += 1
                peak_active = max(peak_active, active)
                build_count += 1
            time.sleep(0.02)
            with state_lock:
                active -= 1
            return {"projectId": project_id, "workers": workers}

        results = await asyncio.gather(
            executor.build(build, "project-1", workers={}),
            executor.build(build, "project-1", workers={}),
        )

        assert peak_active == 1
        assert build_count == 1
        assert [item["projectId"] for item in results] == ["project-1", "project-1"]

    asyncio.run(exercise())
