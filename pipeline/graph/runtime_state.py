from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Iterable, Optional

from media.paths import location_variant_path, safe_state_tag, validate_graph_media_path
from core.telemetry import iso_now

from .materializer import materialize_manifest
from .reference_collector import resolve_cast_state_reference_path
from .schema import NarrativeGraph, Provenance
from .schema_enums import TimeOfDay
from .schema_support import resolve_cast_state_tag
from .store import GraphStore

logger = logging.getLogger(__name__)


def _actor_name(actor: str = "", phase: str = "") -> str:
    if actor and phase:
        return f"{actor}:{phase}"
    return actor or phase


def touch_provenance(
    provenance: Provenance,
    *,
    run_id: str = "",
    actor: str = "",
    phase: str = "",
) -> None:
    """Apply run-scoped mutation metadata to a provenance record."""
    now = iso_now()
    if run_id:
        provenance.run_id = run_id
    if not provenance.created_at:
        provenance.created_at = now
    provenance.last_modified_at = now
    actor_name = _actor_name(actor, phase)
    if actor_name:
        provenance.last_modified_by = actor_name


def iter_graph_provenances(graph: NarrativeGraph) -> Iterable[Provenance]:
    """Yield every provenance record reachable from the canonical graph."""
    if hasattr(graph.project, "provenance"):
        yield graph.project.provenance
    yield graph.world.provenance
    yield graph.visual.provenance

    for registry in (
        graph.cast,
        graph.locations,
        graph.props,
        graph.beats,
        graph.frames,
        graph.dialogue,
    ):
        for node in registry.values():
            if hasattr(node, "provenance"):
                yield node.provenance
            elif isinstance(node, dict) and isinstance(node.get("provenance"), dict):
                yield Provenance.model_validate(node["provenance"])

    for edge in graph.edges:
        if hasattr(edge, "provenance"):
            yield edge.provenance


def stamp_graph_run(
    graph: NarrativeGraph,
    *,
    run_id: str = "",
    actor: str = "",
    phase: str = "",
) -> None:
    """Stamp every graph provenance record with the active run context."""
    for provenance in iter_graph_provenances(graph):
        touch_provenance(provenance, run_id=run_id, actor=actor, phase=phase)


def project_relative_path(project_dir: str | Path, path_value: str | Path | None) -> str | None:
    """Convert a path to a project-relative POSIX string when possible."""
    if path_value is None:
        return None
    path = Path(path_value)
    if not path.is_absolute():
        return path.as_posix()

    project_path = Path(project_dir)
    try:
        return path.relative_to(project_path).as_posix()
    except ValueError:
        return str(path)


def mark_cast_asset(
    graph: NarrativeGraph,
    cast_id: str,
    path_value: str | Path,
    *,
    storage_object_path: str | None = None,
    storage_bucket: str | None = None,
    run_id: str = "",
    actor: str = "",
    phase: str = "",
) -> None:
    cast = graph.cast.get(cast_id)
    if cast is None:
        return
    cast.composite_path = validate_graph_media_path("cast", cast_id, path_value)
    cast.composite_status = "generated"
    if storage_object_path:
        cast.storage_object_path = str(storage_object_path).strip()
    if storage_bucket:
        cast.storage_bucket = str(storage_bucket).strip()
    touch_provenance(cast.provenance, run_id=run_id, actor=actor, phase=phase)


def mark_cast_variant_asset(
    graph: NarrativeGraph,
    cast_id: str,
    state_tag: str,
    path_value: str | Path,
    *,
    age_tag: str = "",
    run_id: str = "",
    actor: str = "",
    phase: str = "",
) -> bool:
    cast = graph.cast.get(cast_id)
    if cast is None:
        return False
    tag = str(state_tag or "").strip()
    if not tag:
        raise ValueError(f"Missing cast variant state tag for {cast_id}")
    age = str(age_tag or "").strip()
    from .schema import CastAgeVariant, CastStateVariant

    age = age or "default"
    age_variant = cast.age_variants.get(age)
    if age_variant is None:
        age_variant = CastAgeVariant(tag=age)
        cast.age_variants[age] = age_variant
    age_variant.tag = age_variant.tag or age
    variants = age_variant.states
    variant = variants.get(tag)
    if variant is None:
        variant = CastStateVariant(parent_node_id=cast_id, state_tag=tag, derived_from="base")
        variants[tag] = variant
    variant.parent_node_id = variant.parent_node_id or cast_id
    variant.state_tag = tag
    variant.derived_from = variant.derived_from or "base"
    media_path = validate_graph_media_path("cast_variant", cast_id, path_value, state_tag=tag, age_tag=age)
    variant.media_path = media_path
    variant.image_path = media_path
    touch_provenance(cast.provenance, run_id=run_id, actor=actor, phase=phase)
    return True


