"""Schema REP round-budget helpers for Phase 2."""

from __future__ import annotations

from collections.abc import Callable


WarnFn = Callable[[str], None]


def _warn(warn: WarnFn | None, message: str) -> None:
    if warn is not None:
        warn(message)


def parse_schema_rep_round_limit(raw_value: str | None, *, warn: WarnFn | None = None) -> int | None:
    value = (raw_value or "7").strip().lower()
    if value in {"0", "none", "no_limit", "unlimited", "until_clean"}:
        return None
    try:
        return max(1, int(value))
    except ValueError:
        _warn(
            warn,
            "Invalid MORPHEUSWIRE_PROSE_SCHEMA_REP_MAX_ROUNDS="
            f"{raw_value!r}; using default 7",
        )
        return 7


def parse_schema_rep_min_rounds(raw_value: str | None, *, warn: WarnFn | None = None) -> int:
    value = (raw_value or "1").strip()
    try:
        return max(1, int(value))
    except ValueError:
        _warn(
            warn,
            "Invalid MORPHEUSWIRE_PROSE_SCHEMA_REP_MIN_ROUNDS="
            f"{raw_value!r}; using default 1",
        )
        return 1


def schema_rep_round_budget(
    max_rounds_raw: str | None,
    min_rounds_raw: str | None,
    *,
    warn: WarnFn | None = None,
) -> tuple[int, int | None]:
    min_integrated_rounds = parse_schema_rep_min_rounds(min_rounds_raw, warn=warn)
    schema_round_limit = parse_schema_rep_round_limit(max_rounds_raw, warn=warn)
    integrated_round_limit = (
        None if schema_round_limit is None else max(int(schema_round_limit), min_integrated_rounds)
    )
    return min_integrated_rounds, integrated_round_limit


def schema_rep_round_label(round_number: int, round_limit: int | None) -> str:
    if round_limit is None:
        return f"{round_number}/unlimited"
    return f"{round_number}/{round_limit}"


__all__ = [
    "parse_schema_rep_min_rounds",
    "parse_schema_rep_round_limit",
    "schema_rep_round_budget",
    "schema_rep_round_label",
]
