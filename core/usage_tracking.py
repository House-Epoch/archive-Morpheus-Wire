"""Admin Console usage tracking — emits usage_jobs + token_usage rows into Supabase.

Design goals:

- **Never block the caller.** Every record_* / complete_* method returns fast:
  writes are enqueued on a bounded asyncio.Queue and drained by a background
  task. The pattern mirrors `install_pipeline_event_sink` in
  persistence/runtime.py so both observability streams share the same
  failure model (missing table → cool-down, transport error → log-and-drop).
- **Self-healing.** If the migration hasn't been applied yet, the tracker
  cools down for 5 minutes and then retries — no process restart required.
- **Priced client-side as fallback.** A local `FALLBACK_PRICING` dict lets
  the tracker produce reasonable cost estimates even when the
  morpheuswire_model_pricing table is temporarily unreachable. The DB trigger
  `compute_morpheuswire_token_cost` is still the authoritative figure when
  present; we only overwrite when the caller passes 0.
- **Sync entry points.** Workers and subprocess-ish code paths
  (handlers/base.py call sites, worker loop) want to log without awaiting,
  so every async method has a fire-and-forget sibling that schedules work
  on the tracker's loop.

Table shape lives in
`supabase/migrations/20260421220000_admin_console_usage.sql`.
"""

from __future__ import annotations

import asyncio
import importlib
import logging
import os
import time
import uuid
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from typing import Any

from core.telemetry import current_phase, current_run_id
from persistence import get_usage_persistence
from persistence.usage import Usage

logger = logging.getLogger("core.usage_tracking")

USAGE_JOBS_TABLE = "morpheuswire_usage_jobs"
TOKEN_USAGE_TABLE = "morpheuswire_token_usage"
USAGE_ALERTS_TABLE = "morpheuswire_usage_alerts"
PROJECTS_TABLE = "morpheuswire_projects"
USER_PROJECTS_TABLE = "user_projects"
TEAM_MEMBERS_TABLE = "morpheuswire_team_members"

# How the pipeline run's usage_job id crosses process boundaries: the worker
# plants USAGE_JOB_ID_ENV on the orchestrator subprocess (next to the other
# MORPHEUSWIRE_CURRENT_* vars), and internal-API clients forward it to the
# sidecar as USAGE_JOB_ID_HEADER, where it is bound into UsageContext per
# request. Note usage_jobs.run_id holds the worker job_key, NOT the
# orchestrator run UUID — the id itself must travel; there is no join key.
# Only ids the worker persisted via start_job may be bound:
# token_usage.usage_job_id is a foreign key into usage_jobs(id).
USAGE_JOB_ID_ENV = "MORPHEUSWIRE_CURRENT_USAGE_JOB_ID"
USAGE_JOB_ID_HEADER = "X-MorpheusWire-Usage-Job-Id"
BILLING_ITEM_ID_ENV = "MORPHEUSWIRE_CURRENT_BILLING_ITEM_ID"
BILLING_ITEM_ID_HEADER = "X-MorpheusWire-Billing-Item-Id"

_USAGE_DISABLED_UNTIL: float = 0.0
_USAGE_COOLDOWN_SECONDS = 300


# ---------------------------------------------------------------------------
# Local fallback pricing — used when the DB rate card is unreachable and as
# the per-call estimate for Replicate flat-rate models. Keep in sync with
# supabase/migrations/*_model_pricing*.sql (latest effective_at wins in DB).
#
# Sources (verified 2026-07-11):
#   - docs.x.ai/developers/pricing + model pages (Grok text / Imagine)
#   - api-docs.deepseek.com/quick_start/pricing
#   - Replicate model cards (flat per-image / per-second)
# ---------------------------------------------------------------------------

@dataclass(slots=True, frozen=True)
class PricingRow:
    provider: str
    model: str
    input_per_1m_usd: float = 0.0
    output_per_1m_usd: float = 0.0
    reasoning_per_1m_usd: float = 0.0
    cached_input_per_1m_usd: float = 0.0
    per_call_usd: float = 0.0
    unit: str = "token"


# Official aliases → rate-card keys (lookup only; stored model name is unchanged).
_PRICING_MODEL_ALIASES: dict[str, str] = {
    # docs.x.ai: a bare "-latest" name is aliased to the newest stable model.
    # Pricing the alias at grok-4.3's card estimated every default call at
    # 62% of input and 42% of output cost once xAI moved it to grok-4.6
    # (2026-09-04 Production Audit, M-1). The default surface is now pinned
    # (core.financials.DEFAULT_TEXT_MODEL); this alias covers env overrides.
    "grok-latest": "grok-4.7",
    "grok-4.7-latest": "grok-4.7",
    "grok-4.6-latest": "grok-4.6",
    "grok-4.3-latest": "grok-4.3",
    "grok-4.5-latest": "grok-4.5",
    "grok-build-latest": "grok-4.5",
    "grok-build-0.1": "grok-4.5",  # build surface billed at flagship card when aliased
    "grok-4.20-multi-agent": "grok-4.20-multi-agent-0309",
    "grok-4.20-reasoning": "grok-4.20-0309-reasoning",
    # xAI docs: grok-imagine-image-pro is an alias of image-quality ($0.05).
    "grok-imagine-image-pro": "grok-imagine-image-quality",
    "grok-imagine-image-quality-latest": "grok-imagine-image-quality",
    "grok-imagine-image-quality-20260403": "grok-imagine-image-quality",
}


def normalize_pricing_model(provider: str, model: str) -> str:
    """Normalize a model id for rate-card lookup (not for storage).

    - Strips Replicate version pins (``owner/name:hash`` → ``owner/name``).
    - Maps known aliases to the canonical rate-card key.
    """
    raw = str(model or "").strip()
    if not raw:
        return raw
    provider_key = str(provider or "").strip().lower()
    # Replicate versioned refs: "google/nano-banana-pro:abc123..." → base slug.
    if provider_key == "replicate" and ":" in raw:
        raw = raw.split(":", 1)[0].strip()
    lowered = raw.lower()
    return _PRICING_MODEL_ALIASES.get(lowered, raw)


def lookup_pricing_row(provider: str, model: str) -> PricingRow | None:
    """Resolve FALLBACK_PRICING with alias / version normalization."""
    provider_key = str(provider or "").strip().lower()
    model_key = normalize_pricing_model(provider_key, model)
    if not provider_key or not model_key:
        return None
    if provider_key in {"mcp", "user_subscription", "byo_llm"} or model_key.endswith("-subscription"):
        return PricingRow(provider_key, model_key, 0.0, 0.0, 0.0, 0.0, per_call_usd=0.0, unit="token")
    row = FALLBACK_PRICING.get((provider_key, model_key))
    if row is not None:
        return row
    # Case-insensitive model match against the rate card.
    model_lower = model_key.lower()
    for (prov, name), candidate in FALLBACK_PRICING.items():
        if prov == provider_key and name.lower() == model_lower:
            return candidate
    return None


