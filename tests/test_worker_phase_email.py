"""Worker-side phase-completion email hook.

_maybe_send_phase_completion_email runs after the terminal
status="complete" write. Its contract: recipient comes off the job row
(user_projects fallback), and the user_profiles opt-out fails CLOSED —
a missing owner id or an unreadable profile row skips the send, so a
transient outage can never override a stored opt-out. A profile row that
simply does not exist is not a failure: the column default (opt-in)
applies.
"""
from __future__ import annotations

import pytest

from core import email_notifications
from workers import supabase_pipeline_worker as worker


class FakePersistence:
    def __init__(
        self,
        *,
        profile_rows: list[dict] | None = None,
        project_rows: list[dict] | None = None,
        profile_error: bool = False,
    ) -> None:
        self.profile_rows = profile_rows or []
        self.project_rows = project_rows or []
        self.profile_error = profile_error
        self.queries: list[tuple[str, dict]] = []

    async def select_rows(self, table, *, filters, columns="*"):
        self.queries.append((table, dict(filters)))
        if table == "user_profiles":
            if self.profile_error:
                raise RuntimeError("profiles unavailable")
            return [dict(row) for row in self.profile_rows]
        if table == "user_projects":
            return [dict(row) for row in self.project_rows]
        return []


@pytest.fixture
def sent(monkeypatch):
    calls: list[dict] = []

    async def _capture(**kwargs):
        calls.append(kwargs)
        return True

    monkeypatch.setattr(email_notifications, "send_phase_complete_email", _capture)
    monkeypatch.setenv("RESEND_API_KEY", "re_test_key")
    return calls


@pytest.mark.asyncio
async def test_completion_email_sends_with_project_name(sent) -> None:
    persistence = FakePersistence(
        profile_rows=[{"phase_complete_email_opt_in": True}],
        project_rows=[{"name": "Balloon Kitten", "owner_email": "listed@example.test"}],
    )
    await worker._maybe_send_phase_completion_email(
        persistence,
        project_id="balloon_kitten_1776",
        job_key="frame_generation",
        target_phase=5,
        job={"owner_user_id": "user-a", "owner_email": "owner@example.test"},
    )
    assert sent == [
        {
            "to": "owner@example.test",
            "project_id": "balloon_kitten_1776",
            "project_name": "Balloon Kitten",
            "target_phase": 5,
            "completion_message": "Story Atom frame images completed",
        }
    ]


@pytest.mark.asyncio
async def test_opted_out_owner_is_not_emailed(sent) -> None:
    persistence = FakePersistence(
        profile_rows=[{"phase_complete_email_opt_in": False}],
        project_rows=[{"name": "Balloon Kitten", "owner_email": "owner@example.test"}],
    )
    await worker._maybe_send_phase_completion_email(
        persistence,
        project_id="balloon_kitten_1776",
        job_key="frame_generation",
        target_phase=5,
        job={"owner_user_id": "user-a", "owner_email": "owner@example.test"},
    )
    assert sent == []


@pytest.mark.asyncio
async def test_unreadable_profile_fails_closed(sent) -> None:
    """A profiles outage must not override a possibly-stored opt-out."""
    persistence = FakePersistence(
        profile_error=True,
        project_rows=[{"name": "Balloon Kitten", "owner_email": "owner@example.test"}],
    )
    await worker._maybe_send_phase_completion_email(
        persistence,
        project_id="balloon_kitten_1776",
        job_key="reference_build",
        target_phase=4,
        job={"owner_user_id": "user-a", "owner_email": "owner@example.test"},
    )
    assert sent == []


@pytest.mark.asyncio
async def test_missing_profile_row_uses_the_column_default(sent) -> None:
    """No profile row is not a failed read — default opt-in applies."""
    persistence = FakePersistence(
        profile_rows=[],
        project_rows=[{"name": "Balloon Kitten", "owner_email": "owner@example.test"}],
    )
    await worker._maybe_send_phase_completion_email(
        persistence,
        project_id="balloon_kitten_1776",
        job_key="reference_build",
        target_phase=4,
        job={"owner_user_id": "user-a", "owner_email": "owner@example.test"},
    )
    assert len(sent) == 1
    assert sent[0]["completion_message"] == "Entity reference rendering completed"


@pytest.mark.asyncio
async def test_missing_owner_user_id_fails_closed(sent) -> None:
    """Without an owner id the opt-out cannot be checked, so nothing sends."""
    persistence = FakePersistence(
        project_rows=[{"name": "Balloon Kitten", "owner_email": "listed@example.test"}],
    )
    await worker._maybe_send_phase_completion_email(
        persistence,
        project_id="balloon_kitten_1776",
        job_key="frame_generation",
        target_phase=5,
        job={"owner_email": "owner@example.test"},
    )
    assert sent == []
    assert persistence.queries == []


@pytest.mark.asyncio
async def test_recipient_falls_back_to_the_user_projects_row(sent) -> None:
    persistence = FakePersistence(
        project_rows=[{"name": "Balloon Kitten", "owner_email": "listed@example.test"}],
    )
    await worker._maybe_send_phase_completion_email(
        persistence,
        project_id="balloon_kitten_1776",
        job_key="frame_generation",
        target_phase=5,
        job={"owner_user_id": "user-a"},
    )
    assert len(sent) == 1
    assert sent[0]["to"] == "listed@example.test"


@pytest.mark.asyncio
async def test_no_recipient_anywhere_means_no_send(sent) -> None:
    persistence = FakePersistence(project_rows=[])
    await worker._maybe_send_phase_completion_email(
        persistence,
        project_id="balloon_kitten_1776",
        job_key="frame_generation",
        target_phase=5,
        job={"owner_user_id": "user-a"},
    )
    assert sent == []


@pytest.mark.asyncio
async def test_unconfigured_sender_skips_all_queries(monkeypatch) -> None:
    monkeypatch.delenv("RESEND_API_KEY", raising=False)

    async def _explode(**kwargs):  # pragma: no cover - must not be reached
        raise AssertionError("send must not be attempted when unconfigured")

    monkeypatch.setattr(email_notifications, "send_phase_complete_email", _explode)
    persistence = FakePersistence(
        project_rows=[{"name": "Balloon Kitten", "owner_email": "owner@example.test"}],
    )
    await worker._maybe_send_phase_completion_email(
        persistence,
        project_id="balloon_kitten_1776",
        job_key="frame_generation",
        target_phase=5,
        job={"owner_user_id": "user-a", "owner_email": "owner@example.test"},
    )
    assert persistence.queries == []
