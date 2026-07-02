"""REP barrier — the deterministic aggregation step between chunk rounds.

Implements Stage 4.1 + 4.2 of ``docs/rep_migration_workflow.md`` against the
approved specs in ``docs/rep_stage1_design_lock.md`` (§1.2 seam reachability,
§1.4 scene-hermetic anchors) and ``docs/rep_deepseek_execution_plan.md`` §2 M3:

- **Wall-snap** (4.1): authored cast/prop coordinates clamp to the scene's
  floorplan/zone bounds (the authoring convention is NORMALIZED -1..1, room
  center = 0,0 — see ``EntityPlacement`` / ``directional_bridge._to_world``);
  an out-of-range coordinate snaps to the wall. No bounds ⇒ no-op.
- **Deterministic fills** (4.1): every chunk-owned destination field still
  blank after assembly fills from a documented sibling-field chain (routed
  through the caller's honesty helper via ``apply_fill``), keeping the
  readiness-gate fields (`shot_description`, `background_visual_description`)
  non-empty (design lock §1.1 caveat 2).
- **Engine re-solve** (4.1): the barrier re-enters the EXISTING deterministic
  solve path via the caller-supplied ``solve_fn`` (phase2 passes
  ``_cold_place_from_contract``) so derived geometry is refreshed BEFORE θ
  and before any next round reads the form. No new geometry code here.
- **Scene θ** (4.2): exactly four variables, deterministic v1 — CUT_RHYTHM,
  AXIS_SIDE, TENSION_CURVE, COVERAGE_PATTERN — computed from the forms;
  compact serialization (<600 chars) for round-2 chunk prompts.
- **Seam check** (4.2): design lock §1.2 verbatim — exemptions first, the
  5 checks in order, REACHABLE_EXTEND / REACHABLE_MOVE / CUT verdicts,
  violation = CUT against an authored continuity claim. ADVISORY: findings
  are logged + persisted, never blocking (promotion is Stage 5.3).
- **Sensitivity routing** (4.2): ``field_sensitivities`` items route to their
  ``communication_target`` addressee's ``incoming_sensitivities`` inbox;
  scene-hermetic — cross-scene targets land on the scene contract's anchor
  section (§1.4); ``scene.VAR`` folds into θ with median/majority consensus
  on conflicted shared scalars (ties keep the round-N-1 value).

Everything is pure Python and deterministic given its inputs — NO LLM calls
(the optional textual_grad synthesis stays OFF per plan §4 default). Only ever
imported on the hybrid path (``MORPHEUSWIRE_PHASE2_AUTHORING_FORMAT=hybrid``);
json mode never touches this module.
"""

from __future__ import annotations

import copy
import logging
import math
import os
import re
import statistics
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from pipeline.graph import rep_chunks

logger = logging.getLogger(__name__)

# ─── Env flags (design lock §1.2 — names are LOCKED) ────────────────────────
# Values are read at call time so tests and rollbacks can flip them live.

ENV_SEAM_CAST_SPEED = "MORPHEUSWIRE_SEAM_CAST_SPEED"
ENV_SEAM_CAM_SPEED = "MORPHEUSWIRE_SEAM_CAM_SPEED"

DEFAULT_SEAM_CAST_SPEED = 1.5  # m/s (V_CAST)
DEFAULT_SEAM_CAM_SPEED = 2.0   # m/s (V_CAM)

# Camera orientation budget (design lock §1.2 check 4): ≤ 90°/s equivalent.
CAM_TURN_DEG_PER_S = 90.0
# Camera displacement below this is "≈ 0" → REACHABLE_EXTEND, and does NOT
# count as the on-screen axis crossing of check 5.
CAM_STATIC_EPS_M = 0.25


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    try:
        return float(raw) if raw else default
    except ValueError:
        logger.warning("%s=%r is not a float; using default %s", name, raw, default)
        return default


def seam_cast_speed() -> float:
    """V_CAST budget in m/s (design lock §1.2 check 3)."""
    return _env_float(ENV_SEAM_CAST_SPEED, DEFAULT_SEAM_CAST_SPEED)


def seam_cam_speed() -> float:
    """V_CAM budget in m/s (design lock §1.2 check 4)."""
    return _env_float(ENV_SEAM_CAM_SPEED, DEFAULT_SEAM_CAM_SPEED)


# ─── Shared small helpers ────────────────────────────────────────────────────

THETA_VARS: tuple[str, ...] = ("CUT_RHYTHM", "AXIS_SIDE", "TENSION_CURVE", "COVERAGE_PATTERN")

TENSION_ENUM: tuple[str, ...] = ("rising", "falling", "static", "peak", "release")

_CARDINAL_DEG: dict[str, float] = {
    "north": 0.0, "northeast": 45.0, "east": 90.0, "southeast": 135.0,
    "south": 180.0, "southwest": 225.0, "west": 270.0, "northwest": 315.0,
}
_OPPOSITE_CARDINAL: dict[str, str] = {
    "north": "south", "south": "north", "east": "west", "west": "east",
    "northeast": "southwest", "southwest": "northeast",
    "northwest": "southeast", "southeast": "northwest",
}

# Coverage classes for COVERAGE_PATTERN + the framing-aware vanish rule
# (§1.2 check 2): a WIDE class demands the full population on screen.
COVERAGE_CLASS: dict[str, str] = {
    "wide_master": "wide",
    "environmental_insert": "insert", "prop_insert": "insert",
    "close_single": "single", "medium_single": "single", "dirty_single": "single",
    "over_shoulder": "pair", "medium_two_shot": "pair", "profile_pair": "pair",
}

