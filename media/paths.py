"""Canonical media path helpers.

This module is the shared source of truth for project-relative media paths.
Writers still own when bytes are generated; readers should use these helpers
instead of rebuilding path templates locally.
"""
from __future__ import annotations

import hashlib
import mimetypes
import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any

MIRRORABLE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp4", ".webm", ".mov"}
MEDIA_CONTENT_TYPES_BY_SUFFIX = {
    ".mp4": "video/mp4",
    ".m4v": "video/mp4",
    ".mov": "video/quicktime",
    ".webm": "video/webm",
}

KIND_BY_PREFIX: tuple[tuple[str, str], ...] = (
    ("reports/project_cover", "covers"),
    ("cast/variants/", "cast"),
    ("cast/composites/", "cast"),
    ("cast/", "cast"),
    ("locations/", "locations"),
    ("props/variants/", "props"),
    ("props/", "props"),
    ("frames/grounding/", "directional"),
    ("frames/blocking/", "directional"),
    ("frames/composed/", "frames"),
    ("video/clips/", "clips"),
    ("video/export/", "exports"),
)

INDEXED_ASSET_KIND_BY_MEDIA_KIND: dict[str, str] = {
    "cast": "cast_asset",
    "locations": "location_asset",
    "props": "prop_asset",
    "frames": "frame_image",
    "covers": "report_artifact",
    "clips": "video_clip",
    "exports": "video_export",
}


def safe_media_filename(filename: str | Path) -> str:
    """Return a basename-only filename suitable for URL/path lookups."""
    return Path(str(filename or "")).name


def media_content_type(path_value: str | Path) -> str:
    suffix = Path(path_value).suffix.lower()
    if suffix in MEDIA_CONTENT_TYPES_BY_SUFFIX:
        return MEDIA_CONTENT_TYPES_BY_SUFFIX[suffix]
    return mimetypes.guess_type(str(path_value))[0] or "application/octet-stream"


def safe_state_tag(tag: str) -> str:
    normalized = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(tag or "").strip().lower())
    return normalized.strip("_") or "variant"


def cast_composite_path(cast_id: str, suffix: str = ".png") -> str:
    return f"cast/composites/{cast_id}_ref{suffix}"


def cast_age_identity_path(cast_id: str, age_tag: str, suffix: str = ".png") -> str:
    raw_age = str(age_tag or "").strip()
    if not raw_age or raw_age == "default":
        return cast_composite_path(cast_id, suffix)
    age = safe_state_tag(raw_age)
    return f"cast/composites/{cast_id}_{age}_ref{suffix}"


def _age_row_id(age: Any) -> str:
    if isinstance(age, dict):
        return str(age.get("cid") or age.get("age_id") or age.get("source_age_id") or "").strip()
    return str(
        getattr(age, "age_id", "")
        or getattr(age, "source_age_id", "")
        or getattr(age, "cid", "")
        or ""
    ).strip()


def _age_row_life_token(age: Any) -> str:
    if isinstance(age, dict):
        raw = str(
            age.get("label") or age.get("band") or age.get("stage") or age.get("name") or ""
        ).strip()
    else:
        raw = str(
            getattr(age, "label", "")
            or getattr(age, "band", "")
            or getattr(age, "stage", "")
            or getattr(age, "name", "")
            or ""
        ).strip()
    token = raw or _age_row_id(age)
    token = token[4:] if token.lower().startswith("age_") else token
    return token.replace("-", "_").replace(" ", "_").strip("_").lower()


def select_main_age_id(ages: Any) -> str:
    """The age that *is* the base look.

    Young-adult, then adult, then the first authored age. Other ages are the
    ones that get the age-change preset.
    """
    rows = list(ages or [])
    ids = [_age_row_id(age) for age in rows]
    ids = [item for item in ids if item]
    if not ids:
        return ""
    if len(ids) == 1:
        return ids[0]
    tokens = [_age_row_life_token(age) for age in rows]
    for want in ("young_adult", "adult"):
        for index, token in enumerate(tokens):
            parts = set(token.split("_"))
            if want == "young_adult" and (
                token == "young_adult" or {"young", "adult"} <= parts
            ):
                return ids[index]
            if want == "adult" and "adult" in parts and "young" not in parts:
                return ids[index]
    return ids[0]


