"""Provider list prices (USD per 1M tokens) + billing-surface config.

Defaults match official docs (verified against):
  https://docs.x.ai/developers/pricing
  https://api-docs.deepseek.com/quick_start/pricing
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


@dataclass(frozen=True)
class GrokRates:
    """xAI grok-4.3 short/long context pricing (docs.x.ai)."""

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
        return cls(
            model_id=model_id,
            short_input_per_1m=_f("GROK_INPUT_USD_PER_1M", 1.25),
            short_cached_input_per_1m=_f("GROK_CACHED_INPUT_USD_PER_1M", 0.20),
            short_output_per_1m=_f("GROK_OUTPUT_USD_PER_1M", 2.50),
            long_input_per_1m=_f("GROK_LONG_INPUT_USD_PER_1M", 2.50),
            long_cached_input_per_1m=_f("GROK_LONG_CACHED_INPUT_USD_PER_1M", 0.40),
            long_output_per_1m=_f("GROK_LONG_OUTPUT_USD_PER_1M", 5.00),
            long_context_threshold=_i("GROK_LONG_CONTEXT_THRESHOLD", 200_000),
        )


@dataclass(frozen=True)
class DeepSeekRates:
    """DeepSeek-V4-Flash pricing (api-docs.deepseek.com)."""

    model_id: str
    cache_hit_input_per_1m: float
    cache_miss_input_per_1m: float
    output_per_1m: float

    @classmethod
    def from_env(cls, model_id: str = "deepseek-v4-flash") -> "DeepSeekRates":
        return cls(
            model_id=model_id,
            cache_hit_input_per_1m=_f("DEEPSEEK_CACHE_HIT_INPUT_USD_PER_1M", 0.0028),
            cache_miss_input_per_1m=_f("DEEPSEEK_CACHE_MISS_INPUT_USD_PER_1M", 0.14),
            output_per_1m=_f("DEEPSEEK_OUTPUT_USD_PER_1M", 0.28),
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
