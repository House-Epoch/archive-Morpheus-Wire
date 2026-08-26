from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from persistence.economy import Economy
from web import economy_api


MIGRATION = Path("supabase/migrations/20260812120000_project_accounting_integrity.sql")


def test_migration_stamps_project_ledger_and_repairs_pgcrypto_search_path() -> None:
    sql = MIGRATION.read_text(encoding="utf-8").lower()

    assert "add column if not exists project_id text" in sql
    assert "generated always as" in sql
    assert "morpheuswire_project_credit_spend" in sql
    assert "greatest(0, -coalesce(sum(credits), 0))" in sql
    assert "set search_path to public, extensions" in sql
    assert "grant execute on function public.morpheuswire_project_credit_spend" in sql


def test_retry_holds_are_matched_to_attempt_windows_not_newest_key() -> None:
    jobs = [
        {
            "id": "attempt-new",
            "project_id": "project-a",
            "run_id": "frames",
            "started_at": "2026-08-12T14:00:00+00:00",
        },
        {
            "id": "attempt-old",
            "project_id": "project-a",
            "run_id": "frames",
            "started_at": "2026-08-12T12:00:00+00:00",
        },
    ]
    holds = [
        {
            "id": "hold-new",
            "pipeline_job_id": "project-a:frames",
            "created_at": "2026-08-12T13:59:00+00:00",
            "settled_at": "2026-08-12T14:10:00+00:00",
            "status": "released",
        },
        {
            "id": "hold-old",
            "pipeline_job_id": "project-a:frames",
            "created_at": "2026-08-12T11:59:00+00:00",
            "settled_at": "2026-08-12T12:10:00+00:00",
            "status": "settled",
        },
    ]

    matched = economy_api._attribute_holds_to_usage_jobs(jobs, holds)

    assert matched["attempt-new"]["id"] == "hold-new"
    assert matched["attempt-old"]["id"] == "hold-old"


def test_explicit_hold_id_wins_for_new_usage_rows() -> None:
    jobs = [{
        "id": "attempt-1",
        "project_id": "project-a",
        "run_id": "video",
        "started_at": "2026-08-12T14:00:00+00:00",
        "metadata": {"economy_hold_id": "hold-exact"},
    }]
    holds = [{
        "id": "hold-exact",
        "pipeline_job_id": "project-a:video",
        "created_at": "2026-08-12T13:59:00+00:00",
        "status": "settled",
    }]

    matched = economy_api._attribute_holds_to_usage_jobs(jobs, holds)

    assert matched["attempt-1"]["id"] == "hold-exact"


def test_project_spend_endpoint_returns_transaction_aggregate(monkeypatch) -> None:
    class Persistence:
        async def get_project_credit_spend(self, user_id: str, project_id: str):
            assert user_id == "user-1"
            assert project_id == "project-a"
            return {
                "net_credits": "49.0000",
                "debited_credits": "1030.0000",
                "credited_credits": "981.0000",
                "transaction_count": 14,
            }

    async def require_user(_request):
        return "user-1"

    monkeypatch.setattr(economy_api, "_require_user", require_user)
    monkeypatch.setattr(economy_api, "get_economy_persistence", lambda: Persistence())

    response = asyncio.run(
        economy_api.project_credit_spend(SimpleNamespace(), "project-a")
    )
    body = json.loads(response.body)

    assert body == {
        "project_id": "project-a",
        "net_credits": 49.0,
        "debited_credits": 1030.0,
        "credited_credits": 981.0,
        "transaction_count": 14,
    }


def test_project_spend_endpoint_never_returns_false_zero_without_storage(
    monkeypatch,
) -> None:
    async def require_user(_request):
        return "user-1"

    monkeypatch.setattr(economy_api, "_require_user", require_user)
    monkeypatch.setattr(economy_api, "get_economy_persistence", lambda: None)

    with pytest.raises(economy_api.HTTPException) as exc_info:
        asyncio.run(
            economy_api.project_credit_spend(SimpleNamespace(), "project-a")
        )

    assert exc_info.value.status_code == 503


def test_project_spend_persistence_calls_unpaged_rpc() -> None:
    class StubEconomy(Economy):
        def __init__(self):
            self.call = None

        async def rpc(self, function_name, payload=None):
            self.call = (function_name, payload)
            return {"net_credits": 49}

    persistence = StubEconomy()
    result = asyncio.run(
        persistence.get_project_credit_spend("user-1", "project-a")
    )

    assert result["net_credits"] == 49
    assert persistence.call == (
        "morpheuswire_project_credit_spend",
        {"p_user_id": "user-1", "p_project_id": "project-a"},
    )


