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
    _OPENAI_TABLE,
    invocations_to_usd,
    round_usd,
    tokens_to_usd,
)
from storyatom.waves.spec import AGENTS, WAVE_ORDER

# Wave and agent attribution for the rollups. `waves.spec` is the roster — it has
# no I/O, no client and no store — so importing it here costs nothing and means
# the invoice cannot disagree with the pipeline about what a wave is or which
# wave an agent runs at. Re-declaring either would be a second source of truth
# that nobody updates when the roster moves.
UNKNOWN_WAVE = "unknown"
UNKNOWN_AGENT = "unknown"

_ROSTER_ORDER: dict[str, int] = {name: index for index, name in enumerate(AGENTS)}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _wave_sort_key(wave: str) -> tuple[int, str]:
    """Pipeline order, never text order.

    "2.5" sorts before "2" as a string and after "2" in the pipeline, so an
    alphabetical cost table tells the reader the wrong story about where the
    money went — and the reader has no way to notice. A wave the roster does not
    know sorts last rather than being dropped; an unattributable cost that is
    visible is a bug report, an unattributable cost that is missing is not.
    """
    try:
        return (WAVE_ORDER.index(wave), "")
    except ValueError:
        return (len(WAVE_ORDER), wave)


def _agent_sort_key(agent: str) -> tuple[int, str]:
    """Roster order within a wave; unknown names alphabetically after it."""
    return (_ROSTER_ORDER.get(agent, len(_ROSTER_ORDER)), agent)


def _call_identity(call: dict[str, Any]) -> tuple[str, str]:
    """(agent, wave) for one recorded call, from whichever shape recorded it.

    The runner stamps `agent`, `wave` and `tier` on its usage record; the CLI
    ledger writes the agent name into `role` and the wave into `request_meta`.
    Both are read, so a usage.json written before this rollup existed still
    attributes. When a record carries no wave and the agent is in the roster,
    the roster answers — that is the table's own fact, not a guess about a call.
    """
    agent = ""
    for key in ("agent", "role"):
        value = call.get(key)
        if isinstance(value, str) and value.strip():
            agent = value.strip()
            break

    meta = call.get("request_meta")
    meta = meta if isinstance(meta, dict) else {}
    wave = ""
    for source in (call, meta):
        value = source.get("wave")
        if value is not None and str(value).strip():
            wave = str(value).strip()
            break

    if not wave:
        spec = AGENTS.get(agent)
        wave = spec.wave if spec is not None else UNKNOWN_WAVE
    return (agent or UNKNOWN_AGENT, wave)


def _cached_share(bucket: dict[str, Any]) -> float:
    """Cached share of input tokens, 0.0–1.0.

    The whole wave/prefix design is a bet that most of an agent's input is a
    prefix the provider already holds. An agent whose share is low is the signal
    that its prefix broke, and a signal you have to compute by hand from two
    other columns is a signal nobody reads.
    """
    total_input = int(bucket.get("input_tokens") or 0)
    if total_input <= 0:
        return 0.0
    return round(int(bucket.get("cache_hit_tokens") or 0) / total_input, 6)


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

    if provider_l == "openai" and model_l in _OPENAI_TABLE:
        return _price_openai(model_l, norm, pricing)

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
        "invoice_items": [],
    }


