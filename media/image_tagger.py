#!/usr/bin/env python3
"""image_tagger.py — Stamp entity names onto generated reference images.

Overlays a centered top glass label that matches the Morpheus UI aesthetic.
Used by the Sentinel watcher to auto-tag cast composites, location primaries,
and prop images as they are generated.

Can also be run standalone:
    python3 image_tagger.py --project-dir /path/to/project [--watch]
"""

import json
import logging
import os
import re
import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from media.paths import (
    cast_age_identity_path,
    cast_composites_dir,
    cast_variant_path,
    cast_variants_dir,
    frame_composed_dir,
    location_primary_path,
    prop_generated_dir,
    prop_variant_path,
    prop_variants_dir,
)

_logger = logging.getLogger("image_tagger")

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    r"C:\Windows\Fonts\segoeuib.ttf",
    r"C:\Windows\Fonts\arialbd.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
)
FONT_PATH = FONT_CANDIDATES[0]
FONT_SIZE_RATIO = 0.048
MIN_FONT_SIZE = 18
MAX_FONT_SIZE_RATIO = 0.066
PADDING_X_RATIO = 0.020
PADDING_Y_RATIO = 0.011
TOP_MARGIN_RATIO = 0.020
PANEL_RADIUS_RATIO = 0.016
LABEL_MAX_WIDTH_RATIO = 0.70
TEXT_COLOR = (248, 251, 255, 255)
TEXT_STROKE = (8, 12, 18, 180)
PANEL_FILL = (12, 18, 28, 168)
PANEL_GLOSS = (255, 255, 255, 22)
PANEL_BORDER = (210, 224, 240, 88)
PANEL_SHADOW = (0, 0, 0, 90)

# Directories to watch — ONLY identity plates get tagged (cast and props).
# Location stills stay unlabeled; wrap cells already carry bearing keys.
TAGGED_DIRS = {
    cast_composites_dir(): "cast",
    cast_variants_dir(): "cast_variant",
    prop_generated_dir(): "prop",
    prop_variants_dir(): "prop_variant",
    "assets/active/mood": "mood",
}

# Directories that must NEVER be tagged (scene frames, prompt files, etc.)
NEVER_TAG_DIRS = {
    frame_composed_dir(),
    f"{cast_composites_dir()}/group_refs",
    "frames/prompts",
    "video/prompts",
    "video/rendered",
}


def _is_never_tag_path(project_dir: Path, image_path: Path) -> bool:
    try:
        rel = image_path.relative_to(project_dir).as_posix()
    except ValueError:
        return False
    for blocked in NEVER_TAG_DIRS:
        blocked_norm = str(blocked).strip("/")
        if rel == blocked_norm or rel.startswith(f"{blocked_norm}/"):
            return True
    return False


# ---------------------------------------------------------------------------
# Core tagging function
# ---------------------------------------------------------------------------

def _load_tag_manifest(project_dir: Path) -> dict:
    """Load the tag manifest tracking which files have been tagged."""
    manifest_path = project_dir / "logs" / "tagged_manifest.json"
    if manifest_path.exists():
        try:
            return json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception as _exc:
            _logger.debug("Failed to load tag manifest: %s", _exc, exc_info=True)
    return {}


def _save_tag_manifest(project_dir: Path, manifest: dict) -> None:
    """Persist the tag manifest."""
    manifest_path = project_dir / "logs" / "tagged_manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def _manifest_key(image_path: Path, project_dir: Path) -> str:
    """Use a restart-safe project-relative key for a durable artifact."""
    try:
        return image_path.resolve().relative_to(project_dir.resolve()).as_posix()
    except (OSError, ValueError):
        return str(image_path)


def _manifest_record(manifest: dict, image_path: Path, project_dir: Path) -> dict | None:
    record = manifest.get(_manifest_key(image_path, project_dir))
    if isinstance(record, dict):
        return record
    # Read old absolute-path manifests so the first post-deploy pass does not
    # paint a second label. New writes always use the portable relative key.
    legacy = manifest.get(str(image_path))
    return legacy if isinstance(legacy, dict) else None


def is_tagged(image_path: Path, project_dir: Path) -> bool:
    """Check whether an image has already been tagged (via manifest)."""
    manifest = _load_tag_manifest(project_dir)
    return _manifest_record(manifest, image_path, project_dir) is not None


def inherit_tag_record(
    source_path: Path,
    destination_path: Path,
    project_dir: Path,
    *,
    expected_label: str = "",
) -> bool:
    """Record that a byte-for-byte copy inherited an existing visible tag.

    Supplied uploads are tagged before they are synchronized. Package-native
    execution then materializes those exact bytes at the canonical reference
    path. Re-rendering the glass label on the copy would stack it twice, while
    leaving the destination out of the manifest lets the batch safety net do
    exactly that later. Only inherit a record when the source label agrees with
    the package/graph label expected at the destination.
    """
    manifest = _load_tag_manifest(project_dir)
    source_record = _manifest_record(manifest, source_path, project_dir)
    if source_record is None:
        return False
    source_label = str(source_record.get("label") or "").strip()
    wanted = str(expected_label or "").strip()
    if wanted and source_label != wanted:
        return False
    manifest[_manifest_key(destination_path, project_dir)] = {
        **source_record,
        "label": wanted or source_label,
        "inherited_from": _manifest_key(source_path, project_dir),
    }
    _save_tag_manifest(project_dir, manifest)
    return True


