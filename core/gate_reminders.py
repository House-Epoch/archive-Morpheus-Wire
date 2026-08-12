"""Reminders for a project waiting at a human gate.

A project parked at a gate is waiting on a person, and the single email that
announced it scrolls out of an inbox within a day. This module owns the two
decisions that turn that one mail into a reminder:

* **may we email about this project at all** — the per-project bell, falling
  back to the account default when the project has expressed no preference; and
* **is it time to nudge again** — five days since the last nudge, counted from
  the moment the project started waiting.

Both are pure functions taking the values rather than reading the database, so
the rules can be tested exactly and the caller keeps ownership of I/O.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

logger = logging.getLogger(__name__)

#: How often a waiting project nudges its owner.
REMINDER_INTERVAL_DAYS = 5


def notifications_enabled(
    project_opt_in: bool | None,
    profile_opt_in: bool | None,
) -> bool:
    """Whether gate mail may be sent for one project.

    The per-project bell wins when it has been set either way. ``None`` means
    the user never touched that project's bell, so the account default applies
    — which is what lets an existing project inherit instead of being
    force-set the day the column was added.

    An unreadable profile preference resolves to True only because the column
    itself defaults to opt-in; the CALLER must fail closed on a read *error*
    rather than pass None, exactly as ``_maybe_send_phase_completion_email``
    already does. Passing None here means "no stored preference", never
    "could not read".
    """
    if project_opt_in is not None:
        return bool(project_opt_in)
    if profile_opt_in is not None:
        return bool(profile_opt_in)
    return True


def _as_datetime(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def due_for_reminder(
    waiting_since: Any,
    last_reminded_at: Any,
    *,
    now: datetime | None = None,
    interval_days: int = REMINDER_INTERVAL_DAYS,
) -> bool:
    """True when a waiting project has gone long enough without a nudge.

    The clock runs from the last nudge when there has been one, and from the
    moment the project started waiting when there has not — so the first
    reminder lands five days after the gate opened, not five days after some
    unrelated event.

    A project that is not waiting is never due: ``waiting_since`` of None is
    the signal that the gate was approved and the chain should stop.
    """
    started = _as_datetime(waiting_since)
    if started is None:
        return False

    moment = now or datetime.now(timezone.utc)
    last = _as_datetime(last_reminded_at) or started
    return (moment - last) >= timedelta(days=max(1, int(interval_days)))


def reminder_subject(project_name: str) -> str:
    name = str(project_name or "").strip() or "Your project"
    return f"{name} is waiting for you"


def reminder_message(project_name: str, *, waiting_since: Any = None, now: datetime | None = None) -> str:
    """Plain wording. It says what is waiting and what ends the reminders."""
    name = str(project_name or "").strip() or "Your project"
    started = _as_datetime(waiting_since)
    moment = now or datetime.now(timezone.utc)

    days = int((moment - started).days) if started else 0
    waited = ""
    if days >= 1:
        waited = f" It has been waiting {days} day{'s' if days != 1 else ''}."

    return (
        f"{name} finished a step and needs your go-ahead before it can carry on."
        f"{waited} Open it to take a look and continue — approving is what stops "
        "these reminders."
    )


__all__ = [
    "REMINDER_INTERVAL_DAYS",
    "notifications_enabled",
    "due_for_reminder",
    "reminder_subject",
    "reminder_message",
]
