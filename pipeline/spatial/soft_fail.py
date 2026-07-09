"""G-H8 — Leaf soft-fail matrix (locked to REFACTOR_GAPS §0 / end-state §13.5).

Single source of truth for **what happens when MapCog / spatial leaves fail**.
Callers (Gate A/B, place/camera batch, Phase 5 load, regen) consult this module
instead of inventing one-off skip rules.

Locked behaviors
----------------
| Situation                         | Behavior                                      |
|-----------------------------------|-----------------------------------------------|
| Gate A S0 fails / MapCog down     | skip draft; warn; continue (never blocks)     |
| Gate B BUILD fails / MapCog down  | **skip spatial** (no pin); continue Phase 2+  |
| place/camera fails                | fail that frame stamp; continue batch; no µu  |
| Phase 5 no act_frame              | **always allow** FCW-only gen (Q-E)           |
| MapCog /health down               | same as fail for spatial steps                |
| leaf / leaf_http mode             | optional alternate spatial; independent flag  |
| After H9 success                  | cloud keys only; MapCog may be offline        |

All soft outcomes set ``blocking=False`` for pipeline progress (Phase 2+ / Phase 5).
"""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Iterable, Mapping, Optional

# ── Situation keys (stable API) ──────────────────────────────────────────────

SITUATION_GATE_A_S0_FAIL = "gate_a_s0_fail"
SITUATION_GATE_B_BUILD_FAIL = "gate_b_build_fail"
SITUATION_MAPCOG_HEALTH_DOWN = "mapcog_health_down"
SITUATION_PLACE_FAIL = "place_fail"
SITUATION_CAMERA_FAIL = "camera_fail"
SITUATION_PHASE5_NO_ACT_FRAME = "phase5_no_act_frame"
SITUATION_LEAF_MODE = "leaf_mode"
SITUATION_AFTER_H9_CLOUD_ONLY = "after_h9_cloud_only"

SITUATIONS: tuple[str, ...] = (
    SITUATION_GATE_A_S0_FAIL,
    SITUATION_GATE_B_BUILD_FAIL,
    SITUATION_MAPCOG_HEALTH_DOWN,
    SITUATION_PLACE_FAIL,
    SITUATION_CAMERA_FAIL,
    SITUATION_PHASE5_NO_ACT_FRAME,
    SITUATION_LEAF_MODE,
    SITUATION_AFTER_H9_CLOUD_ONLY,
)


class SoftAction(str, Enum):
    """Canonical action tokens returned by the matrix."""

    SKIP_DRAFT = "skip_draft"
    SKIP_SPATIAL = "skip_spatial"
    FAIL_FRAME_CONTINUE_BATCH = "fail_frame_continue_batch"
    FCW_ONLY = "fcw_only"
    CLOUD_KEYS_ONLY = "cloud_keys_only"
    ALTERNATE_SPATIAL = "alternate_spatial"
    NONE = "none"


@dataclass(frozen=True)
class SoftFailDecision:
    """Result of evaluating one soft-fail situation."""

    situation: str
    action: SoftAction
    blocking: bool = False  # locked: spatial soft-fails never block Phase 2+/5
    continue_pipeline: bool = True
    phase2_allowed: bool = True
    phase5_mode: str = ""  # "" | "fcw_only" | "act_frame"
    stamp_status: str = ""  # for place/camera: failed|skipped|none
    message: str = ""
    notes: list[str] = field(default_factory=list)
    locked_by: str = "§0 / G-H8"

    def to_public_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["action"] = self.action.value if isinstance(self.action, SoftAction) else str(self.action)
        return d