def test_project_spend_falls_back_to_every_paged_ledger_transaction() -> None:
    class StubEconomy(Economy):
        def __init__(self):
            self.offsets = []

        async def rpc(self, function_name, payload=None):
            raise RuntimeError("migration not deployed yet")

        async def list_transactions(self, user_id, *, limit=50, offset=0, kind=None):
            self.offsets.append(offset)
            if offset == 0:
                return [
                    {
                        "credits": -35,
                        "reference_kind": "pipeline_job",
                        "reference_id": "project-a:frames",
                        "metadata": {},
                    }
                    for _ in range(500)
                ]
            return [
                {
                    "credits": 34,
                    "reference_kind": "pipeline_job",
                    "reference_id": "project-a:frames",
                    "metadata": {},
                },
                {
                    "credits": -99,
                    "reference_kind": "pipeline_job",
                    "reference_id": "project-b:frames",
                    "metadata": {},
                },
            ]

    persistence = StubEconomy()
    result = asyncio.run(
        persistence.get_project_credit_spend("user-1", "project-a")
    )

    assert persistence.offsets == [0, 500]
    assert result["debited_credits"] == 17_500
    assert result["credited_credits"] == 34
    assert result["net_credits"] == 17_466
    assert result["transaction_count"] == 501


def test_failed_attempt_bills_only_storage_backed_outputs() -> None:
    class StubEconomy(Economy):
        def __init__(self):
            pass

        async def select_rows(self, table, *, filters=None, columns=None):
            assert table == "morpheuswire_token_usage"
            return [
                {
                    "project_id": "project-a",
                    "provider": "xai",
                    "model": "grok-imagine-video",
                    "request_kind": "video",
                    "canonical_cost_usd": 0.16,
                    "canonical_cost_source": "rate_card_estimate",
                    "provider_reported_cost_usd": None,
                    "estimated_cost_usd": 0.16,
                    "metadata": {"output_asset_path": "video\\clips\\clip-1.mp4"},
                },
                {
                    "project_id": "project-a",
                    "provider": "xai",
                    "model": "grok-imagine-video",
                    "request_kind": "video",
                    "canonical_cost_usd": 0.35,
                    "canonical_cost_source": "provider_reported",
                    "provider_reported_cost_usd": 0.35,
                    "estimated_cost_usd": 0.35,
                    "metadata": {"output_asset_path": "video/clips/discarded.mp4"},
                },
                {
                    "project_id": "project-a",
                    "provider": "xai",
                    "model": "grok-4.3",
                    "request_kind": "chat",
                    "canonical_cost_usd": 0.01,
                    "canonical_cost_source": "provider_reported",
                    "provider_reported_cost_usd": 0.01,
                    "estimated_cost_usd": 0.01,
                    "metadata": {},
                },
            ]

        async def list_project_assets(self, project_id):
            assert project_id == "project-a"
            return [{"logical_path": "video/clips/clip-1.mp4"}]

    units = asyncio.run(
        StubEconomy().list_durable_usage_unit_costs("usage-1", "project-a")
    )

    assert len(units) == 1
    assert units[0]["cost_usd"] == pytest.approx(0.16)
    assert units[0]["provider_reported_cost_usd"] is None
    assert units[0]["estimated_cost_usd"] == pytest.approx(0.16)


def test_failed_attempt_recognizes_promoted_story_atom_comic_page() -> None:
    class StubEconomy(Economy):
        def __init__(self):
            pass

        async def select_rows(self, table, *, filters=None, columns=None):
            assert table == "morpheuswire_token_usage"
            return [
                {
                    "project_id": "project-a",
                    "provider": "replicate",
                    "model": "p-image",
                    "request_kind": "image",
                    "canonical_cost_usd": 0.25,
                    "canonical_cost_source": "rate_card_estimate",
                    "estimated_cost_usd": 0.25,
                    "metadata": {
                        "frame_id": "page_0001_page",
                        "output_asset_path": "frames/composed/page_0001_page_gen.png",
                    },
                }
            ]

        async def list_project_assets(self, project_id):
            assert project_id == "project-a"
            return [{"logical_path": "comic/pages/page_0001.png"}]

    units = asyncio.run(
        StubEconomy().list_durable_usage_unit_costs("usage-1", "project-a")
    )

    assert len(units) == 1
    assert units[0]["cost_usd"] == pytest.approx(0.25)


