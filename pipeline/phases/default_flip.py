"""S6 / D7 default flip status (post-flip).

Production code defaults (after S6/D7 land):
  MORPHEUSWIRE_STAGE1_MODE=claim
  MORPHEUSWIRE_SPATIAL_BACKEND=mapcog

Rollback env:
  MORPHEUSWIRE_STAGE1_MODE=manifest
  MORPHEUSWIRE_SPATIAL_BACKEND=leaf

Soft-fail remains mandatory for MapCog outages (never hard-block pipeline).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class FlipReadiness:
    slice_id: str  # S6 | D7
    ready: bool
    default_today: str
    proposed_default: str
    blockers: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "sliceId": self.slice_id,
            "ready": self.ready,
            "defaultToday": self.default_today,
            "proposedDefault": self.proposed_default,
            "blockers": list(self.blockers),
            "notes": list(self.notes),
        }


def _truthy(name: str) -> bool:
    return (os.getenv(name) or "").strip().lower() in {"1", "true", "yes", "on"}


def s6_claim_default_readiness(
    *,
    live_manifest_cost_filled: bool = False,
    live_claim_cost_filled: bool = False,
    two_benchmarks_green: bool = False,
    g_c3_checklist: bool = True,
) -> FlipReadiness:
    """S6: claim default only after live ablation costs + G-C3."""
    blockers: list[str] = []
    if not live_manifest_cost_filled:
        blockers.append("manifest $ LLM / wall not filled on Q0 baseline")
    if not live_claim_cost_filled:
        blockers.append("claim $ LLM / wall not filled on live run")
    if not two_benchmarks_green:
        blockers.append("need two green benchmark rows (ablation table)")
    if not g_c3_checklist:
        blockers.append("G-C3 ship order checklist incomplete")
    if not _truthy("MORPHEUSWIRE_S6_ALLOW_CLAIM_DEFAULT"):
        blockers.append(
            "set MORPHEUSWIRE_S6_ALLOW_CLAIM_DEFAULT=1 only after live green (ops)"
        )

    notes = [
        "Code default is claim (S6). Rollback: MORPHEUSWIRE_STAGE1_MODE=manifest",
        "Live $ ablation cells still recommended for ops confidence.",
    ]
    return FlipReadiness(
        slice_id="S6",
        ready=len(blockers) == 0,
        default_today="claim",
        proposed_default="claim",
        blockers=blockers,
        notes=notes,
    )


def d7_mapcog_default_readiness(
    *,
    mapcog_url_set: Optional[bool] = None,
    live_gate_ab_ok: bool = False,
    soft_fail_matrix_green: bool = True,
    soak_complete: bool = False,
) -> FlipReadiness:
    """D7: SPATIAL_BACKEND=mapcog only after soak; soft-fail must remain."""
    if mapcog_url_set is None:
        mapcog_url_set = bool(
            (os.getenv("MORPHEUSWIRE_MAPCOG_URL") or os.getenv("MAPCOG_URL") or "").strip()
        )
    blockers: list[str] = []
    if not mapcog_url_set:
        blockers.append("MORPHEUSWIRE_MAPCOG_URL not set")
    if not live_gate_ab_ok:
        blockers.append("live Gate A/B + place/camera soak not confirmed")
    if not soft_fail_matrix_green:
        blockers.append("soft-fail matrix regression")
    if not soak_complete:
        blockers.append("operator soak incomplete")
    if not _truthy("MORPHEUSWIRE_D7_ALLOW_MAPCOG_DEFAULT"):
        blockers.append(
            "set MORPHEUSWIRE_D7_ALLOW_MAPCOG_DEFAULT=1 only after soak (ops)"
        )

    notes = [
        "Code default is mapcog (D7). Soft-skip to leaf when /health down.",
        "Rollback: MORPHEUSWIRE_SPATIAL_BACKEND=leaf",
        "Soft-fail must stay on — MapCog outage ↛ hard-block.",
    ]
    return FlipReadiness(
        slice_id="D7",
        ready=len(blockers) == 0,
        default_today="mapcog",
        proposed_default="mapcog",
        blockers=blockers,
        notes=notes,
    )


def flip_status_report(
    *,
    live_manifest_cost_filled: bool = False,
    live_claim_cost_filled: bool = False,
    two_benchmarks_green: bool = False,
    live_gate_ab_ok: bool = False,
    soak_complete: bool = False,
) -> dict[str, Any]:
    s6 = s6_claim_default_readiness(
        live_manifest_cost_filled=live_manifest_cost_filled,
        live_claim_cost_filled=live_claim_cost_filled,
        two_benchmarks_green=two_benchmarks_green,
    )
    d7 = d7_mapcog_default_readiness(
        live_gate_ab_ok=live_gate_ab_ok,
        soak_complete=soak_complete,
    )
    return {
        "s6": s6.to_dict(),
        "d7": d7.to_dict(),
        "productionDefaultsUnchanged": False,
        "codeDefaults": {
            "stage1Mode": "claim",
            "spatialBackend": "mapcog",
        },
        "rollback": {
            "stage1Mode": "MORPHEUSWIRE_STAGE1_MODE=manifest",
            "spatialBackend": "MORPHEUSWIRE_SPATIAL_BACKEND=leaf",
        },
    }


__all__ = [
    "FlipReadiness",
    "d7_mapcog_default_readiness",
    "flip_status_report",
    "s6_claim_default_readiness",
]