def mark_cast_age_identity_asset(
    graph: NarrativeGraph,
    cast_id: str,
    age_tag: str,
    path_value: str | Path,
    *,
    run_id: str = "",
    actor: str = "",
    phase: str = "",
) -> bool:
    """Record a generated identity-only cast reference for one age tier."""
    age = str(age_tag or "").strip()
    if not age or age == "default":
        mark_cast_asset(
            graph,
            cast_id,
            path_value,
            run_id=run_id,
            actor=actor,
            phase=phase,
        )
        return graph.cast.get(cast_id) is not None

    cast = graph.cast.get(cast_id)
    if cast is None:
        return False
    from .schema import CastAgeVariant

    age_variant = cast.age_variants.get(age)
    if age_variant is None:
        age_variant = CastAgeVariant(tag=age)
        cast.age_variants[age] = age_variant
    age_variant.tag = age_variant.tag or age
    media_path = validate_graph_media_path("cast_age_identity", cast_id, path_value, age_tag=age)
    age_variant.media_path = media_path
    age_variant.image_path = media_path
    touch_provenance(cast.provenance, run_id=run_id, actor=actor, phase=phase)
    return True


def _state_tag_text(value: object) -> str:
    text = str(value or "").strip()
    return text or "base"


def _media_path_text(value: object) -> str:
    return str(value or "").replace("\\", "/").lstrip("/")


def _media_path_basename_matches_id(value: object, entity_id: str) -> bool:
    if not entity_id:
        return True
    stem = Path(_media_path_text(value)).stem
    return stem == entity_id or stem.startswith(f"{entity_id}_")


def _is_cast_state_reference_path(value: object, cast_id: str = "") -> bool:
    text = _media_path_text(value)
    return (
        ("cast/variants/" in text or "cast/states/" in text)
        and "cast/composites/" not in text
        and _media_path_basename_matches_id(value, cast_id)
    )


def _cast_state_media_path(
    cast: object | None,
    state_tag: str,
    *,
    age_tag: str = "",
    project_dir: str | Path | None = None,
) -> str:
    return resolve_cast_state_reference_path(
        cast,
        state_tag=_state_tag_text(state_tag),
        age_tag=age_tag,
        project_dir=project_dir,
    )


def _prop_state_tag(prop: object | None, visible: object) -> str:
    explicit = _state_tag_text(
        getattr(visible, "active_state_tag", "")
        or getattr(visible, "state", "")
    )
    if explicit and explicit != "base":
        return explicit
    variants = getattr(prop, "state_variants", None) or {}
    for attr in ("condition", "condition_or_action", "condition_detail"):
        token = _state_tag_text(getattr(visible, attr, "")).lower().replace("-", "_").replace(" ", "_")
        if token in variants:
            return token
    return explicit or "base"


def _prop_state_media_path(prop: object | None, state_tag: str) -> str:
    if prop is None:
        return ""
    tag = _state_tag_text(state_tag)
    variant = (getattr(prop, "state_variants", None) or {}).get(tag)
    for value in (
        getattr(variant, "media_path", None) if variant is not None else None,
        getattr(variant, "image_path", None) if variant is not None else None,
    ):
        text = str(value or "").strip()
        if text:
            return text
    # No media for this state. The base image is the natural fallback for the
    # synthetic "base" state, but it also serves a non-base state whose variant
    # was declared yet never generated: returning "" there drops the prop from
    # the reference pack entirely, so the prop vanishes from the frame. Falling
    # back to the base image keeps the prop's identity reference present while
    # the desired state stays carried in the prompt text.
    return str(getattr(prop, "image_path", "") or "").strip()


def _location_media_path(location: object | None) -> str:
    if location is None:
        return ""
    for value in (
        getattr(location, "media_path", None),
        getattr(location, "primary_image_path", None),
        getattr(location, "storage_object_path", None),
    ):
        text = str(value or "").strip()
        if text:
            return text
    return ""


