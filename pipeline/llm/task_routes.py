"""Per-task model routing for Phase 2 specialist REP (Grok 4.3 schema agents).

Smallest-effort revival of the May-era specialist population:

* **Writers / specialists** — narrow json_schema agents (cast/prop bundles,
  slim frame shells, stager, prose).
* **Optional judge** — adjudicator seat for high-confidence sensitivity conflicts.

Defaults pin to Grok 4.3-class ids via env; fall back to ``MORPHEUSWIRE_GROK_MODEL``
/ ``grok-latest`` when unset so local stacks still boot.

Enable routing with ``MORPHEUSWIRE_TASK_ROUTING=1`` (default **on**). Per-call
models are honored when routing is on (see ``xai_client._resolve_call_model``).

**Provider policy (from graph-edit pin pattern, 588559f4 / fcb08f08):** Phase 2
specialist seats always use **xAI**, even when global
``MORPHEUSWIRE_LLM_PROVIDER=deepseek`` (or ``.env.local`` overrides). DeepSeek
rejects Grok model ids and does not support strict ``json_schema``.
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING, Mapping

if TYPE_CHECKING:
    from pipeline.llm.xai_client import XAIClient


def task_routing_enabled() -> bool:
    raw = (os.getenv("MORPHEUSWIRE_TASK_ROUTING") or "1").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def _normalize_grok_model_id(model: str) -> str:
    """Map common mis-typed Grok ids to live xAI catalog names."""
    m = (model or "").strip()
    aliases = {
        "grok-4-3": "grok-4.3",
        "grok-4-5": "grok-4.5",
        "grok4.3": "grok-4.3",
        "grok4.5": "grok-4.5",
    }
    return aliases.get(m.lower(), m)


def _env_model(*names: str, default: str = "") -> str:
    for name in names:
        value = (os.getenv(name) or "").strip()
        if value:
            return _normalize_grok_model_id(value)
    return _normalize_grok_model_id(default)


def default_surface_model() -> str:
    """Pipeline single-surface fallback: the pinned DEFAULT_TEXT_MODEL.

    Not "grok-latest": xAI floats that alias to its newest model, so the
    model actually answering (and its price) changed under the rate card
    without any commit here (2026-09-04 Production Audit, M-1).
    """
    from core.financials import DEFAULT_TEXT_MODEL

    return _env_model("MORPHEUSWIRE_GROK_MODEL", default=DEFAULT_TEXT_MODEL)


def specialist_model() -> str:
    """Grok 4.3-class model for narrow schema specialists.

    API model id is ``grok-4.3`` (dot) — verified via GET /v1/models. The
    hyphenated ``grok-4-3`` is rejected with 400 Model not found.
    """
    return _env_model(
        "MORPHEUSWIRE_GROK_SPECIALIST_MODEL",
        "MORPHEUSWIRE_GROK_43_MODEL",
        default="grok-4.3",
    )


def shell_model() -> str:
    """Frame-contract shell (still schema, smaller than fat FCW)."""
    return _env_model(
        "MORPHEUSWIRE_GROK_SHELL_MODEL",
        "MORPHEUSWIRE_GROK_SPECIALIST_MODEL",
        "MORPHEUSWIRE_GROK_43_MODEL",
        default=specialist_model(),
    )


def judge_model() -> str:
    """Optional adjudicator / φ seat."""
    return _env_model(
        "MORPHEUSWIRE_GROK_JUDGE_MODEL",
        "MORPHEUSWIRE_REP_JUDGE_MODEL",
        default=specialist_model(),
    )


def looks_like_grok_model(model: str) -> bool:
    """True when the model id must be served by the xAI surface."""
    m = (model or "").strip().lower()
    if not m:
        return False
    return m.startswith("grok")


def specialist_provider() -> str:
    """Provider pin for Phase 2 schema agents — always xAI (overrideable)."""
    return (os.getenv("MORPHEUSWIRE_PHASE2_PROVIDER") or "xai").strip().lower() or "xai"


# task_hint → model resolver key
_TASK_HINT_ALIASES: Mapping[str, str] = {
    # Phase 2 specialists
    "phase2.cast_bundle": "specialist",
    "phase2.prop_bundle": "specialist",
    "phase2.frame_shell": "shell",
    "phase2.frame_contract": "shell",
    "phase2.stager": "specialist",
    "phase2.prose": "specialist",
    "phase2.spatial": "specialist",
    "phase2.set_design": "specialist",
    "phase2.adjudicator": "judge",
    "coord.adjudicator": "judge",
    # Legacy short hints
    "frame.cast_bundle": "specialist",
    "frame.prop_bundle": "specialist",
    "frame.contract": "shell",
}


def model_for_task(task_hint: str = "", *, default: str | None = None) -> str:
    """Resolve model id for a task_hint when routing is enabled."""
    fallback = default or default_surface_model()
    if not task_routing_enabled():
        return fallback
    hint = (task_hint or "").strip().lower()
    if not hint:
        return fallback
    seat = _TASK_HINT_ALIASES.get(hint)
    if seat == "specialist":
        return specialist_model()
    if seat == "shell":
        return shell_model()
    if seat == "judge":
        return judge_model()
    return fallback


def provider_for_task(task_hint: str = "", *, model: str = "") -> str | None:
    """Return provider pin when this task/model must not follow the global LLM_PROVIDER.

    Phase 2 seats and any explicit Grok model id → xAI. ``None`` means "use client default".
    """
    hint = (task_hint or "").strip().lower()
    if hint.startswith("phase2.") or hint in _TASK_HINT_ALIASES:
        return specialist_provider()
    if looks_like_grok_model(model) or looks_like_grok_model(model_for_task(hint) if hint else ""):
        return specialist_provider()
    return None


def rep_specialists_mode() -> str:
    """``full`` = live per-cast/per-prop LLM tiers; ``consolidated`` = fat FCW.

    Default **full** (specialist population on Grok 4.3 schema).
    Set MORPHEUSWIRE_REP_SPECIALISTS=consolidated to restore single FCW.
    """
    raw = (os.getenv("MORPHEUSWIRE_REP_SPECIALISTS") or "full").strip().lower()
    if raw in {"consolidated", "fold", "folded", "fat", "single", "0", "off", "false"}:
        return "consolidated"
    if raw in {"full", "specialists", "specialist", "1", "on", "true", "yes"}:
        return "full"
    return "full"


def specialist_cache_namespace(agent_id: str) -> str:
    """Stable cache namespace so system prompts share provider prefix cache."""
    return f"phase2:{agent_id}:v1"


def get_async_phase2_client(api_key: str | None = None) -> "XAIClient":
    """Async client pinned to xAI for Phase 2 node-REP (schema + optional vision)."""
    from pipeline.llm.xai_client import XAIClient

    return XAIClient(api_key=api_key, provider=specialist_provider())


__all__ = [
    "default_surface_model",
    "get_async_phase2_client",
    "judge_model",
    "looks_like_grok_model",
    "model_for_task",
    "provider_for_task",
    "rep_specialists_mode",
    "shell_model",
    "specialist_cache_namespace",
    "specialist_model",
    "specialist_provider",
    "task_routing_enabled",
]