def _price_openai(model, norm, pricing):
    in_rate, cache_rate, out_rate = _OPENAI_TABLE[model]
    prompt = norm["prompt_tokens"]
    output = norm["completion_tokens"]
    cached = min(prompt, norm["cache_hit_tokens"])
    uncached = prompt - cached
    raw = norm["raw"]
    details = raw.get("prompt_tokens_details") or raw.get("input_tokens_details") or {}
    writes = min(uncached, max(0, int(details.get("cache_write_tokens") or 0)))
    long_context = prompt > 272000
    if long_context:
        in_rate *= 2
        cache_rate *= 2
        out_rate *= 1.5
    reasoning = min(output, norm["reasoning_tokens"])
    input_cost = (uncached + writes * 0.25) * in_rate / 1_000_000 + cached * cache_rate / 1_000_000
    output_cost = (output - reasoning) * out_rate / 1_000_000
    reasoning_cost = reasoning * out_rate / 1_000_000
    items = []
    for category, quantity, rate in (
        ("input_uncached", uncached, in_rate), ("input_cache_hit", cached, cache_rate),
        ("cache_write_premium", writes, in_rate * 0.25),
        ("output", output - reasoning, out_rate), ("reasoning", reasoning, out_rate),
    ):
        item = _invoice_item(sku="openai_" + category, description=category.replace("_", " "),
            quantity=quantity, unit="tokens", unit_price_usd=rate/1_000_000,
            amount_usd=quantity*rate/1_000_000, provider="openai", model=model,
            category=category, rate_basis="usd_per_1m_tokens")
        if item: items.append(item)
    return {
        "provider": "openai", "model": model, "input_tokens": prompt,
        "output_tokens": output, "total_tokens": norm["total_tokens"],
        "cache_hit_tokens": cached, "cache_miss_tokens": uncached,
        "reasoning_tokens": reasoning, "image_tokens": norm["image_tokens"],
        "input_cost_usd": round_usd(input_cost), "output_cost_usd": round_usd(output_cost),
        "reasoning_cost_usd": round_usd(reasoning_cost), "tool_cost_usd": 0,
        "total_cost_usd": round_usd(input_cost + output_cost + reasoning_cost),
        "currency": pricing.currency, "pricing_note": "OpenAI Standard list-rate estimate; not an invoice",
        "billing_assumptions": ["standard_service_tier"], "long_context": long_context,
        "rates": {"input_usd_per_1m": in_rate, "cached_input_usd_per_1m": cache_rate, "output_usd_per_1m": out_rate},
        "cache_fields_present": norm["cache_fields_present"], "cache_source": norm["cache_source"],
        "invoice_items": items,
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


def _invoice_item(
    *,
    sku: str,
    description: str,
    quantity: float | int,
    unit: str,
    unit_price_usd: float,
    amount_usd: float,
    provider: str,
    model: str,
    category: str,
    rate_basis: str,
    notes: str | None = None,
) -> dict[str, Any] | None:
    """One billable invoice line. Zero-quantity / zero-amount lines are omitted."""
    qty = float(quantity or 0)
    amount = float(amount_usd or 0)
    if qty <= 0 and amount <= 0:
        return None
    item: dict[str, Any] = {
        "sku": sku,
        "description": description,
        "category": category,  # input_cache_hit | input_uncached | output | tool
        "provider": provider,
        "model": model,
        "quantity": qty if unit != "tokens" else int(qty),
        "unit": unit,
        "unit_price_usd": unit_price_usd,
        "amount_usd": round_usd(amount),
        "rate_basis": rate_basis,  # e.g. usd_per_1m_tokens | usd_per_1k_invocations
        "currency": "USD",
    }
    if notes:
        item["notes"] = notes
    return item


def _tool_invoice_items(
    tool_counts: dict[str, int],
    pricing: PricingTable,
    *,
    provider: str,
    model: str,
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for name, n in sorted(tool_counts.items()):
        rate = pricing.billing.tool_rate(name)
        amount = invocations_to_usd(n, rate)
        line = _invoice_item(
            sku=f"tool.{name}",
            description=f"Server tool: {name}",
            quantity=n,
            unit="invocations",
            unit_price_usd=rate / 1000.0,  # per invocation
            amount_usd=amount,
            provider=provider,
            model=model,
            category="tool",
            rate_basis="usd_per_1k_invocations",
            notes=f"list ${rate:.4f} per 1k invocations",
        )
        if line:
            items.append(line)
    return items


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
    ctx_label = "long-context" if long else "short-context"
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

    hit_cost = tokens_to_usd(hit, cache_rate)
    miss_cost = tokens_to_usd(miss, in_rate)
    input_cost = hit_cost + miss_cost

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
    hit_cost_adj = hit_cost * mult
    miss_cost_adj = miss_cost * mult
    input_cost_adj = input_cost * mult
    output_cost_adj = output_cost * mult
    reasoning_cost_adj = reasoning_cost * mult

    tier_note = f"tier={tier}" + (f" ×{mult:g}" if mult != 1.0 else "")
    invoice_items: list[dict[str, Any]] = []
    for line in (
        _invoice_item(
            sku=f"xai.{model}.input.cache_hit",
            description=f"xAI {model} cached input ({ctx_label})",
            quantity=hit,
            unit="tokens",
            unit_price_usd=cache_rate / 1_000_000.0,
            amount_usd=hit_cost_adj,
            provider="xai",
            model=model,
            category="input_cache_hit",
            rate_basis="usd_per_1m_tokens",
            notes=f"${cache_rate}/1M · {tier_note}",
        ),
        _invoice_item(
            sku=f"xai.{model}.input.uncached",
            description=f"xAI {model} uncached input ({ctx_label})",
            quantity=miss,
            unit="tokens",
            unit_price_usd=in_rate / 1_000_000.0,
            amount_usd=miss_cost_adj,
            provider="xai",
            model=model,
            category="input_uncached",
            rate_basis="usd_per_1m_tokens",
            notes=f"${in_rate}/1M · {tier_note}",
        ),
        _invoice_item(
            sku=f"xai.{model}.output",
            description=f"xAI {model} output ({ctx_label})",
            quantity=billed_completion,
            unit="tokens",
            unit_price_usd=out_rate / 1_000_000.0,
            amount_usd=output_cost_adj,
            provider="xai",
            model=model,
            category="output",
            rate_basis="usd_per_1m_tokens",
            notes=f"${out_rate}/1M · {tier_note}",
        ),
    ):
        if line:
            invoice_items.append(line)
    invoice_items.extend(
        _tool_invoice_items(tool_counts, pricing, provider="xai", model=model)
    )
    # Invoice lines are the bill of record (avoids component vs total rounding drift)
    inv_input = round_usd(
        sum(
            float(i["amount_usd"])
            for i in invoice_items
            if i.get("category") in ("input_cache_hit", "input_uncached")
        )
    )
    inv_output = round_usd(
        sum(float(i["amount_usd"]) for i in invoice_items if i.get("category") == "output")
    )
    inv_tools = round_usd(
        sum(float(i["amount_usd"]) for i in invoice_items if i.get("category") == "tool")
    )
    inv_total = round_usd(sum(float(i["amount_usd"]) for i in invoice_items))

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
        "input_cost_usd": inv_input if invoice_items else round_usd(input_cost_adj),
        "output_cost_usd": inv_output if invoice_items else round_usd(output_cost_adj),
        "reasoning_cost_usd": round_usd(reasoning_cost_adj),
        "tool_cost_usd": inv_tools if invoice_items else round_usd(tool_cost),
        "total_cost_usd": inv_total if invoice_items else round_usd(total),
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
        "invoice_items": invoice_items,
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

    hit_cost = tokens_to_usd(hit, d.cache_hit_input_per_1m)
    miss_cost = tokens_to_usd(miss, d.cache_miss_input_per_1m)
    input_cost = hit_cost + miss_cost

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

    invoice_items: list[dict[str, Any]] = []
    for line in (
        _invoice_item(
            sku=f"deepseek.{model}.input.cache_hit",
            description=f"DeepSeek {model} input (cache hit)",
            quantity=hit,
            unit="tokens",
            unit_price_usd=d.cache_hit_input_per_1m / 1_000_000.0,
            amount_usd=hit_cost,
            provider="deepseek",
            model=model,
            category="input_cache_hit",
            rate_basis="usd_per_1m_tokens",
            notes=f"${d.cache_hit_input_per_1m}/1M",
        ),
        _invoice_item(
            sku=f"deepseek.{model}.input.cache_miss",
            description=f"DeepSeek {model} input (cache miss)",
            quantity=miss,
            unit="tokens",
            unit_price_usd=d.cache_miss_input_per_1m / 1_000_000.0,
            amount_usd=miss_cost,
            provider="deepseek",
            model=model,
            category="input_uncached",
            rate_basis="usd_per_1m_tokens",
            notes=f"${d.cache_miss_input_per_1m}/1M",
        ),
        _invoice_item(
            sku=f"deepseek.{model}.output",
            description=f"DeepSeek {model} output",
            quantity=billed_completion,
            unit="tokens",
            unit_price_usd=d.output_per_1m / 1_000_000.0,
            amount_usd=output_cost,
            provider="deepseek",
            model=model,
            category="output",
            rate_basis="usd_per_1m_tokens",
            notes=f"${d.output_per_1m}/1M",
        ),
    ):
        if line:
            invoice_items.append(line)
    invoice_items.extend(
        _tool_invoice_items(tool_counts, pricing, provider="deepseek", model=model)
    )
    inv_input = round_usd(
        sum(
            float(i["amount_usd"])
            for i in invoice_items
            if i.get("category") in ("input_cache_hit", "input_uncached")
        )
    )
    inv_output = round_usd(
        sum(float(i["amount_usd"]) for i in invoice_items if i.get("category") == "output")
    )
    inv_tools = round_usd(
        sum(float(i["amount_usd"]) for i in invoice_items if i.get("category") == "tool")
    )
    inv_total = round_usd(sum(float(i["amount_usd"]) for i in invoice_items))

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
        "input_cost_usd": inv_input if invoice_items else round_usd(input_cost),
        "output_cost_usd": inv_output if invoice_items else round_usd(output_cost),
        "reasoning_cost_usd": round_usd(reasoning_cost),
        "tool_cost_usd": inv_tools if invoice_items else round_usd(tool_cost),
        "total_cost_usd": inv_total if invoice_items else round_usd(total),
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
        "invoice_items": invoice_items,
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
    invoice_items = list(priced.get("invoice_items") or [])
    # Stamp role on each line so project invoice can group by call/role
    for item in invoice_items:
        item["role"] = role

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
        "invoice_items": invoice_items,
        "provider_usage": normalize_provider_usage(usage_raw),
        "request_meta": request_meta or {},
        "recorded_at": _now(),
    }


def ledger_call_from_usage(usage: dict[str, Any]) -> dict[str, Any]:
    """One `usage.json` ledger entry, from a call's own flat usage record.

    `usage` is the shape the runner attaches to every call: `agent`, `wave`,
    `tier`, `model`, `provider`, `finish_reason`, `prefix_hash`, `raw` — written
    verbatim, plus `target`/`priming` merged in, to
    `agents/wave_*/**/*.usage.json`. `CallRecord.usage` in a live run carries the
    same fields before those two extra keys are added, so a live caller passes
    them in on the dict alongside it (see `cli._record_usage`).

    This is the one place that shape becomes a ledger line, so a call recorded
    while a run is live and a call rebuilt from the artifact it left on disk
    price identically — `cmd_usage`'s fallback reads the artifact straight off
    disk and hands it to this function unchanged.
    """
    return {
        "role": usage.get("agent") or "",
        "provider": usage.get("provider") or "",
        "model": usage.get("model") or "",
        "usage_raw": usage.get("raw")
        or {
            "prompt_tokens": usage.get("input_tokens"),
            "completion_tokens": usage.get("output_tokens"),
        },
        "finish_reason": usage.get("finish_reason"),
        "request_meta": {
            "wave": usage.get("wave"),
            "tier": usage.get("tier"),
            "target": usage.get("target"),
            "priming": usage.get("priming"),
            "prefix_hash": usage.get("prefix_hash"),
        },
    }


def build_usage_report(calls: list[dict[str, Any]], pricing: PricingTable | None = None) -> dict[str, Any]:
    """Aggregate call list into totals / by_provider / by_model / by_role,
    and into by_wave / by_agent / by_wave_agent.

    Always re-prices from provider_usage.raw when available so calculator upgrades
    apply retroactively on --recompute.

    `by_wave_agent` is the nested view: per wave, one line per agent that ran in
    it, plus that wave's subtotal. It is the shape the bill is actually read in —
    a run costs what its waves cost, and a wave costs what its agents cost — and
    the flat `by_wave` and `by_agent` are the same numbers sliced one axis at a
    time for anything that wants them without the nesting.
    """
    pricing = pricing or PricingTable.from_env()
    priced_calls: list[dict[str, Any]] = []
    identities: list[tuple[str, str]] = []
    for c in calls:
        identities.append(_call_identity(c))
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
        # Stamped on the priced record so the attribution survives the rebuild:
        # usage.json's `calls` are these records, and they are what the next
        # --recompute reads back.
        priced_calls[-1]["agent"], priced_calls[-1]["wave"] = identities[-1]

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
    by_wave: dict[str, dict[str, Any]] = {}
    by_agent: dict[str, dict[str, Any]] = {}
    # wave → agent → bucket, accumulated flat and nested at the end.
    per_wave_agent: dict[str, dict[str, dict[str, Any]]] = {}
    agent_waves: dict[str, set[str]] = {}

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

    for call_index, c in enumerate(priced_calls):
        agent, wave = identities[call_index]
        agent_waves.setdefault(agent, set()).add(wave)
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
            (by_wave, wave),
            (by_agent, agent),
            (per_wave_agent.setdefault(wave, {}), agent),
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

    def labelled(label: dict[str, Any], raw_bucket: dict[str, Any]) -> dict[str, Any]:
        """A rollup row: what it is, then what it cost, then its cached share."""
        out = dict(label)
        out.update(round_bucket(raw_bucket))
        out["cached_input_share"] = _cached_share(raw_bucket)
        return out

    for wave_key in list(by_wave):
        by_wave[wave_key] = labelled({"wave": wave_key}, by_wave[wave_key])
    by_wave = {w: by_wave[w] for w in sorted(by_wave, key=_wave_sort_key)}

    for agent_key in list(by_agent):
        seen = sorted(agent_waves.get(agent_key, set()), key=_wave_sort_key)
        label: dict[str, Any] = {
            "agent": agent_key,
            "wave": seen[0] if seen else UNKNOWN_WAVE,
        }
        if len(seen) > 1:
            # An agent runs at one wave. Two means a record disagrees with the
            # roster, which is worth seeing rather than picking a winner for.
            label["waves"] = seen
        by_agent[agent_key] = labelled(label, by_agent[agent_key])
    by_agent = {
        a: by_agent[a]
        for a in sorted(
            by_agent,
            key=lambda name: (
                _wave_sort_key(str(by_agent[name].get("wave") or UNKNOWN_WAVE)),
                _agent_sort_key(name),
            ),
        )
    }

    by_wave_agent: dict[str, dict[str, Any]] = {}
    for wave_key in sorted(per_wave_agent, key=_wave_sort_key):
        in_wave = per_wave_agent[wave_key]
        by_wave_agent[wave_key] = {
            "wave": wave_key,
            "agents": {
                name: labelled({"agent": name, "wave": wave_key}, in_wave[name])
                for name in sorted(in_wave, key=_agent_sort_key)
            },
            "subtotal": dict(by_wave[wave_key]),
        }

    totals = round_bucket(totals)
    totals["calls"] = len(priced_calls)
    totals["cached_input_share"] = _cached_share(totals)
    b = pricing.billing

    invoice = _aggregate_invoice(priced_calls, currency=pricing.currency)
    # Invoice grand total must match priced totals (within money rounding).
    totals["invoice_total_usd"] = invoice["grand_total_usd"]
    totals["invoice_line_count"] = invoice["line_count"]
    totals["invoice_sku_count"] = len(invoice["by_sku"])

    return {
        "format": "storyatom.usage/v4",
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
        "by_wave": by_wave,
        "by_agent": by_agent,
        "by_wave_agent": by_wave_agent,
        "invoice": invoice,
    }


def _aggregate_invoice(
    priced_calls: list[dict[str, Any]],
    *,
    currency: str = "USD",
) -> dict[str, Any]:
    """Roll per-call invoice_items into SKU totals + grand total."""
    lines: list[dict[str, Any]] = []
    by_sku: dict[str, dict[str, Any]] = {}
    by_category: dict[str, dict[str, Any]] = {}
    line_no = 0

    for call_idx, call in enumerate(priced_calls):
        for raw in call.get("invoice_items") or []:
            if not isinstance(raw, dict):
                continue
            line_no += 1
            sku = str(raw.get("sku") or "unknown")
            qty = float(raw.get("quantity") or 0)
            amount = float(raw.get("amount_usd") or 0)
            cat = str(raw.get("category") or "other")
            line = {
                "line": line_no,
                "call_index": call_idx,
                "role": raw.get("role") or call.get("role"),
                "sku": sku,
                "description": raw.get("description") or sku,
                "category": cat,
                "provider": raw.get("provider") or call.get("provider"),
                "model": raw.get("model") or call.get("model"),
                "quantity": raw.get("quantity"),
                "unit": raw.get("unit") or "tokens",
                "unit_price_usd": raw.get("unit_price_usd"),
                "amount_usd": round_usd(amount),
                "rate_basis": raw.get("rate_basis"),
                "notes": raw.get("notes"),
                "currency": currency,
            }
            lines.append(line)

            if sku not in by_sku:
                by_sku[sku] = {
                    "sku": sku,
                    "description": line["description"],
                    "category": cat,
                    "provider": line["provider"],
                    "model": line["model"],
                    "unit": line["unit"],
                    "unit_price_usd": line["unit_price_usd"],
                    "quantity": 0.0,
                    "amount_usd": 0.0,
                    "line_count": 0,
                }
            roll = by_sku[sku]
            roll["quantity"] = float(roll["quantity"]) + qty
            roll["amount_usd"] = float(roll["amount_usd"]) + amount
            roll["line_count"] = int(roll["line_count"]) + 1

            if cat not in by_category:
                by_category[cat] = {
                    "category": cat,
                    "quantity": 0.0,
                    "amount_usd": 0.0,
                    "line_count": 0,
                }
            bc = by_category[cat]
            bc["quantity"] = float(bc["quantity"]) + qty
            bc["amount_usd"] = float(bc["amount_usd"]) + amount
            bc["line_count"] = int(bc["line_count"]) + 1

    # Normalize token quantities back to int where unit is tokens
    for roll in by_sku.values():
        roll["amount_usd"] = round_usd(float(roll["amount_usd"]))
        if roll.get("unit") == "tokens":
            roll["quantity"] = int(roll["quantity"])
        else:
            roll["quantity"] = float(roll["quantity"])
    for bc in by_category.values():
        bc["amount_usd"] = round_usd(float(bc["amount_usd"]))
        # mixed units — keep float qty
        bc["quantity"] = float(bc["quantity"])

    grand = round_usd(sum(float(x["amount_usd"]) for x in lines))
    # Stable SKU order: provider, model, category priority
    cat_order = {
        "input_cache_hit": 0,
        "input_uncached": 1,
        "output": 2,
        "tool": 3,
        "other": 9,
    }
    sku_list = sorted(
        by_sku.values(),
        key=lambda r: (
            str(r.get("provider") or ""),
            str(r.get("model") or ""),
            cat_order.get(str(r.get("category") or ""), 9),
            str(r.get("sku") or ""),
        ),
    )

    return {
        "currency": currency,
        "line_count": len(lines),
        "grand_total_usd": grand,
        "lines": lines,
        "by_sku": {r["sku"]: r for r in sku_list},
        "sku_totals": sku_list,
        "by_category": by_category,
    }


def _bucket_cost_line(name: str, b: dict[str, Any]) -> str:
    """One human-readable line: model/provider → tokens + in/out costs + total."""
    return (
        f"- **{name}**: {b.get('calls', 0)} calls · "
        f"in {int(b.get('input_tokens') or 0):,} tok "
        f"(${float(b.get('input_cost_usd') or 0):.6f}) · "
        f"out {int(b.get('output_tokens') or 0):,} tok "
        f"(${float(b.get('output_cost_usd') or 0):.6f}) · "
        f"cache hit {int(b.get('cache_hit_tokens') or 0):,} · "
        f"**total ${float(b.get('total_cost_usd') or 0):.6f}**"
    )


_WAVE_TABLE_COLUMNS = (
    f"  {'WAVE / AGENT':<34} {'CALLS':>7} {'IN_TOK':>12} {'CACHED_IN':>12} "
    f"{'CACHED%':>8} {'OUT_TOK':>12} {'TOTAL_$':>12}"
)
_WAVE_TABLE_RULE = "  " + "-" * (34 + 7 + 12 + 12 + 8 + 12 + 12 + 6)


def _wave_table_row(label: str, b: dict[str, Any], *, indent: int = 0) -> str:
    name = (" " * indent + label)[:34]
    share = float(b.get("cached_input_share") or 0.0) * 100.0
    return (
        f"  {name:<34} "
        f"{int(b.get('calls') or 0):>7,} "
        f"{int(b.get('input_tokens') or 0):>12,} "
        f"{int(b.get('cache_hit_tokens') or 0):>12,} "
        f"{share:>7.1f}% "
        f"{int(b.get('output_tokens') or 0):>12,} "
        f"{float(b.get('total_cost_usd') or 0):>12.6f}"
    )


def format_wave_agent_table(report: dict[str, Any]) -> list[str]:
    """The nested bill: each wave a section, its agents the rows beneath it.

    The call count sits beside the cost because one agent is not one call —
    `cast_agent` is one, and everything from wave 5 down is one call per chunk
    across hundreds of chunks — and a four-figure cost
    with no count beside it cannot be read as cheap or expensive. The cached share sits beside both because that is the number the
    wave/prefix design is a bet on: an agent low on it has a broken prefix, and
    that is a fact about the run, not an arithmetic exercise for the reader.
    """
    # ASCII only, deliberately: this prints to a console, and a Windows cp1252
    # stdout raises UnicodeEncodeError on an arrow rather than mangling it, which
    # would take the whole `usage` command down over a decoration.
    lines = ["By wave, then agent", _WAVE_TABLE_COLUMNS]
    nested = report.get("by_wave_agent") or {}
    if not nested:
        lines.append("  (no wave usage recorded)")
        return lines

    for wave, section in nested.items():
        lines.append(f"  wave {wave}")
        agents = section.get("agents") or {}
        if not agents:
            lines.append("      (no agents recorded)")
        for name, b in agents.items():
            lines.append(_wave_table_row(name, b, indent=4))
        subtotal = section.get("subtotal") or {}
        lines.append(_wave_table_row(f"wave {wave} subtotal", subtotal, indent=2))

    totals = report.get("totals") or {}
    lines.append(_WAVE_TABLE_RULE)
    lines.append(_wave_table_row("GRAND TOTAL", totals))
    return lines


def format_usage_summary(report: dict[str, Any]) -> list[str]:
    t = report.get("totals") or {}
    inv = report.get("invoice") or {}
    cur = t.get("currency", "USD")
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
        f"- Invoice lines: {inv.get('line_count', t.get('invoice_line_count', 0))}",
        f"- **Invoice total: ${float(inv.get('grand_total_usd', t.get('total_cost_usd') or 0)):.6f} {cur}**",
        f"  - input ${t.get('input_cost_usd', 0):.6f} + output ${t.get('output_cost_usd', 0):.6f}"
        f" + tools ${t.get('tool_cost_usd', 0):.6f}",
        "",
        "### Invoice (SKU totals)",
    ]
    sku_rows = inv.get("sku_totals") or list((inv.get("by_sku") or {}).values())
    if not sku_rows:
        lines.append("- _(no invoice lines)_")
    else:
        for r in sku_rows:
            qty = r.get("quantity") or 0
            unit = r.get("unit") or "tokens"
            qty_s = f"{int(qty):,}" if unit == "tokens" else f"{qty:g}"
            lines.append(
                f"- **{r.get('sku')}**: {qty_s} {unit} · "
                f"${float(r.get('amount_usd') or 0):.6f} · "
                f"{r.get('description') or ''}"
            )
    lines.append("")
    lines.append("### By model (input / output tokens + cost)")
    by_model = report.get("by_model") or {}
    if not by_model:
        lines.append("- _(no model usage yet)_")
    else:
        for name, b in by_model.items():
            lines.append(_bucket_cost_line(name, b))
    lines.append("")
    lines.append("### By provider")
    by_provider = report.get("by_provider") or {}
    if not by_provider:
        lines.append("- _(no provider usage yet)_")
    else:
        for name, b in by_provider.items():
            lines.append(_bucket_cost_line(name, b))
    lines.append("")
    lines.append(
        "_Invoice items are estimated from provider-reported token counts × list rates "
        "(Grok short/long + cache; DeepSeek cache hit/miss + output; optional tool fees). "
        "When cache fields are absent, input is billed as full miss / uncached. "
        "Not a live provider invoice PDF._"
    )
    return lines