def propagate_cast_state_continuity(graph: NarrativeGraph) -> int:
    """Forward-fill each cast member's visual state across the frames of a scene.

    A non-base state (e.g. "bloodied", "soaked") is authored once on the frame
    where it begins, but the cast stays in that state on later frames until a
    new state is authored. Writers routinely omit the tag on those later frames,
    which leaves them at the "base" default and silently reverts the look. This
    pass carries the last authored non-base state forward so every frame the
    cast appears in renders the correct state.

    Scope is per-scene: state resets at each scene boundary, matching the
    parser's `scene_cast_defaults` semantics. A bare "base" is ambiguous
    (both authoring paths always emit a value, defaulting to base), so it is
    treated as continuation of the prior state — a deliberate mid-scene
    return to base is authored with the sentinel tag "base_reset" (or
    "restore_base"), which renders as base and stops the forward-fill carry.

    `active_age` carries the same hazard: a non-default age (flashback, time
    skip) is authored once and must persist on later same-scene frames that
    omit it, otherwise the appearance silently reverts to the cast's default
    age. It is forward-filled with the same per-scene scope.
    """
    frames = getattr(graph, "frames", {}) or {}
    order = [fid for fid in (getattr(graph, "frame_order", None) or []) if fid in frames]
    seen = set(order)
    order.extend(fid for fid in frames if fid not in seen)

    changed = 0
    last_state: dict[str, str] = {}
    last_age: dict[str, str] = {}
    current_scene = object()  # sentinel: differs from any real scene_id
    for frame_id in order:
        frame = frames.get(frame_id)
        if frame is None:
            continue
        scene_id = str(getattr(frame, "scene_id", "") or "")
        if scene_id != current_scene:
            current_scene = scene_id
            last_state = {}
            last_age = {}
        for visible in getattr(frame, "cast_visible", []) or []:
            cast_id = str(getattr(visible, "cast_id", "") or "").strip()
            if not cast_id:
                continue
            resolved = resolve_cast_state_tag(
                getattr(visible, "active_state_tag", ""),
                getattr(visible, "state", ""),
            )
            if resolved in {"base_reset", "restore_base"}:
                # Authored reversion sentinel: renders as base and stops the
                # forward-fill carry for this cast from here on.
                visible.active_state_tag = "base"
                visible.state = "base"
                last_state[cast_id] = "base"
                changed += 1
            elif resolved and resolved != "base":
                last_state[cast_id] = resolved
            else:
                inherited = last_state.get(cast_id)
                if inherited and inherited != "base":
                    visible.active_state_tag = inherited
                    visible.state = inherited
                    changed += 1
            age = str(getattr(visible, "active_age", "") or "").strip()
            if age:
                last_age[cast_id] = age
            else:
                inherited_age = last_age.get(cast_id)
                if inherited_age:
                    visible.active_age = inherited_age
                    changed += 1
    _warn_cast_state_flicker(frames, order)
    return changed


def _warn_cast_state_flicker(frames: dict, order: list[str]) -> None:
    """Advisory wardrobe-continuity check (log-only).

    The legacy quality gates are disabled and the cast_state_tracker agent is
    NOT LOADED, so state continuity has no checker at all. This flags the two
    cheap-to-detect failure smells after forward-fill: a state held for
    exactly one frame between two frames of another state (likely flicker,
    not story), and a cast changing state more than 3 times in one scene.
    """
    sequences: dict[tuple[str, str], list[str]] = {}
    for frame_id in order:
        frame = frames.get(frame_id)
        if frame is None:
            continue
        scene_id = str(getattr(frame, "scene_id", "") or "")
        for visible in getattr(frame, "cast_visible", []) or []:
            cast_id = str(getattr(visible, "cast_id", "") or "").strip()
            if not cast_id:
                continue
            state = str(getattr(visible, "active_state_tag", "") or "base").strip() or "base"
            sequences.setdefault((scene_id, cast_id), []).append(state)
    for (scene_id, cast_id), seq in sequences.items():
        changes = sum(1 for a, b in zip(seq, seq[1:]) if a != b)
        if changes > 3:
            logger.warning(
                "cast_state_churn cast=%s scene=%s changes=%d — verify the wardrobe arc is intentional",
                cast_id, scene_id, changes,
            )
        for i in range(1, len(seq) - 1):
            if seq[i] != seq[i - 1] and seq[i - 1] == seq[i + 1]:
                logger.warning(
                    "cast_state_flicker cast=%s scene=%s state=%s held for a single frame between '%s' frames",
                    cast_id, scene_id, seq[i], seq[i - 1],
                )
                break


