"""Gate-ready notifications: the waiting stamp, the reminder sweep, the clear on approval."""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

from core import email_notifications
from persistence.projects import Projects


class _FakePersistence:
    def __init__(self, rows: list[dict[str, Any]], profile_opt_in: bool | None = True) -> None:
        self.rows = rows
        self.profile_opt_in = profile_opt_in
        self.reminded: list[str] = []
        self.cleared: list[str] = []
        self.marked: list[str] = []

    async def list_gate_waiting_projects(self, *, limit: int = 500):
        return list(self.rows)

    async def select_rows(self, table, *, filters, columns="*"):
        assert table == "user_profiles"
        return [{"phase_complete_email_opt_in": self.profile_opt_in}]

    async def mark_gate_reminded(self, project_id, *, now=None):
        self.reminded.append(project_id)

    async def mark_gate_waiting(self, project_id, *, now=None):
        self.marked.append(project_id)

    async def clear_gate_waiting(self, project_id):
        self.cleared.append(project_id)

    async def update_user_project_checkpoint_state(self, project_id, approvals, *, current_gate):
        return None


@pytest.fixture
def deliveries(monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "test-key")
    monkeypatch.setattr(email_notifications, "_recent_sends", {})
    sent: list[dict[str, Any]] = []

    async def _deliver(*, to, subject, html, text):
        sent.append({"to": to, "subject": subject, "html": html, "text": text})
        return True

    async def _claim(kind, reference):
        return True

    monkeypatch.setattr(email_notifications, "_deliver", _deliver)
    monkeypatch.setattr(email_notifications, "_claim_cross_process", _claim)
    return sent


def _row(project_id: str, waited_days: float, last_reminded_days: float | None = None, **extra):
    now = datetime.now(timezone.utc)
    row = {
        "id": project_id,
        "name": f"Project {project_id}",
        "owner_user_id": "user-1",
        "owner_email": "owner@example.test",
        "gate_notify_opt_in": None,
        "gate_waiting_since": (now - timedelta(days=waited_days)).isoformat(),
        "gate_last_reminded_at": (
            (now - timedelta(days=last_reminded_days)).isoformat() if last_reminded_days is not None else None
        ),
    }
    row.update(extra)
    return row


def test_sweep_reminds_only_projects_that_waited_long_enough(deliveries):
    import workers.supabase_pipeline_worker as worker

    persistence = _FakePersistence([_row("due", 6), _row("fresh", 1), _row("nudged", 9, last_reminded_days=2)])

    sent = asyncio.run(worker._sweep_gate_reminders(persistence))

    assert sent == 1
    assert persistence.reminded == ["due"]
    assert deliveries[0]["to"] == "owner@example.test"
    assert deliveries[0]["subject"] == "Project due is waiting for you"
    assert "waiting 6 days" in deliveries[0]["text"]
    assert "https://app.morpheuswire.io/?project=due" in deliveries[0]["text"]
    assert "Review and continue" in deliveries[0]["html"]


def test_sweep_honours_the_project_bell_and_the_account_default(deliveries):
    import workers.supabase_pipeline_worker as worker

    off_on_project = _FakePersistence([_row("p", 7, gate_notify_opt_in=False)])
    assert asyncio.run(worker._sweep_gate_reminders(off_on_project)) == 0

    off_on_account = _FakePersistence([_row("p", 7)], profile_opt_in=False)
    assert asyncio.run(worker._sweep_gate_reminders(off_on_account)) == 0

    bell_overrides_account = _FakePersistence([_row("p", 7, gate_notify_opt_in=True)], profile_opt_in=False)
    assert asyncio.run(worker._sweep_gate_reminders(bell_overrides_account)) == 1
    assert deliveries and deliveries[-1]["to"] == "owner@example.test"


def test_sweep_is_a_no_op_without_the_provider(monkeypatch):
    import workers.supabase_pipeline_worker as worker

    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    persistence = _FakePersistence([_row("due", 6)])
    assert asyncio.run(worker._sweep_gate_reminders(persistence)) == 0
    assert persistence.reminded == []


def test_reminder_email_sends_once_per_project_per_day(deliveries):
    kwargs = dict(
        to="owner@example.test",
        project_id="p1",
        project_name="Balloon Kitten",
        waiting_since=(datetime.now(timezone.utc) - timedelta(days=5)).isoformat(),
    )
    assert asyncio.run(email_notifications.send_gate_reminder_email(**kwargs)) is True
    assert asyncio.run(email_notifications.send_gate_reminder_email(**kwargs)) is False
    assert len(deliveries) == 1


def test_approval_sync_clears_the_waiting_stamps():
    from web.sidecar_approval_gates import sync_checkpoint_state_to_supabase

    persistence = _FakePersistence([])
    asyncio.run(
        sync_checkpoint_state_to_supabase(
            "proj_1",
            {"outline": "2026-09-04T00:00:00+00:00"},
            current_gate=None,
            persistence=persistence,
            log_exception=lambda *a, **k: None,
        )
    )
    assert persistence.cleared == ["proj_1"]


def test_persistence_helpers_patch_the_admin_mirror_row():
    calls: list[dict[str, Any]] = []

    class _Projects(Projects):
        def __init__(self) -> None:  # bypass client construction
            pass

        def _headers(self, extra=None):
            return dict(extra or {})

        async def _request(self, method, path, **kwargs):
            calls.append({"method": method, "path": path, **kwargs})
            return None

        async def select_rows(self, table, *, filters, columns="*"):
            calls.append({"method": "GET", "path": table, "filters": filters, "columns": columns})
            return []

    p = _Projects()
    asyncio.run(p.mark_gate_waiting("proj_1", now="2026-09-04T00:00:00+00:00"))
    asyncio.run(p.clear_gate_waiting("proj_1"))
    asyncio.run(p.mark_gate_reminded("proj_1", now="2026-09-05T00:00:00+00:00"))
    asyncio.run(p.list_gate_waiting_projects())

    assert calls[0]["params"] == {"id": "eq.proj_1", "gate_waiting_since": "is.null"}
    assert calls[0]["json"] == {"gate_waiting_since": "2026-09-04T00:00:00+00:00"}
    assert calls[1]["json"] == {"gate_waiting_since": None, "gate_last_reminded_at": None}
    assert calls[2]["json"] == {"gate_last_reminded_at": "2026-09-05T00:00:00+00:00"}
    assert calls[3]["filters"]["gate_waiting_since"] == "not.is.null"
    assert "gate_notify_opt_in" in calls[3]["columns"]
