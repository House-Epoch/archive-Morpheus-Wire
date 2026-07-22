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
        self.assertEqual(report["format"], "storyatom.usage/v4")
        self.assertLess(report["totals"]["total_cost_usd"], 1.0)
        self.assertEqual(report["totals"]["calls_with_cache_fields"], 1)
        self.assertIn("invoice", report)
        self.assertEqual(
            report["invoice"]["grand_total_usd"],
            report["totals"]["total_cost_usd"],
        )

    def test_by_model_separates_input_output_and_total(self):
        from storyatom.usage.calculator import compact_usage_summary, format_usage_summary

        p = _table()
        calls = [
            enrich_call_record(
                role="WORLD",
                provider="xai",
                model="grok-4.3",
                usage_raw={
                    "prompt_tokens": 100_000,
                    "completion_tokens": 10_000,
                    "prompt_tokens_details": {"cached_tokens": 40_000},
                },
                pricing=p,
            ),
            enrich_call_record(
                role="CAST_ENRICH:cast_1",
                provider="deepseek",
                model="deepseek-v4-flash",
                usage_raw={
                    "prompt_tokens": 1_000_000,
                    "completion_tokens": 100_000,
                    "prompt_cache_hit_tokens": 500_000,
                    "prompt_cache_miss_tokens": 500_000,
                },
                pricing=p,
            ),
        ]
        report = build_usage_report(calls, pricing=p)
        by_m = report["by_model"]
        self.assertIn("grok-4.3", by_m)
        self.assertIn("deepseek-v4-flash", by_m)

        g = by_m["grok-4.3"]
        self.assertEqual(g["input_tokens"], 100_000)
        self.assertEqual(g["output_tokens"], 10_000)
        self.assertEqual(g["input_cost_usd"], 0.083)
        self.assertEqual(g["output_cost_usd"], 0.025)
        self.assertEqual(g["total_cost_usd"], 0.108)

        d = by_m["deepseek-v4-flash"]
        # 0.5M*0.0028 + 0.5M*0.14 = 0.0714; out 0.1M*0.28 = 0.028
        self.assertEqual(d["input_cost_usd"], 0.0714)
        self.assertEqual(d["output_cost_usd"], 0.028)
        self.assertEqual(d["total_cost_usd"], 0.0994)

        # Totals = sum of models
        self.assertEqual(
            report["totals"]["total_cost_usd"],
            round(g["total_cost_usd"] + d["total_cost_usd"], 6),
        )
        self.assertEqual(report["totals"]["input_tokens"], 1_100_000)
        self.assertEqual(report["totals"]["output_tokens"], 110_000)

        snap = compact_usage_summary(report)
        self.assertIn("grok-4.3", snap["by_model"])
        self.assertEqual(snap["by_model"]["grok-4.3"]["input_tokens"], 100_000)
        self.assertEqual(snap["total_cost_usd"], report["totals"]["total_cost_usd"])

        md = "\n".join(format_usage_summary(report))
        self.assertIn("By model", md)
        self.assertIn("grok-4.3", md)
        self.assertIn("deepseek-v4-flash", md)
        self.assertIn("Invoice total", md)

    def test_invoice_items_caught_and_totalled(self):
        from storyatom.usage.calculator import compact_usage_summary

        p = _table()
        # Grok: hit 40k @0.20 + miss 60k @1.25 + out 10k @2.50 = 0.008+0.075+0.025 = 0.108
        # DeepSeek: hit 500k @0.0028 + miss 500k @0.14 + out 100k @0.28 = 0.0014+0.07+0.028 = 0.0994
        # Tool: 1000 web_search @ $5/1k = 5.0
        calls = [
            enrich_call_record(
                role="WORLD",
                provider="xai",
                model="grok-4.3",
                usage_raw={
                    "prompt_tokens": 100_000,
                    "completion_tokens": 10_000,
                    "prompt_tokens_details": {"cached_tokens": 40_000},
                },
                pricing=p,
            ),
            enrich_call_record(
                role="CAST_ENRICH:cast_1",
                provider="deepseek",
                model="deepseek-v4-flash",
                usage_raw={
                    "prompt_tokens": 1_000_000,
                    "completion_tokens": 100_000,
                    "prompt_cache_hit_tokens": 500_000,
                    "prompt_cache_miss_tokens": 500_000,
                },
                pricing=p,
            ),
            enrich_call_record(
                role="TOOL_DEMO",
                provider="xai",
                model="grok-4.3",
                usage_raw={"prompt_tokens": 0, "completion_tokens": 0},
                pricing=p,
                request_meta={"tool_calls": [{"name": "web_search", "count": 1000}]},
            ),
        ]
        # Per-call invoice items present
        self.assertGreaterEqual(len(calls[0]["invoice_items"]), 2)
        skus0 = {i["sku"] for i in calls[0]["invoice_items"]}
        self.assertIn("xai.grok-4.3.input.cache_hit", skus0)
        self.assertIn("xai.grok-4.3.input.uncached", skus0)
        self.assertIn("xai.grok-4.3.output", skus0)
        self.assertEqual(sum(i["amount_usd"] for i in calls[0]["invoice_items"]), 0.108)

        report = build_usage_report(calls, pricing=p)
        inv = report["invoice"]
        self.assertEqual(inv["grand_total_usd"], report["totals"]["total_cost_usd"])
        self.assertEqual(inv["grand_total_usd"], 0.108 + 0.0994 + 5.0)

        by_sku = inv["by_sku"]
        self.assertEqual(by_sku["xai.grok-4.3.input.cache_hit"]["quantity"], 40_000)
        self.assertEqual(by_sku["xai.grok-4.3.input.cache_hit"]["amount_usd"], 0.008)
        self.assertEqual(by_sku["xai.grok-4.3.input.uncached"]["quantity"], 60_000)
        self.assertEqual(by_sku["deepseek.deepseek-v4-flash.input.cache_hit"]["amount_usd"], 0.0014)
        self.assertEqual(by_sku["deepseek.deepseek-v4-flash.input.cache_miss"]["amount_usd"], 0.07)
        self.assertEqual(by_sku["deepseek.deepseek-v4-flash.output"]["amount_usd"], 0.028)
        self.assertEqual(by_sku["tool.web_search"]["amount_usd"], 5.0)
        self.assertEqual(by_sku["tool.web_search"]["quantity"], 1000)

        # Category rollup
        self.assertIn("input_cache_hit", inv["by_category"])
        self.assertIn("output", inv["by_category"])
        self.assertIn("tool", inv["by_category"])

        # SKU totals sum to grand total
        sku_sum = round(sum(float(r["amount_usd"]) for r in inv["sku_totals"]), 6)
        self.assertEqual(sku_sum, inv["grand_total_usd"])

        snap = compact_usage_summary(report)
        self.assertEqual(snap["invoice_total_usd"], inv["grand_total_usd"])
        self.assertGreater(snap["invoice_line_count"], 0)
        self.assertTrue(any(r["sku"] == "tool.web_search" for r in snap["invoice_sku_totals"]))


if __name__ == "__main__":
    unittest.main()
