"""The user pays for the LLM, not just the pictures.

Every stage of a project spends on text models -- Story Atom authors the world,
the outline, the script; the agent runs edits -- and none of it reached the
wallet. Two things had to be true and only one was:

1. The cost row has to exist and carry `usage_job_id`. It did not: the
   orchestrator subprocess dropped every row on a dead event loop, so the
   billing table saw media (written by the long-lived sidecar) and nothing
   else. Fixed in core/usage_tracking -- see
   tests/test_orchestrator_usage_rows_are_not_dropped.py.
2. Settlement has to bill a `chat` row the same as an `image` row. It does,
   and nothing pinned that. `core.financials.is_media_unit` exists and marks
   chat as NOT media, which is a live invitation to start filtering on it and
   silently make text free again.

This file guards the second. Together with (1), an LLM call made in any stage
lands on the invoice.
"""
from __future__ import annotations

import asyncio

import pytest

from core.financials import is_media_unit, settle_credits_for_units
from persistence.economy import Economy

PROJECT = "proj-llm"
TEXT_JOB_UUID = "aaaaaaaa-0000-4000-8000-000000000001"
MEDIA_JOB_UUID = "aaaaaaaa-0000-4000-8000-000000000002"

# Every worker job_key that runs a text-model pass. A stage missing from the
# billing path is a stage the user gets for free.
TEXT_STAGES = [
    "skeleton_generation",
    "atom_outline",
    "entity_enrichment",
    "script_generation",
    "reference_build",
    "frame_generation",
    "video_generation",
]


class _FakeEconomy(Economy):
    """One succeeded usage_job per stage, each with a single chat row."""

    def __init__(self, job_key: str) -> None:  # noqa: super-init-not-called
        self.job_key = job_key
        self.usage_jobs = [
            {
                "id": TEXT_JOB_UUID,
                "project_id": PROJECT,
                "run_id": job_key,
                "status": "succeeded",
            }
        ]
        self.token_usage = [
            {
                "usage_job_id": TEXT_JOB_UUID,
                "estimated_cost_usd": 0.039746,  # a real Story Atom outline
                "request_kind": "chat",
            }
        ]

    async def select_rows(self, table, *, filters=None, columns=None):
        filters = filters or {}
        if table == "morpheuswire_usage_jobs":
            if "id" in filters:
                wanted = str(filters["id"]).removeprefix("eq.")
                return [r for r in self.usage_jobs if r["id"] == wanted]
            project = str(filters.get("project_id", "")).removeprefix("eq.")
            run_id = str(filters.get("run_id", "")).removeprefix("eq.")
            return [
                r for r in self.usage_jobs
                if r["project_id"] == project and r["run_id"] == run_id
            ]
        if table == "morpheuswire_token_usage":
            raw = str(filters.get("usage_job_id", ""))
            wanted = set(raw[4:-1].split(",")) if raw.startswith("in.(") else {raw.removeprefix("eq.")}
            return [r for r in self.token_usage if r["usage_job_id"] in wanted]
        return []


@pytest.mark.parametrize("job_key", TEXT_STAGES)
def test_a_text_only_stage_reaches_the_wallet(job_key: str) -> None:
    """No stage may settle to zero just because it bought no pixels."""
    persistence = _FakeEconomy(job_key)
    job_ref = f"{PROJECT}:{job_key}"

    total_usd = asyncio.run(persistence.sum_job_cost(job_ref))
    assert total_usd == pytest.approx(0.039746), (
        f"{job_key}: the stage's LLM spend never reached settlement"
    )

    units = asyncio.run(persistence.list_job_unit_costs(job_ref))
    assert settle_credits_for_units(units) >= 1, (
        f"{job_key}: LLM spend converted to zero credits — the stage is free"
    )


def test_chat_and_media_are_billed_together_not_instead() -> None:
    """A stage that spends on both must be charged for both."""
    persistence = _FakeEconomy("frame_generation")
    persistence.usage_jobs.append({
        "id": MEDIA_JOB_UUID, "project_id": PROJECT,
        "run_id": "frame_generation", "status": "succeeded",
    })
    persistence.token_usage.append({
        "usage_job_id": MEDIA_JOB_UUID,
        "estimated_cost_usd": 0.50,
        "request_kind": "image",
    })

    units = asyncio.run(
        persistence.list_job_unit_costs(f"{PROJECT}:frame_generation")
    )
    kinds = sorted(u["request_kind"] for u in units)
    assert kinds == ["chat", "image"], f"a kind was dropped: {kinds}"
    assert sum(u["cost_usd"] for u in units) == pytest.approx(0.539746)


def test_settlement_does_not_filter_on_is_media_unit() -> None:
    """The trap, stated as a test.

    `is_media_unit("chat")` is False. If settlement ever filters units through
    it — an easy-looking tidy-up — text spend silently stops being billed and
    the symptom (media charged, LLM free) comes straight back.
    """
    assert is_media_unit("chat") is False
    assert is_media_unit("image") is True

    units = [
        {"cost_usd": 0.039746, "request_kind": "chat"},
        {"cost_usd": 0.50, "request_kind": "image"},
    ]
    both = settle_credits_for_units(units)
    media_only = settle_credits_for_units(
        [u for u in units if is_media_unit(u["request_kind"])]
    )
    assert both > media_only, (
        "settle_credits_for_units stopped counting the chat row — "
        "LLM spend is no longer billed"
    )
