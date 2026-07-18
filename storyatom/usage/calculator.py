"""Cost + usage calculator from provider-reported token counts.

Billing surface (list prices + multipliers) aims to mirror official APIs:
  - DeepSeek: prompt_cache_hit_tokens / prompt_cache_miss_tokens + reasoning_tokens
  - xAI: prompt_tokens_details.cached_tokens, image_tokens, reasoning_tokens,
         long-context tier, optional batch (-20%) / priority (2x), tool fees
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from storyatom.usage.pricing import (
    PricingTable,
    invocations_to_usd,
    round_usd,
    tokens_to_usd,
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _as_int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _nested_int(obj: Any, *keys: str) -> int | None:
    cur = obj
    for k in keys:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(k)
    return _as_int(cur)


def normalize_provider_usage(raw: dict[str, Any] | None) -> dict[str, Any]:
    """
    Normalize OpenAI-compatible usage blocks from xAI / DeepSeek.

    Captures:
      prompt_tokens / input_tokens
      completion_tokens / output_tokens
      DeepSeek: prompt_cache_hit_tokens, prompt_cache_miss_tokens
      xAI/OpenAI: prompt_tokens_details.cached_tokens, image_tokens
      completion_tokens_details.reasoning_tokens
      service_tier (if present on usage or sibling response fields via raw)
    """
    u = dict(raw or {})

    prompt = _as_int(u.get("prompt_tokens"))
    if prompt is None:
        prompt = _as_int(u.get("input_tokens")) or 0
    else:
        prompt = int(prompt)

    completion = _as_int(u.get("completion_tokens"))
    if completion is None:
        completion = _as_int(u.get("output_tokens")) or 0
    else:
        completion = int(completion)

    total = _as_int(u.get("total_tokens"))
    if total is None:
        total = prompt + completion

    # --- cache split ---
    # DeepSeek official fields (required in schema; may still be absent on older payloads)
    ds_hit = _as_int(u.get("prompt_cache_hit_tokens"))
    ds_miss = _as_int(u.get("prompt_cache_miss_tokens"))

    # xAI / OpenAI-style details
    ptd = u.get("prompt_tokens_details") if isinstance(u.get("prompt_tokens_details"), dict) else {}
    itd = u.get("input_tokens_details") if isinstance(u.get("input_tokens_details"), dict) else {}
    ctd = (
        u.get("completion_tokens_details")
        if isinstance(u.get("completion_tokens_details"), dict)
        else {}
    )
    otd = u.get("output_tokens_details") if isinstance(u.get("output_tokens_details"), dict) else {}

    xai_cached = _as_int(ptd.get("cached_tokens"))
    if xai_cached is None:
        xai_cached = _as_int(itd.get("cached_tokens"))
    # Some providers put cached_tokens at usage root
    if xai_cached is None:
        xai_cached = _as_int(u.get("cached_tokens"))

    image_tokens = _as_int(ptd.get("image_tokens"))
    if image_tokens is None:
        image_tokens = _as_int(itd.get("image_tokens"))
    if image_tokens is None:
        image_tokens = _as_int(u.get("image_tokens")) or 0
    else:
        image_tokens = int(image_tokens)

    audio_prompt = _as_int(ptd.get("audio_tokens")) or _as_int(itd.get("audio_tokens")) or 0
    reasoning = _as_int(ctd.get("reasoning_tokens"))
    if reasoning is None:
        reasoning = _as_int(otd.get("reasoning_tokens"))
    if reasoning is None:
        reasoning = _as_int(u.get("reasoning_tokens")) or 0
    else:
        reasoning = int(reasoning)

    audio_completion = _as_int(ctd.get("audio_tokens")) or _as_int(otd.get("audio_tokens")) or 0

    cache_fields_present = False
    hit = 0
    miss = 0
    cache_source = "none"

    if ds_hit is not None or ds_miss is not None:
        cache_fields_present = True
        cache_source = "deepseek_prompt_cache_*"
        hit = int(ds_hit or 0)
        if ds_miss is not None:
            miss = int(ds_miss)
        else:
            miss = max(0, prompt - hit)
        # Official: prompt_tokens = hit + miss
        if hit + miss != prompt and prompt > 0:
            # Trust explicit fields; if only hit given, recompute miss
            if ds_miss is None:
                miss = max(0, prompt - hit)
            elif ds_hit is None:
                hit = max(0, prompt - miss)
            else:
                # slight drift — keep provider split, note it
                pass
    elif xai_cached is not None:
        cache_fields_present = True
        cache_source = "prompt_tokens_details.cached_tokens"
        hit = max(0, int(xai_cached))
        miss = max(0, prompt - hit)
    else:
        # No provider cache breakdown: do not invent hits.
        # Bill full prompt at standard/miss rate; mark assumption explicitly.
        cache_fields_present = False
        cache_source = "assumed_no_cache_hit"
        hit = 0
        miss = prompt

    service_tier = None
    for key in ("service_tier", "xai_service_tier"):
        if u.get(key):
            service_tier = str(u.get(key)).strip().lower()
            break

    tool_calls = u.get("tool_calls") or u.get("server_side_tool_calls") or []
    if not isinstance(tool_calls, list):
        tool_calls = []

    return {
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "total_tokens": int(total),
        "cache_hit_tokens": hit,
        "cache_miss_tokens": miss,
        "cache_fields_present": cache_fields_present,
        "cache_source": cache_source,
        "image_tokens": int(image_tokens or 0),
        "audio_prompt_tokens": int(audio_prompt or 0),
        "reasoning_tokens": int(reasoning or 0),
        "audio_completion_tokens": int(audio_completion or 0),
        "service_tier": service_tier,
        "tool_calls": tool_calls,
        "raw": u,
    }


def price_call(
    *,
    provider: str,
    model: str,
    usage: dict[str, Any],
    pricing: PricingTable | None = None,
    request_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute USD cost for one call from provider token counts + billing surface."""
    pricing = pricing or PricingTable.from_env()
    norm = normalize_provider_usage(usage)
    meta = dict(request_meta or {})
    provider_l = (provider or "").strip().lower()
    model_l = (model or "").strip().lower()

    if provider_l in ("xai", "grok") or "grok" in model_l:
        return _price_grok(model or pricing.grok.model_id, norm, pricing, meta)
    if provider_l in ("deepseek",) or "deepseek" in model_l:
        return _price_deepseek(model or pricing.deepseek.model_id, norm, pricing, meta)

    return {
        "provider": provider,
        "model": model,
        "input_tokens": norm["prompt_tokens"],
        "output_tokens": norm["completion_tokens"],
        "total_tokens": norm["total_tokens"],
        "cache_hit_tokens": norm["cache_hit_tokens"],
        "cache_miss_tokens": norm["cache_miss_tokens"],
        "reasoning_tokens": norm["reasoning_tokens"],
        "image_tokens": norm["image_tokens"],
        "input_cost_usd": 0.0,
        "output_cost_usd": 0.0,
        "reasoning_cost_usd": 0.0,
        "tool_cost_usd": 0.0,
        "total_cost_usd": 0.0,
        "currency": pricing.currency,
        "pricing_note": "no rate table for provider/model",
        "billing_assumptions": ["unknown_provider"],
        "rates": {},
        "cache_fields_present": norm["cache_fields_present"],
        "cache_source": norm["cache_source"],
    }


