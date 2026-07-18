"""Usage / cost calculator tests — no live LLM."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from storyatom.usage.calculator import build_usage_report, enrich_call_record, price_call
from storyatom.usage.pricing import DeepSeekRates, GrokRates, PricingTable, tokens_to_usd


class PricingMathTests(unittest.TestCase):
    def test_tokens_to_usd(self):
        self.assertAlmostEqual(tokens_to_usd(1_000_000, 1.25), 1.25)
        self.assertAlmostEqual(tokens_to_usd(500_000, 2.50), 1.25)
        self.assertEqual(tokens_to_usd(0, 1.25), 0.0)
        self.assertEqual(tokens_to_usd(None, 1.25), 0.0)


class GrokCostTests(unittest.TestCase):
    def setUp(self):
        self.pricing = PricingTable(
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
        )

    def test_grok_short_context(self):
        # Short tier: prompt must be < 200k
        priced = price_call(
            provider="xai",
            model="grok-4.3",
            usage={"prompt_tokens": 100_000, "completion_tokens": 50_000},
            pricing=self.pricing,
        )
        # 0.1M * 1.25 = 0.125 ; 0.05M * 2.50 = 0.125
        self.assertEqual(priced["input_cost_usd"], 0.125)
        self.assertEqual(priced["output_cost_usd"], 0.125)
        self.assertEqual(priced["total_cost_usd"], 0.25)
        self.assertFalse(priced["long_context"])

    def test_grok_long_context(self):
        priced = price_call(
            provider="xai",
            model="grok-4.3",
            usage={"prompt_tokens": 200_000, "completion_tokens": 1_000},
            pricing=self.pricing,
        )
        self.assertTrue(priced["long_context"])
        # 200k * 2.50/1M = 0.5
        self.assertEqual(priced["input_cost_usd"], 0.5)
        # 1k * 5.00/1M = 0.005
        self.assertEqual(priced["output_cost_usd"], 0.005)

    def test_deepseek_cache_split(self):
        priced = price_call(
            provider="deepseek",
            model="deepseek-v4-flash",
            usage={
                "prompt_tokens": 1_000_000,
                "completion_tokens": 1_000_000,
                "prompt_cache_hit_tokens": 500_000,
                "prompt_cache_miss_tokens": 500_000,
            },
            pricing=self.pricing,
        )
        # hit 0.5M * 0.0028 + miss 0.5M * 0.14 = 0.0014 + 0.07 = 0.0714
        self.assertEqual(priced["input_cost_usd"], 0.0714)
        self.assertEqual(priced["output_cost_usd"], 0.28)
        self.assertEqual(priced["total_cost_usd"], 0.3514)

    def test_deepseek_no_cache_fields_bills_miss(self):
        priced = price_call(
            provider="deepseek",
            model="deepseek-v4-flash",
            usage={"prompt_tokens": 1_000_000, "completion_tokens": 0},
            pricing=self.pricing,
        )
        self.assertEqual(priced["input_cost_usd"], 0.14)
        self.assertEqual(priced["cache_miss_tokens"], 1_000_000)


class ReportTests(unittest.TestCase):
    def test_build_report_aggregates(self):
        pricing = PricingTable(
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
        )
        c1 = enrich_call_record(
            role="WORLD",
            provider="xai",
            model="grok-4.3",
            usage_raw={"prompt_tokens": 1000, "completion_tokens": 500},
            pricing=pricing,
        )
        c2 = enrich_call_record(
            role="FRAME:evt_1",
            provider="deepseek",
            model="deepseek-v4-flash",
            usage_raw={
                "prompt_tokens": 2000,
                "completion_tokens": 300,
                "prompt_cache_hit_tokens": 0,
                "prompt_cache_miss_tokens": 2000,
            },
            pricing=pricing,
        )
        report = build_usage_report([c1, c2], pricing=pricing)
        self.assertEqual(report["format"], "storyatom.usage/v2")
        self.assertEqual(report["totals"]["calls"], 2)
        self.assertEqual(report["totals"]["input_tokens"], 3000)
        self.assertEqual(report["totals"]["output_tokens"], 800)
        self.assertIn("xai", report["by_provider"])
        self.assertIn("deepseek", report["by_provider"])
        self.assertGreater(report["totals"]["total_cost_usd"], 0)


if __name__ == "__main__":
    unittest.main()
