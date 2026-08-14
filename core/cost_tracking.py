"""Centralized cost-recording entrypoint.

The cost-tracking service boundary is documented in docs/Architecture/README.md.

Before this module, two call sites duplicated ~100 lines of attribution
extraction + fire-and-forget scheduling boilerplate:

  pipeline/handlers/base.py:_track_replicate_cost  (Replicate image/video)
  pipeline/llm/xai_client.py:_track_xai_usage      (xAI Grok chat/JSON)

Both did the same thing: read project/team/user from the
:class:`core.usage_tracking.UsageContext` ContextVar, fall back to the
``MORPHEUSWIRE_CURRENT_*`` env vars (planted by the worker into spawned
subprocesses where ContextVars don't cross process boundaries), then
schedule a tracker coroutine without awaiting it.

``CostTracker`` owns those concerns. The original ``_track_*`` helpers
become thin wrappers that compose provider-specific metadata and delegate
to one of the ``record_*`` methods below.

Whisper transcription (checklist 5.17) records per-call costs via
``record_replicate`` (with ``provider="openai"`` for whisper-1) — see
pipeline/phase6_video_transcription.py.
"""

from __future__ import annotations

import asyncio
import logging
import os
from typing import Any

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Subprocess attribution fallback
# ---------------------------------------------------------------------------
#
# The pipeline worker spawns pipeline/orchestrator.py as a child process for
# each job. Python ContextVars do NOT cross process boundaries, so the
# UsageContext set in the parent is invisible to the child. The worker plants
# ``MORPHEUSWIRE_CURRENT_*`` env vars onto the subprocess env precisely so the
# child can reconstruct attribution when it calls Replicate/xAI/etc.


def _env_attribution_project_id() -> str | None:
    return os.environ.get("MORPHEUSWIRE_CURRENT_PROJECT_ID") or None


def _env_attribution_user_id() -> str | None:
    return (
        os.environ.get("MORPHEUSWIRE_CURRENT_USER_ID")
        or os.environ.get("MORPHEUSWIRE_OWNER_USER_ID")
        or None
    )


def _env_attribution_team_id() -> str | None:
    return os.environ.get("MORPHEUSWIRE_CURRENT_TEAM_ID") or None


def resolve_attribution(
    context: Any = None,
) -> tuple[str | None, str | None, str | None, str | None]:
    """Return ``(project_id, team_id, user_id, tier)`` from context + env.

    Precedence: ContextVar value wins; only-null falls back to env. Used by
    every cost-recording site so attribution is consistent across providers.
    """
    project_id = getattr(context, "project_id", None) if context else None
    team_id = getattr(context, "team_id", None) if context else None
    user_id = getattr(context, "user_id", None) if context else None
    tier = getattr(context, "tier", None) if context else None
    if not project_id:
        project_id = _env_attribution_project_id()
    if not user_id:
        user_id = _env_attribution_user_id()
    if not team_id:
        team_id = _env_attribution_team_id()
    return project_id, team_id, user_id, tier


# ---------------------------------------------------------------------------
# Fire-and-forget scheduling
# ---------------------------------------------------------------------------


def _schedule_fire_and_forget(coro: Any) -> None:
    """Push *coro* onto a running event loop, or the tracker's own loop.

    Cost-tracking is best-effort: never raise back to the call site, never
    let a tracking failure cancel a generation. Errors are logged at DEBUG so
    they don't pollute production logs but stay accessible during local-dev
    troubleshooting.
    """
    try:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None
        if loop is not None:
            loop.create_task(coro)
            return
        # Sync call site — push onto the tracker's own loop if available.
        from core.usage_tracking import _submit_coroutine  # noqa: WPS433
        _submit_coroutine(coro)
    except Exception as exc:  # noqa: BLE001
        logger.debug("cost_tracking_schedule_failed: %s", exc)


# ---------------------------------------------------------------------------
# CostTracker class
# ---------------------------------------------------------------------------


