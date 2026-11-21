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
    ledger_call_from_usage,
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


class LedgerCallFromUsageTests(unittest.TestCase):
    """`ledger_call_from_usage` — the runner's flat call record, as a ledger line.

    This is the shape `_write_artifacts` writes verbatim to
    `agents/wave_*/<agent>[/<scope>]/*.usage.json` (plus `target`/`priming`),
    and the shape `CallRecord.usage` carries in memory. Both `cli._record_usage`
    (a live run) and `cli._rebuild_usage_from_artifacts` (a dead run's artifacts
    read back off disk) hand this function that shape and get the same ledger
    line out, which is the whole point: a resumed run's ledger and a rebuilt
    run's ledger must price identically.
    """

    def test_maps_the_runners_flat_record_onto_a_ledger_line(self):
        # The literal shape written to one call's `<slug>.usage.json`.
        artifact = {
            "agent": "aesthetic_agent",
            "wave": "1",
            "tier": "grok-4.3",
            "model": "grok-4.3",
            "provider": "xai",
            "finish_reason": "stop",
            "input_tokens": 12953,
            "output_tokens": 417,
            "prefix_hash": "deadbeef",
            "raw": {"prompt_tokens": 12953, "completion_tokens": 417},
            "target": None,
            "priming": True,
            "has_more": False,
            "parsed": True,
            "writes": ["aes_main"],
            "problems": [],
        }
        entry = ledger_call_from_usage(artifact)
        self.assertEqual(entry["role"], "aesthetic_agent")
        self.assertEqual(entry["provider"], "xai")
        self.assertEqual(entry["model"], "grok-4.3")
        self.assertEqual(entry["finish_reason"], "stop")
        self.assertEqual(entry["usage_raw"], artifact["raw"])
        self.assertEqual(
            entry["request_meta"],
            {
                "wave": "1",
                "tier": "grok-4.3",
                "target": None,
                "priming": True,
                "prefix_hash": "deadbeef",
            },
        )

        # And it prices — `build_usage_report` reads it the same as any other
        # ledger line, attributing it to wave "1" and agent "aesthetic_agent".
        report = build_usage_report([entry])
        self.assertEqual(report["totals"]["calls"], 1)
        self.assertEqual(report["totals"]["input_tokens"], 12953)
        self.assertIn("1", report["by_wave"])
        self.assertIn("aesthetic_agent", report["by_agent"])

    def test_falls_back_to_bare_token_counts_when_raw_is_missing(self):
        entry = ledger_call_from_usage(
            {"agent": "x", "provider": "xai", "model": "grok-4.3",
             "input_tokens": 10, "output_tokens": 5}
        )
        self.assertEqual(
            entry["usage_raw"], {"prompt_tokens": 10, "completion_tokens": 5}
        )


class CallArtifactKeyTests(unittest.TestCase):
    """`call_artifact_key` — the ledger's dedup key, and the artifact path.

    It has to agree with `_write_artifacts`' own `_agent_dir` + `_call_slug`
    byte for byte: this is what `_record_usage` uses to recognise a retried
    wave's calls as the *same* calls rather than new ones, so a mismatch here
    would silently turn the fix for defect (double-billed resumes) back on.
    """

    def test_matches_the_directory_and_slug_write_artifacts_uses(self):
        from storyatom.waves._runner_llm import call_artifact_key

        self.assertEqual(
            call_artifact_key("1", "aesthetic_agent", None, None),
            "agents/wave_1/aesthetic_agent/main",
        )
        self.assertEqual(
            call_artifact_key("3", "chrono_agent", "comic", "scene_0002"),
            "agents/wave_3/chrono_agent/comic/scene_0002",
        )
        # Falsy scope in every form is the same as no scope, matching
        # `agent_dir`'s own contract.
        self.assertEqual(
            call_artifact_key("3", "chrono_agent", "", "scene_1"),
            call_artifact_key("3", "chrono_agent", None, "scene_1"),
        )
        # A target with characters unsafe in a filename is sanitised the same
        # way `_call_slug` sanitises it.
        self.assertEqual(
            call_artifact_key("1", "a", None, "weird/target:name"),
            "agents/wave_1/a/weird_target_name",
        )

    def test_dialogue_source_slice_uses_windows_safe_artifact_slug(self):
        from storyatom.waves._runner_llm import call_artifact_key

        target = "source_rows_0001_0004_dlg_0001_1000"
        self.assertEqual(
            call_artifact_key("2.5", "dialogue_agent", None, target),
            "agents/wave_2.5/dialogue_agent/sr_0001_0004_d_0001_1000",
        )


