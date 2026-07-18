"""Cost + usage calculator from provider-reported token counts."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from storyatom.usage.pricing import PricingTable, round_usd, tokens_to_usd


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalize_provider_usage(raw: dict[str, Any] | None) -> dict[str, Any]:
    """
    Normalize OpenAI-compatible usage blocks from xAI / DeepSeek.

    Expected fields (when present):
      prompt_tokens, completion_tokens, total_tokens
      prompt_cache_hit_tokens, prompt_cache_miss_tokens  (DeepSeek)
      prompt_tokens_details.cached_tokens                 (xAI-style)
    """
    u = dict(raw or {})
    prompt = int(u.get("prompt_tokens") or 0)
    completion = int(u.get("completion_tokens") or 0)
    total = int(u.get("total_tokens") or (prompt + completion))

    cache_hit = u.get("prompt_cache_hit_tokens")
    cache_miss = u.get("prompt_cache_miss_tokens")
    if cache_hit is None and isinstance(u.get("prompt_tokens_details"), dict):
        cache_hit = u["prompt_tokens_details"].get("cached_tokens")
    if cache_hit is None and isinstance(u.get("input_tokens_details"), dict):
        cache_hit = u["input_tokens_details"].get("cached_tokens")

    hit = int(cache_hit or 0)
    if cache_miss is not None:
        miss = int(cache_miss)
    elif hit > 0 and prompt > 0:
        miss = max(0, prompt - hit)
    else:
        miss = prompt  # no cache detail → bill full prompt as miss / full input

    if hit + miss != prompt and prompt > 0 and hit > 0:
        # Prefer explicit parts when they disagree slightly with prompt total
        miss = max(0, prompt - hit)

    return {
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "total_tokens": total,
        "cache_hit_tokens": hit if hit > 0 else 0,
        "cache_miss_tokens": miss if prompt > 0 else 0,
        "raw": u,
    }


def price_call(
    *,
    provider: str,
    model: str,
    usage: dict[str, Any],
    pricing: PricingTable | None = None,
) -> dict[str, Any]:
    """Compute USD cost for one call from provider token counts."""
    pricing = pricing or PricingTable.from_env()
    norm = normalize_provider_usage(usage)
    provider_l = (provider or "").strip().lower()
    model_l = (model or "").strip().lower()

    if provider_l in ("xai", "grok") or "grok" in model_l:
        return _price_grok(model or pricing.grok.model_id, norm, pricing)
    if provider_l in ("deepseek",) or "deepseek" in model_l:
        return _price_deepseek(model or pricing.deepseek.model_id, norm, pricing)

    # Unknown: still sum tokens, cost 0 with note
    return {
        "provider": provider,
        "model": model,
        "input_tokens": norm["prompt_tokens"],
        "output_tokens": norm["completion_tokens"],
        "total_tokens": norm["total_tokens"],
        "cache_hit_tokens": norm["cache_hit_tokens"],
        "cache_miss_tokens": norm["cache_miss_tokens"],
        "input_cost_usd": 0.0,
        "output_cost_usd": 0.0,
        "total_cost_usd": 0.0,
        "currency": pricing.currency,
        "pricing_note": "no rate table for provider/model",
        "rates": {},
    }


def _price_grok(model: str, norm: dict[str, Any], pricing: PricingTable) -> dict[str, Any]:
    g = pricing.grok
    prompt = norm["prompt_tokens"]
    completion = norm["completion_tokens"]
    long = prompt >= g.long_context_threshold
    in_rate = g.long_input_per_1m if long else g.short_input_per_1m
    cache_rate = g.long_cached_input_per_1m if long else g.short_cached_input_per_1m
    out_rate = g.long_output_per_1m if long else g.short_output_per_1m

    hit = norm["cache_hit_tokens"]
    miss = norm["cache_miss_tokens"] if norm["cache_hit_tokens"] or norm["cache_miss_tokens"] else prompt
    if hit == 0 and miss == 0 and prompt > 0:
        miss = prompt

    # When no cache detail, miss == prompt and hit == 0
    if hit == 0:
        input_cost = tokens_to_usd(prompt, in_rate)
        miss = prompt
    else:
        input_cost = tokens_to_usd(hit, cache_rate) + tokens_to_usd(miss, in_rate)

    output_cost = tokens_to_usd(completion, out_rate)
    total = input_cost + output_cost
    return {
        "provider": "xai",
        "model": model,
        "input_tokens": prompt,
        "output_tokens": completion,
        "total_tokens": norm["total_tokens"],
        "cache_hit_tokens": hit,
        "cache_miss_tokens": miss,
        "long_context": long,
        "input_cost_usd": round_usd(input_cost),
        "output_cost_usd": round_usd(output_cost),
        "total_cost_usd": round_usd(total),
        "currency": pricing.currency,
        "rates": {
            "input_usd_per_1m": in_rate,
            "cached_input_usd_per_1m": cache_rate,
            "output_usd_per_1m": out_rate,
            "long_context_threshold": g.long_context_threshold,
        },
        "pricing_note": "xAI grok-4.3 schedule" + (" (long context)" if long else " (short context)"),
    }


def _price_deepseek(model: str, norm: dict[str, Any], pricing: PricingTable) -> dict[str, Any]:
    d = pricing.deepseek
    prompt = norm["prompt_tokens"]
    completion = norm["completion_tokens"]
    hit = norm["cache_hit_tokens"]
    miss = norm["cache_miss_tokens"]

    if hit == 0 and miss == 0 and prompt > 0:
        # No cache breakdown from provider → bill all as cache miss (conservative)
        miss = prompt

    input_cost = tokens_to_usd(hit, d.cache_hit_input_per_1m) + tokens_to_usd(
        miss, d.cache_miss_input_per_1m
    )
    output_cost = tokens_to_usd(completion, d.output_per_1m)
    total = input_cost + output_cost
    return {
        "provider": "deepseek",
        "model": model,
        "input_tokens": prompt,
        "output_tokens": completion,
        "total_tokens": norm["total_tokens"],
        "cache_hit_tokens": hit,
        "cache_miss_tokens": miss,
        "input_cost_usd": round_usd(input_cost),
        "output_cost_usd": round_usd(output_cost),
        "total_cost_usd": round_usd(total),
        "currency": pricing.currency,
        "rates": {
            "cache_hit_input_usd_per_1m": d.cache_hit_input_per_1m,
            "cache_miss_input_usd_per_1m": d.cache_miss_input_per_1m,
            "output_usd_per_1m": d.output_per_1m,
        },
        "pricing_note": "DeepSeek-V4-Flash schedule (cache hit/miss input)",
    }


def enrich_call_record(
    *,
    role: str,
    provider: str,
    model: str,
    usage_raw: dict[str, Any] | None,
    finish_reason: str | None = None,
    pricing: PricingTable | None = None,
) -> dict[str, Any]:
    priced = price_call(provider=provider, model=model, usage=usage_raw or {}, pricing=pricing)
    return {
        "role": role,
        "provider": priced["provider"],
        "model": priced["model"],
        "finish_reason": finish_reason,
        "input_tokens": priced["input_tokens"],
        "output_tokens": priced["output_tokens"],
        "total_tokens": priced["total_tokens"],
        "cache_hit_tokens": priced.get("cache_hit_tokens", 0),
        "cache_miss_tokens": priced.get("cache_miss_tokens", 0),
        "input_cost_usd": priced["input_cost_usd"],
        "output_cost_usd": priced["output_cost_usd"],
        "total_cost_usd": priced["total_cost_usd"],
        "currency": priced["currency"],
        "rates": priced.get("rates") or {},
        "pricing_note": priced.get("pricing_note"),
        "long_context": priced.get("long_context"),
        "provider_usage": normalize_provider_usage(usage_raw),
        "recorded_at": _now(),
    }


def build_usage_report(calls: list[dict[str, Any]], pricing: PricingTable | None = None) -> dict[str, Any]:
    """Aggregate call list into totals / by_provider / by_model / by_role."""
    pricing = pricing or PricingTable.from_env()
    # Re-price any legacy calls missing costs using stored provider_usage or tokens
    priced_calls: list[dict[str, Any]] = []
    for c in calls:
        if "total_cost_usd" in c and "input_tokens" in c:
            priced_calls.append(c)
            continue
        usage_raw = (c.get("provider_usage") or {}).get("raw") or {
            "prompt_tokens": c.get("input_tokens"),
            "completion_tokens": c.get("output_tokens"),
        }
        priced_calls.append(
            enrich_call_record(
                role=str(c.get("role") or "unknown"),
                provider=str(c.get("provider") or ""),
                model=str(c.get("model") or ""),
                usage_raw=usage_raw,
                finish_reason=c.get("finish_reason"),
                pricing=pricing,
            )
        )

    totals = {
        "calls": len(priced_calls),
        "input_tokens": 0,
        "output_tokens": 0,
        "total_tokens": 0,
        "cache_hit_tokens": 0,
        "cache_miss_tokens": 0,
        "input_cost_usd": 0.0,
        "output_cost_usd": 0.0,
        "total_cost_usd": 0.0,
        "currency": pricing.currency,
    }

    by_provider: dict[str, dict[str, Any]] = {}
    by_model: dict[str, dict[str, Any]] = {}
    by_role: dict[str, dict[str, Any]] = {}

    def bucket(store: dict[str, dict[str, Any]], key: str) -> dict[str, Any]:
        if key not in store:
            store[key] = {
                "calls": 0,
                "input_tokens": 0,
                "output_tokens": 0,
                "total_tokens": 0,
                "input_cost_usd": 0.0,
                "output_cost_usd": 0.0,
                "total_cost_usd": 0.0,
            }
        return store[key]

    for c in priced_calls:
        tin = int(c.get("input_tokens") or 0)
        tout = int(c.get("output_tokens") or 0)
        ttot = int(c.get("total_tokens") or (tin + tout))
        cin = float(c.get("input_cost_usd") or 0)
        cout = float(c.get("output_cost_usd") or 0)
        ctot = float(c.get("total_cost_usd") or (cin + cout))
        ch = int(c.get("cache_hit_tokens") or 0)
        cm = int(c.get("cache_miss_tokens") or 0)

        totals["input_tokens"] += tin
        totals["output_tokens"] += tout
        totals["total_tokens"] += ttot
        totals["cache_hit_tokens"] += ch
        totals["cache_miss_tokens"] += cm
        totals["input_cost_usd"] += cin
        totals["output_cost_usd"] += cout
        totals["total_cost_usd"] += ctot

        for store, key in (
            (by_provider, str(c.get("provider") or "unknown")),
            (by_model, str(c.get("model") or "unknown")),
            (by_role, str(c.get("role") or "unknown")),
        ):
            b = bucket(store, key)
            b["calls"] += 1
            b["input_tokens"] += tin
            b["output_tokens"] += tout
            b["total_tokens"] += ttot
            b["input_cost_usd"] += cin
            b["output_cost_usd"] += cout
            b["total_cost_usd"] += ctot

    def round_bucket(b: dict[str, Any]) -> dict[str, Any]:
        out = dict(b)
        for k in ("input_cost_usd", "output_cost_usd", "total_cost_usd"):
            out[k] = round_usd(float(out.get(k) or 0))
        return out

    for store in (by_provider, by_model, by_role):
        for k in list(store.keys()):
            store[k] = round_bucket(store[k])

    totals = round_bucket(totals)
    totals["calls"] = len(priced_calls)

    return {
        "format": "storyatom.usage/v2",
        "updated_at": _now(),
        "pricing": {
            "currency": pricing.currency,
            "grok_4_3": {
                "model": pricing.grok.model_id,
                "short_input_usd_per_1m": pricing.grok.short_input_per_1m,
                "short_cached_input_usd_per_1m": pricing.grok.short_cached_input_per_1m,
                "short_output_usd_per_1m": pricing.grok.short_output_per_1m,
                "long_input_usd_per_1m": pricing.grok.long_input_per_1m,
                "long_cached_input_usd_per_1m": pricing.grok.long_cached_input_per_1m,
                "long_output_usd_per_1m": pricing.grok.long_output_per_1m,
                "long_context_threshold": pricing.grok.long_context_threshold,
                "source": "https://docs.x.ai/developers/pricing",
            },
            "deepseek_v4_flash": {
                "model": pricing.deepseek.model_id,
                "cache_hit_input_usd_per_1m": pricing.deepseek.cache_hit_input_per_1m,
                "cache_miss_input_usd_per_1m": pricing.deepseek.cache_miss_input_per_1m,
                "output_usd_per_1m": pricing.deepseek.output_per_1m,
                "source": "https://api-docs.deepseek.com/quick_start/pricing",
            },
        },
        "calls": priced_calls,
        "totals": totals,
        "by_provider": by_provider,
        "by_model": by_model,
        "by_role": by_role,
    }


def format_usage_summary(report: dict[str, Any]) -> list[str]:
    t = report.get("totals") or {}
    lines = [
        "## Usage & cost",
        "",
        f"- Calls: {t.get('calls', 0)}",
        f"- Input tokens (provider): {t.get('input_tokens', 0):,}",
        f"- Output tokens (provider): {t.get('output_tokens', 0):,}",
        f"- Total tokens: {t.get('total_tokens', 0):,}",
        f"- Cache hit tokens: {t.get('cache_hit_tokens', 0):,}",
        f"- Estimated cost: ${t.get('total_cost_usd', 0):.6f} {t.get('currency', 'USD')}",
        f"  - input ${t.get('input_cost_usd', 0):.6f} + output ${t.get('output_cost_usd', 0):.6f}",
        "",
        "### By provider",
    ]
    for name, b in (report.get("by_provider") or {}).items():
        lines.append(
            f"- **{name}**: {b.get('total_tokens', 0):,} tokens · "
            f"${b.get('total_cost_usd', 0):.6f} "
            f"(in {b.get('input_tokens', 0):,} / out {b.get('output_tokens', 0):,})"
        )
    lines.append("")
    lines.append("### By model")
    for name, b in (report.get("by_model") or {}).items():
        lines.append(
            f"- **{name}**: {b.get('calls', 0)} calls · "
            f"{b.get('total_tokens', 0):,} tokens · ${b.get('total_cost_usd', 0):.6f}"
        )
    return lines