class CostTracker:
    """Provider-agnostic cost-recording entrypoint.

    Owns the *cross-cutting* concerns shared by every cost-recording site:
    tracker singleton lookup, attribution resolution, fire-and-forget
    scheduling, transient-failure swallowing.

    Provider-specific concerns (metadata shape, prediction inspection, token
    extraction) stay at the call site — the wrapper passes them in via the
    ``metadata=`` argument.

    Singleton via :func:`get_cost_tracker`. Direct instantiation is fine in
    tests with an explicit ``tracker_factory`` override.
    """

    def __init__(self, tracker_factory: Any = None) -> None:
        self._tracker_factory = tracker_factory

    def _tracker(self) -> Any:
        if self._tracker_factory is not None:
            return self._tracker_factory()
        try:
            from core.usage_tracking import get_usage_tracker
        except Exception:  # noqa: BLE001
            return None
        if get_usage_tracker is None:
            return None
        return get_usage_tracker()

    def record_replicate(
        self,
        *,
        model: str,
        request_kind: str = "image",
        per_call_multiplier: float = 1.0,
        metadata: dict[str, Any] | None = None,
        context: Any = None,
        provider: str = "replicate",
    ) -> None:
        """Record a successful flat-rate per-call charge (Replicate default).

        Delegates to :meth:`UsageTracker.record_flat_rate_call` (these
        providers bill per call, not per token). Cost is computed inside the
        tracker from per-model pricing tables; the caller only passes the
        multiplier (which scales for things like batch size) and metadata
        (which carries resolution, aspect ratio, duration, prediction ID).
        ``provider`` must match the FALLBACK_PRICING / model_pricing key
        (e.g. ``openai`` for whisper-1 transcription).
        """
        tracker = self._tracker()
        if tracker is None:
            return
        project_id, team_id, user_id, _tier = resolve_attribution(context)
        try:
            coro = tracker.record_flat_rate_call(
                provider=str(provider or "replicate").strip().lower() or "replicate",
                model=model,
                project_id=project_id,
                team_id=team_id,
                user_id=user_id,
                request_kind=request_kind,
                per_call_multiplier=per_call_multiplier,
                metadata=metadata or None,
            )
        except Exception as exc:  # noqa: BLE001
            logger.debug("record_replicate_failed: %s", exc)
            return
        _schedule_fire_and_forget(coro)

    def record_xai(
        self,
        *,
        response: Any,
        model: str,
        request_kind: str,
        cache_key: str = "",
        metadata: dict[str, Any] | None = None,
        context: Any = None,
        provider: str = "xai",
    ) -> None:
        """Record chat/token usage for a completed LLM response.

        Used for both xAI Grok and OpenAI-compatible providers (DeepSeek).
        The client passes the raw response object in; we read usage off it via
        :func:`core.usage_tracking.extract_usage_from_response`.
        ``provider`` must match the FALLBACK_PRICING / model_pricing key
        (``xai`` or ``deepseek``) so Admin Console cost rollups are non-zero.
        """
        tracker = self._tracker()
        if tracker is None:
            return
        try:
            from core.usage_tracking import extract_usage_from_response
        except Exception:  # noqa: BLE001
            return
        if extract_usage_from_response is None:
            return
        usage = extract_usage_from_response(response)
        project_id, team_id, user_id, tier = resolve_attribution(context)
        metadata_out = dict(metadata or {})
        provider_reported_cost_usd = metadata_out.get("provider_reported_cost_usd")
        provider_cost_ticks = metadata_out.get("provider_cost_ticks")
        if provider_key := str(provider or "xai").strip().lower():
            usage_container = (
                response.get("usage")
                if isinstance(response, dict)
                else getattr(response, "usage", None)
            )
            raw_ticks = (
                usage_container.get("cost_in_usd_ticks")
                if isinstance(usage_container, dict)
                else getattr(usage_container, "cost_in_usd_ticks", None)
            )
            if provider_cost_ticks is None and raw_ticks is not None:
                try:
                    provider_cost_ticks = max(0, int(raw_ticks))
                    provider_reported_cost_usd = (
                        provider_cost_ticks / 10_000_000_000.0
                    )
                except (TypeError, ValueError):
                    provider_cost_ticks = None
        if not any(usage.values()) and provider_reported_cost_usd is None:
            return
        if tier:
            metadata_out.setdefault("tier", tier)
        provider_key = str(provider or "xai").strip().lower() or "xai"
        # Normalize profile labels ("DeepSeek", "xAI") to pricing keys.
        if provider_key in {"x-ai", "x_ai", "grok"}:
            provider_key = "xai"
        try:
            coro = tracker.record_token_usage(
                provider=provider_key,
                model=model,
                request_kind=request_kind,
                project_id=project_id,
                team_id=team_id,
                user_id=user_id,
                request_id=getattr(response, "id", None),
                prompt_cache_key=cache_key or None,
                tier=tier,
                metadata=metadata_out or None,
                provider_reported_cost_usd=provider_reported_cost_usd,
                provider_cost_ticks=provider_cost_ticks,
                **usage,
            )
        except Exception as exc:  # noqa: BLE001
            logger.debug("record_xai_failed: %s", exc)
            return
        _schedule_fire_and_forget(coro)


_DEFAULT_TRACKER: CostTracker | None = None


def get_cost_tracker() -> CostTracker:
    """Return the process-wide :class:`CostTracker` singleton.

    Lazily constructed on first call. Tests can override via
    :func:`set_cost_tracker_for_testing`.
    """
    global _DEFAULT_TRACKER
    if _DEFAULT_TRACKER is None:
        _DEFAULT_TRACKER = CostTracker()
    return _DEFAULT_TRACKER


def set_cost_tracker_for_testing(tracker: CostTracker | None) -> None:
    """Replace the singleton (tests only). Pass ``None`` to reset."""
    global _DEFAULT_TRACKER
    _DEFAULT_TRACKER = tracker