def _apply_xai_tier_multiplier(
    amount: float,
    *,
    pricing: PricingTable,
    norm: dict[str, Any],
    meta: dict[str, Any],
    assumptions: list[str],
) -> tuple[float, str, float]:
    """Return (adjusted_amount, applied_tier, multiplier)."""
    billing = pricing.billing
    configured = (billing.xai_service_tier or "standard").lower()
    response_tier = (norm.get("service_tier") or meta.get("service_tier") or "").lower() or None

    # Prefer confirmed response tier when present
    tier = response_tier or configured

    if tier == "batch":
        mult = 1.0 - float(billing.xai_batch_discount)
        assumptions.append(f"xai_batch_discount={billing.xai_batch_discount}")
        return amount * mult, "batch", mult

    if tier == "priority":
        if billing.xai_priority_only_when_confirmed and response_tier != "priority":
            assumptions.append(
                "priority_configured_but_not_confirmed_on_response; billed_as_standard"
            )
            return amount, "standard", 1.0
        mult = float(billing.xai_priority_multiplier)
        assumptions.append(f"xai_priority_multiplier={mult}")
        return amount * mult, "priority", mult

    return amount, "standard", 1.0


def _tool_cost(
    tool_calls: list[Any],
    pricing: PricingTable,
) -> tuple[float, dict[str, int]]:
    counts: dict[str, int] = {}
    for t in tool_calls:
        if isinstance(t, str):
            name = t
            n = 1
        elif isinstance(t, dict):
            name = str(t.get("name") or t.get("tool") or t.get("type") or "unknown")
            n = int(t.get("count") or t.get("invocations") or 1)
        else:
            continue
        counts[name] = counts.get(name, 0) + n
    cost = 0.0
    for name, n in counts.items():
        cost += invocations_to_usd(n, pricing.billing.tool_rate(name))
    return cost, counts