def age_plate_is_base_alias(
    cast_id: str,
    age_id: str,
    *,
    age_count: int | None = None,
    ages: Any = None,
) -> bool:
    """True when this age must not be a separate age-change render.

    The studio card treats the main age as the base. Drawing that age with
    the age-change preset rewrites the person instead of sending
    ``states_agent`` plates through the wardrobe edit of the parent still.
    """
    rows = list(ages or [])
    count = len(rows) if rows else int(age_count or 0)
    cid = str(age_id or "").strip()
    if count <= 1:
        return True
    if not cid or cid == "default":
        return True
    if rows and cid == select_main_age_id(rows):
        return True
    return cast_age_identity_path(cast_id, cid) == cast_composite_path(cast_id)


def legacy_cast_composite_path(cast_id: str, suffix: str = ".png") -> str:
    return f"cast/composites/{cast_id}{suffix}"


def is_cast_state_reference_path(path_value: str | Path) -> bool:
    """True when a path is a cast STATE image.

    State images (``cast/variants/``, ``cast/states/``) are the only cast
    reference class a frame pack accepts — identity composites are Phase 4
    source assets, not frame-render references. Both the resolver side and
    ``build_reference_pack`` gate on this, so they share one definition.
    """
    text = str(path_value or "").replace("\\", "/").lstrip("/")
    return (
        ("cast/variants/" in text or "cast/states/" in text)
        and "cast/composites/" not in text
    )


_PRESENCE_ID_PREFIXES = ("xtr_", "crd_")


def is_presence_reference_path(path_value: str | Path) -> bool:
    """True when a path is an extra's or crowd's identity plate.

    Extras (``xtr_``) and crowds (``crd_``) have no wardrobe states: their
    only rendered plate is the ``cast/composites/`` composite. The frame pack
    refuses composites for cast (identity composites are Phase 4 source
    assets), and that refusal silently dropped every publisher, engineer and
    session musician a frame bound as ``presence`` — 13 of 43 frames on the
    2026-09-03 Strangers in the Night run shipped without them. These plates
    are the presence reference, not a stand-in for a missing state.
    """
    text = str(path_value or "").replace("\\", "/").lstrip("/")
    # Match the directory as a whole path component: "broadcast/composites/"
    # is not the cast composites folder.
    if "/cast/composites/" not in f"/{text}":
        return False
    name = text.rsplit("/", 1)[-1]
    return name.startswith(_PRESENCE_ID_PREFIXES)


def cast_variant_path(cast_id: str, state_tag: str, suffix: str = ".png", *, age_tag: str = "") -> str:
    state = safe_state_tag(state_tag)
    raw_age = str(age_tag or "").strip()
    if raw_age and raw_age != "default":
        age = safe_state_tag(raw_age)
        return f"cast/variants/{cast_id}_{age}_{state}{suffix}"
    return f"cast/variants/{cast_id}_{state}{suffix}"


def cast_state_variant_rel(
    cast_id: str,
    state: Any = None,
    *,
    state_id: str = "",
    age_id: str = "",
    suffix: str = ".png",
) -> str:
    """Project-relative cast wardrobe-variant path from graph state or binding fields.

    Prefer explicit ``age_id`` + pure ``state_id`` (Story Atom northstar). When
    only a legacy composite ``state_id`` is present (``age_1_state_on_duty``),
    the path remains ``cast/variants/{cast}_{composite}.png``.
    """
    sid = str(state_id or "").strip()
    aid = str(age_id or "").strip()
    if state is not None:
        if not sid:
            sid = str(getattr(state, "state_id", None) or (state.get("state_id") if isinstance(state, dict) else "") or "").strip()
        if not aid:
            aid = str(getattr(state, "age_id", None) or (state.get("age_id") if isinstance(state, dict) else "") or "").strip()
    return cast_variant_path(str(cast_id), sid or "state", age_tag=aid)