# Rate card. Token models: USD per 1M tokens. Image/video: per_call_usd base
# unit (handlers apply duration / resolution multipliers via estimate_per_call_cost).
FALLBACK_PRICING: dict[tuple[str, str], PricingRow] = {
    # ── xAI Grok text (docs.x.ai, verified 2026-09-04) ────────────────────
    # Reasoning billed at output rate. Rows are the <200k-context tier; the
    # >=200k tier doubles every number and is not modelled here.
    # grok-latest resolves to grok-4.7 through _PRICING_MODEL_ALIASES.
    # grok-4.6 stays priced for historical reservations.
    ("xai", "grok-latest"):                   PricingRow("xai", "grok-latest",                   2.00, 6.00, 6.00, 0.50),
    ("xai", "grok-4.7"):                      PricingRow("xai", "grok-4.7",                      2.00, 6.00, 6.00, 0.50),
    ("xai", "grok-4.6"):                      PricingRow("xai", "grok-4.6",                      2.00, 6.00, 6.00, 0.50),
    ("xai", "grok-4.3"):                      PricingRow("xai", "grok-4.3",                      1.25, 2.50, 2.50, 0.20),
    ("xai", "grok-4.5"):                      PricingRow("xai", "grok-4.5",                      2.00, 6.00, 6.00, 0.30),
    # Grok 4.20 family now lists at the same $1.25/$2.50 card as 4.3.
    ("xai", "grok-4.20-0309-reasoning"):      PricingRow("xai", "grok-4.20-0309-reasoning",      1.25, 2.50, 2.50, 0.20),
    ("xai", "grok-4.20-0309-non-reasoning"):  PricingRow("xai", "grok-4.20-0309-non-reasoning",  1.25, 2.50, 2.50, 0.20),
    ("xai", "grok-4.20-multi-agent-0309"):    PricingRow("xai", "grok-4.20-multi-agent-0309",    1.25, 2.50, 2.50, 0.20),
    ("xai", "grok-4.20-reasoning"):           PricingRow("xai", "grok-4.20-reasoning",           1.25, 2.50, 2.50, 0.20),
    ("xai", "grok-4-1-fast-reasoning"):       PricingRow("xai", "grok-4-1-fast-reasoning",       0.20, 0.50, 0.50, 0.05),
    ("xai", "grok-4-1-fast-non-reasoning"):   PricingRow("xai", "grok-4-1-fast-non-reasoning",   0.20, 0.50, 0.50, 0.05),
    ("xai", "grok-4-fast-reasoning"):         PricingRow("xai", "grok-4-fast-reasoning",         0.20, 0.50, 0.50, 0.05),
    ("xai", "grok-4"):                        PricingRow("xai", "grok-4",                        3.0, 15.0, 15.0, 0.75),
    ("xai", "grok-code-fast-1"):              PricingRow("xai", "grok-code-fast-1",              0.20, 1.50, 1.50, 0.05),
    ("xai", "grok-build-0.1"):                PricingRow("xai", "grok-build-0.1",                1.00, 2.00, 2.00, 0.25),

    # ── DeepSeek official API (api-docs.deepseek.com, 2026-07-11) ──────────
    # Cache-hit uses cached_input_per_1m; miss uses input_per_1m.
    ("deepseek", "deepseek-v4-flash"):        PricingRow("deepseek", "deepseek-v4-flash",        0.14, 0.28, 0.28, 0.0028),
    ("deepseek", "deepseek-v4-pro"):          PricingRow("deepseek", "deepseek-v4-pro",          0.435, 0.87, 0.87, 0.003625),
    ("deepseek", "deepseek-chat"):            PricingRow("deepseek", "deepseek-chat",            0.14, 0.28, 0.28, 0.0028),
    ("deepseek", "deepseek-reasoner"):        PricingRow("deepseek", "deepseek-reasoner",        0.14, 0.28, 0.28, 0.0028),

    # ── OpenAI text (developers.openai.com/api/docs/pricing, 2026-09-04) ──
    # Story Atom's prompt-expansion and chrono waves run on gpt-5.6-sol. The
    # vendor's own calculator has no OpenAI table and reported these calls at
    # $0.00; Morpheus now re-prices every harvested row from this card
    # (2026-09-04 Production Audit, M-2).
    ("openai", "gpt-5.6-sol"):                PricingRow("openai", "gpt-5.6-sol",                4.00, 20.00, 20.00, 0.40),
    ("openai", "gpt-6-astra"):                PricingRow("openai", "gpt-6-astra",                10.00, 50.00, 50.00, 1.00),
    ("openai", "gpt-5.6-terra"):              PricingRow("openai", "gpt-5.6-terra",              2.00, 12.00, 12.00, 0.20),
    ("openai", "gpt-5.6-luna"):               PricingRow("openai", "gpt-5.6-luna",               0.20, 1.20, 1.20, 0.02),

    # ── xAI native image / video (docs.x.ai Imagine pricing) ───────────────
    ("xai", "grok-imagine-image"):            PricingRow("xai", "grok-imagine-image",            per_call_usd=0.02, unit="image"),
    # Alias of quality — same $0.05 (see normalize_pricing_model).
    ("xai", "grok-imagine-image-pro"):        PricingRow("xai", "grok-imagine-image-pro",        per_call_usd=0.05, unit="image"),
    ("xai", "grok-imagine-image-quality"):    PricingRow("xai", "grok-imagine-image-quality",    per_call_usd=0.05, unit="image"),
    # Native video SKUs (api.x.ai/v1/videos, called outside Replicate).
    #
    # CORRECTION 2026-08-05: these rows previously carried a comment claiming
    # xAI publishes ONE flat per-second price with no resolution tier. That is
    # wrong. docs.x.ai/developers/pricing and the per-model pages both list a
    # tier table, and the headline "$0.080 / sec" is the 480p rate, not a flat
    # one:
    #
    #     grok-imagine-video-1.5   480p $0.08   720p $0.14   1080p $0.25
    #     grok-imagine-video       480p $0.05   720p $0.07
    #
    # These rows are therefore the 480p BASE, exactly like the Replicate rows
    # below, and handlers must scale them by resolution
    # (see handlers/base._VIDEO_RESOLUTION_MULTIPLIERS). Recording a 720p clip
    # at the base row under-bills it by 75%.
    #
    # Media input is billed separately and is NOT in these rows: 1.5 charges
    # $0.01 per input image, which a 7-slot reference pack incurs on every
    # clip (see _video_reference_image_cost_usd).
    ("xai", "grok-imagine-video"):            PricingRow("xai", "grok-imagine-video",            per_call_usd=0.05, unit="second"),
    ("xai", "grok-imagine-video-1.5"):        PricingRow("xai", "grok-imagine-video-1.5",        per_call_usd=0.08, unit="second"),
    # Media INPUT rows for the native video SKUs: one unit per reference image
    # handed to the call. Recorded by handlers/video_clip.py as a second cost
    # row next to the seconds row; it was defined in handlers/base.py and
    # never recorded until 2026-09-04 (Production Audit, M-5).
    ("xai", "grok-imagine-video-1.5:image-input"): PricingRow("xai", "grok-imagine-video-1.5:image-input", per_call_usd=0.01, unit="image"),
    ("xai", "grok-imagine-video:image-input"):     PricingRow("xai", "grok-imagine-video:image-input",     per_call_usd=0.002, unit="image"),

    # ── Replicate flat-rate generation ─────────────────────────────────────
    ("replicate", "prunaai/p-image"):          PricingRow("replicate", "prunaai/p-image",          per_call_usd=0.005, unit="image"),
    ("replicate", "prunaai/p-image-upscale"):  PricingRow("replicate", "prunaai/p-image-upscale",  per_call_usd=0.005, unit="image"),
    # Media-style restyle. Twice p-image's rate, per the model page's own
    # "$0.01 per output image" — and note the restyle is billed to the user at
    # 0.05 credits ($0.005), i.e. under cost by design (core.financials
    # RESTYLE_CREDITS_PER_IMAGE). This row is what WE pay and must stay honest.
    ("replicate", "prunaai/p-image-edit"):     PricingRow("replicate", "prunaai/p-image-edit",     per_call_usd=0.01,  unit="image"),
    ("replicate", "google/nano-banana-2"):     PricingRow("replicate", "google/nano-banana-2",     per_call_usd=0.039, unit="image"),
    ("replicate", "google/nano-banana-2-lite"): PricingRow("replicate", "google/nano-banana-2-lite", per_call_usd=0.034, unit="image"),
    # 1K/2K base; handlers double for 4K ($0.30).
    ("replicate", "google/nano-banana-pro"):   PricingRow("replicate", "google/nano-banana-pro",   per_call_usd=0.15,  unit="image"),
    ("replicate", "bytedance/seedream-4.5"):   PricingRow("replicate", "bytedance/seedream-4.5",   per_call_usd=0.04,  unit="image"),
    ("replicate", "xai/grok-imagine-video"):   PricingRow("replicate", "xai/grok-imagine-video",   per_call_usd=0.05,  unit="second"),
    # 480p base $0.05/s; handlers scale 1.4x for 720p ($0.07/s). The native
    # rows above tier the same way — this was long believed to be a Replicate
    # quirk, but it is the model's own pricing on both APIs.
    ("replicate", "xai/grok-imagine-r2v"):     PricingRow("replicate", "xai/grok-imagine-r2v",     per_call_usd=0.05,  unit="second"),
    ("replicate", "xai/grok-imagine-video-extension"): PricingRow("replicate", "xai/grok-imagine-video-extension", per_call_usd=0.05, unit="second"),
    ("replicate", "bytedance/seedance-2.0-fast"): PricingRow("replicate", "bytedance/seedance-2.0-fast", per_call_usd=0.022, unit="second"),
    ("replicate", "bytedance/seedance-2.5"): PricingRow("replicate", "bytedance/seedance-2.5", per_call_usd=0.1028, unit="second"),
    # GPT Image 2 via Replicate — the comic page route's model (quality="high",
    # one image per call). UNVERIFIED: Replicate publishes no per-image number
    # for this SKU and its own model page carries none, so this is a deliberate
    # over-estimate — third-party trackers put high-tier output well under it.
    #
    # This row is not only the ceiling: recorded cost is rate_card x multiplier
    # (handlers/base._track_replicate_cost never reads the prediction's own
    # metrics), so whatever is here is what the customer is charged. Erring
    # high protects the preflight hold and over-bills the ledger by the same
    # margin; replace it with an authoritative number when one exists, and the
    # `quality` recorded on each cost row is what makes that derivable.
    ("replicate", "openai/gpt-image-2"):       PricingRow("replicate", "openai/gpt-image-2",       per_call_usd=0.25,  unit="image"),

    # ── Transcription (runs on every dialogue clip in Phase 6) ─────────────
    # incredibly-fast-whisper bills per run on Replicate hardware; the model
    # page lists "approximately $0.00098 to run" (about 1,020 runs per $1,
    # read 2026-09-04). The previous $0.0062 over-billed every dialogue clip
    # about six times (Production Audit, M-8). whisper-1 is $0.006/min — flat
    # estimate for the short (<= ~20s) dialogue clips the pipeline transcribes.
    ("replicate", "vaibhavs10/incredibly-fast-whisper"): PricingRow("replicate", "vaibhavs10/incredibly-fast-whisper", per_call_usd=0.001, unit="call"),
    ("openai", "whisper-1"):                   PricingRow("openai", "whisper-1",                   per_call_usd=0.002, unit="call"),

    # ── Higgsfield official API (open.higgsfield.ai Seedance 480p) ─────────
    ("higgsfield", "bytedance/seedance-2.5/image-to-video"):     PricingRow("higgsfield", "bytedance/seedance-2.5/image-to-video",     per_call_usd=0.1028, unit="second"),
    ("higgsfield", "bytedance/seedance-2.5/reference-to-video"): PricingRow("higgsfield", "bytedance/seedance-2.5/reference-to-video", per_call_usd=0.1028, unit="second"),

    # ── User-provided Subscriptions via MCP (BYO LLM = $0 platform COGS) ───
    ("mcp", "chatgpt-subscription"): PricingRow("mcp", "chatgpt-subscription", 0.0, 0.0, 0.0, 0.0, per_call_usd=0.0, unit="token"),
    ("mcp", "claude-subscription"):  PricingRow("mcp", "claude-subscription",  0.0, 0.0, 0.0, 0.0, per_call_usd=0.0, unit="token"),
    ("mcp", "grok-subscription"):    PricingRow("mcp", "grok-subscription",    0.0, 0.0, 0.0, 0.0, per_call_usd=0.0, unit="token"),
    ("mcp", "kimi-subscription"):    PricingRow("mcp", "kimi-subscription",    0.0, 0.0, 0.0, 0.0, per_call_usd=0.0, unit="token"),
}


