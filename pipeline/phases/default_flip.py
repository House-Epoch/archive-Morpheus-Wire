"""S6 / D7 default flip readiness — does **not** change production defaults.

Production remains:
  MORPHEUSWIRE_STAGE1_MODE=manifest
  MORPHEUSWIRE_SPATIAL_BACKEND=leaf

Flip is only considered ready when structural checklists pass **and** operators
explicitly set allow env vars. Code never auto-flips defaults in-process.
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
        "Code default in stage1_flags.stage1_mode() remains manifest until PR flips string default.",
        "Ops can opt-in per env without code change: MORPHEUSWIRE_STAGE1_MODE=claim",
    ]
    return FlipReadiness(
        slice_id="S6",
        ready=len(blockers) == 0,
        default_today="manifest",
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
        "Code default in spatial.backend.spatial_backend() remains leaf.",
        "Worker may already have URL+token; Gate A/B dial MapCog without D7.",
        "Rollback: MORPHEUSWIRE_SPATIAL_BACKEND=leaf",
        "Soft-fail must stay on after D7 — MapCog outage ↛ hard-block.",
    ]
    return FlipReadiness(
        slice_id="D7",
        ready=len(blockers) == 0,
        default_today="leaf",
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
        "productionDefaultsUnchanged": True,
        "envOptIn": {
            "claimMode": "MORPHEUSWIRE_STAGE1_MODE=claim",
            "mapcogBackend": "MORPHEUSWIRE_SPATIAL_BACKEND=mapcog",
        },
    }


__all__ = [
    "FlipReadiness",
    "d7_mapcog_default_readiness",
    "flip_status_report",
    "s6_claim_default_readiness",
]
