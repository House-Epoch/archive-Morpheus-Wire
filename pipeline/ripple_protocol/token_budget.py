"""Token budget circuit breaker for the Ripple Protocol.

Tracks cumulative prompt / completion / cached tokens across an entire run
and raises `BudgetExceededError` when a cap is hit. xAI/Grok bills cached
prompt tokens at ~25% of the cache-miss rate, so cache hit rate is the
primary cost lever once chunking + parallelism are in place.

The cap is configured per-run via the
`MORPHEUSWIRE_REP_OVERLAY_TOKEN_BUDGET` env var (default 10M tokens —
comfortably covers full live runs).

Workers call `budget.record(prompt_tokens, completion_tokens, label,
cached_tokens=N)` after each xAI call. The coordinator passes the same
budget instance to every worker; one shared counter for the run.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from threading import Lock


class BudgetExceededError(RuntimeError):
    """Raised when a token-budget cap is reached mid-run."""


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw.strip())
    except ValueError:
        return default


@dataclass
class TokenBudget:
    """Single source of truth for token spend in a run."""

    cap: int = field(default_factory=lambda: _env_int("MORPHEUSWIRE_REP_OVERLAY_TOKEN_BUDGET", 10_000_000))
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cached_tokens: int = 0  # subset of prompt_tokens that hit cache
    by_label: dict[str, dict[str, int]] = field(default_factory=dict)
    _lock: Lock = field(default_factory=Lock, repr=False)

    @property
    def total(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    @property
    def remaining(self) -> int:
        return max(0, self.cap - self.total)

    @property
    def cache_hit_rate(self) -> float:
        if not self.prompt_tokens:
            return 0.0
        return self.cached_tokens / self.prompt_tokens

    def record(self, prompt_tokens: int, completion_tokens: int, label: str = "", cached_tokens: int = 0) -> None:
        """Record a single LLM call's usage. Raises if cap exceeded."""
        with self._lock:
            self.prompt_tokens += int(prompt_tokens or 0)
            self.completion_tokens += int(completion_tokens or 0)
            self.cached_tokens += int(cached_tokens or 0)
            if label:
                entry = self.by_label.setdefault(label, {"prompt": 0, "completion": 0, "cached": 0, "calls": 0})
                entry["prompt"] += int(prompt_tokens or 0)
                entry["completion"] += int(completion_tokens or 0)
                entry["cached"] += int(cached_tokens or 0)
                entry["calls"] += 1
            if self.total > self.cap:
                raise BudgetExceededError(
                    f"Token budget exceeded: {self.total} > {self.cap} "
                    f"(prompt={self.prompt_tokens}, completion={self.completion_tokens})"
                )

    def check_room(self, anticipated: int, label: str = "") -> None:
        """Pre-check whether `anticipated` more tokens would exceed the cap."""
        if self.total + anticipated > self.cap:
            raise BudgetExceededError(
                f"Anticipated call would exceed budget: total={self.total} + "
                f"anticipated={anticipated} > cap={self.cap} (label={label or 'unlabeled'})"
            )

    def to_dict(self) -> dict:
        return {
            "cap": self.cap,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "cached_tokens": self.cached_tokens,
            "total": self.total,
            "remaining": self.remaining,
            "cache_hit_rate": round(self.cache_hit_rate, 4),
            "by_label": dict(self.by_label),
        }


def extract_usage(response: object) -> tuple[int, int, int]:
    """Pull (prompt_tokens, completion_tokens, cached_tokens) from an xAI/OpenAI SDK response.

    xAI follows the OpenAI usage shape:
      response.usage.prompt_tokens
      response.usage.completion_tokens
      response.usage.prompt_tokens_details.cached_tokens
    We also tolerate a top-level `cached_tokens` field for forward-compat.
    """
    usage = getattr(response, "usage", None)
    if usage is None:
        return (0, 0, 0)
    prompt = getattr(usage, "prompt_tokens", 0) or 0
    completion = getattr(usage, "completion_tokens", 0) or 0
    cached = 0
    details = getattr(usage, "prompt_tokens_details", None)
    if details is not None:
        cached = getattr(details, "cached_tokens", 0) or 0
    if not cached:
        cached = getattr(usage, "cached_tokens", 0) or 0
    return (int(prompt), int(completion), int(cached))


__all__ = ["TokenBudget", "BudgetExceededError", "extract_usage"]
