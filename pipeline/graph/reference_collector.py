"""
Reference Image Collector — Single source of truth for frame reference images.
===============================================================================

Centralizes resolution and validation of reference images needed for frame
generation. Replaces ad-hoc path construction scattered across prompt_assembler
and other modules.

Reference priority order within FrameReferences:
  previous_frame(1) → cast(≤5) → location(1) → props(≤3)
  Total cap: 10 images
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from .api import (
    get_frame_cast_records,
    get_frame_prop_records,
)
from .schema import CastFrameRole, FrameCastVisible, NarrativeGraph
from .schema_support import CAST_DEFAULT_AGE_TAG, resolve_cast_state_tag
from .store import GraphStore
from core.telemetry import current_run_id
from media.paths import (
    cast_variant_path,
    location_grid_provenance_path,
    location_variant_path,
)

logger = logging.getLogger("graph.reference_collector")

_CAST_MAX = 5
_PROP_MAX = 3

# Vertical camera facings have no cardinal location cell. Rather than always
# jumping to the fixed north-first default order, remember the most recently
# SERVED horizontal cardinal per (project, location) this run so an overhead/low
# frame stays in the scene's prevailing view. Module-level because collectors
# are constructed per call (prompt_assembler builds one per frame).
_HORIZONTAL_CARDINALS = ("north", "east", "west", "south")
_VERTICAL_FACINGS = {"above", "low"}
_LAST_SERVED_CARDINAL: dict[tuple[str, str], str] = {}
# Shot-spectrum fallbacks when the preferred cell is missing (eye mid first).
_SPECTRUM_FALLBACK_ORDER = (
    "mid_eye",
    "wide_eye",
    "close_eye",
    "mid_high",
    "mid_low",
    "wide_high",
    "wide_low",
    "close_high",
    "close_low",
)

# Harness/strict mode: when set, the silent-degrade location-reference paths
# (grid composite, default cardinal, bare primary) RAISE instead of returning,
# so a traced run fails loudly at the exact frame that lost directional
# grounding. Production leaves this unset — fallbacks stay fail-safe but are
# now logged at WARNING either way.
_STRICT_ENV = "MORPHEUSWIRE_DIRECTIONAL_STRICT"


def _directional_strict() -> bool:
    return os.getenv(_STRICT_ENV, "").strip().lower() in {"1", "true", "yes", "on"}


class DirectionalDegradeError(RuntimeError):
    """A frame's location reference degraded below a direction-targeted cell
    while MORPHEUSWIRE_DIRECTIONAL_STRICT was set."""


def _reference_path_text(path: str | Path) -> str:
    return str(path or "").replace("\\", "/").lstrip("/")


def _path_basename_matches_id(path: str | Path, entity_id: str) -> bool:
    if not entity_id:
        return True
    stem = Path(_reference_path_text(path)).stem
    return stem == entity_id or stem.startswith(f"{entity_id}_")


def _is_cast_state_reference_path(path: str | Path, cast_id: str = "") -> bool:
    text = _reference_path_text(path)
    return (
        ("cast/variants/" in text or "cast/states/" in text)
        and "cast/composites/" not in text
        and _path_basename_matches_id(path, cast_id)
    )


def _dedupe_text(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        text = str(value or "").strip()
        if not text or text in seen:
            continue
        seen.add(text)
        result.append(text)
    return result


def _cast_reference_state_tag(cast_state: Any | None, explicit_state_tag: str = "") -> str:
    if explicit_state_tag:
        return _state_token(explicit_state_tag)
    if cast_state is None:
        return "base"
    return _state_token(
        resolve_cast_state_tag(
            str(getattr(cast_state, "active_state_tag", "") or ""),
            str(getattr(cast_state, "state", "") or ""),
        )
        or getattr(cast_state, "clothing_state", "")
    )


def _cast_reference_age_tags(cast: Any | None, cast_state: Any | None, explicit_age_tag: str = "") -> list[str]:
    return _dedupe_text([
        explicit_age_tag,
        str(getattr(cast_state, "active_age", "") or "") if cast_state is not None else "",
        str(getattr(cast, "age", "") or "") if cast is not None else "",
        CAST_DEFAULT_AGE_TAG,
    ])


def _path_exists_under_project(project_dir: str | Path | None, rel_path: str) -> bool:
    if not rel_path:
        return False
    if project_dir is None:
        return False
    path = Path(rel_path)
    if not path.is_absolute():
        path = Path(project_dir) / path
    return path.exists()


def _cast_variant_candidates(cast_id: str, state_tag: str, age_tag: str) -> list[str]:
    if not cast_id or not state_tag:
        return []
    return [
        cast_variant_path(cast_id, state_tag, suffix, age_tag=age_tag)
        for suffix in (".png", ".jpg", ".jpeg", ".webp")
    ]


def resolve_cast_state_reference_path(
    cast: Any | None,
    cast_state: Any | None = None,
    *,
    prompt_media_path: str = "",
    state_tag: str = "",
    age_tag: str = "",
    project_dir: str | Path | None = None,
) -> str:
    """Resolve the direct cast-state reference image for one frame appearance.

    Frame references must target the state image addressed by the frame's
    active state tag. Identity composites and stitched/group sheets are source
    assets only; they are deliberately not returned here.
    """
    cast_id = str(
        getattr(cast_state, "cast_id", "")
        or getattr(cast, "cast_id", "")
        or ""
    ).strip()

    resolved_state_tag = _cast_reference_state_tag(cast_state, state_tag)
    age_tags = _cast_reference_age_tags(cast, cast_state, age_tag)

    for age in age_tags:
        age_variant = (getattr(cast, "age_variants", None) or {}).get(age) if cast is not None else None
        variant = (getattr(age_variant, "states", None) or {}).get(resolved_state_tag) if age_variant is not None else None
        for value in (
            getattr(variant, "media_path", None) if variant is not None else None,
            getattr(variant, "image_path", None) if variant is not None else None,
        ):
            text = str(value or "").strip()
            if text and _is_cast_state_reference_path(text, cast_id):
                return text

        for candidate in _cast_variant_candidates(
            cast_id,
            resolved_state_tag,
            "" if age == CAST_DEFAULT_AGE_TAG else age,
        ):
            if _path_exists_under_project(project_dir, candidate):
                return candidate

    variant = (getattr(cast, "state_variants", None) or {}).get(resolved_state_tag) if cast is not None else None
    for value in (
        getattr(variant, "media_path", None) if variant is not None else None,
        getattr(variant, "image_path", None) if variant is not None else None,
    ):
        text = str(value or "").strip()
        if text and _is_cast_state_reference_path(text, cast_id):
            return text

    for candidate in _cast_variant_candidates(cast_id, resolved_state_tag, ""):
        if _path_exists_under_project(project_dir, candidate):
            return candidate

    for value in (
        getattr(cast_state, "media_path", None) if cast_state is not None else None,
        prompt_media_path,
    ):
        text = str(value or "").strip()
        if text and _is_cast_state_reference_path(text, cast_id):
            return text

    # FALLBACK: a declared state with no rendered variant image used to
    # return "" here — the cast then shipped into frame generation with NO
    # identity reference at all (worse than the wrong outfit). Fall back to
    # the base-state image (still a state image, honoring the no-composites
    # contract above) and say so loudly.
    if resolved_state_tag and resolved_state_tag != "base":
        base_path = resolve_cast_state_reference_path(
            cast,
            None,
            state_tag="base",
            age_tag=age_tag,
            project_dir=project_dir,
        )
        if base_path:
            logger.warning(
                "cast_state_variant_missing_fallback cast=%s state=%s age=%s -> base state image",
                cast_id,
                resolved_state_tag,
                age_tag or "default",
            )
            return base_path
    if cast_id:
        logger.warning(
            "cast_state_reference_unresolved cast=%s state=%s age=%s — no state image on disk",
            cast_id,
            resolved_state_tag,
            age_tag or "default",
        )
    return ""


def _is_prop_state_reference_path(path: str | Path, prop_id: str = "") -> bool:
    text = _reference_path_text(path)
    return (
        ("props/variants/" in text or "props/generated/" in text)
        and _path_basename_matches_id(path, prop_id)
    )


def _is_sublocation_reference_path(path: str | Path, location_id: str) -> bool:
    text = _reference_path_text(path)
    return (
        ("locations/primary/" in text or "locations/variants/" in text)
        and _path_basename_matches_id(path, location_id)
    )


def _normalize_pose_token(value: str) -> str:
    return (
        (value or "")
        .strip()
        .lower()
        .replace("-", "_")
        .replace(" ", "_")
    )


def _sequence_number(frame_id: str) -> Optional[int]:
    try:
        return int(str(frame_id).split("_")[-1])
    except (TypeError, ValueError):
        return None


def _state_token(value: object) -> str:
    token = str(value or "").strip()
    return token or "base"


def _state_key(value: object) -> str:
    return _state_token(value).lower().replace("-", "_").replace(" ", "_")


def _new_cast_bible(*, run_id: str = "", sequence_id: str = "") -> dict[str, Any]:
    return {
        "characters": {},
        "locations": {},
        "version": datetime.now(timezone.utc).isoformat(),
        "run_id": run_id or None,
        "sequence_id": sequence_id or None,
    }


def _new_character_sheet(
    character_id: str,
    *,
    name: str = "",
    description: str = "",
    appearance_notes: dict[str, str] | None = None,
) -> dict[str, Any]:
    return {
        "character_id": character_id,
        "name": name or character_id,
        "description": description,
        "current_pose": {
            "pose": "standing_neutral",
            "modifiers": [],
            "frame_id": None,
            "last_seen_frame": None,
            "confidence": 1.0,
        },
        "pose_history": [],
        "frame_poses": {},
        "appearance_notes": dict(appearance_notes or {}),
    }


def _pose_frame_sequence(pose: dict[str, Any] | None) -> int:
    if not pose:
        return -1
    seq = _sequence_number(str(pose.get("frame_id") or ""))
    return seq if seq is not None else -1


def _pose_for_frame(sheet: dict[str, Any], frame_id: str) -> dict[str, Any] | None:
    frame_poses = sheet.get("frame_poses") or {}
    exact = frame_poses.get(frame_id)
    if isinstance(exact, dict):
        return exact

    target_seq = _sequence_number(frame_id)
    if target_seq is None:
        current = sheet.get("current_pose")
        return current if isinstance(current, dict) else None

    candidates: list[dict[str, Any]] = []
    for pose in frame_poses.values():
        if isinstance(pose, dict) and _pose_frame_sequence(pose) <= target_seq:
            candidates.append(pose)
    for pose in sheet.get("pose_history") or []:
        if isinstance(pose, dict) and _pose_frame_sequence(pose) <= target_seq:
            candidates.append(pose)
    current = sheet.get("current_pose")
    if isinstance(current, dict) and 0 <= _pose_frame_sequence(current) <= target_seq:
        candidates.append(current)

    if not candidates:
        return current if isinstance(current, dict) else None
    return max(candidates, key=_pose_frame_sequence)


def pose_state_from_cast_state(
    cast_state: FrameCastVisible,
    *,
    frame_id: str = "",
    sequence_index: Optional[int] = None,
    frame_text: str = "",
) -> dict[str, Any]:
    """Canonicalize a cast frame state into a prompt-safe pose lock."""
    frame_text_norm = _normalize_pose_token(frame_text)
    inferred_posture = ""
    if any(token in frame_text_norm for token in ("sitting", "sits", "seated")):
        inferred_posture = "sitting"
    elif any(token in frame_text_norm for token in ("crouching", "crouches", "crouched")):
        inferred_posture = "crouching"
    elif any(token in frame_text_norm for token in ("kneeling", "kneels", "kneel")):
        inferred_posture = "kneeling"
    elif any(token in frame_text_norm for token in ("lying", "lies", "laying")):
        inferred_posture = "lying"
    elif any(token in frame_text_norm for token in ("running", "runs", "sprinting", "sprints")):
        inferred_posture = "running"
    elif any(token in frame_text_norm for token in ("walking", "walks", "strides", "mid_stride")):
        inferred_posture = "walking"
    elif any(token in frame_text_norm for token in ("leaning", "leans", "leaned")):
        inferred_posture = "leaning"

    posture = getattr(cast_state.posture, "value", cast_state.posture) or inferred_posture or "standing"
    posture_token = _normalize_pose_token(str(posture)) or "standing"
    facing = _normalize_pose_token(cast_state.facing_direction or "")
    if not facing:
        if "profile_left" in frame_text_norm:
            facing = "profile_left"
        elif "profile_right" in frame_text_norm:
            facing = "profile_right"
    action = _normalize_pose_token(cast_state.action or "")
    if not action:
        if "supine" in frame_text_norm:
            action = "lying_supine"
        elif "prone" in frame_text_norm:
            action = "lying_prone"

    pose_parts = [posture_token]
    if posture_token == "lying":
        if "supine" in action:
            pose_parts.append("supine")
        elif "prone" in action:
            pose_parts.append("prone")
    if facing:
        pose_parts.append(facing)
    elif posture_token == "standing":
        pose_parts.append("neutral")

    # Resolve the state from whichever carrier holds it; reading
    # active_state_tag alone misses the manifest `/:cast_visible` path that
    # authors into `state`, which would drop the state from the reference
    # modifiers while the prompt/variant paths still apply it.
    resolved_state_tag = resolve_cast_state_tag(
        cast_state.active_state_tag, getattr(cast_state, "state", "")
    )
    modifiers: list[str] = []
    for key, value in (
        ("action", cast_state.action),
        ("screen_position", cast_state.screen_position),
        ("spatial_position", cast_state.spatial_position),
        ("facing_direction", cast_state.facing_direction),
        ("eye_direction", cast_state.eye_direction),
        ("looking_at", cast_state.looking_at),
        ("emotion", cast_state.emotion),
        ("movement", getattr(cast_state, "movement", None)),
        ("acting_cue", getattr(cast_state, "acting_cue", None)),
        ("voice_quality", getattr(cast_state, "voice_quality", None)),
        ("state_tag", resolved_state_tag if resolved_state_tag != "base" else ""),
        ("clothing_state", cast_state.clothing_state if cast_state.clothing_state != "base" else ""),
    ):
        if value:
            modifiers.append(f"{key}:{value}")

    confidence = 0.55
    if cast_state.posture:
        confidence += 0.15
    if cast_state.facing_direction:
        confidence += 0.1
    if cast_state.action:
        confidence += 0.1
    if cast_state.screen_position or cast_state.spatial_position:
        confidence += 0.05
    if cast_state.looking_at or cast_state.eye_direction:
        confidence += 0.05

    resolved_frame_id = frame_id or cast_state.frame_id
    return {
        "pose": "_".join(part for part in pose_parts if part),
        "modifiers": modifiers,
        "frame_id": resolved_frame_id or None,
        "last_seen_frame": sequence_index if sequence_index is not None else _sequence_number(resolved_frame_id),
        "confidence": min(confidence, 1.0),
    }


def cast_bible_snapshot_for_frame(
    bible: Optional[dict[str, Any]],
    graph: NarrativeGraph,
    frame_id: str,
    cast_ids: list[str] | None = None,
) -> Optional[dict]:
    """Return a minimal per-frame snapshot for prompt assembly and manifests."""
    if bible is None:
        return None

    visible_cast_ids = cast_ids or [
        state.cast_id
        for state in get_frame_cast_records(graph, frame_id)
        if getattr(getattr(state, "frame_role", None), "value", getattr(state, "frame_role", None)) != "referenced"
    ]

    characters: list[dict] = []
    for cast_id in visible_cast_ids:
        sheet = (bible.get("characters") or {}).get(cast_id)
        if sheet is None:
            continue
        pose = _pose_for_frame(sheet, frame_id)
        if pose is None:
            continue
        target_sequence = _sequence_number(frame_id) or -1
        recent_candidates = [
            state
            for state in list(sheet.get("pose_history") or []) + list((sheet.get("frame_poses") or {}).values())
            if (
                isinstance(state, dict)
                and state.get("frame_id")
                and (seq := _sequence_number(state.get("frame_id"))) is not None
                and seq <= target_sequence
                and state.get("frame_id") != frame_id
            )
        ]
        recent_candidates.sort(
            key=lambda state: _sequence_number(state.get("frame_id")) or -1
        )
        recent_history = [dict(state) for state in recent_candidates[-3:]]
        characters.append(
            {
                "character_id": sheet.get("character_id", cast_id),
                "name": sheet.get("name", cast_id),
                "description": sheet.get("description", ""),
                "pose": dict(pose),
                "recent_pose_history": recent_history,
                "appearance_notes": dict(sheet.get("appearance_notes") or {}),
            }
        )

    if not characters:
        return None

    return {
        "version": bible.get("version"),
        "run_id": bible.get("run_id"),
        "sequence_id": bible.get("sequence_id"),
        "frame_id": frame_id,
        "characters": characters,
    }


# ═══════════════════════════════════════════════════════════════════════════════
# DATA CONTRACT
# ═══════════════════════════════════════════════════════════════════════════════


@dataclass
class FrameReferences:
    """Typed reference image set for a single frame.

    Active consumers route previous-frame, cast, location, and prop references
    through FrameInput.reference_images via get_flat_reference_list().

    All paths are absolute. A field may be None/empty if the asset does not
    exist or is not applicable for this frame. Use validate_references() to
    surface missing-file warnings explicitly.
    """

    previous_frame: Optional[Path] = None
    """Composed output of the immediately preceding frame (FOLLOWS chain).
    Provides temporal continuity for image generation."""

    cast_composites: list[Path] = field(default_factory=list)
    """Frame-owned cast state reference images for visible cast, up to 5.

    Kept under the legacy field name for manifest compatibility. Identity
    composites and stitched group sheets are not valid frame references.
    """

    location_primary: Optional[Path] = None
    """Primary location reference image for this frame's location."""

    props: list[Path] = field(default_factory=list)
    """Prop reference images for props active in this frame, up to 3."""