def location_primary_path(location_id: str, suffix: str = ".png") -> str:
    return f"locations/primary/{location_id}{suffix}"


def location_grid_guide_path(suffix: str = ".png") -> str:
    """Fixed 3×3 gutter template (white field, thin dividers) for location grids.

    Northstar bypass path: second image_input after the location base still.
    """
    return f"locations/grid_guide{suffix}"


def location_photo_grid_path(
    location_id: str,
    *,
    view_class: str = "",
    suffix: str = ".png",
) -> str:
    """Photographic tour grid composite for a location.

    Plan dual path (spatial off): exterior + interior sheets as
    ``locations/{id}_exterior_grid.png`` / ``…_interior_grid.png``.
    Legacy single composite remains ``locations/{id}_grid.png``.
    """
    kind = str(view_class or "").strip().lower()
    if kind in {"exterior", "interior"}:
        return f"locations/{location_id}_{kind}_grid{suffix}"
    return f"locations/{location_id}_grid{suffix}"


def location_variant_path(location_id: str, facing: str, suffix: str = ".png") -> str:
    """Canonical path for a single location-view cell cut from the location grid.

    Both the grid tagger (writer) and the per-frame reference collector (reader)
    MUST go through this helper so cell naming can never desync.

    ``facing`` may be:
      * a cardinal (``north``/``east``/``west``/``south``) for 2×2 grids
      * a shot-spectrum key (``wide_high``, ``mid_eye``, ``close_low``, …)
        for 3×3 shot-spectrum grids

    Normalized the same way state tags are so callers can pass raw keys safely.
    """
    return f"{location_variants_dir()}/{location_id}_{safe_state_tag(facing)}{suffix}"


def location_grid_provenance_path(location_id: str, suffix: str = ".grid.json") -> str:
    """Sidecar recording the sha256 of the grid primary the cells were cut from.

    Written by the grid tagger every cut; includes ``grid_mode``
    (``shot_spectrum_3x3`` | ``cardinal_2x2``). Read by the per-frame reference
    collector so a primary replaced outside the cutter is never served via
    stale cells nor quartered into garbage crops.
    """
    return f"{location_variants_dir()}/{location_id}{suffix}"


def prop_image_path(prop_id: str, suffix: str = ".png") -> str:
    return f"props/generated/{prop_id}{suffix}"


def prop_variant_path(prop_id: str, state_tag: str, suffix: str = ".png") -> str:
    state = safe_state_tag(state_tag)
    return f"props/variants/{prop_id}_{state}{suffix}"


# Preferred state tag for the single multi-state prop grid. Props render ONE
# grid image covering every authored state instead of one render per state.
PROP_STATE_GRID_TAG = "state_grid"


def prop_state_grid_tag(state_ids: Iterable[str] = ()) -> str:
    """Grid tag for a prop's authored state set.

    ``state_ids`` is the prop's FULL ordered state list. A prop has exactly
    ONE final image — this grid — covering EVERY authored state, base
    included; there is no separate generated hero. An operator-uploaded prop
    image is the exception, and it is an input to this render rather than a
    deliverable of its own.

    The tag carries a digest of every depicted state id, so the grid path is a
    function of the state set it draws. Authoring a new state (or removing
    one) changes the path, which makes a stale grid miss the existence check
    and re-render — without it, a non-forced ``render_references()`` would
    keep an existing grid and bind it to states it never drew.

    The digest also settles a collision: the schema does not reserve
    ``state_grid``, so a prop MAY author a state with that id, and its variant
    path would otherwise be byte-identical to the grid path — letting an
    authored state's image read as a finished grid, or be versioned aside and
    overwritten on a forced run. The widening loop below stays as a backstop.
    Both the raw and the sanitized form of each authored id are checked:
    legacy renders and per-state uploads write the raw id, while
    ``prop_variant_path`` writes the sanitized one.
    """
    ordered = [str(state_id or "").strip() for state_id in state_ids]
    taken: set[str] = set()
    for text in ordered:
        if text:
            taken.add(text)
            taken.add(safe_state_tag(text))
    depicted = [text for text in ordered if text]
    digest = hashlib.sha256("\n".join(depicted).encode("utf-8")).hexdigest()[:8]
    tag = f"{PROP_STATE_GRID_TAG}_{digest}" if depicted else PROP_STATE_GRID_TAG
    while tag in taken:
        tag = f"{tag}_grid"
    return tag


