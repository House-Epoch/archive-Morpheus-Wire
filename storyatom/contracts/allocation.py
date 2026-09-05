"""Pure integer allocation over authored candidates; no narrative scoring."""
from __future__ import annotations
from dataclasses import dataclass
from . import require


def frame_band(count: int, mode: str = "banded") -> tuple[int, int]:
    require(type(count) is int and count >= 1, "FRAME_BAND", "/requested_frames", "positive integer required")
    require(mode in ("banded", "exact", "auto"), "FRAME_MODE", "/frame_mode", "unsupported mode")
    return (count if mode == "exact" else (9 * count + 9) // 10, count)


@dataclass(frozen=True)
class Candidate:
    frame_id: str
    scene_id: str
    scene_order: int
    candidate_order: int
    rank: int
    mandatory: bool = False


def allocate(count: int, candidates: list[Candidate], mode: str = "banded") -> tuple[list[str], int]:
    lower, upper = frame_band(count, mode)
    require(len({c.frame_id for c in candidates}) == len(candidates), "DUPLICATE_SLOT", "/candidates", "duplicate frame identity")
    required = [c for c in candidates if c.mandatory]
    require(len(required) <= upper, "COVERAGE_BUDGET_CONFLICT", "/candidates", "authored minimum exceeds authorized slots")
    target = max(lower, len(required))
    optional = sorted((c for c in candidates if not c.mandatory), key=lambda c: (c.rank, c.scene_order, c.candidate_order, c.frame_id))
    selected = required + optional[:target - len(required)]
    require(len(selected) == target, "INCOMPLETE_COVERAGE", "/candidates", "insufficient authored candidates; no filler is invented")
    selected.sort(key=lambda c: (c.scene_order, c.candidate_order, c.frame_id))
    return [c.frame_id for c in selected], upper - len(selected)
