"""Provider list prices (USD per 1M tokens) + billing-surface config.

Rates are **per model id**, not per provider, and that is the whole point of the
tables below. A single set of grok numbers silently prices `grok-4.5` at
`grok-4.3`'s rates — a 60% under-report on every line of the invoice, with
nothing anywhere to say so. The same holds for `deepseek-v4-pro` against
`-flash`, where the gap is 3x. Switching a model is one env var, so mispricing a
switched model has to be impossible rather than unlikely.

An id the tables do not carry raises. That is deliberate and it is the same
argument as everywhere else in this codebase: a number nobody can check is worse
than a missing one, and a silently wrong invoice is the one artifact here whose
wrongness never shows up in any output.

Verified 2026-08-09 against the providers' own pages:
  https://docs.x.ai/docs/models
  https://api-docs.deepseek.com/quick_start/pricing

xAI applies its long-context tier to **every token in the request** once the
prompt reaches the threshold — not just the tokens past it. `long_context` on a
call record therefore switches the whole line, which is what `calculator` does.

DeepSeek publishes no context tier: flat rates to a 1M window. Its pricing page
carries a standing notice that rates will rise "in the near future, with a
significant increase expected", so the verification date above is load-bearing
rather than decorative.
"""

from __future__ import annotations

import os
from dataclasses import dataclass