class WaveAgentRollupTests(unittest.TestCase):
    """`by_wave`, `by_agent` and the nested `by_wave_agent` — the invoice read
    the way the pipeline is run rather than the way the provider bills."""

    @staticmethod
    def _ledger_call(agent, wave, *, prompt=100_000, cached=40_000, completion=10_000):
        """The shape `cli._record_usage` writes: agent in `role`, wave in meta."""
        return {
            "role": agent,
            "provider": "xai",
            "model": "grok-4.3",
            "usage_raw": {
                "prompt_tokens": prompt,
                "completion_tokens": completion,
                "prompt_tokens_details": {"cached_tokens": cached},
            },
            "request_meta": {"wave": wave},
        }

    @staticmethod
    def _runner_call(agent, wave, *, prompt=1000, cached=800, completion=100):
        """The shape `agents.runner` stamps: agent and wave on the record."""
        return {
            "agent": agent,
            "wave": wave,
            "role": agent,
            "provider": "deepseek",
            "model": "deepseek-v4-flash",
            "usage_raw": {
                "prompt_tokens": prompt,
                "completion_tokens": completion,
                "prompt_cache_hit_tokens": cached,
                "prompt_cache_miss_tokens": prompt - cached,
            },
        }

    def test_waves_sort_in_pipeline_order(self):
        from storyatom.waves.spec import WAVE_ORDER

        p = _table()
        # Fed deliberately out of order.
        calls = [
            self._ledger_call("dlgx_agent", "3.2"),
            self._ledger_call("chrono_agent", "3"),
            self._ledger_call("dialogue_agent", "2.5"),
            self._ledger_call("cast_agent", "2"),
            self._ledger_call("aesthetic_agent", "1"),
            self._ledger_call("frame_agent", "6"),
        ]
        report = build_usage_report(calls, pricing=p)
        order = list(report["by_wave"])
        self.assertEqual(order, ["1", "2", "2.5", "3", "3.2", "6"])
        # 2.5 lands between 2 and 3, where the pipeline runs it.
        self.assertLess(order.index("2"), order.index("2.5"))
        self.assertLess(order.index("2.5"), order.index("3"))
        self.assertEqual(list(report["by_wave_agent"]), order)
        # The order is WAVE_ORDER's, not one this table reproduces by luck.
        self.assertEqual(order, [w for w in WAVE_ORDER if w in set(order)])

    def test_wave_order_comes_from_the_roster_not_from_the_text(self):
        p = _table()
        # "2.6" is not a wave (the roster's own "2.7" is real, since
        # thematic_agent/choreography_agent run there — "2.6" is the closest
        # unplaceable value that still text-sorts between 2.5 and 3).
        # Sorted as text it belongs between 2.5 and 3; ordered by the
        # pipeline it is unplaceable and goes last, which is how you can see
        # that the column is not being sorted as strings.
        calls = [
            self._ledger_call("chrono_agent", "3"),
            self._ledger_call("dialogue_agent", "2.5"),
            {"role": "ghost_agent", "provider": "xai", "model": "grok-4.3",
             "usage_raw": {"prompt_tokens": 10, "completion_tokens": 1},
             "request_meta": {"wave": "2.6"}},
        ]
        order = list(build_usage_report(calls, pricing=p)["by_wave"])
        self.assertEqual(order, ["2.5", "3", "2.6"])
        self.assertNotEqual(order, sorted(order))

    def test_unknown_wave_sorts_last_and_is_not_dropped(self):
        p = _table()
        calls = [
            {"role": "mystery_agent", "provider": "xai", "model": "grok-4.3",
             "usage_raw": {"prompt_tokens": 10, "completion_tokens": 1}},
            self._ledger_call("aesthetic_agent", "1"),
        ]
        report = build_usage_report(calls, pricing=p)
        self.assertEqual(list(report["by_wave"]), ["1", "unknown"])
        self.assertEqual(report["by_wave"]["unknown"]["calls"], 1)

    def test_wave_read_from_the_roster_when_the_record_has_none(self):
        p = _table()
        # No `wave` anywhere — the roster knows cast_agent runs at wave 2.
        calls = [
            {"role": "cast_agent", "provider": "xai", "model": "grok-4.3",
             "usage_raw": {"prompt_tokens": 100, "completion_tokens": 10}}
        ]
        report = build_usage_report(calls, pricing=p)
        self.assertEqual(list(report["by_wave"]), ["2"])
        self.assertEqual(report["by_agent"]["cast_agent"]["wave"], "2")

    def test_agents_inside_a_wave_are_in_roster_order(self):
        p = _table()
        calls = [
            self._ledger_call("cultures_agent", "1"),
            self._ledger_call("visuals_agent", "1"),
            self._ledger_call("aesthetic_agent", "1"),
        ]
        report = build_usage_report(calls, pricing=p)
        names = list(report["by_wave_agent"]["1"]["agents"])
        # Roster order, not alphabetical (which would put cultures first).
        self.assertEqual(names, ["aesthetic_agent", "visuals_agent", "cultures_agent"])

    def test_fanout_agent_call_count(self):
        p = _table()
        # frame_agent is one call per chunk and there are hundreds of chunks;
        # the count is what makes the cost beside it readable.
        calls = [self._runner_call("frame_agent", "6") for _ in range(217)]
        calls.append(self._ledger_call("blocking_agent", "7"))
        report = build_usage_report(calls, pricing=p)

        self.assertEqual(report["by_agent"]["frame_agent"]["calls"], 217)
        self.assertEqual(report["by_agent"]["frame_agent"]["wave"], "6")
        self.assertEqual(report["by_wave"]["6"]["calls"], 217)
        self.assertEqual(
            report["by_wave_agent"]["6"]["agents"]["frame_agent"]["calls"], 217
        )
        self.assertEqual(report["by_wave_agent"]["6"]["subtotal"]["calls"], 217)
        self.assertEqual(report["totals"]["calls"], 218)
        self.assertEqual(report["by_agent"]["frame_agent"]["input_tokens"], 217 * 1000)

    def test_wave_subtotals_sum_to_the_grand_total(self):
        p = _table()
        calls = [
            self._ledger_call("aesthetic_agent", "1"),
            self._ledger_call("visuals_agent", "1"),
            self._ledger_call("cast_agent", "2"),
            self._ledger_call("dialogue_agent", "2.5"),
            *[self._runner_call("frame_agent", "6") for _ in range(12)],
            self._runner_call("sfx_agent", "7"),
        ]
        report = build_usage_report(calls, pricing=p)
        grand = report["totals"]["total_cost_usd"]

        wave_sum = sum(
            float(s["subtotal"]["total_cost_usd"])
            for s in report["by_wave_agent"].values()
        )
        self.assertAlmostEqual(wave_sum, grand, places=6)
        self.assertAlmostEqual(
            wave_sum, float(report["invoice"]["grand_total_usd"]), places=6
        )

        agent_sum = sum(float(b["total_cost_usd"]) for b in report["by_agent"].values())
        self.assertAlmostEqual(agent_sum, grand, places=6)

        # Each wave's own rows sum to its subtotal, and its calls to its count.
        for wave, section in report["by_wave_agent"].items():
            rows = section["agents"].values()
            self.assertAlmostEqual(
                sum(float(r["total_cost_usd"]) for r in rows),
                float(section["subtotal"]["total_cost_usd"]),
                places=6,
            )
            self.assertEqual(
                sum(int(r["calls"]) for r in rows), int(section["subtotal"]["calls"])
            )
            self.assertEqual(section["subtotal"], report["by_wave"][wave])

        self.assertEqual(
            sum(int(b["calls"]) for b in report["by_wave"].values()),
            report["totals"]["calls"],
        )

    def test_cached_share_is_computed_per_agent_and_per_wave(self):
        p = _table()
        calls = [
            # 40k of 100k cached — the prefix mostly held.
            self._ledger_call("aesthetic_agent", "1", prompt=100_000, cached=40_000),
            # Nothing cached: this is the shape of a broken prefix.
            self._ledger_call("visuals_agent", "1", prompt=100_000, cached=0),
        ]
        report = build_usage_report(calls, pricing=p)

        self.assertEqual(report["by_agent"]["aesthetic_agent"]["cached_input_share"], 0.4)
        self.assertEqual(report["by_agent"]["visuals_agent"]["cached_input_share"], 0.0)
        # The wave pools both: 40k cached of 200k input.
        self.assertEqual(report["by_wave"]["1"]["cached_input_share"], 0.2)
        self.assertEqual(
            report["by_wave_agent"]["1"]["subtotal"]["cached_input_share"], 0.2
        )
        self.assertEqual(report["totals"]["cached_input_share"], 0.2)

        # Share is hit / input, and input carries the hit — not hit / miss.
        agent = report["by_agent"]["aesthetic_agent"]
        self.assertEqual(agent["cache_hit_tokens"], 40_000)
        self.assertEqual(agent["input_tokens"], 100_000)

    def test_cached_share_of_a_zero_token_call_is_zero_not_a_divide(self):
        p = _table()
        calls = [self._ledger_call("cast_agent", "2", prompt=0, cached=0, completion=0)]
        report = build_usage_report(calls, pricing=p)
        self.assertEqual(report["by_wave"]["2"]["cached_input_share"], 0.0)

    def test_every_pre_existing_key_survives(self):
        p = _table()
        calls = [
            self._ledger_call("aesthetic_agent", "1"),
            self._runner_call("frame_agent", "6"),
        ]
        report = build_usage_report(calls, pricing=p)

        for key in (
            "format",
            "updated_at",
            "pricing",
            "calls",
            "totals",
            "by_provider",
            "by_model",
            "by_role",
            "invoice",
        ):
            self.assertIn(key, report)
        self.assertEqual(report["format"], "storyatom.usage/v4")

        for key in (
            "calls",
            "input_tokens",
            "output_tokens",
            "total_tokens",
            "cache_hit_tokens",
            "cache_miss_tokens",
            "reasoning_tokens",
            "image_tokens",
            "input_cost_usd",
            "output_cost_usd",
            "reasoning_cost_usd",
            "tool_cost_usd",
            "total_cost_usd",
            "currency",
            "calls_with_cache_fields",
            "calls_without_cache_fields",
            "invoice_total_usd",
            "invoice_line_count",
            "invoice_sku_count",
        ):
            self.assertIn(key, report["totals"])

        for store in ("by_provider", "by_model", "by_role"):
            for bucketed in report[store].values():
                for key in (
                    "calls",
                    "input_tokens",
                    "output_tokens",
                    "total_tokens",
                    "cache_hit_tokens",
                    "cache_miss_tokens",
                    "reasoning_tokens",
                    "input_cost_usd",
                    "output_cost_usd",
                    "tool_cost_usd",
                    "total_cost_usd",
                ):
                    self.assertIn(key, bucketed)

        # by_role still reads as by-agent, as the ledger comment says it does.
        self.assertIn("aesthetic_agent", report["by_role"])
        for key in ("currency", "line_count", "grand_total_usd", "lines", "by_sku",
                    "sku_totals", "by_category"):
            self.assertIn(key, report["invoice"])

    def test_rollups_survive_a_rebuild_of_the_report(self):
        p = _table()
        calls = [
            self._ledger_call("aesthetic_agent", "1"),
            *[self._runner_call("frame_agent", "6") for _ in range(5)],
        ]
        first = build_usage_report(calls, pricing=p)
        # usage.json stores the priced calls; --recompute reads those back.
        second = build_usage_report(first["calls"], pricing=p)
        self.assertEqual(list(second["by_wave"]), list(first["by_wave"]))
        self.assertEqual(second["by_agent"]["frame_agent"]["calls"], 5)
        self.assertEqual(second["by_agent"]["frame_agent"]["wave"], "6")
        self.assertEqual(
            second["totals"]["total_cost_usd"], first["totals"]["total_cost_usd"]
        )

    def test_table_prints_waves_in_order_with_counts_and_cached_share(self):
        from storyatom.usage.calculator import format_wave_agent_table

        p = _table()
        calls = [
            self._ledger_call("dialogue_agent", "2.5"),
            self._ledger_call("cast_agent", "2"),
            *[self._runner_call("frame_agent", "6") for _ in range(30)],
        ]
        report = build_usage_report(calls, pricing=p)
        text = "\n".join(format_wave_agent_table(report))

        self.assertIn("wave 2 subtotal", text)
        self.assertIn("wave 2.5 subtotal", text)
        self.assertIn("GRAND TOTAL", text)
        self.assertIn("CACHED%", text)
        self.assertLess(text.index("wave 2\n"), text.index("wave 2.5\n"))
        self.assertLess(text.index("wave 2.5\n"), text.index("wave 6\n"))
        # The fan-out count is on the agent's own row.
        frame_row = next(ln for ln in text.splitlines() if "frame_agent" in ln)
        self.assertIn("30", frame_row)
        self.assertIn("80.0%", frame_row)

    def test_table_says_so_when_there_is_nothing_to_show(self):
        from storyatom.usage.calculator import format_wave_agent_table

        text = "\n".join(format_wave_agent_table(build_usage_report([], pricing=_table())))
        self.assertIn("no wave usage recorded", text)