def compact_usage_summary(report: dict[str, Any]) -> dict[str, Any]:
    """Status/UI snapshot: totals + per-model in/out tokens and costs + invoice SKUs."""
    t = report.get("totals") or {}
    inv = report.get("invoice") or {}
    by_model_out: dict[str, Any] = {}
    for name, b in (report.get("by_model") or {}).items():
        by_model_out[name] = {
            "calls": b.get("calls", 0),
            "input_tokens": b.get("input_tokens", 0),
            "output_tokens": b.get("output_tokens", 0),
            "total_tokens": b.get("total_tokens", 0),
            "cache_hit_tokens": b.get("cache_hit_tokens", 0),
            "cache_miss_tokens": b.get("cache_miss_tokens", 0),
            "input_cost_usd": b.get("input_cost_usd", 0.0),
            "output_cost_usd": b.get("output_cost_usd", 0.0),
            "tool_cost_usd": b.get("tool_cost_usd", 0.0),
            "total_cost_usd": b.get("total_cost_usd", 0.0),
        }
    by_provider_out: dict[str, Any] = {}
    for name, b in (report.get("by_provider") or {}).items():
        by_provider_out[name] = {
            "calls": b.get("calls", 0),
            "input_tokens": b.get("input_tokens", 0),
            "output_tokens": b.get("output_tokens", 0),
            "total_tokens": b.get("total_tokens", 0),
            "cache_hit_tokens": b.get("cache_hit_tokens", 0),
            "input_cost_usd": b.get("input_cost_usd", 0.0),
            "output_cost_usd": b.get("output_cost_usd", 0.0),
            "total_cost_usd": b.get("total_cost_usd", 0.0),
        }
    sku_totals = inv.get("sku_totals") or list((inv.get("by_sku") or {}).values())
    return {
        "calls": t.get("calls"),
        "input_tokens": t.get("input_tokens"),
        "output_tokens": t.get("output_tokens"),
        "total_tokens": t.get("total_tokens"),
        "cache_hit_tokens": t.get("cache_hit_tokens"),
        "cache_miss_tokens": t.get("cache_miss_tokens"),
        "input_cost_usd": t.get("input_cost_usd"),
        "output_cost_usd": t.get("output_cost_usd"),
        "tool_cost_usd": t.get("tool_cost_usd"),
        "total_cost_usd": t.get("total_cost_usd"),
        "invoice_total_usd": inv.get("grand_total_usd", t.get("total_cost_usd")),
        "invoice_line_count": inv.get("line_count", 0),
        "currency": t.get("currency", "USD"),
        "by_model": by_model_out,
        "by_provider": by_provider_out,
        "invoice_sku_totals": sku_totals,
    }
