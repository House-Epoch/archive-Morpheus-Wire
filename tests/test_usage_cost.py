"""Usage / cost calculator tests — official rate + billing surface."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from storyatom.usage.calculator import (
    build_usage_report,
    enrich_call_record,
    normalize_provider_usage,
    price_call,
)
from storyatom.usage.pricing import BillingSurface, DeepSeekRates, GrokRates, PricingTable


def _table(**billing_kw) -> PricingTable:
    billing = BillingSurface(
        xai_service_tier=billing_kw.get("xai_service_tier", "standard"),
        xai_batch_discount=billing_kw.get("xai_batch_discount", 0.20),
        xai_priority_multiplier=billing_kw.get("xai_priority_multiplier", 2.0),
        xai_priority_only_when_confirmed=billing_kw.get(
            "xai_priority_only_when_confirmed", True
        ),
        tool_web_search_usd_per_1k=5.0,
        tool_x_search_usd_per_1k=5.0,
        tool_code_execution_usd_per_1k=5.0,
        tool_attachment_search_usd_per_1k=10.0,
        tool_collections_search_usd_per_1k=2.5,
    )
    return PricingTable(
        grok=GrokRates(
            model_id="grok-4.3",
            short_input_per_1m=1.25,
            short_cached_input_per_1m=0.20,
            short_output_per_1m=2.50,
            long_input_per_1m=2.50,
            long_cached_input_per_1m=0.40,
            long_output_per_1m=5.00,
            long_context_threshold=200_000,
        ),
        deepseek=DeepSeekRates(
            model_id="deepseek-v4-flash",
            cache_hit_input_per_1m=0.0028,
            cache_miss_input_per_1m=0.14,
            output_per_1m=0.28,
        ),
        billing=billing,
    )


class NormalizeUsageTests(unittest.TestCase):
    def test_deepseek_official_cache_fields(self):
        n = normalize_provider_usage(
            {
                "prompt_tokens": 1000,
                "completion_tokens": 50,
                "prompt_cache_hit_tokens": 400,
                "prompt_cache_miss_tokens": 600,
                "completion_tokens_details": {"reasoning_tokens": 20},
            }
        )
        self.assertTrue(n["cache_fields_present"])
        self.assertEqual(n["cache_hit_tokens"], 400)
        self.assertEqual(n["cache_miss_tokens"], 600)
        self.assertEqual(n["reasoning_tokens"], 20)
        self.assertEqual(n["cache_source"], "deepseek_prompt_cache_*")

    def test_xai_cached_tokens_details(self):
        n = normalize_provider_usage(
            {
                "prompt_tokens": 125,
                "completion_tokens": 40,
                "prompt_tokens_details": {"cached_tokens": 98, "image_tokens": 10},
                "completion_tokens_details": {"reasoning_tokens": 5},
            }
        )
        self.assertTrue(n["cache_fields_present"])
        self.assertEqual(n["cache_hit_tokens"], 98)
        self.assertEqual(n["cache_miss_tokens"], 27)
        self.assertEqual(n["image_tokens"], 10)
        self.assertEqual(n["reasoning_tokens"], 5)

    def test_absent_cache_fields_flagged(self):
        n = normalize_provider_usage({"prompt_tokens": 100, "completion_tokens": 10})
        self.assertFalse(n["cache_fields_present"])
        self.assertEqual(n["cache_hit_tokens"], 0)
        self.assertEqual(n["cache_miss_tokens"], 100)
        self.assertEqual(n["cache_source"], "assumed_no_cache_hit")


class GrokBillingTests(unittest.TestCase):
    def test_short_with_cache(self):
        p = _table()
        r = price_call(
            provider="xai",
            model="grok-4.3",
            usage={
                "prompt_tokens": 100_000,
                "completion_tokens": 10_000,
                "prompt_tokens_details": {"cached_tokens": 40_000},
            },
            pricing=p,
        )
        # hit 40k * 0.20 + miss 60k * 1.25 + out 10k * 2.50
        # = 0.008 + 0.075 + 0.025 = 0.108
        self.assertEqual(r["input_cost_usd"], 0.083)
        self.assertEqual(r["output_cost_usd"], 0.025)
        self.assertEqual(r["total_cost_usd"], 0.108)
        self.assertFalse(r["long_context"])
        self.assertTrue(r["cache_fields_present"])

    def test_long_context_all_tokens(self):
        p = _table()
        r = price_call(
            provider="xai",
            model="grok-4.3",
            usage={"prompt_tokens": 200_000, "completion_tokens": 1_000},
            pricing=p,
        )
        self.assertTrue(r["long_context"])
        self.assertEqual(r["total_cost_usd"], 0.505)

    def test_batch_discount(self):
        p = _table(xai_service_tier="batch")
        r = price_call(
            provider="xai",
            model="grok-4.3",
            usage={"prompt_tokens": 100_000, "completion_tokens": 0},
            pricing=p,
            request_meta={"service_tier": "batch"},
        )
        # 0.1M * 1.25 = 0.125; * 0.8 = 0.1
        self.assertEqual(r["service_tier_applied"], "batch")
        self.assertEqual(r["total_cost_usd"], 0.1)

    def test_priority_requires_confirmation(self):
        p = _table(xai_service_tier="priority", xai_priority_only_when_confirmed=True)
        # configured priority but not confirmed → standard
        r = price_call(
            provider="xai",
            model="grok-4.3",
            usage={"prompt_tokens": 100_000, "completion_tokens": 0},
            pricing=p,
        )
        self.assertEqual(r["service_tier_applied"], "standard")
        self.assertEqual(r["total_cost_usd"], 0.125)
        # confirmed priority
        r2 = price_call(
            provider="xai",
            model="grok-4.3",
            usage={"prompt_tokens": 100_000, "completion_tokens": 0, "service_tier": "priority"},
            pricing=p,
        )
        self.assertEqual(r2["service_tier_applied"], "priority")
        self.assertEqual(r2["total_cost_usd"], 0.25)

    def test_tool_fees(self):
        p = _table()
        r = price_call(
            provider="xai",
            model="grok-4.3",
            usage={"prompt_tokens": 0, "completion_tokens": 0},
            pricing=p,
            request_meta={"tool_calls": [{"name": "web_search", "count": 1000}]},
        )
        self.assertEqual(r["tool_cost_usd"], 5.0)
        self.assertEqual(r["total_cost_usd"], 5.0)


class DeepSeekBillingTests(unittest.TestCase):
    def test_cache_split_and_reasoning_not_double_counted(self):
        p = _table()
        r = price_call(
            provider="deepseek",
            model="deepseek-v4-flash",
            usage={
                "prompt_tokens": 1_000_000,
                "completion_tokens": 1_000_000,
                "prompt_cache_hit_tokens": 500_000,
                "prompt_cache_miss_tokens": 500_000,
                "completion_tokens_details": {"reasoning_tokens": 200_000},
            },
            pricing=p,
        )
        # input 0.5*0.0028 + 0.5*0.14 = 0.0714; out 0.28; total 0.3514
        self.assertEqual(r["input_cost_usd"], 0.0714)
        self.assertEqual(r["output_cost_usd"], 0.28)
        self.assertEqual(r["total_cost_usd"], 0.3514)
        self.assertEqual(r["reasoning_tokens"], 200_000)
        self.assertIn("billed_once", " ".join(r["billing_assumptions"]))

    def test_absent_cache_assumed_miss_flagged(self):
        p = _table()
        r = price_call(
            provider="deepseek",
            model="deepseek-v4-flash",
            usage={"prompt_tokens": 1_000_000, "completion_tokens": 0},
            pricing=p,
        )
        self.assertEqual(r["input_cost_usd"], 0.14)
        self.assertFalse(r["cache_fields_present"])
        self.assertTrue(
            any("assumed_full_miss" in a for a in r["billing_assumptions"])
        )


class ReportTests(unittest.TestCase):
    def test_reprice_from_raw_on_rebuild(self):
        p = _table()
        c = enrich_call_record(
            role="WORLD",
            provider="xai",
            model="grok-4.3",
            usage_raw={
                "prompt_tokens": 1000,
                "completion_tokens": 500,
                "prompt_tokens_details": {"cached_tokens": 400},
            },
            pricing=p,
        )
        # Corrupt stored cost then rebuild
        c["total_cost_usd"] = 999.0
        report = build_usage_report([c], pricing=p)
        self.assertEqual(report["format"], "storyatom.usage/v3")
        self.assertLess(report["totals"]["total_cost_usd"], 1.0)
        self.assertEqual(report["totals"]["calls_with_cache_fields"], 1)


if __name__ == "__main__":
    unittest.main()
