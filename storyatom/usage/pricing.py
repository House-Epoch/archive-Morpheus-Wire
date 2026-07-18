"""Provider list prices (USD per 1M tokens). Overridable via env."""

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
class PricingTable:
    grok: GrokRates
    deepseek: DeepSeekRates
    currency: str = "USD"

    @classmethod
    def from_env(cls) -> "PricingTable":
        return cls(
            grok=GrokRates.from_env(os.getenv("XAI_MODEL", "grok-4.3")),
            deepseek=DeepSeekRates.from_env(os.getenv("DEEPSEEK_MODEL", "deepseek-v4-flash")),
        )


def tokens_to_usd(tokens: int | float | None, usd_per_1m: float) -> float:
    n = float(tokens or 0)
    if n <= 0:
        return 0.0
    return (n / 1_000_000.0) * usd_per_1m


def round_usd(value: float) -> float:
    """Money rounding to 6 decimal places (sub-cent token costs)."""
    return round(value + 1e-12, 6)