def _token_pricing_row(provider: str, model: str, input_tokens: int) -> PricingRow | None:
    row = lookup_pricing_row(provider, model)
    if row and row.provider == 'openai' and row.model in {'gpt-6-astra', 'gpt-5.6-sol'} and input_tokens > 272_000:
        return replace(row, input_per_1m_usd=row.input_per_1m_usd * 2,
                       cached_input_per_1m_usd=row.cached_input_per_1m_usd * 2,
                       output_per_1m_usd=row.output_per_1m_usd * 1.5,
                       reasoning_per_1m_usd=row.reasoning_per_1m_usd * 1.5)
    return row


def _cache_write_premium(row: PricingRow, writes: int, uncached: int) -> float:
    # Cache writes are part of prompt input, priced at 1.25x, not an extra
    # complete input charge. Keep their premium in the existing input bucket.
    if row.provider == 'openai' and row.model in {'gpt-6-astra', 'gpt-5.6-sol'}:
        return min(max(0, int(writes or 0)), uncached) * row.input_per_1m_usd * 0.25 / 1_000_000
    return 0.0


def estimate_token_cost(
    *,
    provider: str,
    model: str,
    input_tokens: int = 0,
    output_tokens: int = 0,
    reasoning_tokens: int = 0,
    cached_input_tokens: int = 0,
    cache_write_tokens: int = 0,
) -> float:
    """Client-side cost estimate for a single LLM call at published rates.

    Billing rules (OpenAI-compatible / xAI / DeepSeek):
    - ``cached_input_tokens`` is a *subset* of ``input_tokens`` when both are
      set — only the uncached remainder is billed at the full input rate.
    - ``reasoning_tokens`` is typically a *subset* of ``output_tokens``
      (completion_tokens_details). When ``reasoning <= output``, we split so
      tokens are not double-counted. When ``reasoning > output``, both are
      billed (exclusive reporting).
    - Reasoning rate equals output rate on current xAI/DeepSeek cards.
    """
    row = _token_pricing_row(provider, model, max(int(input_tokens or 0), int(cached_input_tokens or 0)))
    if row is None:
        return 0.0

    in_tok = max(0, int(input_tokens or 0))
    out_tok = max(0, int(output_tokens or 0))
    reason_tok = max(0, int(reasoning_tokens or 0))
    cached_tok = max(0, int(cached_input_tokens or 0))

    if in_tok > 0:
        cached_billable = min(cached_tok, in_tok)
        uncached = in_tok - cached_billable
    else:
        # Some providers report cache hits without a separate prompt total.
        cached_billable = cached_tok
        uncached = 0

    input_cost = uncached * row.input_per_1m_usd / 1_000_000.0
    input_cost += _cache_write_premium(row, cache_write_tokens, uncached)
    cached_cost = cached_billable * row.cached_input_per_1m_usd / 1_000_000.0

    if reason_tok > 0 and reason_tok <= out_tok:
        non_reason = out_tok - reason_tok
        output_cost = non_reason * row.output_per_1m_usd / 1_000_000.0
        reasoning_cost = reason_tok * row.reasoning_per_1m_usd / 1_000_000.0
    else:
        output_cost = out_tok * row.output_per_1m_usd / 1_000_000.0
        reasoning_cost = reason_tok * row.reasoning_per_1m_usd / 1_000_000.0

    return round(
        input_cost + output_cost + reasoning_cost + cached_cost + row.per_call_usd,
        6,
    )


def estimate_per_call_cost(*, provider: str, model: str, multiplier: float = 1.0) -> float:
    """Flat-rate cost for a Replicate/xAI image or video run.

    ``multiplier`` scales the base unit (image count, video seconds ×
    resolution factor from ``_replicate_cost_shape``).
    """
    row = lookup_pricing_row(provider, model)
    if row is None:
        return 0.0
    return round(row.per_call_usd * max(multiplier, 0.0), 6)