def _price_grok(
    model: str,
    norm: dict[str, Any],
    pricing: PricingTable,
    meta: dict[str, Any],
) -> dict[str, Any]:
    g = pricing.grok
    assumptions: list[str] = []
    prompt = norm["prompt_tokens"]
    completion = norm["completion_tokens"]
    reasoning = norm["reasoning_tokens"]
    image_tokens = norm["image_tokens"]

    long = prompt >= g.long_context_threshold
    in_rate = g.long_input_per_1m if long else g.short_input_per_1m
    cache_rate = g.long_cached_input_per_1m if long else g.short_cached_input_per_1m
    out_rate = g.long_output_per_1m if long else g.short_output_per_1m
    if long:
        assumptions.append("xai_long_context_tier_all_tokens")

    hit = int(norm["cache_hit_tokens"] or 0)
    miss = int(norm["cache_miss_tokens"] or 0)
    if not norm["cache_fields_present"]:
        assumptions.append("xai_cache_fields_absent_billed_full_input_rate")
        hit = 0
        miss = prompt
    else:
        assumptions.append(f"xai_cache_source={norm['cache_source']}")

    # Image tokens: typically included in prompt_tokens; do not double-bill.
    # If image_tokens > 0 and somehow exceed prompt, bill excess at input rate.
    if image_tokens > 0:
        assumptions.append(
            "image_tokens_reported_included_in_prompt_unless_excess"
            f" image_tokens={image_tokens}"
        )

    input_cost = tokens_to_usd(hit, cache_rate) + tokens_to_usd(miss, in_rate)

    # Reasoning tokens: xAI bills as completion tokens (same output rate).
    # completion_tokens usually already includes reasoning; only add if explicit excess.
    billed_completion = completion
    if reasoning > completion:
        assumptions.append("reasoning_tokens_exceed_completion_added_delta")
        billed_completion = reasoning
    elif reasoning > 0:
        assumptions.append("reasoning_tokens_subset_of_completion_not_double_counted")

    output_cost = tokens_to_usd(billed_completion, out_rate)
    reasoning_cost = tokens_to_usd(min(reasoning, billed_completion), out_rate) if reasoning else 0.0

    tool_calls = list(norm.get("tool_calls") or []) + list(meta.get("tool_calls") or [])
    tool_cost, tool_counts = _tool_cost(tool_calls, pricing)
    if tool_counts:
        assumptions.append(f"tool_invocations={tool_counts}")

    token_subtotal = input_cost + output_cost
    token_subtotal, tier, mult = _apply_xai_tier_multiplier(
        token_subtotal, pricing=pricing, norm=norm, meta=meta, assumptions=assumptions
    )
    # Tools are separate line items (not discounted by batch/priority in our model
    # unless you want them scaled — docs say tool fees are per-call; keep unscaled)
    total = token_subtotal + tool_cost

    # Scale component costs for reporting (same multiplier as token subtotal)
    input_cost_adj = input_cost * mult
    output_cost_adj = output_cost * mult
    reasoning_cost_adj = reasoning_cost * mult

    return {
        "provider": "xai",
        "model": model,
        "input_tokens": prompt,
        "output_tokens": completion,
        "total_tokens": norm["total_tokens"],
        "cache_hit_tokens": hit,
        "cache_miss_tokens": miss,
        "reasoning_tokens": reasoning,
        "image_tokens": image_tokens,
        "long_context": long,
        "service_tier_applied": tier,
        "tier_multiplier": mult,
        "input_cost_usd": round_usd(input_cost_adj),
        "output_cost_usd": round_usd(output_cost_adj),
        "reasoning_cost_usd": round_usd(reasoning_cost_adj),
        "tool_cost_usd": round_usd(tool_cost),
        "total_cost_usd": round_usd(total),
        "currency": pricing.currency,
        "rates": {
            "input_usd_per_1m": in_rate,
            "cached_input_usd_per_1m": cache_rate,
            "output_usd_per_1m": out_rate,
            "long_context_threshold": g.long_context_threshold,
            "tier_multiplier": mult,
            "service_tier": tier,
        },
        "pricing_note": (
            f"xAI {model} list price"
            + (" long-context" if long else " short-context")
            + f" tier={tier}"
        ),
        "billing_assumptions": assumptions,
        "cache_fields_present": norm["cache_fields_present"],
        "cache_source": norm["cache_source"],
        "tool_counts": tool_counts,
    }