def prop_state_grid_path(
    prop_id: str,
    state_ids: Iterable[str] = (),
    suffix: str = ".png",
) -> str:
    """Canonical path for a prop's single all-states grid — its ONE final image.

    Pass the prop's FULL ordered ``state_ids`` (base first) so the path tracks
    the state set the grid depicts — see :func:`prop_state_grid_tag`.
    """
    return prop_variant_path(prop_id, prop_state_grid_tag(state_ids), suffix)


# Everything prop_state_grid_tag may append after PROP_STATE_GRID_TAG: the
# state-set digest, then any number of `_grid` collision-widening suffixes.
# Both are optional, so this also matches the bare tag.
_PROP_STATE_GRID_SUFFIX_RE = re.compile(r"(?:_[0-9a-f]{8})?(?:_grid)*")


def is_prop_state_grid_path(path_value: str | Path, prop_id: str) -> bool:
    """Whether ``path_value`` is any state grid for ``prop_id``.

    Matches grids for state sets other than the current one, so a re-render
    after a state was added or removed can drop the superseded stamp instead
    of leaving a state pointing at two grids.

    The tail is matched exactly, not by prefix: a prop MAY author a state id
    that merely *starts* with ``state_grid`` (``state_grid_open`` on a prop
    that is literally a window grid), and treating that state's own variant as
    a stale grid would silently drop a legitimate per-state reference on every
    regeneration.
    """
    text = normalize_media_path_text(path_value)
    if not text.startswith("props/variants/"):
        return False
    prefix = f"{prop_id}_{PROP_STATE_GRID_TAG}"
    stem = Path(text).stem
    if not stem.startswith(prefix):
        return False
    return _PROP_STATE_GRID_SUFFIX_RE.fullmatch(stem[len(prefix):]) is not None


def frame_image_path(frame_id: str, suffix: str = ".png") -> str:
    return f"frames/composed/{frame_id}_gen{suffix}"


def frame_video_path(frame_id: str, suffix: str = ".mp4") -> str:
    return f"video/clips/{frame_id}{suffix}"


def video_input_frame_path(frame_id: str, suffix: str = ".jpg") -> str:
    return f"video/_inputs/{frame_id}_video_input{suffix}"


def cast_composites_dir() -> str:
    return "cast/composites"


def cast_variants_dir() -> str:
    return "cast/variants"


def location_primary_dir() -> str:
    return "locations/primary"


def location_variants_dir() -> str:
    return "locations/variants"


def frame_blocking_dir() -> str:
    return "frames/blocking"


def frame_blocking_path(frame_id: str, kind: str, suffix: str = ".png") -> str:
    """Canonical path for a per-frame directional engine render.

    ``kind`` is ``"cam"`` (the frame's camera-POV blocking render) or
    ``"topdown"`` (the global top-down blocking schematic).
    """
    return f"{frame_blocking_dir()}/{frame_id}_{kind}{suffix}"


def prop_generated_dir() -> str:
    return "props/generated"


def prop_variants_dir() -> str:
    return "props/variants"


def frame_composed_dir() -> str:
    return "frames/composed"


def video_clips_dir() -> str:
    return "video/clips"


def video_inputs_dir() -> str:
    return "video/_inputs"


def cast_composite_candidates(cast_id: str, suffixes: tuple[str, ...] = (".png", ".jpg")) -> list[str]:
    candidates: list[str] = []
    for suffix in suffixes:
        candidates.append(cast_composite_path(cast_id, suffix))
    for suffix in suffixes:
        candidates.append(legacy_cast_composite_path(cast_id, suffix))
    return _dedupe_media_paths(candidates)