def propagate_prop_state_continuity(graph: NarrativeGraph) -> int:
    """Forward-fill each prop's visual state across the frames of a scene.

    Props have the same omit-reverts-to-default hazard as cast: a non-base prop
    state (e.g. "cracked_sparking", "open_photo_visible") is authored on the
    frame where it begins and persists until a new state is authored, but
    writers routinely omit the tag on later frames, stranding them at "base".
    This is the prop analogue of `propagate_cast_state_continuity`, with the
    same per-scene scope.

    The current frame's authored state is read through `_prop_state_tag`, which
    also honours condition-token authoring, so a frame that expresses the state
    via `condition`/`condition_or_action` is treated as authored and is not
    overwritten by an inherited value.
    """
    frames = getattr(graph, "frames", {}) or {}
    order = [fid for fid in (getattr(graph, "frame_order", None) or []) if fid in frames]
    seen = set(order)
    order.extend(fid for fid in frames if fid not in seen)

    props = getattr(graph, "props", {}) or {}
    changed = 0
    last_state: dict[str, str] = {}
    current_scene = object()  # sentinel: differs from any real scene_id
    for frame_id in order:
        frame = frames.get(frame_id)
        if frame is None:
            continue
        scene_id = str(getattr(frame, "scene_id", "") or "")
        if scene_id != current_scene:
            current_scene = scene_id
            last_state = {}
        for visible in getattr(frame, "prop_visible", []) or []:
            prop_id = str(getattr(visible, "prop_id", "") or "").strip()
            if not prop_id:
                continue
            resolved = _prop_state_tag(props.get(prop_id), visible)
            if resolved and resolved != "base":
                last_state[prop_id] = resolved
                continue
            inherited = last_state.get(prop_id)
            if inherited and inherited != "base":
                visible.active_state_tag = inherited
                visible.state = inherited
                changed += 1
    return changed


def _coerce_time_of_day(value: Any) -> Optional[TimeOfDay]:
    """Coerce an enum / str / None into a TimeOfDay, or None when unrecognized."""
    if value is None or value == "":
        return None
    if isinstance(value, TimeOfDay):
        return value
    token = str(getattr(value, "value", value) or "").strip().lower()
    try:
        return TimeOfDay(token)
    except ValueError:
        return None


def propagate_time_of_day_continuity(graph: NarrativeGraph) -> int:
    """Forward-fill ``time_of_day`` across the frames of a scene.

    time_of_day is scene-stable by default (the scene establishes it; a frame
    overrides only for a deliberate time-passage beat), but writers routinely
    omit it on later frames — leaving them at None, which drops the time anchor
    and lets the rendered look drift shot-to-shot (the test_21 frames 12-14
    symptom). This carries the scene's time_of_day (and any mid-scene override)
    forward so every frame in a continuous scene shares one time of day.

    Per-scene scope: resets at each scene boundary, seeded from the scene/beat's
    declared ``time_of_day`` so a scene's opening frame inherits the baseline.
    Only fills OMISSIONS — an explicitly authored per-frame time_of_day is kept
    and becomes the new carry-forward value. Mirrors
    :func:`propagate_cast_state_continuity`.
    """
    frames = getattr(graph, "frames", {}) or {}
    order = [fid for fid in (getattr(graph, "frame_order", None) or []) if fid in frames]
    seen = set(order)
    order.extend(fid for fid in frames if fid not in seen)

    beats = getattr(graph, "beats", {}) or {}
    changed = 0
    last_tod: Optional[TimeOfDay] = None
    current_scene = object()  # sentinel: differs from any real scene_id
    for frame_id in order:
        frame = frames.get(frame_id)
        if frame is None:
            continue
        scene_id = str(getattr(frame, "scene_id", "") or "")
        if scene_id != current_scene:
            current_scene = scene_id
            beat = beats.get(scene_id)
            last_tod = _coerce_time_of_day(getattr(beat, "time_of_day", None)) if beat is not None else None
        authored = _coerce_time_of_day(getattr(frame, "time_of_day", None))
        if authored is not None:
            last_tod = authored
        elif last_tod is not None:
            frame.time_of_day = last_tod
            changed += 1
    return changed


def propagate_location_atmosphere_continuity(graph: NarrativeGraph) -> int:
    """Forward-fill per-frame location atmosphere/lighting overrides within a scene.

    ``location_atmosphere_override`` / ``location_lighting_override`` are per-frame
    environment deviations authored once and meant to persist (a scene that turns
    smoky or dims stays that way), but writers omit them on later frames, reverting
    the look to the location default and drifting the background shot-to-shot. This
    carries the last authored value per field forward within the scene.

    Per-scene scope; an empty field is treated as omitted (inherit the prior
    value), a non-empty field as a new authored value (carry it forward). Mirrors
    :func:`propagate_cast_state_continuity`.
    """
    frames = getattr(graph, "frames", {}) or {}
    order = [fid for fid in (getattr(graph, "frame_order", None) or []) if fid in frames]
    seen = set(order)
    order.extend(fid for fid in frames if fid not in seen)

    fields = ("location_atmosphere_override", "location_lighting_override")
    changed = 0
    last: dict[str, str] = {}
    current_scene = object()  # sentinel
    for frame_id in order:
        frame = frames.get(frame_id)
        if frame is None:
            continue
        scene_id = str(getattr(frame, "scene_id", "") or "")
        if scene_id != current_scene:
            current_scene = scene_id
            last = {}
        for field in fields:
            authored = str(getattr(frame, field, "") or "").strip()
            if authored:
                last[field] = authored
            elif last.get(field):
                setattr(frame, field, last[field])
                changed += 1
    return changed