if __name__ == "__main__":
    unittest.main()


class PublishedRatesTests(unittest.TestCase):
    """The invoice is only worth reading if these numbers are the real ones.

    Verified 2026-08-09 against docs.x.ai/docs/models and
    api-docs.deepseek.com/quick_start/pricing. If a provider moves a price these
    fail, which is the point — a stale rate produces an invoice that balances
    against itself and is wrong, and nothing else in the system would notice.
    """

    def test_grok_4_3_matches_the_published_card(self) -> None:
        from storyatom.usage.pricing import GrokRates

        r = GrokRates.from_env("grok-4.3")
        self.assertEqual(
            (r.short_input_per_1m, r.short_cached_input_per_1m, r.short_output_per_1m),
            (1.25, 0.20, 2.50),
        )
        self.assertEqual(
            (r.long_input_per_1m, r.long_cached_input_per_1m, r.long_output_per_1m),
            (2.50, 0.40, 5.00),
        )
        self.assertEqual(r.long_context_threshold, 200_000)

    def test_grok_4_5_is_priced_as_itself(self) -> None:
        # The regression this table exists for: 4.5 costs 60% more than 4.3 and
        # a shared rate set would bill it as 4.3 with nothing to say so.
        from storyatom.usage.pricing import GrokRates

        r = GrokRates.from_env("grok-4.5")
        self.assertEqual(
            (r.short_input_per_1m, r.short_cached_input_per_1m, r.short_output_per_1m),
            (2.00, 0.30, 6.00),
        )
        self.assertEqual(
            (r.long_input_per_1m, r.long_cached_input_per_1m, r.long_output_per_1m),
            (4.00, 0.60, 12.00),
        )
        self.assertNotEqual(r.short_input_per_1m, GrokRates.from_env("grok-4.3").short_input_per_1m)

    def test_deepseek_models_are_priced_apart(self) -> None:
        from storyatom.usage.pricing import DeepSeekRates

        flash = DeepSeekRates.from_env("deepseek-v4-flash")
        pro = DeepSeekRates.from_env("deepseek-v4-pro")
        self.assertEqual(
            (flash.cache_hit_input_per_1m, flash.cache_miss_input_per_1m, flash.output_per_1m),
            (0.0028, 0.14, 0.28),
        )
        self.assertEqual(
            (pro.cache_hit_input_per_1m, pro.cache_miss_input_per_1m, pro.output_per_1m),
            (0.003625, 0.435, 0.87),
        )

    def test_an_unpriced_model_refuses_rather_than_borrowing(self) -> None:
        from storyatom.usage.pricing import DeepSeekRates, GrokRates, UnknownModelPrice

        for cls, bad in ((GrokRates, "grok-5"), (DeepSeekRates, "deepseek-v5")):
            with self.subTest(model=bad):
                with self.assertRaises(UnknownModelPrice) as caught:
                    cls.from_env(bad)
                self.assertIn(bad, str(caught.exception))