def frame_image_candidates(frame_id: str) -> list[str]:
    return _dedupe_media_paths(
        [
            frame_image_path(frame_id),
            f"{frame_composed_dir()}/{frame_id}.png",
            frame_image_path(frame_id, ".*"),
            f"{frame_composed_dir()}/{frame_id}.*",
        ]
    )


def entity_image_candidates(entity_type: str, entity_id: str) -> list[str]:
    type_norm = str(entity_type or "").strip().lower()
    if type_norm in {"cast", "cast_age"}:
        # Age cards used to fall through to props/generated/{age_id}.png, so
        # an Adult drop looked like a prop and the renderer still drew a
        # second person. Keep those leftover files readable, but prefer cast.
        extra = [
            cast_composite_path(entity_id, ".*"),
            legacy_cast_composite_path(entity_id, ".*"),
        ]
        if type_norm == "cast_age":
            extra.extend(
                [
                    f"cast/variants/{entity_id}_ref.png",
                    prop_image_path(entity_id),
                    prop_image_path(entity_id, ".*"),
                ]
            )
        return _dedupe_media_paths(
            cast_composite_candidates(entity_id, (".png",)) + extra
        )
    if type_norm == "location":
        # Prefer the canonical primary path, then the ensemble grid composite
        # written by LocationGridHandler (locations/{id}_grid.png), then globs.
        return _dedupe_media_paths(
            [
                location_primary_path(entity_id),
                f"locations/{entity_id}_grid.png",
                f"locations/{entity_id}_grid.jpg",
                location_primary_path(entity_id, ".*"),
                f"locations/{entity_id}_grid.*",
            ]
        )
    return _dedupe_media_paths([prop_image_path(entity_id), prop_image_path(entity_id, ".*")])


def entity_upload_media_path(
    entity_type: str,
    entity_id: str,
    suffix: str = ".png",
    *,
    cast_id: str = "",
) -> str:
    type_norm = str(entity_type or "").strip().lower()
    if type_norm == "cast":
        return cast_composite_path(entity_id, suffix)
    if type_norm == "cast_age":
        owner = str(cast_id or "").strip()
        if owner:
            return cast_age_identity_path(owner, entity_id, suffix)
        return cast_composite_path(entity_id, suffix)
    if type_norm == "location":
        return location_primary_path(entity_id, suffix)
    return prop_image_path(entity_id, suffix)


def frame_video_candidates(frame_id: str) -> list[str]:
    return _dedupe_media_paths(
        [
            frame_video_path(frame_id, ".mp4"),
            frame_video_path(frame_id, ".mov"),
            frame_video_path(frame_id, ".webm"),
            frame_video_path(frame_id, ".*"),
        ]
    )


def frame_video_path_for_storage(frame_id: str, storage_object_path: str | Path) -> str:
    suffix = Path(str(storage_object_path or "")).suffix.lower()
    if suffix in {".mov", ".webm"}:
        return frame_video_path(frame_id, suffix)
    return frame_video_path(frame_id)


def frame_id_from_frame_image_path(path_value: str | Path) -> str:
    stem = Path(str(path_value or "")).stem
    return stem[:-4] if stem.endswith("_gen") else stem


def frame_id_from_frame_video_path(path_value: str | Path) -> str:
    stem = Path(str(path_value or "")).stem
    return stem[:-5] if stem.endswith("_clip") else stem


def cast_id_from_composite_path(path_value: str | Path) -> str:
    return Path(str(path_value or "")).stem.removesuffix("_ref")


def location_id_from_primary_path(path_value: str | Path) -> str:
    return Path(str(path_value or "")).stem


def prop_id_from_generated_path(path_value: str | Path) -> str:
    return Path(str(path_value or "")).stem