def refresh_frame_cast_media_paths(
    graph: NarrativeGraph,
    *,
    project_dir: str | Path | None = None,
) -> int:
    """Fill frame-owned cast reference paths from active cast state variants.

    Frame generation reads `FrameCastVisible.media_path` and
    `FramePromptNode.cast_media_paths` directly. Phase 4 updates entity-level
    cast/variant media after the frame nodes already exist, so this projection
    keeps frame-owned media in sync without making prompt assembly fall back to
    cast-node fields.
    """
    changed = 0
    prompt_nodes = getattr(graph, "frame_prompt_nodes", {}) or {}
    for frame_id, frame in (getattr(graph, "frames", {}) or {}).items():
        prompt_node = prompt_nodes.get(frame_id)
        prompt_cast_paths = dict(getattr(prompt_node, "cast_media_paths", {}) or {}) if prompt_node else {}
        for visible in getattr(frame, "cast_visible", []) or []:
            cast_id = str(getattr(visible, "cast_id", "") or "").strip()
            if not cast_id:
                continue
            state_tag = _state_tag_text(
                resolve_cast_state_tag(
                    getattr(visible, "active_state_tag", ""),
                    getattr(visible, "state", ""),
                )
                or getattr(visible, "clothing_state", "")
            )
            age_tag = str(getattr(visible, "active_age", "") or "").strip()
            cast = (getattr(graph, "cast", {}) or {}).get(cast_id)
            desired = _cast_state_media_path(cast, state_tag, age_tag=age_tag, project_dir=project_dir)
            current = str(getattr(visible, "media_path", "") or "").strip()
            if not desired:
                if current.startswith("cast/composites/"):
                    visible.media_path = None
                    changed += 1
                if prompt_node is not None and prompt_cast_paths.pop(cast_id, None):
                    changed += 1
                continue
            if current != desired:
                visible.media_path = desired
                current = desired
                changed += 1
            if prompt_node is not None and current and prompt_cast_paths.get(cast_id) != current:
                prompt_cast_paths[cast_id] = current
                changed += 1
        if prompt_node is not None and prompt_cast_paths != (getattr(prompt_node, "cast_media_paths", {}) or {}):
            prompt_node.cast_media_paths = prompt_cast_paths
    return changed


def refresh_frame_prop_media_paths(graph: NarrativeGraph) -> int:
    """Fill frame-owned prop references from the frame's active prop state.

    Frame generation reads `FramePropVisible.media_path` and
    `FramePromptNode.prop_media_paths`. Prop node images are only a fallback for
    the synthetic `base` state; non-base prop state variants must be selected by
    the FrameNode record.
    """
    changed = 0
    prompt_nodes = getattr(graph, "frame_prompt_nodes", {}) or {}
    for frame_id, frame in (getattr(graph, "frames", {}) or {}).items():
        prompt_node = prompt_nodes.get(frame_id)
        prompt_prop_paths = dict(getattr(prompt_node, "prop_media_paths", {}) or {}) if prompt_node else {}
        for visible in getattr(frame, "prop_visible", []) or []:
            prop_id = str(getattr(visible, "prop_id", "") or "").strip()
            if not prop_id:
                continue
            prop = (getattr(graph, "props", {}) or {}).get(prop_id)
            state_tag = _prop_state_tag(prop, visible)
            desired = _prop_state_media_path(prop, state_tag)
            if state_tag and getattr(visible, "active_state_tag", "") != state_tag:
                visible.active_state_tag = state_tag
                changed += 1
            if state_tag and getattr(visible, "state", "") != state_tag:
                visible.state = state_tag
                changed += 1
            if not desired:
                continue
            current = str(getattr(visible, "media_path", "") or "").strip()
            base_path = str(getattr(prop, "image_path", "") or "").strip() if prop is not None else ""
            should_replace = (
                not current
                or current == base_path
                or current.startswith("props/generated/")
            )
            if current != desired and should_replace:
                visible.media_path = desired
                current = desired
                changed += 1
            if prompt_node is not None and current and prompt_prop_paths.get(prop_id) != current:
                prompt_prop_paths[prop_id] = current
                changed += 1
        if prompt_node is not None and prompt_prop_paths != (getattr(prompt_node, "prop_media_paths", {}) or {}):
            prompt_node.prop_media_paths = prompt_prop_paths
    return changed