# Locked matrix body — the only place that defines product behavior.
_MATRIX: dict[str, SoftFailDecision] = {
    SITUATION_GATE_A_S0_FAIL: SoftFailDecision(
        situation=SITUATION_GATE_A_S0_FAIL,
        action=SoftAction.SKIP_DRAFT,
        blocking=False,
        continue_pipeline=True,
        phase2_allowed=True,
        message="Gate A S0 failed or MapCog down — skip draft, warn, continue.",
        notes=["Q-F auto-S0 still records attempt", "mapcog_scope_status=skipped"],
    ),
    SITUATION_GATE_B_BUILD_FAIL: SoftFailDecision(
        situation=SITUATION_GATE_B_BUILD_FAIL,
        action=SoftAction.SKIP_SPATIAL,
        blocking=False,
        continue_pipeline=True,
        phase2_allowed=True,
        message="Gate B BUILD failed or MapCog down — skip spatial (no world pin); Phase 2+ allowed.",
        notes=["Q-A", "gateB.status=skipped_spatial", "no fake world_version"],
    ),
    SITUATION_MAPCOG_HEALTH_DOWN: SoftFailDecision(
        situation=SITUATION_MAPCOG_HEALTH_DOWN,
        action=SoftAction.SKIP_SPATIAL,
        blocking=False,
        continue_pipeline=True,
        phase2_allowed=True,
        message="MapCog /health down — treat as fail for spatial steps; pipeline not blocked past Gate B.",
        notes=["same as Gate B BUILD fail for spatial steps"],
    ),
    SITUATION_PLACE_FAIL: SoftFailDecision(
        situation=SITUATION_PLACE_FAIL,
        action=SoftAction.FAIL_FRAME_CONTINUE_BATCH,
        blocking=False,
        continue_pipeline=True,
        phase2_allowed=True,
        phase5_mode="fcw_only",
        stamp_status="failed",
        message="Place act failed for this frame — mark stamp failed; continue batch; no fake µu.",
        notes=["do not invent placement", "Phase 5 uses FCW for this frame"],
    ),
    SITUATION_CAMERA_FAIL: SoftFailDecision(
        situation=SITUATION_CAMERA_FAIL,
        action=SoftAction.FAIL_FRAME_CONTINUE_BATCH,
        blocking=False,
        continue_pipeline=True,
        phase2_allowed=True,
        phase5_mode="fcw_only",
        stamp_status="failed",
        message="Camera act failed for this frame — mark stamp failed; continue batch; no fake µu.",
        notes=["do not invent camera pose", "Phase 5 uses FCW for this frame"],
    ),
    SITUATION_PHASE5_NO_ACT_FRAME: SoftFailDecision(
        situation=SITUATION_PHASE5_NO_ACT_FRAME,
        action=SoftAction.FCW_ONLY,
        blocking=False,
        continue_pipeline=True,
        phase2_allowed=True,
        phase5_mode="fcw_only",
        message="No act_frame stamp — always allow FCW-only image gen (Q-E).",
        notes=["load_act_frame_for_generation mode=fcw_only"],
    ),
    SITUATION_LEAF_MODE: SoftFailDecision(
        situation=SITUATION_LEAF_MODE,
        action=SoftAction.ALTERNATE_SPATIAL,
        blocking=False,
        continue_pipeline=True,
        phase2_allowed=True,
        message="leaf / leaf_http spatial backend — optional stronger spatial without MapCog.",
        notes=["independent of MapCog skip-spatial", "flag-driven when leaf path lands"],
    ),
    SITUATION_AFTER_H9_CLOUD_ONLY: SoftFailDecision(
        situation=SITUATION_AFTER_H9_CLOUD_ONLY,
        action=SoftAction.CLOUD_KEYS_ONLY,
        blocking=False,
        continue_pipeline=True,
        phase2_allowed=True,
        message="After H9 success — Phase 5 reads cloud storage keys only; MapCog may be offline.",
        notes=["Q-B", "G-H7 artifact store"],
    ),
}


def soft_fail_matrix() -> dict[str, dict[str, Any]]:
    """Public snapshot of the locked matrix (for docs/admin/tests)."""
    return {key: decision.to_public_dict() for key, decision in _MATRIX.items()}