def _token_component_costs(
    *,
    provider: str,
    model: str,
    input_tokens: int = 0,
    output_tokens: int = 0,
    reasoning_tokens: int = 0,
    cached_input_tokens: int = 0,
    cache_write_tokens: int = 0,
) -> dict[str, float]:
    """Per-bucket USD breakdown matching :func:`estimate_token_cost` math."""
    row = _token_pricing_row(provider, model, max(int(input_tokens or 0), int(cached_input_tokens or 0)))
    zeros = {
        "input_cost_usd": 0.0,
        "output_cost_usd": 0.0,
        "reasoning_cost_usd": 0.0,
        "cached_input_cost_usd": 0.0,
    }
    if row is None:
        return zeros

    in_tok = max(0, int(input_tokens or 0))
    out_tok = max(0, int(output_tokens or 0))
    reason_tok = max(0, int(reasoning_tokens or 0))
    cached_tok = max(0, int(cached_input_tokens or 0))

    if in_tok > 0:
        cached_billable = min(cached_tok, in_tok)
        uncached = in_tok - cached_billable
    else:
        cached_billable = cached_tok
        uncached = 0

    if reason_tok > 0 and reason_tok <= out_tok:
        non_reason = out_tok - reason_tok
        output_cost = non_reason * row.output_per_1m_usd / 1_000_000.0
        reasoning_cost = reason_tok * row.reasoning_per_1m_usd / 1_000_000.0
    else:
        output_cost = out_tok * row.output_per_1m_usd / 1_000_000.0
        reasoning_cost = reason_tok * row.reasoning_per_1m_usd / 1_000_000.0

    return {
        "input_cost_usd": round(uncached * row.input_per_1m_usd / 1_000_000.0 + _cache_write_premium(row, cache_write_tokens, uncached), 6),
        "output_cost_usd": round(output_cost, 6),
        "reasoning_cost_usd": round(reasoning_cost, 6),
        "cached_input_cost_usd": round(
            cached_billable * row.cached_input_per_1m_usd / 1_000_000.0, 6
        ),
    }


# ---------------------------------------------------------------------------
# Handles
# ---------------------------------------------------------------------------

@dataclass(slots=True)
class UsageJobHandle:
    """Opaque return value from `start_job`. Pass to complete_job / record_token_usage."""
    id: str
    project_id: str | None
    team_id: str | None
    user_id: str | None
    job_type: str
    started_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    metadata: dict[str, Any] = field(default_factory=dict)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.astimezone(timezone.utc).isoformat()


def _current_usage_run_id(default: str | None = None) -> str | None:
    value = (
        str(default or "").strip()
        or str(getattr(get_current_context(), "run_id", "") or "").strip()
        or current_run_id("")
        or os.getenv("MORPHEUSWIRE_CURRENT_RUN_ID")
    )
    return value or None


def _current_usage_phase(default: str | None = None) -> str | None:
    # Prefer live telemetry / env (updated each phase by the orchestrator)
    # over the sticky UsageContext value, which can remain "pipeline_boot"
    # for the whole subprocess if callers forget to refresh the context.
    value = (
        str(default or "").strip()
        or current_phase("")
        or os.getenv("MORPHEUSWIRE_CURRENT_PHASE")
        or os.getenv("MORPHEUSWIRE_PHASE")
        or str(getattr(get_current_context(), "phase", "") or "").strip()
    )
    return value or None


def _current_usage_job_id(default: str | None = None) -> str | None:
    value = (
        str(default or "").strip()
        or str(getattr(get_current_context(), "usage_job_id", "") or "").strip()
        or str(os.getenv(USAGE_JOB_ID_ENV) or "").strip()
    )
    return value or None


def usage_job_forward_headers() -> dict[str, str]:
    """Headers an internal-API client attaches so the sidecar can stamp
    morpheuswire_token_usage.usage_job_id on the cost rows it writes.

    Resolves from the active UsageContext, then the worker-planted env var.
    Returns {} when no pipeline run is active (UI/agent traffic), so callers
    can pass the result unconditionally."""
    headers: dict[str, str] = {}
    from core.registered_claim_context import claim_headers_from_env

    headers.update(claim_headers_from_env())
    usage_job_id = _current_usage_job_id()
    if usage_job_id:
        headers[USAGE_JOB_ID_HEADER] = usage_job_id
    billing_item_id = (
        str(getattr(get_current_context(), "billing_item_id", "") or "").strip()
        or str(os.getenv(BILLING_ITEM_ID_ENV) or "").strip()
    )
    if billing_item_id:
        headers[BILLING_ITEM_ID_HEADER] = billing_item_id

    # Internal generation calls are authenticated independently of browser
    # identity. The secret is never logged and is forwarded only by callers
    # that explicitly use this internal-API helper.
    internal_secret = str(os.getenv("MORPHEUSWIRE_INTERNAL_SHARED_SECRET") or "").strip()
    if internal_secret:
        headers["X-MorpheusWire-Internal-Secret"] = internal_secret

    capture_enabled = str(os.getenv("MORPHEUSWIRE_IMPROVEMENT_CAPTURE") or "").strip() == "1"
    capture_fields = {
        "X-MorpheusWire-Improvement-Consent-Event": str(
            os.getenv("MORPHEUSWIRE_IMPROVEMENT_CONSENT_EVENT_ID") or ""
        ).strip(),
        "X-MorpheusWire-Improvement-Policy": str(
            os.getenv("MORPHEUSWIRE_IMPROVEMENT_POLICY_VERSION") or ""
        ).strip(),
        "X-MorpheusWire-User-Id": str(os.getenv("MORPHEUSWIRE_CURRENT_USER_ID") or "").strip(),
        "X-MorpheusWire-Project-Id": str(
            os.getenv("MORPHEUSWIRE_CURRENT_PROJECT_ID") or ""
        ).strip(),
        "X-MorpheusWire-Run-Id": str(os.getenv("MORPHEUSWIRE_CURRENT_RUN_ID") or "").strip(),
    }
    if capture_enabled and all(capture_fields.values()) and internal_secret:
        headers["X-MorpheusWire-Improvement-Capture"] = "1"
        headers.update(capture_fields)
    return headers


def _trace_metadata(
    metadata: dict[str, Any] | None,
    *,
    run_id: str | None = None,
    phase: str | None = None,
    handler: str | None = None,
    usage_job: Any = None,
) -> dict[str, Any]:
    enriched = dict(metadata or {})
    context = get_current_context()
    usage_job_metadata = getattr(usage_job, "metadata", {}) if usage_job else {}
    resolved_run_id = run_id or usage_job_metadata.get("run_id")
    resolved_run_id = _current_usage_run_id(resolved_run_id)
    resolved_phase = phase or usage_job_metadata.get("phase")
    resolved_phase = _current_usage_phase(resolved_phase)
    resolved_handler = (
        str(handler or "").strip()
        or str(getattr(context, "handler", "") or "").strip()
        or str(os.getenv("MORPHEUSWIRE_CURRENT_HANDLER") or "").strip()
    )
    if resolved_run_id:
        enriched.setdefault("run_id", resolved_run_id)
    if resolved_phase:
        enriched.setdefault("phase", resolved_phase)
    if resolved_handler:
        enriched.setdefault("handler", resolved_handler)

    try:
        bundle = importlib.import_module("core.correlation").trace_fields()
    except Exception:  # noqa: bare-except-ok - trace enrichment is advisory
        bundle = {}
    correlation_id = str(
        bundle.get("correlation_id") or os.getenv("MORPHEUSWIRE_CORRELATION_ID") or ""
    ).strip()
    if correlation_id:
        enriched.setdefault("correlation_id", correlation_id)
    if correlation_id or bundle.get("traceparent"):
        for key in ("service_origin", "traceparent", "client_cid_claim"):
            value = str(bundle.get(key) or "").strip()
            if value:
                enriched.setdefault(key, value)

    try:
        from observability.otel_setup import current_trace_and_span_ids

        trace_id, span_id = current_trace_and_span_ids()
    except Exception:  # noqa: bare-except-ok - trace enrichment is advisory
        trace_id, span_id = "", ""
    if trace_id:
        enriched.setdefault("trace_id", trace_id)
    if span_id:
        enriched.setdefault("span_id", span_id)
    try:
        from observability.agent_telemetry import current_agent_context

        agent_context = current_agent_context()
    except Exception:  # noqa: bare-except-ok - trace enrichment is advisory
        agent_context = {}
    if agent_context:
        enriched.setdefault("agent_context", dict(agent_context))
    return enriched


# ---------------------------------------------------------------------------
# Async tracker
# ---------------------------------------------------------------------------