def reconcile_frame_camera_facing(graph: NarrativeGraph) -> int:
    """Make the directional ENGINE the single source of truth for camera_facing.

    Per the directional contract, agents may only choose camera location/view and
    cast location/posture — they do NOT author the rendered cardinal. The engine
    deterministically solves the camera's world-cardinal from the frame's
    room-intent (``scene_intent``). Historically the LLM-authored
    ``frame.camera_facing`` text could DISAGREE with that solve (e.g. authored
    "north" while the engine solved "south"), so the rendered directional cell,
    the stored label, and the report all diverged — the root of directional
    background drift.

    This pass writes the engine-solved facing back onto ``frame.camera_facing`` for
    every frame that carries a ``scene_intent``, so stored label == engine ==
    dissected cell (``refresh_frame_location_media_paths``, run AFTER this) ==
    report. Mirrors ``ReferenceImageCollector._resolve_camera_facing`` exactly,
    including the above/low -> horizontal look-cardinal handling. Frames without a
    room-intent keep their authored facing (legacy path). Fully fail-safe: any
    engine error leaves the frame untouched and never breaks the build.

    Returns the count of frames whose camera_facing was changed.
    """
    from pipeline.graph.directional_bridge import (
        resolve_floorplan_location,
        solve_frame_geometry,
    )

    changed = 0
    for frame in (getattr(graph, "frames", {}) or {}).values():
        if getattr(frame, "scene_intent", None) is None:
            continue
        location_id = str(getattr(frame, "location_id", "") or "").strip()
        fp_loc = resolve_floorplan_location(graph, location_id)
        if fp_loc is None:
            continue
        try:
            solve = solve_frame_geometry(fp_loc, frame)
        except Exception:  # noqa: bare-except-ok - engine failure must not break the build
            solve = None
        if not solve:
            continue
        engine_facing = str(solve.get("camera_facing", "") or "").strip()
        # Vertical shots solve to "above"/"low" (no cardinal cell); fall back to
        # the camera's horizontal look-cardinal so the stored facing still maps to
        # a real directional view — identical to the reference collector.
        if engine_facing.lower() in {"above", "low"}:
            horizontal = str(((solve.get("camera") or {}).get("cardinal") or "")).strip()
            if horizontal:
                engine_facing = horizontal
        if engine_facing and engine_facing != str(getattr(frame, "camera_facing", "") or "").strip():
            frame.camera_facing = engine_facing
            changed += 1
    return changed


def _frame_location_media_path(sublocation: object | None, frame: object | None) -> str:
    """Resolve the per-frame location reference: the DISSECTED single-direction
    cardinal cell matching the frame's camera_facing, NOT the whole 2x2 grid.

    The frame is conditioned on one camera direction, so its background reference
    must be the dissected cell (``locations/variants/<id>_<facing>.png``) for that
    direction. Falls back to the location's primary image (the grid) only when no
    directional cell is resolvable, so a project without dissection still renders.
    """
    if sublocation is None:
        return ""
    # normalize_camera_facing returns "" for missing/unknown (NOT a default tag),
    # so a frame with no facing correctly falls back to the grid primary below
    # instead of fabricating a "<id>_variant.png" path.
    from pipeline.graph.directional import normalize_camera_facing

    raw_facing = str(getattr(frame, "camera_facing", "") or "").strip() if frame is not None else ""
    facing = normalize_camera_facing(raw_facing) if raw_facing else ""
    if facing:
        # Prefer the variant the node records (durable, survives asset unlink).
        variants = getattr(sublocation, "direction_variants", None) or {}
        variant = variants.get(facing)
        variant_path = str(getattr(variant, "media_path", "") or "").strip() if variant is not None else ""
        if variant_path:
            return variant_path
        # Else the canonical dissected-cell path by convention.
        loc_id = str(getattr(sublocation, "location_id", "") or "").strip()
        if loc_id:
            return location_variant_path(loc_id, facing)
    # No directional cell — fall back to the primary (grid) image.
    return _location_media_path(sublocation)