def entity_descriptor_from_relative_path(path_value: str | Path) -> tuple[str, str] | None:
    """Parse a project-relative media path into (asset_kind, entity_id).

    Returns the canonical `morpheuswire_project_assets.asset_kind` and the
    graph-node id (with `_ref` / `_gen` decorations stripped). Returns
    None for paths that do not map to a graph-bearing asset — source
    files, creative_output drafts, exports, scaffold metadata, etc.

    This is the single source of truth for both the
    `_overlay_asset_index_onto_local_graph` server-side recovery layer
    and the worker's `sync_project_tree` post-upload graph patcher.
    Both used to maintain their own ad-hoc regexes against the directory
    constants below.
    """
    rel = normalize_media_path_text(path_value).lstrip("/")
    if not rel:
        return None
    if Path(rel).suffix.lower() not in MIRRORABLE_SUFFIXES:
        return None
    if rel.startswith(f"{frame_composed_dir()}/"):
        frame_id = frame_id_from_frame_image_path(rel)
        if not frame_id:
            return None
        return ("frame_image", frame_id)
    if rel.startswith(f"{video_clips_dir()}/"):
        frame_id = frame_id_from_frame_video_path(rel)
        if not frame_id:
            return None
        return ("video_clip", frame_id)
    if rel.startswith(f"{cast_composites_dir()}/"):
        cast_id = cast_id_from_composite_path(rel)
        if not cast_id:
            return None
        return ("cast_asset", cast_id)
    if rel.startswith(f"{location_primary_dir()}/"):
        location_id = location_id_from_primary_path(rel)
        if not location_id:
            return None
        return ("location_asset", location_id)
    if rel.startswith(f"{prop_generated_dir()}/"):
        prop_id = prop_id_from_generated_path(rel)
        if not prop_id:
            return None
        return ("prop_asset", prop_id)
    return None


def canonical_graph_media_path(
    kind: str,
    entity_id: str,
    *,
    state_tag: str = "",
    age_tag: str = "",
    suffix: str = ".png",
) -> str:
    """Return the canonical graph-stored media path for a generated asset."""
    kind_norm = str(kind or "").strip().lower()
    if kind_norm == "cast":
        return cast_composite_path(entity_id, suffix)
    if kind_norm == "cast_age_identity":
        return cast_age_identity_path(entity_id, age_tag, suffix)
    if kind_norm == "cast_variant":
        return cast_variant_path(entity_id, state_tag, suffix, age_tag=age_tag)
    if kind_norm == "location":
        return location_primary_path(entity_id, suffix)
    if kind_norm == "prop":
        return prop_image_path(entity_id, suffix)
    if kind_norm == "prop_variant":
        return prop_variant_path(entity_id, state_tag, suffix)
    if kind_norm == "frame_image":
        return frame_image_path(entity_id, suffix)
    if kind_norm == "frame_video":
        return frame_video_path(entity_id, suffix)
    raise ValueError(f"Unknown graph media kind: {kind!r}")


def normalize_media_path_text(path_value: str | Path) -> str:
    """Normalize path text for graph storage and validation."""
    return str(path_value or "").replace("\\", "/").strip()


def validate_graph_media_path(
    kind: str,
    entity_id: str,
    path_value: str | Path,
    *,
    state_tag: str = "",
    age_tag: str = "",
) -> str:
    """Validate and return a graph-storable media path.

    Absolute paths are accepted only when they end with the canonical
    project-relative path. This lets handlers pass concrete disk paths while
    preventing graph nodes from storing arbitrary non-canonical locations.
    """
    normalized = normalize_media_path_text(path_value)
    if not normalized:
        raise ValueError(f"Missing {kind} media path for {entity_id}")
    suffix = Path(normalized).suffix or (".mp4" if str(kind).strip().lower() == "frame_video" else ".png")
    expected = canonical_graph_media_path(kind, entity_id, state_tag=state_tag, age_tag=age_tag, suffix=suffix)
    if normalized == expected:
        return expected
    if normalized.endswith(f"/{expected}"):
        return expected
    if str(kind).strip().lower() == "frame_video" and suffix.lower() in {".mp4", ".webm", ".mov"}:
        clips_marker = "video/clips/"
        normalized_posix = normalized.replace("\\", "/")
        clips_index = normalized_posix.find(clips_marker)
        if clips_index >= 0:
            rel = normalized_posix[clips_index:]
            parts = Path(rel).parts
            if (
                len(parts) == 3
                and parts[:2] == ("video", "clips")
                and parts[2].startswith(f"{entity_id}_")
                and ".." not in parts
            ):
                return rel
        marker = "video/clips/bundles/"
        marker_index = normalized_posix.find(marker)
        if marker_index >= 0:
            rel = normalized_posix[marker_index:]
            parts = Path(rel).parts
            if len(parts) == 4 and parts[:3] == ("video", "clips", "bundles") and ".." not in parts:
                return rel
    raise ValueError(
        f"Non-canonical {kind} media path for {entity_id}: expected {expected!r}, got {normalized!r}"
    )


