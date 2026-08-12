"""The cost router charges what the provider charged, and never hides a gap.

Measured live on a failed outline run: 36 xAI calls, 692,927 tokens, $0.534584
of real provider charges — billed as 0 credits, because the aggregate the
biller read had been left un-rolled-up and nothing treated "no rows" as
different from "no cost".
"""
from __future__ import annotations

from core.cost_router import ProviderCharge, route, route_storyatom_usage
from core.financials import job_credits_billed


def test_provider_reported_cost_wins_over_the_rate_card_guess() -> None:
    """A real charge is never overridden by our estimate of it."""
    routed = route(
        [ProviderCharge(provider="xai", reported_usd=0.50, estimated_usd=0.10)],
        rule="job",
    )

    assert routed.basis == "provider_reported"
    assert routed.billable_usd == 0.50
    assert routed.credits == job_credits_billed(0.50)


def test_the_rate_card_is_used_only_when_the_provider_said_nothing() -> None:
    routed = route([ProviderCharge(provider="replicate", estimated_usd=0.25)], rule="job")

    assert routed.basis == "rate_card_estimate"
    assert routed.billable_usd == 0.25


def test_an_unpriced_row_is_reported_rather_than_billed_as_free() -> None:
    """The failure this router exists to end.

    A row we cannot price is real work of unknown cost. Charging 0 for it is
    indistinguishable, after the fact, from a job that did no paid work — so
    the two must never produce the same record.
    """
    routed = route([ProviderCharge(provider="xai", kind="text")], rule="job")

    assert routed.credits == 0
    assert routed.unpriced_rows == 1
    assert routed.basis == "unpriced"

    nothing = route([], rule="job")
    assert nothing.credits == 0
    assert nothing.unpriced_rows == 0
    assert nothing.basis == "free", "no work and unpriced work must not look alike"


def test_one_job_converts_once_however_the_provider_split_it() -> None:
    """Realized margin cannot depend on a provider's request granularity."""
    single = route([ProviderCharge(provider="xai", reported_usd=0.60)], rule="job")
    split = route(
        [ProviderCharge(provider="xai", reported_usd=0.20) for _ in range(3)],
        rule="job",
    )

    assert single.credits == split.credits
    assert round(single.billable_usd, 10) == round(split.billable_usd, 10)


def test_mixed_bases_are_labelled_mixed() -> None:
    routed = route(
        [
            ProviderCharge(provider="xai", reported_usd=0.30),
            ProviderCharge(provider="replicate", estimated_usd=0.20),
        ],
        rule="job",
    )

    assert routed.basis == "mixed"
    assert round(routed.billable_usd, 10) == 0.50


def test_restyle_keeps_its_deliberate_loss_leader_ladder() -> None:
    """Restyle is priced off images, not provider cost, by product decision."""
    routed = route(
        [ProviderCharge(provider="replicate", kind="image", reported_usd=0.20, units=20)],
        rule="restyle",
        image_count=20,
    )

    assert routed.rule == "restyle"
    assert routed.credits == 1, "one credit per twenty images"


def test_storyatom_usage_rollup_routes_to_the_charge_the_provider_made() -> None:
    usage = {
        "calls": [
            {"provider": "xai", "model": "grok-4.3", "provider_reported_cost_usd": 0.25},
            {"provider": "xai", "model": "grok-4.3", "provider_reported_cost_usd": 0.284584},
        ]
    }

    routed = route_storyatom_usage(usage)

    assert routed.priced_rows == 2
    assert routed.basis == "provider_reported"
    assert round(routed.billable_usd, 6) == 0.534584
    assert routed.credits == job_credits_billed(0.534584)
    assert routed.credits > 0, "a run with real provider charges cannot bill zero"
