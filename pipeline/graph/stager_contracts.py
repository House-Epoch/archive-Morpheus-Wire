"""Q2c — Stage 1 story bullets × Scene Stager × FCW strong contracts.

Under the Scene→Beat→Frame ontology (and Stage 1 beat-only), **story bullets**
are the beat story atoms (kind_hint / line / cast_hint / prop_hint /
has_dialogue). Camera shells are N generation slots; stager emits **exactly N**
markers with May-era routing maps; FCW must receive those maps per call
(16996054 lineage).

Pure helpers — no LLM, no I/O.
"""

from __future__ import annotations

import json
import re
from typing import Any, Mapping, MutableMapping, Optional, Sequence

# Maps FCW must see (truth-pass fails if the user fragment drops these labels).
FCW_REQUIRED_STAGER_MAP_LABELS: tuple[str, ...] = (
    "cam_direction",
    "stager_looking_at_map",
    "stager_facing_towards_map",
    "stager_eye_direction_map",
    "stager_screen_position_map",
)

STAGER_MAP_KEYS: tuple[str, ...] = (
    "looking_at_map",
    "facing_towards_map",
    "eye_direction_map",
    "screen_position_map",
)


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    return [value]


def _str_ids(values: Any) -> list[str]:
    out: list[str] = []
    for item in _as_list(values):
        text = str(item or "").strip()
        if text and text not in out:
            out.append(text)
    return out


