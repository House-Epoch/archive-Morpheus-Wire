"""Local provider-price reference data and cost estimators.

This module contains advisory provider list prices only. It does not model
subscriptions, user billing, payment processing, cloud infrastructure, or
account balances. Provider rates can change; estimates are not provider quotes.
"""
from __future__ import annotations

from typing import Any

MODEL_COSTS: dict[str, dict[str, Any]] = {
    "prunaai/p-image":            {"unit": "image",  "usd": 0.005,  "use": "Cast reference image / crowd group plate (= 1 credit floor)"},
    "prunaai/p-image-upscale":    {"unit": "image",  "usd": 0.005,  "use": "Live-action upscale (1-8MP)"},
    "prunaai/p-image-edit":       {"unit": "image",  "usd": 0.01,   "use": "Media-style restyle of an existing image"},
    "google/nano-banana-2":       {"unit": "image",  "usd": 0.039,  "use": "Frame composition (1K)"},
    "google/nano-banana-2-lite":  {"unit": "image",  "usd": 0.034,  "use": "Primary image lane (cast/frame/grid, 1K)"},
    "google/nano-banana-pro":     {"unit": "image",  "usd": 0.15,   "use": "Location grid / frame (1K-2K)"},
    "google/nano-banana-pro-4k":  {"unit": "image",  "usd": 0.30,   "use": "Frame fallback (4K = pro x2 multiplier)"},
    "grok-imagine-image-pro":     {"unit": "image",  "usd": 0.05,   "use": "xAI image rescue"},
    # Comic page route (handlers/models.py). Replicate publishes no per-image
    # number for this SKU; the rate card carries a declared ceiling.
    "openai/gpt-image-2":         {"unit": "image",  "usd": 0.25,   "use": "Comic page render (Replicate, declared ceiling)"},
    "bytedance/seedream-4.5":     {"unit": "image",  "usd": 0.04,   "use": "Image (alt SKU)"},
    "xai/grok-imagine-r2v":       {"unit": "second", "usd": 0.05,   "use": "Reference-to-video (via Replicate; 720p bills x1.4 = $0.07/s)"},
    # Native xAI video SKU (api.x.ai/v1/videos). CORRECTED 2026-08-05: this is
    # the 480p rate, not a flat all-resolution price. docs.x.ai tiers it
    # 480p $0.08 / 720p $0.14 / 1080p $0.25, so dropping to 480p is a real
    # 43% saving against 720p rather than the no-op previously recorded here.
    # Media input bills on top at $0.01/image.
    "grok-imagine-video-1.5":     {"unit": "second", "usd": 0.08,   "use": "Reference-to-video (native xAI, 480p base)"},
    "xai/grok-imagine-video-extension": {"unit": "second", "usd": 0.05, "use": "Dialogue extension loop"},
    "bytedance/seedance-2.0-fast": {"unit": "second", "usd": 0.022, "use": "Transition clips"},
    "bytedance/seedance-2.5":     {"unit": "second", "usd": 0.1028, "use": "Animation video clips (Replicate, 480p)"},
    "bytedance/seedance-2.5/image-to-video":     {"unit": "second", "usd": 0.1028, "use": "Animation video clips (Higgsfield, 480p I2V)"},
    "bytedance/seedance-2.5/reference-to-video": {"unit": "second", "usd": 0.1028, "use": "Reference video clips (Higgsfield, 480p R2V)"},
    "grok-imagine-video-1.5:image-input": {"unit": "image", "usd": 0.01, "use": "Reference image handed to a native video call (billed on top of the seconds)"},
    "vaibhavs10/incredibly-fast-whisper": {"unit": "call", "usd": 0.001, "use": "Dialogue transcription"},
}

DEFAULT_TEXT_MODEL = "grok-4.7"

LLM_COST_PER_1M = {"input": 2.00, "output": 6.00, "reasoning": 6.00, "cached_input": 0.50}

def provider_cost_usd(model_id: str, units: float = 1.0) -> float | None:
    """Estimate provider cost from the checked-in price table, when known."""
    if isinstance(units, bool) or not isinstance(units, (int, float)) or units < 0:
        raise ValueError("units must be a non-negative number")
    entry = MODEL_COSTS.get(str(model_id))
    if not isinstance(entry, dict):
        return None
    rate = entry.get("usd")
    if isinstance(rate, bool) or not isinstance(rate, (int, float)) or rate < 0:
        return None
    return round(float(rate) * float(units), 6)


def text_provider_cost_usd(
    *, input_tokens: int = 0, output_tokens: int = 0,
    reasoning_tokens: int = 0, cached_input_tokens: int = 0,
) -> float:
    """Estimate text-provider cost in USD using the pinned local rate table."""
    values = (input_tokens, output_tokens, reasoning_tokens, cached_input_tokens)
    if any(isinstance(value, bool) or not isinstance(value, int) or value < 0 for value in values):
        raise ValueError("token counts must be non-negative integers")
    rates = LLM_COST_PER_1M
    amount = (
        input_tokens * rates["input"]
        + output_tokens * rates["output"]
        + reasoning_tokens * rates["reasoning"]
        + cached_input_tokens * rates["cached_input"]
    ) / 1_000_000
    return round(amount, 8)


def job_credits_billed(provider_cost_usd_amount: float = 0.0) -> int:
    """Advisory unit conversion: $0.01 = 1 credit floor."""
    return max(1, int(round(float(provider_cost_usd_amount or 0.0) * 100)))


__all__ = [
    "MODEL_COSTS",
    "DEFAULT_TEXT_MODEL",
    "LLM_COST_PER_1M",
    "provider_cost_usd",
    "text_provider_cost_usd",
    "job_credits_billed",
]