class UsageTracker:
    """Bounded-queue writer for Admin Console usage tables.

    The tracker holds a single drain task per-process that posts to
    Supabase. All record_* methods push small dicts onto an asyncio.Queue
    and return immediately; drained writes self-heal on missing-table
    errors.

    Use `get_usage_tracker()` — the module-level singleton — rather than
    instantiating directly, so every module shares the same queue.
    """

    def __init__(self, persistence: Usage, *, max_queued: int = 1024):
        self._persistence = persistence
        self._queue: asyncio.Queue[tuple[str, dict[str, Any]]] = asyncio.Queue(maxsize=max_queued)
        self._task: asyncio.Task[None] | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._project_attribution_cache: dict[str, tuple[str | None, str | None]] = {}
        # Sync wrappers use a throwaway event loop. Starting the background
        # consumer there can dequeue a row and then be cancelled as the loop
        # closes, losing the row before the CLI's final flush can see it.
        self._sync_submission_depth = 0

    # ---- lifecycle ----

    def ensure_running(self, loop: asyncio.AbstractEventLoop | None = None) -> None:
        # A drain task is only worth anything on a loop that will actually RUN.
        # `asyncio.get_event_loop()` does not raise when there is no running
        # loop — on 3.12 it returns a brand-new, never-started one — so the old
        # unconditional call bound `self._loop` to a dead loop and created
        # `_drain` on it. Python said so out loud at exit ("Task was destroyed
        # but it is pending: UsageTracker._drain"), and the damage was upstream:
        # `_submit_coroutine` sees a non-None `_loop`, takes the create_task
        # branch onto that dead loop, and every usage row is silently dropped
        # before it is ever queued — which is what `drain_pending` was written
        # to rescue. Leaving `_loop` as None keeps the synchronous fallback in
        # `_submit_coroutine` reachable, which is the path that actually writes.
        if self._task is not None and not self._task.done():
            return
        resolved_loop = loop
        if resolved_loop is None:
            try:
                resolved_loop = asyncio.get_running_loop()
            except RuntimeError:
                return
        if not resolved_loop.is_running():
            return
        self._loop = resolved_loop
        self._task = resolved_loop.create_task(self._drain())

    async def _drain(self) -> None:
        while True:
            try:
                table, row = await self._queue.get()
            except asyncio.CancelledError:
                return
            try:
                await self._write(table, row)
            except Exception as exc:  # pragma: no cover - best-effort
                logger.warning("usage_tracker_write_failed: %s", exc)
            finally:
                try:
                    self._queue.task_done()
                except Exception as _exc:
                    logger.warning("Queue task_done failed: %s", _exc, exc_info=True)

    async def drain_pending(self, *, max_rows: int = 10_000) -> int:
        """Write every currently-queued row and return how many landed.

        For processes that enqueue usage but never run :meth:`ensure_running`
        -- notably the short-lived `pipeline.ensemble.cli` subprocess where all
        the Grok text calls happen. There, `record_token_usage` queued happily
        onto an asyncio.Queue that had no consumer, so every xAI cost row was
        dropped when the process exited. Symptom: months of Replicate rows
        (written by the long-lived sidecar) with zero xai rows beside them, and
        an admin console reporting $0 spend against real credit holds.
        """
        written = 0
        while written < max_rows:
            try:
                table, row = self._queue.get_nowait()
            except asyncio.QueueEmpty:
                break
            try:
                await self._write(table, row)
                written += 1
            except Exception as exc:  # pragma: no cover - best-effort
                logger.warning("usage_tracker_drain_write_failed: %s", exc)
            finally:
                try:
                    self._queue.task_done()
                except Exception:  # noqa: BLE001 - queue bookkeeping only
                    pass
        return written

    async def _write(self, table: str, row: dict[str, Any]) -> None:
        global _USAGE_DISABLED_UNTIL
        if time.monotonic() < _USAGE_DISABLED_UNTIL:
            return
        try:
            await self._persistence._request(  # noqa: SLF001 — intentional reuse
                "POST",
                f"/rest/v1/{table}",
                headers=self._persistence._headers({"Prefer": "return=minimal"}),  # noqa: SLF001
                json=row,
            )
        except RuntimeError as exc:
            text = str(exc)
            if "relation" in text and any(tbl in text for tbl in (USAGE_JOBS_TABLE, TOKEN_USAGE_TABLE, USAGE_ALERTS_TABLE)):
                _USAGE_DISABLED_UNTIL = time.monotonic() + _USAGE_COOLDOWN_SECONDS
                logger.warning(
                    "Admin Console usage tables missing; pausing writes for %ds (self-heals after migration).",
                    _USAGE_COOLDOWN_SECONDS,
                )
                return
            logger.warning("usage_tracker_transport: %s", text)

    # ---- team / owner resolution ----

    async def _attribution_for_project(self, project_id: str | None) -> tuple[str | None, str | None]:
        """Return ``(team_id, owner_user_id)`` for a project, cached per process.

        Two-hop lookup: project_id → user_projects.owner_user_id →
        morpheuswire_team_members.team_id. The original implementation
        queried morpheuswire_projects.team_id, but that column is not
        present in this schema (verified — every write was silently
        producing team_id=NULL, hiding all usage from the Admin Console).
        We try the legacy single-hop first in case a migration ever
        adds the column back, then fall back to the membership join.

        The owner is returned alongside the team so cost rows written from
        processes with no per-request user identity (the sidecar handling
        /internal/generate-* for pipeline runs) can still attribute spend
        to the project owner.
        """
        if not project_id:
            return None, None
        cached = self._project_attribution_cache.get(project_id)
        if cached is not None:
            return cached
        team_id: str | None = None
        owner_user_id: str | None = None
        try:
            rows = await self._persistence.select_rows(
                PROJECTS_TABLE,
                filters={"id": f"eq.{project_id}", "select": "team_id"},
                columns="team_id",
            )
            if rows:
                team_id = rows[0].get("team_id")
        except Exception as exc:
            # Expected on this schema — morpheuswire_projects has no team_id
            # column; the membership join below is the live path.
            logger.warning("usage_team_lookup_legacy_column_failed: %s", exc)
        try:
            owner_rows = await self._persistence.select_rows(
                USER_PROJECTS_TABLE,
                filters={"id": f"eq.{project_id}", "select": "owner_user_id"},
                columns="owner_user_id",
            )
            owner_user_id = owner_rows[0].get("owner_user_id") if owner_rows else None
            if not team_id and owner_user_id:
                member_rows = await self._persistence.select_rows(
                    TEAM_MEMBERS_TABLE,
                    filters={
                        "user_id": f"eq.{owner_user_id}",
                        "select": "team_id",
                        "limit": "1",
                    },
                    columns="team_id",
                )
                if member_rows:
                    team_id = member_rows[0].get("team_id")
        except Exception as exc:
            logger.warning("usage_team_lookup_via_membership_failed: %s", exc)
        self._project_attribution_cache[project_id] = (team_id, owner_user_id)
        return team_id, owner_user_id

    async def _team_for_project(self, project_id: str | None) -> str | None:
        team_id, _owner = await self._attribution_for_project(project_id)
        return team_id

    # ---- public API ----

    async def start_job(
        self,
        *,
        project_id: str | None,
        job_type: str,
        user_id: str | None = None,
        team_id: str | None = None,
        phase: str | None = None,
        frame_id: str | None = None,
        asset_id: str | None = None,
        handler: str | None = None,
        pipeline_job_id: str | None = None,
        parent_job_id: str | None = None,
        run_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> UsageJobHandle:
        resolved_team = team_id or await self._team_for_project(project_id)
        resolved_run_id = _current_usage_run_id(run_id)
        resolved_phase = _current_usage_phase(phase)
        metadata_out = _trace_metadata(
            metadata,
            run_id=resolved_run_id,
            phase=resolved_phase,
            handler=handler,
        )
        handle = UsageJobHandle(
            id=str(uuid.uuid4()),
            project_id=project_id,
            team_id=resolved_team,
            user_id=user_id,
            job_type=job_type,
            metadata=metadata_out,
        )
        payload: dict[str, Any] = {
            "id": handle.id,
            "project_id": project_id,
            "team_id": resolved_team,
            "user_id": user_id,
            "pipeline_job_id": pipeline_job_id,
            "parent_job_id": parent_job_id,
            "run_id": resolved_run_id,
            "job_type": job_type,
            "phase": resolved_phase,
            "frame_id": frame_id,
            "asset_id": asset_id,
            "handler": handler,
            "status": "running",
            "started_at": _iso(handle.started_at),
            "metadata": handle.metadata,
        }
        await self._enqueue(USAGE_JOBS_TABLE, payload)
        return handle

    async def complete_job(
        self,
        handle: UsageJobHandle,
        *,
        status: str = "succeeded",
        estimated_cost_usd: float | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        """Upsert the final state of a job row.

        The tracker uses PATCH on the id so the two rows (start + end) collapse
        into a single record with the completion timing filled in.

        Stamps ``metadata.cost_class`` so admin accounting can separate
        user-billable spend from platform-loss error-recovery redos without
        re-deriving policy from status alone.
        """
        from persistence.usage import usage_job_cost_class

        completed_at = _utc_now()
        duration_ms = max(0, int((completed_at - handle.started_at).total_seconds() * 1000))
        merged_metadata = {**handle.metadata, **(metadata or {})}
        # Preserve an explicit cost_class from the caller; otherwise derive.
        if "cost_class" not in merged_metadata:
            merged_metadata["cost_class"] = usage_job_cost_class(status)
        patch: dict[str, Any] = {
            "status": status,
            "completed_at": _iso(completed_at),
            "duration_ms": duration_ms,
            "metadata": merged_metadata,
        }
        if estimated_cost_usd is not None:
            patch["estimated_cost_usd"] = round(float(estimated_cost_usd), 6)
        try:
            await self._persistence._request(  # noqa: SLF001
                "PATCH",
                f"/rest/v1/{USAGE_JOBS_TABLE}",
                params={"id": f"eq.{handle.id}"},
                headers=self._persistence._headers({"Prefer": "return=minimal"}),  # noqa: SLF001
                json=patch,
            )
        except Exception as exc:
            logger.warning("usage_tracker_complete_job_failed: %s", exc)

    async def record_token_usage(
        self,
        *,
        provider: str,
        model: str,
        input_tokens: int = 0,
        output_tokens: int = 0,
        reasoning_tokens: int = 0,
        cached_input_tokens: int = 0,
        cache_write_tokens: int = 0,
        request_kind: str = "chat",
        usage_job: UsageJobHandle | None = None,
        project_id: str | None = None,
        team_id: str | None = None,
        user_id: str | None = None,
        request_id: str | None = None,
        prompt_cache_key: str | None = None,
        tier: str | None = None,
        metadata: dict[str, Any] | None = None,
        estimated_cost_usd: float | None = None,
        provider_reported_cost_usd: float | None = None,
        provider_cost_ticks: int | None = None,
    ) -> None:
        resolved_project = project_id or (usage_job.project_id if usage_job else None)
        resolved_team = team_id or (usage_job.team_id if usage_job else None)
        resolved_user = user_id or (usage_job.user_id if usage_job else None)
        # Fall back to the ambient UsageContext, the same way usage_job_id does
        # below. Sync callers inside the orchestrator subprocess (the Story Atom
        # usage harvest, most notably) pass neither an explicit project nor a
        # usage_job handle, so their rows landed with project/team/user all
        # NULL — billable via usage_job_id, but invisible to every per-project
        # and per-team cost view. The orchestrator already publishes all three
        # at boot via set_current_context; nothing was reading them.
        if resolved_project is None or resolved_team is None or resolved_user is None:
            ambient = get_current_context()
            resolved_project = resolved_project or (ambient.project_id or None)
            resolved_team = resolved_team or (ambient.team_id or None)
            resolved_user = resolved_user or (ambient.user_id or None)
        if resolved_team is None or resolved_user is None:
            project_team, project_owner = await self._attribution_for_project(resolved_project)
            resolved_team = resolved_team or project_team
            resolved_user = resolved_user or project_owner
        in_tok = max(0, int(input_tokens or 0))
        out_tok = max(0, int(output_tokens or 0))
        reason_tok = max(0, int(reasoning_tokens or 0))
        cached_tok = max(0, int(cached_input_tokens or 0))
        if estimated_cost_usd is None:
            estimated_cost_usd = estimate_token_cost(
                provider=provider,
                model=model,
                input_tokens=in_tok,
                output_tokens=out_tok,
                reasoning_tokens=reason_tok,
                cached_input_tokens=cached_tok,
                cache_write_tokens=cache_write_tokens,
            )
        if lookup_pricing_row(provider, model) is None and (
            in_tok or out_tok or reason_tok or cached_tok
        ):
            logger.warning(
                "usage_pricing_miss provider=%s model=%s — estimated_cost_usd=0; "
                "add FALLBACK_PRICING + model_pricing row",
                provider,
                model,
            )
        component_costs = _token_component_costs(
            provider=provider,
            model=model,
            input_tokens=in_tok,
            output_tokens=out_tok,
            reasoning_tokens=reason_tok,
            cached_input_tokens=cached_tok,
            cache_write_tokens=cache_write_tokens,
        )
        tier_clean = str(tier or "").strip().lower() or None
        metadata_out = _trace_metadata(
            metadata,
            usage_job=usage_job,
        )
        if cache_write_tokens:
            metadata_out["cache_write_tokens"] = max(0, int(cache_write_tokens))
        if tier_clean:
            metadata_out.setdefault("tier", tier_clean)
        pricing_model = normalize_pricing_model(provider, model)
        if pricing_model and pricing_model != model:
            metadata_out.setdefault("pricing_model", pricing_model)
        payload: dict[str, Any] = {
            "usage_job_id": usage_job.id if usage_job else _current_usage_job_id(),
            "billing_item_id": str(
                getattr(get_current_context(), "billing_item_id", "") or ""
            ).strip() or None,
            "project_id": resolved_project,
            "team_id": resolved_team,
            "user_id": resolved_user,
            "tier": tier_clean,
            "provider": provider,
            "model": model,
            "request_kind": request_kind,
            "input_tokens": in_tok,
            "output_tokens": out_tok,
            "reasoning_tokens": reason_tok,
            "cached_input_tokens": cached_tok,
            "input_cost_usd": component_costs["input_cost_usd"],
            "output_cost_usd": component_costs["output_cost_usd"],
            "reasoning_cost_usd": component_costs["reasoning_cost_usd"],
            "cached_input_cost_usd": component_costs["cached_input_cost_usd"],
            "estimated_cost_usd": round(float(estimated_cost_usd), 6),
            "rate_card_estimate_usd": round(float(estimated_cost_usd), 6),
            "provider_reported_cost_usd": (
                round(float(provider_reported_cost_usd), 10)
                if provider_reported_cost_usd is not None
                else None
            ),
            "provider_cost_ticks": (
                max(0, int(provider_cost_ticks))
                if provider_cost_ticks is not None
                else None
            ),
            "request_id": request_id,
            "prompt_cache_key": prompt_cache_key,
            "metadata": metadata_out,
        }
        await self._enqueue(TOKEN_USAGE_TABLE, payload)

    async def record_flat_rate_call(
        self,
        *,
        provider: str,
        model: str,
        usage_job: UsageJobHandle | None = None,
        project_id: str | None = None,
        team_id: str | None = None,
        user_id: str | None = None,
        request_kind: str = "image",
        per_call_multiplier: float = 1.0,
        metadata: dict[str, Any] | None = None,
        provider_reported_cost_usd: float | None = None,
        provider_cost_ticks: int | None = None,
    ) -> float:
        """Record a per-call (non-token) generation charge. Returns the
        estimated cost so the caller can log it alongside the asset."""
        cost = estimate_per_call_cost(provider=provider, model=model, multiplier=per_call_multiplier)
        if cost <= 0.0 and lookup_pricing_row(provider, model) is None:
            logger.warning(
                "usage_pricing_miss provider=%s model=%s flat_rate — estimated_cost_usd=0; "
                "add FALLBACK_PRICING + model_pricing row",
                provider,
                model,
            )
        resolved_project = project_id or (usage_job.project_id if usage_job else None)
        resolved_team = team_id or (usage_job.team_id if usage_job else None)
        resolved_user = user_id or (usage_job.user_id if usage_job else None)
        # Fall back to the ambient UsageContext, the same way usage_job_id does
        # below. Sync callers inside the orchestrator subprocess (the Story Atom
        # usage harvest, most notably) pass neither an explicit project nor a
        # usage_job handle, so their rows landed with project/team/user all
        # NULL — billable via usage_job_id, but invisible to every per-project
        # and per-team cost view. The orchestrator already publishes all three
        # at boot via set_current_context; nothing was reading them.
        if resolved_project is None or resolved_team is None or resolved_user is None:
            ambient = get_current_context()
            resolved_project = resolved_project or (ambient.project_id or None)
            resolved_team = resolved_team or (ambient.team_id or None)
            resolved_user = resolved_user or (ambient.user_id or None)
        if resolved_team is None or resolved_user is None:
            project_team, project_owner = await self._attribution_for_project(resolved_project)
            resolved_team = resolved_team or project_team
            resolved_user = resolved_user or project_owner
        metadata_out = _trace_metadata(metadata, usage_job=usage_job)
        metadata_out["per_call_multiplier"] = per_call_multiplier
        pricing_model = normalize_pricing_model(provider, model)
        if pricing_model and pricing_model != model:
            metadata_out.setdefault("pricing_model", pricing_model)
        payload: dict[str, Any] = {
            "usage_job_id": usage_job.id if usage_job else _current_usage_job_id(),
            "billing_item_id": str(
                getattr(get_current_context(), "billing_item_id", "") or ""
            ).strip() or None,
            "project_id": resolved_project,
            "team_id": resolved_team,
            "user_id": resolved_user,
            "provider": provider,
            "model": model,
            "request_kind": request_kind,
            "per_call_cost_usd": cost,
            "estimated_cost_usd": cost,
            "rate_card_estimate_usd": cost,
            "provider_reported_cost_usd": (
                round(float(provider_reported_cost_usd), 10)
                if provider_reported_cost_usd is not None
                else None
            ),
            "provider_cost_ticks": (
                max(0, int(provider_cost_ticks))
                if provider_cost_ticks is not None
                else None
            ),
            "metadata": metadata_out,
        }
        await self._enqueue(TOKEN_USAGE_TABLE, payload)
        return cost

    async def emit_alert(
        self,
        *,
        team_id: str,
        alert_kind: str,
        severity: str = "warning",
        percent_used: float | None = None,
        message: str,
        project_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        payload = {
            "team_id": team_id,
            "project_id": project_id,
            "alert_kind": alert_kind,
            "severity": severity,
            "percent_used": round(percent_used, 2) if percent_used is not None else None,
            "message": message[:1000],
            "details": details or {},
        }
        await self._enqueue(USAGE_ALERTS_TABLE, payload)

    # ---- internal queue helper ----

    async def _enqueue(self, table: str, row: dict[str, Any]) -> None:
        if self._sync_submission_depth <= 0:
            self.ensure_running()
        queue = self._queue
        try:
            queue.put_nowait((table, row))
        except asyncio.QueueFull:
            logger.warning("usage_tracker queue full (size=%d); dropping %s row", queue.maxsize, table)


# ---------------------------------------------------------------------------
# Module singleton helpers
# ---------------------------------------------------------------------------

_TRACKER: UsageTracker | None = None


def get_usage_tracker() -> UsageTracker | None:
    """Return the process-wide tracker, or None if Supabase is not configured.

    Callers in hot paths should treat None as "tracking disabled" and skip
    gracefully — this keeps the tracker optional in local/dev environments
    without Supabase creds.
    """
    global _TRACKER
    if _TRACKER is not None:
        return _TRACKER
    persistence = get_usage_persistence()
    if persistence is None:
        return None
    _TRACKER = UsageTracker(persistence)
    return _TRACKER


def install_usage_tracker(loop: asyncio.AbstractEventLoop | None = None) -> None:
    """Start the drain task on the supplied (or current) event loop. Safe to
    call repeatedly; later calls are no-ops."""
    tracker = get_usage_tracker()
    if tracker is None:
        return
    tracker.ensure_running(loop=loop)


def run_on_tracker_loop(coro_factory: Callable[[], Any], *, timeout: float = 30.0) -> Any:
    """Run ``coro_factory()`` to completion from a thread that owns no loop.

    Used by synchronous code running under ``asyncio.to_thread`` (the
    Morpheus chat runtime) that needs a *persisted* usage job before the
    provider calls attach to it -- ``track_job_sync`` cannot give one: it
    hands back a handle whose id the tracker never wrote. On the tracker's
    own loop when it is running (the writes land in order with the rest of
    the queue); on a throwaway loop otherwise. Raises from inside a running
    loop, where the caller must ``await`` instead.
    """
    tracker = get_usage_tracker()
    loop = tracker._loop if tracker is not None else None  # noqa: SLF001
    if loop is not None and loop.is_running():
        return asyncio.run_coroutine_threadsafe(coro_factory(), loop).result(timeout=timeout)
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro_factory())
    raise RuntimeError("run_on_tracker_loop called from inside a running event loop")


def flush_usage_tracker_sync() -> int:
    """Drain queued usage rows before a short-lived process exits.

    Sync-callable: the pipeline CLI's phases each run their own
    ``asyncio.run``, so any drain task started inside one dies with that loop
    and rows enqueued by the LAST phase would never be written. Call this once
    at process exit. Returns rows written (0 when tracking is unconfigured).
    """
    tracker = get_usage_tracker()
    if tracker is None:
        return 0
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None
    if loop is not None:
        # Already inside a loop: caller should await drain_pending directly.
        # Scheduling here would return before the write lands.
        return 0
    try:
        return asyncio.run(tracker.drain_pending())
    except Exception as exc:  # noqa: BLE001 - cost data is advisory
        logger.warning("usage_tracker_flush_failed: %s", exc, exc_info=True)
        return 0


# ---------------------------------------------------------------------------
# Fire-and-forget sync adapters (for subprocess-style code paths).
# ---------------------------------------------------------------------------

def _submit_coroutine(coro: Any) -> None:
    """Schedule `coro` on the tracker's loop if possible; otherwise run it
    inline on a throwaway loop. Returns without awaiting in either case."""
    tracker = get_usage_tracker()
    if tracker is None:
        coro.close()
        return
    loop = tracker._loop  # noqa: SLF001
    if loop is not None and loop.is_running():
        asyncio.run_coroutine_threadsafe(coro, loop)
        return
    # `asyncio.get_event_loop()` was the bug: it only raises RuntimeError when
    # a loop is both absent AND unset, so on the orchestrator subprocess it
    # quietly handed back a never-started loop, `create_task` parked the
    # coroutine on it, and the row died there — no exception, no log, no queue
    # entry for `flush_usage_tracker_sync` to find. `get_running_loop` is the
    # one that tells the truth, so the synchronous fallback below is reachable.
    try:
        running = asyncio.get_running_loop()
    except RuntimeError:
        running = None
    if running is not None:
        running.create_task(coro)
        return
    # No running loop anywhere: drain synchronously. Swallow errors — the data
    # is advisory, but losing it silently is what this branch exists to stop.
    async def _submit_and_drain() -> None:
        """Run one sync submission without a cancellable background drain."""
        tracker._sync_submission_depth += 1  # noqa: SLF001
        submission_error: BaseException | None = None
        submission_traceback = None
        try:
            try:
                await coro
            except BaseException as exc:  # noqa: bare-except-ok - re-raised after drain
                submission_error = exc
                submission_traceback = exc.__traceback__
            try:
                await tracker.drain_pending()
            except asyncio.CancelledError as drain_exc:
                if submission_error is None:
                    raise
                logger.warning(
                    "Synchronous usage drain was cancelled after submission error: %s",
                    drain_exc,
                    exc_info=True,
                )
            except Exception as drain_exc:
                if submission_error is None:
                    raise
                logger.warning(
                    "Synchronous usage drain also failed after submission error: %s",
                    drain_exc,
                    exc_info=True,
                )
        finally:
            tracker._sync_submission_depth = max(  # noqa: SLF001
                0,
                tracker._sync_submission_depth - 1,  # noqa: SLF001
            )
        if submission_error is not None:
            raise submission_error.with_traceback(submission_traceback)

    try:
        asyncio.run(_submit_and_drain())
    except Exception as _exc:
        logger.warning("Synchronous usage drain failed: %s", _exc, exc_info=True)


def record_token_usage_sync(**kwargs: Any) -> None:
    """Sync wrapper suitable for calling from blocking code paths (workers,
    CLI tools). Non-blocking best-effort."""
    tracker = get_usage_tracker()
    if tracker is None:
        return
    _submit_coroutine(tracker.record_token_usage(**kwargs))


def record_flat_rate_call_sync(**kwargs: Any) -> None:
    tracker = get_usage_tracker()
    if tracker is None:
        return
    _submit_coroutine(tracker.record_flat_rate_call(**kwargs))


# ---------------------------------------------------------------------------
# Context managers / decorators
# ---------------------------------------------------------------------------

@asynccontextmanager
async def track_job(
    *,
    project_id: str | None,
    job_type: str,
    **kwargs: Any,
):
    """Async context manager that opens a usage_job row on entry and closes
    it on exit with `succeeded`/`failed` depending on whether the block
    raised. Yields the handle so nested LLM calls can attach token usage.

    Example:
        async with track_job(project_id=pid, job_type="generate_image") as job:
            result = await handler.generate(input)
            await tracker.record_token_usage(usage_job=job, ...)
    """
    tracker = get_usage_tracker()
    if tracker is None:
        yield None
        return
    handle = await tracker.start_job(project_id=project_id, job_type=job_type, **kwargs)
    try:
        yield handle
    except Exception as exc:
        await tracker.complete_job(
            handle,
            status="failed",
            metadata={"error_type": type(exc).__name__, "error": str(exc)[:500]},
        )
        raise
    else:
        await tracker.complete_job(handle, status="succeeded")


@contextmanager
def track_job_sync(
    *,
    project_id: str | None,
    job_type: str,
    **kwargs: Any,
):
    """Sync sibling of `track_job`. Fires the start/complete writes on the
    tracker's background loop without blocking."""
    tracker = get_usage_tracker()
    if tracker is None:
        yield None
        return
    started = _utc_now()
    handle = UsageJobHandle(
        id=str(uuid.uuid4()),
        project_id=kwargs.get("project_id_override") or project_id,
        team_id=kwargs.get("team_id"),
        user_id=kwargs.get("user_id"),
        job_type=job_type,
        started_at=started,
        metadata=dict(kwargs.get("metadata") or {}),
    )
    _submit_coroutine(tracker.start_job(project_id=project_id, job_type=job_type, **kwargs))
    status = "succeeded"
    error_info: dict[str, Any] = {}
    try:
        yield handle
    except Exception as exc:
        status = "failed"
        error_info = {"error_type": type(exc).__name__, "error": str(exc)[:500]}
        raise
    finally:
        _submit_coroutine(
            tracker.complete_job(
                handle,
                status=status,
                metadata={**handle.metadata, **error_info},
            )
        )


# ---------------------------------------------------------------------------
# Helpers to extract xAI / OpenAI usage payloads
# ---------------------------------------------------------------------------

def extract_usage_from_response(response: Any) -> dict[str, int]:
    """Pull input / output / reasoning / cached token counts from an xAI or
    OpenAI SDK response object. Returns zeroed fields if the payload isn't
    shaped as expected — never raises."""
    usage = getattr(response, "usage", None)
    if usage is None and isinstance(response, dict):
        usage = response.get("usage")
    if usage is None:
        return {"input_tokens": 0, "output_tokens": 0, "reasoning_tokens": 0, "cached_input_tokens": 0}

    def _get(attr: str, default: int = 0) -> int:
        if isinstance(usage, dict):
            value = usage.get(attr)
        else:
            value = getattr(usage, attr, None)
        try:
            return max(0, int(value or 0))
        except (TypeError, ValueError):
            return default

    # Chat completions API uses prompt_tokens / completion_tokens.
    # Responses API uses input_tokens / output_tokens.
    # Both may surface reasoning and cached_tokens via details blobs.
    input_tokens = _get("input_tokens") or _get("prompt_tokens")
    output_tokens = _get("output_tokens") or _get("completion_tokens")
    reasoning_tokens = 0
    cached_input_tokens = 0

    details = None
    if isinstance(usage, dict):
        details = usage.get("completion_tokens_details") or usage.get("output_tokens_details")
    else:
        details = getattr(usage, "completion_tokens_details", None) or getattr(usage, "output_tokens_details", None)
    if details is not None:
        if isinstance(details, dict):
            reasoning_tokens = max(0, int(details.get("reasoning_tokens") or 0))
        else:
            reasoning_tokens = max(0, int(getattr(details, "reasoning_tokens", 0) or 0))

    prompt_details = None
    if isinstance(usage, dict):
        prompt_details = usage.get("prompt_tokens_details") or usage.get("input_tokens_details")
    else:
        prompt_details = getattr(usage, "prompt_tokens_details", None) or getattr(usage, "input_tokens_details", None)
    if prompt_details is not None:
        if isinstance(prompt_details, dict):
            cached_input_tokens = max(0, int(prompt_details.get("cached_tokens") or 0))
        else:
            cached_input_tokens = max(0, int(getattr(prompt_details, "cached_tokens", 0) or 0))

    return {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "reasoning_tokens": reasoning_tokens,
        "cached_input_tokens": cached_input_tokens,
    }


# ---------------------------------------------------------------------------
# Process-scoped context (project / user / team IDs set by the request
# handler) so deep code paths don't have to thread the IDs through every
# call. Workers import CURRENT_CONTEXT and set it per-job.
# ---------------------------------------------------------------------------

from contextvars import ContextVar


@dataclass(slots=True)
class UsageContext:
    project_id: str | None = None
    team_id: str | None = None
    user_id: str | None = None
    run_id: str | None = None
    phase: str | None = None
    handler: str | None = None
    tier: str | None = None
    # Pipeline run's usage_jobs row id. Bind ONLY ids the worker persisted
    # via start_job — token_usage.usage_job_id is an FK into usage_jobs(id).
    usage_job_id: str | None = None
    # One provider-call billing lease. Media handlers inherit this through the
    # ContextVar (or the internal-generation header) so usage rows settle
    # against exactly one wallet item.
    billing_item_id: str | None = None


CURRENT_CONTEXT: ContextVar[UsageContext] = ContextVar("usage_context", default=UsageContext())


def set_current_context(**fields: Any) -> UsageContext:
    """Build a new UsageContext from the currently-active one and install it.

    Returns the new context so the caller can stash and restore later. Use
    `reset_context_token` to revert if you saved the token from the raw
    ContextVar.set() call.
    """
    current = CURRENT_CONTEXT.get()
    merged = UsageContext(
        project_id=fields.get("project_id", current.project_id),
        team_id=fields.get("team_id", current.team_id),
        user_id=fields.get("user_id", current.user_id),
        run_id=fields.get("run_id", current.run_id),
        phase=fields.get("phase", current.phase),
        handler=fields.get("handler", current.handler),
        tier=fields.get("tier", current.tier),
        usage_job_id=fields.get("usage_job_id", current.usage_job_id),
        billing_item_id=fields.get("billing_item_id", current.billing_item_id),
    )
    CURRENT_CONTEXT.set(merged)
    return merged


@contextmanager
def activate_usage_context(**fields: Any):
    """Temporarily install a UsageContext for the duration of a with-block."""
    current = CURRENT_CONTEXT.get()
    merged = UsageContext(
        project_id=fields.get("project_id", current.project_id),
        team_id=fields.get("team_id", current.team_id),
        user_id=fields.get("user_id", current.user_id),
        run_id=fields.get("run_id", current.run_id),
        phase=fields.get("phase", current.phase),
        handler=fields.get("handler", current.handler),
        tier=fields.get("tier", current.tier),
        usage_job_id=fields.get("usage_job_id", current.usage_job_id),
        billing_item_id=fields.get("billing_item_id", current.billing_item_id),
    )
    token = CURRENT_CONTEXT.set(merged)
    try:
        yield merged
    finally:
        CURRENT_CONTEXT.reset(token)


def get_current_context() -> UsageContext:
    return CURRENT_CONTEXT.get()
