"""
Abstract base handler and shared utilities for media generation.

Centralises Replicate API integration (predict, poll, upload, download),
retry logic (tenacity), error classification, model parameter adaptation,
and fallback-chain execution so individual handlers stay lean.

@AI_STATUS:COMPLETE
@AI_REASONING: Single base class keeps API ceremony (auth, headers, retry,
    polling, data-URI encoding) in one place. Handlers only override
    generate() and build their model-specific input dicts.
    generate_batch() added for semaphore-capped (10) concurrent execution.
    _make_error_output() is the fallback — overridden by each handler for
    typed error outputs with preserved IDs.
@AI_DEPENDS: handlers/models.py:MODEL_ROUTES,RESOLUTION_SPECS
@AI_WARN: A failed prediction create is an ambiguous paid outcome. Do not
    retry its POST or fall back until the provider attempt is reconciled.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import logging
import mimetypes
import os
import time
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

import httpx
from tenacity import RetryError

from core.logging import log_event, log_exception
from core.media_safety import prediction_has_safety_flag, safety_flag_error
from core.telemetry import build_request_headers
from core.windows_path import path_write_bytes_atomic

from .models import MODEL_ROUTES, ModelRoute
from .replicate_recovery import (
    ProviderOutcomeUncertain,
    choose_existing,
    input_digest,
    matching_predictions,
    prior_create_receipts,
    record_create_intent,
    reservation_window,
)

# CONCURRENCY_ROADMAP D3 — circuit breaker around Replicate.
# When Replicate is having a sustained bad day, tenacity's retry path
# alone amplifies the outage (every worker loops 3x with exp backoff,
# all in lockstep). The breaker fails the call fast for `open_seconds`
# after `failure_threshold` failures inside `window_seconds`, then
# probes once via half_open. The retry decorator still wraps the
# breaker call so transient blips inside a closed window heal.
try:
    from core.circuit_breaker import (
        CircuitBreakerOpenError,
        get_breaker,
    )
    from persistence import get_persistence_client
    from pipeline.rep_health_coordinator import aggregate_health_signals, modulate_local_breaker
    _REPLICATE_BREAKER = get_breaker(
        "replicate.predictions",
        failure_threshold=10,
        window_seconds=60.0,
        open_seconds=30.0,
    )
except Exception:  # noqa: bare-except-ok  # pragma: no cover - defensive in case circuit_breaker import fails
    _REPLICATE_BREAKER = None
    CircuitBreakerOpenError = RuntimeError  # type: ignore[assignment]
    aggregate_health_signals = None  # type: ignore[assignment]
    modulate_local_breaker = None  # type: ignore[assignment]
    get_persistence_client = None  # type: ignore[assignment]

# Admin Console cost tracking. Optional — None in local dev without Supabase.
try:  # pragma: no cover - exercised via integration
    from core.usage_tracking import (
        estimate_per_call_cost,
        get_current_context,
        get_usage_tracker,
    )
except Exception:  # noqa: BLE001 bare-except-ok
    estimate_per_call_cost = None  # type: ignore[assignment]
    get_current_context = None  # type: ignore[assignment]
    get_usage_tracker = None  # type: ignore[assignment]

# Phase B.3 consolidation entrypoint — owns attribution + fire-and-forget
# scheduling so this module only composes provider-specific metadata.
from core.cost_tracking import get_cost_tracker  # noqa: E402
_COST_TRACKER = get_cost_tracker()

logger = logging.getLogger("handlers")
_LAST_REP_HEALTH_MODULATION_TS = 0.0

# ── Constants ──────────────────────────────────────────────────────

REPLICATE_API_BASE = "https://api.replicate.com/v1"
POLL_INITIAL_INTERVAL_S = 2
POLL_MAX_INTERVAL_S = 15
POLL_BACKOFF_FACTOR = 1.5
# Attempt-count bound. With POLL_INITIAL_INTERVAL_S=2 growing by
# POLL_BACKOFF_FACTOR up to POLL_MAX_INTERVAL_S=15, 120 attempts is roughly
# ~29 minutes of wall-clock, NOT 10 — the prior comment was wrong. The real
# upper bound is POLL_MAX_WALL_S below, which trips first.
POLL_MAX_ATTEMPTS = 120
# Default hard wall-clock ceiling on a single prediction's polling. Kept
# strictly below the Phase-4 per-item watchdog so a wedged Replicate
# prediction times out here (returning a {"status": "timeout"} terminal
# shape) before the item-level watchdog has to cancel the whole render task.
# This is sized for image-class predictions; handlers whose predictions
# legitimately run longer (e.g. video) override `poll_max_wall_s` on the
# class — `None` disables the wall clock and leaves only the attempt bound.
POLL_MAX_WALL_S = 540
# How many CONSECUTIVE poll-GET failures to tolerate before abandoning the
# prediction. A single transient 5xx on the status GET used to raise out of
# the poll loop, and upstream retries then created brand-new predictions
# while the abandoned one kept running (and billing).
POLL_TRANSIENT_ERROR_RETRIES = 3
DOWNLOAD_MAX_ATTEMPTS = 4
DOWNLOAD_RETRY_BASE_S = 1.0
DOWNLOAD_RETRYABLE_STATUSES = {408, 409, 425, 429, 500, 502, 503, 504}
# Legacy knob: safety-filter failures are deterministic for an unchanged
# (model, input) pair, so re-POSTing the identical payload is never retried
# anymore (see _replicate_predict_with_safety_retries). Kept for external
# references.
SAFETY_FLAG_RETRY_ATTEMPTS = 3

# Legacy alias kept for any external references
POLL_INTERVAL_S = POLL_INITIAL_INTERVAL_S


def _tail_text(value: Any, *, limit: int = 1200) -> str:
    text = str(value or "").strip()
    if len(text) <= limit:
        return text
    return f"{text[:limit]}...<truncated {len(text) - limit} chars>"


def _safe_response_json(response: httpx.Response) -> Any:
    try:
        return response.json()
    except Exception:  # noqa: bare-except-ok - non-JSON body falls back to text preview
        return {"text": _tail_text(getattr(response, "text", ""))}


def video_model_provider(model: str) -> str:
    """Which API a video model id is called through: ``"xai"`` or ``"replicate"``.

    The id's own shape is the discriminator, and deliberately so — it is the
    single fact that has to stay true for the API call, the rate-card lookup
    and the 720p scaling rule to agree with each other:

    * ``"xai/grok-imagine-r2v"`` — a provider-prefixed slug is a Replicate SKU.
    * ``"grok-imagine-video-1.5"`` — a bare id is xAI's own model, called
      directly at ``api.x.ai/v1/videos``.

    Note the trap in the first one: ``xai/...`` names xAI as the *model
    vendor*, not as the API we bill. Anything keying off the ``xai`` substring
    rather than the slug shape gets that backwards.
    """
    return "replicate" if "/" in str(model or "") else "xai"


# Per-second price multipliers over each video SKU's 480p base rate.
#
# CORRECTED 2026-08-05. This used to be a boolean — "Replicate tiers, native
# xAI is flat" — on the belief that docs.x.ai published one price per model.
# It publishes a tier table, and the widely-quoted "$0.080/sec" for
# grok-imagine-video-1.5 is its 480p rate:
#
#     grok-imagine-video-1.5   480p $0.08   720p $0.14   1080p $0.25
#     grok-imagine-video       480p $0.05   720p $0.07
#     xai/grok-imagine-r2v     480p $0.05   720p $0.07     (Replicate)
#
# Ratios rather than absolute prices, because the rate card holds the base and
# this scales it — keeping one source for the money. A resolution absent from
# a model's table falls back to 1.0 rather than guessing, so an unpriced tier
# records at base instead of at a number nobody published.
_VIDEO_RESOLUTION_MULTIPLIERS: dict[str, dict[str, float]] = {
    # 0.14/0.08 and 0.25/0.08.
    "grok-imagine-video-1.5": {"480p": 1.0, "720p": 1.75, "1080p": 3.125},
    # 0.07/0.05 — the same 1.4x on both the native and Replicate SKUs.
    "grok-imagine-video": {"480p": 1.0, "720p": 1.4},
    "xai/grok-imagine-video": {"480p": 1.0, "720p": 1.4},
    "xai/grok-imagine-r2v": {"480p": 1.0, "720p": 1.4},
    "xai/grok-imagine-video-extension": {"480p": 1.0, "720p": 1.4},
    # Replicate lists $0.1028/s at 480p and $0.2312/s at 720p (2.25x). The
    # animation lane renders at 480p today; without this row a resolution
    # change would have billed 720p at the 480p rate (audit M-10).
    "bytedance/seedance-2.5": {"480p": 1.0, "720p": 2.25},
}

# docs.x.ai bills media INPUT separately from the generated seconds:
# grok-imagine-video-1.5 is "$0.01 / img". A reference-to-video call ships up
# to 7 images, so this is ~$0.07 on a clip whose 480p seconds cost $0.40 —
# far too large to leave out of a per-job cost row.
_VIDEO_INPUT_IMAGE_USD: dict[str, float] = {
    "grok-imagine-video-1.5": 0.01,
    "grok-imagine-video": 0.002,
}


def _video_resolution_multiplier(model: str, resolution: Any) -> float:
    """Scale factor from a video SKU's 480p base to the tier requested."""
    tiers = _VIDEO_RESOLUTION_MULTIPLIERS.get(str(model or "").lower())
    if not tiers:
        return 1.0
    return tiers.get(str(resolution or "").strip().lower(), 1.0)


