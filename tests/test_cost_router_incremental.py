"""Charging as work completes must total exactly what settling once would.

Pay-as-you-go replaces the credit hold: a frame, a clip or a Story Atom wave is
charged as it lands, so cancelling a run simply stops paying. The obvious
implementation -- route each unit alone and debit that -- silently overcharges,
because `route` ceils with a one-credit floor and that floor would land once per
unit instead of once per job. FINANCIAL_RECONCILIATION.md forbids it: "Media and
text settle from aggregate canonical job cost. Per-request rounding is forbidden
because it makes realized margin drift from the model."

These tests pin the property that makes progressive charging safe: however the
work is sliced, the credits charged equal the credits one settlement computes.
"""

from __future__ import annotations

import pytest

from core.cost_router import route, route_incremental


def _clip(usd: float) -> dict:
    return {"provider": "xai", "model": "grok-imagine-video-1.5", "kind": "video",
            "estimated_cost_usd": usd, "units": 1}


def _frame(usd: float) -> dict:
    return {"provider": "replicate", "model": "nano-banana-2-lite", "kind": "image",
            "provider_reported_cost_usd": usd, "units": 1}


def _llm(usd: float) -> dict:
    return {"provider": "xai", "model": "grok-4", "kind": "text",
            "provider_reported_cost_usd": usd}


def _charge_progressively(rows: list[dict]) -> tuple[int, list[int]]:
    """Debit unit by unit, exactly as the runtime will. Returns (total, deltas)."""
    charged = 0
    deltas: list[int] = []
    for index in range(1, len(rows) + 1):
        step = route_incremental(rows[:index], already_charged=charged)
        deltas.append(step.delta_credits)
        charged += step.delta_credits
        assert charged == step.total_credits, "running total must track the routed total"
    return charged, deltas


# ── the invariant ──────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "rows",
    [
        pytest.param([_clip(0.32)] * 30, id="30-clips-brandon-shape"),
        pytest.param([_frame(0.039)] * 30, id="30-frames"),
        pytest.param([_clip(0.32)] * 7 + [_frame(0.039)] * 12, id="mixed-media"),
        pytest.param([_llm(0.004)] * 11, id="11-storyatom-waves"),
        pytest.param([_frame(0.0001)] * 50, id="many-sub-cent-units"),
        pytest.param([_clip(2.5)], id="single-expensive-unit"),
    ],
)
def test_progressive_charging_equals_one_settlement(rows: list[dict]) -> None:
    progressive, _ = _charge_progressively(rows)
    once = route(rows).credits
    assert progressive == once, (
        f"charging as work lands billed {progressive} credits; settling once bills "
        f"{once}. Per-unit rounding has re-entered the path."
    )


def test_the_one_credit_floor_lands_once_not_once_per_unit() -> None:
    """The failure mode this primitive exists to prevent.

    30 sub-credit clips: routed alone each ceils to 1 credit (30 total); routed
    cumulatively they are one job.
    """
    rows = [_clip(0.01)] * 30
    naive = sum(route([row]).credits for row in rows)
    progressive, _ = _charge_progressively(rows)

    assert naive == 30, "precondition: per-unit routing floors every unit to 1"
    assert progressive == route(rows).credits
    assert progressive < naive, "cumulative routing must beat per-unit rounding"


def test_deltas_are_never_negative() -> None:
    """A later unit may add cost; it must never claw credits back mid-run."""
    _, deltas = _charge_progressively([_clip(0.32)] * 12)
    assert all(delta >= 0 for delta in deltas)


def test_a_shrinking_total_does_not_refund_mid_run() -> None:
    """Refunds are a settlement concern with an audit trail, not a side effect."""
    step = route_incremental([_frame(0.001)], already_charged=99)
    assert step.delta_credits == 0
    assert step.total_credits < step.already_charged


# ── cancellation ───────────────────────────────────────────────────────────


def test_cancelling_partway_charges_only_completed_units() -> None:
    """"Early cancels simply stop paying out" -- the whole point of the model."""
    full = [_clip(0.32)] * 30
    completed = full[:9]

    charged_after_cancel, _ = _charge_progressively(completed)

    assert charged_after_cancel == route(completed).credits
    assert charged_after_cancel < route(full).credits


def test_no_completed_units_charges_nothing() -> None:
    charged, deltas = _charge_progressively([])
    assert charged == 0
    assert deltas == []


# ── evidence survives ──────────────────────────────────────────────────────


def test_unpriced_rows_are_still_reported_not_silently_free() -> None:
    """An unpriced row is margin leaving the building; it must stay visible."""
    rows = [_clip(0.32), {"provider": "xai", "kind": "video"}]
    step = route_incremental(rows, already_charged=0)
    assert step.routed.unpriced_rows == 1
    assert step.routed.priced_rows == 1


def test_charge_carries_its_basis_forward() -> None:
    step = route_incremental([_frame(0.039)], already_charged=0)
    assert step.routed.basis == "provider_reported"
    payload = step.as_dict()
    assert payload["deltaCredits"] == step.delta_credits
    assert payload["totalCredits"] == step.total_credits