def refresh_frame_location_media_paths(graph: NarrativeGraph) -> int:
    """Fill frame prompt location media from the exact FrameNode location id.

    Uses the per-frame DISSECTED cardinal cell (by camera_facing), not the grid,
    so the background reference the generator receives is the single-direction
    view — preventing the whole-grid pointer from leaking into frame gen.
    """
    changed = 0
    prompt_nodes = getattr(graph, "frame_prompt_nodes", {}) or {}
    sublocations = getattr(graph, "sublocations", {}) or {}
    for frame_id, frame in (getattr(graph, "frames", {}) or {}).items():
        location_id = str(getattr(frame, "location_id", "") or "").strip()
        prompt_node = prompt_nodes.get(frame_id)
        if prompt_node is None:
            continue
        if not location_id or location_id not in sublocations:
            if getattr(prompt_node, "location_media_paths", {}) or {}:
                prompt_node.location_media_paths = {}
                changed += 1
            continue
        desired = _frame_location_media_path(sublocations.get(location_id), frame)
        next_paths = {location_id: desired} if desired else {}
        if next_paths != (getattr(prompt_node, "location_media_paths", {}) or {}):
            prompt_node.location_media_paths = next_paths
            changed += 1
    return changed


def mark_location_asset(
    graph: NarrativeGraph,
    location_id: str,
    path_value: str | Path,
    *,
    storage_object_path: str | None = None,
    storage_bucket: str | None = None,
    run_id: str = "",
    actor: str = "",
    phase: str = "",
) -> None:
    location = graph.locations.get(location_id)
    if location is None:
        location = (getattr(graph, "sublocations", {}) or {}).get(location_id)
    if location is None:
        return
    location.primary_image_path = validate_graph_media_path("location", location_id, path_value)
    if hasattr(location, "media_path"):
        location.media_path = location.primary_image_path
    if hasattr(location, "image_status"):
        location.image_status = "generated"
    if storage_object_path:
        location.storage_object_path = str(storage_object_path).strip()
    if storage_bucket:
        location.storage_bucket = str(storage_bucket).strip()
    touch_provenance(location.provenance, run_id=run_id, actor=actor, phase=phase)


def mark_location_view_variant_asset(
    graph: NarrativeGraph,
    location_id: str,
    view_key: str,
    *,
    run_id: str = "",
    actor: str = "",
    phase: str = "",
) -> bool:
    """Persist one canonical location-grid view cell onto a location node.

    ``direction_variants`` is the legacy serialized field name; its keys may now
    be cardinal directions or shot-spectrum keys such as ``mid_eye``.  Keeping
    publication behind this view-oriented function prevents new callers from
    baking the retired four-direction assumption into their code.
    """
    node = graph.locations.get(location_id)
    if node is None:
        node = (getattr(graph, "sublocations", {}) or {}).get(location_id)
    if node is None or not hasattr(node, "direction_variants"):
        return False
    normalized_key = safe_state_tag(view_key)
    if not normalized_key:
        raise ValueError(f"Missing view key for location variant {location_id}")
    from .location_variant_keys import (
        classify_location_variant_key,
        dual_write_location_variant,
        legacy_mirror_enabled,
    )
    from .schema import LocationViewVariant

    media = location_variant_path(location_id, normalized_key)
    kind = classify_location_variant_key(normalized_key)
    # Prefer first-class bags for lookup
    existing = None
    if kind == "cardinal" and isinstance(getattr(node, "cardinal_views", None), dict):
        existing = node.cardinal_views.get(normalized_key) or node.cardinal_views.get(
            normalized_key.replace("facing", "")
        )
    if kind == "coverage" and isinstance(getattr(node, "coverage_views", None), dict):
        existing = node.coverage_views.get(normalized_key)
    if existing is None:
        existing = node.direction_variants.get(normalized_key)
    variant = existing
    if variant is None:
        variant = LocationViewVariant(
            parent_node_id=location_id, state_tag=normalized_key
        )
    variant.parent_node_id = variant.parent_node_id or location_id
    variant.state_tag = normalized_key
    variant.media_path = media
    variant.image_path = media
    dual_write_location_variant(
        node,
        normalized_key,
        variant,
        legacy_mirror=legacy_mirror_enabled(),
    )
    touch_provenance(node.provenance, run_id=run_id, actor=actor, phase=phase)
    return True


def mark_location_direction_variant_asset(
    graph: NarrativeGraph,
    location_id: str,
    direction: str,
    *,
    run_id: str = "",
    actor: str = "",
    phase: str = "",
) -> bool:
    """Backward-compatible name for :func:`mark_location_view_variant_asset`."""

    return mark_location_view_variant_asset(
        graph,
        location_id,
        direction,
        run_id=run_id,
        actor=actor,
        phase=phase,
    )