def _video_resolution_is_tiered(model: str) -> bool:
    """Whether this video SKU prices any tier above its 480p base.

    Retained for callers that only need the yes/no; the scale itself comes
    from :func:`_video_resolution_multiplier`.
    """
    return bool(_VIDEO_RESOLUTION_MULTIPLIERS.get(str(model or "").lower()))


def video_input_image_usd(model: str) -> float:
    """Per-image charge for media handed to a video model, or 0.0."""
    return _VIDEO_INPUT_IMAGE_USD.get(str(model or "").lower(), 0.0)


def _provider_reported_video_seconds(completed: Any) -> float | None:
    """Seconds of video the provider says it produced, or None.

    A video model may return a clip SHORTER than the duration requested —
    xAI's own docs show a 10s request answered with ``"duration": 8`` — and a
    per-second SKU bills the seconds delivered, not the seconds asked for.
    Pricing the request therefore overstates cost on every truncated clip.

    Only fields that unambiguously mean *video length* are accepted. Replicate's
    ``metrics.predict_time`` is wall-clock generation time and is deliberately
    NOT consulted: billing a 90-second render as 90 seconds of footage would be
    far worse than falling back to the requested duration.
    """
    if not isinstance(completed, dict):
        return None
    candidates: list[Any] = []
    video = completed.get("video")
    if isinstance(video, dict):
        candidates.append(video.get("duration"))
    output = completed.get("output")
    if isinstance(output, dict):
        candidates.append(output.get("duration"))
        inner = output.get("video")
        if isinstance(inner, dict):
            candidates.append(inner.get("duration"))
    candidates.append(completed.get("duration"))
    for raw in candidates:
        if raw is None or isinstance(raw, bool):
            continue
        try:
            seconds = float(raw)
        except (TypeError, ValueError):
            continue
        if seconds > 0:
            return seconds
    return None


def _replicate_cost_shape(
    model: str,
    adapted_input: dict[str, Any],
    completed: Any = None,
) -> tuple[float, str]:
    """Return (per_call_multiplier, request_kind) for cost tracking.

    Maps the handler's adapted input onto the pricing table's per-unit
    rate. The migration seeds the *base* rate (1K/2K for nano-banana-pro,
    1-4MP for p-image-upscale, 1-second for grok-imagine-video); this
    Scales the seeded base rate to the actual billable quantity using the
    provider route's resolution/price tiers.
    """
    lowered = (model or "").lower()

    if "video" in lowered or "r2v" in lowered:
        # Grok Imagine video bills per second. Prefer the seconds the provider
        # says it DELIVERED over the seconds we asked for: a per-second SKU
        # bills the footage returned, and a truncated clip priced on the
        # request is recorded dearer than it was charged. xAI's own docs show a
        # 10s request answered with "duration": 8. Falls back to the requested
        # duration, then to 5s.
        #
        # Resolution tiering belongs to the MODEL, on either API — corrected
        # 2026-08-05, having previously been treated as a Replicate quirk with
        # the native SKU billed flat. docs.x.ai tiers grok-imagine-video-1.5
        # 480p $0.08 / 720p $0.14 / 1080p $0.25, so the rate-card row is a 480p
        # base and a 720p clip recorded unscaled under-bills by 75%.
        duration = _provider_reported_video_seconds(completed)
        if duration is None:
            duration_raw = adapted_input.get("duration")
            try:
                duration = float(duration_raw) if duration_raw is not None else 5.0
            except (TypeError, ValueError):
                duration = 5.0
        multiplier = max(1.0, duration)
        multiplier *= _video_resolution_multiplier(model, adapted_input.get("resolution"))
        return multiplier, "video"

    if "nano-banana-pro" in lowered:
        # Nano Banana Pro: 1K/2K is $0.15, 4K is $0.30 per
        # The provider contract is maintained with the handler architecture.
        # Base rate is 1K/2K; 4K doubles the multiplier.
        resolution = str(adapted_input.get("resolution") or "2K").upper()
        if resolution == "4K":
            return 2.0, "image"
        return 1.0, "image"

    if "nano-banana-2" in lowered:
        # Nano Banana 2 (Flash): Replicate doesn't publish a tiered
        # rate sheet (per replicate_nano-banana-2.md), but resolution
        # is still recorded so analytics can split spend if a tier
        # ever lands. Multiplier stays 1.0 across resolutions until
        # we have authoritative per-tier numbers.
        return 1.0, "image"

    if "gpt-image" in lowered:
        # GPT Image 2 bills per returned image, and its tier knob is `quality`
        # (low/medium/high/auto) — it has no `resolution` at all, so the
        # resolution branches above would never have applied to it.
        #
        # `number_of_images` is the unambiguous part and is what scales here: a
        # request for n images is n images billed, and without this the second
        # onward were free in the ledger.
        #
        # The tier is NOT scaled. The rate-card row is seeded at the tier this
        # pipeline actually calls (`quality="high"`, the comic page route) and
        # Replicate publishes no per-tier numbers for this SKU, so a ratio here
        # would be a guess billed as a fact. The tier is recorded on the cost
        # row instead (see _track_replicate_cost), which is what lets a real
        # per-tier number be derived from actual spend later.
        try:
            count = max(1, int(adapted_input.get("number_of_images") or 1))
        except (TypeError, ValueError):
            count = 1
        return float(count), "image"

    if "upscale" in lowered:
        # PrunaAI p-image-upscale: $0.005 for 1-4MP, $0.01 for 5-8MP.
        # Base rate is the lower tier; if the caller asked for >4MP the
        # multiplier doubles.
        target_mp = adapted_input.get("target_megapixels")
        try:
            if target_mp is not None and float(target_mp) > 4.0:
                return 2.0, "image"
        except (TypeError, ValueError):
            pass
        factor = adapted_input.get("factor")
        try:
            if factor is not None and float(factor) > 2.0:
                return 2.0, "image"
        except (TypeError, ValueError):
            pass
        return 1.0, "image"

    return 1.0, "image"


def _count_payload_images(value: Any) -> int:
    if isinstance(value, str):
        return 1 if value.startswith(("data:image/", "http://", "https://")) else 0
    if isinstance(value, list):
        return sum(_count_payload_images(item) for item in value)
    if isinstance(value, dict):
        return sum(_count_payload_images(item) for item in value.values())
    return 0


