"""Workflow ledger feature flag (exactly three values)."""

from __future__ import annotations

import os
from typing import Literal

WorkflowLedgerMode = Literal["0", "shadow", "primary"]


def workflow_ledger_mode() -> WorkflowLedgerMode:
    """Return ``0`` | ``shadow`` | ``primary``.

    Unknown values (including historical ``1``) are treated as ``0`` so
    implementers cannot accidentally enable claim cutover with a synonym.
    """
    raw = (os.getenv("MORPHEUSWIRE_WORKFLOW_LEDGER") or "0").strip().lower()
    if raw in {"0", "off", "false", "no", ""}:
        return "0"
    if raw == "shadow":
        return "shadow"
    if raw == "primary":
        return "primary"
    # Deprecated synonyms intentionally rejected → off
    return "0"


def workflow_ledger_shadow_or_primary() -> bool:
    return workflow_ledger_mode() in {"shadow", "primary"}


__all__ = [
    "WorkflowLedgerMode",
    "workflow_ledger_mode",
    "workflow_ledger_shadow_or_primary",
]