def _price_deepseek(
    model: str,
    norm: dict[str, Any],
    pricing: PricingTable,
    meta: dict[str, Any],
) -> dict[str, Any]:
    d = pricing.deepseek
    assumptions: list[str] = []
    prompt = norm["prompt_tokens"]
    completion = norm["completion_tokens"]
    reasoning = norm["reasoning_tokens"]
    hit = int(norm["cache_hit_tokens"] or 0)
    miss = int(norm["cache_miss_tokens"] or 0)

    if not norm["cache_fields_present"]:
        # Official schema always returns hit+miss; if missing (legacy sample),
        # bill full prompt as miss and flag clearly.
        assumptions.append(
            "deepseek_cache_fields_absent_assumed_full_miss"
            " (provider schema normally returns prompt_cache_hit/miss)"
        )
        hit = 0
        miss = prompt
    else:
        assumptions.append(f"deepseek_cache_source={norm['cache_source']}")
        if hit + miss != prompt and prompt > 0:
            assumptions.append(
                f"deepseek_cache_split_sum_mismatch hit+miss={hit + miss} prompt={prompt}"
            )

    input_cost = tokens_to_usd(hit, d.cache_hit_input_per_1m) + tokens_to_usd(
        miss, d.cache_miss_input_per_1m
    )

    # Reasoning tokens are part of completion for DeepSeek thinking mode;
    # bill completion once at output rate; surface reasoning for transparency.
    billed_completion = completion
    if reasoning > completion:
        assumptions.append("reasoning_tokens_exceed_completion_added_delta")
        billed_completion = reasoning
    elif reasoning > 0:
        assumptions.append(
            "reasoning_tokens_subset_of_completion_billed_once_at_output_rate"
        )

    output_cost = tokens_to_usd(billed_completion, d.output_per_1m)
    reasoning_cost = (
        tokens_to_usd(min(reasoning, billed_completion), d.output_per_1m) if reasoning else 0.0
    )

    tool_calls = list(norm.get("tool_calls") or []) + list(meta.get("tool_calls") or [])
    tool_cost, tool_counts = _tool_cost(tool_calls, pricing)
    if tool_counts:
        assumptions.append(f"tool_invocations={tool_counts}")

    total = input_cost + output_cost + tool_cost

    return {
        "provider": "deepseek",
        "model": model,
        "input_tokens": prompt,
        "output_tokens": completion,
        "total_tokens": norm["total_tokens"],
        "cache_hit_tokens": hit,
        "cache_miss_tokens": miss,
        "reasoning_tokens": reasoning,
        "image_tokens": norm.get("image_tokens") or 0,
        "input_cost_usd": round_usd(input_cost),
        "output_cost_usd": round_usd(output_cost),
        "reasoning_cost_usd": round_usd(reasoning_cost),
        "tool_cost_usd": round_usd(tool_cost),
        "total_cost_usd": round_usd(total),
        "currency": pricing.currency,
        "rates": {
            "cache_hit_input_usd_per_1m": d.cache_hit_input_per_1m,
            "cache_miss_input_usd_per_1m": d.cache_miss_input_per_1m,
            "output_usd_per_1m": d.output_per_1m,
        },
        "pricing_note": "DeepSeek-V4-Flash schedule (cache hit/miss input + output)",
        "billing_assumptions": assumptions,
        "cache_fields_present": norm["cache_fields_present"],
        "cache_source": norm["cache_source"],
        "tool_counts": tool_counts,
    }