def _media_generation_metadata(
    *,
    handler_name: str,
    request_kind: str,
    billing_input: dict[str, Any] | None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Mechanical, non-content metadata for generated media cost rows."""
    source = billing_input or {}
    prompt = str(source.get("prompt") or "")
    metadata: dict[str, Any] = {
        "generation_kind": request_kind,
        "media_generation": True,
        "handler": handler_name,
        "request_input_chars": len(prompt),
        "request_prompt_chars": len(prompt),
        "reference_image_count": 0,
    }
    image_fields = ("image_input", "reference_images", "image", "video")
    metadata["reference_image_count"] = sum(_count_payload_images(source.get(key)) for key in image_fields)
    if extra:
        metadata.update({key: value for key, value in extra.items() if value is not None})
    return metadata


async def _maybe_modulate_replicate_breaker() -> None:
    """Best-effort REP health modulation, throttled to avoid per-call DB load."""
    global _LAST_REP_HEALTH_MODULATION_TS
    if (
        _REPLICATE_BREAKER is None
        or aggregate_health_signals is None
        or modulate_local_breaker is None
        or get_persistence_client is None
        or os.getenv("MORPHEUSWIRE_REP_HEALTH_ENABLE", "1").strip().lower()
        in {"0", "false", "no", "off"}
    ):
        return
    interval = float(os.getenv("MORPHEUSWIRE_REP_HEALTH_PUBLISH_INTERVAL_S", "5"))
    now = time.monotonic()
    if now - _LAST_REP_HEALTH_MODULATION_TS < interval:
        return
    _LAST_REP_HEALTH_MODULATION_TS = now
    persistence = get_persistence_client()
    if persistence is None:
        return
    try:
        score = await aggregate_health_signals(persistence, "replicate")
        modulate_local_breaker(_REPLICATE_BREAKER, score)
    except Exception:
        logger.warning("REP health modulation failed", exc_info=True)


def _trace_fields(extra_headers: dict[str, str] | None = None, **fields: Any) -> dict[str, Any]:
    payload = dict(fields)
    headers = extra_headers or {}
    run_id = str(headers.get("X-MorpheusWire-Run-Id") or "").strip()
    phase = str(headers.get("X-MorpheusWire-Phase") or "").strip()
    frame_id = str(headers.get("X-MorpheusWire-Frame-Id") or "").strip()
    asset_id = str(headers.get("X-MorpheusWire-Asset-Id") or "").strip()
    if run_id:
        payload["run_id"] = run_id
    if phase:
        payload["phase"] = phase
    if frame_id:
        payload["frame_id"] = frame_id
    if asset_id:
        payload["asset_id"] = asset_id
    return payload


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  Error classification (mirrors server.py's _classify_replicate_error)
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

SAFETY_TRIGGER_HINTS: list[str] = [
    "Avoid: blood, wound, gunshot, gore, corpse, dead body, kill",
    "Avoid: weapon aimed at camera, violence in progress",
    "Rephrase: 'injured soldier' -> 'battle-worn soldier with torn uniform'",
    "Rephrase: 'gunshot wound' -> 'damaged combat gear'",
    "Rephrase: 'blood' -> 'dirt and grime'",
    "Tip: Focus on emotion and atmosphere rather than explicit injury",
    "Tip: Use 'war photography' or 'documentary style' framing",
]


def classify_replicate_error(error_msg: str, logs: str = "") -> dict[str, Any]:
    """Parse a Replicate error to determine failure type and recoverability."""
    combined = f"{error_msg} {logs}".lower()

    if any(kw in combined for kw in ("nsfw", "safety", "blocked", "e005")):
        return {
            "failure_type": "SAFETY_FILTER",
            "is_retryable": True,
            "rephrase_hints": SAFETY_TRIGGER_HINTS,
        }
    if any(kw in combined for kw in ("timeout", "e004", "timed out")):
        return {
            "failure_type": "TIMEOUT",
            "is_retryable": False,
            "rephrase_hints": [],
        }
    if any(
        kw in combined
        for kw in (
            "capacity",
            "unavailable",
            "overloaded",
            "503",
            "502",
            "bad gateway",
            "please retry",
            "interrupted",
            "retries exhausted",
            "code: pa",
            "e003",
        )
    ):
        return {
            "failure_type": "UPSTREAM_TRANSIENT",
            "is_retryable": True,
            "rephrase_hints": [],
        }
    return {
        "failure_type": "MODEL_ERROR",
        "is_retryable": False,
        "rephrase_hints": [],
    }


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  Model-specific input adaptation (mirrors server.py's _adapt_input)
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


def adapt_input_for_model(model: str, base_input: dict) -> dict:
    """
    Strip or inject parameters to match each model's accepted schema.

    Each Replicate model has a different input contract:
    - nano-banana-2: no safety_filter_level, no allow_fallback_model
    - nano-banana-pro: no google_search/image_search; adds safety + fallback
    - nano-banana (base): only prompt/image_input/aspect_ratio/output_format
    - p-image: prompt/aspect_ratio/seed/disable_safety_checker (no output_format)
    - p-image-edit: prompt/images/aspect_ratio/seed/turbo/disable_safety_checker;
      renames image_input->images (edit target first), forces turbo off
    - grok-imagine-video: prompt/image/duration/resolution/aspect_ratio/mode
    - grok-imagine-r2v: prompt/reference_images/duration/resolution/aspect_ratio
    - seedance-2.5: prompt/image/duration/resolution/aspect_ratio/audio/output
    - gpt-image-2: prompt/input_images/aspect_ratio(1:1|3:2|2:3)/quality/
      output_format/moderation/background/number_of_images/openai_api_key;
      renames image_input->input_images, drops resolution/safety_filter_level/seed
    """
    inp = dict(base_input)

    if model in {"google/nano-banana-2", "google/nano-banana-2-lite"}:
        inp.pop("safety_filter_level", None)
        inp.pop("allow_fallback_model", None)
        # `quality` is GPT Image 2's tier knob. The comic page route asks for it
        # and these models are that route's fallback, so it arrives here and
        # would be rejected as an unknown input rather than ignored.
        inp.pop("quality", None)

    elif model == "google/nano-banana-pro":
        inp.pop("google_search", None)
        inp.pop("image_search", None)
        inp.setdefault("safety_filter_level", "block_only_high")
        inp.pop("quality", None)

    elif model == "google/nano-banana":
        allowed = {"prompt", "image_input", "aspect_ratio", "output_format"}
        inp = {k: v for k, v in inp.items() if k in allowed}

    elif model == "openai/gpt-image-2":
        # gpt-image-2's schema differs from nano-banana: conditioning images
        # arrive as `input_images` (not `image_input`), there is no
        # resolution/safety_filter_level/seed, and quality is a tier
        # (low/medium/high/auto). Rename the conditioning key, then whitelist
        # the accepted params so nano-banana-only fields are dropped.
        # `openai_api_key` is optional — when absent Replicate bills the call
        # via REPLICATE_API_TOKEN, matching how every other model here is paid.
        if "image_input" in inp and "input_images" not in inp:
            inp["input_images"] = inp.pop("image_input")
        allowed = {
            "prompt",
            "input_images",
            "aspect_ratio",
            "quality",
            "number_of_images",
            "output_format",
            "background",
            "moderation",
            "openai_api_key",
        }
        inp = {k: v for k, v in inp.items() if k in allowed}

    elif model == "prunaai/p-image":
        # p-image only accepts: prompt, aspect_ratio, seed, width, height,
        # disable_safety_checker. It ALWAYS outputs JPG.
        allowed = {
            "prompt",
            "aspect_ratio",
            "seed",
            "width",
            "height",
            "disable_safety_checker",
        }
        inp = {k: v for k, v in inp.items() if k in allowed}

    elif model == "prunaai/p-image-edit":
        # p-image-edit takes the picture to edit as the FIRST member of
        # `images` (its own words), not `image` or `image_input`, and defaults
        # aspect_ratio to "match_input_image" — which is exactly what a restyle
        # wants, so the ratio is left unset rather than forced.
        #
        # `turbo` defaults ON and the model's own guidance is to turn it off for
        # complicated tasks. Converting the rendering medium of a whole picture
        # while holding its content fixed is the complicated case, so this lane
        # opts out; a turbo restyle drifts the composition it exists to keep.
        if "image_input" in inp and "images" not in inp:
            inp["images"] = inp.pop("image_input")
        if "image" in inp and "images" not in inp:
            inp["images"] = [inp.pop("image")]
        inp.setdefault("turbo", False)
        allowed = {
            "prompt",
            "images",
            "aspect_ratio",
            "seed",
            "turbo",
            "disable_safety_checker",
        }
        inp = {k: v for k, v in inp.items() if k in allowed}

    elif model == "prunaai/p-image-upscale":
        allowed = {
            "image",
            "mode",
            "target_megapixels",
            "factor",
            "enhance_realism",
            "enhance_details",
            "output_format",
            "quality",
        }
        inp = {k: v for k, v in inp.items() if k in allowed}

    elif model == "xai/grok-imagine-video":
        allowed = {
            "prompt",
            "image",
            "video",
            "mode",
            "duration",
            "resolution",
            "aspect_ratio",
        }
        inp = {k: v for k, v in inp.items() if k in allowed}

    elif model == "xai/grok-imagine-r2v":
        allowed = {
            "prompt",
            "reference_images",
            "duration",
            "resolution",
            "aspect_ratio",
        }
        inp = {k: v for k, v in inp.items() if k in allowed}

    elif model == "bytedance/seedance-2.5":
        # Image-to-video is deliberately used for frame-owned clips.  It is
        # mutually exclusive with Seedance's reference_images mode, so the
        # approved composed frame remains the sole visual input.
        allowed = {
            "prompt", "image", "duration", "resolution", "aspect_ratio",
            "generate_audio", "watermark", "output_format",
        }
        inp = {k: v for k, v in inp.items() if k in allowed}

    return inp


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  Base Handler
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


class BaseHandler(ABC):
    """
    Abstract base for all media generation handlers.

    Provides:
    - Replicate API predict / poll / upload / download
    - Model fallback-chain execution
    - Error classification
    - Async HTTP client lifecycle (shared or owned)

    Subclasses override ``generate()`` and set ``handler_name``.
    """

    handler_name: str = ""  # Override in each subclass

    # Wall-clock ceiling for _poll_prediction. The default suits image-class
    # predictions; handlers whose predictions legitimately run longer (e.g.
    # video, where callers budget up to 1800s) override this. `None` disables
    # the wall clock so only POLL_MAX_ATTEMPTS (~29 min) bounds polling.
    poll_max_wall_s: float | None = POLL_MAX_WALL_S

    def __init__(
        self,
        replicate_token: str,
        xai_key: str = "",
        http_client: httpx.AsyncClient | None = None,
    ):
        self.replicate_token = replicate_token
        self.xai_key = xai_key or os.getenv("XAI_API_KEY", "")
        self._client = http_client
        self._owns_client = http_client is None

    # ── Lifecycle ──────────────────────────────────────────────

    @property
    def client(self) -> httpx.AsyncClient:
        """Lazy-create or return shared HTTP client."""
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(300.0, connect=30.0)
            )
            self._owns_client = True
        return self._client

    async def close(self) -> None:
        """Close the HTTP client if we own it."""
        if self._owns_client and self._client is not None:
            await self._client.aclose()
            self._client = None

    async def __aenter__(self) -> "BaseHandler":
        return self

    async def __aexit__(self, *exc: Any) -> None:
        await self.close()

    # ── Abstract Interface ─────────────────────────────────────

    @abstractmethod
    async def generate(self, inp: Any) -> Any:
        """Generate media from a typed input. Override in each handler."""
        ...

    # ── Admin Console cost tracking ─────────────────────────────

    def _track_replicate_cost(
        self,
        *,
        model: str,
        prediction: dict,
        extra_headers: dict[str, str] | None = None,
        per_call_multiplier: float = 1.0,
        request_kind: str = "image",
        billing_input: dict[str, Any] | None = None,
        generation_metadata: dict[str, Any] | None = None,
        provider: str = "replicate",
    ) -> None:
        """Fire-and-forget cost row for a successful flat-rate prediction.

        Provider-specific metadata is composed here (handler name, prediction
        id/status, trace fields, billing-relevant request shape) and handed to
        :class:`core.cost_tracking.CostTracker` which owns attribution
        resolution + fire-and-forget scheduling. Phase B.3 consolidation —
        see ``core/cost_tracking.py``.

        ``provider`` selects the rate-card half the charge is priced from and
        must match the FALLBACK_PRICING key. It is not cosmetic: the same
        Grok Imagine video capability is a $0.05/sec Replicate row and a
        $0.08/sec native xAI row, so recording a native clip as ``replicate``
        would price it off a row it never touched. The completed-response id
        is read from ``id`` or ``request_id`` — Replicate names it the first,
        xAI the second.
        """
        from pipeline.media.reference_purchase import current_reference_purchase, purchase_id
        reference = current_reference_purchase()
        trace = _trace_fields(extra_headers)
        metadata: dict[str, Any] = _media_generation_metadata(
            handler_name=self.handler_name,
            request_kind=request_kind,
            billing_input=billing_input,
            extra=generation_metadata,
        )
        metadata.update({
            "prediction_id": str(
                prediction.get("id") or prediction.get("request_id") or ""
            ) or None,
            "status": str(prediction.get("status") or ""),
            "handler": self.handler_name,
            "provider": str(provider or "replicate").strip().lower() or "replicate",
        })
        for key in ("run_id", "phase", "frame_id", "asset_id"):
            if trace.get(key):
                metadata[key] = trace[key]
        # Stamp the billing-relevant request shape so downstream analytics
        # (Admin Console UsageHub, monthly expense reports) can split
        # per-model spend by resolution / megapixels / duration without
        # re-deriving from the prediction blob. User direction (post-facto
        # from 2026-05-02): track 1K vs 2K vs 4K nano-banana cost
        # separately so the per-resolution tier mix shows up in reports.
        if billing_input:
            resolution = billing_input.get("resolution")
            if resolution:
                metadata["resolution"] = str(resolution).upper()
            aspect_ratio = billing_input.get("aspect_ratio")
            if aspect_ratio:
                metadata["aspect_ratio"] = str(aspect_ratio)
            # GPT Image 2's tier. Its rate-card row is seeded at one tier and
            # _replicate_cost_shape deliberately does not scale the others, so
            # recording which tier a call actually asked for is the only way a
            # real per-tier price can be derived from spend later — and the
            # only way a call at an unpriced tier is visible at all.
            quality = billing_input.get("quality")
            if quality:
                metadata["quality"] = str(quality)
            megapixels = billing_input.get("target_megapixels")
            if megapixels is not None:
                try:
                    metadata["target_megapixels"] = float(megapixels)
                except (TypeError, ValueError):
                    pass
            duration = billing_input.get("duration")
            if duration is not None:
                try:
                    metadata["duration_seconds"] = float(duration)
                except (TypeError, ValueError):
                    pass
        metadata["per_call_multiplier"] = per_call_multiplier
        if reference is not None:
            metadata["reference_purchase_id"] = purchase_id(reference.billing_item_id)

        context = get_current_context() if get_current_context is not None else None
        _COST_TRACKER.record_replicate(
            model=model,
            request_kind=request_kind,
            per_call_multiplier=per_call_multiplier,
            metadata=metadata,
            context=context,
            provider=provider,
        )

    # ── Replicate API ──────────────────────────────────────────

    def _replicate_headers(
        self,
        extra_headers: dict[str, str] | None = None,
    ) -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self.replicate_token}",
            "Content-Type": "application/json",
            "Prefer": "wait",  # Synchronous mode
        }
        if extra_headers:
            headers.update(extra_headers)
        return headers

    def _xai_headers(
        self,
        extra_headers: dict[str, str] | None = None,
    ) -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self.xai_key}",
            "Content-Type": "application/json",
        }
        if extra_headers:
            headers.update(extra_headers)
        return headers

    @staticmethod
    def _build_request_headers(
        *,
        run_id: str = "",
        phase: str = "",
        frame_id: str = "",
        asset_id: str = "",
    ) -> dict[str, str]:
        return build_request_headers(
            run_id=run_id,
            phase=phase,
            frame_id=frame_id,
            asset_id=asset_id,
        )

    async def _replicate_predict(
        self,
        model: str,
        pred_input: dict,
        *,
        extra_headers: dict[str, str] | None = None,
    ) -> dict:
        """
        Create a Replicate prediction.

        Uses ``Prefer: wait`` for synchronous responses. A failed create is
        ambiguous: reconcile the exact provider input before any replacement
        POST, including after a worker restart and a new media item lease.

        Wrapped in the `replicate.predictions` circuit breaker
        (CONCURRENCY_ROADMAP D3): 10 failures in 60s opens the circuit
        for 30s, after which one probe is allowed. CircuitBreakerOpenError
        propagates to the caller so the worker can mark the job with
        `error_reason=upstream_circuit_open` and back off instead of
        amplifying the outage.
        """
        headers = self._replicate_headers(extra_headers)
        from pipeline.media.reference_purchase import current_reference_purchase, ReferencePurchase
        reference = current_reference_purchase()
        if reference is not None:
            if get_persistence_client is None:
                raise ProviderOutcomeUncertain("Reference purchase persistence is unavailable")
            purchase = ReferencePurchase(get_persistence_client(), reference)
            return await purchase.predict(self.client, model, pred_input, headers)
        context = get_current_context() if get_current_context is not None else None
        if (str(getattr(context, "run_id", "") or "") == "reference_build"
                or os.getenv("MORPHEUSWIRE_CURRENT_RUN_ID") == "reference_build"):
            raise ProviderOutcomeUncertain("Production References requires its canonical purchase binding")
        billing_item_id = str(getattr(context, "billing_item_id", "") or "").strip()
        since = None
        project_id = ""
        charge_ids: set[str] = set()
        persistence = None
        if billing_item_id:
            if get_persistence_client is None or not self.replicate_token:
                raise ProviderOutcomeUncertain("Provider recovery dependencies are unavailable")
            persistence = get_persistence_client()
            if persistence is None:
                raise ProviderOutcomeUncertain("Media reservation persistence is unavailable")
            since, project_id, charge_ids = await reservation_window(persistence, billing_item_id)

        async def _reconcile(*, hold_if_prior: bool = True) -> dict | None:
            if since is None:
                return None
            try:
                prior = await prior_create_receipts(
                    persistence, project_id=project_id, model=model,
                    pred_input=pred_input, since=since,
                    legacy_asset_id=str((extra_headers or {}).get("X-MorpheusWire-Asset-Id") or ""),
                    charge_ids=charge_ids,
                )
                if not prior:
                    return None
                accepted = [row for row in prior if row.get("api_name") == "predictions.create"]
                if len(accepted) == 1 and accepted[0].get("request_id"):
                    # A single recorded accepted POST has a durable provider
                    # identity. Read it directly even if the provider's list
                    # is stale or down. Legacy 502s or multiple create rows
                    # still require the full history scan below.
                    prediction_id = str(accepted[0]["request_id"])
                    if not prediction_id.isalnum() or len(prediction_id) > 64:
                        raise ProviderOutcomeUncertain("Saved provider identity is invalid")
                    response = await self.client.get(
                        f"{REPLICATE_API_BASE}/predictions/{prediction_id}",
                        headers={"Authorization": "Bearer " + self.replicate_token},
                    )
                    response.raise_for_status()
                    candidate = response.json()
                    if (not isinstance(candidate, dict) or candidate.get("id") != prediction_id
                            or candidate.get("model") != model
                            or input_digest(candidate.get("input")) != input_digest(pred_input)):
                        raise ProviderOutcomeUncertain("Saved provider identity differs from exact input")
                    return choose_existing([candidate])
                rows = await matching_predictions(
                    self.client, token=self.replicate_token, model=model,
                    pred_input=pred_input, since=since,
                )
                seen = {str(row.get("id") or "") for row in rows}
                for receipt in prior:
                    prediction_id = str(receipt.get("request_id") or "")
                    if not prediction_id or prediction_id in seen:
                        continue
                    if not prediction_id.isalnum() or len(prediction_id) > 64:
                        raise ProviderOutcomeUncertain("Saved provider identity is invalid")
                    response = await self.client.get(
                        f"{REPLICATE_API_BASE}/predictions/{prediction_id}",
                        headers={"Authorization": "Bearer " + self.replicate_token},
                    )
                    response.raise_for_status()
                    candidate = response.json()
                    if (not isinstance(candidate, dict) or candidate.get("id") != prediction_id
                            or candidate.get("model") != model
                            or input_digest(candidate.get("input")) != input_digest(pred_input)):
                        raise ProviderOutcomeUncertain("Saved provider identity differs from exact input")
                    rows.append(candidate)
                    seen.add(prediction_id)
                recovered = choose_existing(rows)
                if recovered is None and prior and hold_if_prior:
                    raise ProviderOutcomeUncertain(
                        "Earlier provider create has no established terminal outcome"
                    )
                return recovered
            except ProviderOutcomeUncertain:
                raise
            except Exception as exc:
                raise ProviderOutcomeUncertain(
                    "Provider prediction outcome cannot be read"
                ) from exc

        recovered = await _reconcile()
        if recovered is not None:
            log_event(logger, logging.INFO, "handler_replicate_prediction_reused",
                      model=model, prediction_id=str(recovered.get("id") or ""),
                      input_sha256=input_digest(pred_input), **_trace_fields(extra_headers))
            return recovered
        log_event(
            logger,
            logging.DEBUG,
            "handler_replicate_prediction_create",
            model=model,
            input_keys=sorted(str(key) for key in pred_input.keys()),
            **_trace_fields(extra_headers),
        )

        if billing_item_id:
            try:
                await record_create_intent(
                    persistence, project_id=project_id, billing_item_id=billing_item_id,
                    model=model, pred_input=pred_input,
                    asset_id=str((extra_headers or {}).get("X-MorpheusWire-Asset-Id") or ""),
                )
            except Exception as exc:
                raise ProviderOutcomeUncertain("Provider create intent could not be persisted") from exc

        async def _do_call() -> dict:
            try:
                from observability.api_call_logger import record_api_call_async
            except Exception:  # noqa: bare-except-ok - API-call audit is optional
                resp = await self.client.post(
                    f"{REPLICATE_API_BASE}/models/{model}/predictions",
                    json={"input": pred_input},
                    headers=headers,
                )
                resp.raise_for_status()
                return resp.json()
            async with record_api_call_async(
                provider="replicate",
                api_name="predictions.create",
                method="POST",
                endpoint=f"/v1/models/{model}/predictions",
                request_payload={"input": pred_input},
                metadata={
                    "model": model,
                    "handler": self.handler_name,
                    "billing_item_id": billing_item_id or None,
                    "input_sha256": input_digest(pred_input),
                    "input_keys": sorted(str(key) for key in pred_input.keys()),
                    **_trace_fields(extra_headers),
                },
            ) as api_call:
                resp = await self.client.post(
                    f"{REPLICATE_API_BASE}/models/{model}/predictions",
                    json={"input": pred_input},
                    headers=headers,
                )
                response_payload = _safe_response_json(resp)
                api_call.set_response(
                    response_payload,
                    status_code=resp.status_code,
                    request_id=str(response_payload.get("id") or "")
                    if isinstance(response_payload, dict) else None,
                )
                resp.raise_for_status()
                return resp.json()

        from pipeline.llm import _prompt_trace

        try:
            payload = (
                await _REPLICATE_BREAKER.guard(_do_call)
                if _REPLICATE_BREAKER is not None
                else await _do_call()
            )
            await _maybe_modulate_replicate_breaker()
            log_event(
                logger,
                logging.INFO,
                "handler_replicate_prediction_created",
                model=model,
                prediction_id=str(payload.get("id") or ""),
                status=str(payload.get("status") or ""),
                **_trace_fields(extra_headers),
            )
            _prompt_trace.record_replicate_call(
                model=model,
                pred_input=pred_input,
                response=payload,
                extra_headers=extra_headers,
            )
            return payload
        except Exception as exc:
            await _maybe_modulate_replicate_breaker()
            response = exc.response if isinstance(exc, httpx.HTTPStatusError) else None
            log_exception(
                logger,
                "handler_replicate_prediction_create_failed",
                exc,
                model=model,
                input_keys=sorted(str(key) for key in pred_input.keys()),
                status_code=response.status_code if response is not None else None,
                response_bytes=len(response.content) if response is not None else 0,
                response_sha256=hashlib.sha256(response.content).hexdigest()
                if response is not None and response.content
                else None,
                **_trace_fields(extra_headers),
            )
            _prompt_trace.record_replicate_call(
                model=model,
                pred_input=pred_input,
                response=None,
                extra_headers=extra_headers,
                error=f"{type(exc).__name__}: {exc}",
            )
            ambiguous_http = (
                isinstance(exc, httpx.HTTPStatusError)
                and (exc.response.status_code >= 500
                     or exc.response.status_code in {408, 425, 429})
            )
            if ambiguous_http or isinstance(exc, httpx.TransportError):
                # A gateway error or broken connection can arrive after the
                # provider accepted and billed the prediction. Its list API
                # is a positive recovery proof; absence is not proof of no
                # submission. Never let tenacity or the model chain re-POST.
                for delay in (0, 2, 4):
                    if delay:
                        await asyncio.sleep(delay)
                    recovered = await _reconcile(hold_if_prior=False)
                    if recovered is not None:
                        return recovered
                raise ProviderOutcomeUncertain(
                    "Provider create outcome is unknown; replacement refused"
                ) from exc
            raise

    async def _cancel_prediction(
        self,
        prediction_id: str,
        *,
        extra_headers: dict[str, str] | None = None,
        reason: str = "",
    ) -> None:
        """Best-effort cancel of an in-flight Replicate prediction.

        Called when a poll loop abandons a prediction (timeout / persistent
        poll failures). Without the cancel, upstream retries create brand-new
        predictions while the abandoned one keeps running — and keeps billing
        (video is billed per second). Cancel failures are swallowed with a
        log: the cancel is damage control, never a new failure mode.
        """
        if not prediction_id:
            return
        url = f"{REPLICATE_API_BASE}/predictions/{prediction_id}/cancel"
        headers = self._replicate_headers(extra_headers)
        try:
            resp = await self.client.post(url, headers=headers)
            resp.raise_for_status()
            logger.info(
                "Cancelled abandoned prediction %s (reason=%s)",
                prediction_id,
                reason or "unspecified",
            )
        except Exception:  # noqa: BLE001 - cancel is strictly best-effort
            logger.warning(
                "Failed to cancel abandoned prediction %s (reason=%s)",
                prediction_id,
                reason or "unspecified",
                exc_info=True,
            )

    async def _poll_prediction(
        self,
        prediction_id: str,
        *,
        extra_headers: dict[str, str] | None = None,
    ) -> dict:
        """Poll a Replicate prediction until it reaches a terminal state.

        Transient poll-GET errors are retried (up to
        ``POLL_TRANSIENT_ERROR_RETRIES`` consecutive failures) instead of
        raising on the first one. When the prediction is abandoned — poll
        timeout or persistent poll failures — a best-effort cancel is issued
        so retries upstream don't double-bill against a still-running
        prediction.
        """
        url = f"{REPLICATE_API_BASE}/predictions/{prediction_id}"
        headers = self._replicate_headers(extra_headers)
        interval = POLL_INITIAL_INTERVAL_S
        consecutive_failures = 0
        deadline = (
            time.monotonic() + self.poll_max_wall_s
            if self.poll_max_wall_s is not None
            else None
        )

        async def _confirm_abandonment(reason: str) -> dict:
            await self._cancel_prediction(
                prediction_id, extra_headers=extra_headers, reason=reason,
            )
            try:
                response = await self.client.get(url, headers=headers)
                response.raise_for_status()
                current = response.json()
                if not isinstance(current, dict) or current.get("id") != prediction_id:
                    raise ProviderOutcomeUncertain("Timed-out provider identity cannot be confirmed")
                status = current.get("status")
                log_event(logger, logging.INFO, "handler_replicate_prediction_cancel_confirmed",
                          prediction_id=prediction_id, status=str(status or ""),
                          reason=reason, **_trace_fields(extra_headers))
                if status in {"succeeded", "failed", "canceled"}:
                    return current
            except ProviderOutcomeUncertain:
                raise
            except Exception as exc:
                raise ProviderOutcomeUncertain(
                    "Timed-out provider outcome cannot be confirmed"
                ) from exc
            raise ProviderOutcomeUncertain("Timed-out provider prediction is still active")

        for attempt in range(1, POLL_MAX_ATTEMPTS + 1):
            if deadline is not None:
                # Sleep only up to the remaining budget so the deadline can't
                # be overshot by a full backoff interval; the next iteration's
                # check then trips before another GET is issued.
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    log_event(
                        logger,
                        logging.WARNING,
                        "handler_replicate_prediction_poll_wall_timeout",
                        prediction_id=prediction_id,
                        attempt=attempt,
                        wall_seconds=self.poll_max_wall_s,
                        **_trace_fields(extra_headers),
                    )
                    return await _confirm_abandonment("poll_wall_timeout")
                await asyncio.sleep(min(interval, remaining))
            else:
                await asyncio.sleep(interval)
            interval = min(interval * POLL_BACKOFF_FACTOR, POLL_MAX_INTERVAL_S)
            try:
                try:
                    from observability.api_call_logger import record_api_call_async
                except Exception:  # noqa: bare-except-ok - API-call audit is optional
                    resp = await self.client.get(url, headers=headers)
                    resp.raise_for_status()
                    data = resp.json()
                else:
                    async with record_api_call_async(
                        provider="replicate",
                        api_name="predictions.poll",
                        method="GET",
                        endpoint=f"/v1/predictions/{prediction_id}",
                        request_payload={"prediction_id": prediction_id, "attempt": attempt},
                        metadata={
                            "handler": self.handler_name,
                            "prediction_id": prediction_id,
                            "attempt": attempt,
                            **_trace_fields(extra_headers),
                        },
                    ) as api_call:
                        resp = await self.client.get(url, headers=headers)
                        api_call.set_response(
                            _safe_response_json(resp),
                            status_code=resp.status_code,
                        )
                        resp.raise_for_status()
                        data = resp.json()
            except Exception as exc:
                consecutive_failures += 1
                response = exc.response if isinstance(exc, httpx.HTTPStatusError) else None
                log_exception(
                    logger,
                    "handler_replicate_prediction_poll_failed",
                    exc,
                    prediction_id=prediction_id,
                    attempt=attempt,
                    consecutive_failures=consecutive_failures,
                    max_consecutive_failures=POLL_TRANSIENT_ERROR_RETRIES,
                    status_code=response.status_code if response is not None else None,
                    response_bytes=len(response.content) if response is not None else 0,
                    response_sha256=hashlib.sha256(response.content).hexdigest()
                    if response is not None and response.content
                    else None,
                    **_trace_fields(extra_headers),
                )
                if consecutive_failures <= POLL_TRANSIENT_ERROR_RETRIES:
                    # Transient poll error — the prediction is still running
                    # upstream; keep polling. (The sleep at the top of the
                    # loop provides the backoff.)
                    continue
                # Persistent poll failure: abandon, but cancel the in-flight
                # prediction first so an upstream retry doesn't double-bill.
                return await _confirm_abandonment("poll_error")
            consecutive_failures = 0
            log_event(
                logger,
                logging.INFO,
                "handler_replicate_prediction_status",
                prediction_id=prediction_id,
                status=str(data.get("status") or ""),
                attempt=attempt,
                **_trace_fields(extra_headers),
            )
            if data.get("status") in ("succeeded", "failed", "canceled"):
                return data
        # Timed out — cancel the still-running prediction (best-effort) so
        # the retry path doesn't stack a duplicate billable prediction on
        # top of this one.
        return await _confirm_abandonment("poll_timeout")

    async def _resolve_prediction(
        self,
        prediction: dict,
        *,
        extra_headers: dict[str, str] | None = None,
    ) -> dict:
        """Ensure a prediction reaches terminal state (poll if processing)."""
        from pipeline.media.reference_purchase import current_reference_purchase, ReferencePurchase
        reference = current_reference_purchase()
        if reference is not None:
            purchase = ReferencePurchase(get_persistence_client(), reference)
            return await purchase.resolve(self.client, self._replicate_headers(extra_headers),
                polls=POLL_MAX_ATTEMPTS, interval=POLL_INITIAL_INTERVAL_S)
        status = prediction.get("status", "")
        if status in ("succeeded", "failed", "canceled", "timeout"):
            return prediction
        pred_id = prediction.get("id")
        if pred_id:
            return await self._poll_prediction(pred_id, extra_headers=extra_headers)
        return prediction

    async def _replicate_predict_with_safety_retries(
        self,
        model: str,
        adapted_input: dict,
        *,
        extra_headers: dict[str, str] | None = None,
    ) -> dict:
        """Create and resolve a prediction, classifying safety-filter failures.

        Safety-filter hits are deterministic for an unchanged (model, input)
        pair — re-POSTing the identical payload just re-bills the same flag
        (up to 3x billing for a prompt that can never pass). So this makes
        exactly one attempt per model and returns a failed prediction
        carrying the SAFETY_FILTER ``error_detail``; the chain in
        ``_run_model_chain`` still falls through to the next model, which may
        classify the same input differently.
        """
        prediction = await self._replicate_predict(
            model,
            adapted_input,
            extra_headers=extra_headers,
        )
        prediction = await self._resolve_prediction(
            prediction,
            extra_headers=extra_headers,
        )
        detail: dict[str, Any] | None = None
        if prediction_has_safety_flag(prediction):
            detail = safety_flag_error(prediction)
        elif prediction.get("status") != "succeeded":
            classified = classify_replicate_error(
                str(prediction.get("error") or ""),
                str(prediction.get("logs") or ""),
            )
            if classified.get("failure_type") == "SAFETY_FILTER":
                detail = dict(classified)
                detail.setdefault("error", str(prediction.get("error") or "Generated image was safety-filtered"))
                detail.setdefault("prediction_id", str(prediction.get("id") or ""))
                detail.setdefault("model", str(prediction.get("model") or model))

        if detail is None:
            return prediction

        flagged = dict(prediction)
        flagged["status"] = "failed"
        flagged["error"] = detail.get("error") or "Generated image was flagged by the upstream safety filter"
        flagged["error_detail"] = detail
        log_event(
            logger,
            logging.WARNING,
            "handler_replicate_prediction_safety_retry",
            model=model,
            prediction_id=str(prediction.get("id") or ""),
            attempt=1,
            max_attempts=1,
            retried=False,
            **_trace_fields(extra_headers),
        )
        return flagged

    # ── File Utilities ─────────────────────────────────────────

    async def upload_to_replicate(self, file_path: Path) -> str:
        """Convert a local file to a base64 data URI for Replicate inputs."""
        mime = mimetypes.guess_type(str(file_path))[0] or "application/octet-stream"
        b64 = base64.b64encode(file_path.read_bytes()).decode()
        return f"data:{mime};base64,{b64}"

    async def upload_many(self, paths: list[Path]) -> list[str]:
        """Upload multiple local files to data URIs concurrently."""
        existing = [p for p in paths if p.exists()]
        if not existing:
            return []
        return list(await asyncio.gather(*(self.upload_to_replicate(p) for p in existing)))

    async def download_output(self, url: str, output_path: Path) -> Path:
        """Download one completed provider artifact without regenerating it.

        Provider output URLs are signed and occasionally stall while the CDN
        warms.  Retrying this GET is safe and materially different from
        retrying the generation request, which may create and bill a duplicate
        asset.
        """
        for attempt in range(1, DOWNLOAD_MAX_ATTEMPTS + 1):
            try:
                resp = await self.client.get(url, follow_redirects=True)
                if (
                    resp.status_code in DOWNLOAD_RETRYABLE_STATUSES
                    and attempt < DOWNLOAD_MAX_ATTEMPTS
                ):
                    resp.raise_for_status()
                resp.raise_for_status()
                path_write_bytes_atomic(output_path, resp.content)
                return output_path
            except httpx.HTTPStatusError as exc:
                retryable = exc.response.status_code in DOWNLOAD_RETRYABLE_STATUSES
                if not retryable or attempt >= DOWNLOAD_MAX_ATTEMPTS:
                    raise
            except httpx.TransportError:
                if attempt >= DOWNLOAD_MAX_ATTEMPTS:
                    raise

            delay = DOWNLOAD_RETRY_BASE_S * (2 ** (attempt - 1))
            logger.warning(
                "provider_artifact_download_retry attempt=%s max_attempts=%s "
                "delay_s=%.1f",
                attempt,
                DOWNLOAD_MAX_ATTEMPTS,
                delay,
            )
            await asyncio.sleep(delay)

        raise RuntimeError("provider artifact download exhausted retry budget")

    # ── Fallback Chain Execution ───────────────────────────────

    async def _run_model_chain(
        self,
        handler_name: str,
        base_input: dict,
        *,
        extra_headers: dict[str, str] | None = None,
        generation_metadata: dict[str, Any] | None = None,
    ) -> tuple[dict, str]:
        """
        Execute a model chain: try primary, then each fallback.

        Returns ``(prediction_data, model_used)``.

        Only a terminal prediction can advance to another model. A failed
        create is reconciled by ``_replicate_predict`` and never falls through
        to another billable POST while its outcome is unknown.
        """
        route: ModelRoute = MODEL_ROUTES[handler_name]
        chain = [route.primary] + route.fallback
        from pipeline.media.reference_purchase import current_reference_purchase
        if current_reference_purchase() is not None:
            if route.upscale:
                raise ProviderOutcomeUncertain("Reference plan requires an unsupported paid upscale slot")
            chain = [route.primary]

        last_error: dict | None = None
        last_model = chain[0]

        for model in chain:
            last_model = model
            adapted = adapt_input_for_model(model, base_input.copy())

            try:
                prediction = await self._replicate_predict_with_safety_retries(
                    model,
                    adapted,
                    extra_headers=extra_headers,
                )

                status = prediction.get("status", "")
                if status == "succeeded":
                    multiplier, kind = _replicate_cost_shape(model, adapted)
                    self._track_replicate_cost(
                        model=model,
                        prediction=prediction,
                        extra_headers=extra_headers,
                        per_call_multiplier=multiplier,
                        request_kind=kind,
                        billing_input=adapted,
                        generation_metadata=generation_metadata,
                    )
                    return prediction, model

                # Failed — classify and decide whether to continue the chain
                if current_reference_purchase() is not None:
                    return prediction, model
                error_msg = prediction.get("error", "") or ""
                logs = prediction.get("logs", "") or ""
                detail = prediction.get("error_detail")
                if not isinstance(detail, dict):
                    detail = classify_replicate_error(error_msg, logs)

                if detail["failure_type"] == "UPSTREAM_TRANSIENT":
                    logger.warning(
                        "Model %s transient failure, trying next in chain",
                        model,
                    )
                    last_error = prediction
                    continue

                # Keep walking the configured Banana-family chain on any
                # terminal model failure. xAI rescue should only happen after
                # nano-banana-2 and nano-banana-pro have both had a chance.
                logger.warning(
                    "Model %s failed with %s, trying next in chain",
                    model,
                    detail["failure_type"],
                )
                last_error = prediction
                continue

            except RetryError:
                log_event(
                    logger,
                    logging.WARNING,
                    "handler_model_retries_exhausted",
                    message=f"Model {model} exhausted all retries, trying next in chain",
                    model=model,
                    **_trace_fields(extra_headers),
                )
                last_error = {
                    "status": "failed",
                    "error": f"Retries exhausted for {model}",
                }
                continue

            except httpx.HTTPStatusError as exc:
                if exc.response.status_code in (429, 500, 502, 503):
                    log_exception(
                        logger,
                        "handler_model_http_retry_exhausted",
                        exc,
                        level=logging.WARNING,
                        message=f"Model {model} HTTP {exc.response.status_code} after retries, trying next",
                        model=model,
                        status_code=exc.response.status_code,
                        response_bytes=len(exc.response.content),
                        response_sha256=hashlib.sha256(exc.response.content).hexdigest()
                        if exc.response.content
                        else None,
                        **_trace_fields(extra_headers),
                    )
                    last_error = {"status": "failed", "error": str(exc)}
                    continue
                raise

        return last_error or {"status": "failed", "error": "Chain exhausted"}, last_model

    # ── Capacity Rescue ────────────────────────────────────────

    # Next-lower resolution tier per current tier. Tiers without a lower
    # tier (1K, the current frame default) still get the rescue retry —
    # just without a downshift.
    _CAPACITY_RESCUE_DOWNSHIFTS: dict[str, str] = {"4K": "2K", "2K": "1K"}

    async def _try_capacity_rescue(
        self,
        pred_input: dict,
        *,
        extra_headers: dict[str, str] | None = None,
        generation_metadata: dict[str, Any] | None = None,
    ) -> tuple[dict, str, str] | None:
        """
        Retry on nano-banana-pro with ``allow_fallback_model`` after a
        transient capacity failure, downshifting one resolution tier when a
        lower tier exists (4K -> 2K -> 1K).

        The old guard (``resolution != "4K" -> None``) made this dead code
        once frames moved to 1K; the rescue now runs at any resolution and
        only the downshift step is tier-dependent. Returns
        ``(prediction, model, resolution_used)`` on success or ``None`` if
        the rescue also fails — ``resolution_used`` lets callers report
        whether the result was actually downshifted.
        """
        from pipeline.media.reference_purchase import current_reference_purchase
        if current_reference_purchase() is not None:
            raise ProviderOutcomeUncertain("Reference replacement model purchase is not authorized")
        requested_resolution = str(pred_input.get("resolution") or "").upper()
        rescue_resolution = self._CAPACITY_RESCUE_DOWNSHIFTS.get(
            requested_resolution, requested_resolution
        )

        rescue_input = dict(pred_input)
        if rescue_resolution:
            rescue_input["resolution"] = rescue_resolution
        rescue_input["allow_fallback_model"] = True
        rescue_input.setdefault("safety_filter_level", "block_only_high")

        model = "google/nano-banana-pro"
        adapted = adapt_input_for_model(model, rescue_input)

        try:
            prediction = await self._replicate_predict_with_safety_retries(
                model,
                adapted,
                extra_headers=extra_headers,
            )
            if prediction.get("status") == "succeeded":
                multiplier, kind = _replicate_cost_shape(model, adapted)
                self._track_replicate_cost(
                    model=model,
                    prediction=prediction,
                    extra_headers=extra_headers,
                    per_call_multiplier=multiplier,
                    request_kind=kind,
                    billing_input=adapted,
                    generation_metadata=generation_metadata,
                )
                return prediction, model, rescue_resolution or requested_resolution
        except Exception:
            logger.exception("Capacity rescue also failed for nano-banana-pro")

        return None

    async def _try_xai_image_rescue(
        self,
        pred_input: dict,
        *,
        reference_paths: list[Path],
        output_path: Path,
        error_detail: dict[str, Any],
        sensitive_context: bool = False,
        extra_headers: dict[str, str] | None = None,
    ) -> tuple[dict, str] | None:
        """Last-resort direct xAI image rescue after Banana-family failures."""
        from pipeline.media.reference_purchase import current_reference_purchase
        if current_reference_purchase() is not None:
            raise ProviderOutcomeUncertain("Reference replacement provider purchase is not authorized")
        if error_detail.get("failure_type") not in {
            "UPSTREAM_TRANSIENT",
            "SAFETY_FILTER",
            "MODEL_ERROR",
            "TIMEOUT",
        } and not sensitive_context:
            return None

        try:
            from .models import XAIImageInput
            from .xai_image import XAIImageHandler

            handler = XAIImageHandler(
                replicate_token=self.replicate_token,
                xai_key=self.xai_key,
                http_client=self.client,
            )
            trace = _trace_fields(extra_headers)
            result = await handler.generate(
                XAIImageInput(
                    prompt=str(pred_input.get("prompt") or ""),
                    output_path=output_path,
                    reference_images=[path for path in reference_paths if path.exists()],
                    aspect_ratio=str(pred_input.get("aspect_ratio") or "16:9"),
                    resolution=str(pred_input.get("resolution") or "1K"),
                    run_id=str(trace.get("run_id") or ""),
                    phase=str(trace.get("phase") or ""),
                    frame_id=str(trace.get("frame_id") or ""),
                    asset_id=str(trace.get("asset_id") or ""),
                    sensitive_context=sensitive_context,
                    rescue_reason=str(error_detail.get("failure_type") or "banana_chain_exhausted"),
                )
            )
            if result.success and result.image_path:
                return (
                    {
                        "status": "succeeded",
                        "local_output_path": str(result.image_path),
                        "id": result.response_id or "",
                    },
                    result.model_used,
                )
        except Exception:
            logger.warning("Grok Imagine image rescue failed", exc_info=True)

        return None

    # ── Output Extraction ──────────────────────────────────────

    @staticmethod
    def extract_output_url(prediction: dict) -> str | None:
        """
        Extract the usable output URL from a Replicate prediction.

        Replicate returns output as either a bare string URL or a list
        of URLs (common for image models). This normalises both.
        """
        output = prediction.get("output")
        if isinstance(output, str):
            return output
        if isinstance(output, list) and output:
            first = output[0]
            return first if isinstance(first, str) else None
        return None

    # ── Batch Execution ───────────────────────────────────────

    async def generate_batch(
        self,
        inputs: list,
        max_concurrent: int = 10,
    ) -> "BatchResult":
        """
        Run up to *max_concurrent* ``generate()`` calls concurrently.

        Individual failures are captured as error outputs — one failure
        does **not** cancel the batch.  Results are returned in the same
        positional order as *inputs*.

        Returns a :class:`BatchResult` with per-item results and summary
        counters.
        """
        from .models import BatchResult

        from pipeline.media.reference_purchase import current_reference_purchase, current_reference_batch
        reference_batch = current_reference_batch()
        if reference_batch is not None and len(reference_batch) != len(inputs):
            raise ProviderOutcomeUncertain("Reference batch billing identities do not match its children")
        if current_reference_purchase() is not None and len(inputs) > 1:
            raise ProviderOutcomeUncertain("A reference batch requires a separate real lease per child")

        semaphore = asyncio.Semaphore(max_concurrent)

        async def _guarded(index: int, inp: Any) -> Any:
            async with semaphore:
                try:
                    if reference_batch is None:
                        return await self.generate(inp)
                    with reference_batch[index].usage_context():
                        return await self.generate(inp)
                except Exception as exc:  # noqa: bare-except-ok
                    return self._make_error_output(inp, exc)

        results = list(await asyncio.gather(*[_guarded(index, item) for index, item in enumerate(inputs)]))
        succeeded = sum(1 for r in results if getattr(r, "success", False))
        return BatchResult(
            results=results,
            total=len(results),
            succeeded=succeeded,
            failed=len(results) - succeeded,
        )

    def _make_error_output(self, inp: Any, exc: Exception) -> Any:
        """
        Create a minimal failed output when ``generate()`` raises unexpectedly.

        Handlers **should** override this to return their typed output with
        the relevant ID field populated.
        """
        from .models import HandlerOutput

        return HandlerOutput(
            success=False,
            error=f"{type(exc).__name__}: {exc}",
        )