def _f(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or str(raw).strip() == "":
        return default
    return float(raw)


def _i(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or str(raw).strip() == "":
        return default
    return int(raw)


def _s(name: str, default: str) -> str:
    raw = os.getenv(name)
    if raw is None or str(raw).strip() == "":
        return default
    return str(raw).strip().lower()


class UnknownModelPrice(KeyError):
    """No published rate for this model id, so no honest number can be produced.

    Raised rather than defaulted. Defaulting is how `grok-4.5` gets billed at
    `grok-4.3`'s prices: every figure downstream stays plausible, the invoice
    balances against itself, and it is 60% wrong.
    """


# docs.x.ai/docs/models, verified 2026-08-09. Per 1M tokens.
#   (short_in, short_cached, short_out, long_in, long_cached, long_out)
# The long tier applies to EVERY token in a request whose prompt reaches the
# threshold. At the cache hit rates this pipeline actually runs at — 95% cached —
# `long_cached` is the number that decides the bill, so it is the one worth
# getting right: it is double, not the headline input price.
_GROK_TABLE: dict[str, tuple[float, float, float, float, float, float]] = {
    "grok-4.3": (1.25, 0.20, 2.50, 2.50, 0.40, 5.00),
    "grok-4.5": (2.00, 0.30, 6.00, 4.00, 0.60, 12.00),
}

# api-docs.deepseek.com/quick_start/pricing, verified 2026-08-09. Per 1M tokens.
#   (cache_hit_in, cache_miss_in, out).  No context tier: flat to a 1M window.
_DEEPSEEK_TABLE: dict[str, tuple[float, float, float]] = {
    "deepseek-v4-flash": (0.0028, 0.14, 0.28),
    "deepseek-v4-pro": (0.003625, 0.435, 0.87),
}


def _known(table: dict, model_id: str, provider: str) -> str:
    """The table key for this id, or a refusal naming what is priced."""
    key = (model_id or "").strip().lower()
    if key in table:
        return key
    raise UnknownModelPrice(
        f"no published {provider} price for {model_id!r}. Priced models: "
        f"{', '.join(sorted(table))}. Add it to storyatom/usage/pricing.py with "
        f"the date you read it off the provider's page, or set the rate env vars "
        f"for this run — an unpriced model must not be billed at another's rates."
    )


@dataclass(frozen=True)
class GrokRates:
    """xAI short/long context pricing, per model id (docs.x.ai)."""

    model_id: str
    short_input_per_1m: float
    short_cached_input_per_1m: float
    short_output_per_1m: float
    long_input_per_1m: float
    long_cached_input_per_1m: float
    long_output_per_1m: float
    long_context_threshold: int  # prompt tokens

    @classmethod
    def from_env(cls, model_id: str = "grok-4.3") -> "GrokRates":
        si, sc, so, li, lc, lo = _GROK_TABLE[_known(_GROK_TABLE, model_id, "xAI")]
        # The env vars override the table rather than replacing it, so a price
        # change mid-month is one variable and not an edit — and the default a
        # variable falls back to is THIS model's, never another's.
        return cls(
            model_id=model_id,
            short_input_per_1m=_f("GROK_INPUT_USD_PER_1M", si),
            short_cached_input_per_1m=_f("GROK_CACHED_INPUT_USD_PER_1M", sc),
            short_output_per_1m=_f("GROK_OUTPUT_USD_PER_1M", so),
            long_input_per_1m=_f("GROK_LONG_INPUT_USD_PER_1M", li),
            long_cached_input_per_1m=_f("GROK_LONG_CACHED_INPUT_USD_PER_1M", lc),
            long_output_per_1m=_f("GROK_LONG_OUTPUT_USD_PER_1M", lo),
            long_context_threshold=_i("GROK_LONG_CONTEXT_THRESHOLD", 200_000),
        )


@dataclass(frozen=True)
class DeepSeekRates:
    """DeepSeek pricing, per model id (api-docs.deepseek.com)."""

    model_id: str
    cache_hit_input_per_1m: float
    cache_miss_input_per_1m: float
    output_per_1m: float

    @classmethod
    def from_env(cls, model_id: str = "deepseek-v4-flash") -> "DeepSeekRates":
        hit, miss, out = _DEEPSEEK_TABLE[
            _known(_DEEPSEEK_TABLE, model_id, "DeepSeek")
        ]
        return cls(
            model_id=model_id,
            cache_hit_input_per_1m=_f("DEEPSEEK_CACHE_HIT_INPUT_USD_PER_1M", hit),
            cache_miss_input_per_1m=_f("DEEPSEEK_CACHE_MISS_INPUT_USD_PER_1M", miss),
            output_per_1m=_f("DEEPSEEK_OUTPUT_USD_PER_1M", out),
        )


@dataclass(frozen=True)
class BillingSurface:
    """
    Full billing surface knobs beyond raw token list prices.

    xAI:
      - service_tier standard | priority | batch
      - batch: 20% off all token types for grok-4.3 (docs)
      - priority: 2x after cache discount when response confirms priority
      - tool fees: USD per 1k invocations (server-side tools)
    """

    xai_service_tier: str  # standard | priority | batch
    xai_batch_discount: float  # 0.20 = 20% off
    xai_priority_multiplier: float  # 2.0
    # Only apply priority 2x when response service_tier == priority (safer)
    xai_priority_only_when_confirmed: bool
    tool_web_search_usd_per_1k: float
    tool_x_search_usd_per_1k: float
    tool_code_execution_usd_per_1k: float
    tool_attachment_search_usd_per_1k: float
    tool_collections_search_usd_per_1k: float

    @classmethod
    def from_env(cls) -> "BillingSurface":
        return cls(
            xai_service_tier=_s("STORYATOM_XAI_SERVICE_TIER", "standard"),
            xai_batch_discount=_f("STORYATOM_XAI_BATCH_DISCOUNT", 0.20),
            xai_priority_multiplier=_f("STORYATOM_XAI_PRIORITY_MULTIPLIER", 2.0),
            xai_priority_only_when_confirmed=_s(
                "STORYATOM_XAI_PRIORITY_ONLY_WHEN_CONFIRMED", "true"
            )
            in ("1", "true", "yes", "on"),
            tool_web_search_usd_per_1k=_f("STORYATOM_TOOL_WEB_SEARCH_USD_PER_1K", 5.0),
            tool_x_search_usd_per_1k=_f("STORYATOM_TOOL_X_SEARCH_USD_PER_1K", 5.0),
            tool_code_execution_usd_per_1k=_f("STORYATOM_TOOL_CODE_EXEC_USD_PER_1K", 5.0),
            tool_attachment_search_usd_per_1k=_f("STORYATOM_TOOL_ATTACHMENT_USD_PER_1K", 10.0),
            tool_collections_search_usd_per_1k=_f("STORYATOM_TOOL_COLLECTIONS_USD_PER_1K", 2.5),
        )

    def tool_rate(self, tool_name: str) -> float:
        key = (tool_name or "").strip().lower()
        table = {
            "web_search": self.tool_web_search_usd_per_1k,
            "x_search": self.tool_x_search_usd_per_1k,
            "code_execution": self.tool_code_execution_usd_per_1k,
            "code_interpreter": self.tool_code_execution_usd_per_1k,
            "attachment_search": self.tool_attachment_search_usd_per_1k,
            "collections_search": self.tool_collections_search_usd_per_1k,
            "file_search": self.tool_collections_search_usd_per_1k,
        }
        return table.get(key, 0.0)


@dataclass(frozen=True)
class PricingTable:
    grok: GrokRates
    deepseek: DeepSeekRates
    billing: BillingSurface
    currency: str = "USD"

    @classmethod
    def from_env(cls) -> "PricingTable":
        return cls(
            grok=GrokRates.from_env(os.getenv("XAI_MODEL", "grok-4.3")),
            deepseek=DeepSeekRates.from_env(os.getenv("DEEPSEEK_MODEL", "deepseek-v4-flash")),
            billing=BillingSurface.from_env(),
        )


def tokens_to_usd(tokens: int | float | None, usd_per_1m: float) -> float:
    n = float(tokens or 0)
    if n <= 0:
        return 0.0
    return (n / 1_000_000.0) * usd_per_1m


def invocations_to_usd(count: int | float | None, usd_per_1k: float) -> float:
    n = float(count or 0)
    if n <= 0 or usd_per_1k <= 0:
        return 0.0
    return (n / 1000.0) * usd_per_1k


def round_usd(value: float) -> float:
    """Money rounding to 6 decimal places (sub-cent token costs)."""
    return round(value + 1e-12, 6)


# OpenAI model pages, verified 2026-09-08. Standard USD per 1M tokens.
# https://developers.openai.com/api/docs/models/gpt-6-astra
# https://developers.openai.com/api/docs/models/gpt-5.6-sol
_OPENAI_TABLE = {
    "gpt-6-astra": (10.0, 1.0, 50.0),
    "gpt-5.6-sol": (4.0, 0.4, 20.0),
}
