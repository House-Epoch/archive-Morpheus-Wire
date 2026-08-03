"""Atomic phase-budget operations for v1.2."""

from __future__ import annotations

from copy import deepcopy
from typing import Any


def reserve(ledger: dict[str, Any], phase: str, amount: int) -> dict[str, Any]:
    out = deepcopy(ledger)
    if any(item.get("status") == "pending" for item in out.get("expansion_requests", [])):
        raise ValueError("Cannot continue while a budget expansion request is pending approval")
    if amount < 0 or phase not in out["allocations"]:
        raise ValueError("Invalid budget reservation")
    row = out["allocations"][phase]
    if row["consumed"] + amount > row["allocated"]:
        raise ValueError(f"Phase {phase} cannot consume {amount}; only {row['allocated'] - row['consumed']} remains")
    row["consumed"] += amount
    out["remaining"] = out["total"] - sum(v["consumed"] for v in out["allocations"].values())
    return out


def transfer(ledger: dict[str, Any], source: str, destination: str, amount: int, *, approved: bool, approval_id: str | None = None) -> dict[str, Any]:
    if not approved or not approval_id:
        raise ValueError("Budget transfer requires explicit approval and approval_id")
    out = deepcopy(ledger)
    if amount <= 0 or source == destination or source not in out["allocations"] or destination not in out["allocations"]:
        raise ValueError("Invalid budget transfer")
    src = out["allocations"][source]
    if src["allocated"] - src["consumed"] < amount:
        raise ValueError("Budget transfer exceeds unconsumed source allocation")
    src["allocated"] -= amount
    out["allocations"][destination]["allocated"] += amount
    out["transfers"].append({"source": source, "destination": destination, "amount": amount, "approval_id": approval_id})
    return out


def request_expansion(ledger: dict[str, Any], phase: str, amount: int, reason: str) -> dict[str, Any]:
    out = deepcopy(ledger)
    if phase not in out.get("allocations", {}) or amount <= 0 or not reason.strip():
        raise ValueError("Expansion request requires positive amount and reason")
    out["expansion_requests"].append({"phase": phase, "amount": amount, "reason": reason, "status": "pending"})
    return out


def approve_expansion(ledger: dict[str, Any], request_index: int, *, approval_id: str) -> dict[str, Any]:
    out = deepcopy(ledger)
    try:
        request = out["expansion_requests"][request_index]
    except (IndexError, KeyError, TypeError) as exc:
        raise ValueError("Unknown expansion request") from exc
    if request.get("status") != "pending" or not approval_id:
        raise ValueError("Expansion must be pending and have approval_id")
    amount = int(request["amount"])
    phase = request["phase"]
    out["total"] += amount
    out["remaining"] += amount
    out["allocations"][phase]["allocated"] += amount
    request.update({"status": "approved", "approval_id": approval_id})
    return out
