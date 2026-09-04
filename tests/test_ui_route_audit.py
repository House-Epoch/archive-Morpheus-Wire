from __future__ import annotations

import asyncio
import threading
from pathlib import Path
from typing import Any

import pytest

from web.ui_route_audit import UiRouteAuditScheduler


class _Recorder:
    def __init__(self, *, fail: bool = False) -> None:
        self.appended: list[tuple[Path, dict[str, Any]]] = []
        self.reports: list[tuple[str, Path]] = []
        self.threads: set[int] = set()
        self.fail = fail

    def append_event(self, project_dir: Path, event: dict[str, Any]) -> None:
        self.threads.add(threading.get_ident())
        self.appended.append((project_dir, event))

    def write_report(self, project_id: str, project_dir: Path) -> Path:
        self.threads.add(threading.get_ident())
        if self.fail:
            raise RuntimeError("report build exploded")
        self.reports.append((project_id, project_dir))
        return project_dir / "report.json"


@pytest.mark.asyncio
async def test_events_are_persisted_off_the_loop_and_reports_coalesce(tmp_path: Path) -> None:
    recorder = _Recorder()
    scheduler = UiRouteAuditScheduler(
        append_event=recorder.append_event,
        write_report=recorder.write_report,
        debounce_seconds=0.05,
    )
    loop_thread = threading.get_ident()

    for index in range(5):
        scheduler.record(tmp_path, "project_1", {"path": f"/api/{index}", "method": "GET"})

    # record() never blocks: nothing has been persisted synchronously.
    assert recorder.appended == []
    assert scheduler.pending_count("project_1") == 5

    await scheduler.flush()

    assert [event["path"] for _, event in recorder.appended] == [f"/api/{i}" for i in range(5)]
    # A burst of five requests rebuilt the report once, not five times.
    assert recorder.reports == [("project_1", tmp_path)]
    assert loop_thread not in recorder.threads
    assert scheduler.pending_count("project_1") == 0


@pytest.mark.asyncio
async def test_events_arriving_during_a_drain_are_not_lost(tmp_path: Path) -> None:
    recorder = _Recorder()
    scheduler = UiRouteAuditScheduler(
        append_event=recorder.append_event,
        write_report=recorder.write_report,
        debounce_seconds=0.05,
    )
    scheduler.record(tmp_path, "project_1", {"path": "/first", "method": "GET"})
    await asyncio.sleep(0.01)  # the first drain is now inside its debounce
    scheduler.record(tmp_path, "project_1", {"path": "/second", "method": "GET"})
    await scheduler.flush()

    assert [event["path"] for _, event in recorder.appended] == ["/first", "/second"]
    assert len(recorder.reports) == 2


@pytest.mark.asyncio
async def test_a_report_failure_is_logged_and_never_raised(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    recorder = _Recorder(fail=True)
    scheduler = UiRouteAuditScheduler(
        append_event=recorder.append_event,
        write_report=recorder.write_report,
        debounce_seconds=0.0,
    )
    with caplog.at_level("WARNING", logger="HTTP"):
        scheduler.record(tmp_path, "project_1", {"path": "/boom", "method": "POST"})
        await scheduler.flush()

    assert [event["path"] for _, event in recorder.appended] == ["/boom"]
    assert any(record.__dict__.get("event") == "ui_route_audit_failed" for record in caplog.records)


def test_without_a_running_loop_the_recorder_persists_inline(tmp_path: Path) -> None:
    recorder = _Recorder()
    scheduler = UiRouteAuditScheduler(
        append_event=recorder.append_event,
        write_report=recorder.write_report,
    )
    scheduler.record(tmp_path, "project_1", {"path": "/sync", "method": "GET"})

    assert [event["path"] for _, event in recorder.appended] == ["/sync"]
    assert recorder.reports == [("project_1", tmp_path)]


def test_missing_project_is_ignored(tmp_path: Path) -> None:
    recorder = _Recorder()
    scheduler = UiRouteAuditScheduler(
        append_event=recorder.append_event,
        write_report=recorder.write_report,
    )
    scheduler.record(None, "project_1", {"path": "/x"})
    scheduler.record(tmp_path, "", {"path": "/x"})
    assert recorder.appended == []