# ═══════════════════════════════════════════════════════════════════════════════
# COLLECTOR
# ═══════════════════════════════════════════════════════════════════════════════


class ReferenceImageCollector:
    """Resolves, validates, and hashes reference images for frame generation.

    Args:
        graph: The narrative graph for this project.
        project_dir: Absolute path to the project root directory.
    """

    def __init__(self, graph: NarrativeGraph, project_dir: Path) -> None:
        self.graph = graph
        self.project_dir = Path(project_dir)
        # Per-call contact-log target: this project's logs dir. Passed to every
        # record_contact so contacts attribute to the right project even when a
        # single process touches several projects (the process default can't).
        self._contact_dir = self.project_dir / "logs"

    # ── Public API ────────────────────────────────────────────────────────────

    def get_frame_references(self, frame_id: str) -> FrameReferences:
        """Return typed reference set for a single frame.

        Resolves all reference paths to absolute paths via project_dir.
        Missing files are logged as warnings but do not raise — call
        validate_references() for explicit pre-flight auditing.

        Args:
            frame_id: The frame to resolve references for.

        Returns:
            FrameReferences with all resolvable paths populated.
        """
        if frame_id not in self.graph.frames:
            logger.warning(
                "get_frame_references: frame '%s' not found in graph", frame_id
            )
            return FrameReferences()

        return FrameReferences(
            previous_frame=self._resolve_previous_frame(frame_id),
            cast_composites=self._resolve_cast_composites(frame_id),
            location_primary=self._resolve_location(frame_id),
            props=self._resolve_props(frame_id),
        )

    def get_flat_reference_list(self, frame_id: str) -> list[Path]:
        """Return ordered flat list for FrameInput.reference_images.

        Only includes paths that exist on disk at call time.

        STEP 4: the per-frame "medium" is now the directional CALCULATOR render
        (the engine camera-POV blocking diagram — the top-down schematic is
        intentionally excluded from frame references) plus the cardinal location
        variant — NOT the prior-frame ladder. The previous-frame reference has been
        DROPPED from this ordering accordingly.

        Order: camera-POV blocking render → cast state refs → cardinal
        location variant → prop state refs

        Args:
            frame_id: The frame to resolve references for.

        Returns:
            Ordered list of existing absolute paths.
        """
        refs = self.get_frame_references(frame_id)
        flat: list[Path] = []

        # (0) Solid-lit / native camera previs — composition authority for Phase 5.
        # Prefer frames/grounding/*_cam.png over directional blocking sketches.
        frame = (getattr(self.graph, "frames", None) or {}).get(frame_id)
        try:
            from pipeline.spatial.act_frame import (
                load_act_frame,
                validate_act_frame_lineage,
            )

            act_ref = getattr(frame, "act_frame", None) if frame is not None else None
            act = load_act_frame(
                self.project_dir,
                frame_id=frame_id,
                scene_id=str(getattr(frame, "scene_id", "") or ""),
                beat_id=str(getattr(frame, "parent_beat_id", "") or ""),
                ref=act_ref,
            )
            if act is not None and not validate_act_frame_lineage(
                self.project_dir, act, ref=act_ref
            ):
                cam = self.project_dir / (act.clean_pov_path or act.pov_path)
                if cam.is_file() and cam.stat().st_size > 2048:
                    flat.append(cam)
        except Exception:  # noqa: BLE001
            pass

        # (1) Calculator render: engine camera-POV blocking when no grounding cam.
        try:
            from pipeline.spatial.runtime_defaults import native_spatial_required

            allow_legacy_blocking = not native_spatial_required()
        except Exception:  # noqa: BLE001
            allow_legacy_blocking = False
        if not flat and allow_legacy_blocking:
            for p in self._resolve_blocking_renders(frame_id):
                if p.exists():
                    flat.append(p)

        for p in refs.cast_composites:
            if p.exists():
                flat.append(p)

        if refs.location_primary and refs.location_primary.exists():
            flat.append(refs.location_primary)

        for p in refs.props:
            if p.exists():
                flat.append(p)

        return flat

    def _resolve_blocking_renders(self, frame_id: str) -> list[Path]:
        """Render (if needed) + return the per-frame calculator diagrams.

        Produces ``frames/blocking/{frame_id}_topdown.png`` and ``_cam.png`` via
        the directional engine when the frame carries a ``scene_intent`` and its
        location has a ``floorplan``. The identity registry (scene_identity
        sidecar) is threaded through so shapes are colored/labelled by named
        subject. Additive + fail-safe: returns existing renders, falls back to
        any already-on-disk diagrams, and returns ``[]`` when room-intent is
        absent or the engine is unavailable — never raises.
        """
        try:
            from pipeline.graph.directional_bridge import render_frame_blocking

            # The legacy scene_identity.json registry (written only by the
            # retired manifest phases) no longer exists; blocking renders are
            # produced without the named-subject color registry.
            rendered = render_frame_blocking(
                self.graph, frame_id, self.project_dir, registry=None
            )
        except Exception:  # noqa: BLE001 - calculator render never breaks resolution
            rendered = {}

        # Frame references attach ONLY the camera-POV render. The top-down
        # schematic is still rendered to disk by render_frame_blocking (for the
        # mechanical directional report + observability) but is intentionally NOT
        # handed to the image model — the cam-POV render is the single directional
        # perspective guide alongside the cardinal location cell.
        out: list[Path] = []
        for kind in ("cam",):
            path_str = rendered.get(kind) if isinstance(rendered, dict) else None
            candidate = (
                Path(path_str)
                if path_str
                else self.project_dir / "frames" / "blocking" / f"{frame_id}_{kind}.png"
            )
            if candidate.exists():
                out.append(candidate)
        return out

    def get_video_reference_list(self, frame_id: str, *, max_refs: int = 5) -> list[Path]:
        """Return frame-owned entity references for R2V video conditioning.

        The composed frame is sent separately by the video handler. These
        middle slots carry only the same authored reference classes allowed
        for frame generation: visible cast state images, the exact
        sublocation image, and active prop state images. Identity composites,
        stitched group refs, and parent/root locations are excluded.
        """
        frame_refs = self.get_frame_references(frame_id)
        refs: list[Path] = []
        for path in frame_refs.cast_composites:
            if path.exists():
                refs.append(path)
        if frame_refs.location_primary and frame_refs.location_primary.exists():
            refs.append(frame_refs.location_primary)
        for path in frame_refs.props:
            if path.exists():
                refs.append(path)
        return refs[:max(0, max_refs)]

    def validate_references(self, frame_id: str) -> list[str]:
        """Check all expected reference paths. Return warnings for missing files.

        Does not raise. Use before generation calls to confirm assets are
        present before spending on API calls.

        Args:
            frame_id: The frame to validate references for.

        Returns:
            List of human-readable warning strings. Empty list if all present.
        """
        refs = self.get_frame_references(frame_id)
        warnings: list[str] = []

        def _check(label: str, path: Optional[Path]) -> None:
            if path is not None and not path.exists():
                warnings.append(f"[{frame_id}] {label}: {path} not found")

        _check("previous_frame", refs.previous_frame)
        for i, p in enumerate(refs.cast_composites):
            _check(f"cast_composite[{i}]", p)
        _check("location_primary", refs.location_primary)
        for i, p in enumerate(refs.props):
            _check(f"prop[{i}]", p)

        for w in warnings:
            logger.warning(w)

        return warnings

    def build_reference_manifest_entry(self, frame_id: str) -> dict:
        """Build a manifest dict with relative paths and SHA-256 hashes.

        Used for manifest tracking to detect reference changes across pipeline
        runs. Only hashes files that exist — missing files are recorded with
        sha256: null.

        Args:
            frame_id: The frame to build a manifest entry for.

        Returns:
            dict with keys matching FrameReferences fields, each containing
            {"path": str (relative to project_dir) | None, "sha256": str | None}.
        """
        refs = self.get_frame_references(frame_id)

        def _entry(path: Optional[Path]) -> dict:
            if path is None:
                return {"path": None, "sha256": None}
            sha = _sha256(path) if path.exists() else None
            return {"path": str(self._to_relative(path)), "sha256": sha}

        return {
            "frame_id": frame_id,
            "previous_frame": _entry(refs.previous_frame),
            "cast_composites": [_entry(p) for p in refs.cast_composites],
            "location_primary": _entry(refs.location_primary),
            "props": [_entry(p) for p in refs.props],
        }

    def build_cast_bible(
        self,
        *,
        run_id: str = "",
        sequence_id: str = "",
    ) -> dict[str, Any]:
        """Build a full cast bible from the current graph state."""
        resolved_run_id = run_id or current_run_id("")
        resolved_sequence_id = sequence_id or getattr(self.graph.project, "project_id", "") or None
        bible = _new_cast_bible(
            run_id=resolved_run_id or "",
            sequence_id=resolved_sequence_id or "",
        )

        for location in self.graph.locations.values():
            bible.setdefault("locations", {})[location.location_id] = self._location_bible_entry(location)

        for cast in self.graph.cast.values():
            bible.setdefault("characters", {})[cast.cast_id] = _new_character_sheet(
                cast.cast_id,
                name=cast.name,
                description=(
                    cast.identity.physical_description
                    or cast.identity.wardrobe_description
                    or cast.personality
                    or cast.name
                ),
                appearance_notes=self._appearance_notes(cast.cast_id),
            )

        ordered_frame_ids = self.graph.frame_order or sorted(
            self.graph.frames,
            key=lambda item: getattr(self.graph.frames[item], "sequence_index", 0),
        )
        for frame_id in ordered_frame_ids:
            self.update_from_frame_description(
                frame_id,
                bible=bible,
                persist=False,
            )

        return bible

    def _location_bible_entry(self, location: Any) -> dict[str, Any]:
        parent = None
        parent_location_id = str(getattr(location, "parent_location_id", "") or "").strip()
        if parent_location_id:
            parent = self.graph.locations.get(parent_location_id)

        description = (
            str(getattr(location, "description", "") or "").strip()
            or str(getattr(location, "appearance", "") or "").strip()
            or (str(getattr(parent, "description", "") or "").strip() if parent is not None else "")
        )
        primary_image_path = (
            getattr(location, "media_path", None)
            or getattr(location, "primary_image_path", None)
            or (getattr(parent, "primary_image_path", None) if parent is not None else None)
        )
        return {
            "name": getattr(location, "name", "") or getattr(location, "location_id", ""),
            "description": description,
            "atmosphere": getattr(location, "atmosphere", "") or (getattr(parent, "atmosphere", "") if parent is not None else ""),
            "primary_image_path": primary_image_path,
        }

    def sync_cast_bible(
        self,
        *,
        store: GraphStore | None = None,
        run_id: str = "",
        sequence_id: str = "",
    ) -> dict[str, Any]:
        """Rebuild and persist the cast bible from the graph in one pass."""
        graph_store = store or GraphStore(self.project_dir)
        bible = self.build_cast_bible(run_id=run_id, sequence_id=sequence_id)
        graph_store.save_cast_bible(
            bible,
            run_id=run_id or current_run_id(""),
            sequence_id=sequence_id or getattr(self.graph.project, "project_id", ""),
        )
        return bible

    def update_from_frame_description(
        self,
        frame_id: str,
        *,
        bible: dict[str, Any] | None = None,
        store: GraphStore | None = None,
        persist: bool = True,
        run_id: str = "",
        sequence_id: str = "",
    ) -> dict[str, Any]:
        """Update cast-bible pose locks from the canonical graph state for one frame."""
        frame = self.graph.frames.get(frame_id)
        if frame is None:
            raise KeyError(f"Frame {frame_id} not found in graph")

        graph_store = store or GraphStore(self.project_dir)
        resolved_run_id = run_id or current_run_id("")
        resolved_sequence_id = sequence_id or getattr(self.graph.project, "project_id", "")
        working = bible or graph_store.load_latest_cast_bible(
            run_id=resolved_run_id,
            sequence_id=resolved_sequence_id,
        ) or _new_cast_bible(run_id=resolved_run_id, sequence_id=resolved_sequence_id)

        location_lookup = {
            **(self.graph.locations or {}),
            **(getattr(self.graph, "sublocations", {}) or {}),
        }
        if frame.location_id and frame.location_id in location_lookup:
            location = location_lookup[frame.location_id]
            working.setdefault("locations", {})[frame.location_id] = self._location_bible_entry(location)

        characters = working.setdefault("characters", {})
        for cast_state in get_frame_cast_records(self.graph, frame_id):
            role = getattr(getattr(cast_state, "frame_role", None), "value", getattr(cast_state, "frame_role", None))
            if role == "referenced":
                continue

            cast = self.graph.cast.get(cast_state.cast_id)
            sheet = characters.get(cast_state.cast_id)
            if sheet is None:
                sheet = _new_character_sheet(
                    cast_state.cast_id,
                    name=cast.name if cast else cast_state.cast_id,
                    description=(
                        cast.identity.physical_description
                        if cast
                        else cast_state.cast_id
                    ),
                    appearance_notes=self._appearance_notes(cast_state.cast_id),
                )
                characters[cast_state.cast_id] = sheet

            next_pose = pose_state_from_cast_state(
                cast_state,
                frame_id=frame_id,
                sequence_index=getattr(frame, "sequence_index", None),
                frame_text=" ".join(
                    part
                    for part in (
                        getattr(frame, "narrative_beat", ""),
                        getattr(frame, "source_text", ""),
                    )
                    if part
                ),
            )
            previous_pose = dict(sheet.get("current_pose") or {})
            if (
                previous_pose.get("pose") != next_pose.get("pose")
                or previous_pose.get("modifiers") != next_pose.get("modifiers")
                or previous_pose.get("frame_id") != next_pose.get("frame_id")
            ):
                if previous_pose.get("frame_id") or previous_pose.get("pose") != "standing_neutral":
                    history = sheet.setdefault("pose_history", [])
                    history.append(previous_pose)
                    sheet["pose_history"] = history[-5:]

            sheet["current_pose"] = dict(next_pose)
            sheet.setdefault("frame_poses", {})[frame_id] = dict(next_pose)
            sheet.setdefault("appearance_notes", {}).update(self._appearance_notes(cast_state.cast_id))

        if persist:
            graph_store.save_cast_bible(
                working,
                run_id=resolved_run_id,
                sequence_id=resolved_sequence_id,
            )
        return working

    # ── Private resolution helpers ────────────────────────────────────────────

    def _resolve_previous_frame(self, frame_id: str) -> Optional[Path]:
        """Resolve the composed output of the preceding frame (FOLLOWS chain).

        Uses FrameNode.previous_frame_id (set by the FOLLOWS edge wiring).
        Checks composed_image_path from the graph first, then falls back to
        the convention: frames/composed/{prev_id}_gen.png.
        """
        frame = self.graph.frames.get(frame_id)
        if not frame or not frame.previous_frame_id:
            return None

        prev = self.graph.frames.get(frame.previous_frame_id)
        if not prev:
            return None

        # Graph-tracked composed output
        if prev.composed_image_path:
            p = self._to_absolute(prev.composed_image_path)
            if p.exists():
                return p

        # Convention fallback
        convention = (
            self.project_dir
            / "frames"
            / "composed"
            / f"{frame.previous_frame_id}_gen.png"
        )
        if convention.exists():
            return convention

        return None

    def _resolve_cast_reference_entries(self, frame_id: str) -> list[tuple[FrameCastVisible, Path]]:
        """Resolve visible cast records paired with their reference images.

        Uses only frame-owned media assignments (`FrameCastVisible.media_path`
        or the matching FramePromptNode cast_media_paths entry). Base cast
        composites are Phase 4 source assets, not frame-render references.

        Excludes cast with frame_role "referenced" (off-screen/mentioned only).
        Cap: _CAST_MAX (5).
        """
        prompt_node = (getattr(self.graph, "frame_prompt_nodes", {}) or {}).get(frame_id)
        cast_states = get_frame_cast_records(self.graph, frame_id)
        visible = [cs for cs in cast_states if cs.frame_role != "referenced"]
        if not visible:
            frame = self.graph.frames.get(frame_id)
            inferred_cast_ids: list[str] = []
            if prompt_node is not None:
                inferred_cast_ids.extend(prompt_node.visible_cast_ids or [])
            if frame is not None:
                inferred_cast_ids.extend(getattr(frame, "cast_ids", []) or [])
                inferred_cast_ids.extend(
                    str(getattr(item, "cast_id", "") or "")
                    for item in getattr(frame, "cast_visible", []) or []
                )
            inferred_cast_ids = list(dict.fromkeys(cast_id for cast_id in inferred_cast_ids if cast_id))
            visible = [
                FrameCastVisible(
                    cast_id=cast_id,
                    frame_id=frame_id,
                    frame_role=CastFrameRole.SUBJECT,
                    active_state_tag="base",
                )
                for cast_id in inferred_cast_ids[:_CAST_MAX]
            ]

        entries: list[tuple[FrameCastVisible, Path]] = []
        for cs in visible[:_CAST_MAX]:
            cast = self.graph.cast.get(cs.cast_id)
            if not cast:
                logger.warning(
                    "Cast '%s' in frame '%s' not found in graph",
                    cs.cast_id,
                    frame_id,
                )
                continue

            frame_media_path = str(getattr(cs, "media_path", "") or "").strip()
            prompt_media_path = str((prompt_node.cast_media_paths or {}).get(cs.cast_id) or "").strip() if prompt_node is not None else ""
            media_path = resolve_cast_state_reference_path(
                cast,
                cs,
                prompt_media_path=prompt_media_path,
                project_dir=self.project_dir,
            )
            if media_path:
                entries.append((cs, self._to_absolute(media_path)))
                continue

            invalid_media_path = frame_media_path or prompt_media_path
            if invalid_media_path:
                logger.warning(
                    "Cast '%s' in frame '%s' reference '%s' is not a direct cast state image; skipping",
                    cs.cast_id,
                    frame_id,
                    invalid_media_path,
                )
            else:
                logger.warning(
                    "Cast '%s' in frame '%s' has no direct state reference for tag '%s'; skipping cast reference",
                    cs.cast_id,
                    frame_id,
                    _cast_reference_state_tag(cs),
                )

        return entries

    def _resolve_cast_composites(self, frame_id: str) -> list[Path]:
        """Resolve cast reference images for visible cast in this frame."""
        return [path for _cast_state, path in self._resolve_cast_reference_entries(frame_id)]

    def _resolve_camera_facing(self, loc: Any, frame: Any) -> tuple[str, str]:
        """Resolve the canonical camera_facing for the per-frame location pointer.

        STEP 4(b): when the frame carries a ``scene_intent`` (room-intent), the
        camera_facing comes from the DETERMINISTIC directional engine solve
        (``solve_frame_geometry(location, frame)['camera_facing']``) — not LLM
        prose. When no room-intent is authored (or the engine is unavailable),
        fall back to the frame's existing ``camera_facing`` text state so the
        legacy path keeps working.

        Returns ``(camera_facing, source)`` where source is one of
        ``SRC_ENGINE`` / ``SRC_LLM`` / ``SRC_FALLBACK`` so the contact-point
        record can show at a glance which path produced the value.
        """
        from observability.continuity_report import (
            CP_DIRECTIONAL_SOLVE,
            SRC_ENGINE,
            SRC_FALLBACK,
            SRC_LLM,
            record_contact,
        )

        frame_id = str(getattr(frame, "frame_id", "") or "")
        location_id = str(getattr(frame, "location_id", "") or "")

        # Engine path — only when the frame has a room-intent scene_intent.
        if getattr(frame, "scene_intent", None) is not None:
            try:
                from pipeline.graph.directional_bridge import solve_frame_geometry

                solve = solve_frame_geometry(loc, frame)
            except Exception:  # noqa: BLE001 - engine failure must not break the run
                solve = None
            if solve is not None:
                engine_facing = str(solve.get("camera_facing", "") or "").strip()
                # Vertical shots solve to camera_facing "above"/"low", for which no
                # cardinal location variant exists. The engine still reports the
                # camera's HORIZONTAL look-cardinal on solve["camera"]["cardinal"];
                # use it for the variant lookup so an overhead/low frame still gets
                # a real direction view instead of silently dropping to the grid.
                if engine_facing.lower() in {"above", "low"}:
                    horizontal = str(
                        ((solve.get("camera") or {}).get("cardinal") or "")
                    ).strip()
                    if horizontal:
                        engine_facing = horizontal
                try:
                    record_contact(
                        CP_DIRECTIONAL_SOLVE,
                        frame_id=frame_id,
                        source=SRC_ENGINE,
                        report_dir=self._contact_dir,
                        location_id=location_id,
                        camera_facing=engine_facing,
                        entity_count=len(solve.get("entities", []) or []),
                    )
                except Exception:  # noqa: BLE001 - observability never breaks the run
                    pass
                if engine_facing:
                    return engine_facing, SRC_ENGINE

        # Legacy fallback — the frame's authored camera_facing text state.
        legacy_facing = str(getattr(frame, "camera_facing", "") or "").strip()
        return legacy_facing, (SRC_LLM if legacy_facing else SRC_FALLBACK)

    def _existing_default_cardinal(
        self, grid_pointer: str, preferred: Optional[str] = None
    ) -> Optional[Path]:
        """Return an already-cut single-direction view for ``grid_pointer``, or None.

        Prefer shot-spectrum cells (mid_eye …) when present, then cardinal
        N/E/W/S. ``preferred`` is tried first when given. Existence-only —
        never speculatively re-cuts — so a non-grid primary is never quartered.
        """
        # Spectrum first (control variable 3 — granular shot cells)
        spectrum_order: list[str] = list(_SPECTRUM_FALLBACK_ORDER)
        if preferred and preferred in _SPECTRUM_FALLBACK_ORDER:
            spectrum_order = [preferred, *(k for k in spectrum_order if k != preferred)]
        for shot_key in spectrum_order:
            candidate = self.project_dir / location_variant_path(grid_pointer, shot_key)
            if candidate.exists():
                return candidate

        order: tuple[str, ...] = _HORIZONTAL_CARDINALS
        if preferred in _HORIZONTAL_CARDINALS:
            order = (preferred, *(f for f in order if f != preferred))
        for facing in order:
            candidate = self.project_dir / location_variant_path(grid_pointer, facing)
            if candidate.exists():
                return candidate
        return None

    def _location_grid_mode_sidecar(self, variant_key: str) -> str:
        """Read grid_mode from provenance sidecar when present."""
        return self._location_grid_provenance_field(variant_key, "grid_mode")

    def _location_grid_cut_geometry(self, variant_key: str) -> str:
        """Read cut_geometry from the provenance sidecar when present.

        Empty for sidecars written before cut_geometry existed. Callers must
        decide what an unproven geometry means for them.
        """
        return self._location_grid_provenance_field(variant_key, "cut_geometry")

    def _location_grid_provenance_field(self, variant_key: str, field: str) -> str:
        sidecar = self.project_dir / location_grid_provenance_path(variant_key)
        if not sidecar.exists():
            return ""
        try:
            data = json.loads(sidecar.read_text(encoding="utf-8")) or {}
            return str(data.get(field) or "").strip().lower()
        except Exception:  # noqa: BLE001
            return ""

    def _try_resolve_spectrum_location(
        self,
        *,
        frame: Any,
        frame_id: str,
        variant_key: str,
        variant_grid_primary: Path,
        grid_source: str,
        cells_stale: bool,
    ) -> Optional[Path]:
        """Control variable 3 — pick wide/mid/close × high/eye/low cell for frame.

        Returns a path when a spectrum variant exists (or can be cut from a
        spectrum primary). None → caller continues with cardinal path.

        Never re-cuts a known cardinal 2×2 primary into fake spectrum cells.
        """
        try:
            from pipeline.handlers.location_grid import (
                extract_location_variants,
                resolve_frame_shot_spectrum_key,
                spectrum_shot_keys,
            )
        except Exception:  # noqa: BLE001
            return None

        shot_key = resolve_frame_shot_spectrum_key(frame)
        mode_side = self._location_grid_mode_sidecar(variant_key)
        if mode_side in {"cardinal_2x2", "cardinal", "2x2"}:
            return None

        # Detect spectrum assets already on disk
        any_spectrum = any(
            (self.project_dir / location_variant_path(variant_key, k)).exists()
            for k in spectrum_shot_keys()
        )
        if (
            not any_spectrum
            and not cells_stale
            and variant_grid_primary.exists()
            and mode_side == "shot_spectrum_3x3"
        ):
            # Lazy cut only for a provenance-confirmed spectrum primary. A
            # process-global default cannot identify old grids or flat uploads.
            try:
                extract_location_variants(
                    variant_grid_primary, variant_key, grid_mode="shot_spectrum_3x3"
                )
                any_spectrum = any(
                    (self.project_dir / location_variant_path(variant_key, k)).exists()
                    for k in spectrum_shot_keys()
                )
            except Exception:  # noqa: BLE001
                logger.debug(
                    "spectrum extract skipped for %s", variant_key, exc_info=True
                )

        if not any_spectrum:
            return None

        from observability.continuity_report import (
            CP_CARDINAL_LOCATION,
            SRC_ENGINE,
            record_contact,
        )

        order = [shot_key, *(k for k in _SPECTRUM_FALLBACK_ORDER if k != shot_key)]
        for key in order:
            if cells_stale:
                break
            path = self.project_dir / location_variant_path(variant_key, key)
            if path.exists():
                try:
                    record_contact(
                        CP_CARDINAL_LOCATION,
                        frame_id=str(frame_id),
                        source=SRC_ENGINE,
                        report_dir=self._contact_dir,
                        location_id=variant_key,
                        facing=key,
                        shot_key=key,
                        preferred_shot_key=shot_key,
                        variant=path.name,
                        grid_source=grid_source,
                        selected=True,
                        note="shot_spectrum_cell",
                    )
                except Exception:  # noqa: BLE001
                    pass
                return path
        return None

    def _note_served_cardinal(self, variant_key: str, facing: str) -> None:
        """Memoize the horizontal cardinal just served for this location, so a
        later vertical (above/low) facing can stay in the scene's prevailing view."""
        if facing in _HORIZONTAL_CARDINALS:
            _LAST_SERVED_CARDINAL[(str(self.project_dir), variant_key)] = facing

    def _vertical_facing_substitute(self, frame: Any, variant_key: str) -> tuple[str, str]:
        """Horizontal cardinal to stand in for a vertical facing (above/low).

        No cardinal cell exists for a vertical facing, so preference is
        (1) the nearest previous frame in the SAME scene whose authored
        camera_facing is horizontal, (2) the most recently served horizontal
        cardinal for this location this run, (3) ``""`` — the caller keeps the
        fixed north-first default order. Returns ``(facing, basis)``.
        """
        try:
            order = list(getattr(self.graph, "frame_order", []) or [])
            frames = getattr(self.graph, "frames", {}) or {}
            fid = str(getattr(frame, "frame_id", "") or "")
            scene_id = str(getattr(frame, "scene_id", "") or "")
            if scene_id and fid in order:
                for prev_id in reversed(order[: order.index(fid)]):
                    prev = frames.get(prev_id)
                    if prev is None or str(getattr(prev, "scene_id", "") or "") != scene_id:
                        continue
                    prev_facing = (
                        str(getattr(prev, "camera_facing", "") or "")
                        .strip()
                        .lower()
                        .replace("camera_facing_", "")
                    )
                    if prev_facing in _HORIZONTAL_CARDINALS:
                        return prev_facing, "previous frame in scene"
        except Exception:  # noqa: BLE001 - substitution is best-effort
            pass
        remembered = _LAST_SERVED_CARDINAL.get((str(self.project_dir), variant_key), "")
        if remembered:
            return remembered, "last served cardinal for location"
        return "", ""

    def _location_grid_cells_stale(self, variant_key: str, grid_primary: Path) -> bool:
        """Content-addressed freshness check for the cardinal cells.

        True when the provenance sidecar written by
        :func:`pipeline.handlers.location_grid.extract_directional_location_variants`
        records a grid sha256 that does NOT match the current primary: the
        primary was replaced OUTSIDE the cutter (the known failure is an agent
        tool overwriting it with a FLAT, non-grid image), so the on-disk cells
        are stale and quartering the new primary would produce garbage crops.
        No sidecar (legacy project), missing primary, or any read error →
        False (preserve current behavior).
        """
        sidecar = self.project_dir / location_grid_provenance_path(variant_key)
        if not sidecar.exists() or not grid_primary.exists():
            return False
        try:
            recorded = str(
                (json.loads(sidecar.read_text(encoding="utf-8")) or {}).get("grid_sha256") or ""
            )
        except Exception:  # noqa: BLE001 - unreadable sidecar -> legacy behavior
            return False
        if not recorded:
            return False
        try:
            from pipeline.handlers.reference_pack import _sha256

            current = _sha256(grid_primary)
        except Exception:  # noqa: BLE001 - hashing failure -> legacy behavior
            return False
        return bool(current) and current != recorded

    def _resolve_location(self, frame_id: str) -> Optional[Path]:
        """Resolve the per-frame location reference via the deterministic pointer.

        STEP 4: the per-frame "state" of a (sub)location resolves through a
        deterministic POINTER keyed by ``(sublocation_id || location_id,
        camera_facing)`` onto the tagged cardinal image produced by the grid
        tagger (``locations/variants/{location_id}_{facing}.png``). This
        REPLACES any LLM-prose sub-location-state selection. ``camera_facing``
        itself is engine-resolved when the frame carries a ``scene_intent``
        (see :meth:`_resolve_camera_facing`), otherwise it falls back to the
        frame's authored text state. The primary/grid image is the additive
        fail-safe when no cardinal variant exists.
        """
        from observability.continuity_report import (
            CP_CARDINAL_LOCATION,
            SRC_FALLBACK,
            record_contact,
        )

        frame = self.graph.frames.get(frame_id)
        if not frame or not frame.location_id:
            return None
        prompt_node = (getattr(self.graph, "frame_prompt_nodes", {}) or {}).get(frame_id)
        sublocations = getattr(self.graph, "sublocations", {}) or {}
        locations = getattr(self.graph, "locations", {}) or {}

        # The pointer is keyed by (sublocation_id || location_id). When the
        # frame's location_id names a sub-location, that id IS the pointer key
        # for both the engine solve (its floorplan) and the tagged-variant name.
        loc = sublocations.get(frame.location_id) or locations.get(frame.location_id)
        pointer_id = str(getattr(loc, "location_id", "") or frame.location_id)
        # Room-intent floorplan + directional grid are authored on the
        # floorplan-bearing location (the parent ROOT when the frame names a
        # sub-location). Use it for the engine solve AND the cardinal-variant grid
        # name; the sub's own image stays the primary fallback.
        from pipeline.graph.directional_bridge import resolve_floorplan_location
        fp_loc = resolve_floorplan_location(self.graph, frame.location_id) or loc
        grid_pointer = str(getattr(fp_loc, "location_id", "") or pointer_id)

        if not loc:
            logger.warning(
                "Location '%s' in frame '%s' not found in graph",
                frame.location_id,
                frame_id,
            )
            return None

        # (b) camera_facing comes from the engine (solving the floorplan-bearing
        # room) when scene_intent is present, else the frame's authored text state.
        camera_facing, facing_source = self._resolve_camera_facing(fp_loc, frame)

        primary_path: Optional[Path] = None
        location_media_path = (
            str(getattr(loc, "media_path", "") or "").strip()
            or str(getattr(loc, "primary_image_path", "") or "").strip()
        )
        if location_media_path:
            primary_path = self._to_absolute(location_media_path)
        else:
            primary_path = self.project_dir / "locations" / "primary" / f"{pointer_id}.png"

        # Directional 2x2 grid composite (Phase-4) — the SOURCE the single-direction
        # cardinal variants are carved from. Sub-locations are FIRST-CLASS: prefer
        # the sub's OWN grid (keyed by pointer_id) when one exists, falling back to
        # the root floorplan grid (grid_pointer) otherwise. camera_facing still
        # solves from the geometry-bearing root (fp_loc) above — only the cardinal
        # CELL lookup re-keys to the sub.
        root_grid_primary = self.project_dir / "locations" / "primary" / f"{grid_pointer}.png"
        # A sublocation's grid lands in one of TWO layouts: the legacy primary
        # path, or the shallow ensemble path the LocationGrid handler actually
        # writes today (locations/<id>_grid.png -- this is where the live 2x3
        # tour plates are). Checking only the legacy path left sub_has_grid
        # false for every real sublocation, so variant_key and
        # variant_grid_primary both re-keyed to the ROOT and the sub's own tour
        # grid was never the thing being resolved or cut.
        sub_grid_primary_legacy = (
            self.project_dir / "locations" / "primary" / f"{pointer_id}.png"
        )
        sub_grid_primary_ensemble = (
            self.project_dir / "locations" / f"{pointer_id}_grid.png"
        )
        sub_grid_primary = (
            sub_grid_primary_legacy
            if sub_grid_primary_legacy.exists()
            else sub_grid_primary_ensemble
        )
        sub_has_grid = pointer_id != grid_pointer and (
            sub_grid_primary_legacy.exists()
            or sub_grid_primary_ensemble.exists()
            or self._existing_default_cardinal(pointer_id) is not None
        )
        variant_key = pointer_id if sub_has_grid else grid_pointer
        variant_grid_primary = sub_grid_primary if sub_has_grid else root_grid_primary
        grid_source = "sublocation" if variant_key == pointer_id and sub_has_grid else "root"

        # ── Shot-spectrum pointer (control variable 3) ─────────
        # Prefer granular wide/mid/close × high/eye/low cells when the
        # location was generated in spectrum mode (or cells already on disk).
        cells_stale_early = self._location_grid_cells_stale(
            variant_key, variant_grid_primary
        )
        spectrum_hit = self._try_resolve_spectrum_location(
            frame=frame,
            frame_id=frame_id,
            variant_key=variant_key,
            variant_grid_primary=variant_grid_primary,
            grid_source=grid_source,
            cells_stale=cells_stale_early,
        )
        if spectrum_hit is not None:
            return spectrum_hit

        preferred_cardinal: Optional[str] = None
        if camera_facing:
            facing = camera_facing.strip().lower().replace("camera_facing_", "")
            substituted_from = ""
            if facing in _VERTICAL_FACINGS:
                # No cardinal cell exists for a vertical facing. Prefer the scene's
                # prevailing HORIZONTAL view (previous frame in scene, else the
                # location's most recently served cardinal this run) over the fixed
                # north-first default order, so an overhead/low shot keeps showing
                # the same environment the scene has been showing.
                horizontal, basis = self._vertical_facing_substitute(frame, variant_key)
                if horizontal:
                    logger.warning(
                        "frame %s: vertical facing %r has no cardinal cell — "
                        "substituting horizontal %r (%s) — location=%s",
                        frame_id,
                        facing,
                        horizontal,
                        basis,
                        variant_key,
                    )
                    substituted_from = facing
                    facing = horizontal
                    preferred_cardinal = horizontal
                    facing_source = SRC_FALLBACK
            # Deterministic cell path for this facing + content-addressed freshness:
            # when the provenance sidecar shows the on-disk cells were cut from a
            # DIFFERENT primary (so the current primary has no grid provenance),
            # neither serve the stale cells nor quarter the unverified primary —
            # warn once and fall through to the degrade chain below.
            variant = self.project_dir / location_variant_path(variant_key, facing)
            cells_stale = self._location_grid_cells_stale(variant_key, variant_grid_primary)
            if cells_stale:
                logger.warning(
                    "location_primary_not_grid_provenance: frame %s location=%s — "
                    "primary %s does not match the grid sha256 recorded in the "
                    "provenance sidecar; skipping stale cell serve and lazy "
                    "quartering (degrade chain)",
                    frame_id,
                    variant_key,
                    variant_grid_primary.name,
                )
                try:
                    record_contact(
                        CP_CARDINAL_LOCATION,
                        frame_id=str(frame_id),
                        source=SRC_FALLBACK,
                        report_dir=self._contact_dir,
                        location_id=variant_key,
                        facing=facing,
                        grid_source=grid_source,
                        selected=False,
                        note="location_primary_not_grid_provenance",
                    )
                except Exception:  # noqa: BLE001 - observability never breaks the run
                    pass
            # (0) PERSISTED canonical tag wins. A first-class direction_variant on
            # the resolved (sub)location node is the DURABLE canonical pointer to
            # this cardinal view — written by mark_location_direction_variant_asset
            # in Phase-4, mirroring cast/prop state_variants. Prefer it over the
            # ephemeral grid-cut crop. Additive + fail-safe: absent or not
            # locally resolvable → fall through to the grid-cut path below unchanged.
            vkey_node = loc if (variant_key == pointer_id) else (
                locations.get(grid_pointer) or fp_loc or loc
            )
            _dv = getattr(vkey_node, "direction_variants", None) or {}
            _persisted = _dv.get(facing) if isinstance(_dv, dict) else None
            _pmedia = str(getattr(_persisted, "media_path", "") or "").strip()
            if _pmedia:
                _ppath = self._to_absolute(_pmedia)
                # A persisted pointer at the sidecar-governed cell path is subject
                # to the same freshness check; a custom path stays trusted as-is.
                if _ppath.exists() and not (cells_stale and _ppath == variant):
                    try:
                        record_contact(
                            CP_CARDINAL_LOCATION,
                            frame_id=str(frame_id),
                            source=facing_source,
                            report_dir=self._contact_dir,
                            location_id=variant_key,
                            facing=facing,
                            variant=_ppath.name,
                            grid_source=grid_source,
                            selected=True,
                            note="persisted direction_variant",
                            **({"substituted_from": substituted_from} if substituted_from else {}),
                        )
                    except Exception:  # noqa: BLE001 - observability never breaks the run
                        pass
                    self._note_served_cardinal(variant_key, facing)
                    return _ppath
            # (a) deterministic pointer: (variant_key, facing) -> tagged cardinal.
            # variant_key is the SUB-location when it owns a grid (first-class),
            # else the floorplan-bearing root where Phase-4 wrote the 2x2 grid.
            # Only carve cardinal crops from a REAL 2x2 directional grid. Feeding the
            # quadrant splitter a single-view primary produces garbage crops, so when
            # no grid composite exists — or the provenance sidecar shows the primary
            # changed outside the cutter (cells_stale) — we skip extraction and fall
            # through below.
            # Never infer "grid" from a filename alone.  A normal authored
            # location still is also published at locations/primary/{id}.png;
            # quartering that image merely because a frame has a camera facing
            # manufactures four invalid references.  Current producers stamp
            # the grid mode before Phase 4 cuts the cells, and legacy projects
            # with already-cut cells continue through the existence path below.
            mode_side = self._location_grid_mode_sidecar(variant_key)
            provenance_confirms_cardinal_grid = mode_side in {
                "cardinal_2x2",
                "cardinal",
                "2x2",
            }
            # Sublocations render a 2x3 spatial-tour plate, and its six panels
            # ARE the six-dir keys this resolver asks for (northwest / north /
            # northeast on the top row, southwest / south / southeast on the
            # bottom). A cutter for it already exists, but this call site went
            # straight to the cardinal one and gated on a cardinal-only
            # provenance, so a tour plate was never cut: locations/variants/*
            # stayed empty, the per-frame reader found no facing cell and no
            # role-tagged camera_view, and fell through to appending the WHOLE
            # plate. Every frame in a sublocation was therefore conditioned on
            # a six-panel contact sheet -- separator bands and five wrong
            # viewpoints included -- instead of the direction it faces.
            # Confirmed live 2026-07-26: the only location assets present were
            # locations/<id>_grid.png at ~2.34:1 (the 2100x900 tour canvas),
            # with no variants directory at all.
            #
            # The guard's intent is preserved exactly: cut ONLY when the
            # sidecar states a mode we have a cutter for, never inferred from a
            # filename. Dispatch by that stated mode instead of assuming 2x2 --
            # quartering a 2x3 plate with cardinal geometry would manufacture
            # four invalid references, which is what the guard existed to stop.
            cuttable_mode = ""
            if provenance_confirms_cardinal_grid:
                cuttable_mode = "cardinal_2x2"
            elif mode_side == "spatial_tour_2x3":
                # grid_mode alone is ambiguous: the separator-based tour cutter
                # and the even-cell product cutter BOTH stamp spatial_tour_2x3
                # while their cell boxes differ, so repairing on grid_mode alone
                # can cut a separator-layout plate with even-cell geometry and
                # emit six subtly-wrong crops.
                #
                # Requires cut_geometry to say equal_2x3 EXPLICITLY. A sidecar
                # predating that field is not evidence of either layout, and
                # legacy separator-layout sidecars carry exactly the same
                # grid_mode -- so treating "absent" as the product plate would
                # mis-cut precisely the projects the field was added to
                # disambiguate. Refusing costs little: the LocationGrid handler
                # already cuts cells at generation time, so this lazy path is a
                # repair, and an un-repaired cell falls through to the plate
                # rather than to a wrong crop.
                if self._location_grid_cut_geometry(variant_key) != "equal_2x3":
                    cuttable_mode = ""
                else:
                    cuttable_mode = mode_side
            # Resolve the legacy east/west alias BEFORE testing variant.exists(),
            # not after the cut. A tour plate only yields the six Story Atom
            # keys, so `<id>_east.png` never exists: testing it first meant the
            # re-cut fired for EVERY east/west frame, re-writing all six cells
            # and the provenance sidecar every time, forever, because the file
            # it was waiting for could never appear. Pointing the lookup at the
            # cell that does exist makes the repair idempotent.
            if cuttable_mode == "spatial_tour_2x3" and not variant.exists():
                alias = {"east": "northeast", "west": "northwest"}.get(facing)
                if alias:
                    aliased = self.project_dir / location_variant_path(
                        variant_key, alias
                    )
                    if aliased.exists():
                        variant = aliased
            if (
                cuttable_mode
                and not cells_stale
                and not variant.exists()
                and variant_grid_primary.exists()
            ):
                try:
                    if cuttable_mode == "spatial_tour_2x3":
                        # MUST mirror the producer's branch in
                        # pipeline/handlers/location_grid.py (the LocationGrid
                        # handler cuts cells right after download). Two cutters
                        # stamp grid_mode="spatial_tour_2x3" but their geometry
                        # differs: the product plate is EVEN cells with
                        # grid_guide gutters, while extract_spatial_tour_location
                        # _variants cuts the rough pre-model tour canvas with
                        # _SPATIAL_TOUR_SEP separators. Routing through the
                        # generic dispatcher would pick the latter and mis-cut
                        # every product plate. The producer uses the even cutter
                        # for this mode regardless of location_previs_enabled(),
                        # because spatial-on reuses the same even 2x3 layout
                        # once the model returns.
                        from pipeline.handlers.location_grid import (
                            extract_equal_2x3_location_variants,
                        )

                        extract_equal_2x3_location_variants(
                            variant_grid_primary, variant_key
                        )
                    else:
                        from pipeline.handlers.location_grid import (
                            extract_directional_location_variants,
                        )

                        extract_directional_location_variants(
                            variant_grid_primary, variant_key
                        )
                except Exception:
                    logger.exception(
                        "Failed to extract %s location variants for %s from %s",
                        cuttable_mode,
                        variant_key,
                        variant_grid_primary,
                    )
            # Second alias pass: the cells may only have appeared just now, if
            # the re-cut above ran. Same table as the pre-cut pass and as the
            # per-frame reader in pipeline/ensemble/media_runtime.py.
            if cuttable_mode == "spatial_tour_2x3" and not variant.exists():
                alias = {"east": "northeast", "west": "northwest"}.get(facing)
                if alias:
                    aliased = self.project_dir / location_variant_path(
                        variant_key, alias
                    )
                    if aliased.exists():
                        variant = aliased
            if variant.exists() and not cells_stale:
                # (c) record the resolved cardinal pointer; source reflects
                # whether camera_facing was engine- or LLM-derived, grid_source
                # whether the sub's own grid or the root grid resolved the cell.
                try:
                    record_contact(
                        CP_CARDINAL_LOCATION,
                        frame_id=str(frame_id),
                        source=facing_source,
                        report_dir=self._contact_dir,
                        location_id=variant_key,
                        facing=facing,
                        variant=variant.name,
                        grid_source=grid_source,
                        selected=True,
                        **({"substituted_from": substituted_from} if substituted_from else {}),
                    )
                except Exception:  # noqa: BLE001 - observability never breaks the run
                    pass
                self._note_served_cardinal(variant_key, facing)
                return variant

        # (b) No directional cardinal variant resolved for this facing. Rather than
        # hand the image model the raw 2x2 grid COMPOSITE (four labelled panels —
        # which invites it to reproduce a montage and is itself a cause of
        # "backgrounds don't reflect the location"), prefer a single already-cut
        # cardinal view (deterministic default order) when one exists on disk.
        # Only fall back to the composite when no single view is available at all.
        if variant_grid_primary.exists():
            default_variant = self._existing_default_cardinal(
                variant_key, preferred=preferred_cardinal
            )
            chosen = default_variant or variant_grid_primary
            degrade_note = (
                "default cardinal view (no resolved facing)"
                if default_variant
                else "directional grid composite (no cardinal variant)"
            )
            # LOUD degrade: the composite is the known cause of "background
            # doesn't reflect the location" (the model receives a 4-panel
            # montage). Never silent again — warn always, raise under strict.
            logger.warning(
                "frame %s: location ref degraded to %s — location=%s facing=%r "
                "(facing source=%s); sending %s",
                frame_id,
                "default cardinal" if default_variant else "GRID COMPOSITE",
                variant_key,
                camera_facing or "",
                facing_source,
                chosen.name,
            )
            try:
                record_contact(
                    CP_CARDINAL_LOCATION,
                    frame_id=str(frame_id),
                    source=SRC_FALLBACK,
                    report_dir=self._contact_dir,
                    location_id=variant_key,
                    facing=(camera_facing or ""),
                    facing_source=facing_source,
                    grid_source=grid_source,
                    selected=False,
                    variant=chosen.name,
                    note=degrade_note,
                )
            except Exception:  # noqa: BLE001
                pass
            if _directional_strict():
                raise DirectionalDegradeError(
                    f"frame {frame_id}: {degrade_note} — location={variant_key} "
                    f"facing={camera_facing!r} facing_source={facing_source}"
                )
            if default_variant is not None:
                self._note_served_cardinal(variant_key, default_variant.stem.rsplit("_", 1)[-1])
            return chosen
        if prompt_node is not None:
            media_path = str((prompt_node.location_media_paths or {}).get(frame.location_id) or "").strip()
            if media_path and _is_sublocation_reference_path(media_path, frame.location_id):
                return self._to_absolute(media_path)

        # (c) fail-safe: no cardinal variant — record + warn on the degrade path.
        logger.warning(
            "frame %s: location ref degraded to bare primary — location=%s "
            "facing=%r (facing source=%s); sending %s",
            frame_id,
            pointer_id,
            camera_facing or "",
            facing_source,
            primary_path.name if primary_path is not None else "<none>",
        )
        try:
            record_contact(
                CP_CARDINAL_LOCATION,
                frame_id=str(frame_id),
                source=SRC_FALLBACK,
                report_dir=self._contact_dir,
                location_id=pointer_id,
                facing=(camera_facing or ""),
                facing_source=facing_source,
                selected=False,
                note="primary/grid (no cardinal variant)",
            )
        except Exception:  # noqa: BLE001
            pass
        if _directional_strict():
            raise DirectionalDegradeError(
                f"frame {frame_id}: primary/grid fail-safe (no cardinal variant) — "
                f"location={pointer_id} facing={camera_facing!r} "
                f"facing_source={facing_source}"
            )
        return primary_path

    def _prop_state_tag(self, prop: Any, prop_state: Any) -> str:
        explicit = _state_key(
            getattr(prop_state, "active_state_tag", "")
            or getattr(prop_state, "state", "")
        )
        if explicit and explicit != "base":
            return explicit
        variants = getattr(prop, "state_variants", {}) or {}
        for value in (
            getattr(prop_state, "condition", ""),
            getattr(prop_state, "condition_or_action", ""),
            getattr(prop_state, "condition_detail", ""),
        ):
            candidate = _state_key(value)
            if candidate in variants:
                return candidate
        return explicit or "base"

    def _prop_media_path(self, prop: Any, prop_state: Any) -> str:
        state_tag = self._prop_state_tag(prop, prop_state)
        variant = (getattr(prop, "state_variants", {}) or {}).get(state_tag)
        for value in (
            getattr(prop_state, "media_path", None),
            getattr(variant, "media_path", None) if variant is not None else None,
            getattr(variant, "image_path", None) if variant is not None else None,
            getattr(prop, "image_path", None) if state_tag == "base" else None,
            getattr(prop, "storage_object_path", None) if state_tag == "base" else None,
        ):
            text = str(value or "").strip()
            if text:
                return text
        return ""

    def _resolve_props(self, frame_id: str) -> list[Path]:
        """Resolve prop reference images for props active in this frame.

        Uses FrameNode.prop_visible to identify which props appear here.
        Cap: _PROP_MAX (3).
        """
        prompt_node = (getattr(self.graph, "frame_prompt_nodes", {}) or {}).get(frame_id)
        prop_states = get_frame_prop_records(self.graph, frame_id)
        paths: list[Path] = []

        for ps in prop_states[:_PROP_MAX]:
            prop = self.graph.props.get(ps.prop_id)
            if not prop:
                logger.warning(
                    "Prop '%s' in frame '%s' not found in graph",
                    ps.prop_id,
                    frame_id,
                )
                continue

            media_path = str(getattr(ps, "media_path", "") or "").strip()
            if not media_path and prompt_node is not None:
                media_path = str((prompt_node.prop_media_paths or {}).get(ps.prop_id) or "").strip()
            media_path = media_path or self._prop_media_path(prop, ps)
            if media_path:
                if _is_prop_state_reference_path(media_path, ps.prop_id):
                    paths.append(self._to_absolute(media_path))
                else:
                    logger.warning(
                        "Prop '%s' in frame '%s' reference '%s' is not a prop state image; skipping",
                        ps.prop_id,
                        frame_id,
                        media_path,
                    )
                continue

            # Convention fallback: props/generated/{prop_id}.png
            paths.append(
                self.project_dir / "props" / "generated" / f"{ps.prop_id}.png"
            )

        return paths

    # ── Path utilities ────────────────────────────────────────────────────────

    def _to_absolute(self, path: str | Path) -> Path:
        """Return an absolute path, resolving relative paths via project_dir."""
        p = Path(path)
        return p if p.is_absolute() else self.project_dir / p

    def _to_relative(self, path: Path) -> Path:
        """Return path relative to project_dir if possible, otherwise return as-is."""
        try:
            return path.relative_to(self.project_dir)
        except ValueError:
            return path

    def _appearance_notes(self, cast_id: str) -> dict[str, str]:
        cast = self.graph.cast.get(cast_id)
        if cast is None:
            return {}

        identity = cast.identity
        notes: dict[str, str] = {}
        if identity.wardrobe_description:
            notes["wardrobe"] = identity.wardrobe_description
        elif identity.clothing:
            notes["wardrobe"] = ", ".join(identity.clothing)
        if identity.hair_color or identity.hair_length or identity.hair_style:
            notes["hair"] = " ".join(
                part
                for part in (identity.hair_color, identity.hair_length, identity.hair_style)
                if part
            )
        if identity.accessories:
            notes["accessories"] = ", ".join(identity.accessories)
        if identity.footwear:
            notes["footwear"] = identity.footwear
        if cast.composite_path:
            notes["composite_path"] = cast.composite_path
        return notes


# ═══════════════════════════════════════════════════════════════════════════════
# UTILITIES
# ═══════════════════════════════════════════════════════════════════════════════


def _sha256(path: Path) -> Optional[str]:
    """Compute SHA-256 hex digest of a file. Returns None if unreadable."""
    try:
        h = hashlib.sha256()
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None