def decide(situation: str) -> SoftFailDecision:
    """Return the locked decision for a situation key.

    Unknown situations default to **non-blocking continue** with action none
    (forward-compatible; never invent a hard block).
    """
    key = str(situation or "").strip().lower()
    if key in _MATRIX:
        return _MATRIX[key]
    return SoftFailDecision(
        situation=key or "unknown",
        action=SoftAction.NONE,
        blocking=False,
        continue_pipeline=True,
        phase2_allowed=True,
        message=f"Unknown soft-fail situation {key!r} — default non-blocking continue.",
        notes=["forward-compatible default"],
        locked_by="G-H8 default",
    )


def phase2_allowed_after_gate_b(
    *,
    mapcog_down: bool = False,
    build_failed: bool = False,
    gate_b_status: str = "",
) -> SoftFailDecision:
    """Gate B outcome for pipeline continuation (Confirm: MapCog down ↛ block Phase 2)."""
    status = str(gate_b_status or "").strip().lower()
    if mapcog_down or build_failed or status in {
        "skipped_spatial",
        "failed",
        "error",
        "mapcog_down",
    }:
        return decide(SITUATION_GATE_B_BUILD_FAIL)
    if status in {"approved", "pending", ""}:
        # Healthy or not yet run — Phase 2 still allowed (spatial optional).
        return SoftFailDecision(
            situation=SITUATION_GATE_B_BUILD_FAIL,
            action=SoftAction.NONE if status == "approved" else SoftAction.SKIP_SPATIAL
            if status == "pending"
            else SoftAction.NONE,
            blocking=False,
            continue_pipeline=True,
            phase2_allowed=True,
            message="Gate B does not block Phase 2+ (spatial optional under soft-fail matrix).",
            notes=["status=" + (status or "unset")],
        )
    return decide(SITUATION_GATE_B_BUILD_FAIL)


def gate_a_s0_on_failure(*, reason: str = "") -> SoftFailDecision:
    d = decide(SITUATION_GATE_A_S0_FAIL)
    if reason:
        return SoftFailDecision(
            situation=d.situation,
            action=d.action,
            blocking=d.blocking,
            continue_pipeline=d.continue_pipeline,
            phase2_allowed=d.phase2_allowed,
            phase5_mode=d.phase5_mode,
            stamp_status=d.stamp_status,
            message=d.message,
            notes=list(d.notes) + [str(reason)],
            locked_by=d.locked_by,
        )
    return d


def place_or_camera_failure(
    *,
    kind: str = "place",
    frame_id: str = "",
    reason: str = "",
) -> SoftFailDecision:
    """Per-frame place/camera failure — continue batch, no fake geometry."""
    base = decide(SITUATION_PLACE_FAIL if kind == "place" else SITUATION_CAMERA_FAIL)
    notes = list(base.notes)
    if frame_id:
        notes.append(f"frame_id={frame_id}")
    if reason:
        notes.append(str(reason))
    notes.append("no_fake_mu")
    return SoftFailDecision(
        situation=base.situation,
        action=base.action,
        blocking=False,
        continue_pipeline=True,
        phase2_allowed=True,
        phase5_mode="fcw_only",
        stamp_status="failed",
        message=base.message,
        notes=notes,
        locked_by=base.locked_by,
    )


def phase5_without_act_frame(*, frame_id: str = "") -> SoftFailDecision:
    d = decide(SITUATION_PHASE5_NO_ACT_FRAME)
    notes = list(d.notes)
    if frame_id:
        notes.append(f"frame_id={frame_id}")
    return SoftFailDecision(
        situation=d.situation,
        action=d.action,
        blocking=False,
        continue_pipeline=True,
        phase2_allowed=True,
        phase5_mode="fcw_only",
        stamp_status=d.stamp_status,
        message=d.message,
        notes=notes,
        locked_by=d.locked_by,
    )


