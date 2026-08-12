"""A waiting project nudges its owner every five days, and stops when they act."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from core.gate_reminders import (
    REMINDER_INTERVAL_DAYS,
    due_for_reminder,
    notifications_enabled,
    reminder_message,
)

NOW = datetime(2026, 8, 11, 12, 0, tzinfo=timezone.utc)


def _ago(days: float) -> str:
    return (NOW - timedelta(days=days)).isoformat()


# ── which projects may be emailed ───────────────────────────────────────────


@pytest.mark.parametrize(
    "project, profile, expected",
    [
        (True, False, True),      # the bell wins over the account default
        (False, True, False),     # ...in both directions
        (None, True, True),       # unset inherits the account
        (None, False, False),
        (None, None, True),       # nothing stored anywhere: the column default
    ],
)
def test_the_project_bell_wins_and_unset_inherits(project, profile, expected) -> None:
    assert notifications_enabled(project, profile) is expected


def test_turning_one_project_off_cannot_silence_the_account() -> None:
    """The control is per project, so it must not reach past its own project.

    A bell rendered on a project that actually flips an account-wide flag is a
    control that lies about its scope — turning it off here would silence every
    other project the user owns.
    """
    assert notifications_enabled(False, True) is False   # this project: quiet
    assert notifications_enabled(None, True) is True     # a sibling: unaffected


# ── when to nudge ───────────────────────────────────────────────────────────


def test_the_first_reminder_is_five_days_after_the_gate_opened() -> None:
    assert due_for_reminder(_ago(REMINDER_INTERVAL_DAYS), None, now=NOW) is True
    assert due_for_reminder(_ago(REMINDER_INTERVAL_DAYS - 0.1), None, now=NOW) is False


def test_the_clock_restarts_from_the_last_nudge_not_the_gate() -> None:
    """Waiting 30 days must not fire six reminders at once."""
    waiting = _ago(30)

    assert due_for_reminder(waiting, _ago(1), now=NOW) is False
    assert due_for_reminder(waiting, _ago(REMINDER_INTERVAL_DAYS), now=NOW) is True


def test_a_project_that_is_not_waiting_is_never_due() -> None:
    """Approval clears `gate_waiting_since`, which is what ends the chain."""
    assert due_for_reminder(None, _ago(90), now=NOW) is False
    assert due_for_reminder("", None, now=NOW) is False


def test_naive_timestamps_are_read_as_utc_not_local() -> None:
    """Postgres may hand back a naive string; local time would skew the cadence."""
    naive = (NOW - timedelta(days=6)).replace(tzinfo=None).isoformat()

    assert due_for_reminder(naive, None, now=NOW) is True


def test_an_unparseable_timestamp_does_not_spam() -> None:
    """Garbage in the column must not read as 'waiting since the epoch'."""
    assert due_for_reminder("not-a-date", None, now=NOW) is False


# ── what it says ────────────────────────────────────────────────────────────


def test_the_message_says_what_stops_the_reminders() -> None:
    text = reminder_message("sa15 wiring check", waiting_since=_ago(5), now=NOW)

    assert "sa15 wiring check" in text
    assert "5 days" in text
    assert "approving" in text.lower(), "a reminder must say how to make it stop"