def mark_prop_asset(
    graph: NarrativeGraph,
    prop_id: str,
    path_value: str | Path,
    *,
    storage_object_path: str | None = None,
    storage_bucket: str | None = None,
    run_id: str = "",
    actor: str = "",
    phase: str = "",
) -> None:
    prop = graph.props.get(prop_id)
    if prop is None:
        return
    prop.image_path = validate_graph_media_path("prop", prop_id, path_value)
    prop.image_status = "generated"
    if storage_object_path:
        prop.storage_object_path = str(storage_object_path).strip()
    if storage_bucket:
        prop.storage_bucket = str(storage_bucket).strip()
    touch_provenance(prop.provenance, run_id=run_id, actor=actor, phase=phase)


def mark_prop_variant_asset(
    graph: NarrativeGraph,
    prop_id: str,
    state_tag: str,
    path_value: str | Path,
    *,
    run_id: str = "",
    actor: str = "",
    phase: str = "",
) -> bool:
    prop = graph.props.get(prop_id)
    if prop is None:
        return False
    tag = str(state_tag or "").strip()
    if not tag:
        raise ValueError(f"Missing prop variant state tag for {prop_id}")
    from .schema import PropStateVariant

    variant = prop.state_variants.get(tag)
    if variant is None:
        variant = PropStateVariant(parent_node_id=prop_id, state_tag=tag, derived_from="base")
        prop.state_variants[tag] = variant
    variant.parent_node_id = variant.parent_node_id or prop_id
    variant.state_tag = tag
    variant.derived_from = variant.derived_from or "base"
    media_path = validate_graph_media_path("prop_variant", prop_id, path_value, state_tag=tag)
    variant.media_path = media_path
    variant.image_path = media_path
    touch_provenance(prop.provenance, run_id=run_id, actor=actor, phase=phase)
    return True


def mark_frame_composed(
    graph: NarrativeGraph,
    frame_id: str,
    path_value: str | Path,
    *,
    refs_used: list[str] | None = None,
    storage_object_path: str | None = None,
    storage_bucket: str | None = None,
    run_id: str = "",
    actor: str = "",
    phase: str = "",
) -> None:
    frame = graph.frames.get(frame_id)
    if frame is None:
        logger.warning("mark_frame_composed_missing_frame", extra={"frame_id": frame_id})
        return
    frame.composed_image_path = validate_graph_media_path("frame_image", frame_id, path_value)
    if refs_used is not None:
        frame.refs_used = list(refs_used)
    frame.status = "image_composed"
    if storage_object_path:
        frame.storage_object_path = str(storage_object_path).strip()
    if storage_bucket:
        frame.storage_bucket = str(storage_bucket).strip()
    touch_provenance(frame.provenance, run_id=run_id, actor=actor, phase=phase)


def mark_frame_video(
    graph: NarrativeGraph,
    frame_id: str,
    path_value: str | Path,
    *,
    storage_object_path: str | None = None,
    storage_bucket: str | None = None,
    run_id: str = "",
    actor: str = "",
    phase: str = "",
) -> None:
    frame = graph.frames.get(frame_id)
    if frame is None:
        logger.warning("mark_frame_video_missing_frame", extra={"frame_id": frame_id})
        return
    frame.video_path = validate_graph_media_path("frame_video", frame_id, path_value)
    frame.status = "video_complete"
    # Frame video patches `video_storage_*` (NOT `storage_*`) so it never
    # collides with the image-composed pointer set by `mark_frame_composed`.
    if storage_object_path:
        frame.video_storage_object_path = str(storage_object_path).strip()
    if storage_bucket:
        frame.video_storage_bucket = str(storage_bucket).strip()
    touch_provenance(frame.provenance, run_id=run_id, actor=actor, phase=phase)


def save_graph_projection(
    graph: NarrativeGraph,
    project_dir: str | Path,
    *,
    store: GraphStore | None = None,
) -> Path:
    """Persist the canonical graph and refresh the manifest projection."""
    from .frame_dialogue import (
        backfill_frame_dialogue_cast_ids,
        propagate_dialogue_environment_continuity,
    )

    project_path = Path(project_dir)
    graph_store = store or GraphStore(project_path)
    propagate_cast_state_continuity(graph)
    propagate_prop_state_continuity(graph)
    propagate_time_of_day_continuity(graph)
    propagate_location_atmosphere_continuity(graph)
    backfill_frame_dialogue_cast_ids(graph)
    propagate_dialogue_environment_continuity(graph)
    # Engine is the source of truth for camera_facing — reconcile BEFORE resolving
    # the per-frame location cell so the dissected cardinal matches the engine solve.
    reconcile_frame_camera_facing(graph)
    refresh_frame_cast_media_paths(graph, project_dir=project_path)
    refresh_frame_prop_media_paths(graph)
    refresh_frame_location_media_paths(graph)
    graph_store.save(graph)
    materialize_manifest(graph, project_path / "project_manifest.json")
    return graph_store.graph_path