def _ui_font(size: int) -> ImageFont.ImageFont:
    for candidate in FONT_CANDIDATES:
        try:
            return ImageFont.truetype(candidate, size)
        except Exception:
            continue
    return ImageFont.load_default()


def _fit_font(
    draw: ImageDraw.ImageDraw,
    label: str,
    image_width: int,
    image_height: int,
    max_label_width: int,
) -> ImageFont.ImageFont:
    basis = min(image_width, image_height)
    max_font_size = max(MIN_FONT_SIZE, int(basis * MAX_FONT_SIZE_RATIO))
    font_size = max(MIN_FONT_SIZE, min(max_font_size, int(basis * FONT_SIZE_RATIO)))
    while True:
        font = _ui_font(font_size)
        stroke_width = max(1, int(font_size * 0.06))
        bbox = draw.textbbox((0, 0), label, font=font, stroke_width=stroke_width)
        text_w = bbox[2] - bbox[0]
        if text_w <= max_label_width or font_size <= MIN_FONT_SIZE:
            return font
        font_size -= 2


def tag_image(
    image_path: Path,
    label: str,
    project_dir: Path | None = None,
    *,
    force: bool = False,
) -> bool:
    """Overlay label text in a centered top glass panel. Overwrites in place.

    Returns True on success, False on failure.
    If project_dir is provided, records the tag in the manifest to prevent
    double-tagging and enable verification. Pass ``force=True`` to re-tag
    even if the manifest already lists this path — required when the file
    bytes have been replaced (e.g., user re-uploaded a new reference) or
    when the label has changed (entity was renamed on its UI card).
    """
    # Skip if already tagged, unless caller explicitly forces re-tag.
    if project_dir is not None and not force:
        manifest = _load_tag_manifest(project_dir)
        if _manifest_record(manifest, image_path, project_dir) is not None:
            return True
    # Forced re-tag: drop any stale manifest entry so the fresh label
    # supersedes whatever was written previously.
    if project_dir is not None and force:
        manifest = _load_tag_manifest(project_dir)
        keys = {_manifest_key(image_path, project_dir), str(image_path)}
        if any(key in manifest for key in keys):
            for key in keys:
                manifest.pop(key, None)
            _save_tag_manifest(project_dir, manifest)

    try:
        img = Image.open(image_path).convert("RGBA")
    except Exception as e:
        print(f"[ImageTagger] Cannot open {image_path.name}: {e}", file=sys.stderr)
        return False

    w, h = img.size
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    basis = min(w, h)
    padding_x = max(12, int(w * PADDING_X_RATIO))
    padding_y = max(8, int(h * PADDING_Y_RATIO))
    top_margin = max(10, int(h * TOP_MARGIN_RATIO))
    panel_radius = max(10, int(basis * PANEL_RADIUS_RATIO))
    max_label_width = int(w * LABEL_MAX_WIDTH_RATIO) - padding_x * 2
    font = _fit_font(draw, label, w, h, max_label_width)
    font_size = getattr(font, "size", max(MIN_FONT_SIZE, int(basis * FONT_SIZE_RATIO)))
    stroke_width = max(1, int(font_size * 0.07))
    bbox = draw.textbbox((0, 0), label, font=font, stroke_width=stroke_width)
    text_w = bbox[2] - bbox[0]
    text_h = bbox[3] - bbox[1]

    box_w = max(text_w + padding_x * 2, min(int(w * 0.26), int(w * LABEL_MAX_WIDTH_RATIO)))
    box_w = min(box_w, int(w * LABEL_MAX_WIDTH_RATIO))
    box_h = text_h + padding_y * 2
    box_x = max(12, int((w - box_w) / 2))
    box_y = top_margin
    if box_y + box_h > h:
        box_y = max(0, h - box_h)
    box_rect = (box_x, box_y, box_x + box_w, box_y + box_h)
    shadow_pad = max(4, int(basis * 0.008))
    shadow = Image.new("RGBA", (box_w + shadow_pad * 2, box_h + shadow_pad * 2), (0, 0, 0, 0))
    shadow_draw = ImageDraw.Draw(shadow)
    shadow_draw.rounded_rectangle(
        [0, shadow_pad // 2, box_w + shadow_pad * 2 - 1, box_h + shadow_pad * 2 - 1],
        radius=panel_radius + 2,
        fill=PANEL_SHADOW,
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=max(3, shadow_pad)))
    img.alpha_composite(shadow, dest=(max(0, box_x - shadow_pad), max(0, box_y - shadow_pad // 2)))

    blurred_region = img.crop(box_rect).filter(ImageFilter.GaussianBlur(radius=10))
    panel = Image.new("RGBA", (box_w, box_h), (0, 0, 0, 0))
    panel_draw = ImageDraw.Draw(panel)
    panel_draw.rounded_rectangle(
        [0, 0, box_w - 1, box_h - 1],
        radius=panel_radius,
        fill=PANEL_FILL,
        outline=PANEL_BORDER,
        width=max(1, int(basis * 0.0014)),
    )
    panel_draw.rounded_rectangle(
        [2, 2, box_w - 3, max(8, int(box_h * 0.48))],
        radius=max(7, panel_radius - max(2, int(panel_radius * 0.22))),
        fill=PANEL_GLOSS,
    )
    blurred_region.alpha_composite(panel)
    img.alpha_composite(blurred_region, dest=(box_x, box_y))

    text_x = box_x + (box_w - text_w) / 2
    text_y = box_y + (box_h - text_h) / 2 - bbox[1]
    draw = ImageDraw.Draw(img)
    draw.text(
        (text_x, text_y),
        label,
        font=font,
        fill=TEXT_COLOR,
        stroke_width=stroke_width,
        stroke_fill=TEXT_STROKE,
    )

    # Save atomically so downstream consumers never observe a half-written tag.
    original_format = image_path.suffix.lower()
    tmp_path = image_path.with_name(f".{image_path.name}.{os.getpid()}.tmp")
    try:
        if original_format in (".jpg", ".jpeg"):
            img = img.convert("RGB")
            img.save(tmp_path, "JPEG", quality=95)
        else:
            img.save(tmp_path, "PNG")
        os.replace(tmp_path, image_path)
    except (FileNotFoundError, PermissionError, OSError) as exc:
        # The tagger races with `sync_project_tree(unlink_uploaded=True)` and
        # with concurrent READERS of the image (the sidecar uploading it, the
        # reference collector hashing it): the source may be unlinked after we
        # read it (FileNotFoundError), or — Windows-specific — os.replace
        # raises PermissionError while another process holds the destination
        # open. Both are benign skips: crashing the watchdog observer thread
        # (which is what an unhandled exception here does) breaks tagging for
        # every subsequent file in this run.
        print(
            f"[ImageTagger] Skipped tag (write race): {image_path.name} ({type(exc).__name__}: {exc})",
            file=sys.stderr,
        )
        return False
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass

    # Keep watcher output encodable by legacy Windows console code pages.  A
    # Unicode arrow here used to raise after the atomic image replace but
    # before the manifest write, causing the sidecar to retag the same image
    # forever.
    print(f"[ImageTagger] Tagged: {image_path.name} -> \"{label}\"")

    # Record in manifest
    if project_dir is not None:
        manifest = _load_tag_manifest(project_dir)
        manifest[_manifest_key(image_path, project_dir)] = {
            "label": label,
            "tagged_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        _save_tag_manifest(project_dir, manifest)

    return True


# ---------------------------------------------------------------------------
# Label resolution from filename and project data
# ---------------------------------------------------------------------------

# Cache the graph-derived label map keyed by project dir, invalidated when any
# narrative-graph file mtime changes. Building it walks the whole graph, so we
# avoid re-reading it for every image in a batch run.
_GRAPH_LABEL_CACHE: dict[str, tuple[object, dict[str, str]]] = {}


def _humanize_tag(tag: str) -> str:
    """Turn a state/age tag like 'teenage_wounded' into 'Teenage Wounded'."""
    cleaned = re.sub(r"[_\-]+", " ", str(tag or "").strip())
    return " ".join(word.capitalize() for word in cleaned.split() if word)


def _norm_rel(path_value: str) -> str:
    return str(path_value or "").replace("\\", "/").lstrip("/")


def _entity_display_name(node: dict, *id_keys: str, fallback: str = "") -> str:
    """Prefer human name fields, then id keys, then an explicit fallback."""
    for key in ("name", "display_name", *id_keys):
        value = str(node.get(key) or "").strip()
        if value:
            return value
    return str(fallback or "").strip()


def _state_display_name(state: dict, *, fallback_tag: str = "") -> str:
    """Prefer ``state.name`` (UI card), then label, then a humanized tag/id.

    Graph-v5 EntityState carries ``label`` today; Story Atom / UI cards also
    project a human ``name``. The burned-in overlay must match that card text
    (``cast.name`` + ``state.name``), not the machine ``state_id``.
    """
    for key in ("name", "label"):
        value = str(state.get(key) or "").strip()
        if not value:
            continue
        # Authored human names keep spaces/capitals; bare machine tokens humanize.
        if " " in value or any(ch.isupper() for ch in value):
            return value
        return _humanize_tag(value)
    tag = str(
        fallback_tag
        or state.get("state_tag")
        or state.get("state_id")
        or ""
    ).strip()
    return _humanize_tag(tag) if tag else ""


def _compose_entity_state_label(entity_name: str, state_name: str = "") -> str:
    """Visible overlay: ``cast.name`` or ``cast.name — state.name``."""
    base = str(entity_name or "").strip()
    state = str(state_name or "").strip()
    if base and state:
        return f"{base} — {state}"
    return base or state


def _load_graph_payload(project_dir: Path) -> tuple[Path | None, dict]:
    """Load the newest narrative graph payload (v5 preferred, legacy fallback)."""
    candidates = (
        project_dir / "graph" / "narrative_graph.v5.json",
        project_dir / "graph" / "narrative_graph.json",
    )
    for path in candidates:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception as _exc:
            _logger.debug("Failed to load %s for labels: %s", path, _exc, exc_info=True)
            continue
        if isinstance(data, dict) and data:
            return path, data
    return None, {}


def _put_label(labels: dict[str, str], rel_path: str, label: str) -> None:
    rel = _norm_rel(rel_path)
    if rel and label:
        labels[rel] = label


def _build_graph_label_map_v5(data: dict) -> dict[str, str]:
    """Map graph-v5 list nodes → burned-in labels (cast.name / state.name)."""
    labels: dict[str, str] = {}
    cast_names: dict[str, str] = {}

    for cast in data.get("cast") or []:
        if not isinstance(cast, dict):
            continue
        cast_id = str(cast.get("cast_id") or "").strip()
        if not cast_id:
            continue
        name = _entity_display_name(cast, "cast_id", fallback=cast_id)
        cast_names[cast_id] = name
        _put_label(labels, f"cast/composites/{cast_id}_ref.png", name)
        for index, state in enumerate(cast.get("states") or []):
            if not isinstance(state, dict):
                continue
            state_id = str(state.get("state_id") or "").strip()
            age_id = str(state.get("age_id") or "").strip()
            state_name = _state_display_name(state, fallback_tag=state_id)
            # Base state is the composite identity image: cast.name only.
            if index == 0:
                label = name
            else:
                label = _compose_entity_state_label(name, state_name)
            if state_id:
                _put_label(labels, cast_variant_path(cast_id, state_id, age_tag=age_id), label)
            for artifact in state.get("reference_artifact_ids") or []:
                _put_label(labels, str(artifact or ""), label)

    # Story Atom age DAG: cast owns ages; each age owns states + identity plates.
    for age in data.get("ages") or []:
        if not isinstance(age, dict):
            continue
        cast_id = str(age.get("cast_id") or "").strip()
        if not cast_id:
            continue
        name = cast_names.get(cast_id) or cast_id
        age_id = str(age.get("source_age_id") or age.get("age_id") or "").strip()
        age_name = _state_display_name(age, fallback_tag=age_id)
        age_label = (
            name
            if not age_id or age_id == "default"
            else _compose_entity_state_label(name, age_name)
        )
        _put_label(labels, cast_age_identity_path(cast_id, age_id), age_label)
        for artifact in age.get("reference_artifact_ids") or []:
            _put_label(labels, str(artifact or ""), age_label)
        for state in age.get("states") or []:
            if not isinstance(state, dict):
                continue
            state_id = str(state.get("state_id") or "").strip()
            state_name = _state_display_name(state, fallback_tag=state_id)
            label = _compose_entity_state_label(name, state_name)
            if state_id:
                _put_label(
                    labels,
                    cast_variant_path(
                        cast_id,
                        state_id,
                        age_tag=age_id if age_id != "default" else "",
                    ),
                    label,
                )
            for artifact in state.get("reference_artifact_ids") or []:
                _put_label(labels, str(artifact or ""), label)

    for prop in data.get("props") or []:
        if not isinstance(prop, dict):
            continue
        prop_id = str(prop.get("prop_id") or "").strip()
        if not prop_id:
            continue
        name = _entity_display_name(prop, "prop_id", fallback=prop_id)
        _put_label(labels, f"props/generated/{prop_id}.png", name)
        for index, state in enumerate(prop.get("states") or []):
            if not isinstance(state, dict):
                continue
            state_id = str(state.get("state_id") or "").strip()
            state_name = _state_display_name(state, fallback_tag=state_id)
            label = name if index == 0 else _compose_entity_state_label(name, state_name)
            if state_id and index > 0 and state_id != "base":
                _put_label(labels, prop_variant_path(prop_id, state_id), label)
            for artifact in state.get("reference_artifact_ids") or []:
                _put_label(labels, str(artifact or ""), label)

    for location in [*(data.get("locations") or []), *(data.get("sublocations") or [])]:
        if not isinstance(location, dict):
            continue
        loc_id = str(location.get("location_id") or "").strip()
        if not loc_id:
            continue
        name = _entity_display_name(location, "location_id", fallback=loc_id)
        _put_label(labels, location_primary_path(loc_id), name)
        spatial = location.get("spatial") if isinstance(location.get("spatial"), dict) else {}
        for artifact in spatial.get("grid_artifact_ids") or []:
            _put_label(labels, str(artifact or ""), name)
        for view in location.get("camera_views") or []:
            if isinstance(view, dict):
                _put_label(labels, str(view.get("asset_path") or ""), name)
                _put_label(labels, str(view.get("untagged_asset_path") or ""), name)

    return labels


def _build_graph_label_map_legacy(data: dict) -> dict[str, str]:
    """Map legacy dict-shaped narrative_graph.json paths → labels."""
    labels: dict[str, str] = {}

    for cast_id, cast in (data.get("cast") or {}).items():
        if not isinstance(cast, dict):
            continue
        name = _entity_display_name(cast, fallback=str(cast_id))
        _put_label(labels, f"cast/composites/{cast_id}_ref.png", name)
        for age_tag, age_variant in (cast.get("age_variants") or {}).items():
            if not isinstance(age_variant, dict):
                continue
            for state_tag, variant in (age_variant.get("states") or {}).items():
                if not isinstance(variant, dict):
                    continue
                tag = str(state_tag or variant.get("state_tag") or "").strip()
                if not tag:
                    continue
                aged = age_tag and age_tag != "default"
                state_label = _state_display_name(
                    variant,
                    fallback_tag=f"{age_tag}_{tag}" if aged else tag,
                )
                label = _compose_entity_state_label(name, state_label)
                _put_label(labels, cast_variant_path(cast_id, tag, age_tag=age_tag), label)
                _put_label(labels, str(variant.get("media_path") or ""), label)
        for state_tag, variant in (cast.get("state_variants") or {}).items():
            if not isinstance(variant, dict):
                continue
            tag = str(state_tag or variant.get("state_tag") or "").strip()
            if not tag:
                continue
            state_label = _state_display_name(variant, fallback_tag=tag)
            label = _compose_entity_state_label(name, state_label)
            _put_label(labels, cast_variant_path(cast_id, tag), label)
            _put_label(labels, str(variant.get("media_path") or ""), label)

    for prop_id, prop in (data.get("props") or {}).items():
        if not isinstance(prop, dict):
            continue
        name = _entity_display_name(prop, fallback=str(prop_id))
        _put_label(labels, f"props/generated/{prop_id}.png", name)
        for state_tag, variant in (prop.get("state_variants") or {}).items():
            if not isinstance(variant, dict):
                continue
            tag = str(state_tag or variant.get("state_tag") or "").strip()
            if not tag or tag == "base":
                continue
            state_label = _state_display_name(variant, fallback_tag=tag)
            label = _compose_entity_state_label(name, state_label)
            _put_label(labels, prop_variant_path(prop_id, tag), label)
            _put_label(labels, str(variant.get("media_path") or ""), label)

    for subloc_id, subloc in (data.get("sublocations") or {}).items():
        if not isinstance(subloc, dict):
            continue
        name = _entity_display_name(subloc, fallback=str(subloc_id))
        _put_label(labels, location_primary_path(subloc_id), name)
        _put_label(labels, str(subloc.get("media_path") or ""), name)
        _put_label(labels, str(subloc.get("primary_image_path") or ""), name)

    for loc_id, loc in (data.get("locations") or {}).items():
        if not isinstance(loc, dict):
            continue
        name = _entity_display_name(loc, fallback=str(loc_id))
        _put_label(labels, location_primary_path(loc_id), name)
        _put_label(labels, str(loc.get("media_path") or ""), name)
        _put_label(labels, str(loc.get("primary_image_path") or ""), name)

    return labels


def _build_graph_label_map(project_dir: Path) -> dict[str, str]:
    """Map project-relative media paths to labels for references and variants.

    The narrative graph is the authoritative source for entity names, state
    names, and the canonical media path each image is written to.

    * Graph-v5 (``narrative_graph.v5.json``): list nodes with
      ``cast.name`` / ``states[].name|label`` and reference_artifact_ids.
    * Legacy (``narrative_graph.json``): dict registries with
      ``age_variants`` / ``state_variants`` maps.
    """
    _path, data = _load_graph_payload(project_dir)
    if not data:
        return {}
    if data.get("schema_version") == 5 or isinstance(data.get("cast"), list):
        return _build_graph_label_map_v5(data)
    return _build_graph_label_map_legacy(data)


def resolve_entity_name(entity_id: str, project_dir: Path) -> str:
    """Return the graph-authored human name for one reference-owning entity."""
    wanted = str(entity_id or "").strip()
    if not wanted:
        return ""
    _path, data = _load_graph_payload(project_dir)
    if not data:
        return ""
    if data.get("schema_version") == 5 or isinstance(data.get("cast"), list):
        for collection, id_keys in (
            (data.get("cast") or [], ("cast_id", "cid")),
            (data.get("props") or [], ("prop_id", "cid")),
            (data.get("locations") or [], ("location_id", "cid")),
            (data.get("sublocations") or [], ("location_id", "sublocation_id", "cid")),
        ):
            for row in collection:
                if not isinstance(row, dict):
                    continue
                if wanted in {str(row.get(key) or "").strip() for key in id_keys}:
                    return _entity_display_name(row, *id_keys, fallback=wanted)
        return ""
    for key in ("cast", "props", "locations", "sublocations"):
        collection = data.get(key) or {}
        if isinstance(collection, dict) and isinstance(collection.get(wanted), dict):
            return _entity_display_name(collection[wanted], fallback=wanted)
    return ""


def _graph_mtime_stamp(project_dir: Path) -> tuple[tuple[str, float], ...] | None:
    """Stable cache key from available narrative-graph file mtimes."""
    stamps: list[tuple[str, float]] = []
    for path in (
        project_dir / "graph" / "narrative_graph.v5.json",
        project_dir / "graph" / "narrative_graph.json",
    ):
        try:
            stamps.append((str(path), path.stat().st_mtime))
        except OSError:
            continue
    return tuple(stamps) if stamps else None


def _graph_label_for_path(image_path: Path, project_dir: Path) -> str | None:
    """Return the graph-derived label for a reference/variant image, if any."""
    stamp = _graph_mtime_stamp(project_dir)
    if stamp is None:
        return None
    key = str(project_dir)
    cached = _GRAPH_LABEL_CACHE.get(key)
    if cached is None or cached[0] != stamp:
        label_map = _build_graph_label_map(project_dir)
        _GRAPH_LABEL_CACHE[key] = (stamp, label_map)  # type: ignore[assignment]
    else:
        label_map = cached[1]
    try:
        rel = image_path.relative_to(project_dir).as_posix()
    except ValueError:
        rel = image_path.name
    return label_map.get(_norm_rel(rel))


def _resolve_variant_label_fallback(image_path: Path, entity_type: str, project_dir: Path) -> str:
    """Fallback label for a state variant when the graph is unavailable.

    Recovers the base entity id by matching the longest base-profile filename
    that prefixes the variant stem (cast/prop ids themselves contain
    underscores, so the trailing tokens are the age/state portion)."""
    stem = image_path.stem
    base_dir = project_dir / ("cast" if entity_type == "cast_variant" else "props")
    base_id = ""
    if base_dir.is_dir():
        for profile in base_dir.glob("*.json"):
            pid = profile.stem
            if (stem == pid or stem.startswith(f"{pid}_")) and len(pid) > len(base_id):
                base_id = pid
    if not base_id:
        return _humanize_id(stem) or stem
    name = base_id
    try:
        profile = json.loads((base_dir / f"{base_id}.json").read_text())
        name = str(profile.get("name") or base_id).strip() or base_id
    except Exception as _exc:
        _logger.debug("Failed to load base profile %s: %s", base_id, _exc, exc_info=True)
    state_label = _humanize_tag(stem[len(base_id):])
    return f"{name} — {state_label}" if state_label else name


def resolve_label(image_path: Path, entity_type: str, project_dir: Path) -> str:
    """Derive a human-readable label from the image filename and project profiles."""
    stem = image_path.stem  # e.g., "cast_001_prather_ref" or "loc_001_blackhawk_interior"

    # State variants and sublocations carry their authoritative name + state in
    # the narrative graph; prefer it so the burned-in tag matches the entity.
    graph_label = _graph_label_for_path(image_path, project_dir)
    if graph_label:
        return graph_label

    if entity_type in ("cast_variant", "prop_variant"):
        return _resolve_variant_label_fallback(image_path, entity_type, project_dir)

    if entity_type == "cast":
        # Try to read cast profile for character name
        cast_id = _extract_entity_id(stem, prefix="cast")
        profile_path = project_dir / "cast" / f"{cast_id}.json"
        if profile_path.exists():
            try:
                profile = json.loads(profile_path.read_text())
                return profile.get("name", cast_id)
            except Exception as _exc:
                _logger.debug("Failed to load cast profile %s: %s", cast_id, _exc, exc_info=True)
        # Fallback: clean up the stem
        return _humanize_id(cast_id)

    elif entity_type == "location":
        loc_id = _extract_entity_id(stem, prefix="loc")
        profile_path = project_dir / "locations" / f"{loc_id}.json"
        if profile_path.exists():
            try:
                profile = json.loads(profile_path.read_text())
                return profile.get("name", loc_id)
            except Exception as _exc:
                _logger.debug("Failed to load location profile %s: %s", loc_id, _exc, exc_info=True)
        return _humanize_id(loc_id)

    elif entity_type == "prop":
        prop_id = _extract_entity_id(stem, prefix="prop")
        profile_path = project_dir / "props" / f"{prop_id}.json"
        if profile_path.exists():
            try:
                profile = json.loads(profile_path.read_text())
                return profile.get("name", prop_id)
            except Exception as _exc:
                _logger.debug("Failed to load prop profile %s: %s", prop_id, _exc, exc_info=True)
        return _humanize_id(prop_id)

    elif entity_type == "mood":
        return f"Mood Board {stem}"

    return stem


def _extract_entity_id(stem: str, prefix: str) -> str:
    """Extract entity ID from filename stem. e.g., 'cast_001_prather_ref' → 'cast_001_prather'."""
    # Remove common suffixes
    clean = re.sub(r'_(ref|primary|generated|gen)$', '', stem)
    return clean


def _humanize_id(entity_id: str) -> str:
    """Convert 'cast_001_prather' → 'Prather' or 'loc_001_blackhawk_interior' → 'Blackhawk Interior'."""
    # Remove prefix and number
    parts = entity_id.split("_")
    # Skip prefix (cast/loc/prop) and number (001)
    name_parts = []
    for p in parts:
        if p in ("cast", "loc", "prop", "mood") or re.match(r'^\d+$', p):
            continue
        name_parts.append(p.capitalize())
    return " ".join(name_parts) if name_parts else entity_id


# ---------------------------------------------------------------------------
# Batch tag all existing images in a project
# ---------------------------------------------------------------------------

def tag_all_project_images(project_dir: Path) -> tuple[int, set[str]]:
    """Tag all existing reference images (cast/location/prop/mood).

    Only tags files in TAGGED_DIRS. Scene frames and storyboards are never tagged.
    Skips images already recorded in the tag manifest (prevents double-overlay).

    Returns (count_tagged, set_of_tagged_absolute_paths).
    """
    tagged_paths: set[str] = set()
    failed_paths: list[str] = []
    for rel_dir, entity_type in TAGGED_DIRS.items():
        dir_path = project_dir / rel_dir
        if not dir_path.exists():
            continue
        for img_path in sorted(dir_path.glob("*.png")) + sorted(dir_path.glob("*.jpg")):
            # Safety: verify path is not in a forbidden directory
            if _is_never_tag_path(project_dir, img_path):
                continue
            label = resolve_label(img_path, entity_type, project_dir)
            if tag_image(img_path, label, project_dir=project_dir):
                tagged_paths.add(str(img_path))
            else:
                failed_paths.append(str(img_path))

    if failed_paths:
        print(f"[ImageTagger] WARNING: {len(failed_paths)} image(s) failed to tag:", file=sys.stderr)
        for fp in failed_paths:
            print(f"  - {fp}", file=sys.stderr)

    return len(tagged_paths), tagged_paths


def verify_ref_images_tagged(project_dir: Path, ref_image_paths: list[str]) -> tuple[bool, list[str]]:
    """Verify that every reference image path exists and has been tagged.

    For any untagged image that falls within a TAGGED_DIR, attempt to tag it now.

    Returns (all_ok, list_of_problem_paths).
    """
    manifest = _load_tag_manifest(project_dir)
    problems: list[str] = []

    for ref in ref_image_paths:
        ref_path = Path(ref) if Path(ref).is_absolute() else project_dir / ref
        if not ref_path.exists():
            problems.append(f"MISSING: {ref}")
            continue

        # Check if already tagged
        if _manifest_record(manifest, ref_path, project_dir) is not None:
            continue

        # Determine if this path is in a TAGGED_DIR (should have been tagged)
        try:
            rel = ref_path.relative_to(project_dir)
            rel_str = str(rel)
        except ValueError:
            continue  # Outside project — not our concern

        matched_type = None
        for tagged_dir, entity_type in TAGGED_DIRS.items():
            if rel_str.startswith(tagged_dir):
                matched_type = entity_type
                break

        if matched_type is None:
            continue  # Not in a tagged directory — no tag expected

        # Attempt to tag now
        label = resolve_label(ref_path, matched_type, project_dir)
        if tag_image(ref_path, label, project_dir=project_dir):
            print(f"[ImageTagger] Late-tagged: {ref_path.name} -> \"{label}\"")
        else:
            problems.append(f"TAG_FAILED: {ref}")

    return len(problems) == 0, problems


# ---------------------------------------------------------------------------
# Non-blocking watcher for pipeline integration
# ---------------------------------------------------------------------------


def start_tag_watcher(project_dir: Path) -> "Observer | None":
    """Start a background watcher that auto-tags reference images as they arrive.

    Returns the Observer instance (call stop_tag_watcher() when done) or None
    if watchdog is not installed.  Tags existing images first, then watches.
    """
    # Tag existing images first
    count, _ = tag_all_project_images(project_dir)
    if count:
        print(f"[ImageTagger] Tagged {count} existing reference images.")

    try:
        from watchdog.events import FileSystemEventHandler
        from watchdog.observers import Observer
    except ImportError:
        print("[ImageTagger] watchdog not installed — auto-tagging disabled", file=sys.stderr)
        return None

    class _TagHandler(FileSystemEventHandler):
        def __init__(self, entity_type: str, proj_dir: Path):
            self.entity_type = entity_type
            self.proj_dir = proj_dir

        def _should_tag(self, path: Path) -> bool:
            if path.suffix.lower() not in (".png", ".jpg", ".jpeg"):
                return False
            try:
                if _is_never_tag_path(self.proj_dir, path):
                    return False
            except ValueError:
                pass
            return True

        def _do_tag(self, path: Path) -> None:
            # FAIL-SAFE BY CONTRACT: an exception escaping a watchdog handler
            # kills the observer's dispatch thread and silently ends tagging
            # for the rest of the run. Whatever goes wrong with ONE file
            # (decode error, mid-write unlink, Windows lock), log and move on.
            try:
                time.sleep(0.5)
                if path.exists() and path.stat().st_size > 0:
                    label = resolve_label(path, self.entity_type, self.proj_dir)
                    tag_image(path, label, project_dir=self.proj_dir)
            except Exception as exc:  # noqa: BLE001 - observer thread must survive
                print(
                    f"[ImageTagger] Tag failed (skipped): {path.name} ({type(exc).__name__}: {exc})",
                    file=sys.stderr,
                )

        def on_created(self, event):
            if event.is_directory:
                return
            path = Path(event.src_path)
            if self._should_tag(path):
                self._do_tag(path)

        def on_moved(self, event):
            """Catch atomic writes (tmp → final rename via os.replace)."""
            if event.is_directory:
                return
            path = Path(event.dest_path)
            if self._should_tag(path):
                self._do_tag(path)

    observer = Observer()
    for rel_dir, entity_type in TAGGED_DIRS.items():
        dir_path = project_dir / rel_dir
        dir_path.mkdir(parents=True, exist_ok=True)
        handler = _TagHandler(entity_type, project_dir)
        observer.schedule(handler, str(dir_path), recursive=True)
    observer.daemon = True
    observer.start()
    print("[ImageTagger] Background watcher started for reference images.")
    return observer


def stop_tag_watcher(observer) -> None:
    """Stop the background tag watcher."""
    if observer is None:
        return
    try:
        observer.stop()
        observer.join(timeout=3)
        print("[ImageTagger] Background watcher stopped.")
    except Exception as _exc:
        _logger.debug("Failed to stop tag watcher cleanly: %s", _exc, exc_info=True)


# ---------------------------------------------------------------------------
# Interactive watch mode — blocks until interrupted
# ---------------------------------------------------------------------------

def watch_project(project_dir: Path) -> None:
    """Watch project directories and tag new images as they appear."""
    try:
        from watchdog.events import FileSystemEventHandler
        from watchdog.observers import Observer
    except ImportError:
        print("[ImageTagger] watchdog not installed, using polling fallback", file=sys.stderr)
        _poll_watch(project_dir)
        return

    class TagHandler(FileSystemEventHandler):
        def __init__(self, entity_type: str, proj_dir: Path):
            self.entity_type = entity_type
            self.proj_dir = proj_dir

        def on_created(self, event):
            if event.is_directory:
                return
            path = Path(event.src_path)
            if path.suffix.lower() not in (".png", ".jpg", ".jpeg"):
                return
            # Wait briefly for file to be fully written
            time.sleep(0.5)
            if path.exists() and path.stat().st_size > 0:
                label = resolve_label(path, self.entity_type, self.proj_dir)
                tag_image(path, label, project_dir=self.proj_dir)

    observer = Observer()
    for rel_dir, entity_type in TAGGED_DIRS.items():
        dir_path = project_dir / rel_dir
        dir_path.mkdir(parents=True, exist_ok=True)
        handler = TagHandler(entity_type, project_dir)
        observer.schedule(handler, str(dir_path), recursive=False)
        print(f"[ImageTagger] Watching: {rel_dir}/")

    observer.daemon = True
    observer.start()
    print("[ImageTagger] Watcher running. Press Ctrl+C to stop.")

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        observer.stop()
    observer.join()


def _poll_watch(project_dir: Path) -> None:
    """Fallback polling watcher if watchdog is not available."""
    seen: set[str] = set()

    # Initial scan
    for rel_dir, _ in TAGGED_DIRS.items():
        dir_path = project_dir / rel_dir
        if dir_path.exists():
            for f in dir_path.iterdir():
                seen.add(str(f))

    print("[ImageTagger] Polling watcher running (5s interval).")
    while True:
        time.sleep(5)
        for rel_dir, entity_type in TAGGED_DIRS.items():
            dir_path = project_dir / rel_dir
            if not dir_path.exists():
                continue
            for f in dir_path.iterdir():
                key = str(f)
                if key not in seen and f.suffix.lower() in (".png", ".jpg", ".jpeg"):
                    seen.add(key)
                    if f.stat().st_size > 0:
                        label = resolve_label(f, entity_type, project_dir)
                        tag_image(f, label, project_dir=project_dir)


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Tag project images with entity names.")
    parser.add_argument("--project-dir", required=True, help="Path to project directory")
    parser.add_argument("--watch", action="store_true", help="Watch for new images and tag automatically")
    parser.add_argument("--file", help="Tag a single file with a given label")
    parser.add_argument("--label", help="Label for --file mode")
    args = parser.parse_args()

    project_dir = Path(args.project_dir)

    if args.file:
        label = args.label or Path(args.file).stem
        tag_image(Path(args.file), label, project_dir=project_dir)
    elif args.watch:
        # Tag existing first, then watch
        count, _ = tag_all_project_images(project_dir)
        print(f"[ImageTagger] Tagged {count} existing images.")
        watch_project(project_dir)
    else:
        count, _ = tag_all_project_images(project_dir)
        print(f"[ImageTagger] Tagged {count} images.")