def enrich_call_record(
    *,
    role: str,
    provider: str,
    model: str,
    usage_raw: dict[str, Any] | None,
    finish_reason: str | None = None,
    pricing: PricingTable | None = None,
    request_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    priced = price_call(
        provider=provider,
        model=model,
        usage=usage_raw or {},
        pricing=pricing,
        request_meta=request_meta,
    )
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
        "reasoning_tokens": priced.get("reasoning_tokens", 0),
        "image_tokens": priced.get("image_tokens", 0),
        "cache_fields_present": priced.get("cache_fields_present"),
        "cache_source": priced.get("cache_source"),
        "service_tier_applied": priced.get("service_tier_applied"),
        "input_cost_usd": priced["input_cost_usd"],
        "output_cost_usd": priced["output_cost_usd"],
        "reasoning_cost_usd": priced.get("reasoning_cost_usd", 0.0),
        "tool_cost_usd": priced.get("tool_cost_usd", 0.0),
        "total_cost_usd": priced["total_cost_usd"],
        "currency": priced["currency"],
        "rates": priced.get("rates") or {},
        "pricing_note": priced.get("pricing_note"),
        "billing_assumptions": priced.get("billing_assumptions") or [],
        "long_context": priced.get("long_context"),
        "tool_counts": priced.get("tool_counts") or {},
        "provider_usage": normalize_provider_usage(usage_raw),
        "request_meta": request_meta or {},
        "recorded_at": _now(),
    }