def project_cover_path() -> str:
    return "reports/project_cover.png"


def storage_kind_for_relative_path(relative_path: str) -> str | None:
    normalized = str(relative_path or "").replace("\\", "/").lstrip("/")
    suffix = Path(normalized).suffix.lower()
    if suffix not in MIRRORABLE_SUFFIXES:
        return None
    for prefix, kind in KIND_BY_PREFIX:
        if normalized.startswith(prefix):
            return kind
    return None


def storage_kind_for_path(path_value: str | Path) -> str | None:
    normalized = str(path_value or "").replace("\\", "/").lstrip("/")
    direct = storage_kind_for_relative_path(normalized)
    if direct:
        return direct
    suffix = Path(normalized).suffix.lower()
    if suffix not in MIRRORABLE_SUFFIXES:
        return None
    for prefix, kind in KIND_BY_PREFIX:
        if f"/{prefix}" in normalized:
            return kind
    return None


def reference_category_for_path(path_value: str | Path) -> str:
    kind = storage_kind_for_path(path_value)
    if kind == "cast":
        return "cast"
    if kind == "props":
        return "prop"
    if kind == "locations":
        return "location"
    if kind == "directional":
        return "directional"
    if kind == "frames":
        return "previous"
    return "misc"


def indexed_asset_kind_for_media_kind(kind: str) -> str | None:
    return INDEXED_ASSET_KIND_BY_MEDIA_KIND.get(str(kind or "").strip().lower())


def _dedupe_media_paths(paths: list[str]) -> list[str]:
    deduped: list[str] = []
    for path in paths:
        normalized = str(path or "").replace("\\", "/").lstrip("/")
        if normalized and normalized not in deduped:
            deduped.append(normalized)
    return deduped


def relative_media_path_candidates(kind: str, filename: str) -> list[str]:
    """Return canonical project-relative candidates for a media kind/basename.

    The first path is the default write location for that kind. Additional
    candidates cover legacy suffixes and newer subdirectories such as cast
    state variants.
    """
    kind_norm = str(kind or "").strip().lower()
    safe = safe_media_filename(filename)
    if not safe:
        return []
    stem = Path(safe).stem
    suffix = Path(safe).suffix or ".png"

    candidates: list[str] = []
    if kind_norm == "covers":
        candidates = [project_cover_path()]
    elif kind_norm == "cast":
        candidates = [f"cast/composites/{safe}"]
        if not stem.endswith("_ref"):
            candidates.append(cast_composite_path(stem, suffix))
        candidates.append(f"cast/variants/{safe}")
    elif kind_norm == "locations":
        candidates = [f"locations/primary/{safe}"]
    elif kind_norm == "props":
        candidates = [f"props/generated/{safe}", f"props/variants/{safe}"]
    elif kind_norm == "frames":
        candidates = [f"frames/composed/{safe}"]
        if not stem.endswith("_gen"):
            candidates.append(frame_image_path(stem, suffix))
    elif kind_norm == "clips":
        candidates = [f"video/clips/{safe}"]
    elif kind_norm == "exports":
        candidates = [f"video/export/{safe}"]

    return _dedupe_media_paths(candidates)


def canonical_relative_media_path(kind: str, filename: str) -> str | None:
    candidates = relative_media_path_candidates(kind, filename)
    return candidates[0] if candidates else None
