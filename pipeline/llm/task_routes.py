"""Per-task model routing for Phase 2 specialist REP (Grok 4.3 schema agents).

Smallest-effort revival of the May-era specialist population:

* **Writers / specialists** — narrow json_schema agents (cast/prop bundles,
  slim frame shells, stager, prose).
* **Optional judge** — adjudicator seat for high-confidence sensitivity conflicts.

Defaults pin to Grok 4.3-class ids via env; fall back to ``MORPHEUSWIRE_GROK_MODEL``
/ ``grok-latest`` when unset so local stacks still boot.

Enable routing with ``MORPHEUSWIRE_TASK_ROUTING=1`` (default **on**). Per-call
models are honored when routing is on (see ``xai_client._resolve_call_model``).
"""

from __future__ import annotations

import os
from typing import Mapping


def task_routing_enabled() -> bool:
    raw = (os.getenv("MORPHEUSWIRE_TASK_ROUTING") or "1").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def _env_model(*names: str, default: str = "") -> str:
    for name in names:
        value = (os.getenv(name) or "").strip()
        if value:
            return value
    return default


def default_surface_model() -> str:
    """Pipeline single-surface fallback (usually grok-latest)."""
    return _env_model("MORPHEUSWIRE_GROK_MODEL", default="grok-latest")


def specialist_model() -> str:
    """Grok 4.3-class model for narrow schema specialists."""
    return _env_model(
        "MORPHEUSWIRE_GROK_SPECIALIST_MODEL",
        "MORPHEUSWIRE_GROK_43_MODEL",
        default=_env_model("MORPHEUSWIRE_GROK_MODEL", default="grok-4-3"),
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


__all__ = [
    "default_surface_model",
    "judge_model",
    "model_for_task",
    "rep_specialists_mode",
    "shell_model",
    "specialist_cache_namespace",
    "specialist_model",
    "task_routing_enabled",
]