# Tight coverage (drives the derived TENSION_CURVE density score).
_TIGHT_SHOT_TYPES = frozenset({"close_single", "over_shoulder", "dirty_single"})

_FRAME_ID_RE = re.compile(r"^[\w\-]+__f\d+$")


def _is_blank(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    return False


def _as_float(value: Any) -> Optional[float]:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _mentions(text: str, candidate: str) -> bool:
    if not candidate or not text:
        return False
    return re.search(rf"\b{re.escape(candidate)}\b", text, re.IGNORECASE) is not None


def _frame_id(contract: dict[str, Any]) -> str:
    return str(contract.get("frame_id") or "")


def _bundle_fields(bundle: Any) -> dict[str, Any]:
    if isinstance(bundle, dict) and isinstance(bundle.get("fields"), dict):
        return bundle["fields"]
    return {}


def _cast_ids(contract: dict[str, Any]) -> set[str]:
    """Cast set from ``cast_bundles`` (the §1.2 input source)."""
    out: set[str] = set()
    for bundle in contract.get("cast_bundles") or []:
        if isinstance(bundle, dict):
            cid = str(bundle.get("cast_id") or "").strip()
            if cid:
                out.add(cid)
    return out


def _shot_type(contract: dict[str, Any]) -> str:
    sv = contract.get("shot_variation")
    return str(sv.get("shot_type") or "") if isinstance(sv, dict) else ""


def _prior_relation(contract: dict[str, Any]) -> str:
    sv = contract.get("shot_variation")
    return str(sv.get("prior_frame_relation") or "") if isinstance(sv, dict) else ""


def _suggested_duration(contract: dict[str, Any]) -> float:
    dur = _as_float(contract.get("suggested_duration"))
    return dur if dur and dur > 0 else 4.0


def _parse_cam_position(contract: dict[str, Any]) -> Optional[tuple[str, str]]:
    """Parse ``camera_intent.position`` = ``anchor:cardinal:dist`` (§1.3 grammar)
    into ``(anchor, cardinal)``; None when absent/unparseable."""
    intent = contract.get("camera_intent")
    if not isinstance(intent, dict):
        return None
    raw = str(intent.get("position") or "").strip()
    parts = [p.strip().lower() for p in raw.split(":")]
    if len(parts) >= 2 and parts[0] and parts[1] in _CARDINAL_DEG:
        return parts[0], parts[1]
    return None


# ─── Scene bounds (4.1 wall-snap source) ─────────────────────────────────────
# Mirrors directional_bridge's env derivation (the ONE source of zone rects /
# half-extents that reaches phase2 via t0_result's floorplans) — same 7..16m
# grid clamp, same authored-north z flip on zone centers.


def scene_bounds_from_floorplan(floorplan: Any) -> Optional[dict[str, Any]]:
    """Derive ``{"half_w", "half_d", "zones": {id: rect}}`` from a Floorplan
    model or dict (the same object ``_frame_authoring_floorplan_for`` returns).
    None in ⇒ None out (no bounds ⇒ snap is a no-op)."""
    if floorplan is None:
        return None

    def _get(name: str, default: Any) -> Any:
        if isinstance(floorplan, dict):
            return floorplan.get(name, default)
        return getattr(floorplan, name, default)

    try:
        gw = min(16.0, max(7.0, float(_get("grid_width", 8.0) or 8.0)))
        gd = min(16.0, max(7.0, float(_get("grid_depth", 8.0) or 8.0)))
    except (TypeError, ValueError):
        gw = gd = 8.0
    zones: dict[str, dict[str, float]] = {}
    for zn in _get("zones", None) or []:
        def _zget(name: str, default: Any) -> Any:
            if isinstance(zn, dict):
                return zn.get(name, default)
            return getattr(zn, name, default)

        zid = str(_zget("zone_id", "") or _zget("id", "") or "").strip()
        if not zid:
            continue
        try:
            zones[zid] = {
                "x": float(_zget("x_m", _zget("x", 0.0)) or 0.0),
                # Authored +z = NORTH; engine world is north = -z (the single
                # conversion boundary in directional_bridge).
                "z": -float(_zget("z_m", _zget("z", 0.0)) or 0.0),
                "half_w": float(_zget("width_m", _zget("width", 6.0)) or 6.0) / 2.0,
                "half_d": float(_zget("depth_m", _zget("depth", 6.0)) or 6.0) / 2.0,
                "elevation_m": float(_zget("elevation_m", 0.0) or 0.0),
            }
        except (TypeError, ValueError):
            continue
    return {"half_w": gw / 2.0, "half_d": gd / 2.0, "zones": zones}


def _half_extents(bounds: Optional[dict[str, Any]]) -> tuple[float, float]:
    if isinstance(bounds, dict):
        hw = _as_float(bounds.get("half_w")) or 4.0
        hd = _as_float(bounds.get("half_d")) or 4.0
        return hw, hd
    return 4.0, 4.0  # default 8m stub grid (phase2 _stub_set_designer)


# ─── 4.1 Wall-snap ───────────────────────────────────────────────────────────


def snap_coordinates(
    contract: dict[str, Any], scene_bounds: Optional[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Clamp authored cast/prop ``x``/``z`` to the scene bounds, IN PLACE.

    The authoring convention is normalized -1..1 (±1 = the walls; a zone
    placement normalizes within its zone rect — same range). An out-of-range
    coordinate wall-snaps to ±1.0; a non-finite one snaps to 0.0 (center).
    No bounds available ⇒ no-op (nothing to snap to). Returns one log entry
    per snapped coordinate.
    """
    if not scene_bounds:
        return []
    log: list[dict[str, Any]] = []
    fid = _frame_id(contract)
    for kind, id_key in (("cast_bundles", "cast_id"), ("prop_bundles", "prop_id")):
        for bundle in contract.get(kind) or []:
            fields = _bundle_fields(bundle)
            for axis in ("x", "z"):
                raw = fields.get(axis)
                if not isinstance(raw, (int, float)) or isinstance(raw, bool):
                    continue
                value = float(raw)
                if math.isfinite(value):
                    snapped = max(-1.0, min(1.0, value))
                else:
                    snapped = 0.0
                if snapped == value:
                    continue
                fields[axis] = snapped
                log.append({
                    "kind": "snap", "frame_id": fid,
                    "entity_id": str(bundle.get(id_key) or ""),
                    "field": axis, "from": value, "to": snapped,
                })
    return log


# ─── 4.1 Deterministic fills ─────────────────────────────────────────────────
# Documented default per chunk-owned destination field (the assembler's
# CHUNK_CONTRACT_DESTINATIONS): a blank field fills from the FIRST non-blank
# sibling in its chain; the two readiness-gate fields fall back to a stable
# non-empty sentence (frame_contract.py:27-30 requires them non-empty); the
# rest fall back to the empty string (blank sound beds are honest).

DESTINATION_FILL_SOURCES: dict[str, tuple[str, ...]] = {
    "story_text": ("action_summary", "shot_description"),
    "blocking_text": ("shot_description", "image_start_text"),
    "shot_description": ("blocking_text", "image_start_text"),
    "image_start_text": ("frame_state", "background_visual_description"),
    "frame_state": ("image_start_text", "background_visual_description"),
    "background_visual_description": ("image_start_text", "frame_state"),
    "lighting": ("image_start_text",),
    "video_resolve_text": ("transition_action", "action_summary"),
    "transition_action": ("video_resolve_text", "action_summary"),
    "action_summary": ("transition_action", "video_resolve_text"),
    "video_optimized_prompt_block": ("video_resolve_text", "transition_action"),
    "sfx_description": (),
    "atmospheric_sound_description": (),
}

DESTINATION_FILL_DEFAULTS: dict[str, str] = {
    # Readiness gate (design lock §1.1 caveat 2): must materialize non-empty.
    "shot_description": "Composition holds the assembled work-order framing.",
    "background_visual_description": "Background holds the locked location view.",
}

# apply_fill(contract, field, value, reason) -> bool (True = value applied).
ApplyFill = Callable[[dict[str, Any], str, str, str], bool]


def _default_apply_fill(contract: dict[str, Any], field_name: str, value: str, reason: str) -> bool:
    if not _is_blank(contract.get(field_name)):
        return False
    contract[field_name] = value
    return True


def apply_deterministic_fills(
    contract: dict[str, Any], *, apply_fill: Optional[ApplyFill] = None,
) -> list[dict[str, Any]]:
    """Fill every blank chunk-owned destination field, IN PLACE, via
    ``apply_fill`` (phase2 routes this through its ``_apply_contract_value``
    honesty helper so each fill lands in the sensitivity ledger). Returns one
    log entry per applied fill."""
    fill = apply_fill or _default_apply_fill
    log: list[dict[str, Any]] = []
    fid = _frame_id(contract)
    for destinations in rep_chunks.CHUNK_CONTRACT_DESTINATIONS.values():
        for field_name in destinations:
            if not _is_blank(contract.get(field_name)):
                continue
            source = ""
            value = ""
            for sibling in DESTINATION_FILL_SOURCES.get(field_name, ()):
                candidate = contract.get(sibling)
                if isinstance(candidate, str) and candidate.strip():
                    source, value = sibling, candidate
                    break
            if not value:
                value = DESTINATION_FILL_DEFAULTS.get(field_name, "")
            if not value:
                continue  # blank stays blank (documented: honest empty fill)
            cap = rep_chunks.CHUNK_FIELD_CAPS.get(field_name)
            if cap is not None:
                value, _truncated = rep_chunks.soft_wrap(value, cap)
            reason = (
                f"Deterministic barrier fill from {source!r}." if source
                else "Deterministic barrier fill (documented default)."
            )
            if fill(contract, field_name, value, reason):
                log.append({
                    "kind": "fill", "frame_id": fid, "field": field_name,
                    "source": source or "default", "chars": len(value),
                })
    return log


# ─── 4.2 Scene θ (deterministic v1) ─────────────────────────────────────────


def _run_lengths(sequence: list[str]) -> list[int]:
    runs: list[int] = []
    for i, value in enumerate(sequence):
        if i and value == sequence[i - 1]:
            runs[-1] += 1
        else:
            runs.append(1)
    return runs


def _majority(values: list[str]) -> str:
    """Deterministic majority: most common; ties break to the sorted-first
    candidate (plain computation — consensus ties are handled separately)."""
    if not values:
        return ""
    counts = Counter(values)
    best = max(counts.values())
    return sorted(v for v, n in counts.items() if n == best)[0]


def _derived_tension_curve(scene_contracts: list[dict[str, Any]]) -> list[str]:
    """Dialogue/coverage-density derivation (used when no scene contract
    authored a TENSION_CURVE): per-frame score = primary-dialogue(0/1) +
    tight-coverage(0/1); 0→static, 1→rising, 2→peak; a score drop → falling."""
    curve: list[str] = []
    prev: Optional[int] = None
    for contract in scene_contracts:
        dialogue = contract.get("dialogue") if isinstance(contract.get("dialogue"), dict) else {}
        score = int(str(dialogue.get("coverage") or "") == "primary")
        score += int(_shot_type(contract) in _TIGHT_SHOT_TYPES)
        if prev is not None and score < prev:
            curve.append("falling")
        elif score >= 2:
            curve.append("peak")
        elif score == 1:
            curve.append("rising")
        else:
            curve.append("static")
        prev = score
    return curve


def compute_scene_theta(
    scene_contracts: list[dict[str, Any]],
    *,
    scene_contract: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Compute the four θ variables deterministically from the frame forms.

    - CUT_RHYTHM: shot-type run-length distribution (median + histogram);
    - AXIS_SIDE: camera-side majority per anchor from the
      ``camera_intent.position`` cardinals (+ overall majority);
    - TENSION_CURVE: the scene contract's authored per-frame enum list when
      valid (it owns the variable, rep_scene_contract.md), else derived from
      dialogue/coverage density;
    - COVERAGE_PATTERN: shot_type histogram + coverage classes.
    """
    shot_types = [_shot_type(c) or "unknown" for c in scene_contracts]
    runs = _run_lengths(shot_types)
    cut_rhythm: dict[str, Any] = {
        "median_run": round(float(statistics.median(runs)), 2) if runs else 0.0,
        "run_histogram": {str(k): v for k, v in sorted(Counter(runs).items())},
        "shots": len(shot_types),
    }

    per_anchor: dict[str, list[str]] = {}
    for contract in scene_contracts:
        parsed = _parse_cam_position(contract)
        if parsed:
            anchor, cardinal = parsed
            per_anchor.setdefault(anchor, []).append(cardinal)
    axis_side: dict[str, Any] = {
        "per_anchor": {anchor: _majority(sides) for anchor, sides in sorted(per_anchor.items())},
        "majority": _majority([s for sides in per_anchor.values() for s in sides]),
    }

    authored_curve = None
    if isinstance(scene_contract, dict):
        theta_home = scene_contract.get("theta")
        candidate = theta_home.get("TENSION_CURVE") if isinstance(theta_home, dict) else None
        if (
            isinstance(candidate, list)
            and len(candidate) == len(scene_contracts)
            and all(str(v) in TENSION_ENUM for v in candidate)
        ):
            authored_curve = [str(v) for v in candidate]
    tension_curve = authored_curve if authored_curve is not None else _derived_tension_curve(scene_contracts)

    classes = Counter(COVERAGE_CLASS.get(st, "other") for st in shot_types)
    coverage_pattern: dict[str, Any] = {
        "shot_types": {k: v for k, v in sorted(Counter(shot_types).items())},
        "classes": {k: v for k, v in sorted(classes.items())},
    }

    return {
        "CUT_RHYTHM": cut_rhythm,
        "AXIS_SIDE": axis_side,
        "TENSION_CURVE": tension_curve,
        "COVERAGE_PATTERN": coverage_pattern,
    }


THETA_SERIALIZED_MAX_CHARS = 600


def serialize_theta(theta: dict[str, Any]) -> str:
    """Compact single-line θ rendering (<600 chars) for round-2 chunk prompts."""
    cut = theta.get("CUT_RHYTHM") or {}
    runs = ",".join(f"{k}x{v}" for k, v in (cut.get("run_histogram") or {}).items())
    axis = theta.get("AXIS_SIDE") or {}
    anchors = " ".join(f"{a}→{s}" for a, s in (axis.get("per_anchor") or {}).items())
    cover = theta.get("COVERAGE_PATTERN") or {}
    shots = ",".join(f"{k}:{v}" for k, v in (cover.get("shot_types") or {}).items())
    classes = ",".join(f"{k}:{v}" for k, v in (cover.get("classes") or {}).items())
    consensus_bits = []
    if axis.get("consensus"):
        consensus_bits.append(f"axis_consensus={axis['consensus']}")
    if cut.get("consensus_median_run") is not None:
        consensus_bits.append(f"cut_consensus_median={cut['consensus_median_run']}")
    parts = [
        f"CUT_RHYTHM: median_run={cut.get('median_run', 0)} runs {runs or '-'}",
        f"AXIS_SIDE: {anchors or '-'} (majority {axis.get('majority') or '-'})",
        "TENSION_CURVE: " + (",".join(theta.get("TENSION_CURVE") or []) or "-"),
        f"COVERAGE_PATTERN: {shots or '-'} ({classes or '-'})",
    ]
    if consensus_bits:
        parts.append(" ".join(consensus_bits))
    text = "θ " + " | ".join(parts)
    if len(text) > THETA_SERIALIZED_MAX_CHARS:
        text = text[: THETA_SERIALIZED_MAX_CHARS - 1] + "…"
    return text


# ─── 4.2 Seam check (design lock §1.2, advisory) ─────────────────────────────

_EXEMPT_RELATIONS = frozenset({"new_setup", "coverage_break", "match_cut"})
_CONTINUITY_CLAIM_RELATIONS = frozenset({"angle_change", "distance_change", "focus_shift"})

_CHECK_NAMES = {
    1: "same_location",
    2: "cast_closure",
    3: "motion_budget_cast",
    4: "motion_budget_camera",
    5: "axis_continuity",
}


@dataclass
class SeamFinding:
    """One adjacent-pair verdict from the §1.2 decision table."""

    scene_id: str
    frame_id: str
    next_frame_id: str
    verdict: str                 # REACHABLE_EXTEND | REACHABLE_MOVE | CUT
    exempt: bool = False
    exemption: str = ""          # insert_shot|solo_single|partial_coverage|authored_cut|cross_scene
    failed_check: int = 0        # 1..5 (0 = none failed)
    check_name: str = ""
    detail: str = ""
    violation: bool = False      # CUT against an authored continuity claim
    authored_relation: str = ""  # N+1's prior_frame_relation

    def to_dict(self) -> dict[str, Any]:
        return {
            "scene_id": self.scene_id,
            "pair": f"{self.frame_id} -> {self.next_frame_id}",
            "verdict": self.verdict,
            "exempt": self.exempt,
            "exemption": self.exemption,
            "failed_check": self.failed_check,
            "check_name": self.check_name,
            "detail": self.detail,
            "violation": self.violation,
            "authored_relation": self.authored_relation,
        }


def _seam_exemption(prev: dict[str, Any], nxt: dict[str, Any]) -> str:
    """Design lock §1.2 exemptions (checked first, in table order); the
    returned label is empty when the pair enters the decision table."""
    sv = nxt.get("shot_variation") if isinstance(nxt.get("shot_variation"), dict) else {}
    if str(sv.get("shot_type") or "") == "prop_insert" or str(sv.get("target_focus") or "") == "prop":
        return "insert_shot"
    intent = nxt.get("camera_intent") if isinstance(nxt.get("camera_intent"), dict) else {}
    if bool(intent.get("solo")):
        return "solo_single"
    partial = sv.get("partial_subjects")
    if isinstance(partial, list) and partial and _cast_ids(nxt) <= _cast_ids(prev):
        return "partial_coverage"
    if _prior_relation(nxt) in _EXEMPT_RELATIONS:
        return "authored_cut"
    return ""


def _cast_world_positions(
    contract: dict[str, Any],
    solved: Optional[dict[str, Any]],
    bounds: Optional[dict[str, Any]],
) -> dict[str, tuple[float, float]]:
    """Per-cast world positions in metres: authored bundle coords (normalized,
    zone-aware) overridden by the post-solve placements when available."""
    half_w, half_d = _half_extents(bounds)
    zones = (bounds or {}).get("zones") or {}
    out: dict[str, tuple[float, float]] = {}
    for bundle in contract.get("cast_bundles") or []:
        if not isinstance(bundle, dict):
            continue
        cid = str(bundle.get("cast_id") or "").strip()
        fields = _bundle_fields(bundle)
        x, z = _as_float(fields.get("x")), _as_float(fields.get("z"))
        if not cid or x is None or z is None:
            continue
        zone = zones.get(str(fields.get("zone") or "").strip())
        if zone:
            out[cid] = (zone["x"] + x * zone["half_w"], zone["z"] - z * zone["half_d"])
        else:
            out[cid] = (x * half_w, z * half_d)
    for placement in (solved or {}).get("placements") or []:
        if not isinstance(placement, dict):
            continue
        eid = str(placement.get("entity_id") or "").strip()
        x, z = _as_float(placement.get("x")), _as_float(placement.get("z"))
        if eid.startswith("cast_") and x is not None and z is not None:
            out[eid] = (x * half_w, z * half_d)
    return out


def _camera_state(
    contract: dict[str, Any],
    solved: Optional[dict[str, Any]],
    bounds: Optional[dict[str, Any]],
) -> tuple[Optional[tuple[float, float]], str]:
    """(world position | None, cardinal facing) of the frame's camera from the
    refreshed solve; focus-mode cameras orbit a subject and expose no literal
    position (position part of check 4 is then skipped — advisory-first)."""
    half_w, half_d = _half_extents(bounds)
    pos: Optional[tuple[float, float]] = None
    facing = ""
    camera = (solved or {}).get("camera")
    if isinstance(camera, dict):
        facing = str(camera.get("facing") or "").strip().lower()
        if str(camera.get("mode") or "") in ("global", "rig"):
            x, z = _as_float(camera.get("x")), _as_float(camera.get("z"))
            if x is not None and z is not None:
                pos = (x * half_w, z * half_d)
    if not facing:
        intent = contract.get("camera_intent") if isinstance(contract.get("camera_intent"), dict) else {}
        facing = str(intent.get("facing") or "").strip().lower()
    return pos, facing


def _check_seam_pair(
    scene_id: str,
    prev: dict[str, Any],
    nxt: dict[str, Any],
    *,
    bounds: Optional[dict[str, Any]],
    solved_intents: dict[str, Any],
    location_by_frame: dict[str, str],
) -> SeamFinding:
    prev_id, next_id = _frame_id(prev), _frame_id(nxt)
    authored_relation = _prior_relation(nxt)
    finding = SeamFinding(
        scene_id=scene_id, frame_id=prev_id, next_frame_id=next_id,
        verdict="CUT", authored_relation=authored_relation,
    )

    # Exemptions first — the cut is by design, no negotiation.
    exemption = _seam_exemption(prev, nxt)
    if exemption:
        finding.exempt = True
        finding.exemption = exemption
        finding.detail = f"pair exempt from seam negotiation ({exemption})"
        return finding

    duration = _suggested_duration(prev)
    prev_solved = solved_intents.get(prev_id)
    next_solved = solved_intents.get(next_id)
    cam_prev, facing_prev = _camera_state(prev, prev_solved, bounds)
    cam_next, facing_next = _camera_state(nxt, next_solved, bounds)
    cam_disp: Optional[float] = None
    if cam_prev is not None and cam_next is not None:
        cam_disp = math.hypot(cam_next[0] - cam_prev[0], cam_next[1] - cam_prev[1])

    def _cut(check: int, detail: str) -> SeamFinding:
        finding.failed_check = check
        finding.check_name = _CHECK_NAMES[check]
        finding.detail = detail
        finding.violation = authored_relation in _CONTINUITY_CLAIM_RELATIONS
        return finding

    # 1 — same location.
    loc_prev = str(location_by_frame.get(prev_id) or "")
    loc_next = str(location_by_frame.get(next_id) or "")
    if loc_prev != loc_next:
        return _cut(1, f"location changes {loc_prev!r} -> {loc_next!r}")

    # 2 — cast closure (entrances named in N.video_resolve_text count;
    # framing-aware vanish: only a WIDE next frame demands the full population).
    cast_prev, cast_next = _cast_ids(prev), _cast_ids(nxt)
    resolve_text = str(prev.get("video_resolve_text") or prev.get("transition_action") or "")
    entered = {
        cid for cid in (cast_next - cast_prev)
        if _mentions(resolve_text, cid) or _mentions(resolve_text, cid.removeprefix("cast_"))
    }
    unexplained_new = cast_next - cast_prev - entered
    if unexplained_new:
        return _cut(2, "cast appear without a named entrance: " + ", ".join(sorted(unexplained_new)))
    vanished = cast_prev - cast_next
    if vanished and COVERAGE_CLASS.get(_shot_type(nxt), "other") == "wide":
        unexplained_gone = {
            cid for cid in vanished
            if not (_mentions(resolve_text, cid) or _mentions(resolve_text, cid.removeprefix("cast_")))
        }
        if unexplained_gone:
            return _cut(2, "cast vanish unexplained from wide coverage: " + ", ".join(sorted(unexplained_gone)))

    # 3 — motion budget (cast): |Δx| + |Δz| ≤ V_CAST × duration(N).
    budget_cast = seam_cast_speed() * duration
    pos_prev = _cast_world_positions(prev, prev_solved, bounds)
    pos_next = _cast_world_positions(nxt, next_solved, bounds)
    for cid in sorted(cast_prev & cast_next):
        if cid not in pos_prev or cid not in pos_next:
            continue
        manhattan = abs(pos_next[cid][0] - pos_prev[cid][0]) + abs(pos_next[cid][1] - pos_prev[cid][1])
        if manhattan > budget_cast:
            return _cut(3, f"{cid} moves {manhattan:.1f}m > {budget_cast:.1f}m budget ({duration:.0f}s)")

    # 4 — motion budget (camera): displacement + orientation vs V_CAM / 90°/s.
    budget_cam = seam_cam_speed() * duration
    if cam_disp is not None and cam_disp > budget_cam:
        return _cut(4, f"camera moves {cam_disp:.1f}m > {budget_cam:.1f}m budget ({duration:.0f}s)")
    if facing_prev in _CARDINAL_DEG and facing_next in _CARDINAL_DEG:
        delta = abs(_CARDINAL_DEG[facing_next] - _CARDINAL_DEG[facing_prev])
        delta = min(delta, 360.0 - delta)
        if delta > CAM_TURN_DEG_PER_S * duration:
            return _cut(4, f"camera turns {delta:.0f}° > {CAM_TURN_DEG_PER_S * duration:.0f}° budget")

    # 5 — axis continuity: same cardinal side of the shared anchor, unless the
    # (within-budget) camera move of check 4 crosses on-screen.
    parsed_prev, parsed_next = _parse_cam_position(prev), _parse_cam_position(nxt)
    if parsed_prev and parsed_next and parsed_prev[0] == parsed_next[0]:
        if _OPPOSITE_CARDINAL.get(parsed_prev[1]) == parsed_next[1]:
            continuous_move = cam_disp is not None and cam_disp > CAM_STATIC_EPS_M
            if not continuous_move:
                return _cut(5, (
                    f"camera flips across the axis of {parsed_prev[0]} "
                    f"({parsed_prev[1]} -> {parsed_next[1]}) without an on-screen move"
                ))

    # All five pass: extend when the camera is (or reads) static, else move.
    finding.verdict = (
        "REACHABLE_MOVE" if (cam_disp is not None and cam_disp > CAM_STATIC_EPS_M)
        else "REACHABLE_EXTEND"
    )
    finding.detail = (
        f"camera displacement {cam_disp:.2f}m" if cam_disp is not None
        else "camera displacement unavailable (treated static)"
    )
    return finding


def check_seams(
    scene_contracts: list[dict[str, Any]],
    next_scene_first: Optional[dict[str, Any]] = None,
    *,
    scene_id: str = "",
    scene_bounds: Optional[dict[str, Any]] = None,
    solved_intents: Optional[dict[str, Any]] = None,
    location_by_frame: Optional[dict[str, str]] = None,
) -> list[SeamFinding]:
    """Evaluate the §1.2 decision table for every adjacent pair in the scene.

    ADVISORY: findings are returned for logging/persistence, never enforced
    (promotion to blocking is Stage 5.3). ``next_scene_first`` adds the
    scene-boundary pair, which is ALWAYS a cut by design (scene-hermetic,
    §1.2/§1.4) — recorded exempt, never a violation.
    """
    solved = solved_intents or {}
    locations = location_by_frame or {}
    findings: list[SeamFinding] = []
    for prev, nxt in zip(scene_contracts, scene_contracts[1:]):
        findings.append(_check_seam_pair(
            scene_id, prev, nxt,
            bounds=scene_bounds, solved_intents=solved, location_by_frame=locations,
        ))
    if next_scene_first is not None and scene_contracts:
        findings.append(SeamFinding(
            scene_id=scene_id,
            frame_id=_frame_id(scene_contracts[-1]),
            next_frame_id=_frame_id(next_scene_first),
            verdict="CUT", exempt=True, exemption="cross_scene",
            detail="cross-scene pairs are always cuts (scene-hermetic)",
            authored_relation=_prior_relation(next_scene_first),
        ))
    return findings


# ─── 4.2 Sensitivity routing + consensus ────────────────────────────────────


def _route_target(target: str, frame_ids: list[str]) -> tuple[str, str, str]:
    """Classify a ``communication_target`` → (route, key, section).

    route ∈ ``frame`` (key = in-scene frame id) | ``theta`` (key = VAR) |
    ``next_frame`` | ``anchor`` (cross-scene / off-scene frame id) |
    ``ledger`` (no routing — stays where today's consumers read it)."""
    target = str(target or "").strip()
    if not target or target.lower() in ("scene", "ledger"):
        return "ledger", "", ""
    if target.lower() == "next_frame":
        return "next_frame", "", ""
    head, _, section = target.partition(".")
    if head == "scene" and section:
        return "theta", section, ""
    if head in frame_ids:
        return "frame", head, section
    if _FRAME_ID_RE.match(head):
        return "anchor", head, section
    return "ledger", "", ""


def route_sensitivities(
    scene_id: str,
    contracts: list[dict[str, Any]],
    theta: dict[str, Any],
    *,
    scene_contract: Optional[dict[str, Any]] = None,
    consensus_log: Optional[list[dict[str, Any]]] = None,
    round_index: int = 1,
) -> tuple[int, list[dict[str, Any]]]:
    """Route every contract's ``field_sensitivities`` to its addressee.

    - ``next_frame`` / in-scene ``f_id`` / ``f_id.section`` → the addressee
      contract's ``incoming_sensitivities`` inbox (contracts mutate IN PLACE);
    - cross-scene targets (incl. ``next_frame`` off the scene's last frame) →
      the scene contract's anchor section (§1.4 scene-hermetic policy);
    - ``scene.VAR`` where VAR is a θ name → folds into θ (numeric deltas are
      consensus inputs; text is recorded alongside θ in ``theta['notes']``);
    - anything else stays in the ledger untouched.

    Returns ``(routed_count, anchor_sensitivities)``.
    """
    frame_ids = [_frame_id(c) for c in contracts]
    by_id = {fid: c for fid, c in zip(frame_ids, contracts)}
    next_of = {fid: frame_ids[i + 1] if i + 1 < len(frame_ids) else "" for i, fid in enumerate(frame_ids)}
    proposals: dict[str, dict[str, list[Any]]] = {}
    anchors: list[dict[str, Any]] = []
    routed = 0

    for contract in contracts:
        source_id = _frame_id(contract)
        for item in contract.get("field_sensitivities") or []:
            if not isinstance(item, dict):
                continue
            route, key, section = _route_target(str(item.get("communication_target") or ""), frame_ids)
            if route == "next_frame":
                nxt = next_of.get(source_id, "")
                route, key = ("frame", nxt) if nxt else ("anchor", "next_scene")
            if route == "frame":
                inbox = by_id[key].setdefault("incoming_sensitivities", [])
                inbox.append({**item, "from_frame": source_id, "section": section})
                routed += 1
            elif route == "anchor":
                anchors.append({**item, "from_frame": source_id, "target": key, "section": section})
                routed += 1
            elif route == "theta":
                var = key
                delta = str(item.get("predicted_delta") or "").strip()
                numeric = _as_float(delta)
                bucket = proposals.setdefault(var, {"numeric": [], "text": []})
                if var in THETA_VARS and numeric is not None:
                    bucket["numeric"].append(numeric)
                else:
                    bucket["text"].append(delta)
                routed += 1

    if anchors and isinstance(scene_contract, dict):
        section_home = scene_contract.setdefault("cross_scene_anchors", {})
        if isinstance(section_home, dict):
            section_home.setdefault("outgoing_sensitivities", []).extend(anchors)

    _resolve_consensus(theta, proposals, consensus_log if consensus_log is not None else [], round_index)
    return routed, anchors


def _resolve_consensus(
    theta: dict[str, Any],
    proposals: dict[str, dict[str, list[Any]]],
    consensus_log: list[dict[str, Any]],
    round_index: int,
) -> None:
    """Consensus on conflicted shared scalars (plan §2 M3): median for
    numeric, majority for enums, ties keep the round-N-1 (computed) value.
    Every resolution is logged. Text deltas record alongside θ as notes."""
    for var, bucket in sorted(proposals.items()):
        numeric, text = bucket["numeric"], bucket["text"]
        if var == "AXIS_SIDE":
            enums = [t.lower() for t in text if t.lower() in _CARDINAL_DEG]
            stray = [t for t in text if t.lower() not in _CARDINAL_DEG]
            if enums:
                baseline = str((theta.get("AXIS_SIDE") or {}).get("majority") or "")
                counts = Counter(enums)
                best = max(counts.values())
                winners = sorted(v for v, n in counts.items() if n == best)
                tie = len(winners) > 1
                resolved = baseline if tie else winners[0]
                theta.setdefault("AXIS_SIDE", {})["consensus"] = resolved
                consensus_log.append({
                    "variable": "AXIS_SIDE", "rule": "majority", "round": round_index,
                    "proposals": enums, "baseline": baseline,
                    "resolved": resolved, "tie": tie,
                })
            text = stray
        elif var == "CUT_RHYTHM" and numeric:
            baseline = (theta.get("CUT_RHYTHM") or {}).get("median_run")
            resolved = round(float(statistics.median(numeric)), 2)
            theta.setdefault("CUT_RHYTHM", {})["consensus_median_run"] = resolved
            consensus_log.append({
                "variable": "CUT_RHYTHM", "rule": "median", "round": round_index,
                "proposals": numeric, "baseline": baseline,
                "resolved": resolved, "tie": False,
            })
            numeric = []
        leftovers = [str(n) for n in numeric] + [t for t in text if t]
        if leftovers:
            theta.setdefault("notes", {}).setdefault(var, []).extend(leftovers)


# ─── Barrier orchestration ───────────────────────────────────────────────────


@dataclass
class BarrierResult:
    """Everything one scene's barrier pass produced (pure data, persistable)."""

    scene_id: str
    contracts: list[dict[str, Any]]
    theta: dict[str, Any]
    seam_findings: list[SeamFinding]
    consensus_log: list[dict[str, Any]]
    fill_log: list[dict[str, Any]]           # kind ∈ {"snap", "fill"}
    anchor_sensitivities: list[dict[str, Any]] = field(default_factory=list)
    routed_count: int = 0


def run_barrier(
    scene_id: str,
    contracts: list[dict[str, Any]],
    *,
    scene_contract: Optional[dict[str, Any]] = None,
    round_index: int = 1,
    scene_bounds: Optional[dict[str, Any]] = None,
    solve_fn: Optional[Callable[[dict[str, Any]], Optional[dict[str, Any]]]] = None,
    solved_intents: Optional[dict[str, Any]] = None,
    next_scene_first: Optional[dict[str, Any]] = None,
    location_by_frame: Optional[dict[str, str]] = None,
    apply_fill: Optional[ApplyFill] = None,
) -> BarrierResult:
    """Run one scene's deterministic REP barrier over its assembled contracts.

    Pure-ish: NO LLM calls anywhere; deterministic given its inputs (the
    optional ``solve_fn`` must itself be deterministic — phase2 passes the
    existing ``_cold_place_from_contract`` engine entry). Input contracts are
    deep-copied; the returned copies carry the snaps, fills, and
    ``incoming_sensitivities`` inboxes. Order (workflow §4.1/§4.2): wall-snap →
    deterministic fills → engine re-solve → θ → sensitivity routing/consensus →
    seam check (advisory).
    """
    contracts = [copy.deepcopy(c) for c in contracts]
    fill_log: list[dict[str, Any]] = []

    # 4.1 — wall-snap + deterministic fills.
    for contract in contracts:
        fill_log.extend(snap_coordinates(contract, scene_bounds))
    for contract in contracts:
        fill_log.extend(apply_deterministic_fills(contract, apply_fill=apply_fill))

    # 4.1 — engine re-solve (spatial Agg): refresh derived geometry BEFORE θ.
    solved: dict[str, Any] = dict(solved_intents or {})
    if solve_fn is not None:
        for contract in contracts:
            intent = solve_fn(contract)
            if isinstance(intent, dict):
                solved[_frame_id(contract)] = intent

    # 4.2 — scene θ (deterministic v1).
    theta = compute_scene_theta(contracts, scene_contract=scene_contract)

    # 4.2 — sensitivity routing + consensus.
    consensus_log: list[dict[str, Any]] = []
    routed, anchors = route_sensitivities(
        scene_id, contracts, theta,
        scene_contract=scene_contract, consensus_log=consensus_log, round_index=round_index,
    )

    # 4.2 — seam check (advisory-first; enforcement ladder is Stage 5.3).
    seam_findings = check_seams(
        contracts, next_scene_first,
        scene_id=scene_id, scene_bounds=scene_bounds,
        solved_intents=solved, location_by_frame=location_by_frame,
    )

    snaps = sum(1 for e in fill_log if e["kind"] == "snap")
    fills = sum(1 for e in fill_log if e["kind"] == "fill")
    cuts = sum(1 for f in seam_findings if f.verdict == "CUT" and not f.exempt)
    violations = sum(1 for f in seam_findings if f.violation)
    logger.info(
        "rep_barrier complete: scene=%s round=%d frames=%d snaps=%d fills=%d "
        "sens_routed=%d consensus=%d seam_cuts=%d seam_violations=%d",
        scene_id, round_index, len(contracts), snaps, fills,
        routed, len(consensus_log), cuts, violations,
    )
    return BarrierResult(
        scene_id=scene_id,
        contracts=contracts,
        theta=theta,
        seam_findings=seam_findings,
        consensus_log=consensus_log,
        fill_log=fill_log,
        anchor_sensitivities=anchors,
        routed_count=routed,
    )


__all__ = [
    "ENV_SEAM_CAST_SPEED", "ENV_SEAM_CAM_SPEED",
    "DEFAULT_SEAM_CAST_SPEED", "DEFAULT_SEAM_CAM_SPEED",
    "CAM_TURN_DEG_PER_S", "CAM_STATIC_EPS_M",
    "seam_cast_speed", "seam_cam_speed",
    "THETA_VARS", "TENSION_ENUM", "COVERAGE_CLASS",
    "scene_bounds_from_floorplan", "snap_coordinates",
    "DESTINATION_FILL_SOURCES", "DESTINATION_FILL_DEFAULTS", "apply_deterministic_fills",
    "compute_scene_theta", "serialize_theta", "THETA_SERIALIZED_MAX_CHARS",
    "SeamFinding", "check_seams",
    "route_sensitivities",
    "BarrierResult", "run_barrier",
]