def build_usage_report(calls: list[dict[str, Any]], pricing: PricingTable | None = None) -> dict[str, Any]:
    """Aggregate call list into totals / by_provider / by_model / by_role.

    Always re-prices from provider_usage.raw when available so calculator upgrades
    apply retroactively on --recompute.
    """
    pricing = pricing or PricingTable.from_env()
    priced_calls: list[dict[str, Any]] = []
    for c in calls:
        usage_raw = None
        pu = c.get("provider_usage")
        if isinstance(pu, dict) and isinstance(pu.get("raw"), dict):
            usage_raw = pu["raw"]
        elif isinstance(c.get("usage_raw"), dict):
            usage_raw = c["usage_raw"]
        else:
            usage_raw = {
                "prompt_tokens": c.get("input_tokens"),
                "completion_tokens": c.get("output_tokens"),
                "prompt_cache_hit_tokens": c.get("cache_hit_tokens"),
                "prompt_cache_miss_tokens": c.get("cache_miss_tokens"),
            }
            # Only include cache fields if they were actually present historically
            if not c.get("cache_fields_present") and not (
                c.get("cache_hit_tokens") or c.get("cache_miss_tokens")
            ):
                usage_raw.pop("prompt_cache_hit_tokens", None)
                usage_raw.pop("prompt_cache_miss_tokens", None)

        priced_calls.append(
            enrich_call_record(
                role=str(c.get("role") or "unknown"),
                provider=str(c.get("provider") or ""),
                model=str(c.get("model") or ""),
                usage_raw=usage_raw,
                finish_reason=c.get("finish_reason"),
                pricing=pricing,
                request_meta=c.get("request_meta") if isinstance(c.get("request_meta"), dict) else {},
            )
        )

    totals = {
        "calls": len(priced_calls),
        "input_tokens": 0,
        "output_tokens": 0,
        "total_tokens": 0,
        "cache_hit_tokens": 0,
        "cache_miss_tokens": 0,
        "reasoning_tokens": 0,
        "image_tokens": 0,
        "input_cost_usd": 0.0,
        "output_cost_usd": 0.0,
        "reasoning_cost_usd": 0.0,
        "tool_cost_usd": 0.0,
        "total_cost_usd": 0.0,
        "currency": pricing.currency,
        "calls_with_cache_fields": 0,
        "calls_without_cache_fields": 0,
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
                "cache_hit_tokens": 0,
                "cache_miss_tokens": 0,
                "reasoning_tokens": 0,
                "input_cost_usd": 0.0,
                "output_cost_usd": 0.0,
                "tool_cost_usd": 0.0,
                "total_cost_usd": 0.0,
            }
        return store[key]

    for c in priced_calls:
        tin = int(c.get("input_tokens") or 0)
        tout = int(c.get("output_tokens") or 0)
        ttot = int(c.get("total_tokens") or (tin + tout))
        cin = float(c.get("input_cost_usd") or 0)
        cout = float(c.get("output_cost_usd") or 0)
        creas = float(c.get("reasoning_cost_usd") or 0)
        ctool = float(c.get("tool_cost_usd") or 0)
        ctot = float(c.get("total_cost_usd") or (cin + cout + ctool))
        ch = int(c.get("cache_hit_tokens") or 0)
        cm = int(c.get("cache_miss_tokens") or 0)
        rt = int(c.get("reasoning_tokens") or 0)
        it = int(c.get("image_tokens") or 0)

        totals["input_tokens"] += tin
        totals["output_tokens"] += tout
        totals["total_tokens"] += ttot
        totals["cache_hit_tokens"] += ch
        totals["cache_miss_tokens"] += cm
        totals["reasoning_tokens"] += rt
        totals["image_tokens"] += it
        totals["input_cost_usd"] += cin
        totals["output_cost_usd"] += cout
        totals["reasoning_cost_usd"] += creas
        totals["tool_cost_usd"] += ctool
        totals["total_cost_usd"] += ctot
        if c.get("cache_fields_present"):
            totals["calls_with_cache_fields"] += 1
        else:
            totals["calls_without_cache_fields"] += 1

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
            b["cache_hit_tokens"] += ch
            b["cache_miss_tokens"] += cm
            b["reasoning_tokens"] += rt
            b["input_cost_usd"] += cin
            b["output_cost_usd"] += cout
            b["tool_cost_usd"] += ctool
            b["total_cost_usd"] += ctot

    def round_bucket(b: dict[str, Any]) -> dict[str, Any]:
        out = dict(b)
        for k in (
            "input_cost_usd",
            "output_cost_usd",
            "reasoning_cost_usd",
            "tool_cost_usd",
            "total_cost_usd",
        ):
            if k in out:
                out[k] = round_usd(float(out.get(k) or 0))
        return out

    for store in (by_provider, by_model, by_role):
        for k in list(store.keys()):
            store[k] = round_bucket(store[k])

    totals = round_bucket(totals)
    totals["calls"] = len(priced_calls)
    b = pricing.billing

    return {
        "format": "storyatom.usage/v3",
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
                "service_tier": b.xai_service_tier,
                "batch_discount": b.xai_batch_discount,
                "priority_multiplier": b.xai_priority_multiplier,
                "source": "https://docs.x.ai/developers/pricing",
            },
            "deepseek_v4_flash": {
                "model": pricing.deepseek.model_id,
                "cache_hit_input_usd_per_1m": pricing.deepseek.cache_hit_input_per_1m,
                "cache_miss_input_usd_per_1m": pricing.deepseek.cache_miss_input_per_1m,
                "output_usd_per_1m": pricing.deepseek.output_per_1m,
                "source": "https://api-docs.deepseek.com/quick_start/pricing",
            },
            "tools_usd_per_1k": {
                "web_search": b.tool_web_search_usd_per_1k,
                "x_search": b.tool_x_search_usd_per_1k,
                "code_execution": b.tool_code_execution_usd_per_1k,
                "attachment_search": b.tool_attachment_search_usd_per_1k,
                "collections_search": b.tool_collections_search_usd_per_1k,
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
        f"- Format: {report.get('format', 'usage')}",
        f"- Calls: {t.get('calls', 0)} "
        f"(cache fields present on {t.get('calls_with_cache_fields', 0)}; "
        f"absent on {t.get('calls_without_cache_fields', 0)})",
        f"- Input tokens (provider): {t.get('input_tokens', 0):,}",
        f"- Output tokens (provider): {t.get('output_tokens', 0):,}",
        f"- Reasoning tokens: {t.get('reasoning_tokens', 0):,}",
        f"- Image tokens: {t.get('image_tokens', 0):,}",
        f"- Total tokens: {t.get('total_tokens', 0):,}",
        f"- Cache hit / miss: {t.get('cache_hit_tokens', 0):,} / {t.get('cache_miss_tokens', 0):,}",
        f"- Estimated cost: ${t.get('total_cost_usd', 0):.6f} {t.get('currency', 'USD')}",
        f"  - input ${t.get('input_cost_usd', 0):.6f} + output ${t.get('output_cost_usd', 0):.6f}"
        f" + tools ${t.get('tool_cost_usd', 0):.6f}",
        "",
        "### By provider",
    ]
    for name, b in (report.get("by_provider") or {}).items():
        lines.append(
            f"- **{name}**: {b.get('total_tokens', 0):,} tokens · "
            f"${b.get('total_cost_usd', 0):.6f} "
            f"(in {b.get('input_tokens', 0):,} / out {b.get('output_tokens', 0):,} "
            f"/ cache hit {b.get('cache_hit_tokens', 0):,})"
        )
    lines.append("")
    lines.append("### By model")
    for name, b in (report.get("by_model") or {}).items():
        lines.append(
            f"- **{name}**: {b.get('calls', 0)} calls · "
            f"{b.get('total_tokens', 0):,} tokens · ${b.get('total_cost_usd', 0):.6f}"
        )
    return lines