def apply_stamp_failure_to_batch(
    frame_ids: Iterable[str],
    *,
    failed_frame_id: str,
    kind: str = "camera",
    reason: str = "",
) -> dict[str, Any]:
    """Simulate batch place/camera: one fails, others continue.

    Returns a batch report — does not call MapCog (D* client lands later).
    """
    failed = place_or_camera_failure(kind=kind, frame_id=failed_frame_id, reason=reason)
    results: list[dict[str, Any]] = []
    for fid in frame_ids:
        fid_s = str(fid)
        if fid_s == str(failed_frame_id):
            results.append(
                {
                    "frameId": fid_s,
                    "stampStatus": "failed",
                    "phase5Mode": "fcw_only",
                    "blocking": False,
                    "fakeMu": False,
                    "decision": failed.to_public_dict(),
                }
            )
        else:
            results.append(
                {
                    "frameId": fid_s,
                    "stampStatus": "pending",  # would continue / succeed independently
                    "phase5Mode": "act_frame_or_fcw",
                    "blocking": False,
                    "fakeMu": False,
                    "continued": True,
                }
            )
    return {
        "ok": True,
        "blocking": False,
        "failedFrameId": str(failed_frame_id),
        "kind": kind,
        "results": results,
        "continueBatch": True,
        "noFakeMu": True,
        "decision": failed.to_public_dict(),
    }


def mapcog_health_decision(*, healthy: Optional[bool] = None) -> SoftFailDecision:
    """Evaluate MapCog health for spatial steps.

    ``healthy=None`` → probe env/config only (no HTTP). D0 wires real /health.
    """
    if healthy is False:
        return decide(SITUATION_MAPCOG_HEALTH_DOWN)
    if healthy is True:
        return SoftFailDecision(
            situation=SITUATION_MAPCOG_HEALTH_DOWN,
            action=SoftAction.NONE,
            blocking=False,
            continue_pipeline=True,
            phase2_allowed=True,
            message="MapCog /health OK — spatial steps may proceed.",
        )
    # Probe without client: configured URL does not imply healthy.
    url = (
        os.getenv("MORPHEUSWIRE_MAPCOG_URL")
        or os.getenv("MAPCOG_URL")
        or os.getenv("MAPCOG_BASE_URL")
        or ""
    ).strip()
    if not url:
        return decide(SITUATION_MAPCOG_HEALTH_DOWN)
    # URL present but no live probe yet — soft-skip spatial until D0.
    d = decide(SITUATION_MAPCOG_HEALTH_DOWN)
    return SoftFailDecision(
        situation=d.situation,
        action=d.action,
        blocking=False,
        continue_pipeline=True,
        phase2_allowed=True,
        message="MapCog URL set but health not probed (D0) — soft-skip spatial steps.",
        notes=list(d.notes) + ["health_unprobed"],
        locked_by=d.locked_by,
    )


def assert_matrix_invariants() -> None:
    """Hard invariants for tests — every spatial soft path is non-blocking."""
    for key, decision in _MATRIX.items():
        if decision.blocking:
            raise AssertionError(f"{key} must not be blocking under G-H8")
        if not decision.continue_pipeline:
            raise AssertionError(f"{key} must continue_pipeline")
        if key == SITUATION_GATE_B_BUILD_FAIL and not decision.phase2_allowed:
            raise AssertionError("Gate B fail must allow Phase 2+")
        if key == SITUATION_PHASE5_NO_ACT_FRAME and decision.phase5_mode != "fcw_only":
            raise AssertionError("Phase 5 no act_frame must be fcw_only")
        if key in {SITUATION_PLACE_FAIL, SITUATION_CAMERA_FAIL}:
            if decision.action != SoftAction.FAIL_FRAME_CONTINUE_BATCH:
                raise AssertionError(f"{key} must fail frame and continue batch")
            if decision.stamp_status != "failed":
                raise AssertionError(f"{key} stamp_status must be failed")