def test_failed_attempt_recognizes_promoted_clip_cid() -> None:
    """Video handlers stamp the first-frame path; Storage keeps the clip CID."""

    class StubEconomy(Economy):
        def __init__(self):
            pass

        async def select_rows(self, table, *, filters=None, columns=None):
            if table == "morpheuswire_media_item_charges":
                return []
            assert table == "morpheuswire_token_usage"
            return [
                {
                    "project_id": "project-a",
                    "provider": "xai",
                    "model": "grok-imagine-video-1.5",
                    "request_kind": "video",
                    "canonical_cost_usd": 0.80,
                    "canonical_cost_source": "rate_card_estimate",
                    "estimated_cost_usd": 0.80,
                    "billing_item_id": "item-pending",
                    "metadata": {
                        "frame_id": "frame_scene_0001_0001",
                        "output_asset_path": "video/clips/frame_scene_0001_0001.mp4",
                    },
                }
            ]

        async def list_project_assets(self, project_id):
            assert project_id == "project-a"
            return [{"logical_path": "video/clips/clip_scene_0001_0001.mp4"}]

    units = asyncio.run(
        StubEconomy().list_durable_usage_unit_costs("usage-1", "project-a")
    )

    assert len(units) == 1
    assert units[0]["cost_usd"] == pytest.approx(0.80)


def test_failed_attempt_skips_already_settled_media_item() -> None:
    """Per-item billing already charged this clip; do not settle it again."""

    class StubEconomy(Economy):
        def __init__(self):
            pass

        async def select_rows(self, table, *, filters=None, columns=None):
            if table == "morpheuswire_media_item_charges":
                return [{"id": "item-settled"}]
            return [
                {
                    "project_id": "project-a",
                    "provider": "xai",
                    "model": "grok-imagine-video-1.5",
                    "request_kind": "video",
                    "canonical_cost_usd": 0.80,
                    "canonical_cost_source": "rate_card_estimate",
                    "estimated_cost_usd": 0.80,
                    "billing_item_id": "item-settled",
                    "metadata": {
                        "frame_id": "frame_scene_0002_0001",
                        "output_asset_path": "video/clips/frame_scene_0002_0001.mp4",
                    },
                },
                {
                    "project_id": "project-a",
                    "provider": "xai",
                    "model": "grok-imagine-video-1.5",
                    "request_kind": "video",
                    "canonical_cost_usd": 0.80,
                    "canonical_cost_source": "rate_card_estimate",
                    "estimated_cost_usd": 0.80,
                    "billing_item_id": "item-pending",
                    "metadata": {
                        "frame_id": "frame_scene_0001_0001",
                        "output_asset_path": "video/clips/frame_scene_0001_0001.mp4",
                    },
                },
            ]

        async def list_project_assets(self, project_id):
            return [
                {"logical_path": "video/clips/clip_scene_0001_0001.mp4"},
                {"logical_path": "video/clips/clip_scene_0002_0001.mp4"},
            ]

    units = asyncio.run(
        StubEconomy().list_durable_usage_unit_costs("usage-1", "project-a")
    )

    assert len(units) == 1
    assert units[0]["billing_item_id"] == "item-pending"


def test_successful_job_reader_also_skips_settled_media_items() -> None:
    class StubEconomy(Economy):
        def __init__(self):
            pass

        async def select_rows(self, table, *, filters=None, columns=None):
            if table == "morpheuswire_media_item_charges":
                return [{"id": "item-settled"}]
            return [
                {
                    "project_id": "project-a",
                    "canonical_cost_usd": 0.80,
                    "estimated_cost_usd": 0.80,
                    "request_kind": "video",
                    "billing_item_id": "item-settled",
                    "metadata": {},
                },
                {
                    "project_id": "project-a",
                    "canonical_cost_usd": 0.03,
                    "estimated_cost_usd": 0.03,
                    "request_kind": "chat",
                    "billing_item_id": "",
                    "metadata": {},
                },
            ]

    units = asyncio.run(StubEconomy().list_usage_unit_costs("usage-1"))

    assert len(units) == 1
    assert units[0]["request_kind"] == "chat"