def story_bullets_from_scene(scene: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Project Stage 1 story bullets for a scene.

    Preference order:
      1. Explicit ``scene['story_bullets']``
      2. ``frame_blueprints`` with story fields (legacy frame invent / shells)
      3. One synthetic bullet from scene-level beat atom fields (beat-only)

    Under beat-only, camera shells often have empty ``description``; the scene
    header carries ``kind_hint`` / ``line`` / dialogue flags from the skeleton.
    """
    explicit = scene.get("story_bullets")
    if isinstance(explicit, list) and explicit:
        bullets: list[dict[str, Any]] = []
        for index, raw in enumerate(explicit, start=1):
            if not isinstance(raw, Mapping):
                continue
            bullets.append(_normalize_bullet(raw, default_index=index))
        if bullets:
            return bullets

    blueprints = scene.get("frame_blueprints") or []
    if isinstance(blueprints, list) and blueprints:
        bullets = []
        for index, bp in enumerate(blueprints, start=1):
            if not isinstance(bp, Mapping):
                continue
            bullets.append(
                _normalize_bullet(
                    {
                        "local_index": bp.get("local_frame") or index,
                        "kind_hint": bp.get("shot_type_tag") or bp.get("kind_hint") or "",
                        "line": bp.get("description") or bp.get("line") or "",
                        "cast_hint": bp.get("cast_in_frame") or [],
                        "prop_hint": bp.get("prop_in_frame") or [],
                        "has_dialogue": bp.get("has_dialogue"),
                        "dialogue_gist": bp.get("dialogue") or "",
                    },
                    default_index=index,
                )
            )
        # If every blueprint is an empty camera shell, fall through to scene atom.
        if any(str(b.get("line") or "").strip() for b in bullets):
            return bullets

    # Scene-level beat atom (v1 dual-read: BeatNode-as-scene).
    line = str(
        scene.get("line")
        or scene.get("what_happens")
        or scene.get("description")
        or ""
    ).strip()
    kind = str(scene.get("kind_hint") or scene.get("shot_type_tag") or "").strip()
    has_dialogue = scene.get("has_dialogue")
    if has_dialogue is None:
        has_dialogue = bool(str(scene.get("dialogue_gist") or "").strip())
    cast_hint = _str_ids(scene.get("cast_hint") or scene.get("cast_in_scene") or [])
    prop_hint = _str_ids(scene.get("prop_hint") or scene.get("prop_in_scene") or [])
    if not any((line, kind, cast_hint, prop_hint, has_dialogue)):
        return []
    return [
        _normalize_bullet(
            {
                "local_index": 1,
                "kind_hint": kind,
                "line": line,
                "cast_hint": cast_hint,
                "prop_hint": prop_hint,
                "has_dialogue": bool(has_dialogue),
                "dialogue_gist": scene.get("dialogue_gist") or "",
            },
            default_index=1,
        )
    ]


def _normalize_bullet(raw: Mapping[str, Any], *, default_index: int) -> dict[str, Any]:
    try:
        local = int(raw.get("local_index") or raw.get("local_frame") or default_index)
    except (TypeError, ValueError):
        local = default_index
    has_dialogue = raw.get("has_dialogue")
    if isinstance(has_dialogue, str):
        has_dialogue = has_dialogue.strip().lower() in {"1", "true", "yes", "y"}
    return {
        "local_index": max(1, local),
        "kind_hint": str(raw.get("kind_hint") or "").strip(),
        "line": str(raw.get("line") or raw.get("description") or "").strip(),
        "cast_hint": _str_ids(raw.get("cast_hint") or raw.get("cast_in_frame") or []),
        "prop_hint": _str_ids(raw.get("prop_hint") or raw.get("prop_in_frame") or []),
        "has_dialogue": bool(has_dialogue),
        "dialogue_gist": str(raw.get("dialogue_gist") or raw.get("dialogue") or "").strip(),
    }


def ensure_marker_count(
    markers: Sequence[Mapping[str, Any]] | None,
    frame_count: int,
    *,
    scene: Optional[Mapping[str, Any]] = None,
) -> list[dict[str, Any]]:
    """Force marker list length to ``frame_count`` (pad/truncate), preserving order."""
    n = max(1, int(frame_count or 1))
    base = [dict(m) for m in (markers or []) if isinstance(m, Mapping)]
    if len(base) == n:
        out = base
    elif len(base) > n:
        out = base[:n]
    else:
        out = list(base)
        scene = scene or {}
        cast = _str_ids(scene.get("cast_in_scene") or [])
        props = _str_ids(scene.get("prop_in_scene") or [])
        while len(out) < n:
            i = len(out)
            template = dict(out[-1]) if out else {}
            template["local_frame"] = i + 1
            template.setdefault("cast_in_frame", cast or ["cast_unknown"])
            template.setdefault("prop_in_frame", props[:2])
            template.setdefault("cam_direction", ["east", "west", "north", "south"][i % 4])
            template.setdefault("has_dialogue", False)
            out.append(template)

    for index, marker in enumerate(out):
        marker["local_frame"] = index + 1
    return out


def seed_markers_from_bullets(
    bullets: Sequence[Mapping[str, Any]],
    frame_count: int,
    *,
    scene: Optional[Mapping[str, Any]] = None,
) -> list[dict[str, Any]]:
    """Build N markers seeded from story bullets (1:1 when counts match; else cycle)."""
    scene = scene or {}
    n = max(1, int(frame_count or 1))
    bullets = list(bullets or [])
    cast_scene = _str_ids(scene.get("cast_in_scene") or [])
    prop_scene = _str_ids(scene.get("prop_in_scene") or [])
    markers: list[dict[str, Any]] = []
    for i in range(n):
        bullet = bullets[i] if i < len(bullets) else (bullets[-1] if bullets else {})
        if not isinstance(bullet, Mapping):
            bullet = {}
        cast_ids = _str_ids(bullet.get("cast_hint") or cast_scene) or cast_scene or ["cast_unknown"]
        prop_ids = _str_ids(bullet.get("prop_hint") or prop_scene)
        has_dialogue = bool(bullet.get("has_dialogue"))
        primary = cast_ids[0] if cast_ids else ""
        looking = {primary: cast_ids[1] if len(cast_ids) > 1 else "scene"} if primary else {}
        facing = {primary: "forward"} if primary else {}
        eye = {primary: "at_target" if has_dialogue and len(cast_ids) > 1 else "forward"} if primary else {}
        screen = {cid: ("frame_center" if j == 0 else "frame_right_third") for j, cid in enumerate(cast_ids)}
        markers.append(
            {
                "local_frame": i + 1,
                "cast_in_frame": cast_ids,
                "prop_in_frame": prop_ids,
                "cam_direction": ["east", "west", "north", "south", "above"][i % 5],
                "looking_at_map": looking,
                "facing_towards_map": facing,
                "eye_direction_map": eye,
                "screen_position_map": screen,
                "has_dialogue": has_dialogue,
                "description": str(bullet.get("line") or "").strip(),
                "shot_type_tag": str(bullet.get("kind_hint") or "").strip(),
                "dialogue": str(bullet.get("dialogue_gist") or "").strip(),
                "_from_story_bullet": True,
            }
        )
    return markers


def normalize_stager_payload(
    payload: Mapping[str, Any] | None,
    *,
    scene: Mapping[str, Any],
    fill_maps: Any = None,
) -> dict[str, Any]:
    """Normalize stager JSON: exact N markers, strong maps present, bullet seeds.

    ``fill_maps`` is optional callable matching
    ``_fill_stage1_frame_maps(cast_ids, local_frame, has_dialogue=..., ...)``.
    When omitted, maps are left as-is if present, else minimally seeded.
    """
    sid = str(scene.get("scene_id") or (payload or {}).get("scene_id") or "")
    frame_count = int(scene.get("frame_count") or 1)
    bullets = story_bullets_from_scene(scene)
    raw_markers = []
    if isinstance(payload, Mapping):
        raw_markers = [m for m in (payload.get("markers") or []) if isinstance(m, Mapping)]

    if not raw_markers:
        raw_markers = seed_markers_from_bullets(bullets, frame_count, scene=scene)
    markers = ensure_marker_count(raw_markers, frame_count, scene=scene)

    # Merge bullet story seeds onto markers (description / has_dialogue / cast).
    for index, marker in enumerate(markers):
        bullet = bullets[index] if index < len(bullets) else (bullets[-1] if bullets else {})
        if not isinstance(bullet, Mapping):
            bullet = {}
        if not str(marker.get("description") or "").strip() and bullet.get("line"):
            marker["description"] = str(bullet.get("line") or "")
        if not str(marker.get("shot_type_tag") or "").strip() and bullet.get("kind_hint"):
            marker["shot_type_tag"] = str(bullet.get("kind_hint") or "")
        if marker.get("has_dialogue") is None and bullet:
            marker["has_dialogue"] = bool(bullet.get("has_dialogue"))
        if not marker.get("cast_in_frame") and bullet.get("cast_hint"):
            marker["cast_in_frame"] = list(bullet.get("cast_hint") or [])
        if not marker.get("prop_in_frame") and bullet.get("prop_hint"):
            marker["prop_in_frame"] = list(bullet.get("prop_hint") or [])

        cast_ids = _str_ids(marker.get("cast_in_frame") or scene.get("cast_in_scene") or [])
        has_dialogue = bool(marker.get("has_dialogue"))
        local_frame = int(marker.get("local_frame") or index + 1)

        if callable(fill_maps):
            maps = fill_maps(
                cast_ids,
                local_frame,
                has_dialogue=has_dialogue,
                screen_position_map=marker.get("screen_position_map")
                if isinstance(marker.get("screen_position_map"), dict)
                else {},
                looking_at_map=marker.get("looking_at_map")
                if isinstance(marker.get("looking_at_map"), dict)
                else {},
                facing_towards_map=marker.get("facing_towards_map")
                if isinstance(marker.get("facing_towards_map"), dict)
                else {},
                eye_direction_map=marker.get("eye_direction_map")
                if isinstance(marker.get("eye_direction_map"), dict)
                else {},
            )
            marker.update(maps)
        else:
            for key in STAGER_MAP_KEYS:
                if not isinstance(marker.get(key), dict):
                    marker[key] = {}
            primary = cast_ids[0] if cast_ids else ""
            if primary and not marker["looking_at_map"]:
                marker["looking_at_map"] = {
                    primary: cast_ids[1] if len(cast_ids) > 1 else "scene"
                }
            if primary and not marker["facing_towards_map"]:
                marker["facing_towards_map"] = {primary: "forward"}
            if primary and not marker["eye_direction_map"]:
                marker["eye_direction_map"] = {
                    primary: "at_target" if has_dialogue and len(cast_ids) > 1 else "forward"
                }
            if primary and not marker["screen_position_map"]:
                marker["screen_position_map"] = {
                    cid: ("frame_center" if j == 0 else "frame_right_third")
                    for j, cid in enumerate(cast_ids)
                }

        if not str(marker.get("cam_direction") or "").strip():
            marker["cam_direction"] = ["east", "west", "north", "south"][index % 4]
        marker["local_frame"] = local_frame
        marker["has_dialogue"] = bool(marker.get("has_dialogue"))

    out = dict(payload or {})
    out["scene_id"] = sid
    out["markers"] = markers
    out["story_bullets"] = bullets
    out["_q2c_normalized"] = True
    return out


def marker_count_matches_bullets(
    markers: Sequence[Mapping[str, Any]],
    bullets: Sequence[Mapping[str, Any]],
    *,
    frame_count: Optional[int] = None,
) -> bool:
    """Truth-pass: marker N matches frame_count (and bullets when 1:1 shells)."""
    n_markers = len([m for m in markers if isinstance(m, Mapping)])
    if frame_count is not None and n_markers != int(frame_count):
        return False
    n_bullets = len([b for b in bullets if isinstance(b, Mapping)])
    if n_bullets == 0:
        return n_markers > 0
    # Under multi-camera shells, many markers share one beat bullet.
    if n_bullets == 1:
        return n_markers >= 1
    return n_markers == n_bullets


def fcw_stager_maps_fragment(marker: Mapping[str, Any] | None) -> str:
    """Build the FCW user-fragment section that must carry stager maps.

    Truth-pass: :func:`fcw_fragment_has_stager_maps` must pass on this string.
    """
    marker = marker or {}

    def _excerpt(value: Any, limit: int = 600) -> str:
        try:
            text = json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else value
        except Exception:  # noqa: BLE001
            text = str(value)
        return text[:limit]

    lines = [
        "## Stager maps (strong contract — inherit unless beat overrides)",
        f"cam_direction: {marker.get('cam_direction') or ''}",
        f"stager_looking_at_map: {_excerpt(marker.get('looking_at_map') or {})}",
        f"stager_facing_towards_map: {_excerpt(marker.get('facing_towards_map') or {})}",
        f"stager_eye_direction_map: {_excerpt(marker.get('eye_direction_map') or {})}",
        f"stager_screen_position_map: {_excerpt(marker.get('screen_position_map') or {})}",
        f"stager_has_dialogue: {bool(marker.get('has_dialogue'))}",
        f"stage1_description: {str(marker.get('description') or '')[:400]}",
        f"stage1_kind_hint: {str(marker.get('shot_type_tag') or marker.get('kind_hint') or '')[:80]}",
    ]
    return "\n".join(lines)


def fcw_fragment_has_stager_maps(fragment: str) -> bool:
    """Return True when an FCW prompt fragment still carries required stager maps."""
    text = fragment or ""
    return all(label in text for label in FCW_REQUIRED_STAGER_MAP_LABELS)


def stager_truth_pass(
    *,
    scene: Mapping[str, Any],
    stager_payload: Mapping[str, Any],
    fcw_prompt_fragment: str = "",
) -> list[str]:
    """Return list of truth-pass failures (empty = green)."""
    issues: list[str] = []
    frame_count = int(scene.get("frame_count") or 1)
    markers = [m for m in (stager_payload.get("markers") or []) if isinstance(m, Mapping)]
    bullets = story_bullets_from_scene(scene)
    if len(markers) != frame_count:
        issues.append(
            f"marker count {len(markers)} != frame_count {frame_count}"
        )
    if bullets and not marker_count_matches_bullets(markers, bullets, frame_count=frame_count):
        issues.append(
            f"marker/bullet mismatch: markers={len(markers)} bullets={len(bullets)}"
        )
    for index, marker in enumerate(markers):
        if not str(marker.get("cam_direction") or "").strip():
            issues.append(f"marker[{index}] missing cam_direction")
        for key in ("looking_at_map", "facing_towards_map", "eye_direction_map"):
            if not isinstance(marker.get(key), dict):
                issues.append(f"marker[{index}] missing {key}")
    if fcw_prompt_fragment and not fcw_fragment_has_stager_maps(fcw_prompt_fragment):
        missing = [lab for lab in FCW_REQUIRED_STAGER_MAP_LABELS if lab not in fcw_prompt_fragment]
        issues.append(f"FCW fragment missing stager maps: {', '.join(missing)}")
    return issues


__all__ = [
    "FCW_REQUIRED_STAGER_MAP_LABELS",
    "STAGER_MAP_KEYS",
    "ensure_marker_count",
    "fcw_fragment_has_stager_maps",
    "fcw_stager_maps_fragment",
    "marker_count_matches_bullets",
    "normalize_stager_payload",
    "seed_markers_from_bullets",
    "stager_truth_pass",
    "story_bullets_from_scene",
]