def evaluate_spatial_backend(backend: str = "") -> SoftFailDecision:
    """leaf | leaf_http | mapcog | none — optional alternate spatial path."""
    b = str(backend or os.getenv("MORPHEUSWIRE_SPATIAL_BACKEND") or "").strip().lower()
    if b in {"leaf", "leaf_http"}:
        return decide(SITUATION_LEAF_MODE)
    if b in {"mapcog", ""}:
        return SoftFailDecision(
            situation="spatial_backend",
            action=SoftAction.NONE,
            blocking=False,
            continue_pipeline=True,
            phase2_allowed=True,
            message=f"spatial backend={b or 'mapcog (default)'}",
        )
    return SoftFailDecision(
        situation="spatial_backend",
        action=SoftAction.NONE,
        blocking=False,
        continue_pipeline=True,
        phase2_allowed=True,
        message=f"unknown spatial backend {b!r} — non-blocking",
    )


# ── Integration helpers used by gates / act_frame / regen ────────────────────


def annotate_gate_a_s0_result(result: Mapping[str, Any]) -> dict[str, Any]:
    """Attach soft-fail decision onto a Gate A S0 result dict."""
    out = dict(result)
    status = str(out.get("mapcogScopeStatus") or "").lower()
    if status in {"skipped", "failed", "error", "none"}:
        decision = gate_a_s0_on_failure(
            reason=str((out.get("warnings") or [""])[0] if out.get("warnings") else "")
        )
        out["softFail"] = decision.to_public_dict()
        out["blocking"] = False
        out["continuePipeline"] = True
    else:
        out.setdefault("blocking", False)
        out.setdefault("continuePipeline", True)
    return out


def annotate_gate_b_result(result: Mapping[str, Any]) -> dict[str, Any]:
    out = dict(result)
    status = str(out.get("status") or "").lower()
    spatial = str(out.get("spatialMode") or "").lower()
    mapcog_down = status == "skipped_spatial" or spatial == "skipped"
    decision = phase2_allowed_after_gate_b(
        mapcog_down=mapcog_down,
        build_failed=status in {"failed", "error"},
        gate_b_status=status,
    )
    out["softFail"] = decision.to_public_dict()
    out["blocking"] = False
    out["phase2Allowed"] = True
    out["continuePipeline"] = True
    return out


def phase5_load_policy_dict(*, has_act_frame: bool, frame_id: str = "") -> dict[str, Any]:
    """Policy fragment for Phase 5 / regen (Q-E)."""
    if has_act_frame:
        return {
            "mode": "act_frame",
            "blocking": False,
            "softFail": None,
        }
    d = phase5_without_act_frame(frame_id=frame_id)
    return {
        "mode": "fcw_only",
        "blocking": False,
        "softFail": d.to_public_dict(),
    }


__all__ = [
    "SITUATIONS",
    "SITUATION_AFTER_H9_CLOUD_ONLY",
    "SITUATION_CAMERA_FAIL",
    "SITUATION_GATE_A_S0_FAIL",
    "SITUATION_GATE_B_BUILD_FAIL",
    "SITUATION_LEAF_MODE",
    "SITUATION_MAPCOG_HEALTH_DOWN",
    "SITUATION_PHASE5_NO_ACT_FRAME",
    "SITUATION_PLACE_FAIL",
    "SoftAction",
    "SoftFailDecision",
    "annotate_gate_a_s0_result",
    "annotate_gate_b_result",
    "apply_stamp_failure_to_batch",
    "assert_matrix_invariants",
    "decide",
    "evaluate_spatial_backend",
    "gate_a_s0_on_failure",
    "mapcog_health_decision",
    "phase2_allowed_after_gate_b",
    "phase5_load_policy_dict",
    "phase5_without_act_frame",
    "place_or_camera_failure",
    "soft_fail_matrix",
]
